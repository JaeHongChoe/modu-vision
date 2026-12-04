"""HTTP coverage for the screen audit contracts."""

import base64
import io
import json
import time

from PIL import Image

from backend.api.v2 import inspection, routes, store, training_options
from backend.tests.test_api_v2 import create, png, server, wait
from backend.tests.test_api_v2_segmentation import sample


def test_review_undo_is_audited_and_stale_saves_fail(server, monkeypatch):
    _, api = server
    project = create(api)
    base = "/api/v2/projects/" + project
    model = "job_test"
    saved = {}

    def policy(project, *_):
        saved.update(project)
        with store.transaction(project) as state:
            store.add_job(state, model, "training", last_state="done")
        return {"reviewThreshold": 0.8, "automaticPassSuspended": True}

    monkeypatch.setattr(inspection, "run_policy", policy)
    monkeypatch.setattr(routes, "_model", lambda *a, **kwargs: None)
    monkeypatch.setattr(inspection, "classifier", lambda *a: None)

    def predict(request, project, model, data, name, **kw):
        if name == "bad.png":
            return dict(verdict="OK", processingError="processing_failed")
        return dict(verdict="REVIEW", confidence=0.7, prediction="OK")

    monkeypatch.setattr(routes, "_predict", predict)
    api.post(base + "/labels", json={"name": "OK"}).raise_for_status()
    api.patch(base, json={"normalLabel": "OK"}).raise_for_status()
    uploaded = api.post(base + f"/models/{model}/inspections/upload", files=[
        ("files", ("ok.png", png())), ("files", ("bad.png", b"broken")),
    ])
    assert uploaded.status_code == 202, uploaded.text
    jid = uploaded.json()["id"]
    run = base + "/inspections/" + jid
    for _ in range(100):
        summary = api.get(run).json()
        if summary["state"] == "completed":
            break
        time.sleep(0.03)
    assert summary["state"] == "completed"
    assert summary["policy"]["reviewThreshold"] == 0.8
    assert summary["uploadedCount"] == 2 and summary["counts"] == {"REVIEW": 2}
    token = summary["policyRevision"]
    first, second = api.get(run + "/photos").json()["items"]
    thumb = api.get(first["thumbnailUrl"].replace("256", "32"))
    assert Image.open(io.BytesIO(thumb.content)).size == (32, 32)
    assert api.get(first["previewUrl"].replace("2048", "3000")).status_code == 422
    assert api.get(second["previewUrl"]).json()["code"] == "unreadable"
    path = run + "/photos/1/decision"
    payload = dict(decision="OK", policyRevision=token, revision=0)
    assert api.post(run + "/photos/2/decision", json=payload).json()["code"] == "processing_failed"
    assert api.post(path, json=dict(payload, policyRevision="x")).json()["code"] == "policy_changed"
    assert api.post(path, json=payload).json()["decisionRevision"] == 1
    assert api.delete(path, params=dict(revision=1, policyRevision=token)).json()["decisionRevision"] == 2
    assert api.delete(path, params=dict(revision=1, policyRevision=token)).status_code == 409
    assert api.post(path, json=payload).json()["code"] == "revision_conflict"
    with inspection.connection(inspection.home(saved) / jid) as db:
        events = db.execute("select event,previous,decision,actor,at from decisions order by revision").fetchall()
    assert [tuple(e)[:3] for e in events] == [("decision", None, "OK"), ("undo", "OK", None)]
    assert all(e["actor"] and e["at"] for e in events)
    elsewhere = create(api)
    assert api.get(first["thumbnailUrl"].replace(project, elsewhere)).status_code == 404


def test_mask_roundtrip_and_project_role_paging(server):
    _, api = server
    project = create(api, task="segmentation")
    base = "/api/v2/projects/" + project
    upload = api.post(base + "/imports", files=sample(1) + [("files", ("other.png", png()))])
    assert wait(api, project, upload.json()["id"])["state"] == "done"
    photos = api.get(base + "/photos", params={"role": "defect", "limit": 1}).json()
    assert photos["counts"]["roleCounts"] == {"defect": 1, "good": 0, "unreviewed": 1}
    (photo,) = photos["items"]
    assert api.get(base + "/photos", params={"role": "bogus"}).json()["code"] == "invalid_role"
    mask = photo["maskUrl"]
    labelme = api.get(mask + "/labelme").json()
    assert {s["label"] for s in labelme["shapes"]} == {"pit"}
    data = api.get(mask).content
    body = dict(pngBase64=base64.b64encode(data).decode(), maskClasses=["pit"], revision=0, reviewed=True)
    assert api.put(mask, json=dict(body, pngBase64="bad")).json()["code"] == "invalid_mask"
    api.put(mask, json=body).raise_for_status()
    assert api.put(mask, json=body).status_code == 409
    assert Image.open(io.BytesIO(api.get(mask).content)).tobytes() == Image.open(io.BytesIO(data)).tobytes()
    elsewhere = create(api, task="segmentation")
    assert api.get(mask.replace(project, elsewhere) + "/labelme").status_code == 404
    unreviewed = api.get(base + "/photos", params={"role": "unreviewed"}).json()["items"][0]
    assert api.get(unreviewed["maskUrl"] + "/labelme").status_code == 409

    malformed = sample(2)
    malformed[1] = ("files", ("2.json", json.dumps({"shapes": []}), "application/json"))
    response = api.post(base + "/imports", files=malformed)
    assert response.status_code == 422 and response.json()["details"] == {"relativePath": "2.json"}


def test_anomaly_roles_and_stale_project_policy(server):
    _, api = server
    project = create(api, task="anomaly")
    base = "/api/v2/projects/" + project
    upload = api.post(base + "/imports", files={"files": ("test.png", png())})
    assert wait(api, project, upload.json()["id"])["state"] == "done"
    page = api.get(base + "/photos", params={"role": "unlabeled"}).json()
    assert page["counts"]["roleCounts"] == {"good": 0, "defect": 0, "unlabeled": 1}
    assert len(page["items"]) == 1
    etag = api.get(base).headers["etag"]
    api.patch(base, json={"reviewThreshold": 0.7}, headers={"If-Match": etag}).raise_for_status()
    stale = api.patch(base, json={"reviewThreshold": 0.8}, headers={"If-Match": etag})
    assert stale.status_code == 409 and stale.json()["code"] == "policy_changed"


def test_training_preview_and_estimate_never_submit(server, monkeypatch):
    _, api = server
    project = create(api)
    base = "/api/v2/projects/" + project
    monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *a: "cuda:0")
    memory = dict(estimatedBytes=5, availableBytes=2, limitBytes=1, fits=False)
    monkeypatch.setattr(training_options, "memory_estimate", lambda *a: memory)
    payload = {"advanced": {"batchSize": 4, "inputSize": 128}}
    assert api.post(base + "/training/preflight", json=payload).json() == {
        "device": "cuda:0", "status": "insufficient", "memory": memory
    }
    for path in ("/training/preflight", "/training/estimate"):
        assert api.post(base + path, json={"advanced": {"inputSize": 0}}).json()["code"] == "invalid_training_option"
    assert api.post(base + "/training/estimate", json=payload).json() == {"estimatedSeconds": None, "basis": None}
    assert api.get(base).json()["latestJob"] is None
    model = api.get(base + "/training/catalogue").json()["models"][0]
    assert model["displayName"] == "분류 경량형"
    assert model["defaults"]["batchSize"] == 16 and model["defaults"]["inputSize"] == 224
    assert api.patch(base + "/models/job_other", json={"name": "Other"}).status_code == 404
