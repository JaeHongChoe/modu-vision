"""Whose answer it is. HL1 and HL2 of the first reading, from the side of the people."""
import json
import sqlite3
import threading
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend.api.v2 import access, at_rest, routes, shared_cards, store, unstarted
from backend.tests.test_api_v2 import create
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_home_under_load_2026_12_30 import in_threads, until
from backend.tests.test_team_server import login, team  # noqa: F401  (team: fixture)

LONG = 120


@pytest.fixture(autouse=True)
def settled(monkeypatch):
    clock = at_rest.now
    monkeypatch.setattr(at_rest, "now", lambda: clock() + 3 * 10**9)
    monkeypatch.setattr(unstarted, "SETTLED", 0)
    shared_cards.forget()
    yield
    shared_cards.forget()


def rows(api, route):
    found = api.get(f"/api/v2/{route}?limit=500").raise_for_status().json()["items"]
    return {row.get("projectId", row.get("id")): row for row in found}


def test_a_right_taken_away_in_the_log_alone_is_refused_at_the_next_request(team):  # noqa: F811
    app, api = team
    with api:
        api.headers.update(login(api, "admin"))
        pid = create(api, "맡긴 프로젝트")
        project = project_of(app.state.core, pid)
        users = api.get("/api/session/users").raise_for_status().json()
        member = next(row["id"] for row in users["users"] if row["username"] == "member")
        with store.transaction(project) as state:
            state.update(accessMode="assigned", projectRoles={member: "viewer"})
        api.cookies.clear()
        api.headers.update(login(api, "member"))
        for _ in range(2):
            assert all(rows(api, route)[pid]["access"]["role"] == "viewer" for route in ("home", "projects"))
        kept = [key for key in shared_cards._kept if json.loads(key[0])[1] == project["project_dir"]]
        assert len(kept) == 2   # one of each page, for these rights
        assert api.get(f"/api/v2/projects/{pid}").status_code == 200
        path = store.v2_dir(project) / "catalog.sqlite"
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("pragma journal_mode=wal").fetchone() == ("wal",)
            db.execute("pragma wal_autocheckpoint=0")
            db.execute("pragma wal_checkpoint(truncate)")
            assert all(pid in rows(api, route) for route in ("home", "projects"))
            file = at_rest.mark(path)
            db.execute("update meta set body=json_set(body,'$.projectRoles',json('{}'))")
            db.commit()
            assert at_rest.mark(path) == file   # the file by itself says nothing of it
            assert not access.visible(project, dict(id=member, username="member", administrator=False))
            assert not any(pid in rows(api, route) for route in ("home", "projects"))
            assert api.get(f"/api/v2/projects/{pid}").status_code == 404


def test_each_of_three_people_gets_the_card_of_their_own_rights(team):  # noqa: F811
    app, api = team
    core = app.state.core
    with api:
        api.headers.update(login(api, "admin"))
        project = project_of(core, create(api, "세 사람"))
    with store.transaction(project) as state:
        state["projectRoles"] = dict(a="viewer", b="viewer", c="manager")

    def ask(name, before=lambda: None):
        actor = dict(id=name, username=name, administrator=False)
        page = shared_cards.Page(SimpleNamespace(app=core, state=SimpleNamespace(team_actor=actor)), "projects", LONG, LONG)

        def compute():
            before()
            return routes._list_card(page.request, project, actor)
        card, computed = page.ask(project, compute)
        return card["access"]["role"], computed
    began, go = threading.Event(), threading.Event()

    def promoted():
        if not began.is_set():
            began.set()
            assert go.wait(LONG)
            with store.transaction(project) as state:
                state["projectRoles"]["a"] = "manager"
    first = in_threads([lambda: ask("a", promoted)])
    assert began.wait(LONG)
    second = in_threads([lambda: ask("b")])   # the same rights as the first one had: waits for this answer
    until(lambda: shared_cards._guard._waiters)
    go.set()
    assert first() == [("manager", True)] and second() == [("viewer", True)]
    # What was asked for before the change is not kept, whoever computed it. From now on each kind of rights has its own.
    assert [ask(name) for name in "bc"] == [("viewer", True), ("manager", True)]
    assert [ask(name) for name in "abc"] == [("manager", False), ("viewer", False), ("manager", False)]


def test_a_page_whose_rights_change_before_it_is_given_away_is_made_again(team):  # noqa: F811
    app, api = team
    core = app.state.core
    with api:
        api.headers.update(login(api, "admin"))
        project = project_of(core, create(api, "한 화면"))
    with store.transaction(project) as state:
        state["projectRoles"] = dict(a="manager")
    actor, made = dict(id="a", username="a", administrator=False), []
    request = SimpleNamespace(app=core, state=SimpleNamespace(team_actor=actor))

    def compute():
        page = shared_cards.Page(request, "projects", LONG, LONG)
        card = page.ask(project, lambda: routes._list_card(request, project, actor))[0]
        if not made:
            with store.transaction(project) as state:
                state["projectRoles"]["a"] = "viewer"
        made.append(card["access"]["role"])
        return made[-1]
    assert shared_cards.one_answer(request, "q", LONG, compute) == "viewer" and made == ["manager", "viewer"]
