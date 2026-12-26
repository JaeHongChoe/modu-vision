"""Exercise registry changes through the cookie and CSRF boundary, even on a local test core."""
from pathlib import Path

from fastapi.testclient import TestClient

from backend.team_server import AccountStore, COOKIE, SessionPolicy, TeamAccess
from backend.tests.test_team_server import ORIGIN, PASSWORD


def admin_client(core):
    accounts = AccountStore(Path(core.state.project_dir).parent / "accounts/accounts.sqlite")
    if not accounts.users():
        accounts.bootstrap("admin", PASSWORD)
    session = accounts.login("admin", PASSWORD, transport="cookie")
    listener = TeamAccess(core, core, accounts, ORIGIN, SessionPolicy.from_environment())
    client = TestClient(listener, base_url=ORIGIN, headers={"Origin": ORIGIN, "X-CSRF-Token": session["csrf_token"]})
    client.cookies.set(COOKIE, session["token"])
    return client


def grant(api, path, **extra):
    registry = "/api/v2/server/inspection-folders"
    revision = api.get(registry).json()["orderRevision"]
    return api.post(registry + "/roots", json=dict(path=str(path), password=PASSWORD, orderRevision=revision, **extra))
