import hashlib
import json
import threading

import pytest

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import decision_records, inspection, store
from backend.tests.test_api_v2 import create, png, server, wait


def test_proposal_dedup_and_holdout_refusals(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-"+pid)))
    root = inspection.home(project)/("a"*32)
    root.mkdir(parents=True)
    data = png()
    digest = hashlib.sha256(data).hexdigest()
    (root/"1").write_bytes(data)
    did = root.name+"-1"
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'photo.png',?,null,null,null)", (json.dumps({"verdict":"NG"}),))
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db,dict(decisionId=did,time="2026-01-01",source="run",name="photo.png",photoHash=digest))
    base = f"/api/v2/projects/{pid}/field"
    assert api.post(base+"/candidates",json={"decisionId":did}).status_code == 409
    with inspection.connection(root) as db:
        db.execute("update photos set decision='NG',reviewer='operator',reviewedAt='2026-01-02'")
    item = api.post(base+"/candidates",json={"decisionId":did})
    assert item.is_success, item.text
    assert api.post(base+"/candidates",json={"decisionId":did}).json() == item.json()
    state = store.read_state(project)
    photo, = state["photos"].values()
    assert photo["pendingLabel"] == "NG" and photo["label"] is None
    assert item.json()["provenance"][0]["reviewer"] == "operator"
    assert api.post(base+"/holdout",json={"decisionIds":[did]}).status_code == 409
    summary = api.get(base).json()
    assert summary["confirmed"] == 0
    assert summary["byDecisionAgreement"] == {"NG": {"agree": 1, "disagree": 0, "unknown": 0}}


@pytest.mark.parametrize("slow", [False, True])
def test_frozen_holdout_comparison_precedes_activation(server, monkeypatch, slow):
    from datetime import datetime, timezone
    from backend.api.v2 import routes
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-"+pid)))
    root = inspection.home(project)/("b"*32)
    root.mkdir(parents=True)
    data = png(99)
    (root/"1").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    did = root.name+"-1"
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'held.png',?,'NG','reviewer','2026-01-02')",(json.dumps({"verdict":"REVIEW"}),))
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db,dict(decisionId=did,time=datetime.now(timezone.utc).isoformat(),source="run",name="held.png",photoHash=digest))
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project) as state:
        from backend.api.v2 import model_manifests
        store.add_job(state,"active","training",last_state="done", manifestDigest=model_manifests.freeze(project, state, {}))
        state["activeModelId"]="active"
    assert api.post(base+"/field/holdout",json={"decisionIds":[did]}).json() == {"count":1}
    assert api.post(base+"/field/candidates",json={"decisionId":did}).status_code == 409
    assert api.post(base+"/imports",files={"files":("copy.png",data)}).status_code == 409
    with store.transaction(project) as state:
        digest = model_manifests.freeze(project, state, {})
        store.add_job(state,"candidate","training",usedFieldCandidates=True,last_state="done", manifestDigest=digest)
    monkeypatch.setattr(routes,"_model",lambda *args: {})
    release = threading.Event()
    if slow:
        from backend.api.v2 import evaluation_jobs
        monkeypatch.setattr(evaluation_jobs, "WAIT_SECONDS", .05)
    def predict(request, project, mid, image, name, **kwargs):
        if slow:
            assert release.wait(5)
        assert image == data
        return {"verdict":"OK" if mid == "active" else "NG"}
    monkeypatch.setattr(routes,"_predict",predict)
    assert api.put(base+"/models/candidate/active").status_code == 409
    report = api.post(base+"/field/compare/candidate")
    if slow:
        try:
            assert report.status_code == 202
            with store.transaction(project) as live:
                live["variant"] = "edited during field inference"
        finally:
            release.set()
        result = wait(api,pid,report.json()["id"])["result"]
    else:
        assert report.status_code == 200
        result = report.json()
    assert result["correct"] == {"active":0,"candidate":1}, result
    assert store.read_state(project)["activeModelId"] == "active"
    assert api.put(base+"/models/candidate/active").json()["activeModelId"] == "candidate"
