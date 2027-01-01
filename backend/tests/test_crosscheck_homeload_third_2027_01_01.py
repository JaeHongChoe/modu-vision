"""Third reading. Changes between two checks on the way out of the first page."""
from contextvars import Context
from datetime import datetime
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    at_rest, home_summary, review_queue, routes, shared_cards as cards, store, unstarted,
)
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_listed_between_questions_2026_12_30 import listed, renamed  # noqa: F401


class WrongAnswer(AssertionError):
    pass


def expect(actual, wanted):
    if actual != wanted:
        raise WrongAnswer((actual, wanted))


def assign(project, first, second):
    with store.transaction(project) as state:
        state.update(projectRoles={"a": first, "b": second}, passesBeforeTightening=7)


@pytest.fixture
def pages(server, monkeypatch):  # noqa: F811
    app, api = server
    projects = [project_of(app, create(api, name)) for name in ("먼저", "나중")]
    clock = at_rest.now
    monkeypatch.setattr(at_rest, "now", lambda: clock() + 3_000_000_000)
    for project in projects:
        assign(project, "manager", "viewer")
    cards.forget()

    def page(kind, name="a"):
        actor = dict(id=name, username=name, administrator=False)
        req = SimpleNamespace(app=app, state=SimpleNamespace(team_actor=actor))
        return cards.Page(req, kind, 60, 60)
    yield projects, page
    cards.forget()


def direct(page, project):
    if page.kind == "projects":
        return routes._list_card(page.request, project, page.actor)
    if page.kind == "home":
        return home_summary.card(project, page.actor)
    return review_queue.today_card(page.request, project)


@pytest.mark.parametrize("kind", ["projects", "home", "today"])
def test_role_swap_and_short_promotion(pages, kind):
    projects, page = pages
    project = projects[0]
    for roles in (("manager", "viewer"), ("viewer", "manager")):
        assign(project, *roles)
        for who in "abba":
            p = page(kind, who)
            answer = cards.one_answer(p.request, kind, 60, lambda: p.figures(project, lambda row: direct(p, row))[0])
            assert answer == direct(p, project)
    cards.forget()
    p = page(kind)
    seen = []

    def read(row):
        if seen:
            return direct(p, row)
        assign(row, "manager", "manager")
        value = direct(p, row)
        seen.append(value)
        assign(row, "viewer", "manager")
        return value

    result = cards.one_answer(p.request, kind, 60, lambda: p.figures(project, read)[0])
    assert seen and seen[0] != direct(p, project)
    assert result == direct(p, project)


@pytest.mark.parametrize("kind", ["projects", "home", "today"])
@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL16 the first project changes while the second role is checked")
def test_hl16_second_project_in_the_final_check(pages, kind, monkeypatch):
    projects, page = pages
    first, last = projects
    assign(first, "manager", "manager")
    other = page(kind, "b")
    previous = other.figures(first, lambda project: direct(other, project))[0]
    p = page(kind)
    original = p._rights
    finished, changed = [], []

    def rights(row):
        if finished and row is last and not changed:
            assign(first, "viewer", "manager")
            changed.append(True)
        return original(row)

    monkeypatch.setattr(p, "_rights", rights)

    def compute():
        answers = [p.figures(row, lambda project: direct(p, project)) for row in projects]
        print("First answer", kind, "computed here", answers[0][1])
        found = [answer[0] for answer in answers]
        finished.append(found)
        return found

    answer = cards.one_answer(p.request, kind, 60, compute)
    assert changed and finished[0][0] is not None and finished[0][0] == previous
    current = direct(p, first)
    assert current != finished[0][0]
    expect(answer[0], current)


def earlier(page, project):
    page.computing_until = 0
    try:
        return page.figures(project, lambda row: "current")[2]
    except cards.NotInTime:
        return None


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL17 damage after another page replaced the latest reading")
def test_hl17_damage_after_a_new_success(pages):
    projects, page = pages
    project = projects[0]
    p = page("home")
    p.figures(project, lambda row: "first")
    folder = store.v2_dir(project)
    renamed(folder.parent, "새로 읽기")
    selected = []

    def compute():
        when = earlier(page("home"), project)
        if not selected:
            assert when
            selected.append(when)
            assert Context().run(page("home").figures, project, lambda row: "second")[0] == "second"
            unstarted.suspect(folder, sqlite3.DatabaseError("file is not a database"))
        return when

    result = cards.one_answer(p.request, "home", 60, compute)
    assert selected and earlier(page("home"), project) is None
    expect(result, None)


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL18 replacement after the page has selected a figure")
def test_hl18_replace_before_leaving(pages, tmp_path):
    projects, page = pages
    project = projects[0]
    p = page("projects")
    folder = Path(project["project_dir"])
    p.figures(project, lambda row: direct(p, row))
    renamed(folder, "바뀐 이름")
    selected = []

    def compute():
        when = earlier(page("projects"), project)
        if not selected:
            assert when
            selected.append(when)
            folder.rename(tmp_path / "before")
            shutil.copytree(tmp_path / "before", folder)
        return when

    result = cards.one_answer(p.request, "projects", 60, compute)
    assert selected and earlier(page("projects"), project) is None
    expect(result, None)


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL19 a delay after the last check and before writing the response")
def test_hl19_time_at_http_response(listed, monkeypatch):  # noqa: F811
    api, base, folder, _, _ = listed
    pid = base.rsplit("/", 1)[1]
    first = next(answer for answer in cards._latest.values()
                 if isinstance(answer.value, dict) and answer.value.get("id") == pid)
    elapsed = [9.4]
    monkeypatch.setattr(cards, "time", SimpleNamespace(
        time=lambda: first.note.began + elapsed[0], monotonic=lambda: first.at + elapsed[0]))
    renamed(folder, "읽은 뒤")
    monkeypatch.setattr(routes, "LIST_COMPUTE_SECONDS", -1)
    computed = cards._one_answer
    chosen = []

    def before_serialization(*args, **kwargs):
        body = computed(*args, **kwargs)
        chosen.append(next(item for item in body["items"] if item["id"] == pid).get("readAt"))
        elapsed[0] += 1
        return body

    monkeypatch.setattr(cards, "_one_answer", before_serialization)
    response = api.get("/api/v2/projects").raise_for_status()
    assert chosen
    at = next(item for item in response.json()["items"] if item["id"] == pid).get("readAt")
    if at:
        assert at == chosen[0]
        expect(cards.time.time() - datetime.fromisoformat(at).timestamp() <= 10, True)


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL20 Today says that an empty project is indexing records")
def test_hl20_today_without_time(server, monkeypatch):  # noqa: F811
    app, api = server
    pid = create(api, "빈 프로젝트")
    folder = store.v2_dir(project_of(app, pid))
    assert not (folder / at_rest.LEDGER).exists()
    cards.forget()
    monkeypatch.setattr(review_queue, "COMPUTE_SECONDS", -1)
    path = f"/api/v2/projects/{pid}/review?summary=true&includeOtherProjects=true"
    answer = api.get(path).raise_for_status().json()
    expect(answer["unavailable"].get(pid) == "records_preparing", False)


def test_three_transient_roles(pages):
    projects, page = pages
    project = projects[0]
    p = page("projects", "b")
    seen = []

    def transient(row):
        if len(seen) >= 3:
            return direct(p, row)
        assign(row, "manager", "manager")
        answer = direct(p, row)
        assign(row, "manager", "viewer")
        seen.append(answer["access"]["role"])
        return answer

    try:
        answer = p.figures(project, transient)[0]
    except cards.NotInTime:
        answer = None
    assert seen == ["manager"] * 3
    assert answer is None or answer == direct(p, project)
    print("Fourth reading returned", answer and answer["access"]["role"])


@pytest.mark.xfail(strict=True, raises=WrongAnswer, reason="HL20 Home calls a lock on the role settings an index refill")
def test_hl20_home_with_busy_settings(pages, monkeypatch):
    projects, page = pages
    p = page("home")
    project = projects[0]
    assert not (store.v2_dir(project) / at_rest.LEDGER).exists()

    def locked(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(home_summary, "visible_projects", lambda request: iter([project]))
    monkeypatch.setattr(home_summary, "_item", locked)
    monkeypatch.setattr(unstarted, "settings", locked)
    try:
        answer = home_summary._summary(p.request, 100, 0)
    except ApiV2Error as exc:
        assert exc.status == 503
        expect(exc.code == "records_preparing", False)
    else:
        assert answer["stoppedProjects"] or answer["uncounted"]
