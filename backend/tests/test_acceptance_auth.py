"""Acceptance review: who may sign in, and when a session stops being one.

* Sixteen processes create the first administrator at the same moment on a new installation: exactly one wins and
  the account store holds exactly one account.
* The session cookie is ``__Host-`` prefixed, Secure, HttpOnly, SameSite=Strict, Path=/ and names no domain; the
  CSRF cookie is readable by the page but bound the same way.
* A copied session cookie stops working when its owner signs out, when they sign out everywhere, when they change
  their password (other sessions only), when an administrator disables the account and when an administrator resets
  the password. A write with the cookie but without the CSRF header is refused.
"""
import multiprocessing
import sqlite3

from fastapi.testclient import TestClient

from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401

NEW_PASSWORD = "fixture-password-456"


def _race(path, barrier, results, index):
    from backend.engine.shared_accounts import AccountStore

    store = AccountStore(path)
    barrier.wait()
    try:
        store.bootstrap(f"admin{index}", PASSWORD)
        results.put(("won", index))
    except Exception as exc:  # the losers: "already configured" or a busy store, never a second account
        results.put(("lost", type(exc).__name__))


def test_sixteen_simultaneous_first_administrators_leave_exactly_one(tmp_path):
    from backend.engine.shared_accounts import AccountStore

    path = tmp_path / "accounts" / "accounts.sqlite"
    path.parent.mkdir()
    AccountStore(path)  # the schema exists, no account yet
    # Not "fork": after other tests this process has threads, and a child forked at that moment can wait for ever.
    context = multiprocessing.get_context("forkserver")
    from backend.tests.test_acceptance_auth import _race as race  # by a name the new processes can import
    barrier, results = context.Barrier(16), context.Queue()
    workers = [context.Process(target=race, args=(path, barrier, results, index)) for index in range(16)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(120)
        assert worker.exitcode == 0
    outcomes = [results.get(timeout=5) for _ in workers]
    winners = [who for what, who in outcomes if what == "won"]
    assert len(winners) == 1, outcomes
    db = sqlite3.connect(path)
    try:
        rows = db.execute("select username, administrator from users").fetchall()
    finally:
        db.close()
    assert rows == [(f"admin{winners[0]}", 1)], rows


def cookie(client):
    return client.cookies.get("__Host-mv-session")


def copy(app, source):
    """A second browser holding the same session cookie (a stolen or shared cookie)."""
    other = TestClient(app, base_url=ORIGIN)
    other.cookies.set("__Host-mv-session", cookie(source), domain="team.test", path="/")
    return other


def test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends(team):
    app, client = team
    response = client.post("/api/session/login", headers={"Origin": ORIGIN},
                           json={"username": "member", "password": PASSWORD})
    assert response.status_code == 200
    set_cookies = [value.lower() for value in response.headers.get_list("set-cookie")]
    session = next(value for value in set_cookies if value.startswith("__host-mv-session="))
    csrf = next(value for value in set_cookies if value.startswith("__host-mv-csrf="))
    for flag in ("secure", "httponly", "samesite=strict", "path=/"):
        assert flag in session, (flag, session)
    assert "domain=" not in session and "domain=" not in csrf
    assert "secure" in csrf and "samesite=strict" in csrf and "httponly" not in csrf
    headers = {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}
    # The cookie alone does not authorize a write.
    assert client.post("/api/session/activity", headers={"Origin": ORIGIN}).status_code in (401, 403)

    # 1. Signing out ends that session for every holder of the cookie.
    stolen = copy(app, client)
    assert stolen.get("/api/session/me").status_code == 200
    assert client.post("/api/session/logout", headers=headers).status_code == 200
    assert stolen.get("/api/session/me").status_code == 401

    # 2. Signing out everywhere ends the other sessions too.
    first = TestClient(app, base_url=ORIGIN)
    first_headers = login(first, "member")
    second = TestClient(app, base_url=ORIGIN)
    login(second, "member")
    held = copy(app, second)
    assert first.post("/api/session/logout?everywhere=true", headers=first_headers).status_code == 200
    assert held.get("/api/session/me").status_code == 401 and second.get("/api/session/me").status_code == 401

    # 3. Changing the password keeps this session and ends the others.
    mine = TestClient(app, base_url=ORIGIN)
    mine_headers = login(mine, "member")
    other = TestClient(app, base_url=ORIGIN)
    login(other, "member")
    held = copy(app, other)
    changed = mine.post("/api/session/password", headers=mine_headers,
                        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert changed.status_code == 200, changed.text
    assert mine.get("/api/session/me").status_code == 200
    assert held.get("/api/session/me").status_code == 401 and other.get("/api/session/me").status_code == 401

    # 4. An administrator disabling the account ends its sessions at once.
    member_id = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    held = copy(app, mine)
    admin = TestClient(app, base_url=ORIGIN)
    admin_headers = login(admin, "admin")
    assert admin.patch(f"/api/session/users/{member_id}", headers=admin_headers,
                       json={"disabled": True}).status_code == 200
    assert held.get("/api/session/me").status_code == 401 and mine.get("/api/session/me").status_code == 401
    refused = TestClient(app, base_url=ORIGIN).post("/api/session/login", headers={"Origin": ORIGIN},
                                                    json={"username": "member", "password": NEW_PASSWORD})
    assert refused.status_code in (401, 403), refused.text

    # 5. An administrator resetting the password ends the sessions that existed before the reset.
    assert admin.patch(f"/api/session/users/{member_id}", headers=admin_headers,
                       json={"disabled": False}).status_code == 200
    again = TestClient(app, base_url=ORIGIN)
    response = again.post("/api/session/login", headers={"Origin": ORIGIN},
                          json={"username": "member", "password": NEW_PASSWORD})
    assert response.status_code == 200
    held = copy(app, again)
    reset = admin.put(f"/api/session/users/{member_id}/password", headers=admin_headers,
                      json={"password": "fixture-password-789"})
    assert reset.status_code == 200, reset.text
    assert held.get("/api/session/me").status_code == 401
