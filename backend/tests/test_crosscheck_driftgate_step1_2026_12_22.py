"""Independent ledger probes for step 1. No application data or delivery workers.

The fix round of the same day renamed the module to ``drift_terms`` and changed how it is called (receipts in the
ledger, a transaction of its own, tables made by ``migrate`` alone). The probes were carried over to that; every
expected failure is closed, and where a ruling reversed what a probe had recorded, the probe says so."""
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from backend.api.v2 import decision_records as ledger, drift_terms as g, drift_watch
from backend.tests.test_drift_terms import BASIS, REFERENCE, Project, dark, normal


class Difference(AssertionError):
    """Only the final observed policy violation is eligible for xfail."""


def require(ok, observation):
    if not ok:
        raise Difference(observation)


@contextmanager
def writing(p):
    with p.write() as db:
        yield db


def checkpoint(p):
    with p.open() as db:
        p.known = g.anchor(db)


@pytest.fixture
def fresh(tmp_path):
    p = Project(tmp_path / "ledger")
    p.begin()
    return p


@pytest.fixture
def full(fresh):
    fresh.feed(normal(100))
    checkpoint(fresh)
    photos, answers = fresh.feed(normal(200)[100:])
    assert answers[-1].allowed and not any(a.allowed for a in answers[:-1])
    checkpoint(fresh)
    return fresh, photos[-1]


def sample(p):
    return p.photo(normal(1, seed=21)[0])


def test_boundaries_and_renewal(fresh, tmp_path):
    p = fresh
    other = Project(tmp_path / "other")
    other.begin()
    first = p.term()
    p.close()
    waiting = [p.photo(f) for f in normal(201)]
    for cause in (g.REFERENCED, g.UPDATED, g.DESIGNATED):
        term = p.begin(cause)
        assert term.hold == first.uid and term.ended is not None
    p.release()
    for photo in [*waiting, replace(waiting[0], intake=None), replace(waiting[1], intake=other.photo(None).intake)]:
        assert p.judge(photo).reason == g.ADMISSION
    assert len(p.rows()) == 100
    data = normal(201)
    _, a = p.feed(data[:100])
    assert a[98].level is None and a[99].level == 0
    checkpoint(p)
    _, b = p.feed(data[100:200])
    assert not any(x.allowed for x in [*a, *b[:-1]]) and b[-1].allowed
    checkpoint(p)
    assert p.feed(data[200:])[1][0].allowed
    assert p.feed(data[:1], camera="line:new-registration")[1][0].reason == g.COLLECTING
    assert p.judge(replace(sample(p), model="old")).reason == g.OTHER_BASIS
    assert p.judge(sample(p), basis="changed").reason == g.OTHER_BASIS


def test_identity_and_measurements(full):
    p, old = full
    for item in (old, replace(old, digest="changed"), replace(old, id="another")):
        assert p.judge(item).reason == g.REPEATED
    assert len(p.rows()) == 200
    assert p.leave(replace(old, input="new")) == {old.id: g.OTHER_PHOTO}
    assert p.leave(replace(old, digest=None)) == {old.id: g.OTHER_PHOTO}
    f = sample(p).values
    for change in (dict(values=None), dict(digest=None), dict(digest=""), dict(values=dict(f, score=-1)),
                   dict(values=dict(f, pixels=float("inf"))), dict(values=dict(f, sharpness=float("nan")))):
        assert p.judge(replace(sample(p), **change), own_range=False).reason == g.UNMEASURED
    for setting in ({}, {"own_range": None}, {"own_range": 0}, {"own_range": "false"}):
        assert p.judge(replace(sample(p), values=dark(f)), **setting).reason == g.OUTSIDE
    assert p.judge(replace(sample(p), values=dark(f)), own_range=False).allowed
    assert p.feed([dark(x) for x in normal(30)])[1][-1].reason == g.CAUTION
    assert p.leave(old) == {old.id: g.CAUTION}


def test_new_line_key_same_photo(fresh):
    p = fresh
    data = normal(200)
    p.feed(data[:100], camera="line:1")
    checkpoint(p)
    photos, answers = p.feed(data[100:], camera="line:1")
    assert answers[-1].allowed
    old = photos[-1]
    checkpoint(p)
    p.feed(data[:100], camera="line:2")
    checkpoint(p)
    p.feed(data[100:199], camera="line:2")
    item = p.photo(old.values, camera="line:2", digest=old.digest)
    answer = p.judge(item)
    require(not answer.allowed, answer)


@pytest.mark.parametrize("change", [dict(pixels=-1), dict(brightness=1e100), dict(contrast=-1), dict(sharpness=-1)])
def test_impossible(full, change):
    p, _ = full
    f = sample(p)
    answer = p.judge(replace(f, values=dict(f.values, **change)), own_range=False)
    require(not answer.allowed, answer)


@pytest.mark.parametrize("damage", ["missing", "small", "foreign", "no inputs",
                                    "short sample", "no k", "nan counts"])
def test_reference(tmp_path, damage):
    p = Project(tmp_path / "ref")
    ref = deepcopy(REFERENCE)
    if damage == "missing":
        ref = None
    elif damage == "small":
        ref["score"]["m"] = 29
    elif damage == "foreign":
        ref["modelId"] = "previous"
    elif damage == "no inputs":
        del ref["inputs"]
    elif damage == "short sample":
        ref["score"]["sample"] = [.2]
    elif damage == "no k":
        del ref["inputs"]["brightness"]["range"]["k"]
    else:
        ref["score"]["counts"][0] = float("nan")
    if ref is None:
        p.begin(reference=None)
    else:               # refused now; the ledger is given it all the same
        with pytest.raises(g.Refused):
            p.begin(reference=ref)
        p.begin()
        p.tamper(("update mes.watch_term set reference=?", (json.dumps(ref),)))
    data = normal(200)
    p.feed(data[:100])
    checkpoint(p)
    photos, answers = p.feed(data[100:])
    denied = p.leave(photos[-1])
    require(not answers[-1].allowed and photos[-1].id in denied, (answers[-1], denied))


@pytest.mark.parametrize("delta", [604799, 604800, 604801, -299, -300, -301, 365 * 86400])
def test_clock_on_storage(full, delta):
    p, _ = full
    answer = p.judge(sample(p), now=p.now + delta)
    assert answer.allowed == (-300 <= delta <= 604800)


@pytest.mark.parametrize("delta", [604801, -301, 365 * 86400])
def test_clock_on_output(full, delta, monkeypatch):
    p, old = full
    at = p.now + delta
    monkeypatch.setattr(g.time, "time", lambda: at)
    denied = p.leave(old, now=None)
    assert p.judge(sample(p), now=at).reason == g.COLLECTING
    require(old.id in denied, denied)


def test_lost_on_output(full):
    p, old = full
    for f in normal(40, seed=31):
        p.photo(f)      # received, and never judged
    answer = p.judge(sample(p))
    assert answer.reason == g.CAUTION and p.term().ended is None
    denied = p.leave(old)
    require(old.id in denied, denied)


def test_lost_before_first_row(full):
    p, old = full
    for f in normal(100, seed=31):
        p.photo(f, camera="line:new")
    answer = p.judge(p.photo(sample(p).values, camera="line:new"))
    denied = p.leave(old)
    require(answer.ended and old.id in denied, (answer, denied))


def test_missing_after_59_and_duplicate_close(full):
    p, old = full
    p.feed([dark(f) for f in normal(59)])
    p.photo(None)
    f = replace(sample(p), candidate=False)
    answer = p.judge(f)
    assert answer.reason == g.CHANGED and not answer.allowed
    assert p.judge(f).reason == g.REPEATED
    assert p.leave(old) == {old.id: g.CLOSED}
    assert p.rows()[-1] == (f.id, 0)


def test_no_longer_earned_with_ten_missing(fresh):
    """Recorded that ten missing measures opened an input the shipped watch kept closed; ruled out (R10)."""
    p = fresh
    data = normal(190)
    p.feed(data[:100])
    checkpoint(p)
    last = p.feed([None] * 10 + data[100:])[1][-1]
    assert not last.allowed and last.reason == g.GAPS and last.level == 0
    assert not drift_watch.in_range(dict(photos=200, measures=[dict(level=0, n=190)]))


def test_interleavings(full):
    p, old = full
    before = p.term()
    one, two, three = sample(p), sample(p), sample(p)
    ready = threading.Barrier(2)

    def submit(item):
        with p.open() as db:
            ready.wait(timeout=20)
            with g.writing(db, note=p.keep) as write:
                return g.gate(write, item, basis=BASIS, known=p.known, now=p.now + 1)

    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(submit, (one, replace(two, digest=one.digest))))
        assert sorted(a.allowed for a in answers) == [False, True]
        assert {a.reason for a in answers} == {None, g.REPEATED}
        assert len(p.rows()) == 201
        checkpoint(p)
        with p.write(keep=False) as db:
            future = pool.submit(submit, three)
            ready.wait(timeout=20)
            new = g.begin(db, cause=g.UPDATED, model="m", basis=BASIS, reference=REFERENCE,
                          expected=before.uid, known=p.known, request="next").term
        assert future.result(timeout=20).reason == g.SEPARATED
    checkpoint(p)
    assert p.judge(three).reason == g.ADMISSION
    assert p.leave(old) == {old.id: g.CLOSED}
    assert p.begin(g.UPDATED, request="next", expected=before.uid).uid == new.uid
    with pytest.raises(g.Stale):
        p.begin(g.UPDATED, request="different", expected=before.uid)


def test_begin_before_commit(full):
    p, _ = full
    f = sample(p)
    before = p.term()
    with pytest.raises(RuntimeError), writing(p) as db:
        answer = g.gate(db, f, basis=BASIS, known=p.known, now=p.now + 1)
        assert answer.allowed
        db.execute("insert into mes.decisions values(?,?,?)", (f.id, "day", '{"verdict":"합격"}'))
        g.begin(db, cause=g.UPDATED, model="m", basis=BASIS, reference=REFERENCE,
                expected=before.uid, known=p.known, request="switch")
    stored = p.rows("select id from mes.decisions")
    require(not stored and p.term().uid == before.uid, (stored, p.term().uid))


@pytest.mark.parametrize("bad", [None, {}, "unreadable", {"term": "foreign", "ended": False, "seq": 200},
                                 {"seq": 201}, {"seq": "?"}, {"ended": True},
                                 {"seq": -1}, {"seq": 200.9}, {"seq": False}, {"seq": 0}])
def test_anchor(full, bad):
    p, old = full
    known = dict(p.known, **bad) if isinstance(bad, dict) and bad else bad
    f = sample(p)
    refused = p.leave(old, known=known)
    answer = p.judge(f, known=known)
    require(old.id in refused and answer.reason == g.SEPARATED, (refused, answer))


@pytest.mark.parametrize("steps", [99, 100])
def test_rollback(full, tmp_path, steps):
    p, old = full
    path = p.directory / ledger.FILE
    backup = tmp_path / "copy"
    shutil.copyfile(path, backup)
    data = normal(steps, seed=17)
    p.feed(data[:-40] + [dark(v) for v in data[-40:]])
    assert p.leave(old) == {old.id: g.CAUTION}
    if steps == 100:
        checkpoint(p)
    shutil.copyfile(backup, path)
    assert len(p.rows()) == 200
    denied = p.leave(old)
    answer = p.judge(sample(p))
    require(old.id in denied and not answer.allowed, (denied, answer))


@pytest.mark.parametrize("which", ["empty", "missing", "other"])
def test_replace_ledger(full, tmp_path, which):
    p, old = full
    path = p.directory / ledger.FILE
    if which == "empty":
        path.write_bytes(b"")
    elif which == "missing":
        path.unlink()
    else:
        q = Project(tmp_path / "foreign")
        q.begin()
        q.feed(normal(200))
        shutil.copyfile(q.directory / ledger.FILE, path)
    assert p.admitted() is None and old.id in p.leave(old)
    assert not p.judge(sample(p)).allowed
    p.migrate()     # the product does this where it opens a project
    assert p.begin(g.UPDATED).endedCause == g.HELD


@pytest.mark.parametrize("prior", ["drift", "empty-request"])
def test_restored(full, prior):
    p, _ = full
    if prior == "drift":
        p.close()
        restored = p.begin(g.RESTORED)
        assert restored.endedCause == g.HELD
        p.begin(g.UPDATED)
        p.begin(g.DESIGNATED, actor="reviewer", note="교체", model="n", reference=dict(REFERENCE, modelId="n"))
        model = "n"
    else:
        with pytest.raises(g.Refused):
            p.begin(g.RESTORED, request="")
        p.begin(g.RESTORED)
        model = "m"
    data = normal(200)
    answers = [p.judge(p.photo(f, model=model)) for f in data]
    require({a.reason for a in answers} == {g.CLOSED}, (p.term(), answers[-1]))


def test_no_actor(full):
    p, _ = full
    p.close()
    try:
        term = p.release(actor="  ")
    except g.Stale:
        return
    require(term.ended is not None, term.uid)


def test_repeated_request_does_not_erase_hold(full, tmp_path):
    p, old = full
    path = p.directory / ledger.FILE
    copy = tmp_path / "open"
    shutil.copyfile(path, copy)
    original = p.term()
    p.close()
    shutil.copyfile(copy, path)
    assert p.leave(old) == {old.id: g.SEPARATED}
    try:
        p.begin(request=original.request, expected=None)
    except g.Stale:
        return
    denied = p.leave(old)
    require(old.id in denied, denied)


def test_conflicting_request(fresh):
    p = fresh
    before = p.term()
    try:
        done = p.begin(request=before.request, expected=None, reference=None)
    except g.Stale:
        return
    require(done.reference is None, done.uid)


def test_no_route(fresh):
    """Ruled (R9): the ended term is the event, and no route means no alert."""
    p = fresh
    closed = p.close()
    assert closed.endedCause == g.DRIFT
    counts = p.rows("select (select count(*) from mes.outbox),(select count(*) from mes.mail_outbox)")
    require(counts == [(0, 0)] and p.rows("select endedCause from mes.watch_term") == [(g.DRIFT,)], counts)


def test_version_and_other_schema(full, monkeypatch, tmp_path):
    p, old = full
    with p.open() as db:
        db.execute("attach database ? as other", (str(tmp_path / "attached"),))
        db.execute("create table other.watch_photo as select * from mes.watch_photo")
        db.execute("delete from other.watch_photo")
        db.execute("create table main.watch_term(id)")
        assert g.current(db).uid == p.known["term"]
        assert db.execute("select count(*) from mes.watch_photo").fetchone() == (200,)
        db.commit()  # finish the delete on the attached test file before VACUUM
        db.execute("vacuum mes into ?", (str(tmp_path / "vac"),))
    with sqlite3.connect(tmp_path / "vac") as db:
        assert db.execute("select count(*) from watch_photo").fetchone() == (200,)
        assert db.execute("select count(*) from sqlite_master where type='trigger' and name like 'watch_%'").fetchone() == (9,)
    monkeypatch.setattr(g, "VERSION", 2)
    assert p.leave(old) == {old.id: g.NO_TERM} and p.judge(sample(p)).reason == g.NO_TERM
    assert p.begin(g.UPDATED).version == 2


def test_update_delete_upsert(full):
    p, _ = full
    for table, change in (("watch_term", "basis='x'"), ("watch_photo", "allowed=1")):
        for sql in [f"delete from mes.{table}", f"update mes.{table} set {change}",
                    f"insert into mes.{table} select * from mes.{table} where 1 on conflict do update set {change}"]:
            with pytest.raises(sqlite3.IntegrityError), writing(p) as db:
                db.execute(sql)
    assert len(p.rows()) == 200


@pytest.mark.parametrize("op", ["replace", "insert or replace"])
def test_replace_photo(full, op):
    p, _ = full
    row = p.rows("select * from mes.watch_photo where seq=199")[0]
    assert row[7] == 0
    with writing(p) as db:
        assert db.execute("pragma recursive_triggers").fetchone() == (0,)
        try:
            db.execute(f"{op} into mes.watch_photo values(?,?,?,?,?,?,?,?,?,?,?,?,?)", (*row[:7], 1, *row[8:]))
        except sqlite3.IntegrityError:
            return
        refused = g.leave(db, [dict(id=row[1], input=row[3], digest=row[4])], basis=BASIS, known=p.known)
    require(p.rows("select allowed from mes.watch_photo where seq=199") == [(0,)], refused)


def test_replace_term(full):
    p, old = full
    original = p.rows("select * from mes.watch_term")[0]
    p.feed([dark(f) for f in normal(100)], camera="line:second")
    assert p.term().endedCause == g.DRIFT
    with writing(p) as db:
        try:
            db.execute("replace into mes.watch_term values(" + ",".join("?" * len(original)) + ")", original)
        except sqlite3.IntegrityError:
            return
    require(p.term().ended is not None, p.leave(old))


@pytest.mark.parametrize("how", ["drop", "recreate", "legacy", "alter"])
def test_schema(full, how):
    p, old = full
    with writing(p) as db:
        if how == "alter":
            db.execute("alter table mes.watch_photo add column more")
        else:
            db.execute("drop trigger mes.watch_photo_kept")
            if how == "recreate":
                db.execute("create trigger mes.watch_photo_kept before delete on watch_photo begin select 1; end")
            if how == "legacy":
                for name in ("watch_photo_added", "watch_photo_once", "watch_term_kept", "watch_term_added", "watch_term_once",
                             "watch_intake_added", "watch_intake_once", "watch_intake_kept"):
                    db.execute(f"drop trigger mes.{name}")
    denied = p.leave(old)
    answer = p.judge(sample(p))
    require(old.id in denied and not answer.allowed, (denied, answer))


def test_missing_trigger(fresh):
    p = fresh
    p.feed(normal(2))
    with writing(p) as db:
        db.execute("drop trigger mes.watch_photo_kept")
    with pytest.raises(g.Refused):      # the migration alone repairs, and a restore hold follows
        p.begin(g.UPDATED)
    assert p.migrate() and p.begin(g.UPDATED).holdKind == g.BY_RESTORE
    with writing(p) as db:
        try:
            db.execute("delete from mes.watch_photo")
        except sqlite3.IntegrityError:
            return
    require(len(p.rows()) == 2, p.rows())


def test_recreated_table(full):
    p, old = full
    with writing(p) as db:
        db.execute("create temp table saved as select * from mes.watch_photo")
        db.execute("drop table mes.watch_photo")
        db.execute("create table mes.watch_photo as select * from temp.saved")
        db.execute("update mes.watch_photo set allowed=1 where seq=1")
    denied = p.leave(old)
    require(old.id in denied, denied)


def test_ignored_insert(full):
    p, _ = full
    with writing(p) as db:
        db.execute("create trigger mes.skip before insert on watch_photo begin select raise(ignore); end")
    f = sample(p)
    answer = p.judge(f)
    require(not answer.allowed or (f.id, 1) in p.rows(), answer)


def test_all_exposures(full):
    p, old = full
    p.feed(normal(100))
    checkpoint(p)
    p.feed(normal(100))
    checkpoint(p)
    p.feed([dark(v) for v in normal(60)])
    ended = p.term()
    assert ended.endedCause == g.DRIFT
    with p.open() as db:
        ids = g.exposed(db, ended.uid)
    require(old.id in ids, (len(ids), ended.allowed))


# Stop a fresh interpreter after each SQL write, before commit or just after it.
# No subprocess opens a listener or sends a message.
def _cut(payload):
    folder, operation, cut, known, photo, now = json.loads(payload)

    def stop():
        os.kill(os.getpid(), signal.SIGKILL)

    class Probe:
        n = 0

        @property
        def in_transaction(self):
            return db.in_transaction

        def execute(self, sql, *args):
            cursor = db.execute(sql, *args)
            if sql.split()[0].lower() in {"insert", "update", "delete", "create"}:
                self.n += 1
                if self.n == cut:
                    stop()
            if sql == "commit" and cut == "commit":
                stop()
            return cursor

    with ledger.connection(Path(folder)) as db:
        probe = Probe()
        if operation == "initial":
            g.migrate(probe)
        else:
            with g.writing(probe, note=lambda new: None) as write:
                if operation in ("first", "next"):
                    g.begin(write, cause=g.UPDATED, model="m", basis=BASIS, reference=REFERENCE, now=now,
                            request="start", expected=known and known["term"], known=known)
                elif operation == "leave":
                    assert g.leave(write, [photo], basis=BASIS, known=known, now=now) == {}
                    assert probe.n == 0
                else:
                    answer = g.gate(write, g.Photo(**photo), basis=BASIS, known=known, now=now)
                    assert answer.reason == g.CHANGED
                if cut == "read":
                    stop()
        raise AssertionError((probe.n, cut))


@pytest.mark.skipif(sys.platform == "win32", reason="SIGKILL")
@pytest.mark.parametrize("operation,cut", [
    *((op, n) for op, count in [("initial", 15), ("first", 1), ("next", 2), ("gate", 4)] for n in range(1, count + 1)),
    ("leave", "read"), ("initial", "commit"), ("first", "commit"), ("next", "commit"), ("gate", "commit"), ("leave", "commit")
])
def test_kill(tmp_path, operation, cut):
    p = Project(tmp_path / "cut", tables=operation != "initial")
    photo = None
    if operation not in ("initial", "first"):
        p.begin()
    if operation == "gate":
        with writing(p) as db:
            db.execute("insert into mes.hook values(1,'unused','unused')")
            db.execute("insert into mes.mail_route values(1,'[]',null,null)")
        p.feed([dark(v) for v in normal(99)])
        photo = asdict(replace(sample(p), values=dark(normal(1)[0])))
    if operation == "leave":
        photo = asdict(p.feed(normal(200))[0][-1])
        checkpoint(p)
    before = p.term()
    root = Path(__file__).resolve().parents[2]
    code = "import sys; from backend.tests." + Path(__file__).stem + " import _cut; _cut(sys.argv[1])"
    result = subprocess.run([sys.executable, "-c", code, json.dumps(
        [str(p.directory), operation, cut, p.known, photo, p.now + 1])], cwd=root, capture_output=True, timeout=60)
    assert result.returncode == -signal.SIGKILL, result.stderr
    committed = cut == "commit"
    if operation == "initial":
        assert len(p.rows("select name from mes.sqlite_master where name like 'watch_%'")) == (15 if committed else 0)
        assert p.term() is None
    elif operation == "first":
        assert (p.term() is not None) == committed
    elif operation == "next":
        terms = p.rows("select endedCause from mes.watch_term order by id")
        assert terms == ([(g.REPLACED,), (None,)] if committed else [(None,)])
    elif operation == "leave":
        assert p.term() == before and len(p.rows()) == 200 and p.leave(g.Photo(**photo)) == {}
    else:
        assert len(p.rows()) == 99 + committed
        assert p.term().endedCause == (g.DRIFT if committed else None)
        for table in ("outbox", "mail_outbox"):
            assert len(p.rows(f"select body from mes.{table}")) == int(committed)
        assert p.judge(g.Photo(**photo)).reason == (g.SEPARATED if committed else g.CHANGED)


def test_restart_across_boundaries(fresh, tmp_path):
    """Two ledgers with identical histories, with a fresh process for each boundary decision on one."""
    a, b = fresh, Project(tmp_path / "restart")
    b.begin()
    data = normal(201)
    for p in (a, b):
        p.feed(data[:100])
        checkpoint(p)
        p.feed(data[100:198])
    program = """
import json, sys
from pathlib import Path
from backend.api.v2 import decision_records as ledger, drift_terms as gate
folder, known, photo, basis, now = json.loads(sys.argv[1])
with ledger.connection(Path(folder)) as db, gate.writing(db, note=lambda new: None) as write:
    answer = gate.gate(write, gate.Photo(**photo), known=known, basis=basis, now=now)
print(json.dumps([answer.allowed, answer.reason, answer.level, answer.seq]))
"""
    root = Path(__file__).resolve().parents[2]
    for stage, values in enumerate([data[198:], [dark(data[0]), data[1]]]):
        if stage:
            for p in (a, b):
                p.feed([dark(x) for x in normal(59)])
                checkpoint(p)
        for f in values:
            expected = a.judge(a.photo(f))
            photo = b.photo(f)
            b.now += 1
            proc = subprocess.run([sys.executable, "-c", program, json.dumps(
                [str(b.directory), b.known, asdict(photo), BASIS, b.now])], cwd=root, capture_output=True,
                timeout=60, check=True)
            assert json.loads(proc.stdout.splitlines()[-1]) == [
                expected.allowed, expected.reason, expected.level, expected.seq]
            checkpoint(b)       # what the other process stored; ``a`` tells its settings itself
    assert a.rows() == b.rows() and a.term().endedCause == b.term().endedCause == g.DRIFT


def test_legacy_schema_rebuilt_at_begin(full):
    p, _ = full
    with writing(p) as db:
        names = db.execute("select name from mes.sqlite_master where type='trigger' and name like 'watch_%'").fetchall()
        assert len(names) == 9
        for name, in names:
            db.execute(f"drop trigger mes.{name}")
    with pytest.raises(g.Refused):
        p.begin(g.UPDATED)
    p.migrate()
    assert p.begin(g.UPDATED).holdKind == g.BY_RESTORE
    assert len(p.rows("select name from mes.sqlite_master where type='trigger' and name like 'watch_%'")) == 9
    with pytest.raises(sqlite3.IntegrityError), writing(p) as db:
        db.execute("delete from mes.watch_photo")


def test_close_write_not_applied(full):
    p, old = full
    p.feed([dark(v) for v in normal(99)], camera="line:second")
    with writing(p) as db:
        db.execute("create trigger mes.skip_end before update on watch_term begin select raise(ignore); end")
    f = p.photo(dark(normal(1)[0]), camera="line:second")
    answer = p.judge(f)
    denied = p.leave(old)
    require(not answer.ended or (p.term().ended is not None and old.id in denied), (answer, denied))
