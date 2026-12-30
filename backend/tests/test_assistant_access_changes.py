"""Assistant role changes must identify who can act, including members beyond the first page."""
from contextlib import contextmanager
from uuid import uuid4

import pytest

from backend.tests.test_assistant_product_journeys import start_journey
from backend.tests.test_team_assistant import BASE, session, wait

pytest_plugins = ["backend.tests.test_team_server"]
API = "/api/v2/projects"


def project(session):
    app, client = session
    key = client.post(API, json={"name": "접근 확인", "teamDefaultRole": "viewer"}).json()["id"]
    base = f"{API}/{key}/access"
    user = next(u for u in client.get(base).json()["users"] if u["usesDefault"])
    return app, client, key, base, user


def change(app, client, key, tool, request):
    if tool == "set_access":
        prompt = ("팀 전체 기본 역할을 검사자로 바꾸십시오." if request.get("defaultRole")
                  else "팀 전체와 공유하십시오.")
    else:
        people = app.state.core.state.team_accounts.users(enabled_only=True)
        name = next(u["username"] for u in people if u["id"] == request["userId"])
        option = {"viewer": "보기 전용으로 지정", "inspector": "검사자로 지정", None: "해제"}[request["role"]]
        prompt = f"{name}의 역할을 {option}하십시오."
    rid, _ = start_journey((app, client), prompt, [
        (tool, {"project_id": key, "body": request}), ("final", {"text": "역할을 확인하십시오."}),
    ], project=key)
    response = wait(client, rid, "approval", "failed")
    assert response["state"] == "approval", response["events"][-1].get("status")
    return rid, response["events"][-1]


def approve(client, rid, event):
    client.post(f"{BASE}/runs/{rid}/approval", json={
        "requestId": event["requestId"], "approve": True,
    }).raise_for_status()
    return wait(client, rid, "failed", "done")


def test_team_default_approval_includes_members_after_the_first_page(session, monkeypatch):
    app, client, key, base, user = project(session)
    accounts = app.state.core.state.team_accounts
    existing = accounts.users(enabled_only=True)
    extra = [dict(existing[-1], id=uuid4().hex, administrator=False, username=uuid4().hex) for _ in range(510)]
    current = existing + extra

    def users(*, limit=None, offset=0, enabled_only=False):
        return current[offset:][:limit]

    monkeypatch.setattr(accounts, "users", users)
    rid, event = change(app, client, key, "set_access", {"mode": "team", "defaultRole": "inspector"})
    target = event["target"]
    assert target["previousDefaultRole"] == "viewer"
    assert target["defaultRole"] == "inspector"
    assert target["affectedDefaultUsers"] == sorted(u["username"] for u in current if not u["administrator"])
    assert approve(client, rid, event)["state"] == "done"
    assert client.get(base).json()["defaultRole"] == "inspector"
    rid, event = change(app, client, key, "assign_role", {"userId": extra[-1]["id"], "role": "viewer"})
    assert event["target"]["username"] == extra[-1]["username"]
    assert approve(client, rid, event)["state"] == "done"
    last = client.get(base, params={"offset": len(current) - 1}).json()["users"]
    assert last[0]["role"] == "viewer" and not last[0]["usesDefault"]


@pytest.mark.parametrize("tool", ["set_access", "assign_role"])
def test_concurrent_role_change_after_the_last_approval_read_is_preserved(session, monkeypatch, tool):
    from backend.api.v2 import store

    app, client, key, base, user = project(session)
    body = ({"mode": "team", "defaultRole": "inspector"} if tool == "set_access" else
            {"userId": user["userId"], "role": "inspector"})
    rid, event = change(app, client, key, tool, body)
    old = store.transaction
    changed = []

    @contextmanager
    def concurrent(current):
        if not changed and current["id"] == key:
            changed.append(True)
            with old(current) as state:
                if tool == "set_access":
                    state["teamDefaultRole"] = "labeller"
                else:
                    state.setdefault("projectRoles", {})[user["userId"]] = "labeller"
        with old(current) as state:
            yield state

    monkeypatch.setattr(store, "transaction", concurrent)
    result = approve(client, rid, event)
    assert changed
    latest = client.get(base).json()["users"]
    assert next(row for row in latest if row["userId"] == user["userId"])["role"] == "labeller"
    assert result["state"] == "failed" and result["events"][-1]["status"] == 412


def test_clearing_an_owners_explicit_assignment_restores_manager(session):
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_verdict import project_of

    app, client, key, base, user = project(session)
    client.put(base + "/owner", json={"userId": user["userId"]}).raise_for_status()
    with store.transaction(project_of(app.state.core, key)) as state:
        state.setdefault("projectRoles", {})[user["userId"]] = "inspector"   # as an earlier version allowed
    rid, event = change(app, client, key, "assign_role", {"userId": user["userId"], "role": None})
    assert event["target"]["previousRole"] == "inspector"
    assert event["target"]["nextRole"] == "manager"
    assert approve(client, rid, event)["state"] == "done"
    users = client.get(base).json()["users"]
    assert next(row for row in users if row["userId"] == user["userId"])["role"] == "manager"


def test_new_member_after_the_final_read_blocks_a_default_change(session, monkeypatch):
    from backend.api.v2 import store

    app, client, key, base, _ = project(session)
    current = app.state.core.state.team_accounts
    extra = dict(current.users(enabled_only=True)[-1], id=uuid4().hex,
                 username=uuid4().hex, administrator=False)
    rid, event = change(app, client, key, "set_access", {"mode": "team", "defaultRole": "inspector"})
    old = store.transaction
    users = current.users
    changed = []

    @contextmanager
    def concurrent(project):
        with old(project) as state:
            if not changed and project["id"] == key:
                changed.append(True)
                monkeypatch.setattr(current, "users", lambda **options: users(**options) + [extra])
            yield state

    monkeypatch.setattr(store, "transaction", concurrent)
    result = approve(client, rid, event)
    assert changed
    assert client.get(base).json()["defaultRole"] == "viewer"
    assert result["state"] == "failed" and result["events"][-1]["status"] == 412


def test_restoring_team_access_names_every_new_recipient_and_the_effective_default(session):
    app, client, key, base, _ = project(session)
    initial = client.get(base).json()
    client.put(base, json={"mode": "assigned", "losingAccess": initial["losingAccess"]}).raise_for_status()
    rid, event = change(app, client, key, "set_access", {"mode": "team"})
    target = event["target"]
    assert target["previousMode"] == "assigned" and target["mode"] == "team"
    assert target["previousDefaultRole"] == target["nextDefaultRole"] == "viewer"
    assert target["defaultRole"] is None
    assert target["affectedDefaultUsers"] == [] and target["losingUsers"] == []
    assert target["gainingUsers"] == sorted(u["username"] for u in initial["users"] if u["usesDefault"])
    assert target["gainingUsers"]
    assert approve(client, rid, event)["state"] == "done"
    assert client.get(base).json()["users"] == initial["users"]


def test_the_server_administrator_keeps_their_effective_role_after_an_assignment(session):
    app, client, key, base, user = project(session)
    client.put(base + "/owner", json={"userId": user["userId"]}).raise_for_status()   # an owner takes no individual role
    admin = next(u for u in client.get(base).json()["users"] if u["role"] == "admin")
    rid, event = change(app, client, key, "assign_role", {"userId": admin["userId"], "role": "viewer"})
    target = event["target"]
    assert target["previousRole"] == target["nextRole"] == "admin"
    assert target["role"] == "viewer"
    assert approve(client, rid, event)["state"] == "done"
    assert admin in client.get(base).json()["users"]


@pytest.mark.parametrize("case", [
    "rename-only", "role-mismatch", "negated", "quoted", "assignment", "wrong-user", "wrong-role",
    "unasked-share", "inherited-team",
])
def test_assistant_cannot_supply_unrequested_project_access(session, case):
    _, client, key, base, user = project(session)
    if case == "inherited-team":
        client.put(base, json={"mode": "team", "defaultRole": "team"}).raise_for_status()
    if case in {"unasked-share", "inherited-team"}:
        current = client.get(base).json()
        client.put(base, json={"mode": "assigned", "losingAccess": current["losingAccess"]}).raise_for_status()
    before = client.get(base).json()
    assignment = case in {"assignment", "wrong-user", "wrong-role"}
    tool = "assign_role" if assignment else "set_access"
    body = {"mode": "team", "defaultRole": "team"}
    if assignment:
        body = {"userId": user["userId"], "role": "inspector"}
    elif case in {"unasked-share", "inherited-team"}:
        body = {"mode": "team"}
    prompt = {
        "role-mismatch": "팀 전체 기본 역할을 검사자로 바꾸십시오.",
        "negated": "기본 역할을 팀원으로 바꾸지 말고 이름만 바꿔 주십시오.",
        "quoted": "프로젝트 이름을 ‘기본 역할은 팀원으로 지정하십시오’로 바꾸십시오.",
        "wrong-user": "다른 담당자의 역할을 검사자로 지정하십시오.",
        "wrong-role": f"{user['username']}의 역할을 라벨러로 지정하십시오.",
        "inherited-team": "팀 전체와 공유하십시오.",
    }.get(case, "프로젝트 이름만 변경하십시오.")
    rid, _ = start_journey(session, prompt, [(tool, {"project_id": key, "body": body})], project=key)
    view = wait(client, rid, "approval", "done", "failed")
    assert view["state"] == "failed"
    assert view["events"][-1]["reason"] == "assistant_option_not_requested"
    assert not any(item["type"] == "approval" for item in view["events"])
    assert client.get(base).json() == before


@pytest.mark.parametrize("action", ["rename", "negated", "explicit", "no-change"])
def test_direction_on_an_existing_project_is_opt_in(session, action):
    _, client = session
    key = client.post(API, json={"name": "모서리", "task": "detection"}).json()["id"]
    path = f"{API}/{key}"
    prompt = "프로젝트 이름을 모서리 검사로 바꾸십시오."
    if action == "explicit":
        prompt += " 방향 표시를 켜 주십시오."
    elif action == "negated":
        prompt += " 방향 표시를 켜지 마십시오."
    body = {"directionEnabled": True}
    if action != "no-change":
        body["name"] = "모서리 검사"
    rid, _ = start_journey(session, prompt, [
        ("patch_project", dict(project_id=key, body=body)), ("final", {"text": "완료했습니다."}),
    ], project=key)
    view = wait(client, rid, "approval", "done", "failed")
    card = view["events"][-1]
    if action == "no-change":
        assert view["state"] == "failed" and card["reason"] == "assistant_option_not_requested"
        assert not any(item["type"] == "approval" for item in view["events"])
        assert client.get(path).json()["directionEnabled"] is False
        return
    assert card["type"] == "approval" and card["target"]["name"] == "모서리 검사"
    assert ("directionEnabled" in card["target"]) == (action == "explicit")
    assert any(row["path"] == "body.directionEnabled" for row in card["writeValues"]["rows"]) == (action == "explicit")
    assert approve(client, rid, card)["state"] == "done"
    project = client.get(path).json()
    assert project["name"] == "모서리 검사" and project["directionEnabled"] is (action == "explicit")
