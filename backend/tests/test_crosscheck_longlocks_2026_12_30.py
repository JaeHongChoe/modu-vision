"""Cross-check of the repairs of the long waits (B to H, R722, R727, R729, RV2-2, R741).

What a wait answers when it runs out, where a photo's file is meanwhile, and what may stop or go on because of it. A case
of an open finding carries an expected-failure mark with its number (docs/rebuild/crosscheck-longlocks-2026-12-30.md)."""
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import logging
import os
import sqlite3
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from backend import release_gate, upgrade_comparison as comparison
from backend.api.v2 import (
    carried, decision_records, drift_gate, drift_watch, inspection, live_copies, record_wait, report_tables, review_claims,
    review_pace, store, upgrade_comparisons, watch_timing,
)
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    PASS, REJECT, REVIEW, finish_retry, floor, shade, stored_evaluation_pass, team,
)
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers
from backend.tests.test_crosscheck_paths import allow_exception
from backend.tests.test_crosscheck_verdict import model_pass, stand_in
from backend.tests.test_lock_order_2026_12_29 import _guard, factory  # noqa: F401
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback
from backend.tests.test_upgrade_return_2026_12_22 import site  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

KINDS = ("watch", "sorted")


@pytest.fixture(params=["shipped", "opened"])
def release(request):
    if request.param == "opened":
        request.getfixturevalue("opened_release")
    else:
        assert not release_gate.line() and not release_gate.automatic_pass()
    return request.param


@contextmanager
def ledger_held_for(monkeypatch, floor, part):  # noqa: F811
    """Another writer has the ledger whenever the mover wants to take this photo's file out of the pass folder."""
    path, original, met = store.v2_dir(floor.project) / decision_records.FILE, live_copies._settle_file, []

    def held(project, row):
        if row["run"] != part.id:
            return original(project, row)
        with closing(sqlite3.connect(path)) as writer, monkeypatch.context() as patch:
            writer.execute("begin exclusive")
            seconds, owner = record_wait.seconds, threading.get_ident()
            patch.setattr(record_wait, "seconds",
                          lambda folder, limit: 0 if threading.get_ident() == owner else seconds(folder, limit))
            try:
                return original(project, row)
            except sqlite3.OperationalError as exc:
                met.append(exc.sqlite_errorcode)
                raise

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_settle_file", held)
        yield met
    assert met and set(met) == {sqlite3.SQLITE_BUSY}


def passed_in_folder(floor, kind):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    return part


# ---------------------------------------------------------------- the question that decides the release

@pytest.mark.parametrize("kind", KINDS)
def test_nothing_that_leaves_calls_the_waiting_photo_a_pass(floor, monkeypatch, kind, release):  # noqa: F811
    """The file is still in the pass folder. No number, table, report, notice or new copy may agree with it. With the
    release opened the pass is the model's own and a person rejects it."""
    receiver = Receiver(monkeypatch, floor.project)
    if release == "opened":
        stand_in(monkeypatch, model_pass)
        assert allow_exception(floor.api, floor.base).status_code == 200
        part, word, now = floor.copied(kind), "NG", REJECT
        floor.check(part, PASS)
    else:
        part, word, now = passed_in_folder(floor, kind), None, REVIEW
    day = floor.api.get(floor.base + "/operation-day").raise_for_status().json()
    bounds = {key: day[key] for key in ("start", "end")}

    def passed():
        return floor.api.get(floor.base + "/decision-summary", params=bounds).raise_for_status().json()["passed"]

    assert passed() == 1
    with ledger_held_for(monkeypatch, floor, part):
        floor.say(part, word, **({"override": True} if word else {}))   # a person corrects the model's pass
        live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(part.pid, PASS)] and floor.said(part) == now
    assert passed() == 0
    assert floor.api.get(part.run).raise_for_status().json()["counts"].get("OK", 0) == 0
    listed = {row["id"]: row for row in floor.api.get(floor.base + "/inspections").raise_for_status().json()["items"]}
    assert listed[part.id]["counts"].get("OK", 0) == 0
    table = floor.api.get(part.run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    lines = list(csv.DictReader(io.StringIO(table)))
    line, = [line for line in lines if {"a.png", "b.png"} & set(line.values())]
    print("CSV", {key: cell for key, cell in line.items() if cell in (PASS, now)})
    # With the release opened the model's own answer stays in its column. No other column says pass.
    assert now in line.values() and [key for key, cell in line.items() if cell == PASS] == (
        ["자동 판정"] if release == "opened" else [])
    tables = report_tables.make_inspection(SimpleNamespace(app=floor.api.app.state.core), floor.project,
                                           inspection.home(floor.project) / part.id, datetime.now(timezone.utc))
    rows = [dict(zip(table.columns, row), table=table.name) for table in tables for row in table.rows if any(
        str(cell) in ("a.png", "b.png") for cell in row)]
    print("REPORT", [(row["table"], key) for row in rows for key, cell in row.items() if cell == PASS], rows)
    current = [row["현재 판정"] for row in rows if "현재 판정" in row]
    assert current == [now], rows
    # The notice of the pass was still in the queue, and the change is told now: neither says pass.
    receiver.sent.clear()
    decision_records.announce(receiver.directory, f"{part.id}-{part.pid}")
    until = time.monotonic() + 30
    while not receiver.verdicts(part.run) and time.monotonic() < until:   # the service's own loop may be sending it
        receiver.deliver(due=True)
    told = receiver.verdicts(part.run)
    assert told and set(told) <= {now, "NG", "REVIEW"}, told
    # A new per-verdict copy goes by the stored verdict, not by the old file.
    floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
    assert sorted(floor.files(part.run)) == sorted([(part.pid, PASS), (part.pid, now)])
    issues = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    assert issues["inPassFolder"] == 1 and issues["waiting"] == 1
    live_copies._retry_at.pop(str(store.v2_dir(floor.project)), None)
    finish_retry(floor.project)
    assert floor.files(part.run) == [(part.pid, now)] * 2


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="LL1: after the lock ended the file of a withdrawn pass stays in the pass folder for up to a minute")
def test_the_file_leaves_with_the_first_round_after_the_lock(floor, monkeypatch, kind):  # noqa: F811
    part = passed_in_folder(floor, kind)
    key = str(store.v2_dir(floor.project))
    with ledger_held_for(monkeypatch, floor, part):
        floor.say(part, None)
        # The loop's own round, a moment ago: the next one is due in RETRY_SECONDS.
        live_copies._retry_at[key] = time.monotonic() + live_copies.RETRY_SECONDS
        live_copies.settle(floor.project, wait=None, join=True)
    # The lock is gone. The follow-up loop comes round every five seconds and asks this.
    finish_retry(floor.project)
    assert floor.said(part) == REVIEW
    assert floor.files(part.run) == [(part.pid, REVIEW)]


@pytest.mark.parametrize("alone", [
    pytest.param(True, marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "LL2: one withdrawn file waits for its inspection's lock, two leave without it"))), False])
def test_a_locked_inspection_does_not_keep_a_withdrawn_file(floor, monkeypatch, alone):  # noqa: F811
    """The ledger says 재검 already. The move itself needs nothing from the inspection's file."""
    part = passed_in_folder(floor, "watch")
    if not alone:
        floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
        floor.check(part, PASS, copies=2)
        # (Two files of one photo are in two groups of one plan: ``_leave`` takes them.)
    path, connect = inspection.home(floor.project) / part.id / "run.sqlite", sqlite3.connect

    def short(file, *args, **kwargs):   # the product would wait 30 s twice here
        if "run.sqlite" in str(file) and threading.current_thread().name.startswith(("pass-copy", "PassCopy")):
            kwargs["timeout"] = min(kwargs.get("timeout", 5), .1)
        return connect(file, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "settle", lambda *args, **kwargs: 0)
        floor.say(part, None)
    with closing(connect(path)) as writer, monkeypatch.context() as patch:
        writer.execute("begin exclusive")
        patch.setattr(sqlite3, "connect", short)
        live_copies.settle(floor.project, wait=None, join=True)
        found = [file.parent.name for file in floor.out.rglob("*.png")]
        writer.rollback()
    live_copies.settle(floor.project, retry=True, wait=None, join=True)
    assert PASS not in found, found


def test_a_reject_elsewhere_while_a_reader_holds_the_other_inspection(floor, monkeypatch):  # noqa: F811
    """RV2-2 as shipped: the person's own pass of the same picture. The queue holds the correction, the reader its file.
    Says where the copy is, and that the next round takes it out although the reader is still there."""
    part = passed_in_folder(floor, "watch")
    run, summary = floor.inspected("again.png")
    again = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    root = inspection.home(floor.project) / part.id
    with closing(sqlite3.connect(root / "run.sqlite")) as reader:
        reader.execute("begin")
        reader.execute("select count(*) from photos").fetchone()
        floor.say(again, "NG", floor.other)
        assert carried.idle(60)
        assert carried.pending_in(root) == [1]
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            body = json.loads(db.execute("select body from mes.decisions where id=?", (f"{part.id}-{part.pid}",)).fetchone()[0])
        assert body["verdict"] == REVIEW
        first = floor.files(part.run)
        answer = floor.api.get(part.run + "/photos")
        assert answer.status_code == 503 and answer.json()["code"] == "decision_change_pending"
        key = str(store.v2_dir(floor.project))
        live_copies._retry_at.pop(key, None)
        live_copies._compare_at.pop(key, None)
        finish_retry(floor.project)
        second = floor.files(part.run)
        reader.rollback()
    print("while the reader holds the inspection:", first, "after a round:", second)
    assert (part.pid, PASS) not in second
    carried.flush(floor.project, force=True)
    live_copies._retry_at.pop(key, None)
    finish_retry(floor.project)
    floor.check(part, REVIEW)


@pytest.mark.parametrize("kind", KINDS)
def test_no_file_enters_the_pass_folder_while_its_digest_cannot_be_read(floor, monkeypatch, kind, release):  # noqa: F811
    part = floor.copied(kind)
    asked, original = [], live_copies._digests

    def unread(root, pid):
        asked.append(root.name)
        with closing(sqlite3.connect(root / "run.sqlite")) as writer:
            writer.execute("begin exclusive")
            live_copies._asking.read_until = 0
            return original(root, pid)

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_digests", unread)
        floor.say(part, "OK")
        live_copies.settle(floor.project, wait=None, join=True)
        assert asked
        assert floor.files(part.run) == [(part.pid, REVIEW)]
        assert floor.issues()[1] == 1
    live_copies._retry_at.pop(str(store.v2_dir(floor.project)), None)
    finish_retry(floor.project)
    floor.check(part, PASS)


@pytest.mark.parametrize("kind", KINDS)
def test_publication_never_waits_for_a_digest(floor, monkeypatch, kind, release):  # noqa: F811
    part, publishing, waits = floor.copied(kind), threading.local(), []
    move, digests, connect = live_copies._move, live_copies._digests, sqlite3.connect

    def moving(project, row, known):
        publishing.now = "rests" in row
        return move(project, row, known)

    def read(root, pid):
        def opened(file, *args, **kwargs):
            if "run.sqlite" in str(file):
                waits.append((getattr(publishing, "now", False), kwargs.get("timeout")))
            return connect(file, *args, **kwargs)
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", opened)
            return digests(root, pid)

    monkeypatch.setattr(live_copies, "_move", moving)
    monkeypatch.setattr(live_copies, "_digests", read)
    floor.say(part, "OK")
    floor.check(part, PASS)
    assert waits and all(0 <= wait <= 5 for _, wait in waits)
    assert all(wait == 0 for now, wait in waits if now), waits


def told_and_withdrawn(floor, monkeypatch, kind, receiver, send):  # noqa: F811
    """The receiver holds 합격. The person withdraws it; the file could not leave."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    until = time.monotonic() + 60
    while PASS not in receiver.verdicts(part.run) and time.monotonic() < until:
        send()
    assert receiver.verdicts(part.run)[-1] == PASS
    receiver.sent.clear()
    return part


@pytest.mark.parametrize("kind", KINDS)
def test_one_try_of_the_correction_under_the_lock_sends_nothing(floor, monkeypatch, kind):  # noqa: F811
    receiver, deliver = Receiver(monkeypatch, floor.project), decision_records.deliver
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)   # the loop of the service stands still
    time.sleep(1)
    path = receiver.directory / decision_records.FILE

    def due():
        with closing(sqlite3.connect(path, timeout=5)) as db, db:
            return db.execute("update outbox set due=0").rowcount

    def send():
        due()
        deliver(receiver.directory)

    part = told_and_withdrawn(floor, monkeypatch, kind, receiver, send)
    with ledger_held_for(monkeypatch, floor, part):
        floor.say(part, None)
        live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(part.pid, PASS)] and due()
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("begin exclusive")
        began, refused = time.monotonic(), None
        try:
            deliver(receiver.directory)
        except sqlite3.OperationalError as exc:
            refused = exc.sqlite_errorcode
        waited = time.monotonic() - began
        writer.rollback()
    print("NOTICE", kind, "one try under the lock", round(waited, 3), "s, answer", refused, "sent", receiver.verdicts(part.run))
    assert not receiver.sent and refused == sqlite3.SQLITE_BUSY
    tries = 0
    while not receiver.sent and tries < 5:
        send()
        tries += 1
    print("NOTICE", kind, "after the lock: try", tries, receiver.verdicts(part.run), "file", floor.files(part.run))
    assert receiver.verdicts(part.run) == [REVIEW]


@pytest.mark.parametrize("kind", KINDS)
def test_the_correction_of_a_told_pass_leaves_soon_after_the_lock(floor, monkeypatch, kind):  # noqa: F811
    """The service's own loop, its own times. The lock is there from right after the withdrawal, for twelve seconds."""
    receiver = Receiver(monkeypatch, floor.project)
    arrived, post = [], receiver.post
    monkeypatch.setattr(decision_records.webhook_transport, "post",
                        lambda *given: (arrived.append((time.monotonic(), json.loads(given[1]).get("verdict"))), post(*given))[1])
    part = told_and_withdrawn(floor, monkeypatch, kind, receiver, lambda: time.sleep(.05))
    arrived.clear()
    with closing(sqlite3.connect(receiver.directory / decision_records.FILE, timeout=30)) as writer:
        floor.say(part, None)
        writer.execute("begin exclusive")
        locked = time.monotonic()
        time.sleep(12)
        writer.rollback()
    free = time.monotonic()
    while not arrived and time.monotonic() < free + 90:
        time.sleep(.05)
    print("LOOP", kind, "sent, seconds after the lock began and ended:",
          [(round(at - locked, 2), round(at - free, 2), verdict) for at, verdict in arrived])
    assert arrived and {verdict for _, verdict in arrived} == {REVIEW}
    assert arrived[0][0] - free < 30


@pytest.mark.parametrize("kind", KINDS)
def test_a_withdrawal_that_meets_the_lock_is_refused_and_not_half_stored(floor, monkeypatch, kind):  # noqa: F811
    """The lock is there before the person asks: nothing is stored, and the person is told so."""
    part = passed_in_folder(floor, kind)
    monkeypatch.setattr(inspection, "REVIEW_WAIT_SECONDS", 1)
    path = store.v2_dir(floor.project) / decision_records.FILE
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("begin immediate")
        answer = floor.api.delete(f"{part.run}/photos/{part.pid}/decision",
                                  params=dict(revision=1, policyRevision=part.summary["policyRevision"]))
        writer.rollback()
    print("REFUSED", answer.status_code, answer.text)
    assert answer.status_code == 503
    floor.check(part, PASS)


# ---------------------------------------------------------------- waits that end

@pytest.mark.parametrize("where", ["identity", "recalls", "gate", "numbering"])
def test_a_lock_that_stays_is_said_and_never_answered_as_nothing(tmp_path, monkeypatch, where):
    """Bounded by the monotonic clock: the wall clock jumps by a day at every look."""
    project = dict(project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        drift_watch.ledger_state(directory, db)
        db.execute("insert into mes.decisions values('old','1','{}')")
    drift_gate.number(directory)
    connect, day = sqlite3.connect, iter(range(10 ** 9))
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, **dict(kw, timeout=min(kw.get("timeout", 5), .5))))
    monkeypatch.setattr(record_wait, "seconds", lambda folder, usual: min(usual, .5))
    clock = time.time
    monkeypatch.setattr(time, "time", lambda: clock() + 86400 * (next(day) % 3 - 1))
    file = drift_gate.FILE if where == "gate" else decision_records.FILE
    with closing(connect(directory / file)) as writer:
        writer.execute("begin exclusive")
        began = time.monotonic()
        with pytest.raises(sqlite3.OperationalError) as told:
            dict(identity=lambda: drift_watch.ledger_state(directory), recalls=lambda: drift_watch.note_recalls_left(project),
                 gate=lambda: drift_gate.number(directory), numbering=lambda: drift_watch.number(directory))[where]()
        assert record_wait.busy(told.value)
        assert time.monotonic() - began < 5


@pytest.mark.parametrize("ask", ["retry", "plain"])
def test_an_ordinary_writer_among_many_windows(tmp_path, ask, pause=.3):
    """Six windows keep the file for 20 ms each and pause. A writer that waits as SQLite does (up
    to 100 ms between two looks, 5 s in all) is measured beside them, once with the 5 ms retry and once without it."""
    path = tmp_path / "book.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table t(n)")
    stop, done, late, slowest, refused = threading.Event(), [0] * 6, [0] * 6, [], 0

    def asks(i):
        while not stop.is_set():
            with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
                try:
                    record_wait.first(db, "begin immediate") if ask == "retry" else db.execute("begin immediate")
                except sqlite3.OperationalError:
                    late[i] += 1
                    continue
                db.execute("insert into t values(1)")
                time.sleep(.02)
                db.execute("commit")
                done[i] += 1
            stop.wait(pause)

    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(asks, i) for i in range(6)]
        try:
            for _ in range(8):
                began = time.monotonic()
                with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
                    try:
                        db.execute("begin immediate")
                        db.execute("commit")
                    except sqlite3.OperationalError:
                        refused += 1
                slowest.append(time.monotonic() - began)
        finally:
            stop.set()
        for job in jobs:
            job.result(30)
    print("MEASURED", ask, "pause", pause, "ordinary writer refused", refused, "of 8, worst", round(max(slowest), 3),
          "median", round(sorted(slowest)[4], 3), "windows served", done, "refused", late, "load", os.getloadavg()[0])
    assert max(slowest) < 10   # every wait ends, with a turn or with a refusal


def test_the_new_paths_keep_the_order_of_the_locks(floor, monkeypatch):  # noqa: F811
    """``test_lock_order_2026_12_29`` moves no copy, numbers no older ledger and returns no repeat. Its guard, on these."""
    part = passed_in_folder(floor, "watch")
    violations, asked, digests = _guard(monkeypatch), [], live_copies._digests

    def read(root, pid):
        asked.append(getattr(live_copies._asking, "read_until", 0) > 0)
        return digests(root, pid)

    monkeypatch.setattr(live_copies, "_digests", read)
    floor.say(part, None)                                  # E, out of the pass folder
    floor.check(part, REVIEW)
    floor.say(part, "OK")                                  # E, into it
    floor.check(part, PASS)
    assert True in asked
    run, summary = floor.inspected("again.png")
    again = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(again, "NG", floor.other)                    # RV2-2
    assert carried.idle(60)
    floor.check(part, REVIEW)
    directory = store.v2_dir(floor.project)                # D, with inspections to read
    with decision_records.connection(directory) as db:
        for statement in ("drop trigger mes.drift_order_record", "drop table mes.drift_order"):
            db.execute(statement)
    drift_watch.number(directory)
    with decision_records.connection(directory) as db:
        assert db.execute("select count(*) from mes.drift_order").fetchone()[0] == 2
    assert not violations, violations[:2]


# ---------------------------------------------------------------- G: the decision of a person

def test_two_people_decide_one_photo_at_once(floor):  # noqa: F811
    part = floor.copied("sorted")
    start = threading.Barrier(2)
    policy = part.summary["policyRevision"]

    def reject(client):
        start.wait(10)
        return client.post(f"{part.run}/photos/{part.pid}/decision",
                           json=dict(decision="NG", revision=0, policyRevision=policy, visibleMs=700))

    with ThreadPoolExecutor(2) as pool:
        answers = {name: job.result(60) for name, job in
                   {name: pool.submit(reject, client) for name, client in (("admin", floor.api), ("member", floor.other))}.items()}
    assert sorted(answer.status_code for answer in answers.values()) == [200, 409], {n: a.text for n, a in answers.items()}
    winner, = [name for name, answer in answers.items() if answer.status_code == 200]
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (f"{part.id}-{part.pid}",)).fetchone()[0])
    said = [event for event in body["overrideHistory"] if event.get("decision") == "NG"]
    assert len(said) == 1
    name = floor.api.get(part.run + "/photos").raise_for_status().json()["items"][0]["reviewer"]
    assert winner in (name, said[0]["actor"]) or name == said[0]["actor"]


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="LL3: the first of a group commits with what is left of its own 30 s, and refuses the others with it")
def test_a_late_leader_does_not_refuse_a_fresh_peer(floor, monkeypatch):  # noqa: F811
    part = floor.copied("sorted")
    root = inspection.home(floor.project) / part.id
    ledger, peer = store.v2_dir(floor.project) / decision_records.FILE, Future()
    # The peer came a moment ago, with its whole limit before it.
    monkeypatch.setitem(inspection._waiting_reviews, (root, "one"), [(peer, lambda db: "stored")])
    monkeypatch.setattr(inspection, "REVIEW_WAIT_SECONDS", .05)   # what is left to whoever gets the project first
    with closing(sqlite3.connect(ledger, check_same_thread=False)) as writer:
        writer.execute("begin immediate")
        timer = threading.Timer(.5, writer.rollback)   # an ordinary write of another request
        timer.start()
        with pytest.raises(inspection.ApiV2Error) as refused:
            inspection._commit_review(floor.project, root, "one", lambda db: "stored")
        timer.join()
    assert refused.value.code == "decision_store_busy"
    assert peer.exception(5) is None, peer.exception(5)


def test_a_claim_that_could_not_be_ended_keeps_its_owner_and_ends_by_itself(floor, monkeypatch):  # noqa: F811
    part = floor.copied("sorted")
    item = f"inspection/{part.id}-{part.pid}"
    floor.other.post(floor.base + "/review/actions", json=dict(item=item, action="claim")).raise_for_status()
    owner = store.metadata(floor.project)[0]["reviewClaims"][item]["owner"]

    def busy(*_):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(review_claims, "end_claim", busy)
        floor.say(part, "NG", floor.other, override=False)
    assert floor.said(part) == REJECT
    state = store.metadata(floor.project)[0]
    assert review_claims.active_claim(state, item)["owner"] == owner
    later = review_claims.utc_now() + review_claims.CLAIM_TTL + timedelta(seconds=1)
    assert review_claims.active_claim(state, item, later) == {}


# ---------------------------------------------------------------- F: the pace

@pytest.mark.xfail(strict=True, raises=AssertionError, reason="LL4: a pace row without its decision is counted as a damaged record")
def test_a_pace_row_without_its_decision_says_nothing(tmp_path):
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.review_pace values('gone',null)")
        assert list(review_pace.entries(db)) == []


# ---------------------------------------------------------------- R727, R722: what stops an update

def _answer(verdict="OK", prediction="A", **more):
    return comparison.meaning(dict(prediction=prediction, verdict=verdict, score=.9, **more))


@pytest.mark.parametrize("held", ["pass_candidate_held", "automatic_pass_not_offered"])
def test_only_what_both_versions_offer_is_a_held_candidate(tmp_path, monkeypatch, held):
    data, photos = _comparison_project(tmp_path, count=8)
    names, still = [photo["name"] for photo in photos], dict(verdict="REVIEW", heldModelGood=True, reason=held)
    old = [_answer(), _answer(), _answer(), _answer(), _answer("NG", "B"), _answer("REVIEW"),
           comparison.meaning(dict(processingError="processing_failed")), _answer()]
    new = [_answer(**still),                                                    # the only unchanged candidate
           _answer(**dict(still, heldModelGood=False, verdictAtThreshold="NG")),   # it no longer reaches the threshold
           _answer(**still, prediction="B"),                                    # another label
           _answer("NG", "B"),
           _answer(**still, prediction="B"), _answer(**still), _answer(**still),   # new candidates
           _answer(**dict(still, reason="automatic_pass_suspended"))]           # held for a reason nobody named here
    replies = dict(zip(names, old))
    _fake_answers(monkeypatch, replies)
    before = comparison.capture(data, "a" * 40)
    replies.update(zip(names, new))
    facts = comparison.compare(data, before)
    model, = facts["models"]
    assert (model["heldCandidates"], model["unchanged"], model["lostPass"], model["newPass"]) == (1, 1, 4, 3)
    assert comparison.finish(data, before["next"], facts) == comparison.BLOCKED


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="LL5: the administrator's page has no word of the held candidates, only fewer lost passes")
def test_the_page_of_the_administrator_names_the_held_candidates(tmp_path, monkeypatch):
    data, photos = _comparison_project(tmp_path, count=2)
    replies = {photo["name"]: _answer() for photo in photos}
    _fake_answers(monkeypatch, replies)
    before = comparison.capture(data, "b" * 40)
    replies.update(dict.fromkeys(replies, _answer("REVIEW", heldModelGood=True, reason="automatic_pass_not_offered")))
    assert comparison.finish(data, before["next"], comparison.compare(data, before)) == 0
    model, = upgrade_comparisons._report(data, comparison.recent(data)[0]).models
    assert model.unchanged == 2
    assert getattr(model, "heldCandidates", None) == 2


@rollback.pytestmark
@pytest.mark.parametrize("action", ["check", "capture", "compare"])
def test_a_busy_comparison_leaves_the_old_version_serving(site, action):  # noqa: F811
    """The real script and a real server. The tool of the next release ends with 5 at this step."""
    text, at = site.source("backend/upgrade_comparison.py"), "    data, rest = args.data.resolve(), args.rest\n    try:\n"
    assert text.count(at) == 1
    release = site.release("backend/upgrade_comparison.py", text.replace(
        at, at + f"        if args.action == {action!r}:\n            raise RecordsBusy('busy for this case')\n"))
    done = site.upgrade(release)
    assert done.returncode == comparison.BUSY, (done.returncode, done.stdout[-2000:], done.stderr[-2000:])
    assert "busy for this case" in done.stderr and "Team service started at" not in done.stdout
    assert "--approve-comparison" not in done.stdout + done.stderr
    site.returned()
    assert not comparison.recent(site.data)


# ---------------------------------------------------------------- H: the timings

def test_only_an_administrator_reads_the_timings_and_the_log_names_nobody(floor, caplog):  # noqa: F811
    part = floor.copied("watch", name="person-name.png")
    assert floor.api.get(part.run).raise_for_status().json()["watchTimings"]["photos"]["count"] == 1
    assert not floor.other.get(part.run).raise_for_status().json().get("watchTimings")
    watches = floor.api.app.state.core.state.inspection_writes.watches
    times = watches.get(inspection.home(floor.project) / part.id)
    caplog.clear()
    times.behind = True
    with caplog.at_level(logging.WARNING):
        times.report(part.id)
    line, = [record.getMessage() for record in caplog.records if "behind" in record.getMessage()]
    assert part.id in line and len(line) < 700
    for private in ("person-name", str(floor.out), str(floor.inbox), "admin", "member", "/"):
        assert private not in line
    print("bytes of one line:", len(line))


@pytest.mark.parametrize("measured", [
    pytest.param(True, marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "LL7: two waits of one watch end the same clock, and the second end stops the live watch"))), False])
def test_two_waits_of_one_watch_do_not_stop_it(factory, monkeypatch, measured):  # noqa: F811
    """The worker met a busy file and is tried again after a pause. A page that is opened meanwhile starts it at once, and it
    meets the catalogue during an upgrade: two pauses at a time. ``False``: the same without the clocks."""
    plant, part = factory
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", 2)
    if not measured:
        monkeypatch.setattr(watch_timing, "measure", lambda times, key: nullcontext())
    met, reserve, plain = [], decision_records.begin_run_write, store.without_photos

    def refused():
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
        return error

    def begin(db, root, *more):
        if sys._getframe(1).f_code.co_name == "_verdict_write" and "ledger" not in met:
            met.append("ledger")
            raise refused()
        return reserve(db, root, *more)

    def state(*given):
        if sys._getframe(1).f_code.co_name == "_commit_state" and met == ["ledger"]:
            met.append("catalogue")
            raise refused()
        return plain(*given)

    monkeypatch.setattr(decision_records, "begin_run_write", begin)
    monkeypatch.setattr(store, "without_photos", state)
    before = plant.client.get(part.watch).raise_for_status().json()["processed"]
    (plant.place / "cam1" / "next.png").write_bytes(shade(90))
    until = time.monotonic() + 40
    while time.monotonic() < until:   # the open page asks again
        now = plant.client.get(part.watch).raise_for_status().json()
        if now["processed"] > before or now.get("watchError"):
            break
        time.sleep(.1)
    print("WATCH", "measured" if measured else "plain", met, now["state"], now["processed"] - before, now.get("watchError"))
    assert met == ["ledger", "catalogue"]
    assert now["processed"] == before + 1 and not now.get("watchError")


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL8: the times of a watch that ended and goes on start at nothing, and the field says since the start of the service"))
def test_the_times_go_on_when_a_watch_goes_on(tmp_path):
    watches = watch_timing.Watches(threading.Event())
    try:
        with watches.start(tmp_path).measure("model"):
            pass
        watches.finish(tmp_path)
        assert watches.start(tmp_path).snapshot()["model"]["count"] == 1
    finally:
        watches.shutdown.set()


# ---------------------------------------------------------------- a correction that waits, and who is told

def pages(floor, run, pid):  # noqa: F811
    """What a person can look at after the withdrawal: the photo, the inspection, the record and the operation page."""
    def get(path, **more):
        answer = floor.api.get(path, **more)
        return answer.json() if answer.status_code == 200 else dict(refused=answer.status_code, code=answer.json().get("code"))

    records = get(floor.base + "/decisions")
    return dict(photo=[row for row in get(run + "/photos").get("items", []) if row["id"] == pid], inspection=get(run),
                record=[row for row in records.get("items", []) if row["decisionId"] == f"{run_id(run)}-{pid}"] or records,
                operation=get(floor.base + "/operations-status"))


def told_then_locked(floor, monkeypatch, lock, receiver):  # noqa: F811
    """The receiver holds 합격, the person withdrew it, another writer has the ledger. No copy is involved."""
    run, summary = floor.inspected()
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(part, "OK")
    until = time.monotonic() + 60
    while PASS not in receiver.verdicts(run) and time.monotonic() < until:
        time.sleep(.05)
    receiver.sent.clear()
    writer = sqlite3.connect(receiver.directory / decision_records.FILE, timeout=30, check_same_thread=False)
    with monkeypatch.context() as patch:   # nothing leaves between the withdrawal and the lock
        patch.setattr(decision_records, "deliver", lambda directory: False)
        time.sleep(.5)
        floor.say(part, None)
        writer.execute("begin " + lock)
    return run, writer


@pytest.mark.parametrize("lock", ["exclusive", "immediate"])
def test_the_operation_page_says_that_the_correction_waits(floor, monkeypatch, lock):  # noqa: F811
    """The service's own loop goes on. The page names the lock, or the delivery that cannot be made."""
    receiver, step, said = Receiver(monkeypatch, floor.project), "판정 통보 기록", None
    run, writer = told_then_locked(floor, monkeypatch, lock, receiver)
    with closing(writer):
        began = time.monotonic()
        while said is None and time.monotonic() < began + 75:
            answer = floor.api.get(floor.base + "/operations-status")
            body = answer.json()
            if answer.status_code == 503:
                said = body["code"]
            elif any(row["step"] == step for row in body["backgroundFailures"]):
                said = [row for row in body["backgroundFailures"] if row["step"] == step]
            else:
                time.sleep(.5)
        print("OPERATION PAGE", lock, "said after", round(time.monotonic() - began, 1), "s:", said)
        assert not receiver.sent
        writer.rollback()
    assert said == "record_file_in_use" if lock == "exclusive" else said
    until = time.monotonic() + 60
    while not receiver.verdicts(run) and time.monotonic() < until:
        time.sleep(.05)
    assert receiver.verdicts(run) == [REVIEW]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL9: nothing tells the person who withdrew a pass that the receiver still holds it"))
def test_the_person_sees_that_the_correction_is_not_delivered(floor, monkeypatch):  # noqa: F811
    """What the person can look at is compared before and after the delivery of the correction."""
    receiver = Receiver(monkeypatch, floor.project)
    run, writer = told_then_locked(floor, monkeypatch, "immediate", receiver)
    with closing(writer):
        waiting = pages(floor, run, 1)
        if receiver.sent:
            pytest.fail("the correction left under the lock")
        writer.rollback()
    until = time.monotonic() + 60
    while not receiver.verdicts(run) and time.monotonic() < until:
        time.sleep(.05)
    if receiver.verdicts(run) != [REVIEW] or not waiting["photo"] or not isinstance(waiting["record"], list):
        pytest.fail(str((receiver.verdicts(run), waiting)))
    told = pages(floor, run, 1)
    assert any(waiting[place] != told[place] for place in ("photo", "inspection", "record"))


def test_a_second_start_judges_no_photo_twice(factory, monkeypatch):  # noqa: F811
    """While a worker of a watch waits for its next try, pages start it again and again. Three stores fail on the way."""
    plant, part = factory
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", 1)
    monkeypatch.setattr(watch_timing, "measure", lambda times, key: nullcontext())   # LL7 apart
    guard, inside, most, works, refusals, stored = threading.Lock(), set(), [0], [], [], []
    predict, reserve, work = inspection.routes._predict, decision_records.begin_run_write, inspection.work

    def counted(*given, **more):
        with guard:
            inside.add(threading.get_ident())
            most[0] = max(most[0], len(inside))
        try:
            time.sleep(.2)
            return predict(*given, **more)
        finally:
            with guard:
                inside.discard(threading.get_ident())

    def begin(db, root, *more):
        if sys._getframe(1).f_code.co_name == "_verdict_write":
            stored.append(threading.get_ident())
            if len(stored) in (1, 3, 4):
                refusals.append(len(stored))
                error = sqlite3.OperationalError("database is locked")
                error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise error
        return reserve(db, root, *more)

    def started(*given):
        works.append(threading.get_ident())
        return work(*given)

    monkeypatch.setattr(inspection.routes, "_predict", counted)
    monkeypatch.setattr(decision_records, "begin_run_write", begin)
    monkeypatch.setattr(inspection, "work", started)
    before = plant.client.get(part.watch).raise_for_status().json()["processed"]
    for i in range(4):
        (plant.place / "cam1" / f"next{i}.png").write_bytes(shade(90 + 20 * i))
    until, stop = time.monotonic() + 60, threading.Event()

    def page():
        while not stop.is_set():
            plant.client.get(part.watch)
            time.sleep(.02)

    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(page) for _ in range(4)]
        while time.monotonic() < until and plant.client.get(part.watch).json()["processed"] < before + 4:
            time.sleep(.1)
        time.sleep(3)   # the tries that were still waiting come as well
        stop.set()
        for job in jobs:
            job.result(30)
    now = plant.client.get(part.watch).raise_for_status().json()
    with decision_records.connection(store.v2_dir(part.project)) as db:
        kept = [name for name, in db.execute("select id from mes.decisions where id like ? order by rowid",
                                             (run_id(part.watch) + "-%",))]
    print("SECOND START state", now["state"], "judged", now["processed"] - before, "worker starts", len(works), "refused stores",
          refusals, "stores", len(stored), "most predictions at a time", most[0], "records", [name.rpartition("-")[2] for name in kept])
    assert refusals == [1, 3, 4] and len(works) >= 3   # it was started again on the way
    assert most[0] == 1 and now["state"] == "running" and now["processed"] == before + 4
    assert len(kept) == len(set(kept)) == before + 4
    assert [int(name.rpartition("-")[2]) for name in kept] == sorted(int(name.rpartition("-")[2]) for name in kept)
    assert len(stored) == 4 + 3   # one successful store for each photo
