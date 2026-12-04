import io
import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from backend.api.v2.synthesis_options import Synthesis
from backend.engine.synthetic_defects import KINDS, synthesize, donors
from backend.tests.test_api_v2 import create, imported, photos, server


@pytest.mark.parametrize("kind", KINDS)
def test_exact_native_mask(kind):
    source = np.full((42, 76, 3), 125, np.uint8)
    out, mask = synthesize(
        source, np.random.default_rng(52), kind, 21, 0.65, 0.7, 42, (3, 9, 41, 31)
    )
    assert np.array_equal(mask, np.any(out != source, axis=2))
    ys, xs = mask.nonzero()
    assert 3 <= xs.min() <= xs.max() < 41 and 9 <= ys.min() <= ys.max() < 31


def test_paste_requires_train_donor(tmp_path):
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
    image = np.full((30, 30, 3), 120, np.uint8)
    donor = image.copy()
    donor[4:17, 4:17] = 32
    mask = np.any(donor != image, axis=2)
    result, exact = synthesize(image, rng, "spot", 15, 0.8, 1, 35, donor=(donor, mask))
    assert exact.any() and np.array_equal(exact, np.any(result != image, axis=2))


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
        job = api.post(base + "/training", json=dict(advanced=opts))
        assert job.status_code == 202, job.text
        done = wait(api, pid, job.json()["id"], timeout=360)
        assert done["state"] == "done", done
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
        assert done["state"] == "done", done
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
