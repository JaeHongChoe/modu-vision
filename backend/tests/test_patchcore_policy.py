from backend.api.v2.anomaly import calibrate, counts, partitions, verdict


def test_recall_first_includes_ties_and_failures():
    rows = [
        {"label": k, "score": s}
        for k, s in [
            ("defect", 0.4),
            ("defect", None),
            ("good", 0.39),
            ("good", 0.4),
            ("good", None),
        ]
    ]
    policy = calibrate(rows)
    assert (policy["threshold"], policy["flaggedGood"], policy["missedDefects"]) == (
        0.4,
        2,
        0,
    )
    assert counts(rows, 0.5)["missedDefects"] == 1
    assert verdict(float("nan"), 1) == "REVIEW"


def test_no_defects():
    result = calibrate([{"label": "good", "score": s / 10} for s in range(10)])
    assert result["threshold"] == 0.8 and result["warning"]
    assert calibrate([])["threshold"] == 0


def test_transitive_grouping_keeps_mixed_parts_out_of_training():
    photos = {
        "a": {"label": "good", "groupKey": "part"},
        "b": {"label": "good", "groupKey": "part", "sha256": "hash"},
        "c": {"label": "defect", "sha256": "hash"},
        **{str(n): {"label": "good"} for n in range(8)},
    }
    split = partitions(photos)
    assert split["a"] == split["b"] == split["c"] == "val"
    assert set(split.values()) == {"train", "val", "test"}


def test_missed_independent_defect_suspends_ok_and_no_stored_override_lifts_it():
    from backend.api.v2.anomaly import assessment, decision

    rows = [
        dict(photoId="a", label="defect", split="val", score=0.5),
        dict(photoId="b", label="defect", split="test", score=0.2),
    ]
    facts = assessment(rows, {}, "model")
    assert facts["reason"] == "independent_defect_missed"
    # An override stored by an earlier version is a record only: it never lifts the hold, for any model.
    override = dict(modelId="model", threshold=0.5, reason=facts["reason"])
    state = dict(autoOkOverride=override)
    assert decision(0.1, facts) == "REVIEW"
    assert assessment(rows, state, "model")["autoOkOverride"] is None
    for model_id in ("model", "retrained"):
        assert decision(0.1, assessment(rows, state, model_id)) == "REVIEW"
    assert decision(None, assessment(rows, state, "model")) == "REVIEW"


def test_native_tiles_cover_bottom_right_and_overlay_keeps_weak_signals():
    import io
    import numpy as np
    from PIL import Image
    from backend.engine.patchcore_tiles import score_map
    from backend.engine.patchcore_runtime import render

    src = np.zeros((7, 11, 3), np.uint8)
    src[6, 10, 0] = 255
    src[2, 3, 0] = 160
    buf = io.BytesIO()
    Image.fromarray(src).save(buf, format="PNG")
    buf.seek(0)
    scores = score_map(
        buf, {"tileSize": 4, "overlap": 1}, lambda tile: np.maximum(0, tile[:, 0:1])
    )
    assert scores.shape == (7, 11)
    png, regions = render(scores, 0.6)
    assert len(regions[0].pop("geometryScoreHash")) == 64
    assert regions == [{"x": 10, "y": 6, "w": 1, "h": 1, "pixels": 1}]
    with Image.open(io.BytesIO(png)) as image:
        cool = image.getpixel((3, 2))
        hot = image.getpixel((10, 6))
        assert cool[2] == 255 and cool[3] > 0
        assert hot[0] == 255 and hot[3] > cool[3]
