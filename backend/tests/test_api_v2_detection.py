import io

from PIL import Image

from backend.tests.evaluation_record import named_by_the_engine
from backend.tests.test_api_v2 import create, server, wait
from backend.tests.test_getitune_journey import daemon, unlearned_is_kept


def test_detection_edits(server):
    _, api = server
    project = create(api, "위치 검사", "detection")
    path = f"/api/v2/projects/{project}"
    image = io.BytesIO()
    Image.new("RGB", (321, 123)).save(image, "PNG")
    response = api.post(
        path + "/imports",
        files={"files": ("sample.png", image.getvalue())},
        data={"relativePaths": "incoming/sample.png"},
    )
    assert response.status_code == 202, response.text
    assert wait(api, project, response.json()["id"])["state"] == "done"
    data = api.get(path + "/photos").json()
    (photo,) = data["items"]
    assert (photo["width"], photo["height"], photo["reviewed"]) == (321, 123, False)
    assert data["counts"]["boxesPerClass"] == {}
    api.post(path + "/labels", json={"name": "scratch"}).raise_for_status()
    annotation = path + "/photos/" + photo["id"] + "/annotation"
    box = dict(id="one", cls="scratch", x=300, y=110, w=21, h=13)
    body = dict(revision=0, reviewed=True, boxes=[box])
    assert (
        api.put(annotation, json={**body, "boxes": [{**box, "h": 14}]}).status_code
        == 422
    )
    saved = api.put(annotation, json=body)
    assert saved.json()["counts"]["boxesPerClass"] == {"scratch": 1}
    assert api.put(annotation, json=body).status_code == 409
    api.patch(path + "/labels/scratch", json={"name": "mark"}).raise_for_status()
    assert api.delete(path + "/labels/mark").status_code == 409
    clear = api.put(annotation, json=dict(revision=2, reviewed=True, boxes=[]))
    assert clear.json()["counts"]["reviewed"] == 1
    row = next(p for p in api.get("/api/v2/home").json()["items"] if p["projectId"] == project)
    assert (row["stage"], row["nextAction"]) == ("labels", "label_photos")
    api.delete(path + "/labels/mark").raise_for_status()


def test_cpu_journey(unlearned_is_kept, daemon, tmp_path):
    import os
    from pathlib import Path
    import pytest

    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file():
        pytest.skip(
            "MODU_GETITUNE_PYTHON is not configured with the isolated GetiTune interpreter"
        )
    api, first = daemon()
    pid = create(api, "실제 검출 학습", "detection")
    base = f"/api/v2/projects/{pid}"
    files = []
    for i in range(12):
        buf = io.BytesIO()
        Image.new("RGB", (241 + i, 121), (100 + i, 0, 130)).save(buf, "PNG")
        files.append(("files", (f"{i}.png", buf.getvalue(), "image/png")))
    api.post(base + "/labels", json={"name": "pit"}).raise_for_status()
    job = api.post(base + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    for i, p in enumerate(api.get(base + "/photos").json()["items"]):
        body = dict(
            revision=0,
            reviewed=True,
            boxes=[dict(id="one", cls="pit", x=45, y=30, w=30, h=20)] if i % 4 else [],
        )
        api.put(
            base + "/photos/" + p["id"] + "/annotation", json=body
        ).raise_for_status()
    refused = api.post(base + "/training", json={"speed": "fast"})
    assert refused.status_code == 409 and refused.json()["code"] == "confirmation_required", refused.text
    started = api.post(base + "/training", json={"speed": "fast", "confirmations": ["pretrained_required"]})
    assert started.status_code == 202, started.text
    job_id = started.json()["id"]
    active = wait(api, pid, job_id, condition=lambda job: job["stage"] in ("training", "finishing"))
    assert active["state"] == "running"
    first.kill()
    first.wait(timeout=10)
    api, _ = daemon()
    job = wait(api, pid, job_id, timeout=300, while_moving=True)
    assert job["state"] == "done", job
    assert job["stage"] == "done" and job["engineStage"] and job["elapsedSeconds"] > 0
    model = base + "/models/" + job["modelId"]
    results = api.get(model + "/results").json()
    named_by_the_engine(tmp_path, job["modelId"], results)
    weights = results["pretrainedWeights"]
    assert weights["used"] == results["trainingOptions"]["pretrained"]
    assert weights["reason"] in ((None,) if weights["used"] else ("file_missing", "hash_mismatch", "disabled", "server_disabled"))
    model_record = next(row for row in api.get(base + "/models").json()["items"] if row["id"] == job["modelId"])
    assert model_record["pretrainedWeights"] == weights
    assert results["split"] == "val" and "pit" in results["perClass"], results
    photo = results["validationRecall"]["photo"]
    assert photo["hit"] == results["photosWithMatchedDefect"]
    assert photo["total"] == results["defectivePhotos"]
    objects = results["validationRecall"]["object"]
    counts = results["perClass"]["pit"]
    assert objects["hit"] == counts["found"]
    assert objects["total"] == counts["found"] + counts["missed"]
    judged = api.post(model + "/predict", files={"file": files[0][1]}).json()
    # A detector trained a moment ago has no field evidence and unverified localization: finding nothing is not
    # a pass, and a found box is a reject or goes to a person.
    if judged["boxes"]:
        assert judged["verdict"] in ("NG", "REVIEW"), judged
    else:
        assert (judged["verdict"], judged["reason"]) == ("REVIEW", "unverified_empty_detection"), judged
    from backend.tests.inspection_checks import verify_inspection_package
    verify_inspection_package(api,base,job["modelId"], tmp_path, judged,files[0][1][1])
    run = api.get(base + "/inspections").json()["items"][0]["id"]
    inspected = api.get(f"{base}/inspections/{run}/photos").json()["items"][0]
    assert (inspected["verdict"], inspected["reason"]) == (judged["verdict"], judged["reason"])
    job = api.post(base + "/training", json={"speed": "precise", "confirmations": ["pretrained_required"]}).json()
    api.post(base + "/jobs/" + job["id"] + "/cancel").raise_for_status()
    assert wait(api, pid, job["id"])["state"] == "stopped"


def test_mapping_nms_and_padding_on_large_rectangular_photo():
    from types import SimpleNamespace
    import numpy as np
    import pytest
    from backend.engine.getitune_detection import Detector

    # Width scales to 416, height rounds from 110.115 to 110.
    image = Image.new("RGB", (8111, 2147))

    class Outputs:
        def get_inputs(self):
            return [SimpleNamespace(name="image")]

        def run(self, names, feed):
            assert feed["image"].shape == (1, 3, 416, 416)
            candidates = [
                [104, 27.5, 312, 82.5, 0.9],
                [104, 27.5, 312, 82.5, 0.8],
                [104, 27.5, 312, 82.5, 0.7],
                [0, 110, 100, 400, 0.6],
            ]
            return np.array([candidates]), np.array([[0, 0, 1, 0]])

    model = object.__new__(Detector)
    model.meta = dict(
        input_size=[416, 416],
        mean=[0, 0, 0],
        std=[1, 1, 1],
        pad=114,
        classes=["a", "b"],
        score_floor=0.01,
        nms_iou=0.65,
    )
    model.session = Outputs()
    boxes = model.predict(image)
    assert [b["cls"] for b in boxes] == ["a", "b"]
    for b in boxes:
        assert [b[k] for k in ("x", "y", "w", "h")] == pytest.approx(
            [8111 / 4, 2147 / 4, 8111 / 2, 2147 / 2]
        )


def test_evaluation_matches_once_per_class(tmp_path):
    import json
    from backend.engine.getitune_detection import Detector
    from backend.api.v2.verdict import detection_verdict

    source = tmp_path / "v2"
    source.mkdir()
    image = source / "rect.png"
    Image.new("RGB", (80, 40)).save(image)
    model = object.__new__(Detector)
    model.root = tmp_path
    model.project = dict(project_dir=str(tmp_path))
    model.meta = dict(classes=["a", "b"], confidence=0.5)
    rows = [
        [
            str(image),
            [[0, 0, 40, 20, 0], [60, 10, 75, 20, 1]],
            "val",
            "photo",
            "rect.png",
        ]
    ]
    (tmp_path / "getitune-input.json").write_text(json.dumps(dict(rows=rows)))
    b = dict(cls="a", x=0, y=0, w=20, h=20, confidence=0.75)
    model.predict = lambda im: [b, {**b, "confidence": 0.65}]
    result = model.evaluate()
    assert result["perClass"] == {
        "a": {"found": 1, "false": 1, "missed": 0},
        "b": {"found": 0, "false": 0, "missed": 1},
    }
    (mistake,) = result["mistakes"]
    assert mistake["missed"] == [dict(cls="b", x=60, y=10, w=15, h=10, confidence=None)]
    assert mistake["false"] == [{**b, "confidence": 0.65}]
    assert detection_verdict([b], 0.75) == "NG"
    assert detection_verdict([b], 0.8) == "REVIEW"
    assert detection_verdict([], 0.6) == "OK"


def test_imported_unreviewed_boxes_do_not_unlock_training_or_count_as_evidence(server):
    import json
    from pathlib import Path

    from backend.api.v2 import photo_pages
    from backend.tests.test_api_v2 import png
    from backend.tests.test_api_v2_label_exchange import upload

    app, api = server
    pid = create(api, "미확인과 학습 구분", "detection")
    base = "/api/v2/projects/" + pid
    files = [("files", (f"{i}.png", png(dot=i))) for i in range(10)]
    job = api.post(base + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    for p in api.get(base + "/photos").json()["items"]:
        api.put(base + "/photos/" + p["id"] + "/annotation",
                json=dict(revision=0, reviewed=True, boxes=[])).raise_for_status()

    options = dict(format="yolo", reviewed=False)
    entries = [("images/a.png", png(dot=20)), ("classes.txt", b"pit"), ("labels/a.txt", b"0 0.5 0.5 0.5 0.5\n")]
    report = upload(api, pid, entries, **options).json()["preview"]
    api.post(base + "/label-imports/apply", json=dict(options, previewToken=report["previewToken"])).raise_for_status()

    def check():
        for path in ("/photos/counts", "/photos?limit=1"):
            counts = api.get(base + path).json()["counts"]
            assert not counts["ready"] and counts["code"] == "no_defect_boxes"
            assert counts["reviewed"] == 10
            assert counts["boxesPerClass"] == {"pit": 1}
            assert counts["reviewedBoxesPerClass"] == {"pit": 0}
            assert counts["warnings"] == [{"cls": "pit", "count": 0}]
        for path, body in (("/training", {}), ("/training", {"candidateBudget": 2}),
                           ("/training/preflight", {}), ("/training/estimate", {})):
            failure = api.post(base + path, json=body)
            assert failure.status_code == 422 and failure.json()["code"] == "no_defect_boxes"
        assert api.get(base).json()["lastTraining"] is None

    check()
    # The old incremental counter used all boxes, including those on unchecked photos.
    folder, = Path(app.state.project_dir).glob(f"*-{pid}")
    project = {"project_dir": str(folder), "task": "detection", "id": pid}
    with photo_pages.connection(project) as db:
        _, stale = photo_pages.metadata(db)
        stale.pop("reviewedBoxesPerClass")
        stale.update(ready=True, code=None, reason=None, warnings=[{"cls": "pit", "count": 1}])
        db.execute("UPDATE meta SET counts=?", (json.dumps(stale),))
    check()
    files = [("files", ("extra.png", png(dot=21)))]
    api.post(base + "/imports", files=files).raise_for_status()
    check()
    rows = api.get(base + "/photos").json()["items"]
    (unreviewed,) = [row for row in rows if row["boxes"]]
    assert not unreviewed["reviewed"]
    assert api.delete(base + "/labels/pit").status_code == 409
    url = base + "/photos/" + unreviewed["id"] + "/annotation"
    result = api.put(url, json=dict(revision=unreviewed["revision"], reviewed=True, boxes=unreviewed["boxes"]))
    counts = result.json()["counts"]
    assert counts["ready"] and counts["reviewedBoxesPerClass"] == {"pit": 1}
    assert counts["reviewed"] == 11 and counts["boxesPerClass"] == {"pit": 1}


def test_all_clear_readiness_and_unused_class(server):
    _, api = server
    pid = create(api, "양품만", "detection")
    base = "/api/v2/projects/" + pid
    buf = io.BytesIO()
    Image.new("RGB", (50, 30)).save(buf, "PNG")
    files = [("files", (f"{i}.png", buf.getvalue())) for i in range(10)]
    job = api.post(base + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    for name in ("scratch", "pit"):
        api.post(base + "/labels", json={"name": name}).raise_for_status()
    for p in api.get(base + "/photos").json()["items"]:
        url = base + "/photos/" + p["id"] + "/annotation"
        saved = api.put(url, json=dict(revision=0, reviewed=True, boxes=[])).json()
    assert saved["counts"]["code"] == "no_defect_boxes"
    failure = api.post(base + "/training", json={})
    assert failure.status_code == 422 and failure.json()["code"] == "no_defect_boxes"
    counts = api.put(
        url,
        json=dict(
            revision=1,
            reviewed=True,
            boxes=[dict(id="b", cls="pit", x=1, y=2, w=5, h=4)],
        ),
    ).json()["counts"]
    assert counts["ready"] and counts["warnings"] == [
        dict(cls="scratch", count=0),
        dict(cls="pit", count=1),
    ]
    assert Image.open(io.BytesIO(api.get(p["originalUrl"]).content)).size == (50, 30)
