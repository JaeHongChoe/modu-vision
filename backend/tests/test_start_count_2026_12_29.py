"""Restart proof against the full count, and decisions on both sides of a moving reader."""
from contextlib import contextmanager
import json
import shutil
import threading

import pytest

from backend.api.v2 import carried, decision_records as ledger, evidence_check as check, field_evidence as field, store
from backend.tests.test_field_evidence import config, opened
from backend.tests.test_field_tally_2026_12_24 import decided, waiting

AT = "2026-12-24T01:00:00+00:00"


def caught(cfg, n):
    return decided(waiting(cfg, n), "NG", AT)


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ledger")
    cfg = config(n=0)
    with ledger.connection(folder) as db:
        for n in range(1, 2401):
            item = caught(cfg, n)
            if n > 100:
                item = waiting(cfg, n)
                a = item["fieldAssignment"]
                a.update(stream=("audit", "held", "rejected", "unsampled")[n % 4],
                         auditDeadline=9e9 if n % 4 == 0 else None, excluded=n % 17 == 0,
                         linkedBundles=[f"unit-{n-1}"] if n % 11 == 0 else [])
                if n == 111:
                    a.update(wouldPass=True, automaticPass=True)
                    item.update(verdict="합격")
                if n % 3:
                    item = decided(item, "OK" if n % 2 else "NG", AT)
            db.execute("insert into mes.decisions values(?,?,?)",
                       (item["decisionId"], item["time"], json.dumps(item)))
        totals = field._count_again(db, cfg["key"], None)
        field._keep(db, cfg["key"], totals)
        field.persist_policy(db, cfg, totals)
    return folder


DAMAGE = {
    "lost": "update mes.decisions set body=json_remove(body,'$.fieldAssignment') where id='p-000003'",
    "unreadable": "update mes.decisions set body=json_set(body,'$.fieldAssignment',42) where id='p-000003'",
    "verdict": "update mes.decisions set body=json_set(body,'$.verdict','재검') where id='p-000111'",
    "answer": "update mes.decisions set body=json_set(body,'$.humanVerdict','OK') where id='p-000003'",
    "history": "update mes.decisions set body=json_remove(body,'$.overrideHistory') where id='p-000003'",
    "hash": "update mes.decisions set body=json_set(body,'$.photoHash','photo-1') where id='p-000003'",
    "group": "update mes.decisions set body=json_set(body,'$.fieldAssignment.group','part') where id in ('p-000003','p-000004')",
    "deleted": "delete from mes.decisions where id='p-000003'",
    "inserted": "insert into mes.decisions values(?,?,?)",
    "row": "update mes.field_tally_rows set defect=0 where id='p-000003'",
    "place": "update mes.field_tally_rows set place='later' where id='p-000003'",
    "missing-row": "delete from mes.field_tally_rows where id='p-000003'",
    "wrong-unit": "update mes.field_tally_rows set unit=2 where id='p-000003'",
    "name": "update mes.field_tally_names set unit=2 where unit=3",
    "lost-name": "delete from mes.field_tally_names where unit=3",
    "unrelated-name": "insert into mes.field_tally_names values(1,1,x'1234',3)",
    "unit": "update mes.field_tally_units set caught=0 where unit=3",
    "lost-unit": "delete from mes.field_tally_units where unit=3",
    "unit-sums": "update mes.field_tally_units set sums='{}' where unit=3",
    "sum": "update mes.field_tallies set sums=json_set(sums,'$.missed',97)",
    "summary": "update mes.field_summary set body=json_set(body,'$.caught',9000)",
}


def result(db):
    return ({key: json.loads(x) for key, x in db.execute("select key,body from mes.field_summary")},
            [json.loads(x) for x, in db.execute("select gate from mes.field_policy")],
            [{k: v for k, v in json.loads(x).items() if k != "time"} for x, in db.execute("select body from mes.field_notices")])


def join(thread):
    thread.join(30)
    assert not thread.is_alive() and not thread.failure, thread.failure


@pytest.mark.parametrize("damage", DAMAGE)
def test_proof_gives_the_full_count(original, tmp_path, monkeypatch, damage):
    cfg = config(n=0)
    key = cfg["key"]
    shutil.copyfile(original / ledger.FILE, tmp_path / ledger.FILE)
    with ledger.connection(tmp_path) as db:
        item = caught(cfg, 2500)
        db.execute(DAMAGE[damage], (item["decisionId"], item["time"], json.dumps(item)) if damage == "inserted" else ())
        db.commit()
        # The preceding finish, in a savepoint on the identical damaged ledger.
        db.execute("savepoint reference")
        before = {key: field.read(db, key)}
        changed = set()
        field._save_count(db, key, field._count_again(db, key, None), changed)
        field._tell(db, before, changed, {})
        expected = result(db)
        db.execute("rollback to reference")
        db.execute("release reference")
        monkeypatch.setattr(check, "INLINE", 5)
        monkeypatch.setattr(field, "_count_again", lambda *_: pytest.fail("read the rule again"))
        rules = field.finish(db)
        assert rules
    join(check.start(tmp_path, rules, None))
    with ledger.connection(tmp_path) as db:
        assert result(db) == expected
        assert not any(bad for _, bad in check._rows(db, rules, ""))
        assert not any(check._unit(db, unit) for unit in check._unit_ids(db, 0))
        totals = check._empty(rules)
        check._sum(db, totals, 0, 0, final=True)
        assert not check._summary(db, rules, totals, repair=False)


@contextmanager
def pause(monkeypatch, phase="_slice"):
    original = getattr(check, phase)
    reached, resume = threading.Event(), threading.Event()

    visited = threading.Event()
    rest = check.Proof.rest

    def visited_slice(*args, **kw):
        out = original(*args, **kw)
        visited.set()
        return out

    def after_commit(self, start):
        if visited.is_set() and not reached.is_set():
            reached.set()
            assert resume.wait(30)
        return rest(self, start)

    with monkeypatch.context() as patch:
        patch.setattr(check, phase, visited_slice)
        patch.setattr(check.Proof, "rest", after_commit)
        patch.setattr(check, "INLINE", 1)
        patch.setattr(check, "SLICE", 0 if phase == "_sum" else .0005)
        try:
            yield reached
        finally:
            resume.set()


def prepare(path):
    path.mkdir(parents=True)
    with ledger.connection(path) as db:
        cfg = dict(opened(db), percent=0)
        for number in (1, 2):
            item = waiting(cfg, number)
            item["fieldAssignment"].update(stream="audit", auditDeadline=9e9, wouldPass=True, automaticPass=True)
            ledger.save(db, item)
        db.execute("delete from mes.field_notices")
        return cfg


def launch(folder, stop=None):
    with ledger.connection(folder) as db:
        rules = field.finish(db)
    assert rules
    return check.start(folder, rules, stop)


def test_only_new_passes_wait_and_a_real_closure_is_told(tmp_path, monkeypatch):
    folder = tmp_path / "v2"
    cfg = prepare(folder)
    project = dict(project_dir=str(tmp_path))
    with pause(monkeypatch) as reached:
        worker = launch(folder)
        assert reached.wait(10)
        with ledger.connection(folder) as db:
            assert not field.permission(cfg, field.read(db, cfg["key"]))["reviewAllNormal"]
            assert not json.loads(db.execute("select gate from mes.field_policy").fetchone()[0])["reviewAllNormal"]
            assert not db.execute("select 1 from mes.field_notices").fetchone()
            for a in (field.assign(db, cfg, "first", "x", None, None, False, True),
                      field.undrawn(project, cfg, {}, True)):
                assert field.route("OK", a) == dict(verdict="REVIEW", heldModelGood=True, reason="evidence_check_running")
            reject = field.assign(db, cfg, "ng", "y", None, None, False, False, rejected=True)
            assert (field.route("NG", reject) or {}).get("verdict", "NG") == "NG"
            row = json.loads(db.execute("select body from mes.decisions where id='p-000001'").fetchone()[0])
            ledger.save(db, decided(row, "NG", AT))
            assert field.permission(cfg, field.read(db, cfg["key"]))["reviewAllNormal"]
    join(worker)
    with ledger.connection(folder) as db:
        assert [x["type"] for x in result(db)[2]] == ["field_pass_miss"]
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


@pytest.mark.parametrize("phase", ["_slice", "_sum"])
def test_a_decision_on_either_side_is_counted_once(tmp_path, monkeypatch, phase):
    folder = tmp_path / "v2"
    cfg = prepare(folder)
    with pause(monkeypatch, phase) as reached:
        worker = launch(folder)
        assert reached.wait(10)
        with ledger.connection(folder) as db:
            for direction in ("asc", "desc"):
                item = json.loads(db.execute(f"select body from mes.decisions order by id {direction} limit 1").fetchone()[0])
                ledger.save(db, decided(item, "OK", AT))
    join(worker)
    with ledger.connection(folder) as db:
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)
        assert not check.running(db)


def test_two_projects_stop_exchange_and_start_again(tmp_path, monkeypatch):
    first, other = tmp_path / "one", tmp_path / "two"
    prepare(first)
    prepare(other)
    stop = threading.Event()
    with pause(monkeypatch) as reached:
        old = launch(first, stop.is_set)
        assert reached.wait(10)
        second = launch(other)
        join(second)
        with ledger.connection(other) as db:
            assert not check.running(db)
        stop.set()
    join(old)
    with pause(monkeypatch) as reached:
        current = launch(first)
        assert reached.wait(10)
        carried.ask_again(first, "one-inspection")
        assert check.proof_thread(first) is current
        carried.ledger_exchanged(first)
        assert current.cancel.is_set()
        replacement = launch(first)
    join(current)
    join(replacement)
    assert not check.proof_thread(first)


def test_only_the_start_writes_are_counted_inline(original, tmp_path, monkeypatch):
    shutil.copyfile(original / ledger.FILE, tmp_path / ledger.FILE)
    with ledger.connection(tmp_path) as db:
        cfg = config(n=0)
        monkeypatch.setattr(field, "_count_again", lambda *_: pytest.fail("whole count"))
        monkeypatch.setattr(check, "_slice", lambda *_: pytest.fail("proof before ready"))
        monkeypatch.setattr(check, "INLINE", 2400)
        with field.together():
            ledger.save(db, caught(cfg, 2401))
        assert field.finish(db)
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)
        assert not db.execute("select 1 from mes.field_behind").fetchone()


def test_service_announces_the_check_before_ensure(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path), id="p")
    store.v2_dir(project).mkdir()
    started, done = threading.Event(), threading.Event()

    def hold(*args, **kwargs):
        started.set()
        assert done.wait(10)

    monkeypatch.setattr(carried, "ensure", hold)
    worker = carried.start_check(project, wait=0)
    try:
        assert started.wait(10)
        assert carried.checking(project) == dict(done=0, total=0)
        assert not carried.compare(project, line=True)
    finally:
        done.set()
        join(worker)


def test_exact_record_boundary_and_an_earlier_ledger(original, tmp_path, monkeypatch):
    from backend.tests.test_scale_requests_2026_12_29 import earlier, put

    cfg = config(n=0)
    shutil.copyfile(original / ledger.FILE, tmp_path / ledger.FILE)
    with ledger.connection(tmp_path) as db:
        for n in range(2401, 5001):
            put(db, caught(cfg, n))
        assert not check.large(db)
        put(db, caught(cfg, 5001))
        assert check.large(db)
        earlier(db)
        db.execute("drop table mes.field_tallies")
        db.execute("delete from mes.field_repairs where name='unit_receipts'")
    ledger.forget(tmp_path)
    with ledger.connection(tmp_path) as db:
        expected = {key: field._recount(db, key, field._since(db, key)) for key in check.keys(db)}
        monkeypatch.setattr(field, "summarize", lambda *_: pytest.fail("read an entire large rule"))
        assert not field.finish(db)
        assert db.execute("select 1 from mes.field_repairs where name='unit_receipts'").fetchone()
        assert result(db)[0] == expected


def test_the_file_changes_between_two_slices(tmp_path, monkeypatch):
    folder, spare = tmp_path / "v2", tmp_path / "replacement"
    cfg = prepare(folder)
    prepare(spare)
    with ledger.connection(spare) as db:
        db.execute("update mes.field_summary set body=json_set(body,'$.caught',777)")
    with pause(monkeypatch) as reached:
        old = launch(folder)
        assert reached.wait(10)
        (spare / ledger.FILE).replace(folder / ledger.FILE)
    join(old)
    assert old.cancel.is_set()
    with ledger.connection(folder) as db:
        assert field.read(db, cfg["key"])["caught"] == 777
    monkeypatch.setattr(check, "INLINE", 1)
    join(launch(folder))
    with ledger.connection(folder) as db:
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


def test_request_waits_are_bounded_from_the_same_start(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path), id="p")
    folder = store.v2_dir(project)
    waits = []

    class Worker:
        def join(self, seconds):
            waits.append(seconds)

    monkeypatch.setitem(carried._comparing, str(folder), (Worker(), 10 + carried.START_WAIT_SECONDS))
    monkeypatch.setattr(carried.time, "monotonic", lambda: 10.125)
    assert carried.compare(project, line=True)
    assert carried.compare(project)
    assert waits == [.375, 1.375]
