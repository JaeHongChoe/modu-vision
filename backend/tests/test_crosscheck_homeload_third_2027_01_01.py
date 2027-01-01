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


@pytest.mark.parametrize("changes", [1, 3])
def test_hl16_a_return_to_the_same_role_counts_as_a_change(pages, monkeypatch, changes):
    projects, page = pages
    first, last = projects
    p = page("projects")
    original = p._rights
    rounds, changed = [], []

    def rights(row):
        if row is last and len(changed) < min(changes, len(rounds)):
            assign(first, "viewer", "viewer")
            assign(first, "manager", "viewer")
            changed.append(True)
        return original(row)

    monkeypatch.setattr(p, "_rights", rights)

    def compute():
        for project in projects:
            p.figures(project, lambda row: direct(p, row))
        rounds.append(True)
        return len(rounds)

    if changes == 1:
        assert cards.one_answer(p.request, "projects", 60, compute) == 2
    else:
        with pytest.raises(ApiV2Error) as failed:
            cards.one_answer(p.request, "projects", 60, compute)
        assert (failed.value.status, failed.value.code) == (503, "page_not_in_time")
        assert len(rounds) == 3
    assert len(changed) == changes


def test_hl16_waiter_checks_the_walk_again(pages, monkeypatch):
    """Offer a completed walk as if this request had been waiting before that walk began."""
    import json

    projects, page = pages
    first, last = projects
    walker, waiter = page("home"), page("home")
    person = json.dumps(walker.actor, sort_keys=True)
    key = id(walker.request.app), "home", person
    offer = cards._Answer(0, None, person)
    token = cards._note.set(offer.note)
    try:
        offer.value = [walker.figures(row, lambda project: direct(walker, project))[0] for row in projects]
    finally:
        cards._note.reset(token)
    offer.number = cards._number + 2
    offer.rights = offer.note.rights()
    offer.whole = offer.done = True
    monkeypatch.setitem(cards._answers, key, offer)
    original = walker._rights
    changed = []

    def rights(row):
        if row is last and not changed:
            del cards._answers[key]
            assign(first, "viewer", "viewer")
            changed.append(True)
        return original(row)

    monkeypatch.setattr(walker, "_rights", rights)
    found = cards.one_answer(waiter.request, "home", 60, lambda: [
        waiter.figures(row, lambda project: direct(waiter, project))[0] for row in projects])
    assert changed and found != offer.value
    assert found == [direct(waiter, row) for row in projects]


def test_hl17_many_other_reports_cannot_erase_recent_damage(pages, monkeypatch, tmp_path):
    projects, page = pages
    project = projects[0]
    p = page("home")
    p.figures(project, lambda row: "before")
    renamed(Path(project["project_dir"]), "다음")
    chosen = []

    def compute():
        when = earlier(page("home"), project)
        if not chosen:
            assert when
            chosen.append(when)
            Context().run(page("home").figures, project, lambda row: "after")
            monkeypatch.setattr(cards, "KEEP", 2)
            cards.damaged(project["project_dir"])
            for i in range(4):
                cards.damaged(tmp_path / str(i))
        return when

    assert cards.one_answer(p.request, "home", 60, compute) is None
    assert chosen


def test_hl16_recent_commits_in_one_clock_tick(pages, monkeypatch):
    """A fixed file stamp must not conceal two commits on a catalogue that has just been written."""
    projects, page = pages
    first, last = projects
    p = page("home")
    path = str(store.v2_dir(first) / "catalog.sqlite")
    stamp = at_rest.store_mark
    recent = stamp(path)
    monkeypatch.setattr(at_rest, "now", lambda: recent[0][3])
    monkeypatch.setattr(at_rest, "store_mark", lambda file: recent if str(file) == path else stamp(file))
    note = cards._Note()
    note.add(first, lambda: p._rights(first), p._rights(first))

    def change_back():
        assign(first, "viewer", "viewer")
        assign(first, "manager", "viewer")
        return p._rights(last)

    note.add(last, change_back, p._rights(last))
    assert note.rights_now() != note.rights()
    assert [p._rights(project) for project in projects] == note.rights()


@pytest.mark.parametrize("kind", ["projects", "home", "today"])
def test_hl19_expired_after_the_body_was_written(listed, monkeypatch, kind):  # noqa: F811
    import time

    api, base, folder, _, _ = listed
    pid = base.rsplit("/", 1)[1]
    path = {"projects": "/api/v2/projects", "home": "/api/v2/home",
            "today": base + "/review?summary=true&includeOtherProjects=true"}[kind]
    api.get(path).raise_for_status()
    renamed(folder, "다시 확인")
    for module, key in ((routes, "LIST_COMPUTE_SECONDS"), (home_summary, "COMPUTE_SECONDS"),
                        (review_queue, "COMPUTE_SECONDS")):
        monkeypatch.setattr(module, key, -1)
    delay = []
    monkeypatch.setattr(cards, "time", SimpleNamespace(
        time=lambda: time.time() + sum(delay), monotonic=lambda: time.monotonic() + sum(delay)))
    render = cards._Rendered.__init__

    def pause(response, *args):
        render(response, *args)
        assert b'"readAt"' in response.body
        delay.append(11)

    monkeypatch.setattr(cards._Rendered, "__init__", pause)
    result = api.get(path).raise_for_status().json()
    assert delay == [11]
    if kind == "today":
        assert pid not in result.get("readAt", {}) and result["unavailable"][pid] == "page_not_in_time"
    elif kind == "home":
        assert pid in [row["projectId"] for row in result["uncounted"]]
    else:
        row, = [item for item in result["items"] if item["id"] == pid]
        assert not row.get("readAt") and row["name"] == "다시 확인"
