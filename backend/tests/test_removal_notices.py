"""Correction loss belongs to the approval, including one issued by the assistant. Shipped release."""
from contextlib import closing, contextmanager
import json
import sqlite3
import threading

import pytest

from backend.api.v2 import carried, decision_records, drift_watch, ledger_mark, operation_trends, project_removal, unstarted
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_assistant_decision_preview import pending
from backend.tests.test_assistant_project_removal import removal
from backend.tests.test_crosscheck_notices_2026_12_30 import (
    approved, broken, damaged, owed_without_receiver, recorded, seen_before, spoil, told,
)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def fields(row):
    return {k: row[k] for k in ("undeliveredCorrections", "correctionIds", "correctionMessage")}


def confirm(case, seen):
    return approved(case, expectedName=seen["name"], expectedPhotos=seen["photos"],
                    expectedModels=seen["models"], expectedExcluded=seen["excluded"],
                    expectedHolds=json.dumps(seen["holds"]),
                    expectedUndeliveredCorrections=json.dumps(seen["undeliveredCorrections"]),
                    expectedCorrectionIds=json.dumps(seen["correctionIds"], separators=(",", ":")))


@pytest.mark.parametrize("fault", ["missing", "stopped", "record", "count", "inspection", "mixed"])
def test_known_delivery_and_unknown_loss(reviewers, monkeypatch, fault):
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == exits.PASS and carried.idle(30)
    if fault in ("missing", "stopped"):
        for path in case.receiver.directory.glob(decision_records.FILE + "*"):
            path.unlink()
        if fault == "stopped":
            (case.receiver.directory / decision_records.FILE).write_bytes(b"damaged" * 1000)
            unstarted.failed(case.receiver.directory.parent, case.project, ledger_mark.EmptyLedger())
            assert case.api.get(case.base).status_code == 503
    elif fault == "record":
        spoil(case.project, case.id)
    elif fault == "count":
        def unavailable(*args):
            raise OSError("unavailable")
        monkeypatch.setattr(decision_records, "_corrections", unavailable)
    else:
        if fault == "mixed":
            with decision_records.connection(case.receiver.directory) as db:
                db.execute("insert into mes.notice_pass_due values('missing-row')")
        broken(case)
    seen = seen_before(case)
    if fault != "inspection":
        assert seen["undeliveredCorrections"] is None
        assert "확인할 수 없습니다" in seen["correctionMessage"]
        assert approved(case).status_code == 409 and case.root.exists()
    else:
        assert seen["undeliveredCorrections"] == 0
    if fault == "mixed":
        case.receiver.status = 503
        refused = confirm(case, seen)
        assert refused.status_code == 409 and refused.json()["code"] == "corrections_pending"
        assert case.root.exists()
        case.receiver.status = 200
        with decision_records.connection(case.receiver.directory) as db:
            db.execute("update mes.outbox set due=0")
    answer = confirm(case, seen)
    assert answer.status_code == 200, answer.text
    assert fields(seen) == fields(answer.json()["removed"]) == fields(recorded(case))
    if fault == "inspection":
        assert [n["verdict"] for n in told(case)] == [exits.PASS, exits.REVIEW]
    if fault == "mixed":
        assert [n["verdict"] for n in told(case)] == [exits.PASS, exits.REVIEW, exits.REVIEW]
        assert case.receiver.numbers[-1] == case.receiver.numbers[-2]


@pytest.fixture
def manual_sender(monkeypatch):
    # Start the real assistant, but leave delivery to the test receiver and the
    # approval itself. A periodic sender must not race the controlled deliveries.
    monkeypatch.setattr(decision_records, "dispatch", lambda app: None)


@pytest.mark.parametrize("kind", ["off", "unknown", "settled", "ledger", "missing"])
def test_real_assistant_approval_and_delivery(manual_sender, session, reviewers, monkeypatch, kind):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    if kind == "settled":
        case.by_person()
        assert exits.notice(case) == exits.PASS and carried.idle(30)
        damaged(case)
    else:
        owed_without_receiver(case)
        if kind == "unknown":
            spoil(case.project, case.id)
        if kind in ("ledger", "missing"):
            for path in case.receiver.directory.glob(decision_records.FILE + "*"):
                path.unlink()
            if kind == "ledger":
                (case.receiver.directory / decision_records.FILE).write_bytes(b"damaged" * 1000)
    preview = seen_before(case)
    assert preview["undeliveredCorrections"] == {"off": 1, "settled": 0}.get(kind)
    rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
    assert fields(card["target"]["removal"]) == fields(preview)
    reply = removal(session[1], rid, card)
    result = wait(session[1], rid, "done", "failed")
    assert result["state"] == "done", result["events"][-1]
    assert fields(reply["removal"]) == fields(preview) == fields(recorded(case))
    assert preview["correctionMessage"] in result["events"][-1]["text"]
    if kind == "settled":
        assert [n["verdict"] for n in told(case)] == [exits.PASS, exits.REVIEW]


@pytest.mark.parametrize("extra", [0, 1, 9])
def test_bounded_decision_list_and_stale_approval(reviewers, monkeypatch, extra):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    first = seen_before(case)
    with decision_records.connection(case.receiver.directory) as db:
        row = db.execute("select at, body from mes.decisions where id=?", (case.id,)).fetchone()
        for n in range(extra):
            key = f"{case.root.name}-{n + 2}"
            db.execute("insert into mes.decisions values(?,?,?)",
                       (key, row[0], json.dumps(dict(json.loads(row[1]), decisionId=key, rowId=n + 2))))
            db.execute("insert into mes.notice_pass_due values(?)", (key,))
    if extra:
        changed = confirm(case, first)
        assert changed.status_code == 409 and changed.json()["code"] == "project_removal_changed"
        assert case.root.exists()
    seen = seen_before(case)
    assert seen["undeliveredCorrections"] == extra + 1
    n = min(extra + 1, decision_records.CORRECTION_EXAMPLES)
    assert len(seen["correctionIds"]) == n
    for key in seen["correctionIds"]:
        assert key in seen["correctionMessage"]
    if extra + 1 > n:
        assert f"외 {extra + 1 - n}건" in seen["correctionMessage"]
    assert fields(seen) == fields(confirm(case, seen).raise_for_status().json()["removed"]) == fields(recorded(case))


@pytest.fixture
def controlled_index(manual_sender, monkeypatch):
    # The first full connection must happen where the test puts it. The real
    # index fill runs explicitly between the card and approval in the race case.
    monkeypatch.setattr(operation_trends, "start_filling", lambda app: None)
    monkeypatch.setattr(drift_watch, "tick", lambda *a, **kw: None)
    monkeypatch.setattr(carried, "follow_up", lambda app: None)


@pytest.mark.parametrize("route", ["assistant", "page"])
@pytest.mark.parametrize("table", ["absent", "between", "present"])
def test_unknown_across_receipt_upgrade(controlled_index, session, reviewers, monkeypatch, route, table):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    directory = case.receiver.directory
    spoiled = spoil(case.project, case.id)

    def check_file(expected):
        with closing(sqlite3.connect(directory / decision_records.FILE)) as db:
            assert bool(db.execute("select 1 from sqlite_master where name='notice_corrections'").fetchone()) == expected
            assert db.execute("select cast(body as blob) from decisions where id=?", (case.id,)).fetchone() == (spoiled,)

    if table != "present":
        with closing(sqlite3.connect(directory / decision_records.FILE)) as db:
            db.execute("drop table notice_corrections")
        decision_records.forget(directory)
    seen = seen_before(case)
    assert seen["undeliveredCorrections"] is None and seen["correctionIds"] == [case.id]
    assert seen["secondChecks"] is None and seen["undecided"] is None
    if route == "assistant":
        rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
        assert fields(card["target"]["removal"]) == fields(seen)
    check_file(table == "present")
    if table == "between":
        with decision_records.connection(directory) as db:
            assert db.execute("select id from mes.notice_corrections").fetchall() == [(case.id,)]
        check_file(True)
    if route == "assistant":
        reply = removal(session[1], rid, card)
        result = wait(session[1], rid, "done", "failed")
        assert result["state"] == "done", result["events"][-1]
        assert seen["correctionMessage"] in result["events"][-1]["text"]
        receipt = reply["removal"]
    else:
        receipt = confirm(case, seen).raise_for_status().json()["removed"]
    assert fields(receipt) == fields(seen) == fields(recorded(case))


@pytest.mark.parametrize("edit", ["recovery", "amendment"])
def test_index_recovery_during_approval(controlled_index, session, reviewers, monkeypatch, edit):
    case = owed_without_receiver(exits.Case(reviewers, monkeypatch))
    directory = case.receiver.directory
    spoiled = spoil(case.project, case.id)
    if edit == "recovery":
        rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
        seen = card["target"]["removal"]
        assert seen["undeliveredCorrections"] is None and seen["undecided"] is None
    operation_trends._fill_step(directory.parent, threading.Event(), {})
    carried.require_ready(case.project)
    with decision_records.connection(directory) as db:
        assert db.execute("select cast(body as blob) from mes.damaged_decisions where id=? and restored is not null",
                          (case.id,)).fetchone() == (spoiled,)
    if edit == "amendment":
        # A card that saw the repaired version must still notice an edit in place.
        rid, _, card = pending(session, "delete_project", dict(project_id=case.project["id"]))
        with decision_records.connection(directory) as db:
            db.execute("update mes.decisions set body=json_set(body,'$.fieldOpenedAt',?) where id=?",
                       ("2026-12-30T12:00:00Z", case.id))
    reply = removal(session[1], rid, card)
    result = wait(session[1], rid, "done", "failed")
    if edit == "amendment":
        assert result["events"][-1]["reason"] == "assistant_removal_changed" and case.root.exists()
    else:
        assert result["state"] == "done", result["events"][-1]
        assert fields(reply["removal"]) == fields(seen) == fields(recorded(case))


@pytest.mark.parametrize("error", [OSError, ValueError, sqlite3.DatabaseError])
def test_guard_reports_unavailable_read(session, monkeypatch, error):
    client = session[1]
    project = client.post("/api/v2/projects", json={"name": "삭제 내역 확인"}).raise_for_status().json()["id"]
    rid, _, card = pending(session, "delete_project", dict(project_id=project))
    read = project_removal._read

    @contextmanager
    def unavailable(project, *, preview):
        if not preview:
            raise error("cannot read")
        with read(project, preview=preview) as review:
            yield review

    monkeypatch.setattr(project_removal, "_read", unavailable)
    assert removal(client, rid, card) == {"accepted": True}
    event = wait(client, rid, "failed", "done")["events"][-1]
    assert (event["status"], event["reason"], event["text"]) == (
        422, "assistant_removal_unavailable", project_removal.UNAVAILABLE)
    assert client.get("/api/v2/projects/" + project).status_code == 200
