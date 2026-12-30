from datetime import datetime, timedelta, timezone

from backend.tests.test_api_v2 import png
from backend.tests.test_team_server import login, team


def test_inspection_check_version_excludes_claims_other_runs_and_label_checks():
    from backend.api.v2 import review_claims

    state = dict(reviewClaims={"second/inspection/r-1/1": {}}, reviewResults={
        "second/inspection/r-2/1": {"action": "disagree"},
        "second/inspection/r-2/3": {"action": "agree"},
        "second/inspection/r1-2/1": {"action": "agree"},
        "second/photo/r-2/1": {"action": "agree"},
    })
    assert review_claims.inspection_check_version(state, "r") == 2
    assert review_claims.inspection_check_version(state, "r1") == 1
    assert review_claims.inspection_check_version(state, "s") == 0


def test_pending_second_checks_sample_current_confirmations_without_loading_photos():
    from backend.api.v2 import review_claims
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
            create table status_items(id integer primary key, processed, bucket, pending, blocked);
            create table decisions(pid, revision, event, decision, actor, at, primary key(pid,revision));
            create table decision_notes(pid, revision, reason, primary key(pid,revision));
            insert into decision_notes values(2,1,'사유');
            insert into decisions values(1,2,'undo',null,'첫 확인자','2026-12-02T01:02:00Z');
            insert into decisions values(1,3,'decision','NG','첫 확인자','2026-12-02T01:03:00Z');
        """)
        for pid in range(1, 101):
            db.execute("insert into status_items values(?,1,json_quote('NG'),0,?)", (pid, int(pid == 3)))
            db.execute("insert into decisions values(?,1,'decision','NG','첫 확인자','2026-12-02T01:00:00Z')", (pid,))
        state = {"secondCheckPercent": 25}
        # C3 (adjusted by the worker): the check is off or every pass, and an earlier version's 25 reads as 100. The
        # sample of a quarter no longer exists; every current confirmation but the settled and the blocked one waits.
        selected = {review_claims.second_key("inspection", f"run-{pid}", 3 if pid == 1 else 1,
                                             review_claims.percent(state))
                    for pid in range(1, 101) if pid not in (2, 3)} - {None}
        assert len(selected) == 98
        assert review_claims.inspection_check_progress(db, state, "run") == dict(
            pending=len(selected), agreed=0, disagreed=0, unmatched=0)
        subset = range(1, 12)
        assert dict(review_claims.inspection_check_outcomes(db, state, "run", subset)) == {
            i: "pending" for i in subset if f"inspection/run-{i}/{3 if i == 1 else 1}" in selected
        }
        state["secondCheckPercent"] = 100
        # A superseded opinion, and an opinion by the original reviewer, cannot finish the new check.
        state["reviewResults"] = {"second/inspection/run-1/1": {}, "second/inspection/run-4/1": {"who": "첫 확인자"}}
        assert review_claims.inspection_check_progress(db, state, "run") == dict(
            pending=97, agreed=0, disagreed=0, unmatched=1)
        assert dict(review_claims.inspection_check_outcomes(db, state, "run", [1, 2, 3, 4])) == {
            1: "pending", 4: "unmatched",
        }
        assert dict(review_claims.inspection_check_outcomes(db, state, "run", [])) == {}
        assert review_claims.hidden_checks(db, state, "run", "다른 확인자", [1, 2, 3, 4]) == {1}
        assert review_claims.hidden_checks(db, state, "run", "첫 확인자") == set()
        state["secondCheckBlind"] = False
        assert not review_claims.hidden_checks(db, state, "run", "다른 확인자")
        state["secondCheckPercent"] = 0
        assert review_claims.inspection_check_progress(db, state, "run") is None
    finally:
        db.close()


def test_inspection_claims_limit_disclosure_and_match_both_decision_locks(monkeypatch):
    from backend.api.v2 import review_claims

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(review_claims, "utc_now", lambda: now)
    own = {"at": now.isoformat(), "owner": "a"}
    other = dict(own, owner="b")
    state = {"reviewClaims": {
        "inspection/run-1": own, "blocked/run-2": other,
        "inspection/run-3": own, "blocked/run-3": other,
        "blocked/run-4": other, "inspection/run-4": own,
        "blocked/run-5": dict(other, at=(now - review_claims.CLAIM_TTL).isoformat()),
        "inspection/run-6": "a", "inspection/run-7": {"at": now.isoformat()},
        "inspection/another-1": other, "blocked/run-8-more": other,
        "photo/run-9": other, "inspection/run-": other,
    }}
    assert review_claims.inspection_claims(state, "run", "a") == {
        "1": "mine", "2": "other", "3": "other", "4": "other",
    }
    assert review_claims.inspection_claims(state, "another", "b") == {"1": "mine"}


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
    assert client.get(path + "/review/settings").json() == {"secondCheckPercent": 0, "secondCheckBlind": True,
                                                                "partCheckAllowed": True}
    # C3 (adjusted by the worker): a percentage between off and every pass is refused; the check is turned on.
    refused = client.put(path + "/review/settings", headers=admin, json={"secondCheckPercent": 23})
    assert refused.status_code == 422 and refused.json()["code"] == "second_check_value", refused.text
    assert client.put(path + "/review/settings", headers=admin, json={"secondCheckPercent": 100}).is_success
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
    assert client.get("/api/v2/server/held-work", params=dict(person="member")).status_code == 403
    admin = login(client, "admin")
    # What the dialog that stops a person says: how much they hold, where, and when it is free by itself.
    answer = client.get("/api/v2/server/held-work", params=dict(person="member"))
    assert answer.status_code == 200, answer.text
    work = answer.json()
    assert (work["count"], work["projects"], work["unread"]) == (
        1, [dict(id=project["id"], name="Review claims", count=1)], 0)
    assert datetime.fromisoformat(work["freeAt"]) == datetime.fromisoformat(claim["claimExpiresAt"])
    assert client.get("/api/v2/server/held-work", params=dict(person="admin")).json()["count"] == 0
    assert client.get(path + "/review/settings").json() == {"secondCheckPercent": 100, "secondCheckBlind": True,
                                                                "partCheckAllowed": True}
    assert client.get(path + "/review").json()["items"] == []
    visible, = client.get(path + "/review", params={"includeClaimed": True}).json()["items"]
    assert visible["claimedBy"] == "member" and visible["claimedAt"] == claim["claimedAt"]
    assert client.post(actions, headers=admin, json={"item": item["id"], "action": "takeover"}).json()["claimedBy"] == "admin"
    event = client.get(path + "/access").json()["history"][-1]
    assert (event["event"], event["actor"], event["previousOwner"], event["item"]) == (
        "review_takeover", "admin", "member", item["id"],
    )
    member = login(client, "member")
    held = client.patch(path + "/photos/" + item["photoId"], headers=member,
                        json={"label": "OK", "revision": item.get("revision", 0)})
    assert held.status_code == 409 and held.json()["code"] == "claimed", held.text
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    monkeypatch.setattr(review_claims, "utc_now", lambda: future)
    visible, = client.get(path + "/review").json()["items"]
    assert visible["claimedBy"] is visible["claimedAt"] is visible["claimExpiresAt"] is None
    assert client.patch(path + "/photos/" + item["photoId"], headers=member,
                        json={"label": "OK", "revision": visible.get("revision", 0)}).is_success

    admin = login(client, "admin")
    assert client.put(path + "/access/assignment", headers=admin, json={
        "userId": member_id, "role": "manager",
    }).is_success
    assert client.post(path + "/imports", headers=admin, files={"files": ("another.png", png(dot=4))}).is_success
    photo = next(item for item in client.get(path + "/review").json()["items"] if item["kind"] == "photo")
    assert client.post(actions, headers=admin, json={"item": photo["id"], "action": "claim"}).is_success
    member = login(client, "member")
    assert client.get(path + "/review/settings").json() == {"secondCheckPercent": 100, "secondCheckBlind": True,
                                                                "partCheckAllowed": True}
    takeover = client.post(actions, headers=member, json={"item": photo["id"], "action": "takeover"})
    assert takeover.json()["claimedBy"] == "member"


def test_reassignment_rejects_stale_owner_or_claim_time_without_forging_audit(team):
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin,
                          json={"name": "교대 확인", "task": "classification"}).json()
    path = "/api/v2/projects/" + project["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(path + "/access/assignment", headers=admin, json={"userId": uid, "role": "manager"}).raise_for_status()
    client.post(path + "/imports", headers=admin, files={"files": ("part.png", png())}).raise_for_status()
    item = client.get(path + "/review").json()["items"][0]["id"]
    actions = path + "/review/actions"
    def act(headers, action, **more):
        return client.post(actions, headers=headers, json=dict(item=item, action=action, **more))
    def stamp(response):
        response.raise_for_status()
        return {k: response.json()[k] for k in ("claimedBy", "claimedAt")}
    first = stamp(act(admin, "claim"))
    assert act(admin, "release", expectedClaim="mine").is_success
    current = stamp(act(admin, "claim"))
    assert current["claimedAt"] != first["claimedAt"]
    member = login(client, "member")
    before = client.get(path + "/access").json()["history"]
    for action in ("takeover", "release"):
        for expected in [first, dict(current, claimedBy="member"), "mine"]:
            result = act(member, action, expectedClaim=expected, note="저장되면 안 되는 메모")
            assert result.status_code == 409 and result.json()["code"] == "review_claim_changed"
    assert client.get(path + "/access").json()["history"] == before
    new = stamp(act(member, "takeover", expectedClaim=current, note="담당 교대"))
    assert new["claimedBy"] == "member"
    admin = login(client, "admin")
    assert act(admin, "release", expectedClaim="mine").status_code == 409
    assert act(admin, "release", expectedClaim=current).status_code == 409
    assert act(admin, "release", expectedClaim=new).json()["claimedBy"] is None
    assert act(admin, "release", expectedClaim=new).status_code == 409
    events = client.get(path + "/access").json()["history"][len(before):]
    assert [row["event"] for row in events] == ["review_takeover", "review_release"]
    assert events[0]["note"] == "담당 교대"


def test_completed_photo_claims_are_cleared_without_releasing_drafts_or_independent_checks():
    import json
    import sqlite3
    from contextlib import closing

    from backend.api.v2 import review_claims

    photos = {
        "blank": {"label": None},
        "proposal": {"pendingLabel": "OK", "reviewed": True},
        "mask": {"reviewed": False, "label": "NG"},
        "good": {"reviewed": True, "label": None},
        "done": {"label": "OK"},
    }
    keep = {"photo/blank", "photo/proposal", "photo/mask", "second/photo/done/2", "expert/good"}
    def claims():
        return {key: {"owner": "a"} for key in keep | {"photo/good", "photo/done"}}

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE photos (id TEXT PRIMARY KEY, body TEXT)")
        db.executemany("INSERT INTO photos VALUES(?,?)", ((k, json.dumps(p)) for k, p in photos.items()))
        for source in ({}, {"photos": photos}):
            state = {"reviewClaims": claims(), **source}
            review_claims.reconcile_label_claims(db, state)
            assert set(state["reviewClaims"]) == keep


def test_expert_requests_on_one_photo_survive_independent_completion_and_retries(team):
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={
        "name": "전문가 확인", "task": "classification",
    }).json()
    path = "/api/v2/projects/" + project["id"]
    user = next(u for u in app.state.accounts.users() if u["username"] == "member")
    assert client.put(path + "/access/assignment", headers=admin, json={
        "userId": user["id"], "role": "labeller",
    }).is_success
    assert client.post(path + "/imports", headers=admin, files={"files": ("part.png", png())}).is_success
    (photo,) = client.get(path + "/review").json()["items"]
    pid = photo["photoId"]

    def submit(headers, reason):
        response = client.post(path + "/review/flag", headers=headers, json={"photoId": pid, "reason": reason})
        assert response.is_success, response.text
        return response.json()

    def queue():
        return client.get(path + "/review?kind=expert").json()["items"]

    def act(headers, item, action):
        return client.post(path + "/review/actions", headers=headers, json={"item": item["id"], "action": action})

    member = login(client, "member")
    first = submit(member, "가장자리")
    assert not queue()
    admin = login(client, "admin")
    (edge,) = queue()
    assert act(admin, edge, "claim").is_success
    member = login(client, "member")
    submit(member, "지름")
    assert submit(member, "가장자리") == first
    blocked = client.patch(path + "/photos/" + pid, headers=member, json={"label": "NG", "revision": 0})
    assert blocked.status_code == 409 and blocked.json()["code"] == "claimed"

    admin = login(client, "admin")
    pending, diameter = queue()
    assert pending["id"] == edge["id"] and pending["reason"] == "가장자리" and pending["claimedBy"]
    assert diameter["id"] != edge["id"] and diameter["reason"] == "지름" and not diameter["claimedBy"]
    assert act(admin, edge, "resolve").is_success
    assert queue() == [diameter]
    assert act(admin, diameter, "claim").is_success
    assert act(admin, edge, "resolve").status_code == 404
    assert act(admin, diameter, "resolve").is_success
    assert queue() == []
    member = login(client, "member")
    submit(member, "가장자리")
    admin = login(client, "admin")
    (again,) = queue()
    assert again["id"] not in (edge["id"], diameter["id"])
    assert act(admin, again, "claim").is_success
    assert act(admin, edge, "resolve").status_code == 404
    assert act(admin, again, "resolve").is_success
    assert client.post(path + "/review/flag", headers=admin,
                       json={"photoId": pid, "reason": "   "}).status_code == 422
    assert queue() == []


def test_existing_expert_claim_keeps_its_identity_when_a_new_question_arrives(team):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import store

    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={
        "name": "이전 요청", "task": "classification",
    }).json()
    path = "/api/v2/projects/" + project["id"]
    assert client.post(path + "/imports", headers=admin, files={"files": ("part.png", png())}).is_success
    pid = client.get(path + "/photos").json()["items"][0]["id"]
    local = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-" + project["id"])))
    old = "expert/" + pid
    now = datetime.now(timezone.utc).isoformat()
    with store.transaction(local) as state:
        state["expertFlags"] = {pid: {"reason": "긁힘", "flaggedBy": "member", "at": now}}
        state["reviewClaims"] = {old: {"owner": "admin", "at": now}}
    assert client.post(path + "/review/flag", headers=admin, json={"photoId": pid, "reason": "얼룩"}).is_success
    first, other = client.get(path + "/review?kind=expert").json()["items"]
    assert first["id"] == old and first["reason"] == "긁힘" and first["claimedBy"] == "admin"
    assert other["reason"] == "얼룩" and not other["claimedBy"]
    assert client.post(path + "/review/actions", headers=admin, json={
        "item": old, "action": "resolve", "note": "긁힘 없음",
    }).is_success
    assert client.get(path + "/review?kind=expert").json()["items"] == [other]
    record = store.read_state(local)["reviewResults"][old]
    assert record["requestedAt"] == now and record["reason"] == "긁힘" and record["note"] == "긁힘 없음"


def test_label_claim_survives_failed_save_but_ends_with_confirmation(team):
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={
        "name": "표시 확인", "task": "classification",
    }).json()
    path = "/api/v2/projects/" + project["id"]
    user = next(u for u in app.state.accounts.users() if u["username"] == "member")
    assert client.put(path + "/access/assignment", headers=admin, json={
        "userId": user["id"], "role": "labeller",
    }).is_success
    assert client.post(path + "/imports", headers=admin, files=[
        ("files", ("a.png", png())), ("files", ("b.png", png(dot=4))),
    ]).is_success

    member = login(client, "member")
    first, second = client.get(path + "/review").json()["items"]
    for item in (first, second):
        assert client.post(path + "/review/actions", headers=member, json={
            "item": item["id"], "action": "claim",
        }).is_success
    pid = first["photoId"]
    photo = path + "/photos/" + pid
    initial = first.get("revision") or 0
    assert client.patch(photo, headers=member, json={"label": "OK", "revision": initial + 1}).status_code == 409
    admin = login(client, "admin")
    blocked = client.patch(photo, headers=admin, json={"label": "OK", "revision": initial})
    assert blocked.status_code == 409 and blocked.json()["code"] == "claimed"
    member = login(client, "member")
    updated = client.post(path + "/photos/move", headers=member, json={
        "ids": [pid], "label": "OK", "revisions": {pid: initial},
    })
    assert updated.status_code == 200, updated.text

    admin = login(client, "admin")
    remaining, = client.get(path + "/review?claimedOnly=true").json()["items"]
    assert remaining["id"] == second["id"]
    fixed = client.patch(photo, headers=admin, json={
        "label": "NG", "revision": updated.json()["items"][0]["revision"],
    })
    assert fixed.status_code == 200, fixed.text
    held = client.patch(path + "/photos/" + second["photoId"], headers=admin, json={
        "label": "NG", "revision": second.get("revision") or 0,
    })
    assert held.status_code == 409 and held.json()["code"] == "claimed"


def test_managed_targets_and_direct_release(team):
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={"name":"release","task":"classification","teamDefaultRole":"team"}).json()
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
