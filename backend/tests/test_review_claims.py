from datetime import datetime, timedelta, timezone

from backend.tests.test_api_v2 import png
from backend.tests.test_team_server import login, team


def test_takeover_permissions_audit_and_expiry(team, monkeypatch):
    from backend.api.v2 import review_claims

    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={
        "name": "Review claims", "task": "classification",
    }).json()
    path = "/api/v2/projects/" + project["id"]
    member_id = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert client.put(path + "/access/assignment", headers=admin, json={
        "userId": member_id, "role": "labeller",
    }).is_success
    assert client.get(path + "/review/settings").json() == {"secondCheckPercent": 0}
    assert client.put(path + "/review/settings", headers=admin, json={"secondCheckPercent": 23}).is_success
    assert client.post(path + "/imports", headers=admin, files={"files": ("part.png", png())}).is_success
    member = login(client, "member")
    item, = client.get(path + "/review").json()["items"]
    assert item["claimedAt"] is item["claimExpiresAt"] is None
    assert item["photoName"] == "part.png"
    actions = path + "/review/actions"
    assert client.get(path + "/review/settings").status_code == 403
    assert client.get(path + "/review", params={"includeClaimed": True}).status_code == 403
    assert client.post(actions, headers=member, json={"item": item["id"], "action": "takeover"}).status_code == 403
    claim = client.post(actions, headers=member, json={"item": item["id"], "action": "claim"}).json()
    assert claim["claimedBy"] == "member"
    assert datetime.fromisoformat(claim["claimExpiresAt"]) == (
        datetime.fromisoformat(claim["claimedAt"]) + review_claims.CLAIM_TTL
    )
    admin = login(client, "admin")
    assert client.get(path + "/review/settings").json() == {"secondCheckPercent": 23}
    assert client.get(path + "/review").json()["items"] == []
    visible, = client.get(path + "/review", params={"includeClaimed": True}).json()["items"]
    assert visible["claimedBy"] == "member" and visible["claimedAt"] == claim["claimedAt"]
    assert client.post(actions, headers=admin, json={"item": item["id"], "action": "takeover"}).json()["claimedBy"] == "admin"
    event = client.get(path + "/access").json()["history"][-1]
    assert (event["event"], event["actor"], event["previousOwner"], event["item"]) == (
        "review_takeover", "admin", "member", item["id"],
    )
    member = login(client, "member")
    assert client.patch(path + "/photos/" + item["photoId"], headers=member, json={"label": "OK"}).status_code == 409
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    monkeypatch.setattr(review_claims, "utc_now", lambda: future)
    visible, = client.get(path + "/review").json()["items"]
    assert visible["claimedBy"] is visible["claimedAt"] is visible["claimExpiresAt"] is None
    assert client.patch(path + "/photos/" + item["photoId"], headers=member, json={"label": "OK"}).is_success

    admin = login(client, "admin")
    assert client.put(path + "/access/assignment", headers=admin, json={
        "userId": member_id, "role": "manager",
    }).is_success
    assert client.post(path + "/imports", headers=admin, files={"files": ("another.png", png(dot=4))}).is_success
    photo = next(item for item in client.get(path + "/review").json()["items"] if item["kind"] == "photo")
    assert client.post(actions, headers=admin, json={"item": photo["id"], "action": "claim"}).is_success
    member = login(client, "member")
    assert client.get(path + "/review/settings").json() == {"secondCheckPercent": 23}
    takeover = client.post(actions, headers=member, json={"item": photo["id"], "action": "takeover"})
    assert takeover.json()["claimedBy"] == "member"


def test_managed_targets_and_direct_release(team):
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={"name":"release","task":"classification"}).json()
    path = "/api/v2/projects/" + project["id"]
    client.post(path + "/imports", headers=admin, files={"files": ("part.png", png())}).raise_for_status()
    item = client.get(path + "/review").json()["items"][0]["id"]
    actions = path + "/review/actions"
    client.post(actions, headers=admin, json={"item":item,"action":"claim"}).raise_for_status()
    member = login(client, "member")
    assert client.patch(path, headers=member, json={"targetReviewShare":.2}).status_code == 403
    refusal = client.post(actions, headers=member, json={"item":item,"action":"release"})
    assert refusal.status_code == 403 and "claim_release_forbidden" in refusal.text
    admin = login(client, "admin")
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(path+"/access/assignment", headers=admin, json={"userId":uid,"role":"manager"}).raise_for_status()
    member = login(client, "member")
    released = client.post(actions, headers=member, json={"item":item,"action":"release"})
    assert released.json()["claimedBy"] is None
    client.patch(path, headers=member, json={"targetReviewShare":.2}).raise_for_status()
    release, change = client.get(path+"/access").json()["history"][-2:]
    assert release["event"] == "review_release" and release["previousOwner"] == "admin"
    assert change["field"] == "targetReviewShare" and change["previous"] == .1 and change["value"] == .2
