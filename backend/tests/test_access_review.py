"""Project membership checks cover the whole list before any access write."""
import pytest

from backend.api.v2.access import member_revision
from backend.tests.test_team_server import login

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


def test_an_owner_with_an_individual_role_keeps_it_after_transfer(team):
    client, headers, path, first, uid = project_with_member(team)
    server_admin = next(u for u in first["users"] if u["role"] == "admin")
    client.put(path + "/owner", headers=headers, json={"userId": uid}).raise_for_status()
    for assignment, expected in [(None, "viewer"), ("manager", "manager"), ("inspector", "inspector")]:
        client.put(path + "/assignment", headers=headers, json={"userId": uid, "role": assignment}).raise_for_status()
        current = client.get(path).json()
        row = next(u for u in current["users"] if u["userId"] == uid)
        assert row["role"] == (assignment or "manager")
        assert row["roleAfterTransfer"] == expected
    client.put(path + "/owner", headers=headers, json={"userId": server_admin["userId"]}).raise_for_status()
    now = client.get(path).json()
    assert next(u for u in now["users"] if u["userId"] == uid)["role"] == expected


def test_same_role_with_a_different_transfer_outcome_needs_a_fresh_review(team):
    client, headers, path, first, uid = project_with_member(team)
    client.put(path + "/owner", headers=headers, json={"userId": uid}).raise_for_status()
    previous = client.get(path).json()
    body = {"mode": "assigned", "losingAccess": previous["losingAccess"]}
    client.put(path, headers=headers, json=body).raise_for_status()
    before = client.get(path).json()
    owner = next(u for u in before["users"] if u["userId"] == uid)
    assert owner["role"] == "manager" and owner["roleAfterTransfer"] is None
    client.put(path + "/assignment", headers=headers, json={"userId": uid, "role": "manager"}).raise_for_status()
    after = client.get(path).json()
    assert member_revision(after) != member_revision(before)
    server_admin = next(u for u in first["users"] if u["role"] == "admin")
    old = {**headers, "X-MV-Access-Review": member_revision(before)}
    assert client.put(path + "/owner", headers=old, json={"userId": server_admin["userId"]}).status_code == 412
    assert client.get(path).json() == after
