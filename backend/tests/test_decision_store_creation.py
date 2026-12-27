"""A new decision-record store is created in one transaction; an existing one is only added to."""
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import alert_mail, decision_records


def statements(directory):
    """Every statement of the opening. A new store is made by a connection of its own, in a file that is given its name
    when it is whole."""
    seen, real = [], sqlite3.connect

    def traced(*args, **kwargs):
        db = real(*args, **kwargs)
        db.set_trace_callback(lambda text: seen.append(" ".join(text.lower().split())))
        return db

    with closing(real(":memory:")) as db, pytest.MonkeyPatch.context() as patch:
        db.set_trace_callback(lambda text: seen.append(" ".join(text.lower().split())))
        patch.setattr(sqlite3, "connect", traced)
        decision_records.attach(db, directory)
        db.set_trace_callback(None)
        tables = {row[0] for row in db.execute("select name from mes.sqlite_master where type='table'")}
    return seen, tables


def test_a_new_store_is_created_in_one_transaction_and_an_existing_one_is_not_locked(tmp_path):
    first, tables = statements(tmp_path)
    creates = [index for index, text in enumerate(first) if text.startswith("create ")]
    assert len(creates) > 20
    assert first.index("begin immediate") < creates[0] and creates[-1] < first.index("commit")
    assert first.count("begin immediate") == first.count("commit") == 1
    assert {"decisions", "field_summary", "trend_facts", "outbox", "mail_outbox"} <= tables
    # Opening it again takes no write lock: readers of an existing store do not queue behind each other.
    again, same = statements(tmp_path)
    assert "begin immediate" not in again and "commit" not in again and same == tables


def test_an_interrupted_creation_leaves_no_partial_store(tmp_path, monkeypatch):
    def stop(db):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(alert_mail, "schema", stop)
    with closing(sqlite3.connect(":memory:")) as db:
        with pytest.raises(sqlite3.OperationalError):
            decision_records.attach(db, tmp_path)
        assert not db.in_transaction
    monkeypatch.undo()
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db:
        assert db.execute("select count(*) from sqlite_master").fetchone() == (0,)
    _, tables = statements(tmp_path)
    assert {"decisions", "mail_outbox"} <= tables


def test_an_older_store_gains_the_tables_a_newer_version_adds(tmp_path):
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("insert into decisions values('d1', '2026-12-01T00:00:00+00:00', '{}')")
    seen, tables = statements(tmp_path)
    assert "begin immediate" not in seen
    assert {"trend_facts", "mail_route", "field_policy"} <= tables
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db:
        assert db.execute("select id from decisions").fetchall() == [("d1",)]
