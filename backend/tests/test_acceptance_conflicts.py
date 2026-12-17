"""Acceptance review: two people editing the same object.

The rule these tests state: a save names the revision it read, and a save that names an
older revision is refused. The first writer's value stays.
"""
from backend.tests.test_api_v2 import png
from backend.tests.test_team_server import login, team  # noqa: F401


def imported(client, headers):
    created = client.post("/api/v2/projects", headers=headers,
                          json={"name": "shared", "task": "classification", "teamDefaultRole": "labeller"})
    assert created.status_code == 201, created.text
    project = created.json()["id"]
    uploaded = client.post(f"/api/v2/projects/{project}/imports", headers=headers,
                           files=[("files", ("a.png", png(dot=1), "image/png")),
                                  ("files", ("b.png", png(dot=2), "image/png"))],
                           data={"label": "OK"})
    assert uploaded.status_code in (200, 202), uploaded.text
    job = uploaded.json()["id"]
    view = {}
    for _ in range(50):
        view = client.get(f"/api/v2/projects/{project}/jobs/{job}", headers=headers).json()
        if view["state"] in ("done", "failed", "stopped"):
            break
    assert view["state"] == "done", view
    return project


def test_a_label_save_names_the_revision_it_read(team):
    """A save that names an older revision is refused, and so is a save that names none.

    Two people can edit the same photo. The result screen already receives the revision
    on the mistake's photo and must send it; the one-line change is in the ledger.
    """
    _, client = team
    admin = login(client, "admin")
    project = imported(client, admin)
    base = f"/api/v2/projects/{project}"
    photo = client.get(base + "/photos", headers=admin).json()["items"][0]
    first = client.patch(base + "/photos/" + photo["id"], headers=admin,
                         json={"label": "NG", "revision": photo["revision"]})
    assert first.status_code == 200, first.text
    stale = client.patch(base + "/photos/" + photo["id"], headers=admin,
                         json={"label": "OK", "revision": photo["revision"]})
    assert stale.status_code == 409, stale.text
    missing = client.patch(base + "/photos/" + photo["id"], headers=admin, json={"label": "OK"})
    assert missing.status_code == 409 and missing.json()["code"] == "revision_required"
    assert client.get(base + "/photos", headers=admin).json()["items"][0]["label"] == "NG"


def test_two_saves_of_the_same_revision_keep_the_first(team):
    app, client = team
    admin = login(client, "admin")
    project = imported(client, admin)
    uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    base = f"/api/v2/projects/{project}"
    granted = client.put(base + "/access/assignment", headers=admin, json={"userId": uid, "role": "labeller"})
    assert granted.is_success, granted.text
    photo = client.get(base + "/photos", headers=admin).json()["items"][0]
    member = login(client, "member")
    assert client.patch(base + "/photos/" + photo["id"], headers=member,
                        json={"label": "NG", "revision": photo["revision"]}).status_code == 200
    again = login(client, "admin")
    second = client.patch(base + "/photos/" + photo["id"], headers=again,
                          json={"label": "OK", "revision": photo["revision"]})
    assert second.status_code == 409, second.text
    saved = client.get(base + "/photos", headers=login(client, "admin")).json()["items"][0]
    assert saved["label"] == "NG"
