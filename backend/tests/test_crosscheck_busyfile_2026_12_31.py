"""Independent busy-file checks. Only the idle cost sample needs a long wall clock."""
import io
import json
import os
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from types import SimpleNamespace

import pytest
from PIL import Image

from backend import release_gate
from backend.api.v2 import (carried, decision_records, drift_watch, evaluation_orientation, inspection,
                            live_copies, notice_follow, pass_stops, record_recovery, store, unstarted)
from backend.tests.test_crosscheck_verdict import (allow_exception, goodbad, model_pass, stand_in,
                                                  stored_evaluation_pass, terminal)  # noqa: F401
from backend.tests.test_copy_folders_follow_2026_12_23 import floor  # noqa: F401
from backend.tests.test_crosscheck_paths import watching  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver
from backend.tests.test_team_server import login, team  # noqa: F401

PASS, REVIEW, FAIL = "합격", "재검", "불합격"


@pytest.mark.skipif(not os.getenv("MEASURE_BUSY_IDLE"), reason="opt in to four two-minute idle samples")
def test_idle_cost(team, monkeypatch):
    """Real idle service loops, default periods. Removed rows leave only their keys."""
    app, client = team
    calls = []
    original = unstarted.busy_photos

    def observe(project):
        calls.append(threading.current_thread().name)
        return original(project)

    monkeypatch.setattr(unstarted, "busy_photos", observe)
    monkeypatch.setattr(decision_records.webhook_transport, "post", lambda *args, **kwargs: 204)
    with client:
        client.headers.update(login(client, "admin"))
        _, _, project = goodbad(app.state.core, client, "Idle")
        directory = store.v2_dir(project)
        with decision_records.connection(directory) as db:
            db.execute("insert into mes.hook values (1, '', '')")
            db.execute("insert into mes.notice_told(id,verdict,sure) values ('other-1',?,1)", (REVIEW,))
        time.sleep(10)
        for size in (0, 1, 100, 5000):
            for pid in range(size):
                unstarted.busy(project, "gone", pid)
            calls.clear()
            start, cpu, load = time.monotonic(), time.process_time(), os.getloadavg()[0]
            time.sleep(120)
            elapsed = time.monotonic() - start
            print("idle", size, elapsed, time.process_time() - cpu, load, os.getloadavg()[0],
                  {key: calls.count(key) for key in set(calls)}, flush=True)
            assert len(original(project)) == 0
            assert calls


def sample():
    data = io.BytesIO()
    Image.new("RGB", (32, 32), (90, 90, 90)).save(data, "PNG")
    return data.getvalue()


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def turns(monkeypatch):
    """Run the real delivery and copy turns by hand. Only the counter sees virtual seconds."""
    monkeypatch.setattr(decision_records, "dispatch", lambda app: None)
    monkeypatch.setattr(carried, "follow_up", lambda app: None)
    clock = Clock()
    monkeypatch.setattr(unstarted, "time", clock)
    return clock


@contextmanager
def locked(project, run):
    connect = sqlite3.connect
    with closing(connect(inspection.home(project) / run / "run.sqlite", timeout=10)) as db, pytest.MonkeyPatch.context() as patch:
        # Bound only incidental receipt waits. The comparison opens with timeout zero.
        def short(path, *args, **kwargs):
            if "run.sqlite" in str(path) and not args:
                kwargs["timeout"] = min(.2, kwargs.get("timeout", 5))
            return connect(path, *args, **kwargs)

        patch.setattr(sqlite3, "connect", short)
        db.execute("begin exclusive")
        try:
            yield
        finally:
            db.rollback()


@pytest.fixture
def photo(turns, floor, monkeypatch, request):
    human = getattr(request, "param", "human") == "human"
    if not human:
        stand_in(monkeypatch, model_pass)
        assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied("sorted")
    if human:
        floor.say(part, "OK")
    assert carried.idle(30)
    floor.check(part, PASS)
    receiver = Receiver(monkeypatch, floor.project)
    identifier = part.id + "-1"
    directory = receiver.directory
    decision_records.announce(directory, identifier)
    with decision_records.connection(directory) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
    return SimpleNamespace(floor=floor, project=floor.project, directory=directory, part=part, item=item,
                           key=identifier, clock=turns, receiver=receiver, lock=lambda: locked(floor.project, part.id),
                           heard=lambda: receiver.verdicts(part.run), files=lambda: floor.files(part.run))


@pytest.fixture
def told(photo):
    photo.receiver.deliver()
    assert photo.heard() == [PASS]
    return photo


def roll(site):
    notice_follow._seen.setdefault(str(site.directory), {}).pop("at", None)
    site.receiver.deliver()


def compare(site):
    live_copies.compare(site.project)
    live_copies.settle(site.project, wait=None, join=True)


def test_first_notice(photo):
    with photo.lock():
        for second in (0, 5, 10):
            photo.clock.now = second
            before = time.time()
            photo.receiver.deliver(due=True)
            if second < 10:
                assert photo.heard() == []
                with decision_records.connection(photo.directory) as db:
                    due, = db.execute("select due from mes.outbox").fetchone()
                assert before + 5 <= due <= time.time() + 5
        assert photo.heard() == [REVIEW]
        assert photo.receiver.sent[-1]["reasons"] == ["inspection_unavailable"]


def test_follow_without_a_copy_turn(told):
    with told.lock():
        roll(told)
        for second in (2, 4, 6, 8, 9.999, 10):
            told.clock.now = second
            told.receiver.deliver()
            assert told.heard() == ([PASS] if second < 10 else [PASS, REVIEW])
    for second in (11, 16, 20.999, 21):   # BF4: given again only after ten seconds of a free file
        told.clock.now = second
        roll(told)
        assert told.heard() == [PASS, REVIEW, PASS][:2 if second < 21 else 3]


def test_copy_without_a_notice_turn(told):
    with told.lock():
        compare(told)
        assert told.files() == [(1, PASS)]
        for second in (5, 10):
            told.clock.now = second
            live_copies.retry_waiting(told.project)
            live_copies.settle(told.project, wait=None, join=True)
            assert told.files() == [(1, PASS if second < 10 else REVIEW)]
    for second in (11, 16, 21):   # BF4: given again only after ten seconds of a free file
        told.clock.now = second
        live_copies.retry_waiting(told.project)
        live_copies.settle(told.project, wait=None, join=True)
        assert told.files() == [(1, REVIEW if second < 21 else PASS)]


def test_page_does_not_count_a_busy_look(told):
    with told.lock():
        for second in (0, 5, 10):
            told.clock.now = second
            rows = told.floor.api.get(told.floor.base + "/decisions").raise_for_status().json()["items"]
            row, = [row for row in rows if row["decisionId"] == told.key]
            assert row["verdict"] == REVIEW and row["handoutStop"]["code"] == record_recovery.UNAVAILABLE
        assert unstarted.busy_photos(told.project) == []
        assert told.files() == [(1, PASS)] and told.heard() == [PASS]


def test_shared_looks_and_restart(told):
    with told.lock():
        for start in (0, 9):
            if start:
                unstarted.forget(told.floor.api.app.state.core)
            for offset, count in ((0, 1), (.9, 1), (5, 2), (5.5, 2)):
                told.clock.now = start + offset
                if offset in (0, 5):
                    compare(told)
                else:
                    roll(told)
                assert unstarted._busy[str(told.directory)][(told.part.id, 1)] == [start, count, start + (count - 1) * 5]
                assert told.heard() == [PASS] and told.files() == [(1, PASS)]
        told.clock.now = 19
        roll(told)
        assert told.heard() == [PASS, REVIEW]
        compare(told)
        assert told.files() == [(1, REVIEW)]


@pytest.mark.usefixtures("opened_release")
def test_line_answer_and_notice_agree_with_locked_inspection(reviewers, line, monkeypatch):
    from backend.api.v2 import line_answers, line_inference

    api, _, base, project = reviewers
    _, resend = line
    # An inspection in the same project. The line record has its own identity.
    result = api.post(base + "/models/model/inspections/upload",
                      files=[("files", ("other.png", sample(), "image/png"))]).raise_for_status()
    run = result.json()["id"]
    terminal(api, base + "/inspections/" + run)
    receiver = Receiver(monkeypatch, project)
    # Unknown first answer makes a resend a non-pass without changing the stored pass.
    monkeypatch.setattr(line_answers, "first_answer", lambda item: None)
    decision_records.announce(receiver.directory, "line-pass")
    with locked(project, run):
        answer = decision_records._answered(receiver.directory, {"decisionId": "line-pass"})
        with decision_records.connection(receiver.directory) as db:
            stored = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
            assert stored["verdict"] == PASS and stored["source"] == "api"
        receiver.deliver()
        reply = resend().raise_for_status().json()
    assert [(n["verdict"], n["reasons"]) for n in (answer, receiver.sent[0], reply)] == [
        (REVIEW, [line_inference.STOP_UNCONFIRMED])] * 3
    assert not getattr(unstarted, "_busy", {}).get(str(receiver.directory))


@pytest.mark.parametrize("word,expected", [("NG", FAIL), (None, REVIEW)])
def test_record_changed_before_delivery(told, word, expected):
    told.floor.say(told.part, word)
    assert carried.idle(30)
    with told.lock():
        told.receiver.deliver()
    assert told.heard() == [PASS, expected]


def test_reject_of_same_picture(told):
    run, summary = told.floor.inspected()
    told.floor.say(SimpleNamespace(run=run, summary=summary, pid=1), "NG", told.floor.other, override=True)
    assert carried.idle(30)
    # The second photo's own notices have their own destination in a full queue.
    with decision_records.connection(told.directory) as db:
        db.execute("delete from mes.outbox where json_extract(body,'$.decisionId')<>?", (told.key,))
    with told.lock():
        roll(told)
        assert told.heard() == [PASS, REVIEW]


def test_lost_settings(told, monkeypatch):
    monkeypatch.setattr(pass_stops, "settings_read", lambda project: False)
    pass_stops.settings_round(told.project, start=True)
    assert pass_stops.settings_lost(told.project)
    with told.lock():
        roll(told)
    assert told.heard() == [PASS, REVIEW]


class Gap(AssertionError):
    """Only a measured deviation satisfies an expected failure."""


def require(actual, expected):
    if actual != expected:
        raise Gap((actual, expected))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("photo", ["model"], indirect=True)
@pytest.mark.parametrize("stop", ["release", "drift", "unlinked"])
def test_known_stop_during_busy(told, stop, monkeypatch):
    if stop == "release":
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
        reason = release_gate.AUTOMATIC_PASS_CODE
    elif stop == "drift":
        reason = "drift_hold"
        monkeypatch.setattr(drift_watch, "closed_since_intake", lambda *args, **kwargs: reason)
    else:
        reason = record_recovery.UNLINKED
        with decision_records.connection(told.directory) as db:
            db.execute("insert into mes.unlinked_words values(?,?,?,?,?,?)",
                       ("f" * 32 + "-1", "f" * 32, 1, "other.png", "picture", "2026-12-25T00:00:00+00:00"))
    assert decision_records._published(told.directory, told.item)["reasons"] == [reason]
    with told.lock():
        roll(told)
        compare(told)
        first = told.heard(), told.files()
        for second in (5, 10):
            told.clock.now = second
            roll(told)
            compare(told)
        assert told.heard() == [PASS, REVIEW] and told.files() == [(1, REVIEW)]
    assert told.receiver.sent[-1]["verdict"] == REVIEW
    print(stop, "first", first, "final reasons", told.receiver.sent[-1]["reasons"])
    require(first, ([PASS, REVIEW], [(1, REVIEW)]))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("photo", ["model"], indirect=True)
def test_old_model_pass_without_basis(told):
    with decision_records.connection(told.directory) as db:
        assert db.execute("update mes.decisions set body=json_remove(body,'$.passBasis') where id=?",
                          (told.key,)).rowcount == 1
    assert decision_records._published(told.directory, told.item)["verdict"] == PASS
    with told.lock():
        for second in (0, 5, 10, 60, 300):
            told.clock.now = second
            roll(told)
            compare(told)
            # The receiver and the folder agree at every look (BF2).
            assert (told.heard(), told.files()) == (([PASS], [(1, PASS)]) if second < 10 else ([PASS, REVIEW], [(1, REVIEW)]))
        print("old model", told.heard(), told.files(), len(unstarted.busy_photos(told.project)))
        require((told.heard(), told.files()), ([PASS, REVIEW], [(1, REVIEW)]))


def test_no_more_work_after_undo(told):
    with told.lock():
        roll(told)
    assert unstarted.busy_photos(told.project) == [told.key]
    told.floor.say(told.part, None)
    assert carried.idle(30)
    for _ in range(3):
        roll(told)
        live_copies.retry_waiting(told.project)
    assert told.heard() == [PASS, REVIEW]
    assert unstarted.busy_photos(told.project) == []  # the UI read for the revision cleared it


def test_no_more_work_after_record_disappears(told):
    with told.lock():
        roll(told)
    assert unstarted.busy_photos(told.project) == [told.key]
    with decision_records.connection(told.directory) as db:
        assert db.execute("delete from mes.decisions where id=?", (told.key,)).rowcount == 1
    for second in (5, 10, 300):
        told.clock.now = second
        roll(told)
        live_copies.retry_waiting(told.project)
    assert told.heard() == [PASS, REVIEW]
    require(unstarted.busy_photos(told.project), [])


def test_archive_and_delete(told):
    with told.lock():
        roll(told)
    assert unstarted.busy_photos(told.project) == [told.key]
    told.floor.api.post(told.part.run + "/archive", json={}).raise_for_status()
    roll(told)
    assert not unstarted.busy_photos(told.project)
    with told.lock():
        roll(told)
    assert unstarted.busy_photos(told.project) == [told.key]
    told.floor.api.delete(told.part.run).raise_for_status()
    roll(told)
    assert not unstarted.busy_photos(told.project)


def test_busy_then_missing(told):
    with told.lock():
        roll(told)
    file = inspection.home(told.project) / told.part.id / "run.sqlite"
    backup = file.with_name("saved.sqlite")
    file.rename(backup)
    try:
        roll(told)
        assert told.heard() == [PASS, REVIEW]
        assert unstarted.busy_photos(told.project) == [told.key]
    finally:
        backup.rename(file)


def five_minutes(site, busy_for):
    """One scheduled look every five logical seconds. Keep the same connection locked per interval."""
    before = len(site.heard())
    cycle = 300 if busy_for == 300 else 20
    for start in range(0, 300, cycle):
        with site.lock():
            for second in range(start, start + busy_for, 5):
                site.clock.now = second
                roll(site)
        for second in range(start + busy_for, start + cycle, 5):
            site.clock.now = second
            roll(site)
    heard = site.heard()[before:]
    for second in (300, 305, 310):   # BF4: the file is free for ten seconds before a pass is given again
        site.clock.now = second
        roll(site)
    print("five minutes", busy_for, len(heard), "including recovery", len(site.heard()) - before)
    return heard


@pytest.mark.parametrize("busy_for", [5, 300])
def test_five_minutes_external_writer(told, busy_for):
    heard = five_minutes(told, busy_for)
    if busy_for == 300:
        assert heard == [REVIEW] and told.heard() == [PASS, REVIEW, PASS]
    else:
        assert heard == ([] if hasattr(unstarted, "busy") else [REVIEW, PASS] * 15)


@pytest.mark.usefixtures("opened_release")
def test_five_minutes_running_watch(turns, watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("first.png", 190)
    end = time.monotonic() + 30
    while copies() != {PASS: ["first.png"]}:
        assert time.monotonic() < end
        time.sleep(.05)
    receiver = Receiver(monkeypatch, project)
    identifier = run.split("/")[-1]
    decision_records.announce(receiver.directory, identifier + "-1")
    receiver.deliver()
    assert receiver.verdicts(run) == [PASS]
    site = SimpleNamespace(clock=turns, receiver=receiver, directory=receiver.directory,
                           lock=lambda: locked(project, identifier), heard=lambda: receiver.verdicts(run))
    heard = five_minutes(site, 15)
    assert api.get(run).raise_for_status().json()["state"] == "running"
    # Decided for BF4: one correction while the file is written again and again, and one pass when that is over.
    require(heard, [REVIEW])
    require(site.heard(), [PASS, REVIEW, PASS])


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("photo", ["model"], indirect=True)
@pytest.mark.parametrize("checking", [False, True])
def test_brief_drift_silence(told, monkeypatch, checking):
    monkeypatch.setattr(evaluation_orientation, "checking", lambda project: checking)
    monkeypatch.setattr(drift_watch, "closed_since_intake", lambda *args, **kwargs: drift_watch.FAILED)
    key = drift_watch._folder_key(told.directory)
    monkeypatch.setitem(drift_watch._silent, key, 1)
    state = store.metadata(told.project)[0]
    assert drift_watch.momentary(state, drift_watch.FAILED)
    compare(told)
    roll(told)
    assert told.files() == [(1, PASS)] and told.heard() == [PASS]
    monkeypatch.setitem(drift_watch._silent, key, 2)
    compare(told)
    roll(told)
    assert told.files() == [(1, REVIEW)] and told.heard() == [PASS, REVIEW]


def test_orientation_comparison_reuses_the_answer_that_saw_the_writer(told, monkeypatch):
    monkeypatch.setattr(evaluation_orientation, "checking", lambda project: True)
    with told.lock():
        compare(told)
        assert told.files() == [(1, PASS)]
        with decision_records.connection(told.directory) as db:
            copy, = live_copies._listed(db, "run=?", (told.part.id,))
            assert live_copies._asked_again(told.project, db, copy, True) is None
        assert unstarted._busy[str(told.directory)][(told.part.id, 1)] == [0, 1, 0]


def test_notice_while_orientation_check_runs(told, monkeypatch):
    # More than a slow round's pages. Later rows are known reviews without surviving decision bodies.
    roll(told)
    with decision_records.connection(told.directory) as db:
        db.executemany("insert into mes.notice_told(id,verdict,sure) values (?, ?, 1)",
                       [(f"z{n:05}", REVIEW) for n in range(4999)])
        assert not db.execute("select 1 from mes.notice_look").fetchall()
    monkeypatch.setattr(evaluation_orientation, "checking", lambda project: True)
    with told.lock():
        for second in range(0, 21):
            told.clock.now = second
            if second % 5 == 0:
                compare(told)
            if second % 2 == 0:
                roll(told)
        assert told.files() == [(1, REVIEW)]
        assert unstarted._busy[str(told.directory)][(told.part.id, 1)][1] >= 3
        heard = told.heard()
        monkeypatch.setattr(evaluation_orientation, "checking", lambda project: False)
        roll(told)
        assert told.heard() == [PASS, REVIEW]
        require(heard, [PASS, REVIEW])


def test_reader_finishes_after_new_writer(told, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    read, resume = threading.Event(), threading.Event()
    clear = unstarted.not_busy

    def paused(project, run, pid):
        if run == told.part.id and not read.is_set():
            read.set()  # carried.follows has closed its connection
            assert resume.wait(30)
        clear(project, run, pid)

    monkeypatch.setattr(unstarted, "not_busy", paused)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(decision_records._stops, told.project, [dict(told.item)], {})
        try:
            assert read.wait(30)
            with told.lock():
                roll(told)
                assert unstarted.busy_photos(told.project) == [told.key]
                resume.set()
                future.result(timeout=30)
                for second in (5, 10):
                    told.clock.now = second
                    roll(told)
                by_ten = told.heard()
                told.clock.now = 15
                roll(told)
                assert told.heard() == [PASS, REVIEW]
                require(by_ten, [PASS, REVIEW])
        finally:
            resume.set()


def test_same_stops_answer_counts_once(told):
    with told.lock(), decision_records.connection(told.directory) as db:
        stops = pass_stops.Stops(told.project, store.metadata(told.project)[0], db)
        for second in (0, 5, 10):
            told.clock.now = second
            why = stops.reason(told.item)
            assert why == record_recovery.UNAVAILABLE and stops.momentary(told.item, why)
        assert unstarted._busy[str(told.directory)][(told.part.id, 1)] == [0, 1, 0]


@pytest.mark.parametrize("previous", [False, True])
def test_wall_clock_default_threads(floor, monkeypatch, previous):
    """A sample of the ordinary scheduler, including its phase offsets. No simulated time."""
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    assert carried.idle(30)
    receiver = Receiver(monkeypatch, floor.project)
    identifier = part.id + "-1"

    def wait_for(check):
        end = time.monotonic() + 60
        while not check():
            assert time.monotonic() < end, (receiver.verdicts(part.run), floor.files(part.run))
            time.sleep(.05)
        return time.monotonic()

    if previous:
        decision_records.announce(receiver.directory, identifier)
        wait_for(lambda: receiver.verdicts(part.run) == [PASS])
        wait_for(lambda: not receiver.queued())
    observed, original = [], unstarted.busy

    def look(project, run, pid):
        at = time.monotonic()
        kept = original(project, run, pid)
        if run == part.id:
            observed.append((at, threading.current_thread().name, kept))
        return kept

    monkeypatch.setattr(unstarted, "busy", look)
    with locked(floor.project, part.id):
        load = os.getloadavg()[0]
        if not previous:
            decision_records.announce(receiver.directory, identifier)
        wait_for(lambda: observed)
        start = observed[0][0]
        elapsed = {}

        def ended():
            if receiver.verdicts(part.run)[-1:] == [REVIEW]:
                elapsed.setdefault("notice", time.monotonic() - start)
            if floor.files(part.run) == [(1, REVIEW)]:
                elapsed.setdefault("copy", time.monotonic() - start)
            return len(elapsed) == 2

        wait_for(ended)
        print("real", previous, load, os.getloadavg()[0], elapsed,
              [(round(at - start, 2), thread, kept) for at, thread, kept in observed])
        assert min(elapsed.values()) >= 10
        assert receiver.verdicts(part.run) == ([PASS, REVIEW] if previous else [REVIEW])


@pytest.fixture
def request_fill(monkeypatch, request):
    """Only the request can finish this index. The previous background turn failed."""
    from backend.api.v2 import operation_trends as trends

    monkeypatch.setattr(trends, "_fill_step", lambda *_: None)
    site = request.getfixturevalue("photo")
    with decision_records.connection(site.directory) as db:
        assert trends.prepare(db, directory=site.directory) is None
        assert trends._fill_lookup(db)
        assert db.execute("update mes.trend_lookup_fill set last=0,done=0 where id=?",
                          (trends.LOOKUP_REVISION,)).rowcount == 1
    unstarted.say(site.directory, trends.FILLING, OSError("earlier fill failed"))
    assert unstarted.step_failed(site.directory, trends.FILLING)
    try:
        yield site
    finally:
        unstarted.works(site.directory, trends.FILLING)
        with decision_records.connection(site.directory) as db:
            assert trends._fill_lookup(db)  # the fixture closes by reading the list of inspections


@pytest.mark.parametrize("opening", ["never", "long", "short", "once-then-short", "once-then-long", "damaged"])
def test_fill_after_a_failed_step(request_fill, monkeypatch, opening):
    """Join 92. Exercise begin_complete through the page, including error translation."""
    from backend.api.v2 import operation_trends as trends

    site = request_fill
    absent = site.directory / "missing" / "records"
    damaged = site.directory / "damaged"
    damaged.write_bytes(b"not a ledger" * 100)
    attempts, errors = [], []
    clock = Clock()

    class SecondOpening(decision_records.record_wait.Ledger):
        def execute(self, sql, *args):
            if "mode=rw" not in str(args):
                return super().execute(sql, *args)
            attempts.append(clock.now)
            if opening == "never" or (opening.startswith("once-") and len(attempts) == 1):
                args = ((absent.as_uri() + "?mode=rw",),)
            if opening == "damaged":
                args = ((damaged.as_uri() + "?mode=rw",),)
            try:
                return super().execute(sql, *args)
            except sqlite3.DatabaseError as exc:
                errors.append(exc.sqlite_errorcode & 255)
                raise

    clock.sleep = lambda seconds: setattr(clock, "now", clock.now + seconds)
    monkeypatch.setattr(trends, "time", clock)
    monkeypatch.setattr(trends, "record_wait", SimpleNamespace(**{**vars(trends.record_wait), "Ledger": SecondOpening}))
    monkeypatch.setattr(trends.line_flights, "any_request", lambda: False)
    with monkeypatch.context() as attempt:
        if opening.endswith("long"):
            # One existing row exceeds the request's allowance. It opens but cannot help.
            attempt.setattr(trends, "FILL_CHUNK", 0)
        answer = site.floor.api.get(site.floor.base + "/operation-trends")
    failed = unstarted.step_failed(site.directory, trends.FILLING)
    body = answer.json()
    if opening == "never":
        assert len(attempts) > 2 and errors == [sqlite3.SQLITE_CANTOPEN] * len(attempts)
        assert attempts[-1] + trends.FILL_HOLD < trends.FILL_SECONDS <= attempts[-1] + trends.FILL_HOLD + trends.FILL_PAUSE
        assert clock.now == pytest.approx(trends.FILL_SECONDS)
        assert failed and (answer.status_code, body["code"]) == (503, "record_file_unreadable"), body
    elif opening == "damaged":
        assert attempts == [0] and errors == [sqlite3.SQLITE_NOTADB]
        assert failed and (answer.status_code, body["code"]) == (503, "record_file_unreadable"), body
        assert "백업" in body["message"]
    else:
        first_shut = opening.startswith("once-")
        assert errors == ([sqlite3.SQLITE_CANTOPEN] if first_shut else [])
        assert attempts == ([0, trends.FILL_PAUSE] if first_shut else [0])
        assert clock.now == pytest.approx(len(attempts) * trends.FILL_PAUSE)
        if opening.endswith("long"):
            assert failed and (answer.status_code, body["code"]) == (503, "storage_unavailable"), body
            assert body["message"] == trends.UNPREPARED
        else:
            assert not failed and answer.status_code == 200 and body["preparing"] is None, body
            assert len(body["days"]) == 30


def withdrawn(site):
    # Two independent writers with no observation in the gap.
    for times in ((0, 5), (10,)):
        with site.lock():
            for second in times:
                site.clock.now = second
                roll(site)
                compare(site)
                assert site.heard() == ([PASS] if second < 10 else [PASS, REVIEW])
                assert site.files() == [(1, PASS if second < 10 else REVIEW)]
    site.clock.now = 11
    roll(site)
    # The lock also prevented recording the withdrawal. Retry its receipt before testing recovery.
    live_copies.settle(site.project, retry=True, wait=None, join=True)
    compare(site)
    assert site.heard() == [PASS, REVIEW] and site.files() == [(1, REVIEW)]


def test_repeated_short_recoveries(told):
    withdrawn(told)
    for start in (11, 21, 31):
        told.clock.now = start + 9.999
        with told.lock():
            roll(told)
        told.clock.now = start + 10
        compare(told)
        roll(told)
        assert told.heard() == [PASS, REVIEW] and told.files() == [(1, REVIEW)]
    told.clock.now = 51
    roll(told)
    compare(told)
    assert told.heard() == [PASS, REVIEW, PASS] and told.files() == [(1, PASS)]


def test_restart_during_recovery(told):
    withdrawn(told)
    told.clock.now = 12
    unstarted.forget(told.floor.api.app.state.core)
    assert not unstarted.busy_photos(told.project)
    roll(told)
    compare(told)
    assert told.heard() == [PASS, REVIEW, PASS] and told.files() == [(1, PASS)]


def test_copy_without_receiver(turns, floor):
    part = floor.copied("sorted")
    floor.say(part, "OK")
    assert carried.idle(30)
    floor.check(part, PASS)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        assert not db.execute("select 1 from mes.hook").fetchall()
    with locked(floor.project, part.id):
        for second in (0, 5, 10):
            turns.now = second
            compare(floor)
            assert floor.files(part.run) == [(1, PASS if second < 10 else REVIEW)]
    for second in (11, 20.999, 21):
        turns.now = second
        live_copies.settle(floor.project, retry=True, wait=None, join=True)
        compare(floor)
        assert floor.files(part.run) == [(1, REVIEW if second < 21 else PASS)]


def test_decision_removed_under_lock(told):
    with told.lock():
        roll(told)
        assert unstarted.busy_photos(told.project) == [told.key]
        with decision_records.connection(told.directory) as db:
            assert db.execute("delete from mes.decisions where id=?", (told.key,)).rowcount == 1
        roll(told)
        live_copies.retry_waiting(told.project)
        assert not unstarted.busy_photos(told.project)
        assert told.heard() == [PASS, REVIEW]


@pytest.mark.usefixtures("opened_release")
def test_project_removed_under_lock(team, turns, monkeypatch):
    app, api = team
    with api:
        api.headers.update(login(api, "admin"))
        _, base, project = goodbad(app.state.core, api, "삭제")
        stand_in(monkeypatch, model_pass)
        assert allow_exception(api, base).status_code == 200
        response = api.post(base + "/models/model/inspections/upload",
                            files=[("files", ("part.png", sample(), "image/png"))]).raise_for_status()
        run = response.json()["id"]
        terminal(api, base + "/inspections/" + run)
        assert carried.idle(30)
        key = run + "-1"
        receiver = Receiver(monkeypatch, project)
        decision_records.announce(receiver.directory, key)
        receiver.deliver()
        assert [item["verdict"] for item in receiver.sent] == [PASS]
        with locked(project, run):
            roll(SimpleNamespace(receiver=receiver, directory=receiver.directory))
            assert unstarted.busy_photos(project) == [key]
            shown = api.get(base + "/removal-holds?includeProject=true").raise_for_status().json()
            result = api.delete(base, params=dict(
                expectedName=shown["name"], expectedPhotos=shown["photos"], expectedModels=shown["models"],
                expectedExcluded=shown["excluded"], expectedHolds=json.dumps(shown["holds"]),
                expectedUndeliveredCorrections=json.dumps(shown["undeliveredCorrections"]),
                expectedCorrectionIds=json.dumps(shown["correctionIds"], separators=(",", ":"))))
            assert result.status_code == 200, result.text
            assert str(receiver.directory) not in unstarted._busy
        for resource in ("/operation-day", "/decisions"):
            response = api.get(base + resource)
            assert (response.status_code, response.json()["code"]) == (404, "not_found"), response.text


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("photo", ["model"], indirect=True)
def test_person_passes_during_recovery(told):
    withdrawn(told)
    told.clock.now = 12
    told.floor.say(told.part, "OK", override=True)
    assert carried.idle(30)
    for second in (12, 21):
        told.clock.now = second
        roll(told)
        compare(told)
        assert told.heard() == [PASS, REVIEW, REVIEW, PASS][:3 if second == 12 else 4]
        assert told.files() == [(1, told.heard()[-1])]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.xfail(strict=True, raises=Gap, reason="BF9 a writer seen on a second photo does not restart recovery")
def test_writer_seen_by_another_photo_restarts_recovery(turns, floor, monkeypatch):
    """The two passes belong to one inspection and one SQLite file."""
    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    other = io.BytesIO()
    Image.new("RGB", (32, 32), (180, 180, 180)).save(other, "PNG")
    sent = floor.api.post(floor.base + "/models/model/inspections/upload",
                          files=[("files", ("first.png", sample(), "image/png")),
                                 ("files", ("second.png", other.getvalue(), "image/png"))]).raise_for_status()
    run = sent.json()["id"]
    path = floor.base + "/inspections/" + run
    terminal(floor.api, path)
    assert carried.idle(30)
    receiver = Receiver(monkeypatch, floor.project)
    site = SimpleNamespace(receiver=receiver, directory=receiver.directory)
    first, second = run + "-1", run + "-2"
    with decision_records.connection(site.directory) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (second,)).fetchone()[0])
    assert decision_records._published(site.directory, item)["verdict"] == PASS
    decision_records.announce(site.directory, first)
    receiver.deliver()
    assert receiver.verdicts(path) == [PASS]
    with locked(floor.project, run):
        for second_at in (0, 5, 10):
            turns.now = second_at
            roll(site)
    assert receiver.verdicts(path) == [PASS, REVIEW]
    turns.now = 11
    roll(site)
    turns.now = 20
    with locked(floor.project, run):
        assert decision_records._published(site.directory, item) is None
        assert set(unstarted.busy_photos(floor.project)) == {first, second}
    turns.now = 21
    roll(site)
    early = receiver.verdicts(path)
    turns.now = 31
    roll(site)
    assert receiver.verdicts(path) == [PASS, REVIEW, PASS]
    require(early, [PASS, REVIEW])


@pytest.mark.xfail(strict=True, raises=Gap, reason="BF7 a fresh publication skips the recovery wait")
def test_publications_during_recovery(told, monkeypatch):
    """At publication a consumer can pick up a file even if the next comparison moves it."""
    withdrawn(told)
    told.clock.now = 12
    site = told.floor
    rows = site.api.get(site.base + "/decisions").raise_for_status().json()["items"]
    record, = [row for row in rows if row["decisionId"] == told.key]
    assert record["verdict"] == REVIEW and record["handoutStop"]["code"] == record_recovery.UNAVAILABLE
    photo, = site.api.get(told.part.run + "/photos").raise_for_status().json()["items"]
    visible, show = [], live_copies.show

    def observe(output_fd, folder, stage, snapshot, *args, **kwargs):
        show(output_fd, folder, stage, snapshot, *args, **kwargs)
        visible.extend(path.parent.name for path in (site.out / snapshot).glob("*/*") if path.is_file())

    monkeypatch.setattr(live_copies, "show", observe)
    receipt = site.api.post(told.part.run + "/copy", json={"folder": "sorted"}).raise_for_status().json()
    assert len(visible) == 1 and receipt["copied"] == {visible[0]: 1}
    assert unstarted.unsteady(told.project, told.part.id, 1) and told.heard() == [PASS, REVIEW]
    shown = photo["decision"] or photo["verdict"]
    print("recovery", shown, visible, receipt["copied"], told.files())
    require((shown, visible), ("REVIEW", [REVIEW]))


@pytest.mark.xfail(strict=True, raises=Gap, reason="BF9 a writer seen on the page does not restart recovery")
def test_busy_page_during_recovery(told):
    withdrawn(told)
    told.clock.now = 20
    with told.lock():
        rows = told.floor.api.get(told.floor.base + "/decisions").raise_for_status().json()["items"]
        row, = [entry for entry in rows if entry["decisionId"] == told.key]
        assert row["verdict"] == REVIEW and row["handoutStop"]["code"] == record_recovery.UNAVAILABLE
    told.clock.now = 21
    roll(told)
    compare(told)
    early = told.heard(), told.files()
    told.clock.now = 31
    roll(told)
    compare(told)
    assert told.heard() == [PASS, REVIEW, PASS] and told.files() == [(1, PASS)]
    require(early, ([PASS, REVIEW], [(1, REVIEW)]))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("photo", ["model"], indirect=True)
@pytest.mark.parametrize("ground", ["release", "reject", "drift"])
def test_independent_stop_during_recount(told, monkeypatch, ground):
    from backend.api.v2 import field_evidence

    def asked():
        with decision_records.connection(told.directory) as db:
            stops = pass_stops.Stops(told.project, store.metadata(told.project)[0], db)
            why = stops.reason(told.item)
            return why, stops.momentary(told.item, why)

    # Isolate the condition here. A real pending count is exercised below.
    from dataclasses import replace
    monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(
        replace(one, ask=lambda stops, given: field_evidence.CHECK_RUNNING) if one.name == "field_evidence" else one
        for one in pass_stops.CONDITIONS))
    assert asked() == (field_evidence.CHECK_RUNNING, True)
    if ground == "drift":
        monkeypatch.setattr(drift_watch, "closed_since_intake", lambda *args, **kwargs: "drift_hold")
    else:
        monkeypatch.setattr(drift_watch, "closed_since_intake", lambda *args, **kwargs: drift_watch.FAILED)
        monkeypatch.setitem(drift_watch._silent, drift_watch._folder_key(told.directory), 1)
        assert asked() == (drift_watch.FAILED, True)
        if ground == "release":
            monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
        else:
            run, summary = told.floor.inspected()
            told.floor.say(SimpleNamespace(run=run, summary=summary, pid=1), "NG", told.floor.other, override=True)
            assert carried.idle(30)
    reason, moment = asked()
    assert reason not in (None, drift_watch.FAILED, field_evidence.CHECK_RUNNING) and not moment
    compare(told)
    roll(told)
    assert told.heard() == [PASS, REVIEW] and told.files() == [(1, REVIEW)]


@pytest.mark.usefixtures("opened_release")
def test_line_refusal_beside_silent_watch(turns, reviewers, line, monkeypatch):
    from backend.api.v2 import line_answers, line_inference

    project = reviewers[-1]
    receiver = Receiver(monkeypatch, project)
    with decision_records.connection(receiver.directory) as db:
        item = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
    assert decision_records._published(receiver.directory, item)["verdict"] == PASS
    monkeypatch.setattr(drift_watch, "closed_since_intake", lambda *args, **kwargs: drift_watch.FAILED)
    monkeypatch.setitem(drift_watch._silent, drift_watch._folder_key(receiver.directory), 1)
    with decision_records.connection(receiver.directory) as db:
        stops = pass_stops.Stops(project, store.metadata(project)[0], db)
        why = stops.reason(item)
        assert why == drift_watch.FAILED and stops.momentary(item, why)
    monkeypatch.setattr(line_answers, "first_answer", lambda _: None)
    decision_records.announce(receiver.directory, "line-pass")
    receiver.deliver()
    assert [(one["verdict"], one["reasons"]) for one in receiver.sent] == [
        (REVIEW, [line_inference.STOP_UNCONFIRMED])]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("photo", ["model"], indirect=True)
@pytest.mark.xfail(strict=True, raises=Gap, reason="BF8 the notice loop skips independent stops during a recount")
def test_follow_when_a_new_setting_starts_a_recount(told, monkeypatch):
    """A real pending count in a small ledger. Pause only the worker that would finish it."""
    from backend.api.v2 import field_evidence, field_reviews

    run, summary = told.floor.inspected("another.png", 108)
    told.floor.say(SimpleNamespace(run=run, summary=summary, pid=1), "NG", override=True)
    assert carried.idle(30)
    # The stand-in gives no measured score. Give the other photo a real sample assignment.
    with decision_records.connection(told.directory) as db:
        key = run.rsplit("/", 1)[1] + "-1"
        other = json.loads(db.execute("select body from mes.decisions where id=?", (key,)).fetchone()[0])
        config = field_evidence.configuration("model", dict(independentDefects=12, independentMisses=0,
            missRateUpper95=None, threshold=.8, reason="miss_bound_exceeded"), {"fieldAuditPercent": 100})
        other["fieldAssignment"] = field_evidence.assign(db, config, other["photoHash"], None, other["runId"],
                                                        None, False, False, photo_score=.1)
        assert field_evidence.complete(other["fieldAssignment"])
        decision_records.save(db, other)
        assert db.execute(f"select 1 from mes.decisions where id=? and {field_reviews._judged()}", (key,)).fetchone()
    for _ in range(5):
        roll(told)
    assert told.heard() == [PASS] and not told.receiver.queued()
    monkeypatch.setattr(field_reviews, "INLINE", 0)
    monkeypatch.setattr(field_reviews, "_go_on", lambda db: None)
    with field_reviews.transaction(told.project) as state:
        state["secondCheckPercent"] = 100
    with decision_records.connection(told.directory) as db:
        assert field_reviews.recounting(db)
        assert notice_follow._place(told.directory, db)["change"]
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    assert decision_records._published(told.directory, told.item)["reasons"] == [release_gate.AUTOMATIC_PASS_CODE]
    compare(told)
    assert told.files() == [(1, REVIEW)]
    for second in (0, 5, 10, 15, 60):
        told.clock.now = second
        roll(told)
    during = told.heard()
    with store.project_lock(told.project), decision_records.connection(told.directory) as db:
        assert field_reviews.recounting(db)
        field_reviews.sync(db, store.metadata(told.project)[0], verify=True)
        assert not field_reviews.recounting(db)
    roll(told)
    assert told.heard() == [PASS, REVIEW]
    require(during, [PASS, REVIEW])


def test_copy_recovers_first_among_many_told_photos(told):
    withdrawn(told)
    with decision_records.connection(told.directory) as db:
        db.executemany("insert into mes.notice_told(id,verdict,sure) values (?,?,1)",
                       [(f"z{n:05}", REVIEW) for n in range(4999)])
        assert not db.execute("select 1 from mes.notice_look").fetchall()
    told.clock.now = 19
    roll(told)
    assert told.heard() == [PASS, REVIEW]
    assert notice_follow._seen[str(told.directory)]["roll"].startswith("z")
    told.clock.now = 21
    compare(told)
    assert told.files() == [(1, PASS)]
    for turn in range(1, 103):
        told.clock.now = 19 + 2 * turn
        roll(told)
        if told.heard()[-1] == PASS:
            break
    print("recovery among 5000", turn, told.clock.now)
    assert told.heard() == [PASS, REVIEW, PASS] and turn <= 101
