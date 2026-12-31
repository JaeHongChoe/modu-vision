"""Stop an actual writer until SQLite reports the first collision. No sleep or load assumption."""
from contextlib import closing, contextmanager
import sqlite3
from threading import get_ident

import pytest

from backend.api.v2 import decision_records, drift_gate, drift_watch, store


@contextmanager
def blocked(monkeypatch, path, statement, *, reservation=False):
    """Open only the gap between the first busy result and the caller's next attempt."""
    connect, owner = sqlite3.connect, get_ident()
    waits = []
    with closing(connect(path)) as writer:
        writer.execute("begin immediate" if reservation else "begin exclusive")

        def opened(file, *args, **kwargs):
            # A real project path can be percent-encoded in its SQLite URI. No
            # background reader may release this thread's test writer.
            if get_ident() != owner or (str(path) not in str(file) and path.resolve().as_uri() not in str(file)
                                        and file != ":memory:"):
                return connect(file, *args, **kwargs)

            class Reader(kwargs.get("factory", sqlite3.Connection)):
                def execute(self, sql, *args):
                    try:
                        return super().execute(sql, *args)
                    except sqlite3.OperationalError as exc:
                        if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                            waits.append((sql, super().execute("pragma busy_timeout").fetchone()[0]))
                            writer.commit()
                        raise

            return connect(file, *args, **dict(kwargs, factory=Reader))

        monkeypatch.setattr(sqlite3, "connect", opened)
        yield writer
        assert len(waits) == 1 and statement in waits[0][0].lower() and waits[0][1] <= 5


@pytest.mark.parametrize("where", ["recalls", "identity", "gate"])
def test_watch_enters_the_gap_between_commits(tmp_path, monkeypatch, where):
    project = dict(project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        identity = drift_watch.ledger_state(directory, db)
    assert drift_gate.number(directory) == 1
    if where == "gate":
        with blocked(monkeypatch, directory / drift_gate.FILE, "begin immediate"):
            assert drift_gate.number(directory) == 2
    else:
        with blocked(monkeypatch, directory / decision_records.FILE, "sqlite_master"):
            if where == "identity":
                assert drift_watch.ledger_state(directory) == identity
            else:
                drift_watch.note_recalls_left(project)


def test_reservations_leave_widening_gaps_for_ordinary_writers(tmp_path, monkeypatch):
    from backend.api.v2 import record_wait

    path = tmp_path / "ledger.sqlite"
    pauses = []
    with closing(sqlite3.connect(path)) as owner, closing(sqlite3.connect(path)) as db:
        owner.execute("begin immediate")

        def gap(seconds):
            pauses.append(seconds)
            if len(pauses) == 4:
                owner.rollback()

        monkeypatch.setattr(record_wait, "sleep", gap)
        record_wait.first(db, "begin immediate")
        assert db.in_transaction
        assert pauses == [.005, .01, .02, .04]
        assert db.execute("pragma busy_timeout").fetchone()[0] == 5000
