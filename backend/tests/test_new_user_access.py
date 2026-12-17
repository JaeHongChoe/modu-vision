"""The account form must show both chosen and inherited project roles before saving."""
import hashlib
import json

import pytest

from backend.tests.test_project_creation_rule import PROJECTS, create, new_user, roles_of
from backend.tests.test_team_server import login, team  # noqa: F401


def review(client):
    rows = client.get(PROJECTS).json()["items"]
    reviewed = sorted([p["id"], p["name"], p["access"]["newUserMode"], p["access"]["teamDefaultRole"]]
                      for p in rows)
    return hashlib.sha256(json.dumps(reviewed, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def change(client, admin, project_id, mode, role):
    path = f"{PROJECTS}/{project_id}/access"
    losing = client.get(path, params={"preview": mode}).json()["losingAccess"]
    assert client.put(path, headers=admin,
                      json={"mode": mode, "defaultRole": role, "losingAccess": losing}).is_success


def test_admin_sees_unassigned_access_even_for_identical_names(team):  # noqa: F811
    _, client = team
    admin = login(client, "admin")
    first = create(client, admin, "같은 이름", teamDefaultRole="inspector").json()["id"]
    second = create(client, admin, "같은 이름").json()["id"]
    change(client, admin, second, "assigned", "viewer")
    rows = {p["id"]: p["access"] for p in client.get(PROJECTS).json()["items"]}
    assert rows[first]["newUserMode"] == "team" and rows[first]["teamDefaultRole"] == "inspector"
    assert rows[second]["newUserMode"] == "assigned"
    made = new_user(client, admin, projectReview=review(client))
    assert made.status_code == 200
    identifier = made.json()["id"]
    assert roles_of(client, f"{PROJECTS}/{first}", identifier)["role"] == "inspector"
    assert roles_of(client, f"{PROJECTS}/{second}", identifier)["role"] is None
    login(client, "member")
    mine = client.get(PROJECTS).json()["items"]
    assert len(mine) == 1 and mine[0]["id"] == first
    assert "newUserMode" not in mine[0]["access"]


@pytest.mark.parametrize("case", ["added", "removed", "renamed", "default", "mode", "during_reservation"])
def test_stale_inherited_access_refuses_account_and_releases_roles(team, monkeypatch, case):  # noqa: F811
    from backend.api.v2 import access
    app, client = team
    admin = login(client, "admin")
    first = create(client, admin, "첫 검사").json()["id"]
    second = create(client, admin, "검사 확인").json()["id"]
    path = f"{PROJECTS}/{second}"
    before = review(client)
    if case == "added":
        assert create(client, admin, "추가", teamDefaultRole="team").is_success
    elif case == "removed":
        assert client.delete(path, headers=admin).is_success
    elif case == "renamed":
        assert client.patch(path, headers=admin, json={"name": "변경"}).is_success
    elif case == "mode":
        change(client, admin, second, "assigned", "viewer")
    elif case == "during_reservation":
        reserve = access.reserve_roles

        def changed(*args, **kwargs):
            result = reserve(*args, **kwargs)
            change(client, admin, second, "team", "team")
            return result

        monkeypatch.setattr(access, "reserve_roles", changed)
    else:
        change(client, admin, second, "team", "team")
    selected = {first: "labeller"} if case in ("added", "renamed", "during_reservation") else {}
    denied = new_user(client, admin, projectReview=before, projectRoles=selected)
    assert denied.status_code == 412 and denied.json()["code"] == "new_user_projects_changed"
    assert not any(u["username"] == "inspector-a" for u in app.state.accounts.users())
    from backend.api.v2 import store
    project = next(p for p in _projects(app) if p["id"] == first)
    assert not store.read_state(project).get("projectRoles")
    refreshed = review(client)
    assert refreshed != before
    accepted = new_user(client, admin, projectReview=refreshed, projectRoles=selected)
    assert accepted.status_code == 200
    if selected:
        person = roles_of(client, f"{PROJECTS}/{first}", accepted.json()["id"])
        assert person["role"] == "labeller" and not person["usesDefault"]


def _projects(app):
    from types import SimpleNamespace
    from backend.api.v2.paging import project_page
    return project_page(SimpleNamespace(app=app.state.core, state=SimpleNamespace()), 0, 100)


def test_first_user_project_is_not_silently_inherited(team):  # noqa: F811
    _, client = team
    admin = login(client, "admin")
    empty = review(client)
    assert create(client, admin, "첫 프로젝트").is_success
    assert new_user(client, admin, projectReview=empty).status_code == 412
    assert new_user(client, admin, projectReview="malformed").status_code == 422
    assert new_user(client, admin, projectReview=review(client)).status_code == 200


@pytest.mark.parametrize("selected", [True, False])
def test_access_change_waits_for_the_account_to_be_visible(team, monkeypatch, selected):  # noqa: F811
    """A pending change to assigned-only must see the newly admitted member in its losing list."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN

    app, client = team
    admin = login(client, "admin")
    other = TestClient(app, base_url=ORIGIN)
    headers = login(other, "admin")
    first = create(client, admin, "여는 검사").json()["id"]
    second = create(client, admin, "별도 역할").json()["id"]
    before = review(client)
    path = f"{PROJECTS}/{first}/access"
    losing = other.get(path, params={"preview": "assigned"}).json()["losingAccess"]
    inserting, trying, resume = Event(), Event(), Event()
    gate = Lock()

    class Gate:
        def __enter__(self):
            if inserting.is_set():
                trying.set()
            gate.acquire()

        def __exit__(self, *exc):
            gate.release()

    def delay(*args, **kwargs):
        assert gate.locked()
        inserting.set()
        assert resume.wait(15)
        return original(*args, **kwargs)

    original = app.state.accounts.create_user
    monkeypatch.setattr(app.state.accounts, "create_user", delay)
    monkeypatch.setattr(app.state.core.state, "team_access_lock", Gate())
    with ThreadPoolExecutor(max_workers=2) as pool:
        creation = pool.submit(new_user, client, admin, projectReview=before,
                               projectRoles={second: "inspector"} if selected else {})
        try:
            assert inserting.wait(15)
            update = pool.submit(other.put, path, headers=headers,
                                 json={"mode": "assigned", "losingAccess": losing})
            assert trying.wait(15)
            assert not update.done()
        finally:
            resume.set()
        assert creation.result(timeout=15).status_code == 200
        refused = update.result(timeout=15)
    assert refused.status_code == 409
    assert refused.json()["code"] == "access_preview_changed"
    assert creation.result().json()["id"] in client.get(path, params={"preview": "assigned"}).json()["losingAccess"]


def test_project_role_indices_follow_the_review_order_not_the_display_order(team):  # noqa: F811
    _, client = team
    admin = login(client, "admin")
    projects = sorted(create(client, admin, "같은 이름", teamDefaultRole="team").json()["id"]
                      for _ in range(6))
    change(client, admin, projects[2], "assigned", "viewer")
    indices = {"manager": [5], "inspector": [3, 1], "viewer": [2], "labeller": [0]}
    body = dict(projectReview=review(client), projectRoleIndices=indices)
    result = new_user(client, admin, **body)
    assert result.status_code == 200
    uid = result.json()["id"]
    expected = ["labeller", "inspector", "viewer", "inspector", "team", "manager"]
    for index, project_id in enumerate(projects):
        row = roles_of(client, f"{PROJECTS}/{project_id}", uid)
        assert (row["role"], row["usesDefault"]) == (expected[index], index == 4)
    assert new_user(client, login(client, "member"), **body).status_code == 403


def test_unbound_ambiguous_or_invalid_project_positions_never_create_an_account(team):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    known = create(client, admin, "접근 확인").json()["id"]
    current = review(client)
    invalid = [
        None, {}, {"owner": [0]}, {"team": [0]}, {"inspector": []},
        {"viewer": [0, 0]}, {"viewer": [0], "manager": [0]}, {"labeller": [0, 1]},
        {"manager": [-1]}, {"inspector": ["0"]}, {"viewer": [0.0]}, {"viewer": [False]},
    ]
    for indices in invalid:
        refused = new_user(client, admin, projectReview=current, projectRoleIndices=indices)
        assert refused.status_code == 422 and refused.json()["code"] == "invalid_account", indices
    valid = {"viewer": [0]}
    assert new_user(client, admin, projectRoleIndices=valid).status_code == 422
    for other in ({}, {known: "manager"}):
        refused = new_user(client, admin, projectReview=current, projectRoles=other, projectRoleIndices=valid)
        assert refused.status_code == 422
    assert client.get(f"{PROJECTS}/{known}/access").json()["history"] == []
    assert not any(u["username"] == "inspector-a" for u in app.state.accounts.users())


def test_project_role_indices_check_the_total_across_all_roles_and_keep_the_body_limit(team):  # noqa: F811
    from pydantic import ValidationError
    from backend.team_server import TeamNewUser
    from backend.tests.test_team_server import PASSWORD

    _, client = team
    admin = login(client, "admin")
    current = review(client)
    indices = {"viewer": list(range(250)), "inspector": list(range(250, 500))}
    fields = dict(username="inspector-a", password=PASSWORD, projectReview=current)
    request = TeamNewUser(**fields, projectRoleIndices=indices)
    assert request.projectRoleIndices == indices
    assert len(request.model_dump_json(exclude_unset=True).encode()) <= 8192
    with pytest.raises(ValidationError):
        TeamNewUser(**fields, projectRoleIndices={**indices, "labeller": [500]})
    long_form = {f"{n:08x}": "inspector" for n in range(500)}
    assert new_user(client, admin, projectReview=current, projectRoles=long_form).status_code == 413


def test_changed_review_order_or_defaults_refuse_indexed_roles_and_remove_reservations(
        team, monkeypatch):  # noqa: F811
    from backend.api.v2 import access, store
    app, client = team
    admin = login(client, "admin")
    first = create(client, admin, "첫 검사").json()["id"]
    before = review(client)
    second = create(client, admin, "추가 검사").json()["id"]
    assert new_user(client, admin, projectReview=before, projectRoleIndices={"manager": [0]}).status_code == 412
    reserve = access.reserve_roles

    def changed(*args, **kwargs):
        result = reserve(*args, **kwargs)
        change(client, admin, second, "assigned", "viewer")
        return result

    monkeypatch.setattr(access, "reserve_roles", changed)
    positions = {"inspector": [sorted([first, second]).index(first)]}
    denied = new_user(client, admin, projectReview=review(client), projectRoleIndices=positions)
    assert denied.status_code == 412 and denied.json()["code"] == "new_user_projects_changed"
    assert not any(u["username"] == "inspector-a" for u in app.state.accounts.users())
    for project in _projects(app):
        assert not store.read_state(project).get("projectRoles")
