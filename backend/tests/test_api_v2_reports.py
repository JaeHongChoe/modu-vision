import io
import json
from pathlib import Path
import time
import uuid
import zipfile

from backend.api.v2 import inspection, lifecycle, routes, store
from backend.engine.job_store import ledger
from backend.tests.test_api_v2 import create, png, server
from backend.tests.test_api_v2_lifecycle import routes_project


def context(server):
    app, api = server
    pid = create(api, "보고서 <검증>")
    project = next(project for path in Path(app.state.project_dir).iterdir()
                   if store.is_v2_project(path) and (project := routes_project(path))["id"] == pid)
    return api, project, f"/api/v2/projects/{pid}"


def files(api, response):
    assert response.status_code == 202, response.text
    accepted = response.json()
    assert accepted["state"] == "accepted"
    prefix = str(response.request.url).split("/projects/")[1].split("/")[0]
    status_url = f"/api/v2/projects/{prefix}/report-jobs/{accepted['id']}"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        response = api.get(status_url)
        assert response.status_code == 200, response.text
        state = response.json()
        if state["state"] not in ("accepted", "running"):
            break
        time.sleep(.03)
    assert state["state"] == "completed", state
    html = api.get(state["downloadUrls"]["html"])
    xlsx = api.get(state["downloadUrls"]["xlsx"])
    assert html.status_code == xlsx.status_code == 200
    with zipfile.ZipFile(io.BytesIO(xlsx.content)) as bundle:
        assert bundle.testzip() is None
        workbook = bundle.read("xl/workbook.xml").decode()
        sheets = [bundle.read(name).decode() for name in bundle.namelist() if name.startswith("xl/worksheets/")]
    return html.text, workbook, "".join(sheets)


def test_inspection_report_refuses_active_and_exports_overrides(server):
    api, project, prefix = context(server)
    run_id, model_id = uuid.uuid4().hex, uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId=model_id, policy={"normalLabel":"정상"})),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'먼저.png',?,'OK','운영자','2026-12-02T01:00:00Z')",
                   (json.dumps(dict(verdict="NG", prediction="defect")),))
        db.execute("insert into photos values(2,'=위험.png',?,'NG','검토자','2026-12-02T02:00:00Z')",
                   (json.dumps(dict(verdict="OK", prediction="normal")),))
        db.execute("create table decisions(pid integer,revision integer,event text,previous text,decision text,actor text,at text)")
        db.execute("insert into decisions values(2,1,'review','OK','NG','검토자','2026-12-02T02:00:00Z')")
    (root / "2").write_bytes(png())
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    endpoint = prefix + f"/inspections/{run_id}/reports"
    assert api.post(endpoint).json()["code"] == "inspection_active"
    book.transition(run_id, ref.revision, "complete")
    html, workbook, sheets = files(api, api.post(endpoint))
    assert "보고서 &lt;검증&gt;" in html
    assert html.index("=위험.png") < html.index("먼저.png")
    assert "data:image/jpeg;base64," in html
    assert "판정 변경 이력" in workbook and "검토자" in sheets
    assert "=위험.png" in sheets and "<f>" not in sheets
    assert api.get(prefix + f"/report-jobs/{run_id}").status_code == 404


def test_model_report_retained_summary_and_disk_refusal(server, monkeypatch):
    api, project, prefix = context(server)
    model_id = uuid.uuid4().hex
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", created_by="학습자", reviewedBy=["검토자"],
                      deletedAt="2026-12-02T00:00:00Z", splitCounts={"train":8,"val":2,"test":4},
                      resultSummary={"split":"test","total":4,"confusion":{"labels":["정상","결함"],"cells":[[2,0],[1,1]]}})
    endpoint = prefix + f"/models/{model_id}/reports"
    with monkeypatch.context() as disk:
        disk.setattr(lifecycle, "capacity", lambda _: (100, 1, 2))
        rejected = api.post(endpoint)
        assert rejected.status_code == 507 and rejected.json()["code"] == "disk_nearly_full"
    html, workbook, sheets = files(api, api.post(endpoint))
    assert "학습·모델 선택과 분리된 시험 사진" in html
    assert "학습자" in html and "검토자" in html
    assert "클래스별 집계" in workbook and "맞게 분류" in sheets


def test_report_busy_and_orphaned_report_refuse_download(server, monkeypatch):
    from backend.api.v2 import reports

    api, project, prefix = context(server)
    model = uuid.uuid4().hex
    with store.transaction(project) as state:
        store.add_job(state, model, "training", deletedAt="2026-12-02T00:00:00Z", resultSummary={"total":0})
    monkeypatch.setattr(reports, "WORKERS", 0)
    assert api.post(prefix + f"/models/{model}/reports").json()["code"] == "report_busy"
    book = ledger()
    orphan = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                         project["project_dir"], "v2_report", dict(kind="model", targetId=model))
    url = prefix + "/report-jobs/" + orphan.id
    assert api.get(url).json()["state"] == "interrupted"
    assert api.get(url + "/html").json()["code"] == "report_not_ready"
    other = create(api, "other reports")
    assert api.get(f"/api/v2/projects/{other}/report-jobs/" + orphan.id).status_code == 404


def test_legacy_anomaly_report_preserves_missing_operating_verdict():
    from backend.api.v2.report_tables import rows_for_model

    result = {"photos": [{"split": "test", "label": "defect", "name": "part.png", "score": 0.7}]}
    rows, known = rows_for_model({"task": "anomaly"}, "legacy", result, {}, {}, {})
    assert rows[0]["score"] == 0.7 and rows[0]["truth"] == "defect"
    assert rows[0]["verdict"] is None and not known
