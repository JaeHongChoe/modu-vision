import io
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import pytest

from backend.tests.test_api_v2 import create, server, wait
from backend.tests.test_getitune_journey import daemon


def sample(i):
    im = Image.new("RGB", (96, 96), (20 + i, 25, 25))
    x, y = 12 + i % 14 * 2, 15 + i % 10
    draw = ImageDraw.Draw(im)
    points = [(x, y), (x + 34, y), (x + 34, y + 34), (x, y + 34)]
    draw.polygon(points, (230, 50, 25))
    out = io.BytesIO()
    im.save(out, "PNG")
    name = f"{i}.png"
    data = dict(
        imageWidth=96,
        imageHeight=96,
        imagePath=name,
        shapes=[dict(label="pit", points=points, shape_type="polygon")],
    )
    return [
        ("files", (name, out.getvalue(), "image/png")),
        ("files", (f"{i}.json", json.dumps(data), "application/json")),
    ]


def test_masks(server):
    _, api = server
    pid = create(api, "마스크", "segmentation")
    path = f"/api/v2/projects/{pid}"
    job = api.post(path + "/imports", files=sample(1)).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    (photo,) = api.get(path + "/photos").json()["items"]
    mask = photo["maskUrl"]
    assert photo["reviewed"] and photo["maskClasses"] == ["pit"]
    assert np.asarray(Image.open(io.BytesIO(api.get(mask).content)))[20, 20] == 1
    body = dict(
        revision=0,
        reviewed=True,
        strokes=[dict(kind="brush", cls="pit", points=[[80, 80]], diameter=3)],
    )
    api.put(mask, json=body).raise_for_status()
    assert api.put(mask, json=body).status_code == 409
    assert np.asarray(Image.open(io.BytesIO(api.get(mask).content)))[80, 80] == 1
    assert api.put(mask, json=dict(revision=1, reviewed=True, strokes=[])).json()[
        "counts"
    ]["photosPerClass"] == {"pit": 0}


def test_background_only_is_a_miss():
    from backend.engine.segmentation_runtime import compare

    truth = np.eye(12, dtype=np.uint8)
    counts = compare(truth, truth * 0, ["background", "pit"], truth * 0)["perClass"][
        "pit"
    ]
    assert counts["missed"] == 1 and counts["found"] == 0


def test_engine_journey(daemon):
    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file():
        pytest.skip("MODU_GETITUNE_PYTHON isolated engine unavailable")
    api, first = daemon()
    pid = create(api, "분할 학습", "segmentation")
    path = f"/api/v2/projects/{pid}"
    files = [item for i in range(20) for item in sample(i)]
    job = api.post(path + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    started = api.post(path + "/training", json={"speed": "fast"})
    assert started.status_code == 202, started.text
    wait(
        api,
        pid,
        started.json()["id"],
        condition=lambda j: j["stage"] in ("training", "finishing"),
    )
    first.kill()
    first.wait(timeout=10)
    api, _ = daemon()
    job = wait(api, pid, started.json()["id"], timeout=480)
    assert job["state"] == "done", job
    model = path + "/models/" + job["modelId"]
    result = api.get(model + "/results").json()
    weights = result["pretrainedWeights"]
    assert weights["used"] == result["trainingOptions"]["pretrained"]
    assert weights["reason"] in ((None,) if weights["used"] else ("file_missing", "hash_mismatch", "disabled"))
    model_record = next(row for row in api.get(path + "/models").json()["items"] if row["id"] == job["modelId"])
    assert model_record["pretrainedWeights"] == weights
    assert result["perClass"]["pit"]["found"] > 0, result
    val = [photo for photo in result["photos"] if photo["split"] == "val" and photo["defective"]]
    assert result["validationRecall"]["photo"]["total"] == len(val)
    assert result["validationRecall"]["photo"]["hit"] == sum(bool(photo["foundRegions"]) for photo in val)
    row = next(r for r in result["photos"] if r["foundRegions"])
    assert (row["width"], row["height"], row["maskClasses"]) == (96, 96, ["pit"])
    overlay = api.get(row["predictionUrl"])
    assert overlay.status_code == 200 and overlay.content.startswith(b"\x89PNG")
    assert api.get(row["predictionUrl"].rsplit("/", 1)[0] + "/" + "0" * 64).status_code == 404
    pred = api.post(model + "/predict", files={"file": sample(0)[0][1]}).json()
    assert pred["regions"] and pred["verdict"] in ("REVIEW", "NG")
    assert Image.open(io.BytesIO(api.get(pred["overlayUrl"]).content)).size == (96, 96)

    import subprocess
    import sys
    import zipfile
    from tempfile import TemporaryDirectory

    package = api.get(model + "/package")
    assert package.status_code == 200, package.text[:150]
    with TemporaryDirectory() as directory:
        with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
            archive.extractall(directory)
        (Path(directory) / "photo.png").write_bytes(sample(0)[0][1][1])
        external = subprocess.check_output([sys.executable, "predict.py", "photo.png"],
                                           cwd=directory, encoding="utf-8", timeout=60)
        assert json.loads(external) == {k: pred[k] for k in ("regions", "verdict")}
    again = api.post(path + "/training", json={"speed": "precise"}).json()
    api.post(path + "/jobs/" + again["id"] + "/cancel").raise_for_status()
    assert wait(api, pid, again["id"])["state"] == "stopped"


@pytest.mark.skipif(os.getenv("MODU_V2_SEGMENTATION_GPU_SMOKE") != "1",
                    reason="requires an explicitly selected free CUDA GPU and the CUDA GetiTune interpreter")
def test_default_gpu_admission_and_training(daemon):
    api, _ = daemon(device="cuda:0")
    pid = create(api, "기본 GPU 분할", "segmentation")
    path = f"/api/v2/projects/{pid}"
    files = []
    for i in range(20):
        # Two-pixel-wide labelled defects force the automatic recipe to select 512.
        picture = Image.new("RGB", (192, 192), (20 + i, 25, 25))
        x = 10 + i
        points = [[x, 30], [x + 1, 30], [x + 1, 135], [x, 135]]
        ImageDraw.Draw(picture).polygon([tuple(p) for p in points], fill=(230, 50, 25))
        out = io.BytesIO()
        picture.save(out, format="PNG")
        annotation = dict(imageWidth=192, imageHeight=192, imagePath=f"{i}.png",
                          shapes=[dict(label="pit", points=points, shape_type="polygon")])
        files.extend([("files", (f"{i}.png", out.getvalue(), "image/png")),
                      ("files", (f"{i}.json", json.dumps(annotation), "application/json"))])
    job = api.post(path + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    preflight = api.post(path + "/training/preflight", json={})
    assert preflight.ok and preflight.json()["status"] == "fits", preflight.text
    print(preflight.json())
    started = api.post(path + "/training", json={})
    assert started.status_code == 202, started.text
    job = wait(api, pid, started.json()["id"], timeout=480)
    assert job["state"] == "done", job
    print({k: job.get(k) for k in ("state", "device", "epoch", "epochs", "elapsedSeconds")})
    result = api.get(path + "/models/" + job["id"] + "/results")
    assert result.ok, result.text


def test_default_mask_split_keeps_part_groups_and_all_classes_in_training():
    from backend.api.v2.detection import assign_splits

    photos = [(str(i), {"sha256": str(i), "groupKey": str(i // 2),
                        "defectPixels": {"rare": 3} if i == 0 else {"common": 10}})
              for i in range(12)]
    assign_splits(photos, masks=True)
    assert {p["split"] for _, p in photos} == {"train", "val"}
    assert {c for _, p in photos if p["split"] == "train" for c in p["defectPixels"]} == {"rare", "common"}
    for i in range(0, len(photos), 2):
        assert photos[i][1]["split"] == photos[i + 1][1]["split"]
    custom = {key: "test" if int(key) < 2 else "train" for key, _ in photos}
    assign_splits(photos, custom, masks=True)
    assert {key: p["split"] for key, p in photos} == custom
