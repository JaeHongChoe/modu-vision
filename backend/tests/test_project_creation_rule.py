"""Who may start a new inspection on a team server, and that roles chosen with a new account are stored together
with it. The home screen hides "새 검사" by the same rule (web/src/domain/teamStart.ts); the server decides."""
import pytest

from backend.tests.test_team_server import PASSWORD, login, team  # noqa: F401  (fixture)

PROJECTS = "/api/v2/projects"


def member_id(app, name="member"):
    return next(user["id"] for user in app.state.accounts.users() if user["username"] == name)


def create(client, headers, name="새 검사", **body):
    return client.post(PROJECTS, headers=headers, json={"name": name, "task": "classification", **body})


def test_a_member_who_sees_no_project_creates_the_first_one_and_owns_it(team):  # noqa: F811
    _, client = team
    member = login(client, "member")
    made = create(client, member)
    assert made.status_code == 201, made.text
    assert made.json()["access"]["role"] == "manager"
    assert create(client, member, "둘째").status_code == 201  # an owner keeps the right


@pytest.mark.parametrize("assigned", [None, "viewer", "inspector", "labeller"])
def test_only_inspector_labeller_or_viewer_work_cannot_create_projects(team, assigned):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    path = PROJECTS + "/" + create(client, admin, "관리자의 프로젝트").json()["id"]  # team default: viewer
    if assigned:
        assert client.put(path + "/access/assignment", headers=admin,
                          json={"userId": member_id(app), "role": assigned}).is_success
    member = login(client, "member")
    before = len(client.get(PROJECTS).json()["items"])
    refused = create(client, member)
    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "project_creation_not_allowed"
    assert "담당자나 관리자" in refused.json()["message"]
    sample = client.post("/api/v2/sample-project", headers=member)
    assert sample.status_code == 403 and sample.json()["code"] == "project_creation_not_allowed"
    assert len(client.get(PROJECTS).json()["items"]) == before  # nothing was made


@pytest.mark.parametrize("how", ["manager", "team_default"])
def test_operating_work_in_one_project_is_enough_to_create(team, how):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    create(client, admin, "보기만")
    if how == "manager":
        path = PROJECTS + "/" + create(client, admin, "담당").json()["id"]
        assert client.put(path + "/access/assignment", headers=admin,
                          json={"userId": member_id(app), "role": "manager"}).is_success
    else:
        assert create(client, admin, "팀원", teamDefaultRole="team").status_code == 201
    member = login(client, "member")
    assert create(client, member).status_code == 201
    # The sample route is open by the same rule (503 only when this checkout has no sample photos).
    assert client.post("/api/v2/sample-project", headers=member).status_code in (200, 503)


def test_projects_a_member_cannot_see_do_not_limit_them(team):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    path = PROJECTS + "/" + create(client, admin, "지정한 사람만").json()["id"]
    assert client.put(path + "/access", headers=admin,
                      json={"mode": "assigned", "losingAccess": [member_id(app)]}).is_success
    member = login(client, "member")
    assert client.get(PROJECTS).json()["items"] == []
    assert create(client, member).status_code == 201


def test_administrators_and_the_single_user_install_are_not_limited(team):  # noqa: F811
    from types import SimpleNamespace
    from backend.api.v2.access import may_create_project
    app, client = team
    admin = login(client, "admin")
    assert create(client, admin, "하나").status_code == 201 and create(client, admin, "둘").status_code == 201
    # No signed-in actor: the single-user install and the process token.
    assert may_create_project(SimpleNamespace(app=app.state.core, state=SimpleNamespace()), None) is True


def new_user(client, headers, **body):
    return client.post("/api/session/users", headers=headers,
                       json={"username": "inspector-a", "password": PASSWORD, **body})


def roles_of(client, path, user_id):
    people = client.get(path + "/access").json()["users"]
    return next((person for person in people if person["userId"] == user_id), None)


def test_roles_chosen_with_a_new_account_are_stored_with_it(team):  # noqa: F811
    _, client = team
    admin = login(client, "admin")
    first = create(client, admin, "첫째", teamDefaultRole="team").json()["id"]
    second = create(client, admin, "둘째").json()["id"]
    third = create(client, admin, "셋째").json()["id"]
    made = new_user(client, admin, projectRoles={first: "inspector", second: "labeller"})
    assert made.status_code == 200, made.text
    uid = made.json()["id"]
    assert roles_of(client, f"{PROJECTS}/{first}", uid) | {"username": None} == dict(
        userId=uid, username=None, role="inspector", usesDefault=False)
    assert roles_of(client, f"{PROJECTS}/{second}", uid)["role"] == "labeller"
    assert roles_of(client, f"{PROJECTS}/{third}", uid)["usesDefault"] is True
    history = client.get(f"{PROJECTS}/{first}/access").json()["history"]
    assert history[-1] | {"at": None} == dict(event="assign", at=None, actor="admin", userId=uid,
                                              role="inspector", withNewAccount=True)
    # The new inspector is limited from the first sign-in: no project of their own.
    login(client, "admin")  # (the fixture's client holds one session at a time)
    person = login(client, "inspector-a")
    assert create(client, person).status_code == 403


def test_an_unknown_project_refuses_the_account_and_stores_nothing(team):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    known = create(client, admin, "있는 프로젝트").json()["id"]
    refused = new_user(client, admin, projectRoles={known: "inspector", "0" * 8: "viewer"})
    assert refused.status_code == 404 and refused.json()["code"] == "unknown_project"
    assert refused.json()["details"] == {"projects": ["0" * 8]}
    assert all(user["username"] != "inspector-a" for user in app.state.accounts.users())
    assert client.get(f"{PROJECTS}/{known}/access").json()["history"] == []
    assert new_user(client, admin, projectRoles={known: "owner"}).status_code == 422  # not an assignable role


def test_a_refused_account_takes_its_reserved_roles_back(team):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    project = create(client, admin, "역할").json()["id"]
    # A name creation refuses is refused before any role is stored.
    taken = client.post("/api/session/users", headers=admin,
                        json={"username": "member", "password": PASSWORD, "projectRoles": {project: "viewer"}})
    assert taken.status_code == 422 and taken.json()["code"] == "username_taken"
    assert client.get(f"{PROJECTS}/{project}/access").json()["history"] == []

    # The account store refuses after the roles were stored (here: the name is taken in between).
    accounts = app.state.accounts
    original = accounts.check_new_account
    accounts.check_new_account = lambda *args, **kwargs: None
    try:
        late = client.post("/api/session/users", headers=admin,
                           json={"username": "member", "password": PASSWORD, "projectRoles": {project: "viewer"}})
    finally:
        accounts.check_new_account = original
    assert late.status_code == 422 and late.json()["code"] == "username_taken"
    access = client.get(f"{PROJECTS}/{project}/access").json()
    events = [(entry["event"], entry["role"], entry.get("reason")) for entry in access["history"]]
    assert events == [("assign", "viewer", None), ("assign", None, "account_not_created")]
    from backend.api.v2 import store
    from backend.api.v2.paging import project_page
    from types import SimpleNamespace
    request = SimpleNamespace(app=app.state.core, state=SimpleNamespace(team_actor=None))
    state = store.read_state(next(p for p in project_page(request, 0, 100) if p["id"] == project))
    assert state.get("projectRoles") == {}


def test_a_role_that_cannot_be_stored_leaves_no_account_and_no_partial_roles(team, monkeypatch):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    first = create(client, admin, "첫째").json()["id"]
    second = create(client, admin, "둘째").json()["id"]
    from backend.api.v2 import access, store
    real = store.transaction
    calls = []

    def failing(project):
        calls.append(project["id"])
        if project["id"] == second and calls.count(second) == 1:
            raise OSError("disk full")
        return real(project)

    monkeypatch.setattr(access.store, "transaction", failing)
    refused = new_user(client, admin, projectRoles={first: "inspector", second: "inspector"})
    monkeypatch.setattr(access.store, "transaction", real)
    assert refused.status_code == 503 and refused.json()["code"] == "roles_not_saved"
    assert all(user["username"] != "inspector-a" for user in app.state.accounts.users())
    for project in (first, second):
        users = client.get(f"{PROJECTS}/{project}/access").json()["users"]
        assert all(person["usesDefault"] or person["role"] == "admin" for person in users)
    # The same request succeeds afterwards.
    assert new_user(client, admin, projectRoles={first: "inspector", second: "inspector"}).status_code == 200
