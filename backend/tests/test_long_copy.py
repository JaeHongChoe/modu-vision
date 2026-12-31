"""A lookup before publication can wait for the inspection. Publication itself cannot."""
from contextlib import closing
import hashlib
import sqlite3

from backend.api.v2 import inspection, live_copies
from backend.tests.test_copy_folders_follow_2026_12_23 import floor, team, stored_evaluation_pass  # noqa: F401
from backend.tests.test_long_ledger_waits import blocked


def test_move_waits_for_snapshot_digest(tmp_path, monkeypatch):
    path = tmp_path / "run.sqlite"
    judged = hashlib.sha256(b"from-snapshot").hexdigest()   # not the digest of the file below
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table snapshots(pid,digest)")
        db.execute("insert into snapshots values(1,?)", (judged,))
    (tmp_path / "1").write_bytes(b"original")

    def compare(*_):
        with blocked(monkeypatch, path, "table_info"):
            assert judged in live_copies._digests(tmp_path, 1)
        return live_copies.FOUND, None, live_copies.REVIEW

    monkeypatch.setattr(live_copies, "_move", compare)
    assert live_copies._bounded({}, {"folder": "out"}, False)[0] == live_copies.FOUND


def test_the_final_digest_after_rename_still_waits(floor, monkeypatch):  # noqa: F811
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, live_copies.PASS)
    path = inspection.home(floor.project) / part.id / "run.sqlite"
    compared = []
    replaced = live_copies._replaced

    def after_rename(project, row, fd, folder, name, names, **kwargs):
        if row["run"] == part.id and live_copies.PASS in names and folder == live_copies.REVIEW:
            with monkeypatch.context() as patch, blocked(patch, path, "table_info"):
                answer = replaced(project, row, fd, folder, name, names, **kwargs)
            compared.append(answer)
            return answer
        return replaced(project, row, fd, folder, name, names, **kwargs)

    monkeypatch.setattr(live_copies, "_replaced", after_rename)
    floor.say(part, None)
    floor.check(part, live_copies.REVIEW)
    assert compared == [False]
