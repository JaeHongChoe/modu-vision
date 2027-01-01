import io
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from backend.tests.test_api_v2 import create, server, state_of, wait
from backend.tests.test_getitune_journey import unlearned_is_kept  # noqa: F401  (fixture)
from backend.engine.getitune_detection import Detector, MAX_BOXES


def test_labelme_folder(server):
    app, api = server
    project = create(api, "라벨 가져오기", "detection")
    base = f"/api/v2/projects/{project}"
    image = io.BytesIO()
    Image.new("RGB", (40, 30)).save(image, "PNG")
    data = dict(imagePath="a.png", imageWidth=40, imageHeight=30, shapes=[
        dict(label="Crack", shape_type="polygon", points=[[1, 2], [8, 3], [3, 9]]),
        dict(label="Pit", shape_type="rectangle", points=[[10, 8], [4, 1]])])
    files = [("files", ("a.png", image.getvalue())), ("files", ("a.json", json.dumps(data)))]
    res = api.post(base + "/imports", files=files)
    assert res.status_code == 202, res.text
    assert wait(api, project, res.json()["id"])["import"]["skipped"] == []
    photo, = api.get(base + "/photos").json()["items"]
    assert photo["reviewed"]
    saved = state_of(app,project)["photos"][photo["id"]]
    assert saved["labelmeShapes"] == data["shapes"]
    assert [(b["cls"], b["w"], b["h"]) for b in photo["boxes"]] == [("Crack", 7, 7), ("Pit", 6, 7)]
    data["imageWidth"] += 1
    files[1] = ("files", ("a.json", json.dumps(data)))
    assert api.post(base + "/imports", files=files).status_code == 422
    assert api.get(base + "/photos").json()["counts"]["total"] == 1


def test_detector_overflow():
    model = object.__new__(Detector)
    model.meta = dict(input_size=[416, 416], mean=[0]*3, std=[1]*3, pad=114,
                      score_floor=.01, nms_iou=.65, classes=["scratch"])
    candidates = np.array([[[i, 0, i+1, 1, .8] for i in range(MAX_BOXES + 1)]])
    model.session = SimpleNamespace(get_inputs=lambda: [SimpleNamespace(name="image")],
        run=lambda *args: (candidates, np.zeros((1, MAX_BOXES+1), dtype=int)))
    assert len(model.predict(Image.new("RGB", (416, 416)))) == MAX_BOXES
    assert model.overflow_score == .8


def test_duplicate_split_stays_together_across_imports():
    from backend.api.v2.store import assign_splits
    photos = {str(i): dict(label="ok", sha256=str(i // 2)) for i in range(60)}
    state = {"photos": photos}
    assign_splits(state)
    assert {photo["split"] for photo in photos.values()} == {"train", "val", "test"}
    for i in range(0, 60, 2):
        assert photos[str(i)]["split"] == photos[str(i+1)]["split"]
    photos["again"] = dict(label="ok", sha256="1")
    assign_splits(state)
    assert photos["again"]["split"] == photos["2"]["split"]


def test_validation_policy_prioritizes_misses_and_accepts_project_override():
    from backend.api.v2.verdict import validation_policy
    rows = [["ng", "ok", .85]] * 5 + [["ok", "ng", .81]]
    p = validation_policy(rows, {"ok"}, .9)
    assert p["selectedThreshold"] == .8501
    assert (p["selectedCounts"]["missed"], p["selectedCounts"]["rejected"]) == (0, 1)
    assert p["effectiveThreshold"] == .9 and p["counts"]["review"] == 6
    p = validation_policy(rows*2, {"ok"}, None)
    assert p["selectedThreshold"] == .8501 and p["counts"]["missed"] == 0


def test_a_threshold_of_one_sends_every_good_photo_below_it_to_a_person():
    from backend.api.v2.verdict import called_good_counts
    rows = [["ok", "ok", .9], ["ok", "ok", .9999], ["ok", "ok", 1.], ["ng", "ng", .9], ["ng", "ok", .9]]
    before, after = (called_good_counts(rows, {"ok"}, line, .6) for line in (.6, 1.))
    assert (before["review"], after["review"]) == (0, 2)
    # At exactly 1 a good photo is not below the threshold: it is not sent.
    assert called_good_counts([["ok", "ok", 1.]], {"ok"}, 1., .6)["review"] == 0
    assert called_good_counts([["ok", "ok", .9999]], {"ok"}, 1., .6)["review"] == 1
    # The defect that the model called good stays missed: a person who sees the photo is no finding of the model.
    assert before["missed"] == after["missed"] == 1


def test_empty_detection_pass_requires_validation():
    from backend.api.v2.verdict import detection_pass_evidence
    assert not detection_pass_evidence([], .6)["allowAutomaticPass"]
    assert detection_pass_evidence([.5, .1], .6)["falsePasses"] == 1
    assert detection_pass_evidence([.5, .7], .6)["allowAutomaticPass"]


def test_saturated_false_pass_cannot_be_fixed_with_a_higher_cutoff():
    from backend.api.v2.verdict import validation_policy
    rows = [["ng", "ok", 1.], ["ok", "ok", 1.]]
    p = validation_policy(rows, {"ok"}, None)
    assert p["reviewAllNormal"] and p["counts"]["missed"] == 0
    assert p["counts"]["review"] == 2
    manual = validation_policy(rows, {"ok"}, 1.)
    assert not manual["reviewAllNormal"] and manual["counts"]["missed"] == 1


def test_finetuned_checkpoint_keeps_passes_withheld_without_crossfit(tmp_path):
    import os
    import pytest
    from backend.tests.learnable_photos import SMALL_RECIPE, imported_learnable
    from backend.tests.test_getitune_journey import live_daemon

    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file():
        pytest.skip("GetiTune engine required")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        project = create(api)
        imported_learnable(api, project)
        base = f"/api/v2/projects/{project}"
        job = api.post(base + "/training", json={"speed": "fast", "advanced": SMALL_RECIPE}).json()["id"]
        assert wait(api, project, job, timeout=300, while_moving=True)["state"] == "done"
        endpoint = base + f"/models/{job}/results"
        result = api.get(endpoint).json()
        policy = result["validationPolicy"]
        assert result["split"] == "test" and policy["split"] == "val"
        assert policy["selectedCounts"]["missed"] == 0 and policy["selectedCounts"]["defects"] > 0
        model, = tmp_path.glob(f"projects/*/models/{job}/model_meta.json")
        assert json.loads(model.read_text(encoding="utf-8"))["checkpoint_selection"]["metric"] == "defect_recall"
        # The approval revision follows the current controls, never the frozen training evidence.
        current = api.get(base).json()["validationPolicy"]
        assert "releaseRevision" not in policy and current["releaseRevision"].startswith('"release-')
        # A held-out result belongs to this model's report. The project's approval
        # revision covers the validation policy alone, even after opening the test set.
        held_out = policy["testCounts"]
        assert held_out["total"] == result["total"] == held_out["good"] + held_out["defects"]
        assert held_out["defects"] == result["evaluationFacts"]["defects"] > 0
        assert held_out["missed"] == result["evaluationFacts"]["missed"]
        assert "testCounts" not in current
        # What follows the control in force stands apart from the evidence and names the settings it was computed for.
        forecast = result["settingsForecast"]
        revision = lambda: api.get(base + f"/models/{job}/routing-forecast").json()["settingsRevision"]  # noqa: E731
        assert "ordinaryThreshold" not in policy and forecast["settingsRevision"] == revision()
        assert dict(current, testCounts=held_out) == dict(policy, releaseRevision=current["releaseRevision"],
                                                          ordinaryThreshold=forecast["ordinaryThreshold"])
        assert (forecast["counts"], forecast["testCounts"]) == (policy["counts"], held_out)   # nobody has set a threshold yet
        # Without a training cutoff the threshold in force is 1: anything below it would be looser and is refused.
        assert api.patch(base, json={"reviewThreshold": .99}).json()["code"] == "looser_pass_rule"
        changed = api.patch(base, json={"reviewThreshold": 1}).json()["validationPolicy"]
        assert changed["releaseRevision"] != current["releaseRevision"]
        assert changed == api.get(base).json()["validationPolicy"]
        assert changed["reason"] == "trained_from_nothing" and changed["reviewAllNormal"]
        assert changed["effectiveThreshold"] == policy["effectiveThreshold"]
        # The measured part of the answer is the same to the last figure. Only the forecast moved: it gives what the
        # control now in force gives and names that revision.
        after = api.get(endpoint).json()
        moved = after.pop("settingsForecast")
        assert after == {key: value for key, value in result.items() if key != "settingsForecast"}
        assert moved["ordinaryThreshold"] == changed["ordinaryThreshold"] == 1 and moved["counts"] == changed["counts"]
        assert moved["settingsRevision"] == revision() != forecast["settingsRevision"]
        for now, before in ((moved["counts"], policy["counts"]), (moved["testCounts"], held_out)):
            # A higher ordinary threshold sends more photos to a person. It changes neither the photos nor the misses.
            assert all(now[key] == before[key] for key in ("total", "good", "defects", "missed")) and now["review"] >= before["review"]
        # How sure this training is differs from one processor to the next, up to 1.0 for every photo, and then nothing
        # moves (R818). The scores of the model itself say how many photos a person sees at each threshold.
        scores = json.loads((model.parent / "validation_scores.json").read_text(encoding="utf-8"))
        assert len(scores) == moved["counts"]["total"] > 0, scores   # every counted photo has a score: 0 == 0 proves nothing
        assert all(isinstance(score, float) and 0 <= score <= 1 for _, _, score in scores), scores
        reject = changed["effectiveDefectThreshold"]
        for now, line in ((policy["counts"], .6), (moved["counts"], 1)):
            assert now["review"] == sum(score < (line if called == "OK" else reject) for truth, called, score in scores
                                        if truth == "OK" or called != "OK"), scores
        from zipfile import ZipFile
        package = api.get(base + f"/models/{job}/package")
        assert package.status_code == 200
        with ZipFile(io.BytesIO(package.content)) as archive:
            metadata = json.loads(archive.read("metadata.json"))
        assert metadata["policy"]["threshold"] == policy["effectiveThreshold"]
        assert metadata["policy"]["suspendOK"]
        assert metadata["manifestDigest"] == result["manifestDigest"]
        restored = api.patch(base, json={"reviewThreshold": None}).json()["validationPolicy"]
        # Restoring a cutoff restores the evidence, never the right to approve from
        # a dialog opened before either edit. Verify the entire policy on a fresh read.
        released = api.get(base).json()["validationPolicy"]["releaseRevision"]
        assert released.startswith('"release-')
        assert released not in (current["releaseRevision"], changed["releaseRevision"])
        assert restored == dict(current, releaseRevision=released)
        assert restored["reason"] == "trained_from_nothing" and restored["reviewAllNormal"]
        back = api.get(endpoint).json()
        assert back.pop("settingsForecast") == dict(forecast, settingsRevision=revision())
        assert back == {key: value for key, value in result.items() if key != "settingsForecast"}


def test_pretrained_preset_uses_operator_cache_and_explicit_setting(tmp_path, monkeypatch):
    from backend.api.v2.training_options import starts_from_file
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path))
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    monkeypatch.setenv("TORCH_HOME", str(tmp_path))  # where the library of 정밀형 looks for its file
    light, fine = "efficientnet_b0", "efficientnet_b3"
    assert not starts_from_file(light)
    (tmp_path / "efficientnet_b0-0752-0e386130.pth").touch()
    assert not starts_from_file(light)  # an empty file is what a broken copy leaves
    (tmp_path / "efficientnet_b0-0752-0e386130.pth").write_bytes(b"weights")
    # R379: a file answers for its own model alone, and 1 means the same as no setting.
    for setting in (None, "1"):
        if setting:
            monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", setting)
        assert starts_from_file(light) and not starts_from_file(fine) and not starts_from_file("yolox_tiny")
    (tmp_path / "hub/checkpoints").mkdir(parents=True)
    (tmp_path / "hub/checkpoints/efficientnet_b3_rwightman-b3899882.pth").write_bytes(b"weights")
    (tmp_path / "efficientnet_b0-0752-0e386130.pth").unlink()
    assert starts_from_file(fine) and not starts_from_file(light)
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
    assert not starts_from_file(fine) and not starts_from_file(light)


def test_gpu_input_uses_training_box_scale():
    from backend.engine.getitune_adapter import detection_input_size
    train = {"images": [{"id": 1, "width": 1000, "height": 1000}],
             "annotations": [{"image_id": 1, "bbox": [40, 50, 4, 28]}]}
    assert detection_input_size(train, "cuda:0") == 640
    assert detection_input_size(train, "cpu") == 416
    train["annotations"][0]["bbox"] = [40, 50, 96, 96]
    assert detection_input_size(train, "cuda:0") == 416


def test_detection_exports_recall_checkpoint_and_limited_evaluation(unlearned_is_kept, tmp_path):  # noqa: F811
    import os
    import pytest
    from backend.tests.test_getitune_journey import live_daemon
    from spikes.getitune.benchmark_v2 import image, prepare

    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file():
        pytest.skip("GetiTune engine required")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        project = prepare(api, "detection", 12)
        base = f"/api/v2/projects/{project}"
        job = api.post(base + "/training", json={"speed": "fast", "confirmations": ["pretrained_required"]}).json()["id"]
        assert wait(api, project, job, timeout=300, while_moving=True)["state"] == "done"
        meta, = tmp_path.glob(f"projects/*/models/{job}/model_meta.json")
        assert json.loads(meta.read_text(encoding="utf-8"))["checkpoint_metric"] == "val/mar_100"
        result = api.get(base + f"/models/{job}/results").json()
        assert result["boxLimit"] == 100
        assert result["countsComplete"] == (result["truncatedPhotos"] == 0)
        if result["truncatedPhotos"]:
            assert "box_limit" in {w["code"] for w in result["qualityWarnings"]}
        pred = api.post(base + f"/models/{job}/predict", files={"file": ("p.png", image(15)[0])}).json()
        assert len(pred["boxes"]) <= result["boxLimit"]
        if pred["truncated"] or (not pred["boxes"] and not result["passEvidence"]["allowAutomaticPass"]):
            assert pred["verdict"] == "REVIEW"


def test_location_override_recounts_review_and_false_rejections():
    from backend.api.v2.verdict import detection_validation_policy
    rows = [(True, None, None), (True, .7, None), (False, .62, None), (False, .8, .65)]
    policy = detection_validation_policy(rows, .9)
    assert policy["selectedCounts"]["rejected"] == 1
    assert policy["selectedCounts"]["review"] == 2
    assert policy["counts"]["review"] == 4
    assert policy["passEvidence"]["allowAutomaticPass"] is False


def test_dense_budget_and_weight_pin(tmp_path):
    from backend.api.v2.training_options import dense_epochs
    from backend.engine.training_recipes import verified_dense_weights
    assert dense_epochs(56, "cuda:0") == 50
    assert dense_epochs(56, "cpu") == 18
    assert dense_epochs(1000, "cuda:0") == 10
    (tmp_path / "yolox_tiny_8x8.pth").write_bytes(b"other weights")
    with pytest.raises(ValueError, match="SHA-256"):
        verified_dense_weights("yolox_tiny", tmp_path)


def test_automatic_segmentation_tiling_covers_large_inputs():
    from backend.engine.segmentation_geometry import tile_geometry, windows

    recipe = dict(tileSize=256, tileOverlap=64, autoTile=True)
    assert tile_geometry(recipe, (720, 480)) == (256, 64)
    size = (8192, 5464)
    tile, overlap = tile_geometry(recipe, size)
    boxes = list(windows(size, tile, overlap))
    assert len(boxes) <= 64 and boxes[-1][2:] == size


def test_spatial_training_budget_scales_after_device_minimum():
    from backend.engine.getitune_adapter import dense_time_budget

    assert dense_time_budget(40, "cuda:0") == 600
    assert dense_time_budget(800, "cuda:0") == 4800
    assert dense_time_budget(40, "cpu") == 900
    assert dense_time_budget(800, "cpu") == 8000
