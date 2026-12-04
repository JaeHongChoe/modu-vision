"""Run as a standalone pytest module under backend/tests to apply isolated backend stores."""
import io
import json
import time

import pytest
from PIL import Image

from backend.tests.test_api_v2 import create, server, wait


@pytest.mark.parametrize("size", [5000, 20000, 50000])
def test_scale(server, size):
    _, client = server
    project = create(client, f"scale-{size}")
    base = f"/api/v2/projects/{project}"
    start = time.monotonic()
    for offset in range(0, size, 500):
        files, paths = [], []
        for i in range(offset, offset + 500):
            buffer = io.BytesIO()
            Image.new("RGB", (96, 64), (i % 256, i // 256, 40)).save(buffer, "PNG")
            name = f"{i}.png"
            paths.append(f"data/{('OK','NG')[i % 2]}/{name}")
            files.append(("files", (name, buffer.getvalue(), "image/png")))
        res = client.post(base + "/imports", files=files, data={"relativePaths": paths})
        assert res.status_code == 202, res.text
    imported = time.monotonic() - start
    start = time.monotonic()
    res = client.post(base + "/training", json={"speed": "fast"})
    accepted = time.monotonic() - start
    assert res.status_code == 202, res.text
    jid = res.json()["id"]
    try:
        view = wait(client, project, jid, timeout=3600,
                    condition=lambda v: (v.get("epoch") or 0) > 0 or (v.get("step") or 0) > 0)
        assert view["state"] in ("running", "done"), view
        print(json.dumps(dict(size=size, importSeconds=imported, postSeconds=accepted,
                              firstEpochObservedSeconds=time.monotonic()-start)), flush=True)
    finally:
        client.post(base + f"/jobs/{jid}/cancel")
        wait(client, project, jid)


@pytest.mark.parametrize("size", [5000,20000,50000])
def test_stored_scores(server,size,monkeypatch):
    """HTTP contract timing for generated, fully populated classification score receipts."""
    from pathlib import Path
    from backend.api.v2 import model_manifests, routes, store
    app, client = server
    pid = create(client,f"scores-{size}")
    base = f"/api/v2/projects/{pid}"
    project = dict(id=pid,project_dir=str(next(Path(app.state.project_dir).glob("*-"+pid))),task="classification")
    # Only completed-engine status is simulated. Real manifests, cohorts, predictions,
    # SQL commits, model comparison, re-evaluation and HTTP serialization are exercised.
    original_model = routes._model
    def completed(request, project, mid, **kwargs):
        if mid in ("score_a","score_b"):
            return store.job_entry(project,mid)
        return original_model(request,project,mid,**kwargs)
    monkeypatch.setattr(routes,"_model",completed)
    state = store.read_state(project)
    data = b"fixture"
    digest = model_manifests.digest_bytes(data)
    obj = model_manifests.object_path(project,digest)
    obj.parent.mkdir(parents=True)
    obj.write_bytes(data)
    rows = []
    for i in range(size):
        label = ("OK","NG")[i%2]
        photo_id = f"p_{i:032x}"
        split = "test" if i % 20 < 3 else "train"
        state["photos"][photo_id] = dict(name=f"{i}.png",file=f"{i}.png",label=label,split=split,sha256=digest,added_at=i)
        if split == "test":
            rows.append(dict(photoId=photo_id,name=f"{i}.png",truth=label,prediction=label,confidence=.9))
    frozen = model_manifests.freeze(project,state,{})
    ok = sum(row["truth"] == "OK" for row in rows)
    confusion = {"labels":["OK","NG"], "cells":[[ok,0],[0,len(rows)-ok]]}
    for mid in ("score_a","score_b"):
        store.add_job(state,mid,"training",last_state="done",manifestDigest=frozen,
                      evaluation=dict(split="test",predictionRows=rows,confusion=confusion),
                      frozenResults=dict(modelId=mid,split="test",total=len(rows),correct=len(rows),
                                         mistakes=[],stale=False,confusion=confusion))
    state["activeModelId"] = "score_a"
    state["fieldComparisons"] = {"score_b": dict(activeModelId="score_a", candidateId="score_b",
        correct={"score_a":500,"score_b":500}, items=[
            dict(decisionId=str(i), truth="OK", predictions={"score_a":"OK","score_b":"OK"}) for i in range(500)])}
    store.write_state(project,state)
    for kind in ("comparison","reevaluation","storedFieldComparison"):
        for trial in range(3):
            start = time.monotonic()
            if kind=="comparison":
                res = client.post(base+"/models/compare",json=dict(models=["score_a","score_b"]))
            elif kind == "reevaluation":
                res = client.post(base+"/models/score_a/evaluations")
            else:
                res = client.post(base+"/field/compare/score_b")
            accepted = time.monotonic()-start
            assert res.status_code in (200,201,202), res.text
            if res.status_code == 202:
                job = wait(client,pid,res.json()["id"])
                assert job["state"] == "done", job
            print(json.dumps(dict(kind=kind,size=size,trial=trial+1,status=res.status_code,
                                  responseSeconds=accepted,elapsedSeconds=time.monotonic()-start)),flush=True)

    start = time.monotonic()
    res = client.post(base+"/models/score_a/reports")
    report_seconds = time.monotonic()-start
    assert res.status_code == 202,res.text
    url = base+"/report-jobs/"+res.json()["id"]
    deadline = time.monotonic()+180
    while time.monotonic() < deadline:
        view = client.get(url).json()
        if view["state"] in ("completed","failed","interrupted"):
            break
        time.sleep(.1)
    assert view["state"] == "completed",view
    print(json.dumps(dict(kind="report",size=size,postSeconds=report_seconds,
                          elapsedSeconds=time.monotonic()-start)),flush=True)
    from backend.tests.test_api_v2 import png
    # This fixture carries scores and no runnable graph. Return a fixed prediction
    # to exercise receipt, staging, evidence and completion independent of inference.
    monkeypatch.setattr(routes,"_predict",lambda *a,**kw:dict(prediction="OK",confidence=.9,verdict="OK"))
    start = time.monotonic()
    res = client.post(base+"/models/score_a/inspections/upload",files={"files":("new.png",png(),"image/png")})
    inspection_seconds = time.monotonic()-start
    assert res.status_code == 202,res.text
    url = base+"/inspections/"+res.json()["id"]
    deadline = time.monotonic()+60
    while time.monotonic() < deadline:
        view = client.get(url).json()
        if view["state"] in ("completed","failed","aborted"):
            break
        time.sleep(.1)
    assert view["state"] == "completed" and view["processed"] == 1,view
    print(json.dumps(dict(kind="inspection",size=size,postSeconds=inspection_seconds,
                          elapsedSeconds=time.monotonic()-start)),flush=True)


@pytest.mark.parametrize("size", [5000, 20000, 50000])
def test_legacy_first_access(server, size):
    import hashlib
    from pathlib import Path
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import store

    app, client = server
    pid = create(client, f"legacy-{size}")
    base = f"/api/v2/projects/{pid}"
    project = _load_project_unfenced(next(Path(app.state.project_dir).glob("*-" + pid)))
    state = store.read_state(project)
    for label in ("OK", "NG"):
        (store.photos_dir(project) / label).mkdir(exist_ok=True)
    for i in range(size):
        buffer = io.BytesIO()
        Image.new("RGB", (96, 64), (i % 256, i // 256, 40)).save(buffer, "PNG")
        data = buffer.getvalue()
        name = f"{i}.png"
        photo = dict(file=name, name=name, label=("OK", "NG")[i % 2], added_at=i,
                     sha256=hashlib.sha256(data).hexdigest(), split=None, width=96, height=64)
        store.photo_path(project, photo).write_bytes(data)
        state["photos"][f"p_{i:032x}"] = photo
    store.add_job(state, "legacy_import", "import", revision="legacy", finalized=True, last_state="done")
    store.write_state(project, state)
    (store.v2_dir(project) / "originals-ready").unlink(missing_ok=True)
    assert not any((store.v2_dir(project) / "originals").glob("*/*"))
    start = time.monotonic()
    response = client.post(base + "/training", json={"speed": "fast"})
    accepted = time.monotonic() - start
    assert response.status_code == 202, response.text
    jid = response.json()["id"]
    if response.json().get("inputReference"):
        progress = client.get(base + "/retention").json()["originalTransfer"]
        print(json.dumps(dict(kind="legacyTransferAtAcceptance", size=size, **progress)), flush=True)
    try:
        view = wait(client, pid, jid, timeout=7200,
                    condition=lambda item: (item.get("epoch") or 0) > 0 or (item.get("step") or 0) > 0)
        assert view["state"] in ("running", "done"), view
        print(json.dumps(dict(kind="legacy", size=size, postSeconds=accepted,
                              firstEpochObservedSeconds=time.monotonic() - start)), flush=True)
    finally:
        client.post(base + f"/jobs/{jid}/cancel")
        wait(client, pid, jid)


@pytest.mark.parametrize("size", [5000, 20000, 50000])
def test_inspection_history(server, size):
    """Time a first read of an upgraded inspection run and three ordinary status reads."""
    from pathlib import Path
    from uuid import uuid4
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import inspection
    from backend.engine.job_store import ledger

    app, client = server
    pid = create(client, f"history-{size}")
    project = _load_project_unfenced(next(Path(app.state.project_dir).glob("*-" + pid)))
    jid = uuid4().hex
    root = inspection.home(project) / jid
    root.mkdir(parents=True)
    spec = dict(modelId="recorded", mode="inspection", createdAt="2026-12-02T00:00:00Z")
    with inspection.connection(root) as db:
        db.execute("CREATE TABLE run(spec TEXT)")
        db.execute("INSERT INTO run VALUES(?)", (json.dumps(spec),))
        db.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY, result TEXT, decision TEXT)")
        db.executemany("INSERT INTO photos VALUES(?,?,NULL)", ((i, '{"verdict":"OK"}') for i in range(size)))
    jobs = ledger()
    jobs.submit(dict(workspace_id="local", project_id=pid, actor_id="test", mode="local"),
                project["project_dir"], "inspection", spec, job_id=jid)
    jobs.transition(jid, jobs.get(jid).revision, "complete")
    for trial in range(4):
        start = time.monotonic()
        view = client.get(f"/api/v2/projects/{pid}/inspections/{jid}")
        elapsed = time.monotonic()-start
        assert view.status_code == 200 and view.json()["counts"] == {"OK":size}, view.text
        print(json.dumps(dict(kind="inspectionHistory", size=size, trial=trial, seconds=elapsed)), flush=True)
