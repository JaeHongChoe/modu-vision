"""A call with nothing to store makes no decision ledger, and runs no statement that is not read-only.

The loops of the service look at every project several times a second. A look that takes the write lock, or asks SQLite to
make sure of several dozen tables, holds up the line and the people, and adds places where a stop can hit."""
import json
import sqlite3
import threading

import pytest

from backend.api.v2 import (
    alert_mail, carried, decision_records, drift, drift_watch, live_copies, operations_status, store,
)
from backend.tests.test_api_v2 import png, wait
from backend.tests.test_crosscheck_verdict import terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

# As SQLite sees them (``sqlite3_stmt_readonly``): the words around a transaction change nothing in a file.
READ_ONLY = ("select", "pragma", "attach", "detach", "commit", "rollback", "savepoint", "release")


def inspected(api, base):
    run = upload(api, base, ["part.png"])
    terminal(api, run)
    return run


def rounds(project, times=3):
    """What the loops ask of one project, each round as if its time had come."""
    directory = store.v2_dir(project)
    for _ in range(times):
        live_copies._retry_at.clear()
        with drift_watch._SEEN_LOCK:
            for key, (seen, at) in list(drift_watch._SEEN.items()):
                drift_watch._SEEN[key] = (seen, at - 2 * drift_watch.THROTTLE)
        operations_status.queue_alerts(project)
        drift.queue_alerts(directory)
        decision_records.deliver(directory)
        alert_mail.deliver(directory)
        if carried._key(project) in carried._dirty:
            carried._flush(project)
        live_copies.retry_waiting(project)


@pytest.fixture
def statements(monkeypatch):
    """Every statement of this thread that is not read-only, of every connection it opens from now on."""
    found, connect, here = [], sqlite3.connect, threading.get_ident()

    def note(sql):
        text = " ".join(sql.lower().split())
        if threading.get_ident() == here and text != "begin" and text.split(" ")[0] not in READ_ONLY:
            found.append(text)

    def opened(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(note)
        return db

    monkeypatch.setattr(sqlite3, "connect", opened)
    return found


def test_a_project_that_nobody_decided_in_has_no_ledger(reviewers, statements):  # noqa: F811
    client, _, base, project = reviewers
    ledger = store.v2_dir(project) / decision_records.FILE
    sent = client.post(base + "/imports", files=[("files", ("a.png", png(), "image/png"))], data={"label": "OK"})
    assert wait(client, project["id"], sent.json()["id"])["state"] == "done" and client.get(base + "/photos").json()["items"]
    for path in ("", "/photos", "/decisions?newestFirst=true", "/decision-search?verdict=합격", "/operation-trends?days=2",
                 "/operation-day", "/operations-status", "/drift", "/decision-webhook", "/alert-mail", "/review"):
        client.get(base + path).raise_for_status()
        assert not ledger.exists(), path
    statements.clear()
    rounds(project)
    assert not ledger.exists() and statements == []


def test_the_loops_only_read_a_current_ledger_with_nothing_to_send(reviewers, statements):  # noqa: F811
    api, _, base, project = reviewers
    inspected(api, base)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook values(1,'http://127.0.0.1:9/notice','key')")
        db.execute("insert into mes.mail_route values(1,?,null,'2026-12-01')", (json.dumps(["nobody@example.com"]),))
        for table in ("drift_dirty", "outbox"):
            db.execute(f"delete from mes.{table}")
    rounds(project)   # what the address and the first look change is stored once
    with decision_records.connection(store.v2_dir(project)) as db:
        for table in ("outbox", "mail_outbox"):
            db.execute(f"delete from mes.{table}")
    statements.clear()
    rounds(project)
    assert statements == []


def test_an_opening_of_a_ledger_this_process_made_sure_of_runs_no_schema_statement(tmp_path, statements):
    for _ in range(2):
        with decision_records.connection(tmp_path):
            pass
    statements.clear()
    with decision_records.connection(tmp_path) as db:
        assert db.execute("select count(*) from mes.decisions").fetchone() == (0,)
    assert statements == []


@pytest.mark.parametrize("how", ("another file", "a table is gone"))
def test_a_ledger_that_was_replaced_or_changed_gets_its_tables_again(how, tmp_path):
    path = tmp_path / decision_records.FILE
    with decision_records.connection(tmp_path):
        pass
    if how == "another file":   # an earlier version's, put back from a backup under the same name
        path.unlink()
    db = sqlite3.connect(path)
    db.execute("drop table notice_told" if how == "a table is gone"
               else "create table decisions(id text primary key, at text, body text)")
    db.commit()
    db.close()
    with decision_records.connection(tmp_path) as db:
        assert db.execute("select count(*) from mes.notice_told").fetchone() == (0,)


def test_a_ledger_made_after_an_empty_comparison_is_not_taken_for_an_earlier_versions(reviewers, monkeypatch):  # noqa: F811
    """The comparison of an empty project wrote its result into a ledger; now the ledger says it when it is made."""
    api, _, base, project = reviewers
    path = store.v2_dir(project) / decision_records.FILE
    carried._built.clear()
    path.unlink(missing_ok=True)
    carried.ensure(project)
    assert carried.ready(project) and not path.exists()
    inspected(api, base)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select version from mes.carry_index").fetchone() == (carried.VERSION,)
        assert db.execute("select count from mes.line_single_checked").fetchone() == (0,)
    carried._built.clear()   # the service starts again
    read = []
    monkeypatch.setattr(carried, "_reread", lambda project, root, state: read.append(root.name))
    carried.ensure(project)
    assert read == []


def test_a_lost_ledger_is_made_again_from_the_inspections(reviewers):  # noqa: F811
    api, _, base, project = reviewers
    inspected(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    path.unlink()
    carried._built.clear()
    carried.ensure(project)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select count(*) from mes.decisions").fetchone()[0] > 0
