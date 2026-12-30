"""Second reading of the long waits: the repair of LL1 to LL9 (docs/rebuild/crosscheck-longlocks-2026-12-30.md).

A pass that was told and has ended must be warned of until the receiver confirmed the correction. A warning too many is
accepted, a missing one is not. And a file that leaves before the commit must be accounted for when the commit fails."""
from contextlib import closing
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from backend import restore_notices
from backend.api.v2 import carried, decision_records, live_copies, notice_follow, record_wait, store, watch_timing
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    PASS, REJECT, REVIEW, _restart, blocked, finish_retry, floor, percent, stored_evaluation_pass, team,
)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

KINDS = ("watch", "sorted")


class Told:
    """A person's pass that the receiver confirmed. Notices leave only when the case says so."""

    def __init__(self, floor, monkeypatch, kind="sorted"):  # noqa: F811
        self.floor, self.deliver = floor, decision_records.deliver
        monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
        time.sleep(.5)
        self.receiver = Receiver(monkeypatch, floor.project)
        self.directory = self.receiver.directory
        self.part = floor.copied(kind)
        floor.say(self.part, "OK")
        floor.check(self.part, PASS)
        self.key = f"{self.part.id}-{self.part.pid}"
        self.send(PASS)
        assert self.told() == (PASS, 1)

    def send(self, wanted=None, tries=30):
        for _ in range(tries):
            with decision_records.connection(self.directory) as db:
                # Only this photo: a refused notice of another one would take every turn.
                db.execute("update mes.outbox set due=case when json_extract(body,'$.decisionId')=? then 0 else ? end",
                           (self.key, time.time() + 600))
            self.deliver(self.directory)
            said = self.receiver.verdicts(self.part.run)
            if wanted is None or said and said[-1] == wanted:
                return
            time.sleep(.1)
        raise AssertionError((wanted, said))

    def told(self):
        with decision_records.connection(self.directory) as db:
            return db.execute("select verdict,sure from mes.notice_told where id=?", (self.key,)).fetchone()

    def listed(self):
        with decision_records.connection(self.directory) as db:
            return [name for name, in db.execute("select id from mes.notice_corrections")]

    def warned(self):
        """Photo, inspection and operation page."""
        api, part = self.floor.api, self.part
        photo, = [row for row in api.get(part.run + "/photos").raise_for_status().json()["items"] if row["id"] == part.pid]
        return [bool(answer.get("correctionWarning")) for answer in (
            photo, api.get(part.run).raise_for_status().json(),
            api.get(self.floor.base + "/operations-status").raise_for_status().json())]

    def reopened(self, *tables):
        """The ledger as the version before the repair left it, opened by this one."""
        with decision_records.connection(self.directory) as db:
            for table in ("notice_corrections", *tables):
                db.execute(f"drop table mes.{table}")
        return self.first_opening()

    def first_opening(self):
        """The loops of the service open the ledger as well: one of two first openings can be refused (LL14)."""
        decision_records.forget(self.directory)
        for _ in range(50):
            try:
                return self.listed()
            except sqlite3.OperationalError:
                time.sleep(.1)
        pytest.fail("the ledger does not open")


def end_it(told, cause):
    floor = told.floor  # noqa: F811
    if cause == "undone":
        floor.say(told.part, None)
    elif cause == "rejected elsewhere":
        run, summary = floor.inspected("again.png")
        floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other)
        assert carried.idle(30)
    else:
        percent(floor.api, floor.base, 100)
    live_copies.settle(floor.project, wait=None, join=True)


CAUSES = ["undone", "rejected elsewhere", pytest.param("second person", marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason=(
        "LL10: a pass that a setting ended has no warning of its correction, neither at the change nor at the first fill")))]


# ---------------------------------------------------------------- LL9: which ended passes are warned of

@pytest.mark.parametrize("cause", CAUSES)
def test_every_ended_pass_is_warned_of_until_its_correction(floor, monkeypatch, cause):  # noqa: F811
    told = Told(floor, monkeypatch)
    end_it(told, cause)
    assert floor.said(told.part) == REVIEW
    told.receiver.status = 503
    told.send(REVIEW)   # refused: the receiver keeps its 합격
    state = floor.api.get(floor.base + "/operations-status").json()
    print("ENDED", cause, "told", told.told(), "warned", told.warned(), "table", told.listed() == [told.key],
          "passesChanged", state.get("passesChanged"), "record", floor.api.get(floor.base + "/decisions").json()["items"][0]["verdict"])
    refused = told.warned()
    told.receiver.status = 204
    told.send(REVIEW, 1)
    told.send()
    print("ENDED", cause, "after 204", told.told(), told.warned())
    assert refused == [True] * 3
    assert told.warned() == [False] * 3


@pytest.mark.parametrize("sent", ["not sent", "refused"])
@pytest.mark.parametrize("cause", CAUSES)
def test_the_first_fill_finds_every_ended_pass(floor, monkeypatch, cause, sent):  # noqa: F811
    told = Told(floor, monkeypatch)
    end_it(told, cause)
    if sent == "refused":
        told.receiver.status = 503
        told.send(REVIEW)
    found = told.reopened()
    print("FILL", cause, sent, "told", told.told(), "found", found == [told.key])
    assert found == [told.key]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL12: a ledger that did not note what was told gets no warning of a correction that waits in its queue"))
@pytest.mark.parametrize("sent", ["not sent", "refused"])
def test_a_ledger_from_before_the_told_list_is_warned_of(floor, monkeypatch, sent):  # noqa: F811
    """A version that did not note what it told. Its queue still holds the correction of a pass that the history names."""
    told = Told(floor, monkeypatch)
    end_it(told, "undone")
    if sent == "refused":
        told.receiver.status = 503
        told.send(REVIEW)
    with decision_records.connection(told.directory) as db:
        for name, in db.execute("select name from mes.sqlite_master where type='trigger' and (sql like '%notice_told%' "
                                "or sql like '%notice_pass_due%')").fetchall():
            db.execute(f"drop trigger mes.{name}")
        waiting = db.execute("select count(*) from mes.outbox").fetchone()[0]
    found = told.reopened("notice_pass_due", "notice_told")
    page = floor.api.get(floor.base + "/operations-status").raise_for_status().json()
    print("OLD FORM page says", {key: value for key, value in page.items() if value and key not in ("passCriterion", "lineKeys")})
    print("OLD FORM", sent, "corrections in the queue", waiting, "found", found == [told.key])
    assert waiting and found == [told.key]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL11: after a restore the receiver may hold a pass that this ledger does not know, and nobody is warned"))
@pytest.mark.parametrize("table", ["kept", "not yet there"])
def test_a_restored_backup_does_not_know_what_was_told_since(floor, monkeypatch, table):  # noqa: F811
    """The backup says 재검 and confirmed. The original server told 합격 after it. The restore marks what was told as not
    sure and tells it again: until the receiver confirms, nobody knows that it holds no pass."""
    told = Told(floor, monkeypatch)
    end_it(told, "undone")
    told.send(REVIEW)
    assert told.told() == (REVIEW, 1) and told.listed() == []
    if table != "kept":
        with decision_records.connection(told.directory) as db:
            db.execute("drop table mes.notice_corrections")
    restore_notices._tell_again(told.directory.parents[2])
    told.first_opening()
    print("RESTORE", table, "told", told.told(), "warned", told.warned(), told.listed() == [told.key])
    if told.told() != (REVIEW, 0):
        pytest.fail(str(told.told()))
    told.receiver.status = 503
    for _ in range(20):   # ``notice_follow`` queues it again, and the receiver refuses it
        notice_follow._seen.pop(str(told.directory), None)
        with decision_records.connection(told.directory) as db:
            db.execute("update mes.outbox set due=0")
        told.deliver(told.directory)
    print("RESTORE", table, "after a refused attempt", told.receiver.verdicts(told.part.run), told.told(), told.warned())
    assert told.warned() == [True] * 3


def test_what_ends_the_warning(floor, monkeypatch):  # noqa: F811
    told = Told(floor, monkeypatch)
    end_it(told, "undone")
    told.receiver.status = 503
    told.send(REVIEW)
    assert told.warned() == [True] * 3                     # a failed attempt
    decision_records.forget(told.directory)
    _restart(floor.project)
    assert told.warned() == [True] * 3                     # a start
    restore_notices._tell_again(told.directory.parents[2])
    decision_records.forget(told.directory)
    assert told.warned() == [True] * 3                     # a restore of this state
    floor.say(told.part, "NG")
    assert told.warned() == [True] * 3                     # another answer that is no pass
    floor.say(told.part, None)
    assert told.warned() == [True] * 3                     # a second withdrawal
    floor.say(told.part, "OK")
    assert told.warned() == [False] * 3                    # a newer pass
    floor.say(told.part, None)
    assert told.warned() == [True] * 3                     # the receiver still holds the first one
    told.receiver.status = 204
    told.send(REVIEW, 1)
    told.send()
    assert told.warned() == [False] * 3                    # confirmed


def test_an_answer_to_an_older_correction_does_not_end_it(floor, monkeypatch):  # noqa: F811
    """While the 재검 is on the wire the photo is passed and withdrawn again."""
    told = Told(floor, monkeypatch)
    end_it(told, "undone")
    post = told.receiver.post

    def meanwhile(*given):
        monkeypatch.setattr(decision_records.webhook_transport, "post", post)
        floor.say(told.part, "OK")
        floor.say(told.part, None)
        return post(*given)

    monkeypatch.setattr(decision_records.webhook_transport, "post", meanwhile)
    told.send(REVIEW, 1)
    assert told.warned() == [True] * 3
    told.send()
    assert told.warned() == [False] * 3


# ---------------------------------------------------------------- the first fill, cut off and at the same time

OPEN = """
import os, signal, sys, sqlite3, time
from pathlib import Path
from backend.api.v2 import decision_records
where, mode = Path(sys.argv[1]), sys.argv[2]
if mode == "cut":
    may = decision_records._MAY_HOLD_PASS
    connect = sqlite3.connect
    real = decision_records._correction_receipts
    def cut(db):
        def stop(*args):
            if db.execute("select count(*) from mes.notice_corrections").fetchone()[0]:
                os.kill(os.getpid(), signal.SIGKILL)
        execute = db.execute
        class Watched:
            def __getattr__(self, name): return getattr(db, name)
            def execute(self, sql, *more):
                if sql.startswith("release"):
                    assert execute("select count(*) from mes.notice_corrections").fetchone()[0] == 300
                    os.kill(os.getpid(), signal.SIGKILL)
                return execute(sql, *more)
        return real(Watched())
    decision_records._correction_receipts = cut
if mode == "wait":
    print("ready", flush=True); sys.stdin.readline()
with decision_records.connection(where) as db:
    print(db.execute("select count(*) from mes.notice_corrections").fetchone()[0], flush=True)
"""


def old_ledger(where, count=300, passes=0):
    with decision_records.connection(where) as db:
        db.executemany("insert into mes.notice_told(id,verdict,sure) values(?,?,1)",
                       ((f"r{i}-1", PASS) for i in range(count + passes)))
        db.executemany("insert into mes.notice_pass_due values(?)", ((f"r{i}-1",) for i in range(count + passes)))
        db.executemany("insert into mes.decisions values(?,'2026-12-30T00:00:00+00:00',?)", (
            (f"r{i}-1", '{"decisionId":"r%d-1","verdict":"%s"}' % (i, REVIEW if i < count else PASS)) for i in range(count + passes)))
        db.execute("drop table mes.notice_corrections")
    decision_records.forget(where)


def opened(where, mode):
    return subprocess.Popen([sys.executable, "-c", OPEN, str(where), mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, cwd=os.getcwd())


def test_a_first_fill_that_is_cut_off_begins_again(tmp_path):
    old_ledger(tmp_path)
    process = opened(tmp_path, "cut")
    out, err = process.communicate(timeout=60)
    assert process.returncode == -signal.SIGKILL, (out, err)
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db:
        assert not db.execute("select 1 from sqlite_master where name='notice_corrections'").fetchone()
    for _ in range(2):   # the second opening adds nothing
        with decision_records.connection(tmp_path) as db:
            assert db.execute("select count(*) from mes.notice_corrections").fetchone()[0] == 300
        decision_records.forget(tmp_path)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL14: of two first openings at once one is refused at once, without its wait"))
@pytest.mark.parametrize("turn", range(3))
def test_two_processes_that_open_it_at_once(tmp_path, turn):
    old_ledger(tmp_path, passes=20000)
    pair = [opened(tmp_path, "wait") for _ in range(2)]
    for process in pair:
        assert process.stdout.readline().strip() == "ready"
    for process in pair:
        process.stdin.write("\n")
        process.stdin.flush()
    began = time.monotonic()
    answers = [process.communicate(timeout=90) for process in pair]
    print("TWO took", round(time.monotonic() - began, 2), "s")
    print("TWO", [(process.returncode, out.strip(), err.strip()[-160:]) for process, (out, err) in zip(pair, answers)])
    with decision_records.connection(tmp_path) as db:
        if db.execute("select count(*) from mes.notice_corrections").fetchone()[0] != 300:
            pytest.fail("the fill is not whole")
    assert [out.strip() for out, _ in answers] == ["300", "300"]


# ---------------------------------------------------------------- LL1, LL2: the file is out and the commit fails

def refused_after_the_rename(floor, monkeypatch, part):  # noqa: F811
    """A reader of the ledger keeps the commit waiting until it fails."""
    real = live_copies._before_commit

    def then_busy(project, db, withdrawals):
        real(project, db, withdrawals)
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_before_commit", then_busy)
        answer = floor.api.delete(f"{part.run}/photos/{part.pid}/decision",
                                  params=dict(revision=1, policyRevision=part.summary["policyRevision"]))
    assert answer.status_code == 503 and floor.said(part) == PASS
    assert floor.files(part.run) == [(part.pid, REVIEW)]


@pytest.mark.parametrize("after", [pytest.param("same process", marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason=(
        "LL13: the commit failed after the rename, and nothing says that the file of a pass lies in 재검 until a restart"))), "restart"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_pass_whose_file_left_with_a_failed_commit_is_shown(floor, monkeypatch, kind, after):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    refused_after_the_rename(floor, monkeypatch, part)
    if after == "restart":
        _restart(floor.project, service=True)
    for _ in range(3):
        live_copies._compare_at.clear()
        live_copies._retry_at.clear()
        finish_retry(floor.project)
    print("OUT", kind, after, "files", floor.files(part.run), "issues", floor.issues())
    if floor.files(part.run) != [(part.pid, REVIEW)]:
        pytest.fail(str(floor.files(part.run)))
    assert floor.issues()


@pytest.mark.parametrize("word", [None, "NG", "OK"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_next_word_repairs_a_file_that_left_with_a_failed_commit(floor, monkeypatch, kind, word):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    refused_after_the_rename(floor, monkeypatch, part)
    if word == "OK":   # the pass stands and the person confirms it again
        floor.say(part, None)
        live_copies.settle(floor.project, wait=None, join=True)
    floor.say(part, word)
    live_copies.settle(floor.project, wait=None, join=True)
    finish_retry(floor.project)
    print("NEXT", kind, word, floor.said(part), floor.files(part.run), floor.issues())
    assert floor.files(part.run) == [(part.pid, floor.said(part))] and floor.issues() is None


@pytest.mark.parametrize("ends", ["withdrawn", pytest.param("refused", marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="LL13: as above, with a rename that lands late")), "passed again"])
def test_a_rename_that_lands_late(floor, monkeypatch, ends):  # noqa: F811
    """The folder answers after the 250 ms of the decision. Meanwhile the decision is stored, refused or taken back."""
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    go, real = threading.Event(), live_copies._rename

    def slow(*given, **more):
        go.wait(20)
        return real(*given, **more)

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_rename", slow)
        if ends == "refused":
            before = live_copies._before_commit

            def then_busy(project, db, withdrawals):
                before(project, db, withdrawals)
                raise sqlite3.OperationalError("database is locked")

            patch.setattr(live_copies, "_before_commit", then_busy)
        answer = floor.api.delete(f"{part.run}/photos/{part.pid}/decision",
                                  params=dict(revision=1, policyRevision=part.summary["policyRevision"]))
        assert answer.status_code == (503 if ends == "refused" else 200)
        if ends != "refused":
            assert answer.json()["passCopyWarning"]
        if ends == "passed again":
            floor.say(part, "OK")
        go.set()
        until = time.monotonic() + 20
        while floor.files(part.run) == [(part.pid, PASS)] and time.monotonic() < until and ends != "passed again":
            time.sleep(.05)
        time.sleep(1)
    for _ in range(3):
        live_copies._compare_at.clear()
        live_copies._retry_at.clear()
        finish_retry(floor.project)
    said, where = floor.said(part), floor.files(part.run)
    print("LATE", ends, "record", said, "file", where, "issues", floor.issues())
    if len(where) != 1 or where[0][1] == PASS and said != PASS:
        pytest.fail("a withdrawn photo in the pass folder")
    assert where == [(part.pid, said)] or floor.issues()


def test_the_short_round_places_no_file_without_its_digest(floor, monkeypatch):  # noqa: F811
    """A withdrawal waits for the short round, and the photo is passed again while nobody can read its digest."""
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    floor.say(part, None)
    floor.check(part, REVIEW)
    asked = []

    def unreadable(root, pid):
        asked.append(pid)
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_digests", unreadable)
        floor.say(part, "OK")
        for _ in range(4):
            live_copies._urgent_for(floor.project)
            live_copies.retry_withdrawals(floor.project)
            live_copies.settle(floor.project, wait=None, join=True)
        assert floor.said(part) == PASS and floor.files(part.run) == [(part.pid, REVIEW)]
    assert asked
    finish_retry(floor.project)
    live_copies._retry_at.clear()
    finish_retry(floor.project)
    floor.check(part, PASS)


def test_no_two_rounds_move_one_file(floor, monkeypatch):  # noqa: F811
    """The folder needs 0.6 s for a rename. The decision gives up after 0.25 s, and short rounds come meanwhile."""
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    guard, now, most, calls, real = threading.Lock(), [0], [0], [], live_copies._rename

    def slow(*given, **more):
        with guard:
            now[0] += 1
            most[0] = max(most[0], now[0])
            calls.append(given[0])
        try:
            time.sleep(.6)
            return real(*given, **more)
        finally:
            with guard:
                now[0] -= 1

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_rename", slow)
        floor.say(part, None)
        rounds = [threading.Thread(target=live_copies.retry_withdrawals, args=(floor.project,)) for _ in range(12)]
        for thread in rounds:
            thread.start()
            time.sleep(.05)
        for thread in rounds:
            thread.join(30)
        live_copies.settle(floor.project, wait=None, join=True)
        time.sleep(1)
    print("ROUNDS renames", len(calls), "at most at a time", most[0], floor.files(part.run))
    assert most[0] == 1
    finish_retry(floor.project)
    floor.check(part, REVIEW)


# ---------------------------------------------------------------- LL6, LL7

def test_a_reservation_among_ordinary_writers_and_a_reader(tmp_path):
    """Six ordinary writers hold the file for 20 ms each and pause for 0.1 s. The widening gaps against them."""
    path = tmp_path / "book.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table t(n)")
        db.execute("insert into t values(1)")
    stop, waits, refused, wrong = threading.Event(), [], 0, []

    def ordinary():
        while not stop.is_set():
            with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
                try:
                    db.execute("begin immediate")
                    db.execute("insert into t values(1)")
                    time.sleep(.02)
                    db.execute("commit")
                except sqlite3.OperationalError:
                    pass
            stop.wait(.1)

    threads = [threading.Thread(target=ordinary) for _ in range(6)]
    for thread in threads:
        thread.start()
    try:
        for _ in range(30):
            with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
                began = time.monotonic()
                try:
                    record_wait.first(db, "begin immediate")
                    db.execute("rollback")
                except sqlite3.OperationalError as exc:
                    assert record_wait.busy(exc)
                    refused += 1
                waits.append(time.monotonic() - began)
                try:
                    if not record_wait.first(db, "select count(*) from t").fetchone()[0]:
                        wrong.append("nothing")
                except sqlite3.OperationalError as exc:
                    assert record_wait.busy(exc)
                    wrong.append("busy")
    finally:
        stop.set()
        for thread in threads:
            thread.join()
    print("GAPS refused", refused, "of 30, worst", round(max(waits), 3), "median", round(sorted(waits)[15], 3), "readers", wrong,
          "load", os.getloadavg()[0])
    assert "nothing" not in wrong and max(waits) < 6


@pytest.mark.parametrize("broken", ["clock", "table"])
def test_broken_times_do_not_hide_an_error_of_the_work(monkeypatch, broken):
    times = watch_timing.Times()
    if broken == "clock":
        monkeypatch.setattr(watch_timing, "monotonic", lambda: 1 / 0)
    else:
        times.totals = None
    error = sqlite3.OperationalError("disk I/O error")
    with pytest.raises(sqlite3.OperationalError) as met:
        with times.measure("writing"):
            raise error
    assert met.value is error

    class Lost:
        def execute(self, *_):
            raise error

    times.photo(Lost(), 1)   # the question for the times alone; the work asks the same file next, and meets it there


def test_opening_a_large_ledger(tmp_path):
    from backend.tests.test_lock_order_2026_12_29 import _guard  # noqa: F401  (the import keeps this file with its group)

    with decision_records.connection(tmp_path) as db:
        db.execute("""with recursive n(i) as (select 0 union all select i+1 from n where i<999999)
            insert into mes.decisions select 'r'||i||'-1','2026-12-30T00:00:00+00:00',
            json_object('decisionId','r'||i||'-1','verdict',case when i<1000 then '재검' else '합격' end) from n""")
        db.execute("insert into mes.notice_told(id,verdict,sure) select id,'합격',1 from mes.decisions where rowid<=100000")
        db.execute("insert into mes.notice_pass_due select id from mes.notice_told")
        db.execute("drop table mes.notice_corrections")
    decision_records.forget(tmp_path)
    began = time.monotonic()
    with decision_records.connection(tmp_path) as db:
        took = time.monotonic() - began
        assert db.execute("select count(*) from mes.notice_corrections").fetchone()[0] == 1000
    print("LARGE first opening", round(took, 3), "s, load", os.getloadavg()[0])
    assert took < 5
