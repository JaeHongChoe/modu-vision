import json
from pathlib import Path
import uuid

from backend.api.v2 import inspection, lifecycle, routes, store
from backend.engine.job_store import ledger
from backend.tests.test_api_v2 import create, server


def test_model_and_run_lifecycle(server, monkeypatch):
    app, api = server
    project_id = create(api, "보관")
    prefix = f"/api/v2/projects/{project_id}"
    project = next(routes_project(path) for path in Path(app.state.project_dir).iterdir()
                   if not path.name.startswith(".") and store.is_v2_project(path)
                   and routes_project(path)["id"] == project_id)
    model_id, run_id = uuid.uuid4().hex, uuid.uuid4().hex
    model = Path(project["models_dir"]) / model_id
    model.mkdir()
    (model/"model.onnx").write_bytes(b"weights")
    root = inspection.home(project)/run_id
    root.mkdir(parents=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId=model_id, mode="inspection",
                                                                  createdAt="2026-12-02T00:00:00Z")),))
        db.execute("create table photos(id integer primary key,result text,decision text)")
    jobs = ledger()
    jobs.submit(dict(workspace_id="local",project_id=project_id,actor_id="test",mode="local"),
                project["project_dir"], "inspection", {}, job_id=run_id)
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", last_state="done", evaluation={"total": 8})
        state["activeModelId"] = model_id
    assert api.get(prefix+"/disk-usage").json()["bytes"]["models"] == len(b"weights")
    assert api.delete(prefix+f"/models/{model_id}").json()["code"] == "model_active"
    assert api.post(prefix+f"/inspections/{run_id}/archive").json()["code"] == "inspection_active"
    with store.transaction(project) as state:
        state.pop("activeModelId")
    jobs.transition(run_id,jobs.get(run_id).revision,"complete")
    assert api.delete(prefix+f"/models/{model_id}").json()["code"] == "model_inspection_reference"
    assert api.delete(prefix+f"/inspections/{run_id}").json()["code"] == "inspection_not_archived"
    assert api.post(prefix+f"/inspections/{run_id}/archive").json()["archivedAt"]
    assert api.get(prefix + "/inspections?archive=active").json()["items"] == []
    archived, = api.get(prefix + "/inspections?archive=archived").json()["items"]
    assert archived["id"] == run_id and archived["archivedAt"] and archived["deletedAt"] is None
    assert api.get(prefix + "/inspections?archive=archived&modelId=other").json()["items"] == []
    with monkeypatch.context() as active:
        active.setattr(routes, "_active_jobs", lambda *args, **kwargs: {"job":"running"})
        assert api.delete(prefix+f"/models/{model_id}").json()["code"] == "model_job_active"
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: None)
    assert api.delete(prefix+f"/models/{model_id}").json()["deletedAt"]
    assert not model.exists()
    assert api.get(prefix+f"/models/{model_id}/results").json()["total"] == 8
    assert api.delete(prefix+f"/inspections/{run_id}").json()["deletedAt"]
    assert not root.exists()
    assert api.get(prefix + "/inspections").json()["items"] == []
    deleted, = api.get(prefix + "/inspections?archive=deleted").json()["items"]
    assert deleted["id"] == run_id and deleted["archivedAt"] and deleted["deletedAt"]
    assert [r["action"] for r in api.get(prefix+"/artifact-audit").json()["items"]] == [
        "archive_inspection","delete_model","delete_inspection"]


def routes_project(path):
    from backend.api.routes_project import _load_project_unfenced
    return _load_project_unfenced(path)


def test_disk_refuses_before_training(server, monkeypatch):
    _, api = server
    project_id = create(api, "디스크")
    monkeypatch.setattr(lifecycle, "capacity", lambda _: (100,1,2))
    response = api.post(f"/api/v2/projects/{project_id}/training", json={})
    assert response.status_code == 507, response.text
    assert response.json()["code"] == "disk_nearly_full"
