"""A project whose inspection stores without a pause is busy, not unreadable: its figures of a moment ago are shown with their time.
After a start the first page finds the figures computed. A sum in which a folder is missing says so. Every case waits for a
condition, never for a time."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import threading
import time

import pytest

from backend.api import read_requests
from backend.api.v2 import (
    at_rest, decision_records, drift_watch, evaluation_jobs, first_figures, home_summary, review_queue, routes, shared_cards, store,
)
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401

LONG = 60   # a hang ends the case; nothing is measured by it


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(at_rest, "SETTLED", 0)   # as on a file system with a fine clock
    monkeypatch.setattr(first_figures, "WAIT", 0)
    stand_in(monkeypatch, held_pass)
    shared_cards.forget()
    yield
    until(lambda: not shared_cards._reading)
    shared_cards.forget()


@pytest.fixture
def watched(monkeypatch):
    monkeypatch.setattr(drift_watch, "speaks", lambda directory: True)   # the change watch does not run here


def until(condition):
    done = threading.Event()
    for _ in range(LONG * 50):
        if found := condition():
            return found
        done.wait(.02)
    raise AssertionError("the condition never came")


class Writer:
    """Another connection that stores in the ledger and does not let go of it."""

    def __init__(self, project):
        self.file = store.v2_dir(project) / decision_records.FILE
        self.db = sqlite3.connect(self.file, isolation_level=None, check_same_thread=False)

    def __enter__(self):
        self.db.execute("begin exclusive")
        os.utime(self.file)   # the last store of the inspection: nothing that was kept speaks for the file any more
        return self

    def __exit__(self, *exc):
        if self.db.in_transaction:
            self.db.execute("rollback")
        self.db.close()


def made(app, api, name="쉬지 않는 검사"):
    pid, base, project = goodbad(app, api, name)
    with store.transaction(project) as state:
        state["teamDefaultRole"] = "team"   # a member reviews here
    assert terminal(api, upload(api, base, ["a.png", "b.png"]))["processed"] == 2
    return pid, base, project


def asked(api, route, pid, primary=None):
    """``(what the answer says of the project, when that was read, how it is told otherwise)``."""
    if route == "today":
        body = api.get(f"/api/v2/projects/{primary or pid}/review?summary=true&includeOtherProjects=true").raise_for_status().json()
        items = body["items"] if (primary or pid) == pid else body["otherProjects"].get(pid)
        return items, (body.get("readAt") or {}).get(pid), body["unavailable"].get(pid)
    body = api.get(f"/api/v2/{route}?limit=500").raise_for_status().json()
    row = next((row for row in body["items"] if row.get("projectId", row.get("id")) == pid), None)
    told = [key for key in ("uncounted", "stoppedProjects") if any(one["projectId"] == pid for one in body.get(key, ()))]
    return row and {key: value for key, value in row.items() if key != "readAt"}, row and row.get("readAt"), told or None


@pytest.mark.parametrize("route", ("home", "today"))
def test_a_busy_project_keeps_its_figures_and_says_when_they_were_read(server, watched, route):  # noqa: F811
    app, api = server
    pid, _, project = made(app, api)
    before = datetime.now(timezone.utc)
    first, at, told = asked(api, route, pid)
    assert first and at is None and told is None
    if route == "home":
        assert first["reviewCount"] == 2
    after = datetime.now(timezone.utc)
    with Writer(project):
        for _ in range(3):
            figures, at, told = asked(api, route, pid)
            assert figures == first and told is None
            assert before <= datetime.fromisoformat(at) <= after
    # The writer lets go: the figures are of this moment again, and no time stands beside them.
    until(lambda: asked(api, route, pid) == (first, None, None))


def test_the_list_keeps_the_project_while_it_is_busy(server, watched):  # noqa: F811
    app, api = server
    pid, _, project = made(app, api)
    first, _, _ = asked(api, "projects", pid)
    with Writer(project):
        for _ in range(3):
            row, _, told = asked(api, "projects", pid)
            assert row == first and told is None


@pytest.mark.parametrize("route", ("home", "today"))
def test_figures_that_are_too_old_are_not_shown(server, watched, monkeypatch, route):  # noqa: F811
    app, api = server
    pid, _, project = made(app, api)
    assert asked(api, route, pid)[2] is None
    with Writer(project):
        assert asked(api, route, pid)[1]
        monkeypatch.setattr(shared_cards, "LATEST_SECONDS", 0)
        figures, at, told = asked(api, route, pid)
        assert told and at is None and not figures   # told as not readable, and no zero stands for it


@pytest.mark.parametrize("route", ("home", "today"))
def test_a_project_that_nobody_has_read_is_not_given_figures(server, watched, route):  # noqa: F811
    app, api = server
    pid, _, project = made(app, api)
    shared_cards.forget()
    with Writer(project):
        figures, at, told = asked(api, route, pid)
        assert told and at is None and not figures
        # A reader still tries, and the next page has nothing to wait for. The project cannot be read: it is not being prepared.
        assert shared_cards._reading
        began = time.monotonic()
        if route == "home":
            answer = api.get("/api/v2/home?limit=500").raise_for_status().json()
            assert pid in [row["projectId"] for row in answer["stoppedProjects"]]
            assert pid not in [row["projectId"] for row in answer["uncounted"]]
        else:
            assert asked(api, route, pid)[2]
        assert time.monotonic() - began < 1
    # The very next page after the file is free has the figures: it looks for itself, whatever the reader does.
    assert asked(api, route, pid)[0]
    until(lambda: not shared_cards._reading)
    assert not shared_cards._unread and asked(api, route, pid)[0]


@pytest.mark.parametrize("route", ("home", "today"))
def test_a_damaged_ledger_ends_the_earlier_figures_at_once(server, watched, route):  # noqa: F811
    app, api = server
    pid, _, project = made(app, api)
    first, _, _ = asked(api, route, pid)
    writer = Writer(project)
    with writer:
        assert asked(api, route, pid)[1]
    until(lambda: not shared_cards._reading)
    writer.file.write_bytes(b"no database" * 500)
    figures, at, told = asked(api, route, pid)
    assert at is None and (told or figures != first)
    assert asked(api, route, pid)[1] is None


def test_rights_that_changed_give_no_earlier_figures(team, watched):  # noqa: F811
    app, api = team
    with api:
        admin = login(api, "admin")
        api.headers.update(admin)
        pid, _, project = made(app.state.core, api)
        api.cookies.clear()
        member = login(api, "member")
        api.headers.update(member)
        first, _, _ = asked(api, "home", pid)
        assert first["access"]["role"] != "viewer"
        with Writer(project):
            assert asked(api, "home", pid)[0] == first
            with store.transaction(project) as state:
                state["teamDefaultRole"] = "viewer"
            figures, _, _ = asked(api, "home", pid)
            assert not figures or figures["access"]["role"] == "viewer"
            with store.transaction(project) as state:
                state["accessMode"] = "assigned"
            assert pid not in json.dumps(api.get("/api/v2/home?limit=500").raise_for_status().json())


def test_few_readers_and_none_that_writes(server, watched, monkeypatch):  # noqa: F811
    """Two projects are read at a time however many are busy, as a page reads them: nothing of a project is changed for it."""
    app, api = server
    projects = [made(app, api, f"검사 {n}")[2] for n in range(4)]
    api.get("/api/v2/home?limit=500").raise_for_status()
    original, went, go, guard = shared_cards._read_once, [], threading.Event(), threading.Lock()
    held = home_summary.summarize

    def summarize(project, actor=None):
        if threading.current_thread().name == "busy-projects":
            with guard:
                went.append((read_requests.reading(), evaluation_jobs.for_a_page()))
            assert go.wait(LONG)
        return held(project, actor)

    monkeypatch.setattr(home_summary, "summarize", summarize)
    writers = [Writer(project) for project in projects]
    for one in writers:
        one.__enter__()
    try:
        for _ in range(2):
            rows = {row["projectId"]: row for row in api.get("/api/v2/home?limit=500").raise_for_status().json()["items"]}
            assert all(rows[project["id"]]["readAt"] for project in projects)
        until(lambda: len(went) == shared_cards.READERS)
        assert shared_cards._reading == shared_cards.READERS
        assert sum(one.name == "busy-projects" for one in threading.enumerate()) == shared_cards.READERS
    finally:
        for one in writers:
            one.__exit__()
        go.set()
    until(lambda: not shared_cards._reading)
    assert len(went) >= 4 and set(went) == {(True, True)} and shared_cards._read_once is original


def test_only_the_three_pages_ask_for_earlier_figures():
    """No verdict, no notice and no answer to a line comes from them."""
    backend = Path(shared_cards.__file__).resolve().parents[2]
    asks = {path.name for path in backend.rglob("*.py") if "tests" not in path.parts and ".figures(" in path.read_text(encoding="utf-8")}
    assert asks == {"home_summary.py", "routes.py", "review_queue.py"}


# ------------------------------------------------------------------ the first minute after a start

def no_time(patch):
    patch.setattr(home_summary, "COMPUTE_SECONDS", -1)
    patch.setattr(review_queue, "COMPUTE_SECONDS", -1)
    patch.setattr(routes, "LIST_COMPUTE_SECONDS", -1)


def figures_end():
    until(lambda: not any(one.name == "FirstFigures" for one in threading.enumerate()))


def test_the_first_page_after_a_start_finds_the_figures(team, monkeypatch):  # noqa: F811
    """For the administrator and for a member, whose rights are others: a page that has no time to compute anything shows them."""
    app, api = team
    with api:
        api.headers.update(login(api, "admin"))
        projects = [made(app.state.core, api, f"프로젝트 {n}")[0] for n in range(3)]
    shared_cards.forget()
    with api:
        figures_end()
        with monkeypatch.context() as patch:
            no_time(patch)
            for name in ("admin", "member"):
                api.cookies.clear()
                api.headers.update(login(api, name))
                for pid in projects:
                    row, _, told = asked(api, "home", pid)
                    assert row["reviewCount"] == 2 and told is None
                    row, _, told = asked(api, "projects", pid)
                    assert told is None and row.get("automaticPassState") != "unknown"
                    items, _, told = asked(api, "today", pid, projects[0])
                    assert told is None and items


def test_a_page_does_not_wait_for_the_first_figures(team, monkeypatch):  # noqa: F811
    """The thread stands still in its first project. The start ends, and the page names the projects within its own time."""
    app, api = team
    with api:
        api.headers.update(login(api, "admin"))
        pid = made(app.state.core, api)[0]
    figures_end()
    shared_cards.forget()
    began, go = threading.Event(), threading.Event()

    def read(self, directory, kinds, people):
        began.set()
        assert go.wait(LONG)

    monkeypatch.setattr(first_figures.FirstFigures, "_read", read)
    no_time(monkeypatch)
    try:
        with api:
            assert began.wait(LONG)
            row, _, told = asked(api, "home", pid)
            assert row is None and told == ["uncounted"]
            assert asked(api, "today", pid)[2] == "records_preparing"
            row, _, told = asked(api, "projects", pid)
            assert row["name"] and told is None
            go.set()
    finally:
        go.set()
    figures_end()


def test_the_list_opens_a_project_once_for_all_pages_that_have_no_time(server, watched, monkeypatch):  # noqa: F811
    app, api = server
    pid, _, _ = made(app, api)
    api.get("/api/v2/projects?limit=500").raise_for_status()
    shared_cards.forget()
    no_time(monkeypatch)
    card, opened = routes._list_card, []

    def cards(request, project, actor, *, brief=False):
        opened.append((project["id"], brief))
        return card(request, project, actor, brief=brief)

    monkeypatch.setattr(routes, "_list_card", cards)
    rows = [asked(api, "projects", pid)[0] for _ in range(3)]
    assert rows[0] and rows[0] == rows[1] == rows[2]
    assert opened.count((pid, True)) == 1 and not any(not brief for _, brief in opened)
    # What is written is in the next list, however little time it has.
    api.patch(f"/api/v2/projects/{pid}", json=dict(name="바뀐 이름")).raise_for_status()
    assert asked(api, "projects", pid)[0]["name"] == "바뀐 이름"


def test_the_list_goes_before_the_pages_that_have_more_time(server, watched, monkeypatch):  # noqa: F811
    """While a list is computed the first page begins later, and only for as long as it may give way."""
    app, api = server
    made(app, api)
    reached, go, began = threading.Event(), threading.Event(), []
    listed, summary = routes._listed_projects, home_summary._summary

    def lists(*args):
        reached.set()
        assert go.wait(LONG)
        return listed(*args)

    def homes(*args):
        began.append(go.is_set())
        return summary(*args)

    monkeypatch.setattr(routes, "_listed_projects", lists)
    monkeypatch.setattr(home_summary, "_summary", homes)
    monkeypatch.setattr(home_summary, "WAIT_SECONDS", LONG)
    answers = []
    ask = lambda route: threading.Thread(target=lambda: answers.append(api.get(route).status_code))  # noqa: E731
    pages = [ask("/api/v2/projects?limit=500")]
    pages[0].start()
    assert reached.wait(LONG)
    api.get("/api/v2/home?limit=500").raise_for_status()   # it gives way for a moment, not until the list is done
    assert began == [False]
    monkeypatch.setattr(shared_cards, "GIVE_WAY", LONG)
    pages.append(ask("/api/v2/home?limit=500"))
    pages[1].start()
    until(lambda: shared_cards._guard._waiters)
    assert began == [False]
    go.set()
    for page in pages:
        page.join(LONG)
    assert answers == [200, 200] and began == [False, True] and not shared_cards._ahead


def test_a_page_rests_on_no_state_of_the_files_from_before_it_was_asked_for(tmp_path):
    folder = tmp_path / "project" / "v2"
    folder.mkdir(parents=True)
    (folder.parent / "project.json").write_text("{}", encoding="utf-8")
    asked_for = at_rest.time.monotonic()
    first = at_rest.before_reading(folder, asked_for)
    assert at_rest.before_reading(folder, asked_for) is first   # looked at after the page was asked for
    (folder.parent / "project.json").write_text("{ }", encoding="utf-8")
    later = at_rest.before_reading(folder, at_rest.time.monotonic())
    assert later[1] != first[1] and at_rest.before_reading(folder)[1] == later[1]


# ------------------------------------------------------------------ the storage page of one project

def test_a_folder_that_cannot_be_read_is_told_beside_the_sum(server):  # noqa: F811
    app, api = server
    pid, base, project = made(app, api)
    whole = api.get(base + "/disk-usage").raise_for_status().json()
    assert whole["unavailableProjects"] == 0 and whole["bytes"]["models"]
    folder = Path(project["models_dir"]) / "model"
    folder.chmod(0)
    try:
        if os.access(folder, os.R_OK):
            pytest.skip("this account reads every folder")
        part = api.get(base + "/disk-usage").raise_for_status().json()
    finally:
        folder.chmod(0o755)
    assert part["unavailableProjects"] == 1 and part["bytes"]["models"] < whole["bytes"]["models"]
    assert api.get(base + "/disk-usage").json() == dict(whole, freeBytes=pytest.approx(whole["freeBytes"], rel=.5))
