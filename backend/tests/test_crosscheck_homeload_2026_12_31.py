"""Read a second time without another project write. Only a wrong answer is an expected failure."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3
from threading import Event
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    access, alert_mail, at_rest, decision_records, drift_gate, drift_watch, field_evidence,
    operations_status, paging, routes, shared_cards, store, unstarted,
)
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_listed_between_questions_2026_12_30 import renamed


class WrongAnswer(AssertionError):
    pass


def expect(actual, wanted):
    if actual != wanted:
        raise WrongAnswer((actual, wanted))


@pytest.fixture
def case(server, monkeypatch, request):  # noqa: F811
    app, api = server
    project = project_of(app, create(api, request.node.name.split("_")[1]))
    shared_cards.forget()
    # Model a pause of three seconds before sampling the files. Keep the shipped settlement threshold.
    clock = at_rest.now
    monkeypatch.setattr(at_rest, "now", lambda: clock() + 3_000_000_000)

    def page(actor=None, kind="home"):
        req = SimpleNamespace(app=app, state=SimpleNamespace(team_actor=actor))
        return shared_cards.Page(req, kind, 120, 120)

    yield project, page, api
    shared_cards.forget()


def test_daily_alert_survives_two_quiet_rounds(case, monkeypatch):
    project, _, _ = case
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'unused','fixture')")
    monkeypatch.setattr(operations_status, "daily_rejections", lambda *_: (date(2026, 12, 31), "확인"))
    monkeypatch.setattr(operations_status, "storage_issues", lambda *a, **kw: [])
    step = "Inspection input status unavailable"
    waits = []
    try:
        for _ in range(2):
            with unstarted.logged(directory, step):
                waits.append(operations_status.queue_alerts(project))
        with decision_records.connection(directory) as db:
            sent = db.execute("select count(*) from mes.outbox where json_extract(body,'$.type')='daily_rejections'").fetchone()
            days = db.execute("select count(*) from mes.reject_alerts where channel='hook'").fetchone()
        expect((sent, days, waits), ((1,), (1,), [False, False]))
    finally:
        unstarted.works(directory, step)


def member(name):
    return dict(id=name, username=name, administrator=False)


def test_hl2_promotion_between_access_and_file_sample(case, monkeypatch):
    project, page, _ = case
    with store.transaction(project) as state:
        state.update(projectRoles={"a": "viewer", "b": "viewer"})
    first = page(member("a"), "projects")
    rights = first._rights

    def promote(p):
        before = rights(p)
        with store.transaction(p) as state:
            state["projectRoles"]["a"] = "manager"
        return before

    monkeypatch.setattr(first, "_rights", promote)

    def read(p):
        return p.ask(project, lambda: routes._list_card(p.request, project, p.actor))[0]

    read(first)
    other = page(member("b"), "projects")
    assert routes._list_card(other.request, project, other.actor)["access"]["role"] == "viewer"
    expect(read(other)["access"]["role"], "viewer")


def test_hl3_waiter_after_the_audit_deadline(case, monkeypatch):
    project, page, _ = case
    deadline = time.time() + 10
    now = [deadline - 1]
    monkeypatch.setattr(shared_cards, "time", SimpleNamespace(time=lambda: now[0], monotonic=time.monotonic))
    ready, waiting = Event(), Event()
    wait = shared_cards._guard.wait

    def arrived(*args):
        waiting.set()
        return wait(*args)

    monkeypatch.setattr(shared_cards._guard, "wait", arrived)

    def read():
        return field_evidence.stop_reason([dict(pendingDeadline=deadline)], .05, now[0])

    def later():
        waiting.set()
        return read()

    def early():
        reason = read()
        assert reason is None
        ready.set()
        assert waiting.wait(10)
        return reason

    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(page().ask, project, early)
        assert ready.wait(10)
        now[0] = deadline + 1
        answer, _ = page().ask(project, later)
        first.result(timeout=10)
    assert read() == "overdue_audit"
    expect(answer, "overdue_audit")


def test_hl4_rename_after_manifest_read(case, monkeypatch):
    project, _, api = case
    load, folder = paging._load, Path(project["project_dir"])
    changed = []

    def interrupted(path, listed):
        value = load(path, listed)
        if path == folder and not changed:
            renamed(path, "변경 후")
            changed.append(True)
        return value

    def name():
        rows = api.get("/api/v2/projects?limit=500").raise_for_status().json()["items"]
        return next(row["name"] for row in rows if row["id"] == project["id"])

    monkeypatch.setattr(paging, "_load", interrupted)
    name()
    assert changed and "변경 후" in (folder / "project.json").read_text(encoding="utf-8")
    expect(name(), "변경 후")


@pytest.mark.parametrize("change", [
    pytest.param("stall"),
    pytest.param("wal"),
])
def test_watch_answer_stops_with_the_watch(case, monkeypatch, real_watch, change):
    project, page, _ = case
    directory = store.v2_dir(project)
    state = store.State(activeModelId="m", driftReference=dict(modelId="m", builtAt="a", calls=dict(m=30)))
    state.directory = directory
    with decision_records.connection(directory):
        pass
    now = [time.monotonic()]
    monkeypatch.setattr(drift_gate, "time", SimpleNamespace(monotonic=lambda: now[0]))
    number = drift_gate.number(directory)
    drift_gate.finish(directory, number, "m", now[0], ledger=drift_watch.ledger_state(directory),
                      basis=drift_watch._basis(state, "m"), confirmed=["run"], at=drift_watch.now_iso())

    def reason():
        return drift_watch.unwatched(state, "m", "run")

    with closing(sqlite3.connect(directory / drift_gate.FILE)) as db:
        if change == "wal":
            assert db.execute("pragma journal_mode=wal").fetchone() == ("wal",)
            db.execute("pragma wal_autocheckpoint=0")
            db.execute("pragma wal_checkpoint(truncate)")
            monkeypatch.setattr(drift_watch, "speaks", lambda _: True)
        assert page().ask(project, reason) == (None, True)
        if change == "stall":
            assert not drift_watch.speaks(directory)
            now[0] += drift_gate.STALL + 1
        else:
            before = at_rest.mark(directory / drift_gate.FILE)
            drift_gate.fail(directory, number, "m")
            assert at_rest.mark(directory / drift_gate.FILE) == before
        assert reason() == drift_watch.FAILED
        expect(page().ask(project, reason)[0], drift_watch.FAILED)


def test_hl1_newly_granted_project_is_visible(case, monkeypatch):
    project, _, _ = case
    actor = member("reader")
    with store.transaction(project) as state:
        state.update(accessMode="assigned")
    path = store.v2_dir(project) / "catalog.sqlite"
    monkeypatch.setattr(unstarted, "SETTLED", 0)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("pragma journal_mode=wal").fetchone() == ("wal",)
        db.execute("pragma wal_autocheckpoint=0")
        db.execute("pragma wal_checkpoint(truncate)")
        assert not access.visible(project, actor)
        before = at_rest.records(path.parent)
        db.execute("update meta set body=json_set(body,'$.projectRoles',json(?))", ('{"reader":"viewer"}',))
        db.commit()
        assert before != at_rest.records(path.parent)
        assert access.role(store.metadata(project)[0], actor) == "viewer"
        expect(access.visible(project, actor), True)


def test_mail_retries_after_lock_and_exception_then_rests(case, monkeypatch):
    project, _, _ = case
    folder = store.v2_dir(project)
    with decision_records.connection(folder):
        pass
    calls, rest = [], at_rest.Resting()

    def deliver(*args):
        calls.append(True)
        if len(calls) == 1:
            return False
        if len(calls) == 2:
            raise sqlite3.OperationalError("locked")
        return True

    monkeypatch.setattr(alert_mail, "deliver", deliver)
    for _ in range(4):
        alert_mail._dispatch_file(folder / decision_records.FILE, None, rest)
    assert len(calls) == 3 and not unstarted.failing(folder)


def test_hl7_storage_discloses_unreadable_folder(case, monkeypatch):
    project, _, api = case
    folder = store.photos_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sample").write_bytes(b"one photo")
    url = "/api/v2/server/disk-usage"
    good = api.get(url).raise_for_status().json()
    assert good["bytes"]["photos"] >= 9 and good["unavailableProjects"] == 0
    listing = Path.iterdir

    def denied(path):
        if path == folder:
            raise PermissionError
        return listing(path)

    monkeypatch.setattr(Path, "iterdir", denied)
    response = api.get(url)
    if response.status_code != 503:
        answer = response.raise_for_status().json()
        expect(answer["unavailableProjects"], 1)


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL8 four-second file clock aliases two equal-size writes")
def test_hl8_same_tick_after_settlement(case, monkeypatch):
    project, _, api = case
    file = Path(project["project_dir"]) / "project.json"
    mark = at_rest.mark
    tick = 4_000_000_000
    start = (time.time_ns() // tick + 1) * tick  # every other real file predates the simulated tick

    def coarse(path):
        st = mark(path)
        return (*st[:3], start, start) if st and Path(path) == file else st

    monkeypatch.setattr(at_rest, "mark", coarse)
    monkeypatch.setattr(at_rest, "now", lambda: start + 3_000_000_000)

    def name():
        rows = api.get("/api/v2/projects?limit=500").raise_for_status().json()["items"]
        return next(row["name"] for row in rows if row["id"] == project["id"])

    assert name() == "hl8"
    original = coarse(file)
    file.write_bytes(file.read_bytes().replace(b"hl8", b"new"))
    assert coarse(file) == original and b'"new"' in file.read_bytes()
    expect(name(), "new")


def test_input_deadline_and_installation_change(case, monkeypatch):
    from backend.api.v2 import lifecycle

    project, _, _ = case
    folder = store.v2_dir(project)
    with decision_records.connection(folder) as db:
        db.execute("insert into mes.hook values(1,'unused','fixture')")
    free = [30]
    monkeypatch.setattr(lifecycle, "capacity", lambda _: (100, free[0], 20))

    def watch(*args, now, **kwargs):
        return [operations_status.input_status("w", "m", "m", 100., 100., 60, "running", now=now)]

    monkeypatch.setattr(operations_status, "watch_sources", watch)
    common = operations_status.of_the_installation(folder.parent.parent)[0]
    assert common is not None
    assert operations_status.queue_alerts(project, now=159.) is True
    free[0] = 19
    changed = operations_status.of_the_installation(folder.parent.parent)[0]
    assert changed is not None and changed != common
    assert operations_status.queue_alerts(project, now=160.) is True
    with decision_records.connection(folder) as db:
        kinds = [kind for kind, in db.execute("select json_extract(body,'$.type') from mes.outbox")]
    assert kinds.count("input_stopped") == kinds.count("low_disk_space") == 1
