from backend.api.v2.drift import Thresholds, summarize


def test_missing_measurements():
    report = summarize([], None, Thresholds())
    assert report["reviewRate"] is report["overrideRate"] is report["scores"] is None
    assert report["inputs"]["pixels"]["relativeChange"] is None


def _rows(held, *, passed=0, unsure=0):
    from backend.tests.whole_records import drawn

    def row(n, model, verdict, **assignment):
        return dict(decisionId=f"r-{n}", source="run", project="p", modelVerdict=model, verdict=verdict, humanVerdict=None, score=.9,
                    inputStats=dict(brightness=100., sharpness=10., pixels=1000.),
                    fieldAssignment=drawn(key='["m"]', config=dict(modelId="m"), **assignment))

    return ([row(n, "REVIEW", "재검", stream="held", wouldPass=True, automaticPass=False) for n in range(held)]
            + [row(100 + n, "OK", "합격", stream="unsampled", wouldPass=True, automaticPass=True) for n in range(passed)]
            + [row(200 + n, "REVIEW", "재검", stream="held", wouldPass=False, automaticPass=False) for n in range(unsure)])


def test_the_recheck_allowance_is_not_judged_while_automatic_pass_is_closed():
    """S39: with automatic pass off every candidate goes to a person, and 100 % against 20 % says nothing."""
    closed = summarize(_rows(10), None, Thresholds())
    assert (closed["reviewRate"], closed["reviewJudged"], closed["alerts"], closed["status"]) == (1, False, [], "unknown")
    # One pass of the model by itself, or no candidate at all: the model itself sends these photos to a person.
    for rows in (_rows(10, passed=1), _rows(0, unsure=10)):
        judged = summarize(rows, None, Thresholds())
        assert judged["reviewJudged"] and [alert["metric"] for alert in judged["alerts"]] == ["reviewRate"]


def test_the_recheck_allowance_is_not_judged_for_a_model_that_never_passes_by_itself():
    """A model of three labels has no pass cutoff: it sends every good photo to a person, and never as a candidate."""
    rows = [dict(row, policy=dict(noCutoffReason="more_than_two_labels")) for row in _rows(0, unsure=10)]
    never = summarize(rows, None, Thresholds())
    assert (never["reviewRate"], never["reviewJudged"], never["alerts"]) == (1, False, [])
    for policy in (dict(noCutoffReason="another"), dict(noCutoffReason=["more_than_two_labels"]), "more_than_two_labels", None):
        assert summarize([dict(row, policy=policy) for row in rows], None, Thresholds())["reviewJudged"]


def test_drift_settings_keep_other_limits_and_reject_a_stale_edit(server, monkeypatch):
    from backend.api.v2 import photo_pages

    _, api = server
    base = f"/api/v2/projects/{create(api)}/drift"
    path = base + "/thresholds"
    first = api.get(base).json()["thresholds"]
    assert first["revision"] == 0

    def no_replace(*_):
        raise AssertionError("rewrote photos")

    monkeypatch.setattr(photo_pages, "replace", no_replace)
    saved = api.put(path, json={"reviewRate": .20019, "revision": first["revision"]})
    assert saved.status_code == 200, saved.text
    assert saved.json() == dict(first, reviewRate=.20019, revision=1)
    stale = api.put(path, json=dict(first, inputRelativeChange=.21))
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    missing = api.put(path, json={"reviewRate": .9})
    assert missing.status_code == 409 and missing.json()["code"] == "revision_required"
    assert api.get(base).json()["thresholds"] == saved.json()
    updated = api.put(path, json={"inputRelativeChange": .21, "revision": 1})
    assert updated.json() == dict(saved.json(), inputRelativeChange=.21, revision=2)
    assert api.get(base).json()["thresholds"] == updated.json()
    assert api.put(path, json={"reviewRate": 1.1, "revision": 2}).status_code == 422
    assert api.put(path, json={"reviewRate": True, "revision": 2}).status_code == 422
    assert api.put(path, json={"revision": True, "reviewRate": .9}).status_code == 422
    assert api.get(base).json()["thresholds"] == updated.json()
    assert api.put(path, json={"reviewRate": 0, "revision": 2}).json()["reviewRate"] == 0


def test_alert_evidence_and_direction():
    base = dict(source="run", project="p", verdict="불합격", modelVerdict="OK", humanVerdict="NG",
                decisionId="run-1", score=.8, inputStats=dict(brightness=100,pixels=400,sharpness=50))
    report = summarize([base], {"brightness":50}, Thresholds())
    assert report["passReviewed"] == report["passToFail"] == 1
    assert report["failToPass"] == 0
    assert {a["metric"] for a in report["alerts"]} == {"brightness","passToFailRate"}
    assert all(a["evidence"][0]["imageUrl"].endswith("/run/photos/1/image") for a in report["alerts"])


def test_drift_distinguishes_category_names_from_human_pass_fail_and_pending_work():
    base = dict(project="p", source="run", sorting=True, modelVerdict="REVIEW")
    rows = [
        dict(base, decisionId="run-1", verdict="분류 · OK", humanVerdict="OK"),
        dict(base, decisionId="run-2", verdict="분류 · NG", humanVerdict="NG"),
        dict(base, decisionId="run-3", verdict="재검", reasons=["changed_evidence"], humanVerdict="OK"),
        dict(base, decisionId="run-4", verdict="분류 · 재검", prediction="재검", modelVerdict=None,
             reasons=["sorted_by_model"]),
        dict(base, decisionId="run-5", verdict="불합격", humanVerdict="NG",
             overrideHistory=[{"closureReason": "원본 손상"}]),
    ]
    report = summarize(rows, None, Thresholds())
    assert report["reviewRate"] == 4 / 5
    assert report["sortingCount"] == 5 and report["sortedByPerson"] == 2
    assert report["reviewed"] == report["passReviewed"] == report["passToFail"] == 0
    assert report["passToFailRate"] is report["overrideRate"] is None
    assert report["verdictMix"] == {"분류 · OK": 1, "분류 · NG": 1, "재검": 1, "분류 · 재검": 1, "불합격": 1}
    alert, = report["alerts"]
    assert [r["decisionId"] for r in alert["evidence"]] == ["run-1", "run-2", "run-3", "run-5"]
    rows[-1].pop("modelVerdict")
    assert summarize(rows, None, Thresholds())["reviewRate"] is None


def test_webhook_once_per_model_day_metric(server, request, monkeypatch):
    import json
    import socket
    from datetime import datetime, timezone
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import decision_records, store, drift
    monkeypatch.setenv("TZ", "Asia/Seoul")
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-"+pid)))
    with store.transaction(project) as state:
        store.add_job(state,"active","training",last_state="done")
        state["activeModelId"] = "active"
    directory = store.v2_dir(project)
    event = dict(decisionId="run-1",project=pid,modelId="active",source="run",verdict="재검",
                 modelVerdict="REVIEW", time=datetime.now(timezone.utc).isoformat())
    # Only the outbox is exercised. Keep a loopback listener for its entire lifetime.
    listener = socket.create_server(("localhost", 0))
    request.addfinalizer(listener.close)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,?,'test')",
                   (f"http://localhost:{listener.getsockname()[1]}/hook",))
    for _ in range(2):
        with decision_records.connection(directory) as db:
            decision_records.save(db,event)
            decision_records.save(db,dict(event, trial=True, decisionId="trial-1"))
        drift.queue_alerts(directory)
    with decision_records.connection(directory) as db:
        rows = [json.loads(r[0]) for r in db.execute("select body from mes.outbox")]
    alert, = [r for r in rows if r.get("type") == "drift_alert"]
    assert alert["metric"] == "reviewRate" and alert["evidence"][0]["decisionId"] == "run-1"
    assert [r["decisionId"] for r in alert["evidence"]] == ["run-1"]
    report = api.get(f"/api/v2/projects/{pid}/drift?days=1").json()
    assert report["days"][0]["alerts"][0]["metric"] == "reviewRate"
    assert report["days"][0]["day"] == alert["day"]
    assert report["timeZone"] == alert["timeZone"] == "Asia/Seoul"
    # One UTC partition touches two installation days. The third photo still belongs
    # to the latter day and must not cause a second alert for that date.
    for index, when in enumerate(("14:59:59", "15:00:00", "00:00:00")):
        day = "2024-02-29" if index < 2 else "2024-03-01"
        with decision_records.connection(directory) as db:
            decision_records.save(db, dict(event, decisionId=f"run-{index + 2}", time=f"{day}T{when}+00:00"))
        if index:
            drift.queue_alerts(directory)
    with decision_records.connection(directory) as db:
        notices = [json.loads(r[0]) for r in db.execute("select body from mes.outbox")]
    split = [r for r in notices if r.get("type") == "drift_alert" and r["day"].startswith("2024-")]
    assert [(r["day"], r["evidence"][0]["decisionId"]) for r in split] == [
        ("2024-02-29", "run-2"), ("2024-03-01", "run-3")]


from backend.tests.test_api_v2 import create, server
