"""Restart proof against the full count, and decisions on both sides of a moving reader."""
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import threading

import pytest

from backend.api.v2 import carried, decision_records as ledger, evidence_check as check, field_evidence as field, field_tally, store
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


@pytest.mark.usefixtures("opened_release")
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
                      field.undrawn(project, cfg, {}, True, stream="run")):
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


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.usefixtures("opened_release")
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
        # This catch falls after the oldest unanswered sample. It does not
        # raise the displayed count yet, but its member has to be there.
        assert db.execute("select defect from mes.field_tally_rows where id='p-002401'").fetchone() == (1,)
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


@pytest.mark.usefixtures("opened_release")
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

    # The product's own value: the suite waits longer (conftest).
    assert "\nSTART_WAIT_SECONDS = 1.5\n" in Path(carried.__file__).read_text(encoding="utf-8")
    monkeypatch.setattr(carried, "START_WAIT_SECONDS", 1.5)
    monkeypatch.setitem(carried._comparing, str(folder), (Worker(), 10 + carried.START_WAIT_SECONDS))
    monkeypatch.setattr(carried.time, "monotonic", lambda: 10.125)
    assert carried.compare(project, line=True)
    assert carried.compare(project)
    assert waits == [.375, 1.375]
    from backend.api.v2.errors import ApiV2Error

    folder.mkdir()
    monkeypatch.setitem(carried._checking, str(folder), dict(done=0, total=0))
    with pytest.raises(ApiV2Error) as response:
        carried.require_ready(project, line=True)
    assert response.value.status == 503
    assert carried.checking(project) == dict(done=0, total=0)


def test_set_aside_removes_the_old_membership_before_ready(tmp_path, monkeypatch):
    from backend.api.v2 import record_recovery

    cfg = config(n=0)
    identifier = "a" * 32 + "-1"
    with ledger.connection(tmp_path) as db:
        for n in (1, 2, 3):
            row = caught(cfg, n)
            if n == 1:
                row.update(decisionId=identifier)
            ledger.save(db, row)
        db.execute("update mes.decisions set body='{}' where id=?", (identifier,))
    assert record_recovery.set_aside(tmp_path, ledger.FILE, tmp_path, "p") == 1
    ledger.forget(tmp_path)
    monkeypatch.setattr(check, "INLINE", 1)
    with ledger.connection(tmp_path) as db:
        field.recovered(db)
        assert db.execute("select key,id from mes.field_behind").fetchall() == [(cfg["key"], identifier)]
        assert field.finish(db)
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


@pytest.mark.usefixtures("opened_release")
def test_inline_reads_no_unassigned_history(tmp_path):
    from backend.api.v2 import history_entries

    folder = tmp_path / "v2"
    prepare(folder)
    with ledger.connection(folder) as db:
        db.execute("""insert into mes.decisions values('unrelated', ?, ?)""",
                   (AT, json.dumps(dict(decisionId="unrelated", humanVerdict="OK", source="run"))))
        called = []
        db.create_function(history_entries.UNSUPPORTED, 1, lambda raw: called.append(raw) or 0)
        assert not field.finish(db)
        assert all(json.loads(raw)["decisionId"] != "unrelated" for raw in called)


def test_inspection_gaps_use_the_partial_index(tmp_path):
    with ledger.connection(tmp_path) as db:
        statements = []
        db.set_trace_callback(statements.append)
        carried.index_gaps(db)
        db.set_trace_callback(None)
        query = next(sql for sql in statements if "from mes.decisions d where" in sql)
        assert any("decisions_inspected_words" in row[-1] for row in db.execute("explain query plan " + query))


@pytest.mark.usefixtures("opened_release")
def test_a_writer_already_open_when_the_sum_begins(tmp_path, monkeypatch):
    folder = tmp_path / "v2"
    cfg = prepare(folder)
    monkeypatch.setattr(check, "INLINE", 1)
    monkeypatch.setattr(check, "SLICE", 0)
    at_boundary, writer_open, may_commit, committed = (threading.Event() for _ in range(4))
    original, total = check._slice, check._sum
    state = {}

    def observe(db, rules, units, pos, **kwargs):
        out = original(db, rules, units, pos, **kwargs)
        if units and out[0] is None:
            state["end"] = True
        return out

    def prefix(*args, **kw):
        out = total(*args, **kw)
        state["read"] = True
        return out

    def rest(self, start):
        if state.pop("end", False):
            at_boundary.set()
            assert writer_open.wait(15)
        if state.pop("read", False):  # without the lock, the prefix now contains the old first unit
            may_commit.set()
            assert committed.wait(15)

    def retry(self, delay):
        may_commit.set()  # the writer has the lock, so no part of the sum could have run
        assert committed.wait(15)

    monkeypatch.setattr(check, "_slice", observe)
    monkeypatch.setattr(check, "_sum", prefix)
    monkeypatch.setattr(check.Proof, "rest", rest)
    monkeypatch.setattr(check.Proof, "pause", retry, raising=False)
    worker = launch(folder)
    try:
        assert at_boundary.wait(15)
        with ledger.connection(folder) as db:
            db.execute("begin immediate")
            item = json.loads(db.execute("""select d.body from mes.field_tally_rows r
                join mes.decisions d on r.id=d.id order by r.unit limit 1""").fetchone()[0])
            assert item["humanVerdict"] == "NG"
            item["fieldAssignment"].update(stream="audit", auditDeadline=9e9, wouldPass=True, automaticPass=True)
            ledger.save(db, item)
            assert field.read(db, cfg["key"])["missed"] == 1
            writer_open.set()
            assert may_commit.wait(15)
    finally:
        writer_open.set()
        committed.set()
    join(worker)
    with ledger.connection(folder) as db:
        value = field.read(db, cfg["key"])
        assert value["missed"] == 1
        assert value == field._recount(db, cfg["key"], None)
        assert field.permission(cfg, value)["reviewAllNormal"]


def still_open(project, cfg):
    assert carried.ready(project)
    with ledger.connection(store.v2_dir(project)) as db:
        held = field.assign(db, cfg, "first", "x", None, None, False, True)
        assert field.route("OK", held)["reason"] == "evidence_check_running"
        reject = field.assign(db, cfg, "ng", "y", None, None, False, False, rejected=True)
        assert (field.route("NG", reject) or {}).get("verdict", "NG") == "NG"
        db.rollback()


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("phase", ["records", "units", "sum"])
def test_busy_slice_retries_only_that_slice(tmp_path, monkeypatch, phase, caplog):
    project = dict(project_dir=str(tmp_path), id="p")
    folder = store.v2_dir(project)
    cfg = prepare(folder)
    monkeypatch.setattr(carried, "_built", {str(folder)})
    monkeypatch.setattr(check, "INLINE", 1)
    monkeypatch.setattr(check, "SLICE", 0)
    between, locked, busy, resume = (threading.Event() for _ in range(4))
    seen = []
    original, total = check._slice, check._sum

    def read(db, rules, units, pos):
        seen.append(("units" if units else "records", pos))
        return original(db, rules, units, pos)

    def add(db, values, last, mark, **kwargs):
        seen.append(("sum", last))
        return total(db, values, last, mark, **kwargs)

    def rest(self, start):
        if seen and seen[-1][0] == phase and not between.is_set():
            between.set()
            assert locked.wait(15)

    def retry(self, delay):
        busy.set()
        assert resume.wait(15)

    ask = carried.ask_again

    def requested(*args, **kw):
        ask(*args, **kw)
        busy.set()   # a full restart would make the assertion on carried.ready fail

    monkeypatch.setattr(carried, "ask_again", requested)
    monkeypatch.setattr(check, "_slice", read)
    monkeypatch.setattr(check, "_sum", add)
    monkeypatch.setattr(check.Proof, "rest", rest)
    monkeypatch.setattr(check.Proof, "pause", retry, raising=False)
    worker = launch(folder)
    try:
        assert between.wait(15)
        still_open(project, cfg)
        with ledger.connection(folder) as db:
            db.execute("begin exclusive")
            locked.set()
            assert busy.wait(15)  # a real SQLite busy timeout
            assert carried.ready(project)
        still_open(project, cfg)
    finally:
        locked.set()
        resume.set()
    join(worker)
    assert not check.proof_thread(folder)
    assert seen.count(("records", "")) == 1
    assert not [entry for entry in caplog.records if entry.levelname == "ERROR"]
    with ledger.connection(folder) as db:
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


@pytest.mark.usefixtures("opened_release")
def test_proof_errors_retry_without_closing_the_project(tmp_path, monkeypatch, caplog):
    project = dict(project_dir=str(tmp_path), id="p")
    folder = store.v2_dir(project)
    cfg = prepare(folder)
    monkeypatch.setattr(carried, "_built", {str(folder)})
    monkeypatch.setattr(check, "INLINE", 1)
    original = check._slice
    delays = []

    def fail_twice(*args, **kw):
        if len(delays) < 2:
            raise ValueError("comparison interrupted")
        return original(*args, **kw)

    def retry(self, delay):
        delays.append(delay)
        if len(delays) > 2:
            self.cancel.set()
        still_open(project, cfg)

    monkeypatch.setattr(check, "_slice", fail_twice)
    monkeypatch.setattr(check.Proof, "pause", retry, raising=False)
    worker = launch(folder)
    join(worker)
    assert delays == [60, 120]
    assert len([entry for entry in caplog.records if entry.levelname == "ERROR"]) == 2
    assert carried.ready(project)
    with ledger.connection(folder) as db:
        assert not check.running(db)
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("number", [2**80, 2**80+1, 10**400, -(10**400)], ids=["wide", "plus-one", "huge", "negative"])
def test_large_audit_times_survive_start_and_proof(tmp_path, monkeypatch, number):
    folder = tmp_path / "v2"
    cfg = prepare(folder)
    with ledger.connection(folder) as db:
        item = waiting(cfg, 3)
        item["fieldAssignment"].update(stream="audit", assignedAt=number, auditDeadline=number, receivedAt=number)
        ledger.save(db, item)
        assert not field.finish(db)
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)
        value = float(max(-1e300, min(number, 1e300)))
        assert db.execute("select deadline,assigned,received from mes.field_tally_rows where id='p-000003'").fetchone() == (value,)*3
    monkeypatch.setattr(check, "INLINE", 1)
    join(launch(folder))
    with ledger.connection(folder) as db:
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


def test_start_before_the_number_of_inspections_is_known(tmp_path, monkeypatch):
    from backend.api.v2.errors import ApiV2Error

    project = dict(project_dir=str(tmp_path), id="p")
    folder = store.v2_dir(project)
    folder.mkdir()
    for total in (0, 2):
        monkeypatch.setitem(carried._checking, str(folder), dict(done=0, total=total))
        with pytest.raises(ApiV2Error) as error:
            carried.require_ready(project)
        assert error.value.code == "upgrade_check_running"
        assert error.value.message == (carried.CHECK_MESSAGE.format(done=0, total=total) if total else
            "서버를 시작하면서 이 프로젝트의 판정 기록을 확인하고 있습니다. 확인이 끝날 때까지 검사와 판정은 응답하지 않습니다. 잠시 뒤 다시 시도하십시오.")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("phase", ["repair", "sum", "final"])
def test_a_busy_commit_repeats_the_same_work(tmp_path, monkeypatch, phase):
    import sqlite3

    folder = tmp_path / "v2"
    cfg = prepare(folder)
    monkeypatch.setattr(check, "INLINE", 1)
    monkeypatch.setattr(check, "SLICE", 5)
    with ledger.connection(folder) as db:
        if phase == "final":
            db.execute("update mes.field_summary set body=json_set(body,'$.caught',9999)")
        if phase == "repair":
            db.execute("update mes.field_tally_rows set defect=0 where id='!000'")
    delays, attempts = [], []
    target = {"repair": "_repair", "sum": "_sum", "final": "_summary"}[phase]
    original = getattr(check, target)

    def interrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        if phase != "final" or kwargs["repair"]:
            attempts.append(True)
            if len(attempts) == 1:
                raise sqlite3.OperationalError("database is locked")
        return result

    monkeypatch.setattr(check, target, interrupt)
    monkeypatch.setattr(check.Proof, "pause", lambda self, delay: delays.append(delay), raising=False)
    join(launch(folder))
    assert delays == [.05] and len(attempts) == 2
    with ledger.connection(folder) as db:
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


@pytest.mark.usefixtures("opened_release")
def test_rebuilt_rule_restarts_only_the_proof(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path), id="p")
    folder = store.v2_dir(project)
    cfg = prepare(folder)
    monkeypatch.setattr(carried, "_built", {str(folder)})
    delays = []
    monkeypatch.setattr(check.Proof, "pause", lambda self, delay: delays.append(delay), raising=False)
    with pause(monkeypatch, "_sum") as reached:
        worker = launch(folder)
        assert reached.wait(10)
        with ledger.connection(folder) as db:
            field._count_again(db, cfg["key"], None)
        still_open(project, cfg)
    join(worker)
    assert delays == [1]
    assert carried.ready(project)
    with ledger.connection(folder) as db:
        assert not check.running(db)
        assert field.read(db, cfg["key"]) == field._recount(db, cfg["key"], None)


def test_the_unit_of_a_photo_is_found_by_its_names_however_many_units_there_are(tmp_path):
    """Every record that is written asks for it. When it read the names of all units, counting 100,000 records anew took
    314 s, and the time grew with the square of their number. The steps of the database are counted here, not the time."""
    steps = []
    with ledger.connection(tmp_path) as db:
        db.executemany("insert into mes.field_tally_names values(1,1,?,?)",
                       ((f"{unit}-{name}".encode(), unit) for unit in range(1, 5001) for name in range(3)))
        db.set_progress_handler(lambda: steps.append(1), 100)
        found = field_tally._unit_of(db, 1, 1, [b"7-0", b"4000-1", b"new"])
        db.set_progress_handler(None, 0)
    assert found == (7, {4000}) and len(steps) < 50
