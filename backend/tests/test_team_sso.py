"""Company sign-in (OpenID Connect) on the team server, against a local provider stub."""
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import team_sso
from backend.team_server import make_app
from backend.tests.oidc_provider import OidcProvider
from backend.tests.test_team_server import ORIGIN, PASSWORD, login

CLIENT_SECRET = "client-secret-for-tests"


@pytest.fixture
def idp(tmp_path):
    folder = tmp_path / "idp"
    folder.mkdir()
    with OidcProvider(folder, "vision-server", CLIENT_SECRET, ORIGIN + "/api/session/sso/callback") as stub:
        yield stub


def build(tmp_path, monkeypatch, idp, mode="link"):
    secret = tmp_path / "client-secret"
    secret.write_text(CLIENT_SECRET + "\n")
    for name, value in dict(MODU_OIDC_ISSUER=idp.issuer, MODU_OIDC_CLIENT_ID="vision-server",
                            MODU_OIDC_CLIENT_SECRET_FILE=str(secret), MODU_OIDC_CA_FILE=str(idp.cert),
                            MODU_OIDC_NEW_ACCOUNTS=mode, MODU_OIDC_NAME="사내 계정").items():
        monkeypatch.setenv(name, value)
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    app = make_app(tmp_path, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    app.state.accounts.create_user("member", PASSWORD)
    return app, TestClient(app, base_url=ORIGIN)


@pytest.fixture
def team(tmp_path, monkeypatch, idp):
    return build(tmp_path, monkeypatch, idp)


def browser(app):
    return TestClient(app, base_url=ORIGIN)


def csrf(client):
    """Headers for the session the client holds now (a sign-in through the provider starts a new one)."""
    return {"Origin": ORIGIN, "X-CSRF-Token": client.cookies["__Host-mv-csrf"]}


def provider_answer(client, idp, url, user, decision="allow"):
    query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    answer = httpx.get(idp.issuer + "/approve", params=dict(query, user=user, decision=decision),
                       verify=str(idp.cert), follow_redirects=False)
    assert answer.status_code == 302, answer.text
    callback = urlsplit(answer.headers["location"])
    assert f"{callback.scheme}://{callback.netloc}" == ORIGIN
    return client.get(callback.path + "?" + callback.query, follow_redirects=False)


def sign_in(client, idp, user, next_path="/", decision="allow"):
    started = client.get("/api/session/sso/start", params={"next": next_path}, follow_redirects=False)
    assert started.status_code == 303, started.text
    return provider_answer(client, idp, started.headers["location"], user, decision)


def link(client, headers, idp, user, next_path="/admin"):
    started = client.post("/api/session/sso/link", json={"next": next_path, "password": PASSWORD}, headers=headers)
    assert started.status_code == 200, started.text
    return provider_answer(client, idp, started.json()["authorization_url"], user)


def test_without_configuration_only_local_accounts_exist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    app = make_app(tmp_path, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    client = TestClient(app, base_url=ORIGIN)
    assert client.get("/api/session/sign-in-options").json() == {"sso": None}
    assert client.get("/api/session/sso/start", follow_redirects=False).status_code == 404
    login(client, "admin")
    me = client.get("/api/session/me").json()
    assert "sso_linked" not in me and me["administrator"] == 1
    assert client.get("/api/session/users").json()["sso"] is None


@pytest.mark.parametrize("environ", [
    dict(MODU_OIDC_ISSUER="http://idp.plant.test", MODU_OIDC_CLIENT_ID="c"),
    dict(MODU_OIDC_ISSUER="https://idp.plant.test"),
    dict(MODU_OIDC_ISSUER="https://idp.plant.test", MODU_OIDC_CLIENT_ID="c", MODU_OIDC_NEW_ACCOUNTS="create"),
])
def test_invalid_configuration_stops_the_server(environ):
    with pytest.raises(team_sso.SsoConfigError):
        team_sso.from_environment(ORIGIN, environ)


def test_link_then_sign_in_keeps_the_account_and_its_role(team, idp):
    app, client = team
    assert client.get("/api/session/sign-in-options").json() == {"sso": {"name": "사내 계정"}}
    admin = browser(app)
    login(admin, "admin")
    assert admin.get("/api/session/users").json()["sso"] == {"name": "사내 계정", "newAccounts": "link"}
    headers = login(client, "member")
    linked = link(client, headers, idp, "kim", "/p/abcd1234/data")
    assert linked.status_code == 303 and linked.headers["location"] == "/p/abcd1234/data?sso=linked"
    me = client.get("/api/session/me").json()
    assert (me["username"], me["sso_linked"], me["password_login"]) == ("member", True, True)
    request = idp.token_requests[-1]
    assert request["basic"] and "client_secret" not in request

    other = browser(app)
    signed = sign_in(other, idp, "kim", "/admin/users")
    assert signed.status_code == 303 and signed.headers["location"] == "/admin/users"
    cookies = signed.headers.get_list("set-cookie")
    assert any(c.startswith("__Host-mv-session=") and "samesite=strict" in c.lower() and "httponly" in c.lower()
               for c in cookies)
    me = other.get("/api/session/me").json()
    assert (me["username"], me["administrator"]) == ("member", 0)
    assert other.get("/api/session/users").json()["code"] == "forbidden"
    # Local password sign-in keeps working for the same account.
    local = browser(app)
    password_login = local.post("/api/session/login", headers={"Origin": ORIGIN},
                                json={"username": "member", "password": PASSWORD})
    assert password_login.is_success
    refreshed = local.post("/api/session/renew", headers=csrf(local), json={"password": PASSWORD})
    assert refreshed.is_success
    for response in (password_login, refreshed):
        profile = response.json()["user"]
        assert profile["sso_linked"] and not profile["sso_pending"] and profile["sso_identity"] == me["sso_identity"]
    login(browser(app), "member")


def test_an_administrator_keeps_administration_only_through_their_own_link(team, idp):
    app, client = team
    headers = login(client, "admin")
    assert link(client, headers, idp, "lead").status_code == 303
    signed = browser(app)
    sign_in(signed, idp, "lead")
    assert signed.get("/api/session/me").json()["administrator"] == 1
    # The same identity cannot be attached to another account.
    member = browser(app)
    assert link(member, login(member, "member"), idp, "lead").headers["location"] == "/admin?sso_error=sso_linked_elsewhere"
    # Nor can an account take a second identity.
    assert link(client, csrf(client), idp, "other").headers["location"] == "/admin?sso_error=sso_already_linked"


def test_an_unlinked_identity_is_refused_and_creates_nothing(team, idp):
    app, client = team
    before = app.state.accounts.users()
    refused = sign_in(client, idp, "stranger")
    assert refused.headers["location"] == "/?sso_error=sso_not_linked"
    assert not any(c.startswith("__Host-mv-session=") for c in refused.headers.get_list("set-cookie"))
    assert app.state.accounts.users() == before
    assert client.get("/api/session/me").status_code == 401
    # a refusal returns the person to the page they started from, with the reason
    again = sign_in(client, idp, "stranger", "/p/abcd1234/operate?view=line")
    assert again.headers["location"] == "/p/abcd1234/operate?view=line&sso_error=sso_not_linked"


def test_requested_accounts_wait_for_an_administrator_and_never_become_administrators(tmp_path, monkeypatch, idp):
    app, client = build(tmp_path, monkeypatch, idp, mode="approve")
    idp.tamper = "admin_claim"
    assert sign_in(client, idp, "newcomer").headers["location"] == "/?sso_error=sso_pending_approval"
    assert sign_in(client, idp, "newcomer").headers["location"] == "/?sso_error=sso_pending_approval"
    admin = browser(app)
    headers = login(admin, "admin")
    assert admin.get("/api/session/users").json()["sso"] == {"name": "사내 계정", "newAccounts": "approve"}
    assert client.get("/api/session/sign-in-options").json() == {"sso": {"name": "사내 계정"}}
    rows = {u["username"]: u for u in admin.get("/api/session/users").json()["users"]}
    created = rows["newcomer"]
    assert (created["administrator"], created["disabled"], created["display_name"]) == (0, 1, "시험 newcomer")
    assert (created["sso_linked"], created["sso_pending"], created["password_login"]) == (True, True, False)
    assert rows["member"]["sso_linked"] is False and rows["member"]["password_login"] is True
    # An identity whose proposed login name belongs to a local account is not attached to it.
    assert sign_in(client, idp, "member").headers["location"] == "/?sso_error=sso_username_taken"
    assert admin.patch(f"/api/session/users/{created['id']}", json={"disabled": False}, headers=headers).is_success
    idp.tamper = "admin_claim"
    assert sign_in(client, idp, "newcomer").headers["location"] == "/"
    me = client.get("/api/session/me").json()
    assert (me["username"], me["administrator"], me["sso_pending"]) == ("newcomer", 0, False)
    # Its random password is unknown to everyone: password sign-in is refused.
    refused = browser(app).post("/api/session/login", headers={"Origin": ORIGIN},
                                json={"username": "newcomer", "password": PASSWORD})
    assert refused.status_code == 401
    # Without a password the person cannot cut the only way in; the administrator can.
    own = client.delete("/api/session/sso/link", headers=csrf(client))
    assert own.status_code == 409 and own.json()["code"] == "password_required"
    assert admin.put(f"/api/session/users/{created['id']}/password", json={"password": "harbour lamp seven violet"},
                     headers=headers).is_success
    rows = {u["username"]: u for u in admin.get("/api/session/users").json()["users"]}
    assert rows["newcomer"]["password_login"] is True
    assert admin.delete(f"/api/session/users/{created['id']}/sso", headers=headers).is_success
    assert admin.delete(f"/api/session/users/{created['id']}/sso", headers=headers).status_code == 409
    assert sign_in(browser(app), idp, "newcomer").headers["location"] == "/?sso_error=sso_username_taken"


def test_account_activation_and_company_sign_in_approval_commit_together(tmp_path, monkeypatch, idp):
    import sqlite3
    from contextlib import contextmanager

    app, guest = build(tmp_path, monkeypatch, idp, mode="approve")
    assert sign_in(guest, idp, "newcomer").headers["location"].endswith("sso_pending_approval")
    admin = browser(app)
    headers = login(admin, "admin")

    def target():
        return next(u for u in admin.get("/api/session/users").json()["users"] if u["username"] == "newcomer")

    path = "/api/session/users/" + target()["id"]
    database = app.state.accounts._db

    class ApprovalFull:
        def __init__(self, db):
            self.db = db

        def __getattr__(self, field):
            return getattr(self.db, field)

        def execute(self, sql, *args, **kwargs):
            if sql.strip().lower().startswith("update sso_accounts set approved"):
                error = sqlite3.OperationalError("full")
                error.sqlite_errorcode = sqlite3.SQLITE_FULL
                raise error
            return self.db.execute(sql, *args, **kwargs)

    @contextmanager
    def full():
        with database() as db:
            yield ApprovalFull(db)

    with monkeypatch.context() as fault:
        fault.setattr(app.state.accounts, "_db", full)
        response = admin.patch(path, json={"disabled": False}, headers=headers)
        assert response.status_code == 507 and response.json()["code"] == "disk_nearly_full"
    row = target()
    assert row["sso_pending"] and row["disabled"]
    summary = admin.get("/api/v2/server/admin-summary").json()["users"]
    assert summary["approvalPending"] == summary["disabled"] == 1
    assert sign_in(guest, idp, "newcomer").headers["location"].endswith("sso_pending_approval")
    assert guest.get("/api/session/me").status_code == 401
    approval = admin.patch(path, json={"disabled": False}, headers=headers)
    assert approval.is_success
    assert approval.json()["id"] == row["id"]
    assert approval.json()["sso_linked"] and not approval.json()["sso_pending"]
    row = target()
    assert not row["sso_pending"] and not row["disabled"]
    assert sign_in(guest, idp, "newcomer").headers["location"] == "/"
    assert guest.get("/api/session/me").json()["administrator"] == 0


def test_enabling_a_local_account_does_not_approve_company_sign_in(tmp_path, monkeypatch, idp):
    import secrets

    app, guest = build(tmp_path, monkeypatch, idp, mode="approve")
    person = "check-" + secrets.token_hex(6)
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    admin = browser(app)
    headers = login(admin, "admin")
    signed_id = next(u["id"] for u in admin.get("/api/session/users").json()["users"] if u["username"] == person)
    path = "/api/session/users/" + signed_id
    with monkeypatch.context() as off:
        off.delenv("MODU_OIDC_ISSUER")
        local = browser(make_app(tmp_path, tmp_path / "dist", ORIGIN))
        local_headers = login(local, "admin")
        assert local.patch(path, json={"disabled": False}, headers=local_headers).is_success
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    assert guest.get("/api/session/me").status_code == 401
    summary = admin.get("/api/v2/server/admin-summary").json()["users"]
    assert summary["approvalPending"] == summary["disabled"] == 0
    assert summary["enabledApprovalPending"] == 1 and summary["active"] == 3
    reset = admin.put(path + "/password", json={"password": PASSWORD}, headers=headers)
    assert reset.is_success
    assert reset.json() == {"updated": True, "user_id": signed_id}
    local_user = browser(app)
    signed_in = local_user.post("/api/session/login", headers={"Origin": ORIGIN},
                                json={"username": person, "password": PASSWORD})
    assert signed_in.is_success
    profile = signed_in.json()["user"]
    assert profile["sso_pending"] and profile["sso_linked"] and profile["sso_identity"] == person
    assert local_user.get("/api/session/me").json()["sso_pending"]
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    # Renaming or resetting the password cannot accept an outstanding request.
    assert admin.patch(path, json={"display_name": "신청 계정"}, headers=headers).is_success
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    assert admin.patch(path, json={"disabled": True}, headers=headers).is_success
    assert local_user.get("/api/session/me").status_code == 401
    summary = admin.get("/api/v2/server/admin-summary").json()["users"]
    assert summary["approvalPending"] == summary["disabled"] == 1
    assert summary["enabledApprovalPending"] == 0
    assert admin.patch(path, json={"disabled": False}, headers=headers).is_success
    assert sign_in(guest, idp, person).headers["location"] == "/"
    assert guest.get("/api/session/me").json()["sso_pending"] is False
    summary = admin.get("/api/v2/server/admin-summary").json()["users"]
    assert summary["approvalPending"] == summary["disabled"] == summary["enabledApprovalPending"] == 0


def test_upgrade_ends_only_prior_sessions_for_pending_requests_once(tmp_path, monkeypatch, idp):
    import secrets

    app, guest = build(tmp_path, monkeypatch, idp, mode="approve")
    person = "check-" + secrets.token_hex(6)
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    admin = browser(app)
    headers = login(admin, "admin")
    user_id = next(u["id"] for u in admin.get("/api/session/users").json()["users"] if u["username"] == person)
    path = "/api/session/users/" + user_id
    assert admin.patch(path, json={"disabled": False}, headers=headers).is_success
    assert admin.put(path + "/password", json={"password": PASSWORD}, headers=headers).is_success
    assert sign_in(guest, idp, person).headers["location"] == "/"
    assert guest.get("/api/session/me").is_success
    # Recreate an earlier interrupted approval with a session issued before the upgrade.
    with app.state.accounts._db() as db:
        db.execute("UPDATE sso_accounts SET approved=0 WHERE user_id=?", (user_id,))
        db.execute("DELETE FROM account_meta WHERE name='sso_approval_sessions'")
    with monkeypatch.context() as off:
        off.delenv("MODU_OIDC_ISSUER")
        local = browser(make_app(tmp_path, tmp_path / "dist", ORIGIN))
        assert guest.get("/api/session/me").status_code == 401
        assert admin.get("/api/session/me").is_success
        login(local, person)
    make_app(tmp_path, tmp_path / "dist", ORIGIN)
    assert local.get("/api/session/me").is_success
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    assert admin.patch(path, json={"disabled": False}, headers=headers).is_success
    assert sign_in(guest, idp, person).headers["location"] == "/"
    assert guest.get("/api/session/me").json()["sso_pending"] is False


def test_relinking_a_pending_account_keeps_the_request_without_granting_sign_in(tmp_path, monkeypatch, idp):
    import secrets

    app, guest = build(tmp_path, monkeypatch, idp, mode="approve")
    person = "check-" + secrets.token_hex(6)
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    admin = browser(app)
    headers = login(admin, "admin")

    def target():
        return next(u for u in admin.get("/api/session/users").json()["users"] if u["username"] == person)

    path = "/api/session/users/" + target()["id"]
    with monkeypatch.context() as off:
        off.delenv("MODU_OIDC_ISSUER")
        local = browser(make_app(tmp_path, tmp_path / "dist", ORIGIN))
        local_headers = login(local, "admin")
        assert local.patch(path, json={"disabled": False}, headers=local_headers).is_success
        assert local.put(path + "/password", json={"password": PASSWORD}, headers=local_headers).is_success
    assert admin.delete(path + "/sso", headers=headers).is_success
    assert not target()["sso_linked"]
    local_user = browser(app)
    own = login(local_user, person)
    password = secrets.token_urlsafe(24)
    assert local_user.post("/api/session/password", headers=own,
                           json={"current_password": PASSWORD, "new_password": password}).is_success
    started = local_user.post("/api/session/sso/link", json={"next": "/", "password": password}, headers=own)
    assert started.is_success
    reply = provider_answer(local_user, idp, started.json()["authorization_url"], person)
    assert reply.headers["location"].endswith("sso_pending_approval")
    assert local_user.get("/api/session/me").is_success
    assert target()["sso_linked"] and target()["sso_pending"]
    assert sign_in(guest, idp, person).headers["location"].endswith("sso_pending_approval")
    assert admin.patch(path, json={"disabled": False}, headers=headers).is_success
    assert sign_in(guest, idp, person).headers["location"] == "/"


def test_inactive_provider_preserves_password_status_and_reset(tmp_path, monkeypatch, idp):
    import secrets

    app, client = build(tmp_path, monkeypatch, idp, mode="approve")
    person = "check-" + secrets.token_hex(6)
    assert sign_in(client, idp, person).headers["location"].endswith("sso_pending_approval")
    admin = browser(app)
    headers = login(admin, "admin")
    user_id = next(u["id"] for u in admin.get("/api/session/users").json()["users"] if u["username"] == person)
    path = f"/api/session/users/{user_id}"
    assert admin.patch(path, json={"disabled": False}, headers=headers).is_success
    assert sign_in(client, idp, person).headers["location"] == "/"
    dist = tmp_path / "dist"
    with monkeypatch.context() as off:
        off.delenv("MODU_OIDC_ISSUER")
        disabled = browser(make_app(tmp_path, dist, ORIGIN))
        headers = login(disabled, "admin")
        users = disabled.get("/api/session/users").json()
        assert users["sso"] is None
        info = next(u for u in users["users"] if u["id"] == user_id)
        assert info["password_login"] is False and not info.get("sso_linked")
        assert "sso_identity" not in info
        summary = disabled.get("/api/v2/server/admin-summary").json()["users"]
        assert summary["withoutLogin"] == 1
        assert disabled.put(path + "/password", headers=headers,
                            json={"password": secrets.token_urlsafe(24)}).is_success
    restored = browser(make_app(tmp_path, dist, ORIGIN))
    login(restored, "admin")
    info = next(u for u in restored.get("/api/session/users").json()["users"] if u["id"] == user_id)
    assert info["sso_linked"] and info["password_login"] and info["password_change_required"]
    assert restored.get("/api/v2/server/admin-summary").json()["users"]["withoutLogin"] == 0


def test_unlinked_request_stays_disabled_but_no_longer_awaits_identity_approval(tmp_path, monkeypatch, idp):
    import secrets

    app, client = build(tmp_path, monkeypatch, idp, mode="approve")
    person = "check-" + secrets.token_hex(6)
    assert sign_in(client, idp, person).headers["location"].endswith("sso_pending_approval")
    admin = browser(app)
    headers = login(admin, "admin")

    def target():
        return next(u for u in admin.get("/api/session/users").json()["users"] if u["username"] == person)

    before = target()
    assert before["sso_pending"] and before["disabled"]
    summary = admin.get("/api/v2/server/admin-summary").json()["users"]
    assert summary["approvalPending"] == summary["disabled"] == 1
    assert summary["withoutLogin"] == 0
    unlinked = admin.delete("/api/session/users/" + before["id"] + "/sso", headers=headers)
    assert unlinked.is_success
    assert unlinked.json() == {"unlinked": True, "user_id": before["id"]}
    after = target()
    assert after["disabled"] and not after["sso_pending"]
    summary = admin.get("/api/v2/server/admin-summary").json()["users"]
    assert summary["approvalPending"] == 0 and summary["disabled"] == 1
    assert not after["password_login"] and not after["sso_linked"]
    assert client.get("/api/session/me").status_code == 401


def test_disabled_accounts_and_members_cannot_unlink_others(team, idp):
    app, client = team
    member_headers = login(client, "member")
    link(client, member_headers, idp, "kim")
    member_id = client.get("/api/session/me").json()["id"]
    assert client.delete(f"/api/session/users/{member_id}/sso", headers=csrf(client)).json()["code"] == "forbidden"
    admin = browser(app)
    headers = login(admin, "admin")
    assert admin.patch(f"/api/session/users/{member_id}", json={"disabled": True}, headers=headers).is_success
    assert sign_in(browser(app), idp, "kim").headers["location"] == "/?sso_error=sso_disabled"
    assert admin.patch(f"/api/session/users/{member_id}", json={"disabled": False}, headers=headers).is_success
    fresh = browser(app)
    assert sign_in(fresh, idp, "kim").headers["location"] == "/"
    assert fresh.delete("/api/session/sso/link", headers=csrf(fresh)).json() == {"unlinked": True}
    assert sign_in(browser(app), idp, "kim").headers["location"] == "/?sso_error=sso_not_linked"


@pytest.mark.parametrize("tamper", ["audience", "issuer", "expired", "nonce", "none", "signature", "foreign_key",
                                    "other_party", "shared_audience", "unknown_kid"])
def test_tampered_id_tokens_are_refused(team, idp, tamper):
    app, client = team
    link(client, login(client, "member"), idp, "kim")
    other = browser(app)
    idp.tamper = tamper
    refused = sign_in(other, idp, "kim")
    assert refused.headers["location"] == "/?sso_error=sso_failed"
    assert other.get("/api/session/me").status_code == 401


def test_the_sign_in_returns_only_to_the_browser_that_started_it(team, idp):
    app, client = team
    link(client, login(client, "member"), idp, "kim")
    started = browser(app).get("/api/session/sso/start", follow_redirects=False)
    stolen = provider_answer(browser(app), idp, started.headers["location"], "kim")
    assert stolen.headers["location"] == "/?sso_error=sso_expired"
    owner = browser(app)
    started = owner.get("/api/session/sso/start", follow_redirects=False)
    query = {k: v[0] for k, v in parse_qs(urlsplit(started.headers["location"]).query).items()}
    answer = httpx.get(idp.issuer + "/approve", params=dict(query, user="kim"), verify=str(idp.cert),
                       follow_redirects=False)
    callback = urlsplit(answer.headers["location"])
    assert owner.get(callback.path + "?" + callback.query, follow_redirects=False).headers["location"] == "/"
    replay = owner.get(callback.path + "?" + callback.query, follow_redirects=False)
    assert replay.headers["location"] == "/?sso_error=sso_expired"


def test_cancel_and_unsafe_return_paths(team, idp):
    app, client = team
    cancelled = sign_in(client, idp, "kim", "/admin/users", decision="deny")
    assert cancelled.headers["location"] == "/admin/users?sso_error=sso_cancelled"
    for unsafe in ("//elsewhere.invalid/x", "/api/session/users", "https://elsewhere.invalid", "/\\x"):
        started = browser(app).get("/api/session/sso/start", params={"next": unsafe}, follow_redirects=False)
        query = parse_qs(urlsplit(started.headers["location"]).query)
        assert "client_secret" not in query and query["code_challenge_method"] == ["S256"]
        assert team_sso.safe_next(unsafe) == "/"


def test_the_flow_cookie_is_bound_to_the_callback_path(team):
    app, client = team
    started = client.get("/api/session/sso/start", follow_redirects=False)
    cookie = next(c for c in started.headers.get_list("set-cookie") if c.startswith(team_sso.FLOW_COOKIE))
    lowered = cookie.lower()
    assert "httponly" in lowered and "secure" in lowered and "samesite=lax" in lowered
    assert "path=/api/session/sso" in lowered


def test_signature_verification_rejects_weak_and_mismatched_keys():
    with pytest.raises(team_sso.SsoRefused):
        team_sso.verify_signature("a.b", [])
    header = team_sso.base64.urlsafe_b64encode(b'{"alg":"HS256"}').rstrip(b"=").decode()
    with pytest.raises(team_sso.SsoRefused):
        team_sso.verify_signature(header + ".e30.c2ln", [dict(kty="oct", k="c2VjcmV0")])
