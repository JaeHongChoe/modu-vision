"""Automatic training continues after a backend restart (follow-up r3-progress, V2 and V3).

A search is resumed from its persisted plan: a candidate whose training worker outlived the restart is followed to its
end, a candidate whose training was lost with the server is trained again once with the reason recorded, and a second
loss fails it with that reason. Nothing is silently dropped. The real-engine journey also checks that every finished
candidate of the automatic training is evaluated on the same fixed test photos (V3).
"""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.api.v2 import photo_pages, search_jobs, store
from backend.engine.job_store import UnknownJob
from backend.tests.test_api_v2 import create, imported, server, wait  # noqa: F401  (fixture)
from backend.tests.test_operating_model import _project


class Ledger:
    def __init__(self, states):
        self.states = states
        self.cancelled = []

    def record(self, job_id):
        if job_id not in self.states:
            raise UnknownJob(job_id)
        return dict(kind="training", state=self.states[job_id], output_dir=self.root / "models" / job_id)

    def request_cancel(self, job_id, actor, reason):
        self.cancelled.append(job_id)


def _search(project, rows, **extra):
    jid = "search_" + uuid4().hex
    entry = dict(dict(kind="search", automatic=True, created_by="process-token", last_state="running", runs=1,
                      maxRuns=len(rows), candidates=rows, policy={}), **extra)
    with store.project_lock(project), photo_pages.connection(project) as db:
        state = {"jobs": {}}
        store.add_job(state, jid, "search", **{k: v for k, v in entry.items() if k != "kind"})
        photo_pages.insert_jobs(db, state["jobs"])
    return jid


def _child():
    return "job_" + uuid4().hex


def _ledger(monkeypatch, project, states):
    from backend.api import routes_training
    ledger = Ledger(states)
    ledger.root = Path(project["project_dir"]).resolve()
    monkeypatch.setattr(routes_training, "job_ledger", lambda: ledger)
    monkeypatch.setattr(search_jobs, "stop_child", lambda request, child: ledger.cancelled.append(child))
    return ledger


def test_a_lost_candidate_is_trained_again_once_with_its_reason(server, monkeypatch):  # noqa: F811
    app, api = server
    project = _project(app, create(api, "재시작 이어 학습"))
    lost = _child()
    jid = _search(project, [dict(options={}, state="training", jobId=lost, startedAt=1.0),
                            dict(options={"augmentation": "none"}, state="queued", jobId=None)])
    _ledger(monkeypatch, project, {lost: "interrupted"})
    resumable = search_jobs.recover_project(Path(project["project_dir"]), resume=True)
    assert resumable == [(jid, 0)]
    entry = store.job_entry(project, jid)
    first = entry["candidates"][0]
    assert entry["last_state"] == "running" and entry.get("resumedAt")
    assert first["state"] == "queued" and first["jobId"] is None and first["restarts"] == 1
    assert first["note"] == search_jobs.CANDIDATE_LOST and first["lostJobIds"] == [lost]

    # The same candidate lost again: it fails with the reason, and the search goes on with the next one.
    again = _child()
    with store.project_lock(project):
        entry["candidates"][0].update(state="training", jobId=again)
        search_jobs.save(project, jid, entry)
    _ledger(monkeypatch, project, {})
    assert search_jobs.recover_project(Path(project["project_dir"]), resume=True) == [(jid, 1)]
    entry = store.job_entry(project, jid)
    assert entry["candidates"][0]["state"] == "failed"
    assert entry["candidates"][0]["error"] == search_jobs.CANDIDATE_LOST_TWICE
    assert entry["last_state"] == "running" and entry["candidates"][1]["state"] == "queued"

    # With no other candidate left, that reason is the reason of the search.
    with store.project_lock(project):
        entry["candidates"][1].update(state="failed", error="둘째 후보의 원인입니다.")
        search_jobs.save(project, jid, entry)
    assert search_jobs.recover_project(Path(project["project_dir"]), resume=True) == []
    entry = store.job_entry(project, jid)
    assert entry["last_state"] == "failed" and entry["error"] == search_jobs.CANDIDATE_LOST_TWICE


def test_a_surviving_candidate_is_followed_and_later_candidates_still_run(server, monkeypatch):  # noqa: F811
    app, api = server
    project = _project(app, create(api, "재시작 계속"))
    alive = _child()
    jid = _search(project, [dict(options={}, state="done", jobId=_child(), validation={}),
                            dict(options={"inputSize": 320}, state="training", jobId=alive),
                            dict(options={"augmentation": "none"}, state="queued", jobId=None)], runs=2)
    ledger = _ledger(monkeypatch, project, {alive: "running"})
    assert search_jobs.recover_project(Path(project["project_dir"]), resume=True) == [(jid, 1)]
    entry = store.job_entry(project, jid)
    assert [row["state"] for row in entry["candidates"]] == ["done", "training", "queued"]
    assert entry["candidates"][1]["jobId"] == alive and not ledger.cancelled


@pytest.mark.parametrize("late", [1, 99])
def test_a_candidate_is_left_only_when_its_end_is_known(server, monkeypatch, late):  # noqa: F811
    """A model can be complete before the ledger commits its end. That view records no duration, so the search reads it
    again; a ledger that never tells the end does not hold the search."""
    app, api = server
    project = _project(app, create(api, "종료 시각"))
    child = _child()
    jid = _search(project, [dict(options={}, state="training", jobId=child, startedAt=1.0)])
    with store.transaction(project) as state:
        store.add_job(state, child, "training", last_state="done")
    views = []

    def view(request, project, job, entry=None):
        views.append(job)
        ended = "2026-12-22T00:00:00Z" if len(views) > late else None
        return dict(id=job, state="done", finishedAt=ended, elapsedSeconds=14.2 if ended else 14.3)

    monkeypatch.setattr(search_jobs, "child_view", view)
    monkeypatch.setattr(search_jobs.time, "sleep", lambda seconds: None)
    search_jobs.run(SimpleNamespace(app=app), project, jid)
    entry = store.job_entry(project, jid)
    assert entry["last_state"] == "done" and entry["selectedModelId"] == child
    assert len(views) == min(late, search_jobs.END_CHECKS) + 1
    assert bool(entry["candidates"][0]["progress"]["finishedAt"]) is (late == 1)


def test_a_search_being_stopped_finishes_stopping(server, monkeypatch):  # noqa: F811
    app, api = server
    project = _project(app, create(api, "재시작 중지"))
    alive = _child()
    jid = _search(project, [dict(options={}, state="training", jobId=alive),
                            dict(options={}, state="cancelled", jobId=None)], last_state="stopping")
    ledger = _ledger(monkeypatch, project, {alive: "running"})
    assert search_jobs.recover_project(Path(project["project_dir"]), resume=True) == [(jid, 0)]
    assert alive in ledger.cancelled
    assert store.job_entry(project, jid)["last_state"] == "stopping"


def test_without_resume_the_search_fails_with_the_restart(server, monkeypatch):  # noqa: F811
    app, api = server
    project = _project(app, create(api, "재시작 실패"))
    alive = _child()
    jid = _search(project, [dict(options={}, state="training", jobId=alive),
                            dict(options={}, state="queued", jobId=None)])
    ledger = _ledger(monkeypatch, project, {alive: "running"})
    assert search_jobs.recover_project(Path(project["project_dir"])) == []
    entry = store.job_entry(project, jid)
    assert entry["error"] == search_jobs.RESTARTED and alive in ledger.cancelled
    assert entry["candidates"][1]["state"] == "cancelled"


class _Accounts:
    """The team server's account store as resume_actor reads it (AccountStore.users() public records)."""

    def __init__(self, *users):
        self.rows = [dict(id=f"u-{name}", username=name, display_name=None, administrator=admin, disabled=disabled,
                          password_change_required=False) for name, admin, disabled in users]

    def users(self, **_):
        return list(self.rows)


def test_a_resumed_search_runs_with_its_project_scope_and_no_client_credentials(server, monkeypatch):  # noqa: F811
    from backend.api.v2 import access
    app, api = server
    project = _project(app, create(api, "재시작 범위"))
    # A single-user server has no accounts: the resumed search runs as the process, like the request that started it.
    request = search_jobs.resume_request(app, project, {"created_by": "kim"})
    assert request.state.scoped_project["id"] == project["id"]
    assert request.state.project_context.project_id == project["id"]
    assert not hasattr(request.state, "team_actor")
    assert request.headers.get("idempotency-key") is None and not request.headers.get("x-vision-token")
    # On a team server it runs as the account that started it, with that account's full record (not more rights).
    accounts = _Accounts(("kim", False, False), ("lee", False, True))
    monkeypatch.setattr(app.state, "team_accounts", accounts, raising=False)
    actor = search_jobs.resume_request(app, project, {"created_by": "kim"}).state.team_actor
    assert actor["id"] == "u-kim" and actor["administrator"] is False
    assert access.role({"accessMode": "team", "teamDefaultRole": "member"}, actor) != "admin"
    assert not hasattr(search_jobs.resume_request(app, project, {"created_by": "process-token"}).state, "team_actor")
    for gone in ("lee", "park"):  # disabled, deleted
        with pytest.raises(LookupError):
            search_jobs.resume_request(app, project, {"created_by": gone})


def test_a_search_whose_account_is_gone_ends_with_that_reason_and_stops_its_candidate(server, monkeypatch):  # noqa: F811
    app, api = server
    project = _project(app, create(api, "재시작 계정 없음"))
    alive = _child()
    jid = _search(project, [dict(options={}, state="training", jobId=alive),
                            dict(options={}, state="queued", jobId=None)], created_by="park")
    ledger = _ledger(monkeypatch, project, {alive: "running"})
    monkeypatch.setattr(app.state, "team_accounts", _Accounts(("kim", True, False)), raising=False)
    search_jobs.resume(app, project, jid, 0)
    entry = store.job_entry(project, jid)
    assert entry["last_state"] == "failed" and entry["error"] == search_jobs.ACCOUNT_GONE
    assert [row["state"] for row in entry["candidates"]] == ["cancelled", "cancelled"]
    assert alive in ledger.cancelled


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
def test_automatic_training_continues_after_a_restart_and_candidates_get_test_photos(tmp_path):
    from backend.tests.learnable_photos import imported_learnable
    from backend.tests.test_getitune_journey import EVERY_CANDIDATE, live_daemon

    with live_daemon(tmp_path, setup=EVERY_CANDIDATE) as start:
        api, daemon = start()
        pid = create(api)
        imported_learnable(api, pid, per_label=40)
        base = f"/api/v2/projects/{pid}"
        job = api.post(base + "/training", json={"candidateBudget": 2, "speed": "fast"})
        assert job.status_code == 202, job.text
        sid = job.json()["id"]
        # A training from nothing has one setting (scratch_recipe), so without the feature model it is one candidate.
        planned = 2 if api.get(base + "/training/catalogue").json()["default"] == "frozen_resnet18" else 1
        live = wait(api, pid, sid, timeout=600, while_moving=True, condition=lambda v: any(
            (c.get("progress") or {}).get("stage") == "training" for c in v["candidates"]))
        estimate = live["timeEstimate"]
        assert estimate["totalCandidates"] == planned and estimate["elapsedSeconds"] is not None
        assert estimate["basis"] in ("estimating", "pace", "history", "finishing")
        daemon.kill()
        daemon.wait(timeout=30)
        api, _ = start()
        done = wait(api, pid, sid, timeout=900, while_moving=True)
        assert done["state"] == "done", done
        assert [c["state"] for c in done["candidates"]] == ["done"] * planned, done["candidates"]
        assert done["selectedModelId"] and done["runs"] == planned
        assert done["timeEstimate"]["basis"] == "done" and done["timeEstimate"]["finishedCandidates"] == planned
        # V3: the candidate the search did not choose is evaluated on the same fixed test photos.
        assert done["selectedModelId"] in [c["jobId"] for c in done["candidates"]]
        for model in [c["jobId"] for c in done["candidates"]]:
            result = api.get(f"{base}/models/{model}/results")
            assert result.status_code == 200, result.text
            assert result.json()["split"] == "test" and not result.json()["usedForSelection"]
            forecast = api.get(f"{base}/models/{model}/routing-forecast")
            assert forecast.status_code == 200, forecast.text
            assert forecast.json()["evaluation"]["split"] == "test"
            preview = api.get(f"{base}/models/{model}/designation-preview").json()
            assert preview["candidateTest"] and preview["candidateTest"]["split"] == "test"
