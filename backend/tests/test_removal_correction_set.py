"""The short sentence is not an approval. Shipped release, both removal routes."""
from contextlib import closing
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records as records
from backend.tests import test_crosscheck_notices_2026_12_30 as reading
from backend.tests import test_crosscheck_notices_sixth_2026_12_31 as sixth
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.assistant_every_tool import BASE
from backend.tests.test_crosscheck_notices_sixth_2026_12_31 import (  # noqa: F401
    at_rest, reviewers, session, stored_evaluation_pass, team,
)
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in


def _many(case, n):
    reading.owed_without_receiver(case)
    with records.connection(case.receiver.directory) as db:
        at, body = db.execute("select at,body from mes.decisions where id=?", (case.id,)).fetchone()
        names = [case.id]
        for i in range(2, n + 1):
            key = f"{case.root.name}-{i}"
            names.append(key)
            text = json.dumps(dict(json.loads(body), decisionId=key, rowId=i))
            db.execute("insert into mes.decisions values(?,?,?)", (key, at, text))
            db.execute("insert into mes.notice_pass_due values(?)", (key,))
            db.execute("insert into mes.decision_revisions values(?,1)", (key,))
    return sorted(names)


@pytest.mark.parametrize("number,unknown", [(6, False), (7, True), (200, False)])
@pytest.mark.parametrize("route", ["page", "assistant"])
def test_all_names_survive_approval(at_rest, session, reviewers, monkeypatch, route, number, unknown):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    names = _many(case, number)
    if unknown:
        reading._page(case, "outbox")
    shown = reading.seen_before(case)
    rid, card = reading._card(session, case)
    target = card["target"]["removal"]
    for key in (*sixth.COUNTS, "correctionIds", "allCorrectionIds", "correctionMessage", "correctionSet"):
        assert target[key] == shown[key]
    assert shown["holds"]["correctionSet"] == shown["correctionSet"]
    assert shown["allCorrectionIds"] == names and shown["correctionIds"] == names[:5]
    assert shown["undeliveredCorrections"] == (None if unknown else number)
    message = shown["correctionMessage"]
    assert f"외 {number - 5}건" in message
    if unknown:
        assert "더 있을 수 있습니다" in message
    if route == "page":
        result = reading._confirmed(case, shown).raise_for_status().json()["removed"]
    else:
        end = reading._approve(session, rid, card)
        assert end["type"] == "final" and message in end["text"], end
        events = session[1].get(f"{BASE}/runs/{rid}/events").raise_for_status().json()["events"]
        result, = [event["result"] for event in events if (event.get("result") or {}).get("deleted")]
    for receipt in (result, reading.recorded(case)):
        assert receipt["correctionIds"] == names
        assert receipt["correctionMessage"] == message
        assert all(receipt[key] == shown[key] for key in sixth.COUNTS)


@pytest.mark.parametrize("change", ["added", "gone", "exchanged", "revision", "body"])
@pytest.mark.parametrize("route", ["page", "assistant"])
def test_change_after_five(at_rest, session, reviewers, monkeypatch, change, route):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    names = _many(case, 8)
    with records.connection(case.receiver.directory) as db:
        db.execute("delete from mes.notice_pass_due where id=?", (names[-1],))
    shown = reading.seen_before(case)
    if route == "assistant":
        rid, card = reading._card(session, case)
    with records.connection(case.receiver.directory) as db:
        if change in ("added", "exchanged"):
            db.execute("insert into mes.notice_pass_due values(?)", (names[-1],))
        if change in ("gone", "exchanged"):
            db.execute("delete from mes.notice_pass_due where id=?", (names[-2],))
        if change == "revision":
            db.execute("update mes.decision_revisions set revision=2 where id=?", (names[-2],))
        if change == "body":
            db.execute("update mes.decisions set body=json_set(body,'$.revision',77) where id=?", (names[-2],))
    current = reading.seen_before(case)
    assert current["correctionIds"] == shown["correctionIds"]
    assert current["correctionSet"] != shown["correctionSet"]
    if route == "assistant":
        error = reading._approve(session, rid, card)
        assert error["status"] == 412
        message = error["text"]
    else:
        refused = reading._confirmed(case, shown)
        assert refused.status_code == 409
        assert refused.json()["details"]["correctionSet"] == current["correctionSet"]
        message = refused.json()["message"]
    if change in ("added", "exchanged"):
        assert "1건 추가" in message and "검사를 잠시 중지" in message
    assert case.root.exists()


def test_switch_off_when_receiver_is_gone(at_rest, session, monkeypatch):  # noqa: F811
    app, api = session
    stand_in(monkeypatch, held_pass)
    tables = []
    failures = []
    while True:
        _, base, project = goodbad(app.state.core, api, "통보 해제")
        case = reading._owed_with_receiver(exits.Case((api, None, base, project), monkeypatch))
        case.receiver.status = 503
        if not tables:
            with closing(sqlite3.connect(case.receiver.directory / records.FILE)) as db:
                tables = [row[0] for row in db.execute(
                    "select name from sqlite_master where type='table' and rootpage>0 order by name desc")]
            print("switch-off tables", len(tables), flush=True)
        table = tables.pop()
        reading._page(case, table)
        try:
            if table in ("hook_actor", "alert_first_failure", "input_stopped"):
                path = base + "/decision-webhook"
                state = api.get(path).raise_for_status()
                assert state.json()["enabled"]
                headers = {k: state.headers[k] for k in (records.HOOK_REVISION, records.QUEUE_REVISION)}
                off = api.put(path, json={"url": None}, headers=headers).status_code
                assert off == 200
            else:
                off = sixth._off(case)
            if off == 200:
                with records.preview_connection(case.receiver.directory, as_is=True) as db:
                    assert not db.execute("select 1 from mes.hook").fetchone()
            else:
                assert off == 409, off
                problem = api.put(base + "/decision-webhook", json={"url": None}).json()
                assert "프로젝트 삭제" in problem["message"]
                print("unreadable switch", table, flush=True)
            assert reading._steps(case, 2) == [] and not case.root.exists()
        except Exception as exc:
            failures.append((table, str(exc)[:180]))
            print("failed switch", failures[-1], flush=True)
        if not tables:
            break
    assert not failures, failures


def test_send_failure_has_the_same_way_out(at_rest, session, reviewers, monkeypatch):  # noqa: F811
    case = reading._owed_with_receiver(exits.Case(reviewers, monkeypatch))
    reading._page(case, "decision_revisions")
    rid, card = reading._card(session, case)
    end = reading._approve(session, rid, card)
    refused = reading._confirmed(case, reading.seen_before(case))
    assert refused.status_code == end["status"] == 409 and case.root.exists()
    assert refused.json()["code"] == "correction_send_failed"
    assert "서버 관리자" in end["text"] == refused.json()["message"]
    assert sixth._off(case) == 200
    assert not reading._steps(case, 1) and not case.root.exists()


@pytest.mark.parametrize("edit", [False, True])
def test_only_the_revision_written_by_settlement_is_covered(at_rest, reviewers, monkeypatch, edit):  # noqa: F811
    from backend.api.v2 import carried
    from backend.tests.test_secondcheck_undo_2026_12_24 import set_action

    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == exits.PASS and carried.idle(30)
    assert sixth._off(case) == 200
    set_action(case.project, case.run, 1, 1, "{")
    shown = reading.seen_before(case)
    assert shown["correctionIds"] == [case.id]
    original = records.settle_removal

    def settle(*args, **kwargs):
        covered = original(*args, **kwargs)
        if edit:
            with records.connection(case.receiver.directory) as db:
                db.execute("update mes.decision_revisions set revision=revision+1 where id=?", (case.id,))
        return covered

    monkeypatch.setattr(records, "settle_removal", settle)
    response = reading._confirmed(case, shown)
    assert response.status_code == (409 if edit else 200)
    assert case.root.exists() == edit
    if edit:
        assert response.json()["code"] == "project_removal_changed"
    else:
        assert reading.recorded(case)["correctionIds"] == [case.id]
