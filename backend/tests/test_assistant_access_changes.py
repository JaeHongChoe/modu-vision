"""Assistant role changes must identify who can act, including members beyond the first page."""
from contextlib import contextmanager
from uuid import uuid4

import pytest

from backend.tests.test_team_assistant import BASE, session, start, wait

pytest_plugins = ["backend.tests.test_team_server"]
API = "/api/v2/projects"


def project(session):
    app, client = session
    key = client.post(API, json={"name": "접근 확인", "teamDefaultRole": "viewer"}).json()["id"]
    base = f"{API}/{key}/access"
    user = next(u for u in client.get(base).json()["users"] if u["usesDefault"])
    return app, client, key, base, user


def change(app, client, key, tool, request):
    def answer(ctx):
        if any(item.get("tool") == tool for item in ctx["history"]):
            return "final", {"text": "역할을 확인하십시오."}
        return tool, {"project_id": key, "body": request}

    rid = start(app, client, answer, project=key)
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
    app, client, key, base, user = project(session)
    client.put(base + "/owner", json={"userId": user["userId"]}).raise_for_status()
    client.put(base + "/assignment", json={"userId": user["userId"], "role": "inspector"}).raise_for_status()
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
    app, client, key, base, _ = project(session)
    admin = next(u for u in client.get(base).json()["users"] if u["role"] == "admin")
    rid, event = change(app, client, key, "assign_role", {"userId": admin["userId"], "role": "viewer"})
    target = event["target"]
    assert target["previousRole"] == target["nextRole"] == "admin"
    assert target["role"] == "viewer"
    assert approve(client, rid, event)["state"] == "done"
    assert admin in client.get(base).json()["users"]
