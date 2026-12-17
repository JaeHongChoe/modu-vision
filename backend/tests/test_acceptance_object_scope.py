"""Acceptance review: an identifier from one project is not an identifier in another.

Every read uses the same path with the foreign identifier and with an identifier that was
never issued. The two responses must match, so a foreign object cannot be told apart from
a missing one.
"""
from backend.tests.test_api_v2 import png
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401


def project(client, headers, name):
    created = client.post("/api/v2/projects", headers=headers,
                          json={"name": name, "task": "classification"})
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_a_photo_from_another_project_reads_as_missing(team):
    app, client = team
    admin = login(client, "admin")
    owner = project(client, admin, "owner")
    other = project(client, admin, "other")
    uploaded = client.post(f"/api/v2/projects/{owner}/imports", headers=admin,
                           files={"files": ("part.png", png(), "image/png")})
    assert uploaded.status_code in (200, 202), uploaded.text
    job = uploaded.json()["id"]
    for _ in range(50):
        view = client.get(f"/api/v2/projects/{owner}/jobs/{job}", headers=admin).json()
        if view["state"] in ("done", "failed", "stopped"):
            break
    assert view["state"] == "done", view
    photo = client.get(f"/api/v2/projects/{owner}/photos", headers=admin).json()["items"][0]
    foreign = f"/api/v2/projects/{other}/photos/{photo['id']}/thumbnail"
    missing = f"/api/v2/projects/{other}/photos/p_00000000000000000000000000000000/thumbnail"
    assert client.get(foreign, headers=admin).status_code == client.get(missing, headers=admin).status_code == 404
    # The photo's bytes are not in the other project's listing either.
    names = [row["name"] for row in client.get(f"/api/v2/projects/{other}/photos", headers=admin).json()["items"]]
    assert "part.png" not in names


def test_a_member_of_one_project_cannot_read_another(team):
    app, client = team
    admin = login(client, "admin")
    private = project(client, admin, "private")
    uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    preview = client.get(f"/api/v2/projects/{private}/access", headers=admin, params={"preview": "assigned"}).json()
    assert client.put(f"/api/v2/projects/{private}/access", headers=admin,
                      json={"mode": "assigned", "losingAccess": preview["losingAccess"]}).is_success
    member = login(client, "member")
    hidden = client.get(f"/api/v2/projects/{private}")
    assert hidden.status_code == 404, hidden.text
    assert private not in {row["id"] for row in client.get("/api/v2/projects").json()["items"]}


def test_a_user_record_is_not_readable_by_its_subject(team):
    app, client = team
    admin = login(client, "admin")
    users = client.get("/api/session/users", headers=admin).json()["users"]
    member = next(user for user in users if user["username"] == "member")
    login(client, "member")
    assert client.get(f"/api/session/users/{member['id']}").status_code in (403, 404, 405)
    me = client.get("/api/session/me").json()
    assert "password_hash" not in me and "salt" not in me and "token" not in me
