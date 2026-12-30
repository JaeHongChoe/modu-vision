"""Cross-check of the repairs of the long waits (B to H, R722, R727, R729, RV2-2, R741).

What a wait answers when it runs out, where a photo's file is meanwhile, and what may stop or go on because of it. A case
of an open finding carries an expected-failure mark with its number (docs/rebuild/crosscheck-longlocks-2026-12-30.md)."""
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import timedelta
import json
import logging
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

from backend import release_gate, upgrade_comparison as comparison
from backend.api.v2 import (
    carried, decision_records, drift_gate, drift_watch, inspection, live_copies, record_wait, review_claims, review_pace,
    store, upgrade_comparisons,
)
from backend.tests.test_carried_decisions import photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    PASS, REJECT, REVIEW, finish_retry, floor, stored_evaluation_pass, team,
)
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback
from backend.tests.test_upgrade_return_2026_12_22 import site  # noqa: F401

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
def test_no_number_or_export_calls_the_waiting_photo_a_pass(floor, monkeypatch, kind, release):  # noqa: F811
    """The file is still in the pass folder. Nothing the server says may agree with it."""
    part = passed_in_folder(floor, kind)
    day = floor.api.get(floor.base + "/operation-day").raise_for_status().json()
    bounds = {key: day[key] for key in ("start", "end")}
    before = floor.api.get(floor.base + "/decision-summary", params=bounds).raise_for_status().json()
    assert before["passed"] == 1
    with ledger_held_for(monkeypatch, floor, part):
        floor.say(part, None)
        live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(part.pid, PASS)] and floor.said(part) == REVIEW
    assert floor.api.get(floor.base + "/decision-summary", params=bounds).raise_for_status().json()["passed"] == 0
    assert floor.api.get(part.run).raise_for_status().json()["counts"].get("OK", 0) == 0
    listed = {row["id"]: row for row in floor.api.get(floor.base + "/inspections").raise_for_status().json()["items"]}
    assert listed[part.id]["counts"].get("OK", 0) == 0
    table = floor.api.get(part.run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    row, = [line for line in table.splitlines() if "a.png" in line or "b.png" in line]
    assert REVIEW in row and PASS not in row.split(",")
    # A new per-verdict copy goes by the stored verdict, not by the old file.
    floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
    assert sorted(floor.files(part.run)) == sorted([(part.pid, PASS), (part.pid, REVIEW)])
    issues = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    assert issues["inPassFolder"] == 1 and issues["waiting"] == 1
    live_copies._retry_at.pop(str(store.v2_dir(floor.project)), None)
    finish_retry(floor.project)
    assert floor.files(part.run) == [(part.pid, REVIEW)] * 2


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


def test_an_ordinary_writer_gets_its_turn_among_the_new_retries(tmp_path):
    """Six windows ask with the 5 ms retry, each keeps the file for 20 ms. One writer waits as SQLite does (up to 100 ms)."""
    path = tmp_path / "book.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table t(n)")
    stop, done, slowest = threading.Event(), [0] * 6, []

    def asks(i):
        while not stop.is_set():
            with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
                record_wait.first(db, "begin immediate")
                db.execute("insert into t values(1)")
                time.sleep(.02)
                db.execute("commit")
                done[i] += 1

    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(asks, i) for i in range(6)]
        try:
            for _ in range(20):
                with closing(sqlite3.connect(path, timeout=30, isolation_level=None)) as db:
                    began = time.monotonic()
                    db.execute("begin immediate")
                    slowest.append(time.monotonic() - began)
                    db.execute("commit")
        finally:
            stop.set()
        for job in jobs:
            job.result(30)
    print("ordinary writer: worst", round(max(slowest), 3), "median", round(sorted(slowest)[10], 3), "retries served", done)
    assert max(slowest) < 30 and min(done) > 0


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
                   reason="LL5: the administrator's page counts the held candidates as 같음 and does not name them")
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
