"""A lookup before publication can wait for the inspection. Publication itself cannot."""
from contextlib import closing
import sqlite3

from backend.api.v2 import live_copies
from backend.tests.test_long_ledger_waits import blocked


def test_move_waits_for_snapshot_digest(tmp_path, monkeypatch):
    path = tmp_path / "run.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table snapshots(pid,digest)")
        db.execute("insert into snapshots values(1,'from-snapshot')")
    (tmp_path / "1").write_bytes(b"original")

    def compare(*_):
        with blocked(monkeypatch, path, "table_info"):
            assert "from-snapshot" in live_copies._digests(tmp_path, 1)
        return live_copies.FOUND, None, live_copies.REVIEW

    monkeypatch.setattr(live_copies, "_move", compare)
    assert live_copies._bounded({}, {"folder": "out"}, False)[0] == live_copies.FOUND
