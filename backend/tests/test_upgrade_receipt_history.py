"""R799. A first start can infer a missing receipt only for a possible pass."""
from contextlib import closing
import json
import sqlite3

from backend import upgrade_return
from backend.api.v2 import decision_records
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
    assert warnings(tmp_path) == ["run-1", "run-2", "run-6", "run-7", "run-8"]
