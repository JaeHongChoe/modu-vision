"""R799. A first start can infer a missing receipt only for a possible pass."""
from contextlib import closing
import json
import sqlite3
import time

import pytest

from backend import upgrade_return
from backend.api.v2 import decision_records, record_recovery
from backend.tests.test_copy_folders_follow_2026_12_23 import floor, stored_evaluation_pass, team  # noqa: F401
from backend.tests.test_upgrade_changes_2026_12_23 import LEDGER, site  # noqa: F401


def earlier(directory, records, *, receiver):
    """The published version had the verdicts and their history, but no table of delivery receipts."""
    with closing(sqlite3.connect(directory / decision_records.FILE)) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("create table hook(id integer primary key, url text, secret text)")
        if receiver:
            db.execute("insert into hook values(1,'','')")
        for pid, (verdict, words) in enumerate(records, 1):
            key = f"run-{pid}"
            history = [dict(revision=n, previous=previous, decision=word)
                       for n, (previous, word) in enumerate(zip([None] + words, words), 1)]
            body = dict(decisionId=key, runId="run", rowId=pid, source="run", initialVerdict="재검",
                        modelVerdict="REVIEW", humanVerdict=words[-1] if words else None,
                        verdict=verdict, overrideHistory=history)
            db.execute("insert into decisions values(?,?,?)", (key, "2026-01-01T00:00:00+00:00", json.dumps(body)))


def warnings(directory):
    with decision_records.connection(directory) as db:
        return [key for key, in db.execute("select id from mes.notice_corrections order by id")]


def test_upgrade_does_not_warn_for_a_reject_or_its_withdrawal(tmp_path):
    earlier(tmp_path, [("불합격", ["NG"]), ("재검", ["NG", None])], receiver=True)
    assert warnings(tmp_path) == []


def test_offline_update_does_not_invent_a_receiver_for_eight_reviews(tmp_path):
    earlier(tmp_path, [("재검", [])] * 8, receiver=False)
    assert warnings(tmp_path) == []


def test_an_unknown_first_verdict_is_not_proof_of_a_reject(tmp_path):
    earlier(tmp_path, [("불합격", ["NG"])], receiver=True)
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db, db:
        db.execute("update decisions set body=json_remove(body,'$.initialVerdict','$.modelVerdict')")
    assert warnings(tmp_path) == ["run-1"]


def test_a_start_that_cannot_listen_can_return_after_opening_the_ledger(opened_release, site):  # noqa: F811
    data, checkout = site
    with decision_records.connection((data / LEDGER).parent):
        pass
    upgrade_return.mark(data, checkout, phase="starting")
    upgrade_return.put_back(data, checkout)


def test_an_old_receiver_may_still_hold_only_the_passes(tmp_path):
    earlier(tmp_path, [("재검", ["OK", None]), ("불합격", ["OK", "NG"]),
                       ("재검", ["NG", None]), ("불합격", ["NG"]), ("재검", []),
                       ("재검", []), ("불합격", []), ("재검", [])], receiver=True)
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db, db:
        db.execute("update decisions set body=json_set(body,'$.modelWouldPass',1) where id='run-5'")
        db.execute("update decisions set body=json_set(body,'$.saidPass',1) where id='run-6'")
        db.execute("update decisions set body=json_set(body,'$.initialVerdict','합격') where id='run-7'")
        db.execute("update decisions set body='{' where id='run-8'")
    # The service sets damaged records aside before any index reads the old text.
    home = tmp_path / "inspections"
    (home / "run").mkdir(parents=True)
    assert record_recovery.set_aside(tmp_path, decision_records.FILE, home, "test") == 1
    assert warnings(tmp_path) == ["run-1", "run-2", "run-6", "run-7", "run-8"]


def test_an_overruled_automatic_pass_waits_for_the_receivers_confirmation(opened_release, floor, monkeypatch):  # noqa: F811
    """The published inspection has no human OK. Only its initial verdict proves the pass."""
    from backend.tests.test_copy_waiting_receipt import _read_warning
    from backend.tests.test_crosscheck_paths import allow_exception
    from backend.tests.test_crosscheck_verdict import model_pass, stand_in
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    deliver = decision_records.deliver
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    receiver = Receiver(monkeypatch, floor.project)
    part = floor.copied("sorted")
    key = f"{part.id}-{part.pid}"

    def offer():
        # A drift alert can take a turn. Wait for a new offer of this decision,
        # even when the previous refusal had exactly the same verdict.
        before = len(receiver.verdicts(part.run))
        for _ in range(30):
            with decision_records.connection(receiver.directory) as db:
                db.execute("update mes.outbox set due=case when json_extract(body,'$.decisionId')=? then 0 else ? end",
                           (key, time.time() + 600))
            deliver(receiver.directory)
            if len(receiver.verdicts(part.run)) > before:
                return
            time.sleep(.1)
        raise AssertionError(receiver.verdicts(part.run))

    floor.check(part, "합격")
    offer()
    assert receiver.verdicts(part.run) == ["합격"]
    floor.say(part, "NG", override=True)
    floor.check(part, "불합격")
    with decision_records.connection(receiver.directory) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (key,)).fetchone()[0])
        assert body["initialVerdict"] == "합격" and [row["decision"] for row in body["overrideHistory"]] == ["NG"]
        # The published version kept the correction in the outbox without numbering it.
        db.execute("update mes.outbox set revision=null,sent=''")
        db.execute("delete from mes.decision_revisions")
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from mes.sqlite_master where type=? and name glob 'notice_*'", (kind,)).fetchall():
                db.execute(f'drop {kind} mes."{name}"')
        db.execute("drop trigger if exists mes.queued_pass")
    decision_records.forget(receiver.directory)
    assert _read_warning(floor, part, "correctionWarning") == decision_records.CORRECTION_WARNING
    receiver.status = 503
    offer()
    assert receiver.verdicts(part.run) == ["합격", "불합격"]
    assert _read_warning(floor, part, "correctionWarning") == decision_records.CORRECTION_WARNING
    receiver.status = 204
    offer()
    assert receiver.verdicts(part.run) == ["합격", "불합격", "불합격"]
    assert _read_warning(floor, part, "correctionWarning") is None


def test_only_offered_pass_notices_are_evidence_in_the_published_queue(tmp_path):
    earlier(tmp_path, [("재검", [])] * 3, receiver=True)
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db, db:
        db.execute("""create table outbox(id integer primary key autoincrement, body text,
                                         attempts integer default 0, due real default 0)""")
        for pid, (attempts, due) in enumerate([(0, 0), (0, 100), (1, 0)], 1):
            db.execute("insert into outbox(body,attempts,due) values (?,?,?)",
                       (json.dumps(dict(decisionId=f"run-{pid}", verdict="합격")), attempts, due))
    assert warnings(tmp_path) == ["run-2", "run-3"]


@pytest.mark.parametrize("word, verdict", [
    pytest.param("NG", "불합격", id="a person rejects"),
    pytest.param(None, "재검", id="a label changes"),
])
def test_a_withdrawal_while_the_upgrade_count_waits_has_its_own_receipt(floor, monkeypatch, word, verdict):  # noqa: F811
    """The comparison is still pending when the person acts. Its total cannot acknowledge their correction."""
    from backend.api.v2 import notice_follow
    from backend.tests.test_crosscheck_longlocks_second_2026_12_30 import Told

    told = Told(floor, monkeypatch)
    # Open a new upgrade exactly as first_start does. Dropping live tables
    # here can start a separate ledger recovery before the person can act.
    change = "compare-the-standing-pass"
    monkeypatch.setattr(notice_follow, "CHANGES", (*notice_follow.CHANGES, change))
    with monkeypatch.context() as hold:
        hold.setattr(notice_follow, "first_start", lambda directory, change: False)
        with decision_records.connection(told.directory) as db:
            db.execute("begin immediate")
            notice_follow._open(db, change)
            assert db.execute("""select 1 from mes.notice_change_items
                where change=? and id=? and before='합격' and verdict is null""", (change, told.key)).fetchone()
            db.commit()
        assert told.told() == ("합격", 1)
        floor.say(told.part, word)
        assert told.warned() == [True] * 3
    told.receiver.status = 503
    assert notice_follow.first_start(told.directory, change)
    told.send(verdict)
    assert told.receiver.verdicts(told.part.run) == ["합격", verdict]
    assert told.told() == (verdict, 0)
    assert told.warned() == [True] * 3
    told.receiver.status = 204
    told.send()
    assert told.receiver.verdicts(told.part.run) == ["합격", verdict, verdict]
    assert told.told() == (verdict, 1)
    assert told.warned() == [False] * 3
    with decision_records.connection(told.directory) as db:
        assert not [item for item in notice_follow.changes(db) if item["kind"] == "upgrade"]


def test_an_uncertain_withdrawal_without_a_queue_is_offered_again(floor, monkeypatch):  # noqa: F811
    """An address change discarded both the receipts and the queue. No new human action is needed."""
    from backend.api.v2 import notice_follow
    from backend.tests.test_crosscheck_longlocks_second_2026_12_30 import Told

    told = Told(floor, monkeypatch)
    floor.say(told.part, None)
    with decision_records.connection(told.directory) as db:
        db.execute("delete from mes.outbox")
        db.execute("delete from mes.delivery_attempts")
        db.execute("insert or replace into mes.hook_revision values(1,'changed')")
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from mes.sqlite_master where type=? and name glob 'notice_*'", (kind,)).fetchall():
                db.execute(f'drop {kind} mes."{name}"')
    told.first_opening()
    assert told.warned() == [True] * 3
    told.receiver.status = 503
    for _ in range(30):
        notice_follow._seen.pop(str(told.directory), None)
        told.send()
        if told.receiver.verdicts(told.part.run)[-1] == "재검":
            break
        time.sleep(.1)
    assert told.receiver.verdicts(told.part.run) == ["합격", "재검"]
    assert told.warned() == [True] * 3
    told.receiver.status = 204
    told.send()
    assert told.receiver.verdicts(told.part.run) == ["합격", "재검", "재검"]
    assert told.warned() == [False] * 3
