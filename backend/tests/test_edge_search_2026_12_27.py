"""An automatic search may resume only with the good label it started with."""
from pathlib import Path

from backend.api.v2 import designation, search_jobs, store
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_automatic_training_restart import _child, _project, _search


def test_repair_precedes_search_recovery(monkeypatch, server):
    from fastapi.testclient import TestClient
    app, _ = server
    order = []
    monkeypatch.setattr(designation, "migrate_all", lambda app: order.append("repair"))
    monkeypatch.setattr(search_jobs, "recover", lambda app: order.append("search"))
    with TestClient(app):
        assert order == ["repair", "search"]


def test_changed_good_label_ends_search(server):
    app, api = server
    project = _project(app, create(api))
    with store.transaction(project) as state:
        state.update(normal_label="긁힘", labels=["양품", "긁힘"], explicit_roles=True)
    jid = _search(project, [dict(options={}, state="done", jobId=_child(), validation={}),
                            dict(options={}, state="queued", jobId=None)], policy=dict(normal_label="양품"))
    assert search_jobs.recover_project(Path(project["project_dir"]), resume=True) == []
    entry = store.job_entry(project, jid)
    assert entry["last_state"] == "failed" and entry["candidates"][1]["state"] == "cancelled"
    assert "양품" in entry["error"] and "다시" in entry["error"]


def test_role_rename_resumes_but_changed_back_stops(server):
    app, api = server
    project = _project(app, create(api, "탐색 기준"))
    with store.transaction(project) as state:
        state.update(normal_label="정상", normal_aliases=["양품"], labels=["정상", "긁힘"], normalRevision=2)
    row = dict(options={}, state="queued", jobId=None)
    same = _search(project, [row], policy=dict(normal_label="양품", normalRevision=2))
    changed = _search(project, [row], policy=dict(normal_label="정상", normalRevision=0))
    assert search_jobs.recover_project(Path(project["project_dir"]), resume=True) == [(same, 0)]
    assert store.job_entry(project, changed)["last_state"] == "failed"
