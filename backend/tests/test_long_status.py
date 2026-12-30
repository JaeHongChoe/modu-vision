"""A watch can commit just after the job was checked."""
from contextlib import closing, ExitStack
import sqlite3

from backend.api.v2 import inspection, operations_status
from backend.tests.test_long_ledger_waits import blocked


def test_status_reads_the_watch_after_a_commit(tmp_path, monkeypatch):
    path = tmp_path / "run.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table run(spec)")
        db.execute("""insert into run values('{"watch":{"expectedIntervalSeconds":60}}')""")
        db.execute("create table watch_state(paused)")
        db.execute("insert into watch_state values(0)")

    with ExitStack() as stack:
        def registered(*_):
            writer = stack.enter_context(blocked(monkeypatch, path, "select"))
            writer.execute("update watch_state set paused=1")
            return {"state": "running"}

        monkeypatch.setattr(inspection, "registered_job", registered)
        result = operations_status._watch_source({}, tmp_path, None, 30, 1)
        assert result["state"] == "paused"
