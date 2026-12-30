"""Project membership checks cover the whole list before any access write."""
import pytest

from backend.api.v2 import store
from backend.api.v2.access import OWNER_ROLE, member_revision
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_team_server import PASSWORD, login

pytest_plugins = ["backend.tests.test_team_server"]


def project_with_member(team):
    _, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin,
                          json={"name": "명단 변경", "teamDefaultRole": "viewer"}).json()
    path = f"/api/v2/projects/{project['id']}/access"
    current = client.get(path).json()
    user = next(u for u in current["users"] if u["usesDefault"])
    return client, admin, path, current, user["userId"]


def leave_role(team, path, uid, role):
    """An individual role on the owner, as an installation of an earlier version has it stored."""
    with store.transaction(project_of(team[0].state.core, path.split("/")[-2])) as state:
        state.setdefault("projectRoles", {})[uid] = role


def person(client, path, uid):
    return next(u for u in client.get(path).json()["users"] if u["userId"] == uid)


@pytest.mark.parametrize("action", ["owner", "mode", "default", "assignment"])
def test_access_write_refuses_an_older_membership_snapshot(team, action):
    client, headers, path, first, uid = project_with_member(team)
    request = {
        "mode": ("", {"mode": "assigned", "losingAccess": first["losingAccess"]}),
        "default": ("", {"mode": "team", "defaultRole": "inspector"}),
        "assignment": ("/assignment", {"userId": uid, "role": "manager"}),
        "owner": ("/owner", {"userId": uid}),
    }
    suffix, body = request[action]
    before = {**headers, "X-MV-Access-Review": member_revision(first)}
    client.put(path, headers=headers, json={"mode": "team", "defaultRole": "labeller"}).raise_for_status()
    latest = client.get(path).json()
    assert latest["losingAccess"] == first["losingAccess"]
    result = client.put(path + suffix, headers=before, json=body)
    assert result.status_code == 412
    assert result.json()["code"] == "revision_changed"
    assert client.get(path).json() == latest
    accepted = client.put(path + suffix, headers={**headers, "X-MV-Access-Review": member_revision(latest)}, json=body)
    assert accepted.status_code == 200


def test_nobody_gives_an_individual_role_to_the_owner(team):
    """The owner themself, another manager of the project and the server administrator (W7)."""
    client, headers, path, first, uid = project_with_member(team)
    client.put(path + "/owner", headers=headers, json={"userId": uid}).raise_for_status()
    other = team[0].state.accounts.create_user("lead", PASSWORD)["id"]
    client.put(path + "/assignment", headers=headers, json={"userId": other, "role": "manager"}).raise_for_status()
    owner = next(u["username"] for u in first["users"] if u["userId"] == uid)
    for who in (owner, "lead", "admin"):
        headers = login(client, who)
        before = client.get(path).json()
        for role in ("manager", "inspector", "viewer", "labeller"):
            answer = client.put(path + "/assignment", headers=headers, json={"userId": uid, "role": role})
            assert (answer.status_code, answer.json()["code"], answer.json()["message"]) == (409, "owner_role", OWNER_ROLE)
        assert client.get(path).json() == before
        # No role is no assignment: it takes a standing one away, and the owner has none.
        client.put(path + "/assignment", headers=headers, json={"userId": uid, "role": None}).raise_for_status()
        assert client.get(path).json()["users"] == before["users"]
    row = person(client, path, uid)
    assert (row["role"], row["roleAfterTransfer"]) == ("manager", "viewer")   # what the project gives everybody


@pytest.mark.parametrize("standing", ["manager", "inspector"])
def test_a_role_that_stands_on_an_owner_is_shown_and_the_administrator_takes_it_away(team, standing):
    client, headers, path, _, uid = project_with_member(team)
    client.put(path + "/owner", headers=headers, json={"userId": uid}).raise_for_status()
    leave_role(team, path, uid, standing)
    row = person(client, path, uid)
    assert (row["role"], row["roleAfterTransfer"]) == (standing, standing)
    client.put(path + "/assignment", headers=headers, json={"userId": uid, "role": None}).raise_for_status()
    row = person(client, path, uid)
    assert (row["role"], row["roleAfterTransfer"]) == ("manager", "viewer")


@pytest.mark.parametrize("standing, afterwards", [(None, "viewer"), ("manager", "manager"), ("inspector", "inspector")])
def test_a_transfer_leaves_the_former_owner_their_role_and_takes_the_new_owners(team, standing, afterwards):
    client, headers, path, first, uid = project_with_member(team)
    server_admin = next(u for u in first["users"] if u["role"] == "admin")
    client.put(path + "/assignment", headers=headers, json={"userId": uid, "role": "labeller"}).raise_for_status()
    client.put(path + "/owner", headers=headers, json={"userId": uid}).raise_for_status()
    row = person(client, path, uid)
    assert (row["role"], row["roleAfterTransfer"]) == ("manager", "viewer")   # the labeller's role is gone
    if standing:
        leave_role(team, path, uid, standing)
    assert person(client, path, uid)["roleAfterTransfer"] == afterwards
    client.put(path + "/owner", headers=headers, json={"userId": server_admin["userId"]}).raise_for_status()
    assert person(client, path, uid)["role"] == afterwards


def test_same_role_with_a_different_transfer_outcome_needs_a_fresh_review(team):
    """The administrator takes a standing role away between the reading and the transfer: the owner is a manager as before,
    and would have no access after the transfer."""
    client, headers, path, first, uid = project_with_member(team)
    client.put(path + "/owner", headers=headers, json={"userId": uid}).raise_for_status()
    leave_role(team, path, uid, "manager")
    previous = client.get(path).json()
    body = {"mode": "assigned", "losingAccess": previous["losingAccess"]}
    client.put(path, headers=headers, json=body).raise_for_status()
    before = client.get(path).json()
    owner = next(u for u in before["users"] if u["userId"] == uid)
    assert owner["role"] == owner["roleAfterTransfer"] == "manager"
    client.put(path + "/assignment", headers=headers, json={"userId": uid, "role": None}).raise_for_status()
    after = client.get(path).json()
    owner = next(u for u in after["users"] if u["userId"] == uid)
    assert owner["role"] == "manager" and owner["roleAfterTransfer"] is None
    assert member_revision(after) != member_revision(before)
    server_admin = next(u for u in first["users"] if u["role"] == "admin")
    old = {**headers, "X-MV-Access-Review": member_revision(before)}
    assert client.put(path + "/owner", headers=old, json={"userId": server_admin["userId"]}).status_code == 412
    assert client.get(path).json() == after
    fresh = {**headers, "X-MV-Access-Review": member_revision(after)}
    client.put(path + "/owner", headers=fresh, json={"userId": server_admin["userId"]}).raise_for_status()
    assert person(client, path, uid)["role"] is None
