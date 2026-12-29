"""Capacity failures on the team account API and the sign-in page."""

import errno
import sqlite3

import pytest

from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401
from backend.tests.test_team_sso import csrf, idp, link, sign_in, team as with_sso  # noqa: F401


def full(*args, **kwargs):
    error = sqlite3.OperationalError("full")
    error.sqlite_errorcode = sqlite3.SQLITE_FULL
    raise error


def refused(response):
    assert response.status_code == 507
    assert response.json()["code"] == "disk_nearly_full"
    assert "저장 공간" in response.json()["message"]
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("operation", [
    "cookie_session", "session_state", "users", "create_user", "update_user", "reset_password",
    "touch", "change_own_password",
    "logout", "revoke_sessions",
])
def test_full_account_store_keeps_changes_unconfirmed(team, monkeypatch, operation):
    app, api = team
    headers = login(api, "admin")
    users = "/api/session/users"
    previous = api.get(users).json()
    identifier = next(user["id"] for user in previous["users"] if not user["administrator"])
    target = users + "/" + identifier
    logout = "/api/session/logout"
    password = "Tidal valley paper 7"
    actions = {
        "cookie_session": ("GET", "/api/session/me?optional=1", None),
        "touch": ("POST", users, {"username": "not-created", "password": password}),
        "session_state": ("GET", "/api/session/me?optional=1", None),
        "users": ("GET", users, None),
        "create_user": ("POST", users, {"username": "new-entry", "password": password}),
        "update_user": ("PATCH", target, {"display_name": "다른 이름"}),
        "reset_password": ("PUT", target + "/password", {"password": password}),
        "change_own_password": ("POST", "/api/session/password",
                                {"current_password": PASSWORD, "new_password": password}),
        "logout": ("POST", logout, None),
        "revoke_sessions": ("POST", logout + "?everywhere=true", None),
    }
    method, path, body = actions[operation]
    with monkeypatch.context() as patch:
        patch.setattr(app.state.accounts, operation, full)
        refused(api.request(method, path, headers=headers, json=body))
    assert api.get("/api/session/me").status_code == 200
    assert api.get(users).json() == previous


def test_account_capacity_refusal_does_not_replace_other_errors(team, monkeypatch):
    app, api = team
    headers = login(api, "admin")
    path = "/api/session/logout"

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(app.state.accounts, "logout", fail)
    error = OSError(errno.ENOSPC, "full")
    # Signing out everywhere is a change like any other: without the token it is refused before the store is asked.
    assert api.post(path + "?everywhere=true", headers={"Origin": ORIGIN}).status_code == 403
    refused(api.post(path, headers=headers))
    error = sqlite3.OperationalError("busy")
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
    with pytest.raises(sqlite3.OperationalError, match="busy"):
        api.post(path, headers=headers)
    error = PermissionError(errno.EACCES, "denied")
    with pytest.raises(PermissionError):
        api.post(path, headers=headers)


def test_capacity_failure_during_request_verification_cannot_authorize_a_write(team, monkeypatch):
    app, api = team
    headers = login(api, "admin")
    original = app.state.accounts.cookie_session

    def check(*args):
        if len(args) == 2:
            full()
        return original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(app.state.accounts, "cookie_session", check)
        refused(api.post("/api/session/activity", headers=headers))
    assert api.get("/api/session/me").status_code == 200
    assert api.post("/api/session/logout", headers=headers).status_code == 200
    assert api.get("/api/session/me").status_code == 401


@pytest.mark.parametrize("stage", ["start", "_consume", "_finish"])
def test_company_login_returns_to_the_app_if_the_account_store_is_full(with_sso, idp, monkeypatch, stage):
    app, api = with_sso
    monkeypatch.setattr(app.state.sso, stage, full)
    if stage == "start":
        result = api.get("/api/session/sso/start", params={"next": "/admin/users"}, follow_redirects=False)
    else:
        result = sign_in(api, idp, "first-sign-in")
    assert result.status_code == 303
    expected = "/admin/users" if stage == "start" else "/"
    assert result.headers["location"] == expected + "?sso_error=disk_nearly_full"
    assert not any(value.startswith("__Host-mv-session=") for value in result.headers.get_list("set-cookie"))
    assert api.get("/api/session/me").status_code == 401


def test_exhausted_storage_does_not_silently_unlink_a_company_account(with_sso, idp, monkeypatch):
    app, api = with_sso
    headers = login(api, "admin")
    path = "/api/session/sso/link"
    with monkeypatch.context() as patch:
        patch.setattr(app.state.accounts, "verify_password", full)
        refused(api.post(path, headers=headers, json={"password": PASSWORD}))
    assert not api.get("/api/session/me").json()["sso_linked"]
    assert link(api, headers, idp, "registered").status_code == 303
    # Linking rotated the session. The former request must still be refused before any write.
    assert api.delete(path, headers=headers).status_code == 403
    headers = csrf(api)
    with monkeypatch.context() as patch:
        patch.setattr(app.state.accounts, "_audit", full)
        refused(api.delete(path, headers=headers))
    current = api.get("/api/session/me").json()
    assert current["sso_linked"] and current["password_login"]
    assert api.delete(path, headers=headers).status_code == 200
    assert not api.get("/api/session/me").json()["sso_linked"]
