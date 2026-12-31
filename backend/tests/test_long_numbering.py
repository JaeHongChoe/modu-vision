"""Changes while an older ledger is being prepared must not be lost or numbered twice."""
import json
from contextlib import closing
import sqlite3

from backend.api.v2 import decision_records, drift_watch


def test_writer_during_numbering(tmp_path, monkeypatch):
    run = "a" * 32
    with decision_records.connection(tmp_path) as db:
        db.executemany("insert into mes.decisions values(?,?,?)", [
            (run + "-1", "3", json.dumps(dict(source="run"))),
            ("before", "1", json.dumps(dict(source="api", modelId="old"))),
            ("gone", "4", "{}"),
        ])
    changed = []

    def inspect(directory, identifier):
        assert identifier == run
        if not changed:
            with closing(sqlite3.connect(directory / decision_records.FILE, timeout=0)) as other, other:
                other.execute("begin immediate")
                other.execute("delete from decisions where id='gone'")
                other.execute("update decisions set body=? where id='before'", (json.dumps(dict(modelId="new")),))
                other.execute("insert into decisions values('middle','2','{}')")
            changed.append(True)
        return ""

    monkeypatch.setattr(drift_watch, "_folder", inspect)
    drift_watch.number(tmp_path)
    assert changed
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.decisions values('next','0','{}')")
        assert db.execute("select seq,id,model from mes.drift_order order by seq").fetchall() == [
            (1, "before", "new"), (2, "middle", None), (3, run + "-1", None), (4, "next", None)]
