"""Independent inspections share the project's decision ledger."""
from contextlib import closing
import sqlite3

import pytest

from backend.api.v2 import decision_records


def test_record_write_reserves_shared_ledger_before_modifying_private_run(tmp_path):
    runs = tmp_path / "inspections"
    runs.mkdir()
    first, second = (runs / name for name in ("watch", "batch"))
    first.mkdir()
    second.mkdir()
    with closing(sqlite3.connect(first / "run.sqlite", timeout=0)) as watch, closing(
        sqlite3.connect(second / "run.sqlite", timeout=0)
    ) as batch:
        for db in (watch, batch):
            db.execute("create table results(id)")
            decision_records.attach(db, tmp_path)
        decision_records.begin_run_write(watch, first)
        watch.execute("insert into results values (1)")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            decision_records.begin_run_write(batch, second)
        assert not batch.in_transaction
        decision_records.save(watch, {"decisionId": "watch-1", "time": "2026-12-02"})
        watch.commit()
        decision_records.begin_run_write(batch, second)
        batch.execute("insert into results values (2)")
        decision_records.save(batch, {"decisionId": "batch-2", "time": "2026-12-02"})
        batch.commit()
        assert batch.execute("select id from mes.decisions order by id").fetchall() == [
            ("batch-2",), ("watch-1",)
        ]
