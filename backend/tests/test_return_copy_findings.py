"""A return must also reach copies left in the pass folder at an interrupted publication or withdrawal."""
from contextlib import closing
import sqlite3

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live


def test_entering_and_unsettled_findings_are_each_checked_once(tmp_path):
    path = tmp_path / "ledger"
    with closing(sqlite3.connect(":memory:")) as db, db:
        db.execute("attach database ? as mes", (str(path),))
        live.schema(db)
        db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,label,published,entering,at)
                      values('run',1,'','out','one',?,1,1,'')""", (live.REVIEW,))
        db.execute("""insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at,target)
                      values('run',1,'','one','out','pending','',?)""", (live.PASS,))
        db.executemany("""insert into mes.copy_findings(run,pid,publication,folder,name,kind,foundAt,went,settledAt)
                          values('run',?,'','out',?,?,'',?,?)""", [
            (1, 'one', live.FOUND, None, None), (2, 'two', live.FOUND, live.PASS, None),
            (3, 'three', live.FOUND, live.REVIEW, None), (4, 'four', live.FOREIGN, live.PASS, None),
            (5, 'five', live.FOUND, live.PASS, 'done')])
    assert [(row["pid"], row["sure"]) for row in undo._listed_passes(path)] == [(1, False), (2, False)]
    assert undo._kept_folders(path, "run")[2, ""] == live.REVIEW
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("delete from live_copy_returns")
        db.execute("delete from copy_findings")
    assert [row["pid"] for row in undo._listed_passes(path)] == [1]
