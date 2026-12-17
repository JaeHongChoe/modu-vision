"""Acceptance review: the inspection list never opens a run folder under a name that is not a run identifier.

The list reads every inspection the job ledger holds for the project. Each entry is opened (and its worker started
again if it was running) only when its identifier has the form the server gives runs, as the single-run routes
require; the load work that stopped re-reading the project for every run must not have dropped that check.
"""
import json
import sqlite3

from fastapi.testclient import TestClient

from backend.tests.test_api_v2 import create


def test_an_inspection_whose_ledger_name_is_not_a_run_identifier_is_never_opened(tmp_path, monkeypatch):
    from backend.api.v2 import inspection
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token}, raise_server_exceptions=False)
    pid = create(api, "검사 식별자")
    seen = {}
    real = inspection.recover_staging
    monkeypatch.setattr(inspection, "recover_staging", lambda project: (seen.setdefault("project", project), real(project))[1])
    listed = api.get(f"/api/v2/projects/{pid}/inspections")
    assert listed.status_code == 200 and listed.json()["items"] == [], listed.text
    project = seen["project"]

    name = "not-a-run-identifier"
    root = inspection.home(project) / name
    root.mkdir(parents=True)
    with sqlite3.connect(root / "run.sqlite") as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values (?)", (json.dumps({"mode": "inspection"}),))
    inspection.ledger().submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                               project["project_dir"], "inspection", {"mode": "inspection"}, job_id=name)
    launched, opened = [], []
    monkeypatch.setattr(inspection, "launch", lambda request, project, folder: launched.append(folder))
    real_status = inspection.status
    monkeypatch.setattr(inspection, "status", lambda folder, **kw: (opened.append(folder), real_status(folder, **kw))[1])

    listed = api.get(f"/api/v2/projects/{pid}/inspections")
    assert launched == [] and opened == [], (listed.status_code, launched, opened)
    assert listed.status_code != 200 or all(item["id"] != name for item in listed.json()["items"]), listed.text
