import io
import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from backend.api.v2.synthesis_options import Synthesis
from backend.engine.synthetic_defects import KINDS, synthesize, donors
from backend.tests.test_api_v2 import save_good_label, create, imported, photos, server
from backend.tests.training_end import require_done


@pytest.mark.parametrize("kind", KINDS)
def test_exact_native_mask(kind):
    source = np.full((42, 76, 3), 125, np.uint8)
    out, mask = synthesize(
        source, np.random.default_rng(52), kind, 21, 0.65, 0.7, 42, (3, 9, 41, 31)
    )
    assert np.array_equal(mask, np.any(out != source, axis=2))
    ys, xs = mask.nonzero()
    assert 3 <= xs.min() <= xs.max() < 41 and 9 <= ys.min() <= ys.max() < 31


def test_paste_requires_train_donor(tmp_path, capsys):
    options = Synthesis(mode="mixed", pasteFraction=1).model_dump()
    with pytest.raises(ValidationError):
        Synthesis(pasteFraction=0.1)
    with pytest.raises(ValidationError):
        Synthesis(size=[90, 2])
    recipe = dict(
        task="segmentation",
        rows=[["missing", "missing", "test"], ["absent", "absent", "val"]],
    )
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError, match="기증"):
        donors(recipe, options, rng)
    assert capsys.readouterr().out.strip() == "MODU_SYNTHESIS_FAILURE synthesis_no_donor"
    image = np.full((30, 30, 3), 120, np.uint8)
    donor = image.copy()
    donor[4:17, 4:17] = 32
    mask = np.any(donor != image, axis=2)
    result, exact = synthesize(image, rng, "spot", 15, 0.8, 1, 35, donor=(donor, mask))
    assert exact.any() and np.array_equal(exact, np.any(result != image, axis=2))


@pytest.mark.parametrize("corner", ["left", "right", "both", "none"])
def test_small_preview_keeps_the_mark_off_changed_pixels(corner):
    from backend.api.v2.synthetic_previews import _marked_preview

    source = np.full((64, 64, 3), 125, np.uint8)
    mask = np.zeros((64, 64), dtype=bool)
    if corner in ("left", "both"):
        mask[0:8, 0:24] = True
    if corner in ("right", "both"):
        mask[0:8, -24:] = True
    source[mask] = 72
    original = Image.fromarray(source)
    preview = _marked_preview(original, mask)
    assert np.array_equal(np.asarray(original), source)
    assert 240 <= preview.width == preview.height <= 960
    expected = np.asarray(original.resize(preview.size, Image.Resampling.NEAREST))
    drawn = np.any(np.asarray(preview) != expected, axis=2)
    assert drawn.any()
    changed = np.asarray(Image.fromarray(mask).resize(preview.size, Image.Resampling.NEAREST))
    assert not (drawn & changed).any()


def test_isolated_preview(server):
    _, api = server
    project = create(api)
    imported(api, project)
    original = photos(api, project)
    base = f"/api/v2/projects/{project}/synthetic"
    accepted = refused = 0
    for row in original["items"]:
        result = api.post(
            base, json=dict(photoId=row["id"], options=dict(size=[8, 12]))
        )
        if result.status_code == 422:
            refused += 1
            continue
        result.raise_for_status()
        data = result.json()
        assert data["synthetic"] and row["label"] == "OK"
        assert Image.open(io.BytesIO(api.get(data["maskUrl"]).content)).getbbox()
        assert api.get(data["previewUrl"]).content != api.get(data["imageUrl"]).content
        accepted += 1
    assert accepted and refused
    assert photos(api, project) == original
    job = api.post(
        base.rsplit("/", 1)[0] + "/imports",
        files=[
            ("files", ("renamed.png", api.get(data["imageUrl"]).content, "image/png"))
        ],
    )
    assert job.status_code == 422 and job.json()["code"] == "synthetic_only"
    assert photos(api, project) == original


@pytest.mark.parametrize(
    "model,mode", [("patch_resnet18", "syntheticOnly"), ("segnext_t", "mixed")]
)
def test_synthesis_model_record(tmp_path, model, mode):
    import json
    import os
    import zipfile
    from pathlib import Path
    from backend.tests.test_getitune_journey import live_daemon
    from backend.tests.test_api_v2_segmentation import sample
    from backend.tests.test_api_v2 import wait

    if not Path(
        os.environ.get("MODU_GETITUNE_PYTHON", "")
    ).is_file() or not os.environ.get("MODU_ANOMALY_WEIGHTS"):
        pytest.skip("isolated training environments required")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api, task="segmentation")
        base = f"/api/v2/projects/{pid}"
        files = []
        for i in range(20):
            image, ann = sample(i)
            if i % 2:
                obj = json.loads(ann[1][1])
                obj["shapes"] = []
                ann = ("files", (ann[1][0], json.dumps(obj), "application/json"))
                # A good photo shows no defect. With the square still in it nothing tells the two kinds apart, and the
                # product rightly keeps no such model: a matter of the order of the photos, which is new in every project.
                plain = io.BytesIO()
                Image.new("RGB", (96, 96), (20 + i, 25, 25)).save(plain, "PNG")
                image = ("files", (image[1][0], plain.getvalue(), "image/png"))
            files.extend((image, ann))
        job = api.post(base + "/imports", files=files)
        assert wait(api, pid, job.json()["id"])["state"] == "done"
        opts = dict(
            model=model,
            epochs=1,
            synthesis=dict(
                mode=mode, targetClass="pit", pasteFraction=float(mode == "mixed")
            ),
        )
        job = api.post(base + "/training", json=dict(advanced=opts, confirmations=["pretrained_required"]))
        assert job.status_code == 202, job.text
        done = wait(api, pid, job.json()["id"], timeout=360)
        require_done(done)
        url = base + "/models/" + done["modelId"]
        result = api.get(url + "/results")
        result.raise_for_status()
        counts = result.json()["synthesisCounts"]
        assert counts["syntheticDefects"] and counts["goodPhotos"]
        assert bool(counts["realDefectPhotos"]) == (mode == "mixed")
        assert bool(counts["pastedDefects"]) == (mode == "mixed")
        with zipfile.ZipFile(io.BytesIO(api.get(url + "/package").content)) as archive:
            assert (
                json.loads(archive.read("metadata.json"))["synthesisCounts"] == counts
            )


def test_good_only_patch_training(tmp_path):
    import os
    from backend.tests.test_getitune_journey import live_daemon
    from backend.tests.test_api_v2 import wait

    if not os.getenv("MODU_ANOMALY_WEIGHTS"):
        pytest.skip("approved weights required")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        imported(api, pid, labels=("OK",), per_label=12)
        job = api.post(
            base + "/training",
            json=dict(advanced=dict(model="patch_resnet18", epochs=1, synthesis={})),
        )
        assert job.status_code == 202, job.text
        done = wait(api, pid, job.json()["id"])
        require_done(done)
        result = api.get(base + "/models/" + done["modelId"] + "/results").json()
        assert result["synthesisCounts"]["syntheticDefects"] > 0
        assert result["synthesisCounts"]["realDefectPhotos"] == 0


def test_invisible_paste_never_adds_a_positive_label():
    from backend.engine.synthetic_defects import training_sample

    image = np.full((40, 40, 3), 128, np.uint8)
    mask = np.zeros((40, 40), bool)
    mask[12:21, 8:19] = True
    opts = Synthesis(
        mode="mixed", pasteFraction=1, size=[8, 15], orientation=[0, 0]
    ).model_dump()
    assert (
        training_sample(image, opts, np.random.default_rng(17), [(image, mask, 1)])
        is None
    )


def source_page(api, project, **options):
    response = api.post(
        f"/api/v2/projects/{project}/photo-search",
        json=dict(syntheticSources=True, **options),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_source_search_matches_every_generation_decision_without_changing_splits(server):
    _, api = server
    project = create(api)
    imported(api, project, per_label=18)
    path = f"/api/v2/projects/{project}"
    save_good_label(api, path, "OK").raise_for_status()
    before = photos(api, project)
    rows = []
    cursor = None
    while True:
        page = source_page(api, project, limit=5, cursor=cursor)
        assert page["matched"] == 18 and page["total"] == 36
        rows.extend(page["items"])
        cursor = page["nextCursor"]
        if not cursor:
            break
    assert [item["available"] for item in rows] == sorted(
        (item["available"] for item in rows), reverse=True
    )
    assert len(rows) == 18
    assert {item["id"] for item in rows} == {
        item["id"] for item in before["items"] if item["label"] == "OK"
    }
    available = sum(item["available"] for item in rows)
    assert 0 < available < len(rows)
    assert page["synthetic"] == dict(
        good=18, available=available, normalRequired=False
    )
    for item in rows:
        response = api.post(
            path + "/synthetic",
            json=dict(photoId=item["id"], options=dict(size=[8, 12])),
        )
        if item["available"]:
            assert response.status_code == 200, response.text
            assert response.json()["sourcePhotoId"] == item["id"]
        else:
            assert response.status_code == 422 and response.json()["code"] == "held_out_photo"
    assert photos(api, project) == before
    match = source_page(api, project, filter=dict(q=rows[-1]["name"].lower()))
    assert match["matched"] == 1 and match["items"] == [rows[-1]]
    assert match["synthetic"] == dict(good=18, available=0, normalRequired=False)
    assert not source_page(api, project, filter=dict(q="no-match"))["items"]
    save_good_label(api, path, None).raise_for_status()
    empty = source_page(api, project)
    assert not empty["items"] and empty["synthetic"]["normalRequired"]
    refused = api.post(path + "/synthetic", json=dict(photoId=rows[0]["id"], options={}))
    assert refused.status_code == 422 and refused.json()["code"] == "good_photo_required"


def test_source_selection_covers_photos_outside_the_board_and_protects_old_holdouts(server):
    app, api = server
    from backend.api.v2 import store
    from backend.tests.test_v2_photo_organize import scoped

    project = create(api)
    imported(api, project, labels=("OK",), per_label=164)
    path = f"/api/v2/projects/{project}"
    save_good_label(api, path, "OK").raise_for_status()
    catalogue = scoped(app, project)
    with store.transaction(catalogue) as state:
        state["customSplit"] = dict(ratios=[0.8, 0.1, 0.1], seed=713)
    originals = photos(api, project, limit=500)["items"]
    earlier = {p["id"] for p in originals if p["split"] in ("val", "test")}
    assert earlier
    start = source_page(api, project, limit=120)
    end = source_page(api, project, limit=120, cursor=start["nextCursor"])
    assert len(start["items"]) == 120 and len(end["items"]) == 44
    assert end["nextCursor"] is None
    items = start["items"] + end["items"]
    assert len({r["id"] for r in items}) == 164
    assert not any(r["available"] for r in items if r["id"] in earlier)
    outside = next(r for r in items[60:] if r["available"])
    result = api.post(path + "/synthetic", json=dict(photoId=outside["id"], options={}))
    assert result.status_code == 200 and result.json()["sourcePhotoId"] == outside["id"]
    assert photos(api, project, limit=500)["items"] == originals


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_only_confirmed_empty_dense_photos_can_be_sources(server, task):
    app, api = server
    from backend.api.v2 import store
    from backend.tests.test_api_v2 import png, wait
    from backend.tests.test_v2_photo_organize import scoped

    project = create(api, task=task)
    path = f"/api/v2/projects/{project}"
    result = api.post(path + "/imports", files=[
        ("files", (f"image-{i}.png", png(dot=i), "image/png")) for i in range(16)
    ])
    assert wait(api, project, result.json()["id"])["state"] == "done"
    with store.transaction(scoped(app, project)) as state:
        state["labels"] = ["mark"]
        for photo in state["photos"].values():
            i = int(photo["file"].split("-")[-1].split(".")[0])
            photo["reviewed"] = i != 0
            if task == "detection":
                photo["boxes"] = [] if i < 12 else [dict(id="box", cls="mark", x=2, y=2, w=5, h=5)]
            else:
                photo["defectPixels"] = {} if i < 12 else dict(mark=25)
    page = source_page(api, project)
    assert page["matched"] == page["synthetic"]["good"] == 11
    assert page["synthetic"]["available"] > 0
    assert {p["name"] for p in page["items"]} == {f"image-{i}.png" for i in range(1, 12)}
    for item in page["items"]:
        result = api.post(path + "/synthetic", json=dict(photoId=item["id"], options={}))
        assert result.status_code == (200 if item["available"] else 422)
        if not item["available"]:
            assert result.json()["code"] == "held_out_photo"
