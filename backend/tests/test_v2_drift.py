from backend.api.v2.drift import Thresholds, summarize


def test_missing_measurements():
    report = summarize([], None, Thresholds())
    assert report["reviewRate"] is report["overrideRate"] is report["scores"] is None
    assert report["inputs"]["pixels"]["relativeChange"] is None


def test_alert_evidence_and_direction():
    base = dict(source="run", project="p", verdict="불합격", modelVerdict="OK", humanVerdict="NG",
                decisionId="run-1", score=.8, inputStats=dict(brightness=100,pixels=400,sharpness=50))
    report = summarize([base], {"brightness":50}, Thresholds())
    assert report["passReviewed"] == report["passToFail"] == 1
    assert report["failToPass"] == 0
    assert {a["metric"] for a in report["alerts"]} == {"brightness","passToFailRate"}
    assert all(a["evidence"][0]["imageUrl"].endswith("/run/photos/1/image") for a in report["alerts"])


def test_webhook_once_per_model_day_metric(server):
    import json
    from datetime import datetime, timezone
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import decision_records, store, drift
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-"+pid)))
    with store.transaction(project) as state:
        store.add_job(state,"active","training",last_state="done")
        state["activeModelId"] = "active"
    directory = store.v2_dir(project)
    event = dict(decisionId="run-1",project=pid,modelId="active",source="run",verdict="재검",
                 modelVerdict="REVIEW", time=datetime.now(timezone.utc).isoformat())
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'https://site.test/hook','test')")
    for _ in range(2):
        with decision_records.connection(directory) as db:
            decision_records.save(db,event)
        drift.queue_alerts(directory)
    with decision_records.connection(directory) as db:
        rows = [json.loads(r[0]) for r in db.execute("select body from mes.outbox")]
    alert, = [r for r in rows if r.get("type") == "drift_alert"]
    assert alert["metric"] == "reviewRate" and alert["evidence"][0]["decisionId"] == "run-1"
    report = api.get(f"/api/v2/projects/{pid}/drift?days=1").json()
    assert report["days"][0]["alerts"][0]["metric"] == "reviewRate"


from backend.tests.test_api_v2 import create, server
