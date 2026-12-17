import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest


def test_prelabel_request_limits_and_incompatible_actions():
    from pydantic import ValidationError
    from backend.api.v2.prelabel import PrelabelReview, PrelabelStart

    with pytest.raises(ValidationError):
        PrelabelStart(modelId="m", budget=3, photoIds=["p", "p"])
    with pytest.raises(ValidationError):
        PrelabelStart(modelId="m", budget=3, photoIds=[str(i) for i in range(5001)])
    common = dict(operationId="r", photoVersion="f" * 64, revision=1)
    with pytest.raises(ValidationError):
        PrelabelReview(action="accept", **common)
    with pytest.raises(ValidationError):
        PrelabelReview(action="shown", activeMs=86400001, **common)

from backend.api.v2 import detection, prelabel, prelabel_metrics, routes, store
from backend.engine.getitune_adapter import detection_input_policy
from backend.tests.test_api_v2 import create, png, server, wait


def test_detection_input_policy(monkeypatch):
    geometry = dict(images=[dict(id=1, width=2048, height=1535)],
                    annotations=[dict(image_id=1, bbox=[0, 0, 80, 16])] * 4
                    + [dict(image_id=1, bbox=[0, 0, 80, 40])] * 96)
    assert detection_input_policy(geometry, "cuda:0")["inputSize"] == 640
    assert detection_input_policy(geometry, "cpu")["inputSize"] == 416
    assert detection_input_policy({**geometry, "annotations": geometry["annotations"][1:]}, "cuda:0")["inputSize"] == 416
    monkeypatch.setattr(routes, "_getitune_device", lambda *_: "cuda:0")
    monkeypatch.setattr(routes.training_options, "memory_estimate", lambda *args: {"fits": False})
    config = routes._training_request(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace())),
                                      dict(task="detection", source_dataset_dir="unused"), "fast",
                                      detection_geometry=geometry)
    assert config.config_overrides["input_size_policy"]["reason"] == "gpu_memory_limit"
    assert config.config_overrides["input_size"] == 416


def test_calibration_ties_empty_and_location_metrics():
    truth = [[2, 2, 12, 12, 0]]
    good = dict(x=2, y=2, w=5, h=5, confidence=.9)
    false = dict(x=40, y=40, w=5, h=5, confidence=.8)
    rows = [(truth, [good, false, false], None)] * 20
    result = prelabel_metrics.calibrate(rows)
    one, three, _, _ = result["budgets"]
    assert one == dict(budget=1, threshold=.9, falsePerPhoto=0, pointingRecall=1, iou50Recall=0,
                       medianProposals=1, p90Proposals=1, truncatedPhotos=0)
    assert three["threshold"] == .8 and three["falsePerPhoto"] == 2
    assert prelabel_metrics.calibrate(rows[:19])["status"] == "insufficient_validation"
    assert prelabel_metrics.calibrate([(truth, [], None)] * 20)["budgets"][0]["threshold"] is None


def test_default_split_keeps_duplicates_together():
    photos = [(str(i), dict(boxes=[], sha256=str(i // 2))) for i in range(10)]
    photos[-1][1]["boxes"] = [dict(cls="pit")]
    detection.assign_splits(photos)
    assert all(photos[i][1]["split"] == photos[i + 1][1]["split"] for i in range(0, 10, 2))
    assert photos[-1][1]["split"] == "train"


@pytest.mark.parametrize("masks", [False, True])
def test_default_split_includes_independent_defect_in_validation(masks):
    photos = [(f"{i:02}", dict(sha256=str(i), groupKey=str(i // 2),
                               boxes=[{"cls": "pit"}] if i >= 8 else [],
                               defectPixels={"pit": 1} if i >= 8 else {})) for i in range(12)]
    detection.assign_splits(photos, masks=masks)
    assert {p["split"] for _, p in photos if p["boxes"]} == {"train", "val"}
    assert all(photos[i][1]["split"] == photos[i + 1][1]["split"] for i in range(0, 12, 2))


@pytest.fixture
def prelabel_project(server, monkeypatch):
    app, api = server
    pid = create(api, "사전 박스", "detection")
    base = f"/api/v2/projects/{pid}"
    api.post(base + "/labels", json={"name": "pit"}).raise_for_status()
    images = [("files", (f"{i}.png", png(dot=i))) for i in range(11)]
    jid = api.post(base + "/imports", files=images).json()["id"]
    assert wait(api, pid, jid)["state"] == "done"
    photos = api.get(base + "/photos").json()["items"]
    target = next(p for p in photos if p["name"] == "0.png")
    empty = next(p for p in photos if p["name"] == "10.png")
    root = next(d for d in Path(app.state.project_dir).iterdir() if d.name.endswith("-" + pid))
    project = dict(id=pid, task="detection", project_dir=str(root), models_dir=str(root / "models"))
    mid = "job_" + "f" * 32
    model = root / "models" / mid
    model.mkdir(parents=True)
    (model / "detector.onnx").write_bytes(b"synthetic")
    (model / "model_meta.json").write_text(json.dumps(dict(classes=["pit"], confidence=.5)), encoding="utf-8")
    rows = []
    for i in range(20):
        p = root / "v2" / f"val-{i}.png"
        p.write_bytes(png(dot=i))
        rows.append([str(p), [[1, 1, 61, 61, 0]], "val", f"val-{i}", p.name])
    manifest = model / "getitune-input.json"
    manifest.write_text(json.dumps(dict(rows=rows)), encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done", signature=detection.signature(state))
    monkeypatch.setattr(routes, "_training_view", lambda *args: dict(state="done"))
    boxes = [dict(cls="pit", x=1, y=1, w=60, h=60, confidence=.95),
             dict(cls="pit", x=5, y=5, w=8, h=8, confidence=.85),
             dict(cls="pit", x=10, y=10, w=6, h=6, confidence=.75)]
    monkeypatch.setattr(prelabel.Detector, "predict", lambda self, image, minimum_score=0: [
        b for b in boxes if b["confidence"] >= minimum_score and image.getpixel((10, 0)) != (0, 0, 0)])
    monkeypatch.setattr(prelabel.Detector, "overflow_score", None, raising=False)
    return api, pid, base, project, mid, target, empty, manifest, rows


def submit(api, base, **body):
    response = api.post(base + "/prelabel-jobs", json=body)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_prelabel_reviews_and_ground_truth_isolation(prelabel_project):
    api, pid, base, project, mid, target, empty, _, _ = prelabel_project
    calibration = base + f"/models/{mid}/prelabel-calibration"
    assert api.get(calibration).json()["status"] == "not_calibrated"
    assert api.get(calibration.replace(mid, "foreign")).status_code == 404
    assert api.post(base + "/prelabel-jobs", json=dict(modelId=mid, budget=3)).json()["code"] == "calibration_required"
    jid = submit(api, base, modelId=mid)
    result = wait(api, pid, jid)
    assert result["state"] == "done", result
    assert api.get(calibration).json()["budgets"][1]["pointingRecall"] == .95
    assert api.post(base + "/prelabel-jobs", json=dict(modelId=mid, budget=2)).status_code == 422
    assert api.post(base + "/prelabel-jobs", json=dict(modelId=mid, budget=3, photoIds=["foreign"])).status_code == 404
    jid = submit(api, base, modelId=mid, budget=3, photoIds=[target["id"], empty["id"]])
    job = wait(api, pid, jid)
    assert job["state"] == "done", job
    assert job["calibration"]["calibrationId"] == result["id"]
    queue = api.get(base + "/review?summary=true&kind=proposal").json()
    assert queue["counts"] == {"proposal": 2}
    assert queue["items"][0]["jobId"] == jid
    assert api.post(base + "/jobs/" + jid + "/cancel").status_code == 409
    url = f'{base}/photos/{target["id"]}/prelabel'
    response = api.get(url).json()
    assert response["photo"]["boxes"] == []
    assert "possible_missing_label" not in repr(response)
    p1, p2, p3 = response["batch"]["proposals"]
    assert response["batch"]["warnings"][0]["code"] == "large_box"
    assert api.get(url, params={"jobId": "foreign"}).status_code == 404
    assert api.get(base + "/photos/foreign/prelabel").status_code == 404

    state = store.read_state(project)
    assert detection.counts(state)["boxesPerClass"] == {"pit": 0}
    # The model evaluation consumes its immutable truth, and export/training share COCO snapshot truth.
    detector = prelabel.Detector(project, mid)
    assert detector.evaluate()["perClass"]["pit"]["found"] == 19
    assert sum(detector.evaluate()["perClass"]["pit"].values()) == 58
    snapshot = detection.snapshot(project, state)
    assert all(not json.loads(path.read_text())["annotations"] for path in snapshot.glob("annotations_*.json"))

    review = url + f"/{jid}/review"
    def action(name, revision=0, **kwargs):
        return {**dict(action=name, revision=revision, photoVersion=target["photoVersion"], operationId=name),
                **kwargs}

    assert api.post(review, json=action("shown", activeMs=10)).status_code == 200
    assert api.post(review, json=action("certainty", proposalId=p1["id"], certainty="ambiguous")).json()[
        "batch"]["proposals"][0]["certainty"] == "ambiguous"
    assert api.post(review, json=action("accept", proposalId=p1["id"], revision=2)).json()["code"] == "prelabel_stale"
    assert api.post(review, json=action("accept", proposalId=p1["id"], photoVersion="0"*64)).json()["code"] == "prelabel_stale"
    first = action("accept", proposalId=p1["id"], activeMs=20)
    label = api.post(review, json=first).json()["photo"]
    assert label["boxAuthors"][p1["id"]]["createdBy"] == "process-token"
    assert api.post(review, json=first).json()["photo"] == label
    assert api.post(review, json={**first, "activeMs": 29}).json()["code"] == "operation_conflict"
    assert api.post(review, json={**first, "revision": 1, "operationId": "another"}).json()["code"] == "proposal_decided"
    edit = dict(id="ignored", cls="pit", x=5, y=5, w=9, h=8)
    assert api.post(review, json=action("edit_accept", 1, proposalId=p2["id"], box=edit)).status_code == 200
    assert api.post(review, json=action("reject", 2, proposalId=p3["id"])).status_code == 200
    assert api.post(review, json=action("add", 2, box={**edit, "id": "manual", "x": 999})).status_code == 422
    assert api.post(review, json=action("add", 2, box={**edit, "id": "manual"})).status_code == 200
    confirmed = api.post(review, json=action("confirm", 3)).json()
    assert confirmed["photo"]["reviewed"] and confirmed["batch"]["confirmedAt"]
    assert confirmed["batch"]["counters"] == dict(shown=3, accepted=2, edited=1, rejected=1, added=1, activeMs=30)

    empty_url = f'{base}/photos/{empty["id"]}/prelabel'
    empty_data = api.get(empty_url).json()["batch"]
    assert not empty_data["proposals"] and empty_data["confirmedAt"] is None
    body = {**action("confirm"), "photoVersion": empty["photoVersion"]}
    assert api.post(empty_url + f"/{jid}/review", json=body).json()["photo"]["reviewed"]
    second = submit(api, base, modelId=mid, budget=3, photoIds=[target["id"]])
    assert wait(api, pid, second)["state"] == "done"
    latest = api.get(url).json()
    assert latest["batch"]["jobId"] == second and not latest["batch"]["confirmedAt"]
    assert latest["photo"]["boxes"] == confirmed["photo"]["boxes"]
    old = api.get(url, params={"jobId": jid}).json()
    assert len(old["events"]) == 7 and old["batch"]["confirmedAt"]
    assert api.post(review, json=action("shown", 4, operationId="stale")).json()["code"] == "prelabel_stale"


def test_prelabel_saving_annotations_never_completes_review(prelabel_project):
    api, pid, base, project, mid, target, _, _, _ = prelabel_project
    assert wait(api, pid, submit(api, base, modelId=mid))["state"] == "done"
    jid = submit(api, base, modelId=mid, budget=3, photoIds=[target["id"]])
    assert wait(api, pid, jid)["state"] == "done"
    photo = base + f'/photos/{target["id"]}'
    review = photo + f"/prelabel/{jid}/review"
    proposals = api.get(photo + "/prelabel").json()["batch"]["proposals"]
    assert len(proposals) == 3
    claim = "proposal/" + target["id"]
    api.post(base + "/review/actions", json={"item": claim, "action": "claim"}).raise_for_status()

    def act(action, revision, **kwargs):
        return api.post(review, json=dict(action=action, revision=revision,
                                          photoVersion=target["photoVersion"],
                                          operationId=action + str(kwargs.get("proposalId", revision)),
                                          **kwargs))

    accepted = act("accept", 0, proposalId=proposals[0]["id"]).json()["photo"]
    assert not accepted["reviewed"]
    box = {k: accepted["boxes"][0][k] for k in ("id", "cls", "x", "y", "w", "h")}
    box["w"] -= 1
    body = dict(revision=1, reviewed=True, boxes=[box])
    blocked = api.put(photo + "/annotation", json=body)
    assert blocked.status_code == 409 and blocked.json()["code"] == "prelabel_confirmation_required"
    saved = api.put(photo + "/annotation", json={**body, "reviewed": False}).json()["photo"]
    assert not saved["reviewed"] and saved["boxes"][0]["w"] == box["w"]
    pending = act("confirm", 2)
    assert pending.status_code == 409 and pending.json()["code"] == "proposals_pending"
    state = store.read_state(project)
    assert not state["photos"][target["id"]]["reviewed"]
    assert claim in state["reviewClaims"]
    assert detection.counts(state)["reviewed"] == 0
    # A photo changed by an older client must be rechecked before reuse.
    state["photos"][target["id"]]["reviewed"] = True
    with pytest.raises(prelabel.ApiV2Error) as caught:
        detection.snapshot(project, state)
    assert caught.value.code == "incomplete_prelabel_review"
    for proposal in proposals[1:]:
        assert act("reject", 2, proposalId=proposal["id"]).is_success
    assert api.put(photo + "/annotation", json={**body, "revision": 2}).status_code == 409
    done = act("confirm", 2).json()
    assert done["photo"]["reviewed"] and done["batch"]["confirmedAt"]
    assert detection.counts(store.read_state(project))["reviewed"] == 1
    assert claim not in store.read_state(project)["reviewClaims"]
    prelabel.check_training_reviews(project, store.read_state(project))


def test_prelabel_insufficient_cancel_and_recovery(prelabel_project, monkeypatch):
    api, pid, base, project, mid, target, _, manifest, rows = prelabel_project
    manifest.write_text(json.dumps(dict(rows=rows[:3])), encoding="utf-8")
    jid = submit(api, base, modelId=mid)
    assert wait(api, pid, jid)["calibration"]["status"] == "insufficient_validation"
    assert api.post(base + "/prelabel-jobs", json=dict(modelId=mid, budget=3)).json()["code"] == "insufficient_validation"
    entered, release = Event(), Event()

    def blocked(*args):
        entered.set()
        assert release.wait(10)
        return {}

    monkeypatch.setattr(prelabel, "calibrate_model", blocked)
    jid = submit(api, base, modelId=mid)
    try:
        assert entered.wait(5)
        assert api.post(base + "/prelabel-jobs", json=dict(modelId=mid)).json()["code"] == "prelabel_running"
        assert api.post(base + f"/jobs/{jid}/cancel").json()["state"] == "stopping"
    finally:
        release.set()
    assert wait(api, pid, jid)["state"] == "stopped"
    with store.transaction(project) as state:
        store.add_job(state, "interrupted", "prelabel", modelId=mid, budget=3, targets={},
                      last_state="running", stage="proposing", completedPhotos=0, totalPhotos=1,
                      createdAt=prelabel.now(), created_by="tester")
    prelabel.recover(SimpleNamespace(state=SimpleNamespace(project_dir=str(Path(project["project_dir"]).parent))))
    assert wait(api, pid, "interrupted")["state"] == "failed"
    category = create(api, "종류 분류")
    assert api.post(f"/api/v2/projects/{category}/prelabel-jobs", json=dict(modelId=mid)).json()["code"] == "detection_required"


def test_warning_provenance_and_duplicate_splits(prelabel_project):
    api, _, base, project, _, target, empty, _, _ = prelabel_project
    from backend.assistant.catalogue import catalogue

    from backend.main import create_app
    entries = catalogue(create_app(project_dir=str(Path(project["project_dir"]).parent)).openapi())
    assert all(name in entries for name in ("get_prelabel_photo", "review_prelabel",
                                            "start_prelabel", "get_prelabel_calibration"))
    assert "body" in entries["review_prelabel"]["schema"]["required"]
    p1, p2 = target["id"], empty["id"]
    with store.transaction(project) as state:
        first, second = state["photos"][p1], state["photos"][p2]
        second.update(sha256=first["sha256"], split="val")
        first.update(split="train", groupKey="part")
    url = f"{base}/photos/{p1}/prelabel"
    assert api.get(url).json()["warnings"] == [dict(code="duplicate_across_splits")]
    listed = api.get(base + "/photos").json()["items"]
    assert next(p for p in listed if p["id"] == p1)["warnings"] == [dict(code="duplicate_across_splits")]

    box = dict(cls="pit", x=1, y=1, w=20, h=20, confidence=.9)
    detector = SimpleNamespace(predict=lambda *args, **kwargs: [box])
    photo = dict(sha256="current", groupKey="part", boxes=[])
    first = ("first", {}, detector, "v1", .5)
    ineligible = ("second", {"other": ["other_hash", "part"]}, detector, "v2", .5)
    eligible = ("second", {}, detector, "v2", .5)
    options = dict(pid="photo", photo=photo, image=None, primary="first", candidates=[box], threshold=.5)
    assert not prelabel.missing_warnings(models=[first, ineligible], **options)
    warning, = prelabel.missing_warnings(models=[first, eligible], **options)
    assert warning["code"] == "possible_missing_label" and warning["iou"] == 1
    assert [m["version"] for m in warning["models"]] == ["v1", "v2"]
    photo["boxes"] = [box]
    assert not prelabel.missing_warnings(models=[first, eligible], **options)
