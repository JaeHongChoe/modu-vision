"""Assistant trends use the installation's calendar and the whole period, even at the year boundary."""

from datetime import datetime, timedelta, timezone
import json
import time
from zoneinfo import ZoneInfo

import pytest

from backend.api.v2 import carried, decision_records, notice_follow, operation_trends
from backend.tests.test_assistant_product_journeys import API, result, session, start_journey, wait
from backend.tests.test_assistant_project_removal import project_path
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_quiet_ledger_2026_12_23 import rounds
from backend.tests.test_v2_operation_trends import line

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def project(session):
    app, c = session
    pid = c.post(API, json={"name": "기간 대조", "task": "classification"}).json()["id"]
    return pid, project_path(app, pid) / "v2"


def read(session, pid, days, zone="UTC"):
    _, c = session
    c.headers["X-Modu-Timezone"] = zone
    history = []

    def capture(ctx):
        history.append(result(ctx, "operation_trends"))
        return {"text": "운영 추이를 확인하십시오."}

    rid, _ = start_journey(session, "운영 추이를 확인하십시오.", [
        ("operation_trends", dict(project_id=pid, days=days)), ("final", capture),
    ], project=pid)
    page = wait(c, rid, "done", "failed")
    assert page["state"] == "done", page["events"][-1]
    event = next(e for e in page["events"] if e["type"] == "result"
                 and e["operationId"].startswith("operation_trends_"))
    assert len(history) == 1
    view = event["result"]
    expected_zone = operation_trends.zone_name(operation_trends.server_zone())
    assert view.get("timeZone") == expected_zone
    assert "timeZone" not in history[0] and zone not in json.dumps(history[0])
    assert expected_zone not in json.dumps(history[0])
    return history[0], view


@pytest.mark.usefixtures("opened_release")
def test_the_whole_period_uses_server_midnight_and_no_private_values(session, project, monkeypatch):
    pid, path = project
    instant = datetime.now(timezone.utc).replace(hour=23, minute=56, second=0, microsecond=0) - timedelta(days=3)
    with decision_records.connection(path) as db:
        decision_records.save(db, line("one", "합격", when=instant.isoformat()))
        decision_records.save(db, line("two", "재검", when=instant.isoformat(), name="확인 자료.png"))
        decision_records.save(db, line("three", "불합격", model_verdict="NG", when=instant.isoformat(),
                                       regions=[{"cls": "확인용 종류"}]))
        decision_records.save(db, line("skip", "불합격", when=instant.isoformat(), trial=True))
        decision_records.save(db, line("old", "불합격", model_verdict="NG",
                                       when=(instant - timedelta(days=320)).isoformat()))

    for length, zone, reader in [(7, "UTC", "Etc/GMT-9"), (7, "Etc/GMT-9", "UTC"), (366, "Etc/GMT-9", "UTC")]:
        monkeypatch.setenv("TZ", zone)
        data, view = read(session, pid, length, reader)
        expected = session[1].get(f"{API}/{pid}/operation-trends?days={length}").json()
        assert data["start"] == expected["start"] and data["end"] == expected["end"]
        assert data["periodDays"] == view["periodDays"] == length
        assert data["totals"] == view["totals"] == expected["totals"]
        assert data["totals"]["pending"] == 1
        assert data["totals"]["failed"] == (1 if length == 7 else 2)
        assert data["uncertainRecords"] == data["deletedPending"] == 0
        assert data["days"] == expected["days"] and len(data["days"]) == length
        day = next(row for row in data["days"] if row["pending"])
        assert day["day"] == instant.astimezone(ZoneInfo(zone)).date().isoformat()
        # One of three photos is a waiting pass candidate: a range of 33 points says nothing.
        assert day["yieldRate"] is None and day["yieldHigh"] is None and day["reviewRate"] == 1 / 3
        assert "확인" not in json.dumps(data, ensure_ascii=False)
        assert any(row["type"] and row["type"].startswith("label_") for row in data["pareto"])


def test_only_the_operator_receives_the_server_zone_name(session, project, monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Seoul")
    pid, _ = project
    _, api = session
    api.headers["X-Modu-Timezone"] = "America/New_York"
    history = {}

    def capture(ctx):
        for name in ("operation_day", "drift_report"):
            history[name] = result(ctx, name)
        return {"text": "날짜를 확인하십시오."}

    rid, _ = start_journey(session, "오늘의 검사 날짜와 변화 감지를 확인하십시오.", [
        ("operation_day", dict(project_id=pid)), ("drift_report", dict(project_id=pid, days=1)), ("final", capture),
    ], project=pid)
    page = wait(api, rid, "done", "failed")
    assert page["state"] == "done", page["events"][-1]
    for name in history:
        event = next(e for e in page["events"] if e["type"] == "result"
                     and e["operationId"].startswith(name + "_"))
        assert event["result"]["timeZone"] == "Asia/Seoul"
    day = api.get(f"{API}/{pid}/operation-day").json()
    assert history["operation_day"] == {k: day[k] for k in ("day", "start", "end")}
    assert "timeZone" not in json.dumps(history) and "Asia/Seoul" not in json.dumps(history)


def test_unmeasured_yield_and_unreadable_trends_are_distinct(session, project):
    pid, path = project
    with decision_records.connection(path) as db:
        decision_records.save(db, line("open", "재검", when=datetime.now(timezone.utc).isoformat()))
    data, _ = read(session, pid, 14)
    assert data["totals"] == dict(total=1, passed=0, failed=0, pending=1, routed=1, candidates=1, reviewRate=1, yieldRate=None, yieldHigh=None)
    with decision_records.connection(path) as db:
        decision_records.save(db, line("rejected", "불합격", model_verdict="NG", when=datetime.now(timezone.utc).isoformat()))
        decision_records.save(db, line("unknown", "재검", when="unreadable"))
    partial, view = read(session, pid, 14)
    for entry in (partial, view):
        assert entry["uncertainRecords"] == 1
        assert entry["partial"] is True
        assert entry["knownFailed"] == 1 and "knownMisses" not in entry
        assert not {"totals", "days", "hold", "pareto"} & entry.keys()


def test_preparing_trends_never_expose_placeholder_zeros(session, project, monkeypatch):
    pid, path = project

    def preparing(db, *, directory):
        assert directory == path
        return 10, 300

    monkeypatch.setattr(operation_trends, "prepare", preparing)
    data, view = read(session, pid, 7)
    for entry in (data, view):
        assert entry["preparing"] is True
        assert not {"totals", "days", "hold", "pareto", "uncertainRecords"} & entry.keys()


def test_hold_omits_individual_evidence_and_mismatched_totals_are_refused():
    from fastapi import HTTPException

    from backend.assistant.trend_summary import summary

    date = "2026-02-01"
    counts = dict(total=2, passed=0, failed=1, pending=1, routed=2, yieldRate=0, yieldHigh=0, reviewRate=1)
    comparison = dict(held=2, confirmedFail=1, confirmedPass=0, open=1, deletedOpen=1, basisUnknown=0)
    private = "제외할 자료"
    hold = dict(**comparison, modelId=private, firstHeldDay=date, lastMissDay=date,
                misses=[dict(decisionId=private, name=private, time=date, imageUrl=private)])
    report = dict(start=date, end=date, timeZone="UTC", days=[dict(day=date, **counts)],
                  totals=counts, failedPhotos=1, deletedPending=1, activeModelId=private,
                  uncertainRecords=0, hold=hold, pareto=[dict(type=f"{private}{n}", count=1) for n in range(26)])
    result = summary(report, lambda _: "label")
    assert result["hold"] == comparison
    assert result["additionalTypes"] == 6 and len(result["pareto"]) == 20
    assert private not in json.dumps(result, ensure_ascii=False)
    partial = summary(dict(report, uncertainRecords=1), lambda _: "label")
    assert partial == dict(start=date, end=date, periodDays=1, partial=True, uncertainRecords=1,
                           knownFailed=1, knownMisses=1, knownDeletedPending=1)
    for patch in (dict(days=[]), dict(totals=dict(counts, yieldRate=1)), dict(totals=dict(counts, yieldHigh=1)), dict(deletedPending=2),
                  dict(totals=dict(counts, routed=1, reviewRate=.5))):
        with pytest.raises(HTTPException) as exc:
            summary({**report, **patch}, lambda _: "label")
        assert exc.value.status_code == 502


@pytest.mark.usefixtures("opened_release")
def test_a_reading_counts_earlier_records_without_storing_the_index(session, project):
    """화면에서 추이를 연 적이 없는 프로젝트도 도우미가 집계합니다. 집계표는 저장하지 않습니다."""
    pid, path = project
    when = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with decision_records.connection(path) as db:
        decision_records.save(db, line("one", "합격", when=when))
    # The first request of any kind makes the server compare the project's records with its inspections once
    # (``carried.compare``), and its delivery loop then compares them once for the receivers (``notice_follow``). Both
    # are stored and are not the reading's: they are over before the bytes are taken.
    session[1].get(f"{API}/{pid}").raise_for_status()
    kept = project_of(session[0].state.core, pid)
    assert carried.ready(kept)
    until = time.monotonic() + 30
    while not all(notice_follow.first_start(path, change) for change in notice_follow.CHANGES):
        assert time.monotonic() < until
    rounds(kept)
    with decision_records.connection(path) as db:
        for table in ("trend_facts", "trend_totals", "trend_ready"):
            db.execute(f"delete from mes.{table}")
    before = (path / decision_records.FILE).read_bytes()
    data, _ = read(session, pid, 7)
    assert data["totals"]["passed"] == 1
    assert (path / decision_records.FILE).read_bytes() == before
