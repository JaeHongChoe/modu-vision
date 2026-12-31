"""What leaves the shared cards leaves at one place, and it checks there: the inputs, the clock, and who had asked before."""
import asyncio
import json
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    alert_mail, at_rest, decision_records, drift_gate, field_evidence, held_now, operation_trends, paging, photo_pages, record_wait,
    shared_cards, store, unstarted,
)
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_home_under_load_2026_12_30 import in_threads, until

LONG = 120


@pytest.fixture
def case(server, monkeypatch):  # noqa: F811
    app, api = server
    project = project_of(app, create(api, "old"))
    shared_cards.forget()
    clock = at_rest.now
    monkeypatch.setattr(at_rest, "now", lambda: clock() + 3 * 10**9)   # the files were left alone for three seconds

    def page():
        return shared_cards.Page(SimpleNamespace(app=app, state=SimpleNamespace(team_actor=None)), "home", LONG, LONG)
    yield SimpleNamespace(project=project, directory=store.v2_dir(project), page=page, api=api)
    shared_cards.forget()


@pytest.fixture
def clock(monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(shared_cards, "time", SimpleNamespace(time=lambda: now[0], monotonic=time.monotonic))
    return now


@pytest.mark.parametrize("passes", (False, True))
def test_who_asked_before_an_answer_that_is_not_kept_takes_it_until_its_moment(case, clock, passes):
    deadline, order, go = clock[0] + 10, [], threading.Event()

    def compute():
        order.append(threading.get_ident())
        shared_cards.not_kept()
        reason = field_evidence.stop_reason([dict(pendingDeadline=deadline)], .05, clock[0])
        if len(order) == 1:
            assert go.wait(LONG)
        elif len(order) == 2:   # one of the two that waited computes, and the other one waits for it
            until(lambda: len(shared_cards._guard._waiters) == 1)
            if passes:
                clock[0] = deadline
        return reason

    def ask():
        return case.page().ask(case.project, compute)
    first = in_threads([ask])
    until(lambda: order)
    others = in_threads([ask] * 2)
    until(lambda: len(shared_cards._guard._waiters) == 2)
    go.set()
    assert first() == [(None, True)]
    answers = sorted(others(), key=str)
    if passes:
        assert answers == [("overdue_audit", True), (None, True)] and len(order) == 3
    else:
        assert answers == [(None, False), (None, True)] and len(order) == 2
    assert case.page().ask(case.project, compute)[1]   # and nothing was kept


@pytest.mark.parametrize("behind", ("another page", "other projects"))
def test_a_page_that_waits_for_others_keeps_its_wait_for_the_files(case, monkeypatch, behind):
    """A page waits for the files of one project for a second and a half. The time in which it waits for a computation that somebody
    else makes is none of it: else it finds the ledger of an inspection that writes busy at the first try."""
    monkeypatch.setattr(record_wait, "PROJECT_SECONDS", 2.)
    monkeypatch.setattr(record_wait, "PAGE_SECONDS", 60.)
    go, began, left = threading.Event(), [], []

    def ask():
        with record_wait.reading(dict(type="http", path="/api/v2/home", query_string=b"", headers=[])):
            record_wait.seconds(case.directory, 15)   # the settings were read before
            page = case.page()
            began.append(threading.get_ident())
            return page.ask(case.project, lambda: left.append(record_wait.seconds(case.directory, 15)))
    if behind == "another page":
        def first():
            return case.page().ask(case.project, lambda: (began.append(0), shared_cards.not_kept(), go.wait(LONG)))
        other = in_threads([first])
        until(lambda: began)
    else:
        for _ in range(shared_cards.AT_ONCE):
            shared_cards._turns.acquire()
    try:
        mine = in_threads([ask])
        until(lambda: threading.get_ident() not in began and any(began))
        time.sleep(1.5)
        assert not left
    finally:
        go.set()
        if behind == "other projects":
            for _ in range(shared_cards.AT_ONCE):
                shared_cards._turns.release()
    mine()
    if behind == "another page":
        other()
    assert left[0] > 1.2


def test_an_answer_ends_with_the_clock_alone(case, clock):
    """A sample drawn ahead of the clock counts as overdue until the clock has come near its draw."""
    source = dict(pendingSince=clock[0] + field_evidence.CLOCK_SLACK + 5, pendingDeadline=clock[0] + 86400)

    def ask():
        return case.page().ask(case.project, lambda: field_evidence.stop_reason([source], .05, clock[0]))
    assert ask() == ("overdue_audit", True) and ask() == ("overdue_audit", False)
    clock[0] += 4
    assert ask() == ("overdue_audit", False)
    clock[0] += 1
    assert ask() == (None, True) and ask() == (None, False)
    clock[0] -= 1   # a clock that was set back does not lengthen anything
    assert ask() == ("overdue_audit", True)


def test_a_look_that_is_renewed_speaks_on_and_one_that_is_not_ends(case, monkeypatch):
    now = [time.monotonic()]
    monkeypatch.setattr(drift_gate, "time", SimpleNamespace(monotonic=lambda: now[0]))
    number = drift_gate.number(case.directory)
    drift_gate.finish(case.directory, number, "m", now[0], ledger=("a", 1), basis="b", confirmed=[], at="")

    def ask():
        return case.page().ask(case.project, lambda: drift_gate.looking(drift_gate.read(case.directory)))
    assert ask() == (True, True) and ask() == (True, False)
    now[0] += drift_gate.STALL - 1
    drift_gate.refresh(case.directory, now[0], number)
    now[0] += drift_gate.STALL - 1
    assert ask() == (True, False)
    now[0] += 2
    assert ask() == (False, True) and ask() == (False, False)
    drift_gate.refresh(case.directory, now[0], number)   # and an answer from the silence ends when the watch speaks again
    assert ask() == (True, True)


def test_what_is_written_while_it_is_computed_is_neither_kept_nor_given_on(case):
    go, order = threading.Event(), []
    settings = Path(case.project["project_dir"]) / "labelsets.json"

    was = settings.read_text(encoding="utf-8")

    def compute():
        order.append(settings.read_text(encoding="utf-8"))
        if len(order) == 1:
            assert go.wait(LONG)
            settings.write_text("[]", encoding="utf-8")
        return order[-1]

    def ask():
        return case.page().ask(case.project, compute)
    first = in_threads([ask])
    until(lambda: order)
    second = in_threads([ask])
    until(lambda: shared_cards._guard._waiters)
    go.set()
    assert first() == [(was, True)] and second() == [("[]", True)] and was != "[]"


@pytest.mark.parametrize("ends", (True, False))
def test_a_page_is_made_again_when_the_moment_of_one_project_comes_meanwhile(clock, ends):
    request, made = SimpleNamespace(app=None, state=SimpleNamespace(team_actor=None)), []

    def compute():
        made.append(clock[0])
        shared_cards.until(clock[0] + 1)
        if ends or len(made) == 1:
            clock[0] += 1
        return clock[0]
    if ends:   # it never ends: nothing that is over is given away
        with pytest.raises(shared_cards.ApiV2Error) as refused:
            shared_cards.one_answer(request, "q", LONG, compute)
        assert (refused.value.status, refused.value.code) == (503, "page_not_in_time") and len(made) == shared_cards.ROUNDS
    else:
        assert shared_cards.one_answer(request, "q", LONG, compute) == made[1] and len(made) == 2
    assert not shared_cards._answers


@pytest.mark.parametrize("after", (19 * 10**8, 2 * 10**9, 2 * 10**9 + 1, 3 * 10**9))
def test_a_file_clock_of_two_seconds_shows_every_later_write(case, monkeypatch, after):
    """The bound of the installation. The first page looks ``after`` the write, and the same size is written right then."""
    file, mark, tick = Path(case.project["project_dir"]) / "project.json", at_rest.mark, 2 * 10**9
    start = (time.time_ns() // tick + 1) * tick
    written, now = [start], [start + after]

    def coarse(path):
        found = mark(path)
        stamp = written[0] // tick * tick
        return (*found[:3], stamp, stamp) if found and Path(path) == file else found
    monkeypatch.setattr(at_rest, "mark", coarse)
    monkeypatch.setattr(at_rest, "now", lambda: now[0])
    paging._manifests.clear()

    def name():
        rows = case.api.get("/api/v2/projects?limit=500").raise_for_status().json()["items"]
        return next(row["name"] for row in rows if row["id"] == case.project["id"])
    assert name() == "old" and name() == "old"
    assert (case.project["project_dir"] in paging._manifests) == (after > tick)
    file.write_bytes(file.read_bytes().replace(b'"old"', b'"new"'))
    written[0] = now[0]
    assert name() == "new"
    now[0] += 5 * 10**9
    assert name() == "new"


def test_a_commit_in_the_log_alone_is_another_state_wherever_a_store_is_asked(case, monkeypatch):
    monkeypatch.setattr(unstarted, "SETTLED", 0)
    with decision_records.connection(case.directory):
        pass
    ledger, catalogue = case.directory / decision_records.FILE, case.directory / "catalog.sqlite"
    asked = dict(
        catalogue=(catalogue, (lambda: at_rest.records(case.directory), lambda: at_rest.everything(case.directory),
                               lambda: store.catalogue_mark(case.project), lambda: unstarted.catalogue_state(case.project),
                               lambda: decision_records._files_now(case.directory))),
        ledger=(ledger, (lambda: at_rest.records(case.directory), lambda: operation_trends._ledger_stamp(ledger),
                         lambda: unstarted._stamp(ledger), lambda: decision_records._files_now(case.directory),
                         lambda: held_now.Moment._written(SimpleNamespace(project=case.project)))))
    for path, marks in asked.values():
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("pragma journal_mode=wal").fetchone() == ("wal",)
            db.execute("pragma wal_autocheckpoint=0")
            db.execute("create table beside(x)")
            db.commit()
            db.execute("pragma wal_checkpoint(truncate)")
            before, file = [mark() for mark in marks], at_rest.mark(path)
            assert before == [mark() for mark in marks] and None not in before
            db.execute("insert into beside values(1)")
            db.commit()
            assert at_rest.mark(path) == file
            assert not [i for i, mark in enumerate(marks) if mark() == before[i]]


def test_an_empty_log_is_like_none(tmp_path):
    path = tmp_path / "a.sqlite"
    assert at_rest.store_mark(path) is None
    path.write_bytes(b"x")
    alone = at_rest.store_mark(path)
    log = tmp_path / "a.sqlite-wal"
    log.touch()
    assert at_rest.store_mark(path) == alone
    log.write_bytes(b"x")
    assert at_rest.store_mark(path) != alone


@pytest.mark.parametrize("comes", (False, True))
def test_a_page_waits_for_a_place_no_longer_than_it_has(monkeypatch, comes):
    monkeypatch.setattr(record_wait, "PAGE_SECONDS", LONG if comes else .2)
    sent, served = [], []

    async def run():
        scope = dict(type="http", method="GET", path="/api/v2/home", headers=[], query_string=b"")
        room = asyncio.Semaphore(1)
        record_wait._rooms[asyncio.get_running_loop()] = {scope["path"]: room}
        await room.acquire()   # somebody computes and does not come to an end

        async def app(*_):
            served.append(True)

        async def send(message):
            sent.append(message)

        async def receive():
            await asyncio.Event().wait()
        with record_wait.reading(scope) as page:
            answer = asyncio.create_task(page.answer(app, scope, receive, send))
            if comes:
                await asyncio.sleep(0)
                room.release()
            await asyncio.wait_for(answer, LONG)
        if not comes:
            assert room.locked()
            room.release()
        assert not room.locked()   # no place is lost
    asyncio.run(run())
    if comes:
        assert served and not sent
    else:
        assert not served and sent[0]["status"] == 503
        told = json.loads(sent[1]["body"])   # which says nothing of the records of any project
        assert told["code"] == "page_not_in_time" and told["message"] != held_now.PREPARING


def test_a_round_that_fails_forgets_what_was_found_before(case, monkeypatch):
    """The project gets back to the very state in which a round once found nothing to do. The failed round in between may have
    left something undone, so that state is looked at again."""
    with decision_records.connection(case.directory):
        pass
    calls, rest, broken = Counter(), at_rest.Resting(), []

    def deliver(*_):
        calls["all"] += 1
        if broken:
            raise sqlite3.OperationalError("disk I/O error")
        return True
    monkeypatch.setattr(alert_mail, "deliver", deliver)

    def round_():
        alert_mail._dispatch_file(case.directory / decision_records.FILE, None, rest)
        return calls["all"]
    assert round_() == 1 and round_() == 1   # it rests
    with monkeypatch.context() as other:   # nothing but the memory of the service changes, so the same state can come back
        other.setitem(unstarted._inspections, str(case.directory), {"run": "2026-12-31T00:00:00+00:00"})
        broken.append(True)
        assert round_() == 2
    broken.clear()
    assert round_() == 3 and round_() == 3


def test_the_card_connection_sees_a_store_that_was_exchanged(case):
    project = store.ListedProject(case.project, Path(case.project["project_dir"]))
    with photo_pages.card(project):
        with photo_pages.connection(project) as db:
            first = db
        with photo_pages.connection(project) as db:
            assert db is first
        with closing(sqlite3.connect(case.directory / "catalog.sqlite")) as other:
            other.execute("create table beside(x)")
            other.commit()
        with photo_pages.connection(project) as db:
            assert db is not first
