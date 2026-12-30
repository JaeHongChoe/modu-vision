import hashlib
from zoneinfo import ZoneInfo

import pytest

from backend.api.v2 import store, task_availability
from backend.api.v2.display_names import local_timestamp, model_name
from backend.tests.test_api_v2 import create, imported, photos, png, server, wait
from backend.tests.test_crosscheck_verdict import project_of


def test_classification_keeps_newer_label_after_stale_save(server):
    _, api = server
    project = create(api)
    imported(api, project)
    root = f"/api/v2/projects/{project}/photos"
    photo = photos(api, project)["items"][0]
    saved = api.patch(f"{root}/{photo['id']}", json={"label": "양품", "revision": photo["revision"]})
    assert saved.status_code == 200, saved.text
    revision = saved.json()["photo"]["revision"]
    assert revision == photo["revision"] + 1
    stale = api.patch(f"{root}/{photo['id']}", json={"label": "불량", "revision": photo["revision"]})
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    assert "다른 편집자가 사진을 수정했습니다" in stale.json()["message"]
    body = {"label": "불량", "ids": [photo["id"]], "revisions": {photo["id"]: photo["revision"]}}
    assert api.post(f"{root}/move", json=body).status_code == 409
    assert next(p for p in photos(api, project)["items"] if p["id"] == photo["id"])["label"] == "양품"
    body["revisions"][photo["id"]] = revision
    assert api.post(f"{root}/move", json=body).json()["items"][0]["label"] == "불량"


@pytest.mark.parametrize("task", ["anomaly", "segmentation"])
def test_good_only_upload_marks_only_selected_batch(server, task):
    _, api = server
    project = create(api, task, task)
    path = f"/api/v2/projects/{project}/imports"
    for name, label, shade in [("plain.png", None, 40), ("good.png", "good", 80)]:
        result = api.post(path, files=[("files", (name, png(shade), "image/png"))],
                          data={"label": label} if label else None)
        assert result.status_code == 202, result.text
        assert wait(api, project, result.json()["id"])["state"] == "done"
    items = {photo["name"]: photo for photo in photos(api, project)["items"]}
    if task == "anomaly":
        assert items["good.png"]["label"] == "good"
        assert items["plain.png"]["label"] is None
        root = f"/api/v2/projects/{project}/photos"
        revisions = {p["id"]: p["revision"] for p in items.values()}
        good = items["good.png"]["id"]
        assert api.post(root + "/move", json={"ids": [good], "label": "defect", "revisions": revisions}).is_success
        stale = api.post(root + "/move", json={"ids": list(revisions), "label": "good", "revisions": revisions})
        assert stale.status_code == 409
        assert {p["name"]: p["label"] for p in photos(api, project)["items"]} == {
            "plain.png": None, "good.png": "defect"}
    else:
        assert items["good.png"]["reviewed"] is True
        assert items["plain.png"]["reviewed"] is False


@pytest.mark.parametrize("task,variable", [
    ("image_enhancement", "MODU_ENHANCEMENT_PYTHON"),
    ("text_reading", "MODU_OCR_WEIGHTS"),
])
def test_missing_engine_refuses_create_with_capabilities_reason(server, monkeypatch, task, variable):
    _, api = server
    monkeypatch.delenv(variable, raising=False)
    reason = api.get("/api/v2/capabilities").json()["unavailableTasks"][task]
    assert "설치" in reason and "관리자" in reason
    before = api.get("/api/v2/projects").json()
    response = api.post("/api/v2/projects", json={"name": "설치 확인", "task": task})
    assert response.status_code == 409
    assert response.json()["message"] == reason
    assert api.get("/api/v2/projects").json() == before


@pytest.fixture
def anomaly_engine(tmp_path, monkeypatch):
    """An installed-looking anomaly environment: an executable interpreter and one approved backbone file."""
    python, weights = tmp_path / "python", tmp_path / "resnet18.a1.safetensors"
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    weights.write_bytes(b"approved weights")
    monkeypatch.setattr(task_availability, "WEIGHTS_SHA256", hashlib.sha256(b"approved weights").hexdigest())
    monkeypatch.setenv("MODU_ANOMALY_PYTHON", str(python))
    monkeypatch.setenv("MODU_ANOMALY_WEIGHTS", str(weights))
    # Only this folder counts: a developer machine may keep the other backbones in its shared cache.
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path / "none"))
    return python, weights


def test_anomaly_project_needs_its_engine_before_any_photo(server, monkeypatch, anomaly_engine):
    """Good-only users learn on the first screen that the type cannot be trained, not after uploading."""
    _, api = server
    python, weights = anomaly_engine
    body = {"name": "이상 영역", "task": "anomaly"}
    reason = lambda: api.get("/api/v2/capabilities").json()["unavailableTasks"].get("anomaly")
    assert reason() is None
    created = api.post("/api/v2/projects", json=body)
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    def refused():
        message = reason()
        assert message and all(word in message for word in ("설치", "관리자", "GPU"))
        before = api.get("/api/v2/projects").json()
        response = api.post("/api/v2/projects", json=body)
        assert response.status_code == 409
        assert (response.json()["code"], response.json()["message"]) == ("task_engine_unavailable", message)
        assert api.get("/api/v2/projects").json() == before

    weights.unlink()
    refused()  # the interpreter alone cannot train: no approved backbone
    # Another model's file does not help: basic training would start and then fail without this one.
    other = weights.with_name("wide_resnet50_2.racm_in1k.safetensors")
    other.touch()
    refused()
    for damaged in (b"", b"approved weight"):
        weights.write_bytes(damaged)
        refused()
    weights.write_bytes(b"approved weights")
    assert reason() is None
    python.chmod(0o644)
    refused()
    monkeypatch.delenv("MODU_ANOMALY_PYTHON")
    refused()
    # A project made while the engine was there keeps its photos and opens as before.
    assert pid in {row["id"] for row in api.get("/api/v2/projects").json()["items"]}
    assert api.get(f"/api/v2/projects/{pid}").json()["task"] == "anomaly"
    assert api.get(f"/api/v2/projects/{pid}/photos").status_code == 200
    # Other types stay available.
    assert api.post("/api/v2/projects", json={"name": "분류", "task": "classification"}).status_code == 201


def test_a_training_whose_engine_is_gone_is_refused_before_a_job_exists(server, anomaly_engine):
    app, api = server
    _, weights = anomaly_engine
    pid = create(api, "엔진이 사라진 검사", "anomaly")
    imported(api, pid, labels=("good",), per_label=24)
    root = f"/api/v2/projects/{pid}"
    engine = lambda: (api.get(root + "/training/estimate").json()["trainingDevice"] or {}).get("state")
    assert engine() != "engine_missing"
    weights.write_bytes(b"")
    device = api.get(root + "/training/estimate").json()["trainingDevice"]
    assert device["state"] == "engine_missing" and "관리자" in device["action"]
    jobs = lambda: set(store.read_state(project_of(app, pid))["jobs"])
    before = jobs()
    for path, body in (("/training/preflight", {}), ("/training", {"speed": "fast"}),
                       ("/training", {"candidateBudget": 2})):
        answer = api.post(root + path, json=body)
        assert (answer.status_code, answer.json()["code"]) == (503, "anomaly_engine_unavailable"), path
        assert "관리자" in answer.json()["message"]
    assert jobs() == before
    # The other types do not ask for this engine.
    other = create(api, "다른 검사", "classification")
    assert (api.get(f"/api/v2/projects/{other}/training/estimate").json()["trainingDevice"] or {}).get(
        "state") != "engine_missing"


def test_model_name_and_export_timestamp_use_shared_display_format(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    stamp = local_timestamp("2026-12-02T01:02:33Z", ZoneInfo("UTC"))
    assert stamp == "2026-12-02 10:02"
    assert model_name("classification", {"recipe": "frozen_resnet18"}) == "빠른 분류"
