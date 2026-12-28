"""The project list shows the state that the worker or startup recovered, without writing it.

The list names no project in its path, so its request carries no project scope. No worker runs here: the engine's own
records are written directly, and nothing between the list and those records is replaced.
"""
import logging
import time

import pytest

from backend.api import routes_training
from backend.api.v2 import photo_pages, routes, store
from backend.tests.test_team_server import login, team as team_server  # noqa: F401  (fixture)

JOB = "job_" + "a" * 32


@pytest.fixture
def ledger_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "user_data"))


@pytest.fixture
def site(ledger_folder, team_server):  # noqa: F811
    """A signed-in team server with two projects; the first one's newest training was last seen active."""
    app, client = team_server
    core = app.state.core
    headers = login(client, "admin")
    ids = [client.post("/api/v2/projects", headers=headers, json={"name": name, "task": "classification"}).json()["id"]
           for name in ("학습한 프로젝트", "다른 프로젝트")]
    root = next(core.state.project_dir.glob("*-" + ids[0]))
    from backend.api.routes_project import _load_project_unfenced
    project = _load_project_unfenced(root)

    def last_seen(state):
        with store.project_lock(project), photo_pages.connection(project) as db:
            db.execute("DELETE FROM jobs WHERE id=?", (JOB,))
            photo_pages.insert_jobs(db, {JOB: {"kind": "training", "created_at": time.time() - 60, "last_state": state,
                                               "speed": "fast", "created_by": "admin"}})

    def listed():
        rows = client.get("/api/v2/projects").json()["items"]
        assert {row["id"] for row in rows} == set(ids)
        return next(row for row in rows if row["id"] == ids[0])["lastTraining"]

    def ledger_job(output):
        registry = core.state.context_registry
        context = registry.context(project, None)
        jobs = routes_training.job_ledger()
        ref = jobs.submit(context, registry.project_key(context), "training",
                          {"task": "classification", "dataset_path": str(root)}, JOB, job_id=JOB, output_dir=str(output))
        return jobs, ref

    return project, last_seen, listed, ledger_job, lambda: routes.recover_trainings(core, project)


def quiet(caplog):
    return not [r for r in caplog.records if "Could not update the project training record" in r.getMessage()]


@pytest.mark.parametrize("engine, seen_before", [("queued", "queued"), ("running", "queued")])
def test_a_waiting_or_running_training_is_read_without_an_error(site, monkeypatch, caplog, tmp_path, engine, seen_before):
    _, last_seen, listed, ledger_job, recover = site
    output = tmp_path / "output"
    ledger_job(output)
    last_seen(seen_before)
    record = routes_training.JobRecord(job_id=JOB, task="classification", preset="fast", dataset_path="",
                                       output_dir=str(output), status=engine)
    monkeypatch.setitem(routes_training.training_job_manager._jobs, JOB, record)
    with caplog.at_level(logging.WARNING):
        assert listed()["state"] == seen_before
        recover()
        last = listed()
    assert (last["id"], last["state"]) == (JOB, engine)
    assert quiet(caplog), caplog.text


@pytest.mark.parametrize("event", ["fail", "interrupt"])
def test_a_training_that_only_the_ledger_knows_gives_its_own_cause(site, monkeypatch, caplog, tmp_path, event):
    """Before, the list wrote "no record of this training" over the real cause, and the project page kept that."""
    from backend.api.routes_project import get_current_project

    project, last_seen, listed, ledger_job, recover = site
    jobs, ref = ledger_job(tmp_path / "output")
    ref = jobs.transition(ref.id, ref.revision, "start")
    jobs.transition(ref.id, ref.revision, event, {"reason": "CUDA error: out of memory"})
    last_seen("running")
    asked, read_receipt = [], routes_training._completed_receipt_record

    def receipt(job_id, request):
        asked.append(get_current_project(request)["id"])
        return read_receipt(job_id, request)

    monkeypatch.setattr(routes_training, "_completed_receipt_record", receipt)
    with caplog.at_level(logging.WARNING):
        recover()
        assert asked and set(asked) == {project["id"]}
        asked.clear()
        last = listed()
    assert (last["id"], last["state"], last["failure"]["code"]) == (JOB, "failed", "out_of_memory")
    assert "학습 기록을 찾을 수 없습니다" not in store.job_entry(project, JOB)["error"]
    assert not asked  # the list never asks the engine to settle the receipt
    assert quiet(caplog), caplog.text


def test_restart_retries_publication_without_a_live_worker(site, monkeypatch, tmp_path):
    project, last_seen, listed, ledger_job, recover = site
    jobs, ref = ledger_job(tmp_path / "output")
    ref = jobs.transition(ref.id, ref.revision, "start")
    jobs.transition(ref.id, ref.revision, "fail", {"reason": "CUDA error: out of memory"})
    last_seen("running")
    manager = routes_training.TrainingJobManager()
    monkeypatch.setattr(routes_training, "training_job_manager", manager)
    publish = routes.record_training
    attempts = []

    def busy_once(*args):
        attempts.append(args[-1])
        if len(attempts) == 1:
            raise OSError("busy")
        return publish(*args)

    monkeypatch.setattr(routes, "record_training", busy_once)
    recover()
    assert JOB not in manager._jobs and listed()["state"] == "running"
    assert routes_training._own_data_folder(jobs.path.parent)
    routes_training._ledger_maintenance_tick(manager, jobs)
    assert store.job_entry(project, JOB)["last_state"] == "failed"
    assert listed()["failure"]["code"] == "out_of_memory"
    routes_training._ledger_maintenance_tick(manager, jobs)
    assert attempts == [JOB, JOB]
