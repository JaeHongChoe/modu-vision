"""Figures of a moment ago, from the moment at which a page takes them until it leaves: their age, the project they belong to and
what became known of it meanwhile. And the rights under which an answer was read that a person computed for themself."""
import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import at_rest, record_wait, routes, shared_cards, store, unstarted
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of

KINDS = "projects", "home", "today"


@pytest.fixture
def sample(server, monkeypatch, request):  # noqa: F811
    app, api = server
    project = project_of(app, create(api, "나가는 수"))
    clock = at_rest.now
    monkeypatch.setattr(at_rest, "now", lambda: clock() + 3_000_000_000)   # the files count as settled
    shared_cards.forget()

    def page(kind="home", name=None, seconds=60):
        actor = dict(id=name, username=name, administrator=False) if name else None
        return shared_cards.Page(SimpleNamespace(app=app, state=SimpleNamespace(team_actor=actor)), kind, seconds, seconds)
    yield SimpleNamespace(project=project, page=page, api=api, app=app)
    shared_cards.forget()


@pytest.fixture
def clock(monkeypatch):
    began, wall, passed = time.monotonic(), time.time(), [0.]
    monkeypatch.setattr(shared_cards, "time", SimpleNamespace(
        time=lambda: wall + passed[0], monotonic=lambda: began + passed[0], sleep=time.sleep))
    return passed


def written(project):
    """Something was written: the answer for the same files cannot serve."""
    (store.v2_dir(project) / "line-ledger.json").write_text(json.dumps(time.time_ns()), encoding="utf-8")


def out_of_time(page):
    page.computing_until = 0
    return page


def leave(sample, compute, kind="home"):
    return shared_cards.one_answer(sample.page(kind).request, kind, 60, compute)


@pytest.mark.parametrize("time_left", [True, False])
def test_figures_that_become_too_old_while_the_page_goes_on_are_read_again_or_not_counted(sample, clock, time_left):
    sample.page().figures(sample.project, lambda _: "earlier")
    written(sample.project)
    clock[0], taken = 9., []

    def compute():
        page = sample.page()
        if not taken or not time_left:
            out_of_time(page)
        try:
            found, _, at = page.figures(sample.project, lambda _: "now")
        except shared_cards.NotInTime:
            found, at = "not counted", None
        taken.append((found, bool(at)))
        if len(taken) == 1:
            clock[0] = 11.   # the rest of the page
        return found, at
    assert leave(sample, compute) == ("now" if time_left else "not counted", None)
    assert taken == [("earlier", True), ("now" if time_left else "not counted", False)]


def test_a_page_that_is_slow_each_time_leaves_without_figures_of_a_moment_ago(sample, clock):
    """Each round shows other figures and takes too long for them. The last one takes none, so the page answers."""
    rounds = []

    def compute():
        sample.page().figures(sample.project, lambda _: "fresh")
        written(sample.project)
        clock[0] += 4
        try:
            at = out_of_time(sample.page()).figures(sample.project, lambda _: "now")[2]
        except shared_cards.NotInTime:
            at = None
        clock[0] += 7
        rounds.append(bool(at))
        return at
    assert leave(sample, compute) is None and rounds[0] and not rounds[-1]


def test_the_time_of_the_reading_stays_with_the_figures(sample, clock):
    sample.page().figures(sample.project, lambda _: "earlier")
    written(sample.project)
    clock[0] = 5.
    ask = lambda: out_of_time(sample.page()).figures(sample.project, lambda _: "now")  # noqa: E731
    found, computed, at = leave(sample, ask)
    clock[0] = 9.
    assert (found, computed) == ("earlier", False) and leave(sample, ask)[2] == at


@pytest.mark.parametrize("told", ["by the list", "by the files"])
def test_another_project_in_the_same_place_has_no_earlier_figures(sample, monkeypatch, tmp_path, told):
    import shutil

    project, folder = sample.project, Path(sample.project["project_dir"])
    kept = tmp_path / "copy"
    shutil.copytree(folder, kept)
    if told == "by the list":   # the numbers of the files say nothing, as when the same ones are given out again
        monkeypatch.setattr(shared_cards, "_whose", lambda project: project["id"])
    for kind in KINDS:
        sample.page(kind).figures(project, lambda _: "earlier")
    folder.rename(tmp_path / "removed")
    if told == "by the list":
        assert project["id"] not in str(sample.api.get("/api/v2/projects?limit=500").json())
    shutil.copytree(kept, folder)
    written(project)
    for kind in KINDS:
        with pytest.raises(shared_cards.NotInTime):
            out_of_time(sample.page(kind)).figures(project, lambda _: "now")


@pytest.mark.parametrize("finds", ["a page", "a step of the service"])
def test_damage_that_was_read_ends_the_earlier_figures_on_every_page(sample, finds):
    """Also on a page that has taken them already and has not left."""
    import sqlite3

    project, damage = sample.project, sqlite3.DatabaseError("file is not a database")
    for kind in KINDS:
        sample.page(kind).figures(project, lambda _: "earlier")
    written(project)

    def broken(_):
        raise damage
    taken = []

    def compute():
        try:
            taken.append(out_of_time(sample.page("projects")).figures(project, lambda _: "now")[0])
        except shared_cards.NotInTime:
            return "not counted"
        if finds == "a page":
            with pytest.raises(sqlite3.DatabaseError):
                sample.page("today").figures(project, broken)
        else:
            unstarted.suspect(store.v2_dir(project), damage)
        return taken[-1]
    assert leave(sample, compute, "projects") == "not counted" and taken == ["earlier"]
    for kind in KINDS:
        with pytest.raises(shared_cards.NotInTime):
            out_of_time(sample.page(kind)).figures(project, lambda _: "now")


def test_a_page_that_was_closed_says_nothing_of_the_project(sample):
    sample.page().figures(sample.project, lambda _: "earlier")
    written(sample.project)

    def closed(_):
        raise shared_cards.Gone
    with pytest.raises(shared_cards.Gone):
        sample.page().figures(sample.project, closed)
    assert out_of_time(sample.page()).figures(sample.project, lambda _: "now")[0] == "earlier"


def assign(project, role):
    with store.transaction(project) as state:
        state["projectRoles"] = {"a": role}


@pytest.mark.parametrize("late", [False, True], ids=["in time", "no time left"])
def test_what_was_read_under_a_role_for_a_moment_does_not_leave(sample, late):
    """The person is a viewer when they ask and when the answer leaves."""
    project, read = sample.project, []
    assign(project, "viewer")
    page = sample.page("projects", "a")

    def card(row):
        if not read:
            assign(project, "manager")
        read.append(routes._list_card(page.request, row, page.actor)["access"]["role"])
        assign(project, "viewer")
        return read[-1]
    found = page.alone(project, lambda: card(project)) if late else page.figures(project, card)[0]
    assert found == "viewer" and read == ["manager", "viewer"]


def test_a_role_that_never_holds_still_gives_no_answer(sample):
    project = sample.project
    page = sample.page("projects", "a")

    def card():
        assign(project, "manager")
        found = routes._list_card(page.request, project, page.actor)["access"]["role"]
        assign(project, "viewer")
        return found
    assign(project, "viewer")
    with pytest.raises(shared_cards.NotInTime):
        page.alone(project, card)


def test_a_page_that_did_not_come_about_says_nothing_of_the_records(sample, monkeypatch):
    """The same answer whether no place was free for it or what it rests on changed each time."""
    turns = iter(range(100))
    monkeypatch.setattr(shared_cards._Note, "in_time", lambda self: next(turns) < 0)
    with pytest.raises(ApiV2Error) as told:
        leave(sample, lambda: "a page")
    monkeypatch.setattr(record_wait, "PAGE_SECONDS", .01)
    sent = []

    async def ask():
        scope = dict(type="http", method="GET", path="/api/v2/home", headers=[], query_string=b"")
        monkeypatch.setitem(record_wait._rooms, asyncio.get_running_loop(), {scope["path"]: asyncio.Semaphore(0)})

        async def send(message):
            sent.append(message)

        async def receive():
            await asyncio.Event().wait()
        with record_wait.reading(scope) as page:
            await page.answer(None, scope, receive, send)
    asyncio.run(ask())
    body = json.loads(sent[1]["body"])
    assert (sent[0]["status"], body["code"], body["message"]) == (told.value.status, told.value.code, told.value.message)
    assert body["code"] == "page_not_in_time" and "기록" not in body["message"]


def test_the_folder_may_be_named_by_a_link_to_it(sample, tmp_path):
    folder = Path(sample.project["project_dir"])
    sample.page().figures(sample.project, lambda _: "earlier")
    written(sample.project)
    os.symlink(folder.parent, tmp_path / "way")
    shared_cards.damaged(tmp_path / "way" / folder.name)
    with pytest.raises(shared_cards.NotInTime):
        out_of_time(sample.page()).figures(sample.project, lambda _: "now")
