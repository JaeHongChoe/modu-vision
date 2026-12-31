"""Compare the three short reads with the whole ledger, including earlier versions and a restart."""
import json
import random

import pytest

from backend import release_gate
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
    with ledger.connection(mixed) as db:
        fast = pending_ids(db)
        assert "d3" in fast and "d11" in fast and ("d1" not in fast) is release_gate.line()   # no line pass is one while it is closed
        deleted = trends._deleted_reviews(db, {"gone"}, "", "z", "active", {})
        monkeypatch.setattr(trends, "lookup_ready", lambda db: False)
        assert pending_ids(db) == fast
        assert trends._deleted_reviews(db, {"gone"}, "", "z", "active", {}) == deleted


def test_progress_after_return_before_any_new_decision(tmp_path, monkeypatch):
    from backend.api.v2 import field_tally, pass_progress

    cfg = config()
    key = cfg["key"]
    with ledger.connection(tmp_path) as db:
        for n in (1, 3, 7):
            item = waiting(cfg, n)
            item["fieldAssignment"].update(assignedAt=n, receivedAt=n)
            ledger.save(db, decided(item, "NG", item["time"]))
        changes = db.total_changes
        full = pass_progress._confirmed_from_records
        monkeypatch.setattr(pass_progress, "_confirmed_from_records", lambda *_: pytest.fail("full progress read"))
        for received, count in ((.5, 3), (2, 2), (3, 2), (8, 0), (0, 3)):
            expected = full(db, key, received, received)
            assert expected == (count, 1)
            assert field_tally.confirmed_parts(db, key, received, received) == expected
            assert pass_progress.confirmed_parts(db, key, received, received) == expected
        assert db.total_changes == changes


def earlier_line_answers():
    from hashlib import sha256

    answers = [(name, i, ledger.pass_held(row["ledger"], {}))
               for name in FILES for i, row in enumerate(corpus(name)) if row["ledger"].get("source") == "api"]
    return sha256(json.dumps(answers).encode()).hexdigest()


def test_line_pass_rules_match_lookup_revision():
    # Revision 4 (R267, a word of nobody behind an earlier undo): no record of the corpus has one, so its answers are the same.
    # Revision 5 asks more people about such a pass (``waiting_records.line_asked``); what the pass itself is did not change.
    # Revision 6 (R280, the model's own passes stand in trend_waiting): the rules of a line pass did not change.
    kept = dict.fromkeys((2, 3, 4, 5, 6), "4d1a08b22c587039cd9c5bd58233c2c2a34adea0e097ae332c512983907cb767")
    # Revision 7: no line pass is one while the release answers no line.
    kept[7] = "6ec80e702cf7ce262c13880263b1927cfa02f2a100daddd1c0aea505806a1da3"
    kept[8] = kept[7]   # R695, what the review list shows of an inspected photo: the rules of a line pass did not change
    kept[9] = kept[8]   # Stored spellings and inspection settings changed the lookup, not the line pass rules.
    kept[10] = kept[9]   # Which rows are no record: the rules of a line pass did not change.
    assert earlier_line_answers() == kept.get(trends.LOOKUP_REVISION), (
        "If line pass answers changed, raise operation_trends.LOOKUP_REVISION and record the new digest here.")


def pending_ids(db):
    return sorted(row["id"] for row in trends._waiting_passes(db, {}, "f.q>=? and f.q<?", ("", "z")))


@pytest.mark.usefixtures("opened_release")
def test_revised_lookup_reads_all_until_background_fill_finishes(mixed, monkeypatch):
    with ledger.connection(mixed) as db:
        assert "d1" not in pending_ids(db)
    previous = ledger.pass_held
    monkeypatch.setattr(ledger, "pass_held", lambda item, state: ["held"] if item["decisionId"] == "d1"
                        else previous(item, state))
    monkeypatch.setattr(trends, "LOOKUP_REVISION", trends.LOOKUP_REVISION + 1)
    ledger.forget(mixed)
    with ledger.connection(mixed) as db:
        assert not trends.lookup_ready(db)
        expected = pending_ids(db)
        assert "d1" in expected
        assert not trends._fill_lookup(db)
        assert not trends.lookup_ready(db)
        assert pending_ids(db) == expected
    ledger.forget(mixed)
    with ledger.connection(mixed) as db:
        while not trends._fill_lookup(db):
            pass
        assert trends.lookup_ready(db)
        assert pending_ids(db) == expected
        assert db.execute("select id from mes.trend_lookup_fill").fetchall() == [(trends.LOOKUP_REVISION,)]


def test_startup_repairs_only_one_chunk_of_changed_bodies_at_a_time(mixed, monkeypatch):
    from threading import Event

    folder = mixed.parent
    project = dict(project_dir=folder)
    (folder / "project.json").write_text(json.dumps(dict(id=folder.name, task="classification")), encoding="utf-8")
    (mixed / "state.json").write_text("{}", encoding="utf-8")
    changed = [f"d{i}" for i in range(4, 600) if i % 7 and i % 11 and i % 13][:400]
    with ledger.connection(mixed) as db:
        db.executemany("""update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]'),
                          '$.photoHash','changed') where id=?""", [(identifier,) for identifier in changed])

    def answers():
        with ledger.connection(mixed) as db:
            ids = pending_ids(db)
        return ids, field_learning._sent_parts(project, {"changed"}, index=True)

    def dirty():
        with ledger.connection(mixed) as db:
            return [row[0] for row in db.execute("select id from mes.trend_lookup where dirty=1 order by id")]

    with monkeypatch.context() as patch:
        patch.setattr(trends, "lookup_ready", lambda db: False)
        expected = answers()
    assert set(changed) <= set(expected[0]) and len(expected[1]["changed"]) == 400
    assert answers() == expected
    ledger.forget(mixed)
    monkeypatch.setattr(trends, "FILL_CHUNK", 97)
    remaining = dirty()
    assert set(remaining) == {*changed, "d3"}
    finished, stop = {}, Event()
    while remaining:
        trends._fill_step(folder, stop, finished)
        remaining = remaining[trends.FILL_CHUNK:]
        assert dirty() == remaining
        assert (folder in finished) == (not remaining)
        assert answers() == expected


def test_reviewed_photo_pages_match_full_sort(tmp_path, monkeypatch):
    from types import SimpleNamespace

    old = f"""select id from mes.decisions not indexed where not {ledger.record_recovery.UNREADABLE}
        and json_extract(body,'$.source') in ('run','watch')
        and json_extract(body,'$.verdict') not in ('재검','REVIEW')
        and json_extract(body,'$.decisionSourceRun') is null
        and json_extract(body,'$.carriedDecision') is null
        and json_extract(body,'$.overrideHistory[#-1].event') is not 'undo'
        and nullif(json_extract(body,'$.overrideHistory[#-1].decision'),'') is not null
        order by coalesce(json_extract(body,'$.overrideHistory[#-1].at'),at) desc,id desc"""
    with ledger.connection(tmp_path) as db:
        db.execute("drop index mes.reviewed_photo_page")
        earlier(db)
        for i in range(4100):
            item = reviewed(line(f"pick-{i}", "합격", human="OK", when=f"2026-01-01T00:00:{i%10:02}+00:00"))
            item["source"] = ("api", "run", "watch")[i % 3]
            if i % 5 == 0:
                item["overrideHistory"] = []
            elif i % 7 == 0:
                item["overrideHistory"][0]["event"] = "undo"
            elif i % 11 == 0:
                item.update(carriedDecision={})
            elif i % 13 == 0:
                item.update(decisionSourceRun="before")
            elif i % 17 == 0:
                item.update(verdict="재검")
            elif i % 19 == 0:
                item["overrideHistory"][0]["decision"] = ""
            elif i % 23 == 0:
                item["overrideHistory"][0].pop("at")
            else:
                item["overrideHistory"][0]["at"] = "2026-01-02T00:00:00+00:00"
            put(db, item)
        expected = [did for did, in db.execute(old)]
        assert len(expected) > 1000
    ledger.forget(tmp_path)
    with ledger.connection(tmp_path) as db:
        # Test the actual DDL in isolation: unrelated legacy indexes cannot accept broken JSON.
        ddl, = db.execute("select sql from mes.sqlite_master where name='reviewed_photo_page'").fetchone()
        db.execute("create table main.decisions(id text primary key, at text, body text)")
        db.execute("insert into main.decisions values('broken','0','{')")
        db.execute(ddl)
        db.execute("insert into main.decisions values('also-broken','0','{')")
        monkeypatch.setattr(ledger.routes, "_project", lambda _: {})
        monkeypatch.setattr(ledger, "decision_answer", lambda req, project, read, *a, **kw: read(db))
        req = SimpleNamespace(state=SimpleNamespace())
        seen, sql = [], []
        db.create_function("is_text", 1, lambda raw: seen.append(1) or 1)
        after = ""
        for start in range(0, len(expected), 37):
            db.set_trace_callback(sql.append)
            rows = ledger.decisions("p", req, start=None, end=None, after=after, reviewedOnly=True, limit=37)
            db.set_trace_callback(None)
            plan = str(list(db.execute("explain query plan " + sql[-1])))
            assert "reviewed_photo_page" in plan and "TEMP B-TREE" not in plan
            ids = [row["decisionId"] for row, _ in rows]
            assert ids == expected[start:start + 38]
            after = ids[:37][-1]
        assert len(seen) == len(expected) + (len(expected) - 1) // 37


def test_sheet_limit_matches_fixed_at_and_full_read(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from backend.api.v2 import evaluation_sheets as sheets

    project = dict(project_dir=tmp_path, task="classification", id="p")
    directory = tmp_path / "v2"
    directory.mkdir()
    base = datetime(2051, 2, 1, tzinfo=timezone.utc)
    now = base + timedelta(hours=47)
    policy = dict(reviewThreshold=.8)
    criterion = sheets.criterion_of(policy)
    state = dict(normalRevision=2, designationHistory=[dict(modelId="active", at=base.isoformat())])
    with ledger.connection(directory) as db:
        earlier(db)
        for i in range(5000):
            at = base + timedelta(minutes=i // 4 * 4)
            item = line(f"photo-{i}", "재검", when=at.isoformat(), trial=i % 17 == 0,
                        model="other" if i % 29 == 0 else "unknown" if i % 31 == 0 else "active")
            item.update(policy=policy, normalRevision=2)
            if i % 7 == 0:
                item["receivedAt"] = (at - timedelta(hours=5)).timestamp()
            if i % 19 == 0:
                item.update(verdict="건너뜀", source="watch", reasons=["duplicate_content"])
            if i % 23 == 0:
                item["time"] = at.astimezone(timezone(timedelta(hours=9))).isoformat()
            if i == 1200:
                item.update(policy=dict(reviewThreshold=.7), trial=True)
            if i == 2300:
                item.update(normalRevision=1, verdict="건너뜀", source="watch")
            if i == 4900:
                item.update(photoHash=[])  # not readable as a record
            put(db, item)
        db.commit()
        while not trends._fill_lookup(db):
            pass
        rows = sheets.read_records(db, project, state, "active", [], [], criterion)
        fixed, why, _ = sheets.fixed_at(state, "active", criterion, rows, now)
        assert why == "normal_label"
        for day in (None, now.date()):
            start, end, _ = sheets._bounds(day, day, fixed, now)
            chosen = [r for r in rows if r["arrived"] > fixed and start <= r["arrived"]
                      and (not day or r["arrived"] < end) and not r["trial"] and r["verdict"] != "건너뜀"]
            assert len(chosen) > 100
            for delta in (-1, 0, 1):
                monkeypatch.setattr(sheets, "MAX_RECORDS", len(chosen) + delta)
                assert sheets._too_many(db, state, "active", criterion, day, day, now) == (delta < 0)
        original = sheets._choices
        visited = []

        def counted(*args):
            for row in original(*args):
                visited.append(row)
                yield row

        monkeypatch.setattr(sheets, "_choices", counted)
        monkeypatch.setattr(sheets, "MAX_RECORDS", 20)
        monkeypatch.setattr(sheets, "current_basis", lambda *_: ("active", criterion))
        monkeypatch.setattr(field, "excluded_inputs", lambda *_: (set(), set(), True))
        monkeypatch.setattr(sheets, "read_records", lambda *_: pytest.fail("read whole ledger"))
        with pytest.raises(sheets.ApiV2Error) as refused:
            sheets.figures(project, state, now=now)
        assert refused.value.code == "evaluation_sheet_too_large"
        assert 21 <= len(visited) < 50
        changed = dict(line("changed", "재검", when=(now + timedelta(days=5)).isoformat()),
                       policy=dict(reviewThreshold=.3), trial=True)
        put(db, changed)
        db.commit()
        assert not sheets._too_many(db, state, "active", criterion, None, None, now)
        assert trends._fill_lookup(db)
        assert not sheets._too_many(db, state, "active", criterion, None, None, now)


def test_part_pages_match_prefix_index_and_border(mixed, monkeypatch):
    from types import SimpleNamespace

    project = dict(project_dir=mixed.parent)
    monkeypatch.setattr(trends.routes, "_project", lambda _: project)
    monkeypatch.setattr(trends.store, "metadata", lambda _: ({}, None))
    monkeypatch.setattr(trends, "PART_WINDOW", 150)
    monkeypatch.setattr(trends, "HELD_WINDOW", 150)
    request = SimpleNamespace(state=SimpleNamespace())
    sql = []
    with ledger.connection(mixed) as db:
        comparisons = []

        def by_part(a, b):
            comparisons.append(a)
            return (a.lower() > b.lower()) - (a.lower() < b.lower())

        db.create_collation("nocase", by_part)

        def answer(request, project, read, *args):
            db.set_trace_callback(sql.append)
            try:
                return [item["decisionId"] for item, _ in read(db)]
            finally:
                db.set_trace_callback(None)
                db.rollback()

        monkeypatch.setattr(ledger, "decision_answer", answer)
        for prefix, options in (("part-", {}), ("part-1", {}), ("part-3199", {}),
                                ("part-", dict(modelId="active", verdict="합격")),
                                ("part-", dict(held=True)), ("part-", dict(defectType="")),
                                ("PART-", dict(start="2000-01-01T00:00:00Z", end="2099-01-01T00:00:00Z"))):
            after = ""
            while True:
                args = dict(q=prefix, field="part", after=after, limit=67, held=False, modelId=None,
                            change=None, defectType=None) | options
                with monkeypatch.context() as slow:
                    slow.setattr(trends, "_part_page", lambda *_: None)
                    expected = trends.search_decisions("p", request, **args)
                sql.clear()
                comparisons.clear()
                found = trends.search_decisions("p", request, **args)
                assert found == expected
                if not after and not options:
                    statements = [q for q in sql if q.startswith("select d.body")]
                    plans = [str(list(db.execute("explain query plan " + q))) for q in statements]
                    if prefix == "part-":
                        assert 68 <= len(comparisons) < 400
                        assert len(plans) == 1 and "trend_facts_at" in plans[0] and "TEMP B-TREE" not in plans[0]
                        assert "limit 1 offset 149" in " ".join(sql)
                    if prefix == "part-1":
                        assert len(plans) == 2 and "trend_facts_part" in plans[-1]
                    if prefix == "part-3199":
                        assert len(plans) == 1 and "trend_facts_part" in plans[0]
                if len(found) <= 67:
                    break
                after = found[66]


def test_sweep_reads_real_audit_default(monkeypatch):
    from backend.api.v2 import field_settings
    from backend.tests import bench_scale_2026_12_28 as bench

    expected = field_settings.snapshot({})
    monkeypatch.setattr(bench, "line_fixture", lambda mp, ready: mp.setattr(field, "DEFAULT_AUDIT_PERCENT", 0))
    bench.sweep_fixture(monkeypatch)
    assert field_settings.snapshot({}) == expected
