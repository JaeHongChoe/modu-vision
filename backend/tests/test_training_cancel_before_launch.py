"""Stop after the launcher read the accepted revision, before its attempt CAS."""

from threading import Event

import pytest

from backend.engine.job_store import JobStore
from backend.tests.test_api_v2 import (
    create,
    imported,
    installed_optional_task_engines,
    server,
    wait,
)


@pytest.mark.parametrize("api_version", ["v2", "legacy"])
def test_durable_cancel_between_read_and_begin_attempt(
    server, monkeypatch, api_version
):
    _, api = server
    project = create(api, "첫 시도 전 중지")
    imported(api, project, per_label=3)
    base = f"/api/v2/projects/{project}"
    reached, resume = Event(), Event()
    begin = JobStore.begin_attempt

    def pause_before_cas(store, job_id, revision, executor, *args):
        if executor == "local":
            reached.set()
            assert resume.wait(20)
        return begin(store, job_id, revision, executor, *args)

    monkeypatch.setattr(JobStore, "begin_attempt", pause_before_cas)
    try:
        job = api.post(base + "/training", json={}).json()["id"]
        assert reached.wait(10)
        if api_version == "legacy":
            api.post(
                "/api/training/stop",
                json={"job_id": job},
                headers={"X-Vision-Project": project},
            ).raise_for_status()
        else:
            api.post(f"{base}/jobs/{job}/cancel").raise_for_status()
    finally:
        resume.set()
    stopped = wait(api, project, job, timeout=20)
    assert stopped["state"] == "stopped", stopped
    assert stopped["cancel"] == dict(
        requested=True, exitConfirmed=True, reservationReleased=True
    )
    from backend.engine.job_store import ledger

    assert ledger().attempts(job) == []
    assert ledger().record(job)["state"] == "aborted"


def test_v2_cancel_before_engine_reservation_prevents_first_attempt(server, monkeypatch):
    from backend.api import routes_training
    from backend.engine.job_store import ledger

    _, api = server
    pid = create(api)
    imported(api, pid, per_label=3)
    base = f"/api/v2/projects/{pid}"
    reached, resume = Event(), Event()
    reserve = routes_training._reserve_training_job

    def pause(*args):
        reached.set()
        assert resume.wait(15)
        return reserve(*args)

    monkeypatch.setattr(routes_training, "_reserve_training_job", pause)
    try:
        accepted = api.post(base + "/training", json={})
        assert accepted.status_code == 202
        jid = accepted.json()["id"]
        assert reached.wait(10)
        api.post(base + f"/jobs/{jid}/cancel").raise_for_status()
    finally:
        resume.set()
    assert wait(api,pid,jid)["state"] == "stopped"
    assert ledger().attempts(jid) == []
    assert ledger().record(jid)["state"] == "aborted"


def test_read_project_while_cancelled_preparation_returns_its_slot(server, monkeypatch):
    """A project reader needs the frozen photos until stopping has been published as stopped."""
    import sqlite3

    from backend.api.v2 import training_preparation
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = server
    pid = create(api, "준비 중 중지와 조회")
    imported(api, pid, per_label=3)
    base = f"/api/v2/projects/{pid}"
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    entered, go, returned, release = Event(), Event(), Event(), Event()
    worker = training_preparation.worker

    def wait_for_cancel(*args):
        entered.set()
        assert go.wait(15)
        cancelled = worker(*args)
        if cancelled:
            returned.set()
            assert release.wait(15)
        return cancelled

    monkeypatch.setattr(training_preparation, "worker", wait_for_cancel)
    try:
        receipt = api.post(base + "/training", json={})
        assert receipt.status_code == 202 and entered.wait(10)
        jid = receipt.json()["id"]
        snapshot = training_preparation.path(project, receipt.json()["inputReference"])
        assert api.post(f"{base}/jobs/{jid}/cancel").json()["state"] == "stopping"
        go.set()
        assert returned.wait(10)
        view = api.get(base)
        assert view.status_code == 200
        assert view.json()["latestJob"]["state"] == "stopping"
        assert any(change["modelId"] == jid and change["count"] == 0 for change in view.json()["inputChanges"])
        assert snapshot.is_file()
    finally:
        go.set()
        release.set()
    assert wait(api, pid, jid)["state"] == "stopped"
    assert api.get(base).json()["inputChanges"] == []
    assert not snapshot.exists()
    with pytest.raises(sqlite3.OperationalError):
        training_preparation.recorded(project, receipt.json()["inputReference"])
    assert not snapshot.exists()


@pytest.mark.parametrize("family", [
    "classification", "classification_advanced", "detection", "segmentation", "anomaly", "text_reading", "image_enhancement",
])
def test_cancel_during_photo_preparation(server, monkeypatch, tmp_path, family, installed_optional_task_engines):
    import sys

    from backend.api.routes_training import training_job_manager
    from backend.api.v2 import enhancement, store, training_preparation
    from backend.engine import ocr_runtime
    from backend.tests.test_api_v2 import png
    from backend.tests.test_api_v2_lifecycle import routes_project
    from backend.tests.test_api_v2_segmentation import sample

    app, api = server
    advanced = family == "classification_advanced"
    if advanced:
        family = "classification"
    pid = create(api, family, family)
    base = f"/api/v2/projects/{pid}"
    endpoint = base + "/training"
    payload = {"advanced": {"epochs": 2}} if advanced else {}
    if family in ("detection", "segmentation"):
        payload["confirmations"] = ["pretrained_required"]
    if family == "classification":
        imported(api, pid, per_label=3)
    else:
        files = [("files", (f"{i}.png", png(30 + i, i), "image/png")) for i in range(12)]
        if family == "segmentation":
            files = [file for i in range(12) for file in sample(i)]
        data = {"label": "good"} if family == "anomaly" else {}
        upload = api.post(base + "/imports", files=files, data=data)
        upload.raise_for_status()
        assert wait(api, pid, upload.json()["id"])["state"] == "done"
        photos = api.get(base + "/photos").json()["items"]
        if family == "detection":
            api.post(base + "/labels", json={"name": "pit"}).raise_for_status()
            for i, photo in enumerate(photos):
                boxes = [dict(id="one", cls="pit", x=3, y=3, w=20, h=20)] if i % 2 else []
                api.put(f"{base}/photos/{photo['id']}/annotation",
                        json=dict(revision=0, reviewed=True, boxes=boxes)).raise_for_status()
        elif family == "text_reading":
            monkeypatch.setenv("MODU_OCR_WEIGHTS", str(tmp_path))
            monkeypatch.setenv("MODU_OCR_TRAIN_PYTHON", sys.executable)
            monkeypatch.setattr(ocr_runtime, "load", lambda *args: (None, None, None))
            reader = api.post(base + "/ocr/readers", json=dict(
                referencePhotoId=photos[0]["id"], regions=[dict(box=[0, 0, 32, 32])]))
            reader.raise_for_status()
            endpoint = f"{base}/models/{reader.json()['modelId']}/ocr/fine-tune"
            payload = dict(epochs=1)
        elif family == "image_enhancement":
            monkeypatch.setattr(enhancement, "engine", lambda: sys.executable)
            payload = dict(restoration=dict(pairs=[dict(highPhotoId=p["id"], scene=p["name"])
                                                   for p in photos], degradation={}, epochs=1))

    opened, resume = Event(), Event()
    original = training_preparation.recorded

    def pause_before_read(project, ref):
        opened.set()
        assert resume.wait(30)
        return original(project, ref)

    monkeypatch.setattr(training_preparation, "recorded", pause_before_read)
    leases = training_job_manager._leases
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    try:
        response = api.post(endpoint, json=payload)
        assert response.status_code == 202, response.text
        jid = response.json()["id"]
        assert opened.wait(15)
        assert leases.acquire(jid, "preparation-test-host", "cuda:0")
        cancel = f"{base}/jobs/{jid}/cancel"
        ack = api.post(cancel)
        assert ack.status_code == 202
        assert ack.json()["state"] == "stopping"
        pending = dict(requested=True, exitConfirmed=False, reservationReleased=False)
        assert ack.json()["cancel"] == pending
        assert api.post(cancel).json()["cancel"] == pending
        assert store.job_entry(project, jid)["cancel"] == pending
        assert any(row["job_id"] == jid for row in leases.list())
    finally:
        resume.set()

    stopped = wait(api, pid, jid)
    assert stopped["state"] == "stopped"
    confirmed = dict(requested=True, exitConfirmed=True, reservationReleased=True)
    assert stopped["cancel"] == api.post(cancel).json()["cancel"] == confirmed
    assert store.job_entry(project, jid)["cancel"] == confirmed
    if family == "classification":
        record = api.get(base + "/trainings").json()["items"][0]
        assert record["id"] == jid
        assert record["kind"] == ("advanced" if advanced else "quick")
        assert record["state"] == "stopped" and record["finishedAt"]
        assert record["durationSeconds"] >= 0
    assert not training_preparation.path(project, stopped["inputReference"]).exists()
    assert not any(row["job_id"] == jid for row in leases.list())
