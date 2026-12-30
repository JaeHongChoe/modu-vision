"""Operation trends: daily yield and review rate, defect Pareto, held-pass comparison and search."""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
import unicodedata
from zoneinfo import ZoneInfo
from unicodedata import normalize

import pytest

from backend.api.v2 import line_originals, operation_trends as trends
from backend.tests.test_api_v2 import create, png, server  # noqa: F401  (fixture)
from backend.tests.test_field_evidence import config as field_config
from backend.tests.whole_records import drawn


def at(days_ago=0, hour=3):
    now = datetime.now(timezone.utc).replace(hour=hour, minute=7, second=0, microsecond=0)
    return (now - timedelta(days=days_ago)).isoformat()


def line(did, verdict, *, model_verdict="OK", human=None, when=None, part=None, regions=(), trial=False,
         would_pass=None, stream=None, model="active", name=None, **extra):
    item = dict(decisionId=did, time=when or at(), project="p", source="api", modelId=model,
                verdict=verdict, modelVerdict=model_verdict, humanVerdict=human, name=name or f"{did}.png",
                reasons=extra.pop("reasons", ["operator_decision" if human else verdict]), regions=list(regions), overrideHistory=[],
                modelVersion=None, policy=None, policyVersion=None, photoHash=None, **extra)
    if part:
        item["partId"] = part
    if trial:
        item["trial"] = True
    if would_pass is not None:
        item["modelWouldPass"] = would_pass
    if stream:
        rule = field_config()
        item["fieldAssignment"] = drawn(key=rule["key"], config=rule, stream=stream)
    if human:
        item["initialVerdict"] = extra.get("initialVerdict", "재검")
    return item


def decided(item):
    """The record with the action its person's verdict comes from: a verdict nobody gave is none (``verdicts.line``)."""
    said = dict(actor="reviewer", at=item["time"], revision=1, decision=item["humanVerdict"], previous=None)
    if item["source"] != "api":
        said.update(event="decision", pid=int(item["decisionId"].rpartition("-")[2]))
    return dict(item, overrideHistory=[said])


@pytest.mark.usefixtures("opened_release")
def test_fact_of_line_and_folder_records():
    held = trends.fact(line("a", "재검"))
    assert (held["routed"], held["would_pass"], held["held"], held["final"]) == (1, 1, 1, "R")
    audit = trends.fact(line("b", "재검", stream="audit"))
    assert audit["held"] == 0 and audit["routed"] == 1
    passed = trends.fact(line("c", "합격"))
    assert passed["routed"] == 0 and passed["held"] == 0 and passed["final"] == "P"
    failed = trends.fact(line("d", "불합격", model_verdict="NG", regions=[{"cls": "scratch"}, {"cls": "dent"}, {"cls": "scratch"}]))
    assert json.loads(failed["types"]) == ["scratch", "dent"] and failed["would_pass"] == 0
    stopped = trends.fact(dict(line("e", "재검"), modelVerdict=None))
    assert stopped["would_pass"] == 0 and stopped["held"] == 0
    # A folder record keeps the verdict after the pass rule; a person decided afterwards.
    folder = dict(decisionId="run-1", time=at(), source="run", modelId="m", verdict="불합격", modelVerdict="REVIEW",
                  humanVerdict="NG", reasons=["operator_decision"], name="x.png", regions=[])
    assert trends.fact(folder)["would_pass"] is None and trends.fact(folder)["routed"] == 1
    classified = dict(folder, modelWouldPass=False, prediction="crack", initialVerdict="불합격", humanVerdict=None)
    fact = trends.fact(classified)
    assert json.loads(fact["types"]) == ["crack"] and fact["routed"] == 0
    # The good label is not a defect kind: seen as good below the pass cut-off, then rejected by a person.
    unsure = dict(classified, prediction="양품", policy={"normalLabel": "양품"}, initialVerdict="재검", humanVerdict="NG")
    assert json.loads(trends.fact(unsure)["types"]) == []
    assert json.loads(trends.fact(dict(unsure, prediction=" 양품 "))["types"]) == []
    assert json.loads(trends.fact(dict(unsure, prediction="crack"))["types"]) == ["crack"]
    # Legacy held records without the new field still count as held.
    legacy = dict(folder, humanVerdict=None, verdict="재검", reasons=["automatic_pass_suspended"])
    assert trends.fact(legacy)["held"] == 1


def test_quarter_buckets_are_utc():
    assert trends.quarter("2026-12-12T09:44:59+09:00") == "2026-12-12T00:30"
    assert trends.quarter("2026-12-12T23:59:59.5+00:00") == "2026-12-12T23:45"


def put(ledger, db, item):
    """Field assignments need the field evidence state; the trends only read the record."""
    if not item.get("fieldAssignment"):
        return ledger.save(db, item)
    db.execute("insert or replace into mes.decisions values(?,?,?)", (item["decisionId"], item["time"], json.dumps(item)))
    trends.record(db, item)


def seed(app, api):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import decision_records, store
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    with store.transaction(project) as state:
        store.add_job(state, "active", "training", last_state="done")
        state["activeModelId"] = "active"
    return pid, project, store.v2_dir(project), decision_records


@pytest.mark.parametrize("odd", ([1], "held", dict(config=1), dict(key="no model"), dict(key='["m"]', stream="held"),
                                 {name: value for name, value in drawn(key='["m"]', config=dict(modelId="m")).items()
                                  if name != "wouldPass"}))
@pytest.mark.parametrize("source", ("run", "watch"))
def test_a_reject_with_an_odd_sample_assignment_stays_in_the_failed_count(server, source, odd):
    """An assignment nobody can interpret is no evidence, and no reason to leave a person's reject out of the yield."""
    app, api = server
    pid, project, directory, ledger = seed(app, api)
    reject = decided(dict(line("run-1", "불합격", human="NG"), source=source, fieldAssignment=odd))
    passed = decided(dict(line("run-2", "합격", human="OK"), source=source,
                        fieldAssignment=drawn(key='["m"]', config=dict(modelId="m"), automaticPass=False)))
    assert trends.fact(reject)["final"] == "F" and trends.fact(reject)["routed"] == 1
    with ledger.connection(directory) as db:
        for item in (reject, passed):
            put(ledger, db, item)
        rows = db.execute("select id, final from mes.trend_facts order by id").fetchall()
        failed, good = db.execute("select sum(fail), sum(pass) from mes.trend_totals").fetchone()
    assert [tuple(row) for row in rows] == [("run-1", "F"), ("run-2", "P")]
    assert (failed, good) == (1, 1)


def test_daily_review_workload_uses_local_operating_days_and_excludes_trials(server):
    from backend.api.v2.routing_forecast import daily_volume

    _, project, directory, ledger = seed(*server)
    local = ZoneInfo("Asia/Seoul")
    now = datetime(2026, 12, 16, 8, 30, tzinfo=local)
    first = now.replace(hour=0, minute=0) - timedelta(days=13)
    with ledger.connection(directory) as db:
        # One UTC day crosses local midnight. The oldest local inspection date is included in full.
        for i, minute in enumerate((-16, -12, -1, 1, 3, 7, 12, 14)):
            stamp = (now.replace(hour=0, minute=0) + timedelta(minutes=minute)).astimezone(timezone.utc)
            ledger.save(db, line(str(i), "재검", when=stamp.isoformat()))
        for i in range(7):
            ledger.save(db, line(f"old-{i}", "합격", when=first.astimezone(timezone.utc).isoformat()))
        for i in range(20):
            ledger.save(db, line(f"outside-{i}", "합격",
                                 when=(first - timedelta(seconds=1)).astimezone(timezone.utc).isoformat()))
            ledger.save(db, line(f"trial-{i}", "합격", trial=True, when=now.isoformat()))
            ledger.save(db, line(f"sort-{i}", "합격", sorting=True, when=now.isoformat()))
    assert daily_volume(project, now=now) == (5, 3)
    # On the next local day the earliest date has dropped out.
    assert daily_volume(project, now=now + timedelta(days=1)) == (4, 2)
    assert daily_volume(project, now=now + timedelta(days=14)) is None


def test_daily_review_workload_backfills_before_using_an_example(server, monkeypatch):
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.routing_forecast import daily_volume

    _, project, directory, ledger = seed(*server)
    now = datetime.now(timezone.utc)
    with ledger.connection(directory) as db:
        for i in range(5):
            row = line(f"legacy-{i}", "재검", when=now.isoformat())
            db.execute("insert into mes.decisions values(?,?,?)", (row["decisionId"], row["time"], json.dumps(row)))
    with monkeypatch.context() as patch:
        patch.setattr(trends, "FILL_CHUNK", 2)
        patch.setattr(trends, "FILL_SECONDS", 0)
        with pytest.raises(ApiV2Error) as error:
            daily_volume(project, now=now)
        assert error.value.code == "records_preparing"
    assert daily_volume(project, now=now) == (5, 1)
    assert daily_volume(project, now=now) == (5, 1)


def test_totals_follow_replacements_and_skip_trials(server):
    app, api = server
    _, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        ledger.save(db, line("r1", "재검"))
        ledger.save(db, line("t1", "합격", trial=True))
        ledger.save(db, line("r1", "불합격", human="NG"))
        row = db.execute("select sum(total),sum(pass),sum(fail),sum(pending),sum(routed),sum(held),sum(held_ng),"
                         "sum(held_open) from mes.trend_totals").fetchone()
        types = dict(db.execute("select type, sum(n) from mes.trend_types group by type").fetchall())
    assert row == (1, 0, 1, 0, 1, 1, 1, 0)
    assert types == {"": 1}


def test_unreadable_time_is_saved_but_left_out_of_trends(server):
    app, api = server
    _, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        ledger.save(db, line("odd", "재검"))
        ledger.save(db, line("odd", "불합격", human="NG", when="not-a-time"))
        saved = db.execute("select count(*) from mes.decisions where id='odd'").fetchone()[0]
        facts = db.execute("select count(*) from mes.trend_facts").fetchone()[0]
        total = db.execute("select coalesce(sum(total), 0) from mes.trend_totals").fetchone()[0]
    assert (saved, facts, total) == (1, 0, 0)


@pytest.mark.usefixtures("opened_release")
def test_uncertain_history_counts_each_decision_once_until_repaired(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    url = f"/api/v2/projects/{pid}/operation-trends"
    with ledger.connection(directory) as db:
        ledger.save(db, line("ok", "합격"))
        ledger.save(db, line("bad", "불합격", when="not-a-time"))
        ledger.save(db, line("bad", "불합격", when="still-unreadable"))
        ledger.save(db, dict(line("other", "재검", when="invalid"), source="run"))
    for days in (7, 30, 90, 365):
        report = api.get(url, params={"days": days}).json()
        assert report["uncertainRecords"] == 2 and report["openLineReviews"] is None
        assert report["totals"]["total"] == 1 and report["totals"]["passed"] == 1
    with ledger.connection(directory) as db:
        ledger.save(db, line("bad", "불합격", model_verdict="NG"))
    partial = api.get(url).json()
    assert partial["uncertainRecords"] == 1 and partial["openLineReviews"] is None
    assert partial["totals"]["failed"] == 1
    with ledger.connection(directory) as db:
        ledger.save(db, line("other", "재검"))
    complete = api.get(url).json()
    assert complete["uncertainRecords"] == 0 and complete["openLineReviews"] == 1
    assert complete["totals"]["total"] == 3 and complete["totals"]["candidates"] == 1
    assert complete["totals"]["yieldRate"] is None   # a pass candidate waits


@pytest.mark.parametrize("source", ["run", "watch", "api"])
def test_unknown_verdict_and_overflowing_time_do_not_disappear_or_count_as_human_reviews(server, source):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        ledger.save(db, dict(line("unreadable", "미상"), source=source))
        ledger.save(db, line("before", "불합격", when="0001-01-01T00:00:00+09:00"))
        assert db.execute("select count(*) from mes.decisions").fetchone()[0] == 2
    report = api.get(f"/api/v2/projects/{pid}/operation-trends").json()
    assert report["uncertainRecords"] == 2 and report["openLineReviews"] is None
    assert report["totals"]["total"] == report["totals"]["pending"] == 0


def test_sorting_categories_do_not_mask_unreadable_decisions(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        for i, (verdict, mode) in enumerate([
            ("분류 · NG", True), ("분류 · 재검", True), ("미상", True),
            ("분류 · ", True), ("합격", "false"),
        ]):
            ledger.save(db, dict(line(f"category-{i}", verdict), source="run", sorting=mode))
    report = api.get(f"/api/v2/projects/{pid}/operation-trends").json()
    assert report["uncertainRecords"] == 3 and report["openLineReviews"] is None
    assert report["totals"]["total"] == report["totals"]["pending"] == 0


def test_existing_partial_facts_are_reconciled_without_reclassifying_valid_decisions(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        ledger.save(db, line("valid", "불합격", model_verdict="NG"))
        for key in ("legacy", "unknown", "damaged"):
            ledger.save(db, line(key, "재검"))
        # Simulate the old index storing a pending row for a legacy or unreadable verdict.
        for key, verdict in (("legacy", "NG"), ("unknown", "미상")):
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(line(key, verdict)), key))
        # Simulate a damaged page. The writer's JSON expression indexes normally prevent seeding
        # this value. Neither version of the fixture has any fieldAssignment to index. Only this
        # fixture connection bypasses extraction. Both API reads below use fresh, normal connections.
        db.create_function("json_extract", 2, lambda body, key: None, deterministic=True)
        db.execute("update mes.decisions set body='{' where id='damaged'")
        db.execute("insert or replace into mes.trend_ready values(2,4,1)")
    url = f"/api/v2/projects/{pid}/operation-trends"
    for _ in range(2):
        report = api.get(url).json()
        # Of a record without a text a re-check stands in the ledger (R467); the unknown word stays uncertain.
        assert report["uncertainRecords"] == 1 and report["openLineReviews"] is None
        assert report["totals"]["total"] == 3 and report["totals"]["failed"] == 2
        assert report["totals"]["pending"] == 1
    with ledger.connection(directory) as db:
        assert db.execute("select body from mes.damaged_decisions where id='damaged'").fetchone()[0] == "{"


@pytest.mark.usefixtures("opened_release")
def test_trends_days_pareto_and_hold(server, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    records = [
        line("p1", "합격", when=at(0)), line("p2", "합격", when=at(0)),
        line("f1", "불합격", model_verdict="NG", regions=[{"cls": "scratch"}], when=at(0)),
        line("f2", "불합격", model_verdict="NG", regions=[{"cls": "scratch"}, {"cls": "dent"}], when=at(1)),
        decided(line("h1", "합격", human="OK", when=at(1))),
        decided(line("h2", "불합격", human="NG", when=at(1), part="LOT-7781-A", fieldImageAvailable=True)),
        line("h3", "재검", when=at(2)),
        decided(line("audit", "합격", human="OK", stream="audit", when=at(2))),
        line("trial", "불합격", model_verdict="NG", trial=True, when=at(0)),
        line("old", "합격", when=at(40)),
    ]
    photo = png(1)
    records[5]["photoHash"] = hashlib.sha256(photo).hexdigest()
    line_originals.folder(directory).mkdir()
    kept = line_originals.folder(directory) / records[5]["photoHash"]
    kept.write_bytes(photo)
    with ledger.connection(directory) as db:
        for item in records:
            put(ledger, db, item)
    report = api.get(f"/api/v2/projects/{pid}/operation-trends?days=7", headers={"X-Modu-Timezone": "UTC"}).json()
    assert report["timeZone"] == "UTC" and len(report["days"]) == 7
    today, yesterday, before = report["days"][-1], report["days"][-2], report["days"][-3]
    assert (today["total"], today["passed"], today["failed"], today["routed"]) == (3, 2, 1, 0)
    assert today["yieldRate"] == pytest.approx(2 / 3) and today["reviewRate"] == 0
    assert (yesterday["total"], yesterday["routed"]) == (3, 2)
    assert (before["total"], before["pending"], before["candidates"], before["yieldRate"]) == (2, 1, 1, None)
    assert report["totals"]["total"] == 8
    assert report["pareto"] == [{"type": "scratch", "count": 2}, {"type": "dent", "count": 1}, {"type": None, "count": 1}]
    assert report["failedPhotos"] == 3
    hold = report["hold"]
    assert (hold["held"], hold["confirmedPass"], hold["confirmedFail"], hold["open"]) == (3, 1, 1, 1)
    assert hold["lastMissDay"] == yesterday["day"] and hold["firstHeldDay"] == before["day"]
    miss, = hold["misses"]
    assert miss["decisionId"] == "h2" and miss["imageUrl"].endswith("/line-decisions/h2/photo")
    kept.unlink()  # a photo that is no longer kept is not linked to
    again = api.get(f"/api/v2/projects/{pid}/operation-trends?days=7", headers={"X-Modu-Timezone": "UTC"}).json()
    assert again["hold"]["misses"][0]["imageUrl"] is None
    # The reader cannot change a shift's date. Only the installation determines the day.
    late = line("late", "합격", when=(datetime.now(timezone.utc).replace(hour=23, minute=30) - timedelta(days=3)).isoformat())
    with ledger.connection(directory) as db:
        ledger.save(db, late)
    utc = api.get(f"/api/v2/projects/{pid}/operation-trends?days=7", headers={"X-Modu-Timezone": "UTC"}).json()
    seoul = api.get(f"/api/v2/projects/{pid}/operation-trends?days=7", headers={"X-Modu-Timezone": "Asia/Seoul"}).json()
    assert utc["days"][-4]["total"] == 1
    assert seoul == utc
    monkeypatch.setenv("TZ", "Asia/Seoul")
    local = api.get(f"/api/v2/projects/{pid}/operation-trends?days=7", headers={"X-Modu-Timezone": "UTC"}).json()
    assert local["timeZone"] == "Asia/Seoul"
    assert any(day["day"] == (datetime.fromisoformat(late["time"]) + timedelta(hours=9)).date().isoformat()
               and day["total"] >= 1 for day in local["days"])
    assert api.get(f"/api/v2/projects/{pid}/operation-trends?days=367").status_code == 422


def test_a_miss_of_the_model_before_stays_in_the_report_after_another_is_designated(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    url = f"/api/v2/projects/{pid}/operation-trends?days=7"
    records = [
        decided(line("own", "합격", human="OK", when=at(1))),
        decided(line("missed", "불합격", human="NG", when=at(1), model="before")),
        decided(line("good", "합격", human="OK", when=at(1), model="before")),
        line("open", "재검", when=at(1), model="before"),
        # Neither held as good by its model, nor in the selected dates, nor of an inspection in operation.
        decided(line("seen", "불합격", model_verdict="NG", human="NG", when=at(1), model="third")),
        decided(line("past", "불합격", human="NG", when=at(40), model="before")),
        decided(line("trial", "불합격", human="NG", when=at(1), model="other", trial=True)),
    ]
    with ledger.connection(directory) as db:
        put(ledger, db, records[0])
    assert api.get(url).json()["hold"]["earlier"] is None
    with ledger.connection(directory) as db:
        for item in records[1:]:
            put(ledger, db, item)
    hold = api.get(url).json()["hold"]
    assert (hold["modelId"], hold["held"], hold["confirmedFail"], hold["misses"]) == ("active", 1, 0, [])
    assert hold["earlier"] == dict(models=1, held=3, confirmedFail=1)


@pytest.mark.parametrize("counted", ("held_ok", "held_ng"))
def test_a_waiting_pass_leaves_the_passed_only_when_it_was_counted_there(server, monkeypatch, counted):
    """A held photo whose pass waits for a second person is open. A rule that already counts it as a miss (a defect
    opinion on it stands) is not corrected a second time: no count goes below nothing."""
    app, api = server
    pid, project, directory, ledger = seed(app, api)
    from backend.api.v2 import store
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
    if counted == "held_ng":
        monkeypatch.setattr(trends, "held_as", lambda row: "held_ng" if row["held"] else None)
    when = at(0)
    row = dict(line("run-1", "합격", human="OK", when=when), source="run", runId="run", rowId=1, modelWouldPass=True,
               overrideHistory=[dict(event="decision", pid=1, revision=1, actor="one", at=when, decision="OK", previous=None)])
    with ledger.connection(directory) as db:
        ledger.save(db, row)
    hold = api.get(f"/api/v2/projects/{pid}/operation-trends?days=2").json()["hold"]
    assert (hold["held"], hold["confirmedPass"], hold["confirmedFail"], hold["open"]) == (
        (1, 0, 0, 1) if counted == "held_ok" else (1, 0, 1, 0)), hold


@pytest.mark.parametrize(("setting", "offset"), [("Asia/Seoul", 540), ("Asia/Kathmandu", 345)])
def test_server_midnight_is_shared_by_totals_ledger_search_and_drift(server, monkeypatch, setting, offset):
    from backend.api.v2.routing_forecast import daily_volume

    monkeypatch.setenv("TZ", setting)
    _, api = server
    pid, project, directory, ledger = seed(*server)
    base = f"/api/v2/projects/{pid}"
    headers = {"X-Modu-Timezone": "America/Los_Angeles"}
    stamp = api.get(base + "/operation-day", headers=headers)
    assert stamp.status_code == 200, stamp.text[:180]
    clock = stamp.json()
    assert clock["timeZone"] == setting
    lower, upper = (datetime.fromisoformat(clock[k]) for k in ("start", "end"))
    assert lower <= datetime.fromisoformat(clock["now"]) < upper
    assert lower + timedelta(minutes=offset) == datetime.fromisoformat(clock["day"] + "T00:00:00+00:00")
    assert upper - lower == timedelta(days=1)
    tick = timedelta(microseconds=1)
    with ledger.connection(directory) as db:
        for key, when in (("before", lower - tick), ("first", lower), ("last", upper - tick), ("after", upper)):
            ledger.save(db, line(key, "재검", when=when.isoformat()))
    bounds = dict(start=clock["start"], end=clock["end"])
    assert api.get(base + "/decision-summary", params=bounds, headers=headers).json()["inspected"] == 2
    for path, params in (("/decisions", dict(newestFirst=True)), ("/decision-search", dict(q=".png"))):
        records = api.get(base + path, params=dict(bounds, **params), headers=headers).json()["items"]
        assert [r["decisionId"] for r in records] == ["last", "first"]
    for path, count in (("/operation-trends", "total"), ("/drift", "volume")):
        result = api.get(base + path, params=dict(days=2), headers=headers).json()
        assert result["timeZone"] == setting and result["days"][-1]["day"] == clock["day"]
        assert [d[count] for d in result["days"]] == [1, 2]
    assert daily_volume(project) == (2, 2)


def test_a_korean_site_counts_its_own_days_across_the_utc_midnight(server, monkeypatch):
    """The server runs in UTC (as the tests do, see backend/conftest.py) and MV_TIMEZONE names the site's zone.
    A Korean day runs from 15:00 UTC to 15:00 UTC; the UTC midnight (09:00 in Korea) splits nothing."""
    from datetime import date, time as clock_time

    assert os.environ["TZ"] == "UTC"
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    _, api = server
    pid, _, directory, ledger = seed(*server)
    base = f"/api/v2/projects/{pid}"
    clock = api.get(base + "/operation-day").json()
    assert clock["timeZone"] == "Asia/Seoul"
    today = date.fromisoformat(clock["day"])
    midnight = datetime.combine(today, clock_time(0), ZoneInfo("Asia/Seoul"))
    stamps = {"yesterday-last": midnight - timedelta(minutes=1), "today-first": midnight + timedelta(minutes=1),
              "before-utc-midnight": midnight + timedelta(hours=8, minutes=59),
              "after-utc-midnight": midnight + timedelta(hours=9, minutes=1)}
    utc = {key: when.astimezone(timezone.utc) for key, when in stamps.items()}
    assert utc["before-utc-midnight"].date() != utc["after-utc-midnight"].date()
    assert utc["yesterday-last"].date() == utc["today-first"].date()
    with ledger.connection(directory) as db:
        for key, when in utc.items():
            ledger.save(db, line(key, "재검", when=when.isoformat()))
    result = api.get(base + "/operation-trends", params=dict(days=2)).json()
    assert result["timeZone"] == "Asia/Seoul"
    assert [(d["day"], d["total"]) for d in result["days"]] == [
        ((today - timedelta(days=1)).isoformat(), 1), (today.isoformat(), 3)]


@pytest.mark.parametrize(("day", "hours"), [("2026-03-08", 23), ("2026-11-01", 25)])
def test_server_midnight_uses_the_zone_rules_on_each_date(monkeypatch, day, hours):
    from backend.api.v2.operation_time import midnight_utc, server_zone

    monkeypatch.setenv("TZ", "America/New_York")
    first = datetime.fromisoformat(day).date()
    after = first + timedelta(days=1)
    zone = server_zone()
    assert midnight_utc(after, zone) - midnight_utc(first, zone) == timedelta(hours=hours)
    assert trends.utc_bound(first, zone) == midnight_utc(first, zone).strftime("%Y-%m-%dT%H:%M")


def test_deleted_inspections_retain_totals_but_identify_unavailable_reviews_and_evidence(server):
    app, api = server
    pid, project, directory, ledger = seed(app, api)
    run, watch, saved = "b" * 32, "c" * 32, "d" * 32
    url = f"/api/v2/projects/{pid}/operation-trends"

    def report(days=7):
        response = api.get(url, params={"days": days}, headers={"X-Modu-Timezone": "UTC"})
        assert response.status_code == 200
        return response.json()

    def photo(jid, number, verdict="재검", **extra):
        return dict(line(f"{jid}-{number}", verdict, initialVerdict="재검", **extra),
                    source="watch" if jid == watch else "run", runId=jid)

    with ledger.connection(directory) as db:
        old = photo(watch, 2, when=at(40))
        del old["runId"]  # only the decision id is available in earlier records
        for item in (photo(run, 1), photo(run, 2, "불합격", human="NG"), photo(run, 3, trial=True),
                     photo(watch, 1, model="earlier"), old, photo(watch, 3, would_pass=False),
                     photo(saved, 1), photo(saved, 2, "불합격", human="NG"), line("line", "재검")):
            put(ledger, db, item)
    with trends.store.transaction(project) as state:
        state["archivedInspections"] = {jid: {"at": at()} for jid in (run, watch, saved)}
    before = report()
    assert before["openDeletedReviews"] == before["deletedPending"] == before["deletedPhotos"] == before["hold"]["deletedOpen"] == 0
    assert before["totals"]["pending"] == 5 and before["hold"]["open"] == 3
    assert all(miss["imageUrl"] and not miss["inspectionDeleted"] for miss in before["hold"]["misses"])
    with trends.store.transaction(project) as state:
        for jid in (run, watch):
            state["archivedInspections"][jid]["deletedAt"] = at()
    for _ in range(2):
        after = report()
        assert after["totals"] == before["totals"] and after["days"] == before["days"]
        assert after["openLineReviews"] == 1
        assert after["deletedPending"] == 3 and after["openDeletedReviews"] == 4
        assert after["deletedPhotos"] == 4  # of the seven; not the trial photo, nor the one before these dates
        assert after["hold"]["open"] == 3 and after["hold"]["deletedOpen"] == 1
        assert after["hold"]["confirmedFail"] == 2
        misses = {miss["decisionId"]: miss for miss in after["hold"]["misses"]}
        removed = misses[f"{run}-2"]
        assert removed["inspectionDeleted"] and removed["imageUrl"] is None
        retained = misses[f"{saved}-2"]
        assert not retained["inspectionDeleted"]
        assert retained["imageUrl"].endswith(f"/inspections/{saved}/photos/2/image")
        year = report(365)
        assert year["deletedPending"] == 4 and year["hold"]["deletedOpen"] == 2
        # Simulate upgrading with valid facts already present. Rebuilding the review index
        # must not add a second copy of any existing fact to the totals.
        with ledger.connection(directory) as db:
            db.execute("delete from mes.trend_ready")
            db.execute("insert into mes.trend_ready values(3, 9, 1)")
            db.execute("drop table mes.trend_run_reviews")
    assert report()["deletedPending"] == 3
    with ledger.connection(directory) as db:
        put(ledger, db, decided(photo(run, 1, "합격", human="OK")))
        put(ledger, db, photo(watch, 1, when="invalid"))
    repaired = report()
    assert repaired["uncertainRecords"] == 1 and repaired["openLineReviews"] is None
    assert repaired["openDeletedReviews"] == 2 and repaired["deletedPending"] == 1
    assert repaired["hold"]["deletedOpen"] == 0 and repaired["totals"]["pending"] == 3
    with ledger.connection(directory) as db:
        put(ledger, db, photo(watch, 1))
        put(ledger, db, photo(watch, 3, trial=True))
    final = report()
    assert final["openDeletedReviews"] == 2 and final["deletedPending"] == 1
    assert final["hold"]["deletedOpen"] == 1 and final["openLineReviews"] == 1


def test_ledgers_written_before_trends_are_backfilled(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    legacy = line("legacy", "재검", reasons=["automatic_pass_suspended"])
    with ledger.connection(directory) as db:
        db.execute("insert into mes.decisions values(?,?,?)", ("legacy", legacy["time"], json.dumps(legacy)))
        db.execute("insert into mes.decisions values(?,?,?)", ("broken", at(), "{}"))
    report = api.get(f"/api/v2/projects/{pid}/operation-trends?days=1").json()
    assert report["preparing"] is None
    assert report["totals"]["total"] == 1 and report["hold"]["held"] == 1
    again = api.get(f"/api/v2/projects/{pid}/operation-trends?days=1").json()
    assert again["totals"] == report["totals"]


@pytest.mark.usefixtures("opened_release")
def test_previously_indexed_sorting_keeps_labels_and_pending_work_distinct(server):
    from contextlib import closing
    import sqlite3

    app, api = server
    pid, _, directory, ledger = seed(app, api)
    root = directory / "inspections" / "categories"
    root.mkdir(parents=True)
    with closing(sqlite3.connect(root / "run.sqlite")) as run, run:
        run.execute("create table run(spec text)")
        run.execute("insert into run values(?)", (json.dumps({"mode": "sorting"}),))
    base = f"/api/v2/projects/{pid}"
    rows = [
        line("categories-1", "재검", model_verdict=None, reasons=["no_verdict"], prediction="재검"),
        line("categories-2", "불합격", model_verdict="REVIEW", human="NG"),
        line("categories-3", "재검", model_verdict="REVIEW", reasons=["low_confidence"]),
        line("categories-4", "재검", model_verdict="REVIEW", human="OK", reasons=["changed_evidence"]),
        line("categories-5", "불합격", model_verdict="REVIEW", human="NG"),
    ]
    rows[-1]["overrideHistory"] = [{"closureReason": "사진을 처리할 수 없습니다."}]
    with ledger.connection(directory) as db:
        for row in rows:
            ledger.save(db, dict(row, source="run"))
        ledger.save(db, line("operating", "합격"))
        db.execute("insert into mes.trend_ready values(1,0,1)")
        original = db.execute("select body from mes.decisions order by id").fetchall()
    assert api.get(base + "/operation-trends").json()["totals"]["total"] == 1
    days = api.get(base + "/drift").json()["days"]
    assert sum(day["sortingCount"] for day in days) == 5
    assert sum(day["sortedByPerson"] for day in days) == 1
    assert sum(day["verdictMix"].get("분류 · 재검", 0) for day in days) == 1
    assert sum(day["verdictMix"].get("분류 · NG", 0) for day in days) == 1
    assert [item["verdict"] for item in api.get(base + "/decisions").json()["items"]] == [
        "분류 · 재검", "분류 · NG", "재검", "재검", "불합격", "재검"   # no operating model: that pass may not leave now
    ]
    assert {item["decisionId"] for item in api.get(base + "/decision-search?verdict=재검").json()["items"]} == {
        "categories-3", "categories-4"
    }
    assert api.get(base + "/decision-search?q=categories-1").json()["items"][0]["verdict"] == "분류 · 재검"
    with ledger.connection(directory) as db:
        assert db.execute("select body from mes.decisions order by id").fetchall() == original


def test_long_fills_report_progress_and_block_search(server, monkeypatch):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        for i in range(5):
            item = line(f"old{i}", "합격", part=f"P{i}")
            db.execute("insert into mes.decisions values(?,?,?)", (item["decisionId"], item["time"], json.dumps(item)))
    monkeypatch.setattr(trends, "FILL_CHUNK", 2)
    monkeypatch.setattr(trends, "FILL_SECONDS", 0)
    monkeypatch.setattr(trends, "FILL_PAUSE", 0)
    first = api.get(f"/api/v2/projects/{pid}/operation-trends?days=1").json()
    assert first["preparing"] == {"counted": 2, "total": 5} and first["days"] == []
    assert first["uncertainRecords"] is None
    busy = api.get(f"/api/v2/projects/{pid}/decision-search", params=dict(q="P"))
    assert busy.status_code == 503 and busy.json()["code"] == "records_preparing"
    while api.get(f"/api/v2/projects/{pid}/operation-trends?days=1").json()["preparing"]:
        pass
    assert api.get(f"/api/v2/projects/{pid}/operation-trends?days=1").json()["totals"]["total"] == 5
    assert len(api.get(f"/api/v2/projects/{pid}/decision-search", params=dict(q="P")).json()["items"]) == 5


@pytest.mark.parametrize("endpoint", ["decisions", "decision-search"])
def test_blind_export_waits_for_current_audit_and_its_second_reviewer(server, endpoint):
    from backend.api.v2 import store

    app, api = server
    pid, project, directory, ledger = seed(app, api)
    base = f"/api/v2/projects/{pid}/{endpoint}"
    query = {"q": ".png"} if endpoint == "decision-search" else {}
    when = "2026-02-01T03:04:00+00:00"
    sample = drawn(key='["m"]', config=dict(modelId="m"), stream="audit", percent=100, photoScore=.78291,
                  wouldPass=True, rejected=False)
    first = dict(pid=1, event="decision", revision=1, decision="OK", actor="첫검토", at=when, previous=None)
    run_id = "b" * 32
    rows = [
        line("line", "재검", reasons=["audit_sample"]),
        dict(line(run_id + "-1", "합격", human="OK", model_verdict="REVIEW"),
             source="run", runId=run_id, rowId=1, overrideHistory=[first]),
        line("complete", "불합격", human="NG", model_verdict="NG"),
        line("other", "재검", reasons=["low_confidence"]),
    ]
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
    with ledger.connection(directory) as db:
        for i, row in enumerate(rows):
            row.update(score=.78291, prediction="검사 후보", defectScore=.21709, wouldPass=True,
                       fieldPhotoScore=.78291, modelWouldPass=True, regions=[{"cls": "후보 영역"}],
                       regionDecisions=[{"decision": "confirm"}], alignment={"angle": 37}, upright={"angle": 11})
            if i < 3:
                row["fieldAssignment"] = sample
            db.execute("insert into mes.decisions values(?,?,?)", (row["decisionId"], row["time"], json.dumps(row)))

    def export():
        response = api.get(base, params=dict(query, format="jsonl"))
        response.raise_for_status()
        return {r["decisionId"]: r for r in map(json.loads, response.text.splitlines())}

    pending = export()
    assert set(pending) == {r["decisionId"] for r in rows}
    for key in ("line", run_id + "-1"):
        result = pending[key]
        assert result["fieldAssignment"]["stream"] == "audit"
        assert result["fieldAssignment"]["percent"] == 100
        assert not any(k in result["fieldAssignment"] for k in ("wouldPass", "photoScore", "rejected"))
        assert not result["regions"] and not result.get("regionDecisions")
        assert not any(result.get(k) is not None for k in ("modelVerdict", "wouldPass", "modelWouldPass",
                   "score", "prediction", "defectScore", "fieldPhotoScore", "alignment", "upright"))
    assert pending[run_id + "-1"]["humanVerdict"] == "OK"
    assert pending[run_id + "-1"]["secondCheck"] == "pending"
    assert not any(pending[key].get("secondCheck") for key in ("line", "complete", "other"))
    assert pending["complete"]["prediction"] == pending["other"]["prediction"] == "검사 후보"
    screen = api.get(base, params=query).json()["items"]
    for row in screen:
        if row["decisionId"] in ("line", run_id + "-1"):
            assert not row["regions"] and not row.get("alignment") and "photoScore" not in row["fieldAssignment"]
    data = api.get(base, params=dict(query, format="csv")).content.decode("utf-8-sig")
    exported = {r["판정 번호"]: r for r in csv.DictReader(io.StringIO(data))}
    assert exported["line"]["영역"] == exported[run_id + "-1"]["영역"] == "[]"
    assert "후보 영역" in exported["complete"]["영역"]
    assert exported[run_id + "-1"]["두 사람 확인"] == "대기"
    assert exported["complete"]["두 사람 확인"] == ""
    check_id = f"second/inspection/{run_id}-1/1"
    # J2 (fx-verdict-6, 118fc10ac): an agreement is stored with the value agreed with; one without a verdict of its own
    # is no agreement. The agreement here is stored as the product stores it now.
    check = dict(id=check_id, item=check_id, kind="second", source="inspection", action="agree",
                 firstReviewer="첫검토", who="다음검토", photoId="1", run=run_id, decision="OK", verdict="OK", at=when)
    for change, outcome in [
        ({"decision": "NG"}, "unmatched"),
        ({"who": "첫검토"}, "unmatched"),
        ({"id": check_id[:-1] + "2"}, "unmatched"),
        # A disagreement undoes the decision it answers; on a decision that stands it was taken back, and the
        # decision waits for its second person again (review_claims.answered).
        ({"action": "disagree"}, "pending"),
        ({}, "agreed"),
    ]:
        with store.transaction(project) as state:
            state["reviewResults"] = {check_id: dict(check, **change)}
        item = export()[run_id + "-1"]
        assert item["secondCheck"] == outcome
        visible = api.get(base, params=query).json()["items"]
        assert [r["secondCheck"] for r in visible if r.get("secondCheck")] == [outcome]
        if outcome == "agreed":
            assert item["fieldAssignment"]["photoScore"] == .78291
        else:
            assert not item.get("prediction")
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 0
    assert not export()[run_id + "-1"].get("secondCheck")
    with ledger.connection(directory) as db:
        stored = json.loads(db.execute("select body from mes.decisions where id='line'").fetchone()[0])
        assert stored["modelWouldPass"] and stored["prediction"] == "검사 후보"


def test_search_download_follows_filters_cursor_and_site_time_zone(server, monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    from backend.api.v2.display_names import timed_name
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    created = "2026-01-23T18:32:05+00:00"
    generated = timed_name("빠른 분류", created)
    custom = timed_name("작업자 지정", created)
    with ledger.connection(directory) as db:
        for i in range(4):
            row = line(str(i), "불합격", when=at(1 if i == 0 else 0, i),
                       part=f"검사-{i}" if i != 2 else "다른 부품",
                       modelDisplayName=generated if i != 1 else custom, trial=(i == 3))
            row["modelVersion"] = created
            ledger.save(db, row)
    base = f"/api/v2/projects/{pid}"
    query = dict(q="검사-", field="part", limit=1, start=at(0, 0), verdict="불합격")
    for zone in ("Asia/Seoul", "UTC"):
        monkeypatch.setenv("MV_TIMEZONE", zone)
        headers = {"X-Modu-Timezone": "Europe/Berlin"}
        localized = timed_name("빠른 분류", created, ZoneInfo(zone))
        listed = api.get(base + "/decisions", headers=headers).json()["items"]
        assert listed[-1]["modelDisplayName"] == localized
        search = base + "/decision-search"
        first = api.get(search, params=query, headers=headers).json()
        assert first["nextCursor"] == "3" and first["items"][0]["modelDisplayName"] == localized
        downloaded = api.get(search, params=dict(query, format="csv"), headers=headers)
        assert downloaded.headers["X-Next-Cursor"] == "3"
        assert downloaded.headers["X-Record-Count"] == "1"
        row, = csv.DictReader(io.StringIO(downloaded.content.decode("utf-8-sig")))
        assert (row["사진"], row["부품 번호"], row["검사 구분"]) == ("3.png", "검사-3", "비운영 검사 · 현장 판정 아님")
        assert row["모델"] == localized and row["모델"].endswith(row[f"모델 생성 시각({zone})"])
        next_page = api.get(search, params=dict(query, format="jsonl", after=first["nextCursor"]), headers=headers)
        assert next_page.headers["X-Next-Cursor"] == ""
        assert next_page.headers["X-Record-Count"] == "1"
        record, = map(json.loads, next_page.text.splitlines())
        assert record["decisionId"] == "1" and record["modelDisplayName"] == custom
        assert record["partId"] == "검사-1"


def test_search_handles_equivalent_korean_in_names_and_part_prefixes_without_changing_the_receipt(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    decomposed = unicodedata.normalize("NFD", "흠집")
    with ledger.connection(directory) as db:
        ledger.save(db, line("a", "재검", part="흠집-01", name=f"CAM_{decomposed}%.png", when=at(0, 1)))
        ledger.save(db, line("b", "불합격", part=f"{decomposed}-02", name="cam_흠집%.png", when=at(0, 2)))
        ledger.save(db, line("c", "합격", part="다른흠집", name="cam-흠집3.png", when=at(0, 3)))
    url = f"/api/v2/projects/{pid}/decision-search"
    for q in ("흠집", decomposed):
        for field, term in (("part", q), ("name", f"cam_{q}%")):
            query = dict(field=field, q=term, limit=1)
            first = api.get(url, params=query).json()
            assert [r["decisionId"] for r in first["items"]] == ["b"] and first["nextCursor"] == "b"
            row = json.loads(api.get(url, params=dict(query, after="b", format="jsonl")).content)
            assert row["decisionId"] == "a" and row["name"] == f"CAM_{decomposed}%.png"
            rows = api.get(url, params=dict(query, format="csv"))
            exported, = csv.DictReader(io.StringIO(rows.content.decode("utf-8-sig")))
            assert exported["부품 번호"] == f"{decomposed}-02"


@pytest.mark.usefixtures("opened_release")
def test_open_line_reviews_are_all_dates_excluding_trials_and_resolved_records(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    url = f"/api/v2/projects/{pid}/operation-trends?days=1"
    assert api.get(url).json()["openLineReviews"] == 0
    with ledger.connection(directory) as db:
        for item in [
            line("past", "재검", when=at(400), fieldImageAvailable=True),
            line("fresh", "재검", model_verdict=None, reasons=["processing_failed"]),
            line("trial", "재검", trial=True), line("ok", "합격"), line("fail", "불합격"),
            dict(line("folder", "재검"), source="run"), dict(line("live", "재검"), source="watch"),
        ]:
            ledger.save(db, item)
    report = api.get(url).json()
    assert report["totals"]["pending"] == 3
    assert report["openLineReviews"] == 2
    with ledger.connection(directory) as db:
        ledger.save(db, line("past", "불합격", when=at(400), human="NG"))
    assert api.get(url).json()["openLineReviews"] == 1
    with ledger.connection(directory) as db:
        ledger.save(db, line("past", "재검", when=at(400)))
        ledger.save(db, line("past", "재검", when=at(400)))
    assert api.get(url).json()["openLineReviews"] == 2


@pytest.mark.usefixtures("opened_release")
def test_old_trends_backfill_line_reviews_once_without_recounting_or_stale_decisions(server, monkeypatch):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    url = f"/api/v2/projects/{pid}/operation-trends?days=30"
    with ledger.connection(directory) as db:
        for item in [line("first", "재검"), line("last", "재검"), line("final", "합격")]:
            ledger.save(db, item)
        db.execute("insert or replace into mes.trend_ready values(1, 3, 1)")
        db.execute("drop table if exists mes.trend_line_reviews")
    monkeypatch.setattr(trends, "FILL_CHUNK", 1)
    monkeypatch.setattr(trends, "FILL_SECONDS", 0)
    report = api.get(url).json()
    assert report["preparing"] == {"counted": 1, "total": 3}
    assert report["openLineReviews"] is None
    with ledger.connection(directory) as db:
        ledger.save(db, line("first", "불합격", human="NG"))
    for _ in range(6):
        report = api.get(url).json()
        if not report["preparing"]:
            break
    assert not report["preparing"]
    assert report["openLineReviews"] == 1
    assert report["totals"]["total"] == 3
    assert report["totals"]["pending"] == 1
    assert report["totals"]["failed"] == 1


@pytest.mark.parametrize("body,open_reviews,uncertain", [
    (dict(decisionId="bad", source="api", verdict="재검", time="invalid"), None, 1),
    ({}, None, 1), (["missing record"], 1, 0),   # what is no record at all is a re-check from then on (R467)
], ids=["invalid-time", "missing-fields", "wrong-shape"])
def test_unreadable_line_history_does_not_claim_zero_open_reviews(server, body, open_reviews, uncertain):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    url = f"/api/v2/projects/{pid}/operation-trends"
    with ledger.connection(directory) as db:
        db.execute("insert into mes.decisions values(?,?,?)", ("bad", at(), json.dumps(body)))
    assert api.get(url).json()["openLineReviews"] == open_reviews
    assert api.get(url).json()["uncertainRecords"] == uncertain
    with ledger.connection(directory) as db:
        ledger.save(db, line("bad", "재검"))
    assert api.get(url).json()["openLineReviews"] == 1
    assert api.get(url).json()["uncertainRecords"] == 0


def test_search_follows_trend_instants_across_midnight_offsets_and_page_boundaries(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    # These records have a different local ordering than their UTC instants.
    times = {
        "before": "2026-12-12T08:59:59.999999+09:00",
        "first": "2026-12-11T19:00:00-05:00",
        "second": "2026-12-12T00:00:00.001Z",
        "last": "2026-12-13T08:59:59+09:00",
        "after": "2026-12-12T19:00:00-05:00",
    }
    with ledger.connection(directory) as db:
        for key, instant in times.items():
            ledger.save(db, line(key, "불합격", model_verdict="NG", when=instant))
    url = f"/api/v2/projects/{pid}/decision-search"
    query = dict(q=".png", start="2026-12-12", end="2026-12-13", limit=2)
    page = api.get(url, params=query).json()
    assert [item["decisionId"] for item in page["items"]] == ["last", "second"]
    assert page["nextCursor"] == "second" and page["items"][0]["time"] == "2026-12-12T23:59:59+00:00"
    rest = api.get(url, params=dict(query, after=page["nextCursor"])).json()
    assert [item["decisionId"] for item in rest["items"]] == ["first"] and rest["nextCursor"] is None
    exact = api.get(url, params=dict(query, start=times["first"], end=times["second"])).json()
    assert [item["decisionId"] for item in exact["items"]] == ["first"]


@pytest.mark.parametrize("upgrading", [False, True])
@pytest.mark.usefixtures("opened_release")
def test_search_matches_canonical_spellings_without_merging_records(server, upgrading):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    prefix, phrase = "표면_7", "안쪽_긁힘%"
    split, mixed = normalize("NFD", prefix), "안쪽_" + normalize("NFD", "긁힘%")
    items = [
        line("a", "합격", when=at(0, 1), part=prefix, name=phrase + ".png"),
        line("b", "불합격", when=at(0, 2), part=split + "A", name="시작_" + mixed + ".png", human="NG"),
        line("c", "재검", when=at(0, 3), part="앞" + split, name="안쪽2긁힘7.png"),
        line("d", "합격", when=at(0, 4), part="표면_７", name="다른 사진.png", trial=True),
    ]
    with ledger.connection(directory) as db:
        for item in items:
            ledger.save(db, item)
        if upgrading:
            # The previous index stored raw input, even if it reported the fill as complete.
            for item in items:
                db.execute("update mes.trend_facts set part=?,name=? where id=?",
                           (item["partId"], item["name"], item["decisionId"]))
            db.execute("insert or replace into mes.trend_ready values(4, 4, 1)")
        else:
            # Exercise the keys written by save, without relying on backfill.
            db.execute("insert or replace into mes.trend_ready values(?, 4, 1)", (trends.FILL_REVISION,))
        before = db.execute("select id,body from mes.decisions order by id").fetchall()

    def find(q, field, **kwargs):
        result = api.get(f"/api/v2/projects/{pid}/decision-search", params=dict(q=q, field=field, **kwargs))
        assert result.status_code == 200
        return result.json()

    for form in ("NFC", "NFD"):
        names = find(normalize(form, phrase), "name")
        parts = find(normalize(form, prefix), "part")
        assert names == parts
        assert [row["decisionId"] for row in parts["items"]] == ["b", "a"]
        assert parts["items"][0]["partId"] == split + "A"
        assert names["items"][0]["name"] == "시작_" + mixed + ".png"
    assert find(prefix, "name")["items"] == []
    assert find("안쪽_긁힘", "part")["items"] == []
    assert [row["decisionId"] for row in find(prefix, "any", held=True)["items"]] == ["b"]
    page = find(mixed, "any", limit=1)
    assert page["nextCursor"] == "b"
    last = find(phrase, "any", limit=1, after=page["nextCursor"])
    assert last["nextCursor"] is None and last["items"][0]["decisionId"] == "a"
    with ledger.connection(directory) as db:
        assert db.execute("select id,body from mes.decisions order by id").fetchall() == before
        assert db.execute("select sum(total),sum(pass),sum(fail),sum(pending),sum(held_ng) "
                          "from mes.trend_totals").fetchone() == (3, 1, 1, 1, 1)
        assert db.execute("select count(*) from mes.trend_line_reviews").fetchone()[0] == 1


@pytest.mark.parametrize("item", (
    dict(line("run-1", "합격"), source="run", fieldAssignment=dict(key="no model")),
    dict(line("run-1", "합격"), source="watch", overrideHistory=["nobody can read this"]),
    dict(line("run-1", "합격"), overrideHistory=["nobody can read this"]),
), ids=("odd assignment", "odd history", "odd line history"))
@pytest.mark.usefixtures("opened_release")
def test_a_pass_of_the_model_that_its_record_cannot_support_is_counted_and_found_as_its_row_reads(server, item):
    """R41: one verdict at every exit. Nobody decided on the photo, and what the record says of it cannot be read."""
    app, api = server
    pid, project, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        for one in (item, line("run-2", "합격")):
            db.execute("insert or replace into mes.decisions values(?,?,?)", (one["decisionId"], one["time"], json.dumps(one)))
            trends.record(db, one)
    base = f"/api/v2/projects/{pid}"
    shown = {row["decisionId"]: row["verdict"] for row in api.get(base + "/decisions").raise_for_status().json()["items"]}
    found = {verdict: [row["decisionId"] for row in api.get(base + "/decision-search", params=dict(q="run", verdict=verdict)
                                                             ).raise_for_status().json()["items"]] for verdict in ("합격", "재검")}
    totals = api.get(base + "/operation-trends").raise_for_status().json()["totals"]
    assert shown["run-1"] == "재검" and found == {"합격": ["run-2"], "재검": ["run-1"]}
    assert (totals["passed"], totals["pending"], totals["total"]) == (1, 1, 2)


def test_search_by_part_name_type_and_held(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        ledger.save(db, line("a", "합격", part="LOT-7781-A", name="cam1_0001.png", when=at(0, 1)))
        ledger.save(db, line("b", "합격", part="lot-7781-b", name="cam1_0002.png", when=at(0, 2)))
        ledger.save(db, line("c", "불합격", model_verdict="NG", regions=[{"cls": "dent"}], name="cam2_100%.png", when=at(0, 3)))
        ledger.save(db, line("d", "불합격", human="NG", name="cam2_0004.png", when=at(0, 4)))
    url = f"/api/v2/projects/{pid}/decision-search"
    ids = lambda **params: [r["decisionId"] for r in api.get(url, params=params).json()["items"]]  # noqa: E731
    assert ids(q="lot-7781", field="part") == ["b", "a"]
    assert api.get(url, params=dict(q="LOT-7781-A")).json()["items"][0]["partId"] == "LOT-7781-A"
    assert ids(q="0002") == ["b"]
    assert ids(q="100%") == ["c"]
    assert ids(q="cam1", field="part") == []
    assert ids(defectType="dent") == ["c"]
    assert ids(defectType="") == ["d"]
    assert ids(held=True, verdict="불합격") == ["d"]
    page = api.get(url, params=dict(q="cam", limit=3)).json()
    assert [r["decisionId"] for r in page["items"]] == ["d", "c", "b"] and page["nextCursor"] == "b"
    assert ids(q="cam", after="b") == ["a"]
    refused = api.get(url)
    assert refused.status_code == 422 and refused.json()["code"] == "search_required"
    assert api.get(url, params=dict(q="x", after="missing")).status_code == 422


@pytest.mark.parametrize("upgrading", [False, True], ids=["new", "upgrading"])
def test_pareto_and_search_keep_the_entire_defect_label(server, upgrading):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    prefix = "표면" * 40
    first, second = (prefix + "가" * 19 + suffix for suffix in ("가", "나"))
    items = [
        line("one", "불합격", model_verdict="NG", prediction=first),
        line("two", "불합격", model_verdict="NG", regions=[{"cls": second}]),
        line("both", "불합격", model_verdict="NG",
             regions=[{"label": first}, {"cls": first}, {"cls": second}]),
        line("short", "불합격", model_verdict="NG", prediction=prefix),
        line("trial", "불합격", model_verdict="NG", prediction=second, trial=True),
    ]
    with ledger.connection(directory) as db:
        for item in items:
            ledger.save(db, item)
        if upgrading:
            # Revision 5 indexed only the first 80 characters, once per photo.
            db.execute("update mes.trend_facts set types=?", (json.dumps([prefix], ensure_ascii=False),))
            db.execute("delete from mes.trend_types")
            db.execute("insert into mes.trend_types select q,model,?,count(*) from mes.trend_facts "
                       "where trial=0 group by q,model", (prefix,))
            db.execute("insert or replace into mes.trend_ready values(5,5,1)")
        else:
            db.execute("insert or replace into mes.trend_ready values(?,5,1)", (trends.FILL_REVISION,))
        before = db.execute("select id,body from mes.decisions order by id").fetchall()

    base = f"/api/v2/projects/{pid}"
    report = api.get(base + "/operation-trends").json()
    assert report["failedPhotos"] == 4 and report["uncertainRecords"] == 0
    assert report["pareto"] == [{"type": first, "count": 2}, {"type": second, "count": 2},
                                {"type": prefix, "count": 1}]
    for label, expected in [(first, ["both", "one"]), (second, ["both", "trial", "two"]), (prefix, ["short"])]:
        result = api.get(base + "/decision-search", params={"defectType": label})
        assert result.status_code == 200
        assert sorted(row["decisionId"] for row in result.json()["items"]) == expected
    assert api.get(base + "/decision-search", params={"defectType": first + "가"}).status_code == 422
    assert api.get(base + "/operation-trends").json()["pareto"] == report["pareto"]
    with ledger.connection(directory) as db:
        assert db.execute("select id,body from mes.decisions order by id").fetchall() == before


def test_only_count_distinct_displayed_types_per_photo(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    regions = [{"cls": "금"}, {"cls": " 금 "}, {"label": "금 "}, {"label": "오염"}]
    with ledger.connection(directory) as db:
        ledger.save(db, line("multi", "불합격", model_verdict="NG", regions=regions))
    result = api.get(f"/api/v2/projects/{pid}/operation-trends").json()
    assert result["failedPhotos"] == 1 and result["uncertainRecords"] == 0
    assert result["pareto"] == [{"type": "금", "count": 1}, {"type": "오염", "count": 1}]
    for kind in result["pareto"]:
        rows = api.get(f"/api/v2/projects/{pid}/decision-search", params={"defectType": kind["type"]}).json()
        assert len(rows["items"]) == kind["count"]


@pytest.mark.parametrize("fields", [
    {"trial": 1}, {"modelId": []}, {"name": "\ud800"}, {"time": "2026-12-14"},
    {"partId": "\ud800"}, {"regions": [{"cls": "\ud800"}]},
    {"time": "2026-12-14T01:02:03"}, {"time": "2026-12-14T01:02:03+00:60"},
    {"name": 1}, {"partId": []}, {"modelId": "\ud800"},
    {"prediction": "긁힘" * 51}, {"regions": [{"label": "금" * 101}]},
], ids=["nonboolean-trial", "wrong-model-type", "invalid-name", "missing-time", "invalid-part", "invalid-type",
        "missing-zone", "invalid-zone", "wrong-name-type", "wrong-part-type", "invalid-model",
        "overlong-prediction", "overlong-region"])
def test_a_damaged_field_cannot_make_the_ledger_unreadable_or_hide_a_rejection(server, fields):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    bad = dict(line("damaged", "불합격", model_verdict="NG"), **fields)
    with ledger.connection(directory) as db:
        ledger.save(db, line("known", "불합격", model_verdict="NG"))
        db.execute("insert into mes.decisions values(?,?,?)", ("damaged", at(), json.dumps(bad)))
    result = api.get(f"/api/v2/projects/{pid}/operation-trends").json()
    assert result["uncertainRecords"] == 1
    assert result["totals"]["failed"] == result["failedPhotos"] == 1
    assert result["openLineReviews"] is None


def test_an_unclear_answer_still_holds_the_pass_in_trends_and_deleted_inspections(tmp_path):
    from backend.api.v2 import decision_records as ledger

    # Switching off two-person checks cannot clear a kept answer that does not match.
    state = dict(secondCheckPercent=0, reviewResults={"second/inspection/run-1/90": None})
    row = decided(dict(line("run-1", "합격", human="OK"), source="run", runId="run", rowId=1))
    assert ledger.pass_held(row, {}) is None
    assert ledger.pass_held(row, state)
    with ledger.connection(tmp_path) as db:
        db.execute("insert or replace into mes.trend_ready values(?, 0, 1)", (trends.FILL_REVISION,))
        ledger.save(db, row)
        assert not list(trends._waiting_passes(db, {}, "1", ()))
        assert [held["id"] for held in trends._waiting_passes(db, state, "1", ())] == ["run-1"]
        assert trends._deleted_reviews(db, {"run"}, "2000", "2100", "active", state)[:2] == (1, 1)


def test_the_change_watch_names_what_another_model_judged_and_adds_up_with_the_trends(server):
    """The walk of 2026-12-29: 194 photos on one page and 302 on the other, and three days that looked empty."""
    from backend.api.v2 import store

    app, api = server
    pid, project, directory, ledger = seed(app, api)
    with store.transaction(project) as state:
        state["designationHistory"] = [dict(modelId="before", at=at(20)), dict(modelId="active", at=at(1))]
    with ledger.connection(directory) as db:
        for item in (line("new-1", "불합격", model_verdict="NG", when=at(0)), line("new-2", "재검", when=at(1)),
                     line("old-1", "불합격", model_verdict="NG", model="before", when=at(1)),
                     line("old-2", "불합격", model_verdict="NG", model="before", when=at(3)),
                     line("trial", "불합격", model_verdict="NG", model="before", when=at(3), trial=True)):
            ledger.save(db, item)
    base = f"/api/v2/projects/{pid}"
    trends_days = api.get(base + "/operation-trends?days=7").raise_for_status().json()["days"]
    report = api.get(base + "/drift?days=7").raise_for_status().json()
    assert report["since"] == trends_days[-2]["day"]
    assert [(day["volume"], day["otherModels"]) for day in report["days"][-4:]] == [(0, 1), (0, 0), (1, 1), (1, 0)]
    assert [day["volume"] + day["otherModels"] for day in report["days"]] == [day["total"] for day in trends_days]


def test_the_misses_say_on_how_many_photos_people_disagree(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    agreed = decided(line("agreed", "불합격", human="NG"))
    split = decided(line("split", "불합격", human="NG"))
    split["overrideHistory"].append(dict(split["overrideHistory"][0], actor="other", revision=2, decision="OK", previous="NG"))
    split.update(verdict="합격", humanVerdict="OK")
    with ledger.connection(directory) as db:
        for item in (agreed, split):
            ledger.save(db, item)
        assert db.execute("select count(*) from mes.trend_facts where miss=1").fetchone()[0] == 2
    assert api.get(f"/api/v2/projects/{pid}/operations-status").raise_for_status().json()["disputedMissCount"] == 1
