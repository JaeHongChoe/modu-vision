"""The first page of a server with many projects while several pages ask (R762). Every case waits for a condition, never for
a time: what is asserted is which computations run, which end, and which files an answer was read from."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import sys
import threading
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    at_rest, carried, decision_records, drift_gate, drift_watch, evaluation_orientation, home_summary, notice_follow, pass_stops,
    record_wait, routes, shared_cards, store, unstarted,
)
from backend.tests.test_api_v2 import create, server  # noqa: F401  (server: fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401  (team: fixture)

PROJECTS = 60
LONG = 120   # a hang ends the case; nothing is measured by it


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    # A file system with a fine clock: a file written a moment ago may be rested on at once.
    monkeypatch.setattr(at_rest, "SETTLED", 0)
    shared_cards.forget()
    yield
    shared_cards.forget()


@pytest.fixture(scope="module")
def many(server):  # noqa: F811
    app, api = server
    patch = pytest.MonkeyPatch()
    stand_in(patch, held_pass)
    found = []
    try:
        for i in range(PROJECTS):
            if i % 10:
                found.append(create(api, f"프로젝트 {i}"))
            else:
                pid, base, _ = goodbad(app, api, f"프로젝트 {i}")
                assert terminal(api, upload(api, base, ["part.png"]))["processed"] == 1
                found.append(pid)
    finally:
        patch.undo()
    for route in ("home", "projects"):   # the first reading gives an older file its current shape
        api.get(f"/api/v2/{route}?limit=500").raise_for_status()
    return app, api, found


def home(api):
    return api.get("/api/v2/home?limit=500").raise_for_status().json()


def everyone(api):
    """The projects in the order in which a page goes through them. Other cases of this file add theirs."""
    return [row["id"] for row in api.get("/api/v2/projects?limit=500").raise_for_status().json()["items"]]


def in_threads(calls):
    answers, errors = [None] * len(calls), []

    def run(i, call):
        try:
            answers[i] = call()
        except BaseException as exc:
            errors.append(exc)
    threads = [threading.Thread(target=run, args=item, daemon=True) for item in enumerate(calls)]
    for one in threads:
        one.start()

    def join():
        for one in threads:
            one.join(LONG)
            assert not one.is_alive()
        assert not errors, errors
        return answers
    return join


class Computations:
    """Counts the computations of ``summarize``, and holds the one of ``stop`` until ``go`` is set."""

    def __init__(self, monkeypatch, stop=None):
        self.count, self.now, self.most, self.of_one = Counter(), Counter(), 0, 0
        self.guard, self.reached, self.go = threading.Lock(), threading.Event(), threading.Event()
        original = home_summary.summarize

        def summarize(project, actor=None):
            pid = project["id"]
            with self.guard:
                self.count[pid] += 1
                self.now[pid] += 1
                self.most, self.of_one = max(self.most, sum(self.now.values())), max(self.of_one, self.now[pid])
            try:
                if pid == stop:
                    self.reached.set()
                    assert self.go.wait(LONG)
                return original(project, actor)
            finally:
                with self.guard:
                    self.now[pid] -= 1
        monkeypatch.setattr(home_summary, "summarize", summarize)


@pytest.fixture
def patient(monkeypatch):
    """No page runs out of time here, whatever the machine does, and the change watch, which does not run here, speaks."""
    monkeypatch.setattr(drift_watch, "speaks", lambda directory: True)
    for module, names in ((home_summary, ("COMPUTE_SECONDS", "WAIT_SECONDS")), (routes, ("LIST_COMPUTE_SECONDS", "LIST_WAIT_SECONDS"))):
        for name in names:
            monkeypatch.setattr(module, name, LONG)


def until(condition):
    done = threading.Event()
    for _ in range(LONG * 100):
        if condition():
            return
        done.wait(.01)
    raise AssertionError("the condition never came")


def test_pages_that_ask_together_share_one_computation_for_each_project(many, patient, monkeypatch):
    app, api, own = many
    projects = everyone(api)
    expected = home(api)
    shared_cards.forget()
    seen = Computations(monkeypatch, stop=projects[20])
    waiting = in_threads([lambda: home(api)] * 6)
    assert seen.reached.wait(LONG)
    until(lambda: shared_cards._guard._waiters and len(shared_cards._guard._waiters) == 5)   # the others wait for this one
    assert seen.now.total() == 1
    seen.go.set()
    answers = waiting()
    assert all(answer == expected for answer in answers) and len(expected["items"]) == len(projects) >= PROJECTS
    assert not expected["uncounted"] and not expected["stoppedProjects"]
    # A project that another case left with a damaged model file is asked each time. These sixty are not.
    assert {seen.count[pid] for pid in own} == {1} and len(seen.count) == len(projects)
    assert seen.of_one == 1 and seen.most <= shared_cards.AT_ONCE and not shared_cards._running
    assert home(api) == expected and {seen.count[pid] for pid in own} == {1}   # and nothing was computed for the next page


def ask_and_leave(api, app, path, leave, times=1, ended=None):
    """Requests over the connection itself, all in one event loop. ``leave``: their client closes them then."""
    host = "testserver"
    scope = dict(type="http", asgi={"version": "3.0"}, http_version="1.1", method="GET", scheme="http", path=path, raw_path=path.encode(),
                 query_string=b"limit=500", root_path="", client=("testclient", 1), server=(host, 80), state={},
                 headers=[(b"host", host.encode()), (b"x-vision-token", app.state.api_token.encode())])

    async def request():
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return dict(type="http.request", body=b"", more_body=False)
            while not leave.is_set():
                await anyio.sleep(.01)
            return dict(type="http.disconnect")

        async def send(message):
            pass
        await app(dict(scope, state={}), receive, send)
        if ended is not None:
            ended.append(path)

    async def run():
        async with anyio.create_task_group() as group:
            for _ in range(times):
                group.start_soon(request)
    import anyio
    anyio.run(run)


@pytest.mark.parametrize("others", (0, 1))
def test_a_page_that_is_given_up_ends_at_the_next_project(many, patient, monkeypatch, others):
    app, api, own = many
    projects = everyone(api)
    shared_cards.forget()
    stop = projects[29]
    seen, leave = Computations(monkeypatch, stop=stop), threading.Event()
    left = in_threads([lambda: ask_and_leave(api, app, "/api/v2/home", leave)])
    assert seen.reached.wait(LONG)
    stays = in_threads([lambda: home(api)] * others)
    if others:
        until(lambda: shared_cards._guard._waiters)
    leave.set()
    # The connection says that the client left while the computation is still held.
    until(lambda: any(page.gone.is_set() for page in _pages()))
    seen.go.set()
    left()
    answers = stays()
    until(lambda: not shared_cards._running)
    if others:
        assert len(answers[0]["items"]) == len(projects) and {seen.count[pid] for pid in own} == {1}
    else:
        assert len(seen.count) == 30 and seen.now.total() == 0   # none after the one that was being computed


def test_closed_pages_do_not_pile_up(many, patient, monkeypatch):
    """Twenty pages ask and are closed while the first computation stands still: all but this one end at once, those that had
    no thread yet as well as those that waited on one. Whoever asks then is answered, and nothing was computed twice."""
    app, api, own = many
    everyone(api)
    shared_cards.forget()
    stop = own[29]
    seen, leave, ended = Computations(monkeypatch, stop=stop), threading.Event(), []
    left = in_threads([lambda: ask_and_leave(api, app, "/api/v2/home", leave, times=20, ended=ended)])
    assert seen.reached.wait(LONG)
    until(lambda: len(shared_cards._guard._waiters) == record_wait.ROOM - 1)   # the others hold no thread
    assert len(everyone(api)) >= PROJECTS   # and the list is answered beside them
    leave.set()
    until(lambda: len(ended) == 19)
    assert seen.now.total() == 1
    before = sum(seen.count.values())
    seen.go.set()
    left()
    assert len(ended) == 20 and sum(seen.count.values()) == before and not shared_cards._running
    assert {row["projectId"] for row in home(api)["items"]} >= set(own)
    assert seen.of_one == 1 and {seen.count[pid] for pid in own} == {1}


def _pages():
    import gc
    return [one for one in gc.get_objects() if type(one) is record_wait._Reading]


def test_no_page_waits_for_the_lock_of_a_project(many, patient):
    app, api, projects = many
    project = project_of(app, projects[5])
    with store.transaction(project) as state:
        state["partitionsPending"] = True
    held, release = threading.Event(), threading.Event()

    def work():
        with store.project_lock(project):
            held.set()
            assert release.wait(LONG)
    worker = in_threads([work])
    assert held.wait(LONG)
    try:
        listed = api.get("/api/v2/projects?limit=500").raise_for_status().json()
        assert {row["id"] for row in listed["items"]} >= set(projects) and not listed["stoppedProjects"]
        assert projects[5] in {row["projectId"] for row in home(api)["items"]}
        assert store.metadata(project)[0]["partitionsPending"]   # it was not waited for: the next list arranges the photos
    finally:
        release.set()
        worker()
    api.get("/api/v2/projects?limit=500").raise_for_status()
    assert not store.metadata(project)[0].get("partitionsPending")


def test_what_the_page_has_no_time_for_is_named_and_never_a_zero(many, monkeypatch):
    app, api, _ = many
    projects = everyone(api)
    whole, listed = home(api), api.get("/api/v2/projects?limit=500").json()["items"]
    shared_cards.forget()
    with monkeypatch.context() as late:
        late.setattr(home_summary, "COMPUTE_SECONDS", -1)
        late.setattr(routes, "LIST_COMPUTE_SECONDS", -1)
        seen = Computations(late)
        answer = home(api)
        assert answer["items"] == [] and answer["places"] == len(projects) and not seen.count
        assert {row["projectId"] for row in answer["uncounted"]} == set(projects) and not answer["stoppedProjects"]
        brief = api.get("/api/v2/projects?limit=500").json()
    # Everybody finds their projects all the same: the name, the kind, who may do what, and how many photos there are.
    assert not brief["stoppedProjects"] and [row["id"] for row in brief["items"]] == [row["id"] for row in listed]
    for short, full in zip(brief["items"], listed):
        assert {key: short[key] for key in ("name", "task", "access", "photoCount", "labels", "activeModelId", "coverUrl")} == {
            key: full[key] for key in ("name", "task", "access", "photoCount", "labels", "activeModelId", "coverUrl")}
        assert "validationPolicy" not in short and (short.get("automaticPassState") == "unknown") == bool(full["activeModelId"])
    assert home(api) == whole


def test_a_kept_answer_is_not_given_to_a_person_with_other_rights(team, monkeypatch):  # noqa: F811
    app, api = team
    stand_in(monkeypatch, held_pass)
    with api:
        admin = login(api, "admin")
        api.headers.update(admin)
        for i in range(3):
            pid, base, project = goodbad(app.state.core, api, str(i))
            assert terminal(api, upload(api, base, ["part.png"]))["processed"] == 1
        with store.transaction(project) as state:   # the newest one is nobody else's
            state["accessMode"] = "assigned"
        own = home(api)
        assert home(api) == own and len(own["items"]) == 3
        api.cookies.clear()
        api.headers.update(login(api, "member"))
        others = home(api)
        assert {row["projectId"] for row in others["items"]} == {row["projectId"] for row in own["items"]} - {pid}
        assert pid not in json.dumps(others)
        for row in others["items"]:
            before = next(one for one in own["items"] if one["projectId"] == row["projectId"])
            assert row["access"]["role"] != "admin" and before["access"]["role"] == "admin"
            assert row["reviewCount"] == before["reviewCount"] == 1
        listed = api.get("/api/v2/projects?limit=500").json()["items"]
        assert pid not in {row["id"] for row in listed} and all(row["access"]["role"] != "admin" for row in listed)


def _fresh_answer(api, route):
    """What is computed without anything kept, beside what the page says."""
    said = api.get(f"/api/v2/{route}?limit=500").raise_for_status().json()
    shared_cards.forget()
    return said, api.get(f"/api/v2/{route}?limit=500").raise_for_status().json()


def _other_program(path, statement, *args):
    with sqlite3.connect(path) as db:
        db.execute(statement, args)
    db.close()


@pytest.mark.parametrize("write", ("photo", "decision", "setting", "label", "another program", "ledger", "model file", "name"))
def test_the_next_answer_after_a_write_holds_it(server, monkeypatch, patient, write):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, held_pass)
    pid, base, project = goodbad(app, api, "쓰기 " + write)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    directory = store.v2_dir(project)

    def mine(answer):
        return next(row for row in answer["items"] if row.get("projectId", row.get("id")) == pid)
    for route in ("home", "projects"):
        before = mine(api.get(f"/api/v2/{route}?limit=500").json())
        assert mine(api.get(f"/api/v2/{route}?limit=500").json()) == before
    marks = at_rest.everything(directory)
    if write == "photo":
        terminal(api, upload(api, base, ["c.png"]))
    elif write == "decision":
        first = api.get(run + "/photos").json()["items"][0]
        decide(api, run, summary, first["id"], "NG", first["decisionRevision"]).raise_for_status()
    elif write == "setting":
        api.patch(base, json={"missRateTarget": .01}).raise_for_status()
    elif write == "label":
        api.post(base + "/labels", json={"name": "긁힘"}).raise_for_status()
    elif write == "another program":
        _other_program(directory / "catalog.sqlite", "update meta set body=json_set(body,'$.missRateTarget',0.02)")
    elif write == "ledger":
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            db.execute("insert into mes.notice_told(id,verdict,sure) values('x-1','합격',1)")
    elif write == "model file":
        (Path(project["models_dir"]) / "model" / "model_meta.json").write_text("{}", encoding="utf-8")
    elif write == "name":
        api.patch(base, json={"name": "새 이름"}).raise_for_status()
    assert at_rest.everything(directory) != marks
    for route in ("home", "projects"):
        said, computed = _fresh_answer(api, route)
        assert mine(said) == mine(computed), route
        if route == "home":
            assert mine(said)["awaitingReviewCount"] == dict(photo=3, decision=1).get(write, 2)


_open, _told = [], False


def _audit(event, args):
    if _told and args and event in ("open", "sqlite3.connect") and isinstance(args[0], (str, bytes, Path)):
        _open.append(str(args[0]))


def test_every_file_that_an_answer_is_read_from_can_make_it_void(server, monkeypatch, patient):  # noqa: F811
    """A page that begins to read another file of a project has to name it in ``at_rest.everything``."""
    global _told
    app, api = server
    stand_in(monkeypatch, held_pass)
    pid, base, project = goodbad(app, api, "읽은 파일")
    terminal(api, upload(api, base, ["a.png"]))
    for route in ("home", "projects"):
        api.get(f"/api/v2/{route}?limit=500").raise_for_status()
    root, asked, mark = str(Path(project["project_dir"]).resolve()), set(), at_rest.mark

    def noted(path):
        asked.add(str(path))
        return mark(path)
    monkeypatch.setattr(at_rest, "mark", noted)
    sys.addaudithook(_audit)
    for route in ("home", "projects"):
        shared_cards.forget()
        _open.clear()
        _told = True
        try:
            api.get(f"/api/v2/{route}?limit=500").raise_for_status()
        finally:
            _told = False
        read = {name.removeprefix("file://").partition("?")[0] for name in _open}
        read = {str(Path(name)) for name in read if name.startswith(root + "/")}
        assert any(name.endswith("run.sqlite") for name in read) or route == "projects"
        assert read and {name for name in read if not Path(name).is_dir()} <= asked, route
    # And a kept answer opens nothing but the catalogue: who may see the project is read for every request.
    home(api)
    _open.clear()
    _told = True
    try:
        home(api)
    finally:
        _told = False
    assert not [name for name in _open if root in name and "catalog.sqlite" not in name and not name.endswith("project.json")]


def _looks(monkeypatch):
    count, evaluate, connect = Counter(), drift_watch.evaluate_inputs, sqlite3.connect
    monkeypatch.setattr(drift_watch, "evaluate_inputs", lambda *a: (count.update(looks=1), evaluate(*a))[1])
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: (count.update(files=1), connect(*a, **k))[1])
    return count


@pytest.mark.usefixtures("real_watch")
def test_the_watch_opens_nothing_of_an_idle_project_and_looks_at_once_after_a_write(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, held_pass)
    monkeypatch.setattr(drift_watch, "THROTTLE", 0)
    _, base, project = goodbad(app, api, "쉬는 프로젝트")
    terminal(api, upload(api, base, ["a.png"]))
    directory = store.v2_dir(project)
    for _ in range(3):
        drift_watch.tick(directory)
    count = _looks(monkeypatch)
    for _ in range(3):
        assert not drift_watch._due(directory)
        drift_watch.tick(directory)
    assert not count and drift_watch.speaks(directory)
    assert drift_gate.looking(drift_gate.read(directory))
    terminal(api, upload(api, base, ["b.png"]))
    count.clear()
    assert drift_watch._due(directory)
    drift_watch.tick(directory)
    assert count["looks"] == 1
    # The store of the watch was put back by another program: nothing that was kept speaks for it.
    drift_watch.tick(directory)
    drift_watch.tick(directory)
    assert not drift_watch._due(directory)
    drift_gate.lose(directory, "restored")
    assert drift_watch._due(directory) and not drift_gate.looking(drift_gate.read(directory))


def test_a_renewed_look_belongs_to_that_look_alone(tmp_path):
    def look(at):
        number = drift_gate.number(tmp_path)
        drift_gate.finish(tmp_path, number, "m", at, ledger=("a", 1), basis="b", confirmed=[], at="")
        return number
    import time
    now = time.monotonic()
    first = look(now - 2 * drift_gate.STALL)
    assert not drift_gate.looking(drift_gate.read(tmp_path))
    drift_gate.refresh(tmp_path, now, first)
    assert drift_gate.looking(drift_gate.read(tmp_path))
    second = look(now - 2 * drift_gate.STALL)
    assert not drift_gate.looking(drift_gate.read(tmp_path))   # another look was made, and it is old
    drift_gate.refresh(tmp_path, now, second)
    drift_gate.fail(tmp_path, drift_gate.number(tmp_path), "m")
    assert not drift_gate.looking(drift_gate.read(tmp_path))
    drift_gate.refresh(tmp_path, now, second)
    assert not drift_gate.looking(drift_gate.read(tmp_path))


def test_the_delivery_loop_comes_back_for_what_time_makes_due(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, held_pass)
    _, base, project = goodbad(app, api, "통보")
    terminal(api, upload(api, base, ["a.png"]))
    directory = store.v2_dir(project)

    def rounds():
        for _ in range(3):
            decision_records.deliver(directory)
        with decision_records.connection(directory) as db:
            db.execute("delete from mes.drift_dirty")
        return decision_records._next_round(directory)
    assert rounds() == float("inf")          # nobody to tell
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'http://127.0.0.1:9/notice','key')")
        db.execute("delete from mes.outbox")
        db.execute("delete from mes.notice_told")
    assert rounds() == float("inf")
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.notice_told(id,verdict,sure) values('x-1','합격',1)")
    monkeypatch.setattr(notice_follow, "_differing", lambda *a: ({}, set()))
    assert 0 < rounds() < float("inf")       # the slow round over what a receiver holds
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.outbox(body,due) values('{\"type\":\"input_stopped\"}',?)", (4e9,))
    assert decision_records._next_round(directory) is None


@pytest.mark.parametrize("known", ("start raised", "start under way", "settings lost", "inspection damaged", "inspection waits",
                                   "ledger lost", "compared again", "models examined"))
def test_nobody_rests_on_the_files_of_a_project_that_is_stopped_in_the_memory_alone(server, monkeypatch, known):  # noqa: F811
    """No file says that a start raised or that an inspection does not open. A loop that asked the files alone would tell
    nobody, and a kept number would stand on a page that has to name the project as stopped."""
    app, api = server
    pid = create(api, f"멈춘 프로젝트 {known}")
    project = project_of(app, pid)
    directory = store.v2_dir(project)
    key, resting = str(directory), at_rest.Resting()

    def marks():
        return at_rest.records(directory), at_rest.by_heart(directory)
    resting.keep(directory, marks(), at_rest.now() + at_rest.SETTLED, float("inf"))
    assert resting.holds(directory, marks())
    where, name, value = {
        "start raised": (unstarted, "_starts", dict(project=project, at="2026-12-30T00:00:00+00:00", error="x")),
        "start under way": (pass_stops, "_beginning", None),
        "settings lost": (pass_stops, "_unread", ["2026-12-30T00:00:00+00:00", 2]),
        "inspection damaged": (unstarted, "_inspections", {"run": "2026-12-30T00:00:00+00:00"}),
        "inspection waits": (unstarted, "_waiting", {"run": ["2026-12-30T00:00:00+00:00", 0, OSError()]}),
        "ledger lost": (unstarted, "_ledgers", dict(rounds=unstarted.ROUNDS, stamp=None)),
        "compared again": (carried, "_stale", None),
        "models examined": (evaluation_orientation, "_running", (project, threading.Event())),
    }[known]
    kept = getattr(where, name)
    if isinstance(kept, dict):
        monkeypatch.setitem(kept, key, value)
    elif isinstance(kept, set):
        monkeypatch.setattr(where, name, kept | {key})
    else:
        monkeypatch.setattr(where, name, value)
    assert not resting.holds(directory, marks())


def test_a_project_that_is_compared_after_an_upgrade_is_listed_and_measured_while_its_lock_is_held(server, monkeypatch, patient):  # noqa: F811
    """OM10. What its model may pass is not known until the comparison has ended, and the first page asks its own progress. The
    storage page measures its files, so its number is neither a zero nor an old one."""
    app, api = server
    stand_in(monkeypatch, held_pass)
    pid, base, project = goodbad(app, api, "대조 중")
    without = api.get("/api/v2/server/disk-usage").raise_for_status().json()["bytes"]
    terminal(api, upload(api, base, ["a.png"]))
    row = lambda: next(one for one in api.get("/api/v2/projects?limit=500").raise_for_status().json()["items"] if one["id"] == pid)  # noqa: E731
    before = row()
    held, go = threading.Event(), threading.Event()

    def recount():
        with store.project_lock(project):
            held.set()
            go.wait(LONG)
    one = threading.Thread(target=recount, daemon=True)
    one.start()
    assert held.wait(LONG)
    try:
        monkeypatch.setitem(carried._checking, str(store.v2_dir(project)), dict(done=0, total=1))
        listed, disk = in_threads([row, lambda: api.get("/api/v2/server/disk-usage").raise_for_status().json()])()
        assert one.is_alive()
        assert listed["automaticPassState"] == "unknown" and "validationPolicy" not in listed
        assert (listed["name"], listed["photoCount"]) == (before["name"], before["photoCount"])
        assert disk["bytes"]["runs"] > without["runs"] and disk["unavailableProjects"] == 0
    finally:
        go.set()
        one.join(LONG)
    monkeypatch.delitem(carried._checking, str(store.v2_dir(project)))
    assert row() == before


def test_a_step_that_failed_is_made_again_although_no_file_of_the_project_changes(server, monkeypatch):  # noqa: F811
    """The operation page names a step of a loop that raised until that step has succeeded. A loop that rested on the project
    meanwhile would leave a fault on the page that ended long ago."""
    app, api = server
    stand_in(monkeypatch, held_pass)
    _, base, project = goodbad(app, api, "한 번 실패")
    terminal(api, upload(api, base, ["a.png"]))
    directory, tick, broken, tries = store.v2_dir(project), drift_watch.tick, [True], []

    def once(folder, **values):
        if folder == directory and not values:   # the look of the loop that delivers
            tries.append(bool(broken))
            if broken:
                raise OSError("the disk did not answer")
        return tick(folder, **values)
    monkeypatch.setattr(drift_watch, "tick", once)
    stop = threading.Event()
    loops = SimpleNamespace(state=SimpleNamespace(project_dir=app.state.project_dir, inspection_shutdown=stop))
    named = lambda: (str(directory), "Drift watch unavailable") in unstarted._failing  # noqa: E731
    try:
        decision_records.dispatch(loops)
        until(lambda: tries.count(True) >= 3 and named())
        broken.clear()
        until(lambda: False in tries and not named())
    finally:
        stop.set()
        for thread in loops.state.inspection_threads:
            thread.join(LONG)
        unstarted.works(directory, "Drift watch unavailable")
