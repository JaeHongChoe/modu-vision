"""Compare the three short reads with the whole ledger, including earlier versions and a restart."""
import json
import random

import pytest

from backend.api.v2 import decision_records as ledger, field_evidence as field, field_learning, operation_trends as trends
from backend.tests.test_earlier_records_2026_12_24 import FILES, corpus
from backend.tests.test_field_evidence import config
from backend.tests.test_field_tally_2026_12_24 import assignment, decided, waiting
from backend.tests.test_v2_operation_trends import decided as reviewed, line


def put(db, item):
    db.execute("insert or replace into mes.decisions values(?,?,?)",
               (item["decisionId"], item.get("time"), json.dumps(item)))


def earlier(db):
    for name in FILES:
        for n, saved in enumerate(corpus(name)):
            put(db, dict(saved["ledger"], decisionId=f"{name}-{n}"))


def test_receipts_survive_a_return_split_and_withdrawal(tmp_path, monkeypatch):
    rng = random.Random(259)
    cfg = config(n=0)
    key = cfg["key"]
    items = []
    for n in range(1, 3101):
        item = waiting(cfg, n)
        a = assignment(cfg, rng, n, True)
        a.update(bundle=f"unit-{n}", linkedBundles=[f"unit-{n-1}"] if n % 5 == 0 else [],
                 group=None, receivedAt=n % 19 + .25)
        item["fieldAssignment"] = a
        if n % 17:
            item = decided(item, "NG" if n % 3 else "OK", item["time"])
        items.append(item)
    with ledger.connection(tmp_path) as db:
        earlier(db)
        for item in rng.sample(items, len(items)):
            put(db, item)
        field.finish(db)
        db.execute("delete from mes.field_repairs where name='unit_receipts'")
        for table in ("field_tally_rows", "field_tally_units", "field_tally_names", "field_tallies", "field_tally_cohorts"):
            db.execute(f"drop table mes.{table}")
    ledger.forget(tmp_path)
    with ledger.connection(tmp_path) as db:
        assert field._count_one(db, key, 1.25, items[4]["decisionId"]) == field._recount(db, key, 1.25)
        assert not db.execute("select 1 from mes.field_tallies").fetchone()
        db.execute("savepoint interrupted")
        field.finish(db)
        db.execute("rollback to interrupted")
        assert not db.execute("select 1 from mes.field_tallies").fetchone()
        db.execute("release interrupted")
        field.finish(db)  # the startup comparison after an upgrade
        monkeypatch.setattr(field, "_count_again", lambda *_: pytest.fail("full rebuild on a return"))
        for n, since in enumerate((None, 7.25, 18.25, 2.25, 18.26, None, 1.25)):
            item = items[4]
            item["fieldAssignment"].update(linkedBundles=[] if n % 2 else ["unit-2", "unit-4"], receivedAt=n + .25)
            put(db, item)
            field.recount_withdrawals(db, {key: dict(onlyRecord=(item["decisionId"], True), reentryAt=since)})
            assert field.read(db, key) == field._recount(db, key, since)
        put(db, dict(item, fieldAssignment=None))
        field.recount_withdrawals(db, {key: dict(onlyRecord=(item["decisionId"], False), reentryAt=2.25)})
        assert field.read(db, key) == field._recount(db, key, 2.25)


@pytest.fixture
def mixed(tmp_path, monkeypatch):
    directory = tmp_path / "v2"
    directory.mkdir()
    with ledger.connection(directory) as db:
        earlier(db)
        for i in range(3200):
            item = reviewed(line(f"d{i}", "합격", human="OK", part=f"part-{i}"))
            item.update(photoHash=f"hash-{i%1000}")
            if i % 11 == 0:
                item["overrideHistory"] = []
            if i % 7 == 0:
                item.update(source="run", runId="gone", decisionId=f"gone-{i}", rowId=i)
            if i % 13 == 0:
                item.update(trial=True)
            put(db, item)
        db.commit()
        assert trends.prepare(db, budget=120) is None
        # Simulate a ledger with the previous complete trend index and no lookups.
        db.execute("delete from mes.trend_lookup")
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    monkeypatch.setattr(trends, "FILL_CHUNK", 357)
    with ledger.connection(directory) as db:
        assert not trends._fill_lookup(db)
        assert not trends.lookup_ready(db)
    ledger.forget(directory)
    with ledger.connection(directory) as db:
        while not trends._fill_lookup(db):
            pass
        db.execute("""update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]'),
                      '$.photoHash','hash-9') where id='d3'""")
    return directory


def test_line_parts_and_page_match_unindexed_ledger(mixed, monkeypatch):
    project = dict(project_dir=mixed.parent)
    digests = {f"hash-{i}" for i in range(20)}
    fast = field_learning._sent_parts(project, digests, index=True)
    assert "part-3" in fast["hash-9"] and "part-3" not in fast["hash-3"]
    monkeypatch.setattr(trends, "lookup_ready", lambda db: False)
    assert fast == field_learning._sent_parts(project, digests, index=True)
    order = ledger.LINE_PAGE_ORDER
    query = f"""select {order},id from mes.decisions {{}} where {ledger.LINE_PAGE_CANDIDATE}
        and not {field_learning.record_recovery.UNREADABLE} and not {field_learning.history_entries.UNSUPPORTED_GOOD}
        {{}} order by {order} desc,id desc"""
    with ledger.connection(mixed) as db:
        full = list(db.execute(query.format("not indexed", "")))
        assert len(full) > 1000
        args = ()
        for offset in (0, 20, 40):
            page = query.format("", f"and ({order},id)<(?,?)" if args else "") + " limit 21"
            plan = list(db.execute("explain query plan " + page, args))
            assert "decided_line_page" in str(plan)
            rows = list(db.execute(page, args))
            assert rows == full[offset:offset+21]
            args = rows[19]


def test_pending_and_deleted_match_all_pass_bodies(mixed, monkeypatch):
    def pending(db):
        return sorted(row["id"] for row in trends._waiting_passes(db, {}, "f.q>=? and f.q<?", ("", "z")))

    with ledger.connection(mixed) as db:
        fast = pending(db)
        assert "d3" in fast and "d11" in fast and "d1" not in fast
        deleted = trends._deleted_reviews(db, {"gone"}, "", "z", "active", {})
        monkeypatch.setattr(trends, "lookup_ready", lambda db: False)
        assert pending(db) == fast
        assert trends._deleted_reviews(db, {"gone"}, "", "z", "active", {}) == deleted
