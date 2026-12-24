import io
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import pytest

from backend.tests.evaluation_record import named_by_the_engine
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


def assert_reserved(response):
    assert response.status_code == 422, response.text[:500]
    assert response.json()["code"] == "reserved_mask_class"
    assert "background" in response.json()["message"]


def test_reserved_mask_name_does_not_forbid_other_label_spellings_or_tasks(server):
    _, api = server
    pid = create(api, "영역 이름", "segmentation")
    path = f"/api/v2/projects/{pid}/labels"
    assert_reserved(api.post(path, json={"name": " background "}))
    api.post(path, json={"name": "배경"}).raise_for_status()
    assert_reserved(api.patch(path + "/배경", json={"name": "background"}))
    api.patch(path + "/배경", json={"name": "Background"}).raise_for_status()
    for task in ("classification", "detection"):
        other = create(api, task, task)
        api.post(f"/api/v2/projects/{other}/labels", json={"name": "background"}).raise_for_status()


def test_reserved_mask_name_can_be_corrected_at_preview_before_import(server):
    from backend.tests.test_api_v2_label_exchange import upload

    _, api = server
    pid = create(api, "영역 가져오기", "segmentation")
    path = f"/api/v2/projects/{pid}"
    files = sample(1)
    _, (name, data, mime) = files[-1]
    files[-1] = ("files", (name, data.replace("pit", "background"), mime))
    assert_reserved(api.post(path + "/imports", files=files))
    entries = [(name, data) for _, (name, data, _) in files]

    def apply(**options):
        report = upload(api, pid, entries, **options).json()["preview"]
        return api.post(path + "/label-imports/apply", json=dict(options, previewToken=report["previewToken"]))

    opts = dict(format="labelme", reviewed=True)
    assert_reserved(apply(**opts))
    assert api.get(path + "/photos").json()["items"] == []
    apply(**opts, mapping={"background": "얼룩"}).raise_for_status()
    photo, = api.get(path + "/photos").json()["items"]
    assert photo["defectPixels"] == {"얼룩": 35 * 35}


def test_reserved_mask_name_in_old_catalogue_blocks_training_until_renamed(server):
    from backend.api.v2 import photo_pages

    app, api = server
    pid = create(api, "기존 영역", "segmentation")
    path = f"/api/v2/projects/{pid}"
    files = [item for i in range(12) for item in sample(i)]
    job = api.post(path + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    before = api.get(path + "/photos").json()
    assert before["counts"]["ready"]
    masks = {p["id"]: api.get(p["maskUrl"]).content for p in before["items"]}
    folder, = Path(app.state.project_dir).glob(f"*-{pid}")
    project = {"project_dir": str(folder), "task": "segmentation", "id": pid}
    # A previous release accepted this name and cached a successful readiness check.
    with photo_pages.connection(project) as db:
        params = ('"pit"', '"background"')
        db.execute("UPDATE photos SET body=replace(body,?,?)", params)
        db.execute("UPDATE meta SET body=replace(body,?,?), counts=replace(counts,?,?)", params * 2)
    for endpoint in ("/photos", "/photos/counts"):
        counts = api.get(path + endpoint).json()["counts"]
        assert not counts["ready"] and counts["code"] == "reserved_mask_class"
        assert "background" in counts["reason"]
    for endpoint in ("/training/preflight", "/training/estimate", "/training"):
        assert_reserved(api.post(path + endpoint, json={}))
    assert_reserved(api.post(path + "/training", json={"candidateBudget": 2}))
    api.patch(path + "/labels/background", json={"name": "얼룩"}).raise_for_status()
    after = api.get(path + "/photos").json()
    assert after["counts"]["ready"] and after["counts"]["photosPerClass"] == {"얼룩": 12}
    assert {p["id"]: api.get(p["maskUrl"]).content for p in after["items"]} == masks
    assert all(p["defectPixels"] == {"얼룩": 35 * 35} for p in after["items"])
    synthesis = dict(mode="mixed", targetClass="background")
    assert_reserved(api.post(path + "/training/preflight", json={"advanced": {"synthesis": synthesis}}))


def test_masks(server):
    _, api = server
    pid = create(api, "마스크", "segmentation")
    path = f"/api/v2/projects/{pid}"
    job = api.post(path + "/imports", files=sample(1)).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    (photo,) = api.get(path + "/photos").json()["items"]
    mask = photo["maskUrl"]
    assert photo["reviewed"] and photo["maskClasses"] == ["pit"]
    assert photo["defectPixels"] == {"pit": 35 * 35}
    assert np.asarray(Image.open(io.BytesIO(api.get(mask).content)))[20, 20] == 1
    body = dict(
        revision=0,
        reviewed=True,
        strokes=[dict(kind="brush", cls="pit", points=[[80, 80]], diameter=3)],
    )
    changed = api.put(mask, json=body)
    changed.raise_for_status()
    pixels = changed.json()["photo"]["defectPixels"]
    assert pixels == api.get(path + "/photos").json()["items"][0]["defectPixels"]
    # The default edit starts from an empty mask. Only the brush tip remains.
    assert pixels == {"pit": 9}
    assert api.put(mask, json=body).status_code == 409
    assert api.get(mask, params={"expectedRevision": 0}).status_code == 409
    assert api.get(mask, params={"expectedRevision": 1}).status_code == 200
    assert api.get(mask + "/labelme", params={"expectedRevision": 0}).status_code == 409
    assert api.get(mask + "/labelme", params={"expectedRevision": 1}).status_code == 200
    assert np.asarray(Image.open(io.BytesIO(api.get(mask).content)))[80, 80] == 1
    assert api.put(mask, json=dict(revision=1, reviewed=True, strokes=[])).json()[
        "counts"
    ]["photosPerClass"] == {"pit": 0}
    (erased,) = api.get(path + "/photos").json()["items"]
    assert erased["defectPixels"] == {}
    row = next(p for p in api.get("/api/v2/home").json()["items"] if p["projectId"] == pid)
    assert (row["stage"], row["nextAction"]) == ("labels", "label_photos")


def test_evidence_mask_uses_saved_pixels_and_the_photo_palette_after_relabelling(server):
    from backend.api.v2 import model_manifests, store

    app, api = server
    pid = create(api, "검증 사진", "segmentation")
    path = f"/api/v2/projects/{pid}"
    job = api.post(path + "/imports", files=sample(1)).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    photo, = api.get(path + "/photos").json()["items"]
    original = api.get(photo["maskUrl"]).content
    folder, = Path(app.state.project_dir).glob(f"*-{pid}")
    project = {"project_dir": str(folder), "task": "segmentation"}
    with store.transaction(project) as state:
        digest = model_manifests.freeze(project, state, {})
        store.add_job(state, "saved", "training", manifestDigest=digest)
    api.put(photo["maskUrl"], json={"revision": 0, "reviewed": True, "strokes": []}).raise_for_status()
    assert api.get(photo["maskUrl"]).content != original
    url = path + "/models/saved/evidence/photos/" + photo["id"] + "/mask"
    saved = api.get(url)
    assert saved.status_code == 200 and saved.content == original
    assert saved.headers["content-type"] == "image/png"
    assert "no-store" in saved.headers["cache-control"]
    assert api.get(url.replace("/saved/", "/missing/")).status_code == 404
    result = {"photos": [{"photoId": photo["id"], "maskClasses": ["chip", "pit"]}]}
    row, = model_manifests.evaluation_labels(project, digest, result)["photos"]
    assert row["truthMaskClasses"] == ["pit"] and row["maskClasses"] == ["chip", "pit"]
    assert "truthMaskClasses" not in result["photos"][0]
    with store.edit_job(project, "saved") as entry:
        entry["deletedAt"] = 1
    assert api.get(url).status_code == 404


def test_background_only_is_a_miss():
    from backend.engine.segmentation_runtime import compare

    truth = np.eye(12, dtype=np.uint8)
    counts = compare(truth, truth * 0, ["background", "pit"], truth * 0)["perClass"][
        "pit"
    ]
    assert counts["missed"] == 1 and counts["found"] == 0


def test_engine_journey(daemon, tmp_path):
    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file():
        pytest.skip("MODU_GETITUNE_PYTHON isolated engine unavailable")
    api, first = daemon()
    pid = create(api, "분할 학습", "segmentation")
    path = f"/api/v2/projects/{pid}"
    files = [item for i in range(20) for item in sample(i)]
    job = api.post(path + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    started = api.post(path + "/training", json={"speed": "fast", "confirmations": ["pretrained_required"]})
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
    job = wait(api, pid, started.json()["id"], timeout=480, while_moving=True)
    assert job["state"] == "done", job
    model = path + "/models/" + job["modelId"]
    result = api.get(model + "/results").json()
    named_by_the_engine(tmp_path, job["modelId"], result)
    weights = result["pretrainedWeights"]
    assert weights["used"] == result["trainingOptions"]["pretrained"]
    assert weights["reason"] in ((None,) if weights["used"] else ("file_missing", "hash_mismatch", "disabled", "server_disabled"))
    model_record = next(row for row in api.get(path + "/models").json()["items"] if row["id"] == job["modelId"])
    assert model_record["pretrainedWeights"] == weights
    assert result["perClass"]["pit"]["found"] > 0, result
    val = [photo for photo in result["photos"] if photo["split"] == "val" and photo["defective"]]
    assert result["validationRecall"]["photo"]["total"] == len(val)
    assert result["validationRecall"]["photo"]["hit"] == sum(bool(photo["foundRegions"]) for photo in val)
    facts = result["evaluationFacts"]
    assert facts["total"] == sum(photo["split"] == "val" for photo in result["photos"])
    assert facts["missed"] == len(val) - result["validationRecall"]["photo"]["hit"]
    routing = api.get(model + "/routing-forecast")
    routing.raise_for_status()
    stored = routing.json()["stored"]
    assert stored["split"] == "val" and stored["defects"] == len(val)
    assert stored["missed"] == facts["missed"] and stored["missedLocations"] == facts["missedLocations"]
    assert not stored["met"] and routing.json()["held"]
    assert model_record["metrics"]["val"]["total"] == facts["total"]
    assert model_record["metrics"]["val"]["missed"] == facts["missed"]
    preview = api.get(model + "/designation-preview")
    assert preview.status_code == 200, preview.text
    assert preview.json()["candidate"] == facts
    # 첫 화면의 다음 할 일은 엔진이 저장한 평가 파일에서 결과 화면과 같은 판단을 읽는다
    recall = result["validationRecall"]
    located = recall["object"]
    forbidden = (
        (not weights["used"] and weights["reason"] in ("file_missing", "server_disabled"))
        or (located["total"] and located["hit"] <= located["total"] * .1)
        or (recall["photo"]["total"] and recall["photo"]["rate"] < .7)
    )
    card = next(item for item in api.get("/api/v2/home").json()["items"] if item["projectId"] == pid)
    assert card["nextAction"] == ("retrain_model" if forbidden else "start_inspection"), (card, recall, weights)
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
        assert json.loads(external) == {
            "regions": pred["regions"], "verdict": pred["verdict"],
            "trial": True, "trialNotice": "비운영 검사 · 현장 판정 아님",
        }
    again = api.post(path + "/training", json={"speed": "precise", "confirmations": ["pretrained_required"]}).json()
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
    started = api.post(path + "/training", json={"confirmations": ["pretrained_required"]})
    assert started.status_code == 202, started.text
    job = wait(api, pid, started.json()["id"], timeout=480, while_moving=True)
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


@pytest.mark.parametrize("diameter", (1, 2, 3, 6, 15))
def test_brush_tip_matches_the_displayed_circle_and_eraser_at_an_edge(diameter):
    from backend.api.v2.mask_strokes import brush

    mask = Image.new("L", (32, 32))
    for x, y in ((16, 16), (0, 0), (31, 31)):
        brush(mask, [(x, y)], diameter, 2)
        rows, cols = np.indices((32, 32))
        offset = 0 if diameter % 2 else 0.5
        inside = (rows - y + offset)**2 + (cols - x + offset)**2 <= (diameter / 2)**2 + 0.25
        np.testing.assert_array_equal(np.asarray(mask), inside * 2)
        brush(mask, [(x, y)], diameter, 0)
        assert mask.getbbox() is None


def test_erase_last_area_needs_explicit_good_confirmation(server):
    _, api = server
    pid = create(api, "마지막 영역", "segmentation")
    path = f"/api/v2/projects/{pid}"
    job = api.post(path + "/imports", files=sample(1)).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    photo, = api.get(path + "/photos").json()["items"]
    stroke = dict(kind="brush", cls="pit", points=[[80, 80]], diameter=3)
    added = api.put(photo["maskUrl"], json=dict(
        revision=photo["revision"], base="current", reviewed=True, strokes=[stroke],
    )).json()["photo"]
    assert added["defectPixels"] == {"pit": 35 * 35 + 9}
    erase = dict(kind="rectangle", cls=None, points=[[0, 0], [95, 95]])
    body = dict(revision=added["revision"], base="current", reviewed=True, strokes=[erase])
    removed = api.put(photo["maskUrl"], json=body).json()
    assert removed["photo"]["defectPixels"] == {}
    assert removed["photo"]["reviewed"] is False
    assert removed["counts"]["roleCounts"] == dict(good=0, defect=0, unreviewed=1)
    saved = api.put(photo["maskUrl"], json={
        **body, "revision": removed["photo"]["revision"], "strokes": []
    }).json()
    assert saved["photo"]["reviewed"] is True
    assert saved["photo"]["defectPixels"] == {}
    assert saved["counts"]["roleCounts"] == dict(good=1, defect=0, unreviewed=0)
