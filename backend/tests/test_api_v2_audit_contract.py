"""HTTP coverage for the screen audit contracts."""

import base64
import io
import json
import time

import pytest
from PIL import Image

from backend import release_gate
from backend.api.v2 import inspection, routes, store, training_options
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import save_good_label, create, png, server, wait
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
    save_good_label(api, base, "OK").raise_for_status()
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
    # A generated project or inspection ID can contain the same digits as the size.
    image = run + "/photos/1/image"
    assert first["thumbnailUrl"] == image + "?size=256"
    assert first["previewUrl"] == image + "?size=2048"
    thumb = api.get(image, params={"size": 32})
    assert Image.open(io.BytesIO(thumb.content)).size == (32, 32)
    assert api.get(image, params={"size": 3000}).status_code == 422
    assert api.get(second["previewUrl"]).json()["code"] == "unreadable"
    path = run + "/photos/1/decision"
    payload = dict(decision="OK", policyRevision=token, revision=0)
    assert api.post(run + "/photos/2/decision", json=payload).json()["code"] == "processing_failed"
    assert api.post(path, json=dict(payload, policyRevision="x")).json()["code"] == "policy_changed"
    look(api, run, 1)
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


def test_a_good_label_answer_names_the_labels_that_were_imported(server):
    from backend.tests.test_api_v2 import imported

    _, api = server
    created = api.post("/api/v2/projects", json={"name": "처음 여는 분류", "task": "classification", "variant": "goodbad"})
    created.raise_for_status()
    project = created.json()["id"]
    path = "/api/v2/projects/" + project
    empty = api.get(path).headers["etag"]
    imported(api, project, labels=("양품", "불량"), per_label=10)
    original = api.get(path).headers["etag"]
    assert original != empty
    assert api.patch(path, json={"normalLabel": "양품"}, headers={"If-Match": empty}).json()["code"] == "policy_changed"
    # More photos under the same labels do not make the answer stale.
    imported(api, project, labels=("양품", "불량"), per_label=2, offset=100)
    assert api.get(path).headers["etag"] == original
    saved = api.patch(path, json={"normalLabel": "양품"}, headers={"If-Match": original})
    saved.raise_for_status()
    assert saved.json()["normalLabel"] == "양품"
    written = saved.headers["etag"]
    assert written != original and api.get(path).headers["etag"] == written
    stale = api.patch(path, json={"normalLabel": "불량"}, headers={"If-Match": original})
    assert (stale.status_code, stale.json()["code"]) == (409, "policy_changed")
    assert api.get(path).json()["normalLabel"] == "양품"
    cleared = api.patch(path, json={"normalLabel": None}, headers={"If-Match": written})
    cleared.raise_for_status()
    assert cleared.headers["etag"] != written
    assert cleared.json()["normalLabel"] is None and cleared.json()["normalLabelCleared"]
    assert api.get(path).json()["normalLabelCleared"]
    assert api.patch(path, json={"normalLabel": "양품"}, headers={"If-Match": original}).status_code == 409
    assert not save_good_label(api, path, "불량").json().get("normalLabelCleared")


def test_legacy_name_roles_are_visible_until_the_operator_chooses_explicit_sorting(server):
    from backend.tests.test_api_v2 import imported

    _, api = server
    project = create(api, name="이전 분류 기준")
    path = "/api/v2/projects/" + project
    assert api.get(path).json()["legacyNormalLabels"] == []
    api.post(path + "/labels", json={"name": "정상"}).raise_for_status()
    imported(api, project, labels=("양품", "good", "good-ng", "불량"), per_label=3)
    roles = api.get(path)
    assert roles.json()["normalLabel"] is None and not roles.json()["normalLabelCleared"]
    assert roles.json()["legacyNormalLabels"] == ["good", "양품"]
    summary, = [p for p in api.get("/api/v2/projects").json()["items"] if p["id"] == project]
    assert summary["legacyNormalLabels"] == roles.json()["legacyNormalLabels"]
    api.patch(path, json={"variant": "goodbad"}).raise_for_status()
    assert api.get(path).json()["legacyNormalLabels"] == roles.json()["legacyNormalLabels"]
    cleared = api.patch(path, json={"normalLabel": None}, headers={"If-Match": roles.headers["etag"]})
    cleared.raise_for_status()
    assert cleared.json().get("legacyNormalLabels") is None
    assert cleared.json()["normalLabelCleared"] and api.get(path).json().get("legacyNormalLabels") is None
    explicit = save_good_label(api, path, "불량")
    assert explicit.json()["normalLabel"] == "불량" and explicit.json().get("legacyNormalLabels") is None
    for variant in ("goodbad", "kinds"):
        modern = api.post("/api/v2/projects", json={"name": "현재 분류 " + variant, "variant": variant})
        assert modern.json().get("legacyNormalLabels") is None


def test_explicit_sorting_is_distinct_from_an_unconfigured_normal_label(server):
    _, api = server
    for at_creation in (False, True):
        body = {"name": "첫 기준 " + str(int(at_creation)), "task": "classification", "variant": "goodbad"}
        if at_creation:
            body["normalLabel"] = None
        created = api.post("/api/v2/projects", json=body)
        created.raise_for_status()
        path = "/api/v2/projects/" + created.json()["id"]
        if not at_creation:
            assert not created.json().get("normalLabelCleared")
            original = api.get(path).headers["etag"]
            save_good_label(api, path, None).raise_for_status()
            assert api.get(path).headers["etag"] != original
        assert api.get(path).json()["normalLabelCleared"]


def test_normal_aliases_and_role_revisions_still_guard_project_changes():
    role = dict(normal_label="양품", explicit_roles=True, jobs={})
    initial = routes._policy_revision(role)
    assert routes._policy_revision(dict(role, normal_aliases=[])) == initial
    assert routes._policy_revision(dict(role, normal_aliases=["정상"])) != initial
    assert routes._policy_revision(dict(role, normalRevision=1)) != initial
    assert routes._policy_revision(dict(role, labelRevision=1)) != initial


@pytest.mark.parametrize("installed", [True, False])
def test_training_preview_and_estimate_never_submit(server, monkeypatch, installed):
    _, api = server
    # Which files a server has decides whether the training would start from nothing; the case sets it itself.
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    own = training_options.available
    # Without the first file the server can still choose the precision model (R384).
    monkeypatch.setattr(training_options, "available",
                        lambda model: installed if model in training_options.MODELS["classification"] else own(model))
    project = create(api)
    base = "/api/v2/projects/" + project
    monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *a: "cuda:0")
    memory = dict(estimatedBytes=5, availableBytes=2, limitBytes=1, fits=False)
    monkeypatch.setattr(training_options, "memory_estimate", lambda *a: memory)
    payload = {"advanced": {"batchSize": 4, "inputSize": 128}}
    from_nothing = None if installed else {
        "reason": "file_missing", "model": "efficientnet_b0", "photos": 0, "batchSize": 4, "rounds": 100,
        "steps": 0, "minimumSteps": 100}
    assert api.post(base + "/training/preflight", json=payload).json() == {
        "device": "cuda:0", "status": "insufficient", "memory": memory,
        "designationBlocker": None, "largePhotos": None,
        "fromNothing": from_nothing,

        # This release opens no automatic pass, so the numbers of its condition are left out and the answer says why
        # (test_held_out_outlook_2026_12_22 has them for a release that opens it).
        "heldOutOutlook": {
            "defects": 0, "minimum": None, "need": None, "changeable": True, "enough": None,
            "now": {"ratios": [.75, .25, 0.], "trainPhotos": 0, "trainDefects": 0, "validationDefects": 0,
                    "testDefects": 0},
            "notice": None, "notShown": release_gate.AUTOMATIC_PASS_CODE,
        },
        "passLineNotice": None,
    }
    for path in ("/training/preflight", "/training/estimate"):
        assert api.post(base + path, json={"advanced": {"inputSize": 0}}).json()["code"] == "invalid_training_option"
    assert api.post(base + "/training/estimate", json=payload).json() == {
        "estimatedSeconds": None, "basis": None, **({} if installed else {"fromNothing": from_nothing})}  # R358
    assert api.get(base).json()["latestJob"] is None
    model = api.get(base + "/training/catalogue").json()["models"][0]
    assert model["displayName"] == "분류 경량형"
    assert model["defaults"]["batchSize"] == 16 and model["defaults"]["inputSize"] == 224
    assert api.patch(base + "/models/job_other", json={"name": "Other"}).status_code == 404


def test_spatial_project_settings_show_the_saved_miss_rate_before_training(server):
    _, api = server
    for task in ("detection", "segmentation"):
        key = create(api, "표면 검사", task)
        path = "/api/v2/projects/" + key
        initial = api.get(path)
        assert initial.json()["missRateTarget"] == .05
        updated = api.patch(path, headers={"If-Match": initial.headers["etag"]}, json={"missRateTarget": .01})
        assert updated.status_code == 200 and updated.json()["missRateTarget"] == .01
        assert api.get(path).json()["missRateTarget"] == .01
        entry = next(row for row in api.get("/api/v2/projects").json()["items"] if row["id"] == key)
        assert entry["missRateTarget"] == .01
        assert "targetReviewShare" not in entry
