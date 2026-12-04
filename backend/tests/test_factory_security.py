"""Factory browser response policy on successful and refused requests."""
import pytest

from backend.tests.test_team_server import team  # noqa: F401


@pytest.mark.parametrize("path", ["/", "/api/session/me"])
def test_team_browser_policy(team, path):
    _, browser = team
    response = browser.get(path)
    directives = {
        parts[0]: parts[1:]
        for item in response.headers["content-security-policy"].split(";")
        if (parts := item.split())
    }
    assert directives["default-src"] == ["'self'"]
    assert directives["script-src"] == ["'self'"]
    assert directives["form-action"] == ["'self'"]
    assert directives["frame-ancestors"] == ["'none'"]
    assert set(directives["img-src"]) == {"'self'", "blob:", "data:"}


def test_credential_admission_window():
    from backend.credential_admission import FailureWindow
    window = FailureWindow(per_peer=2, total=3)
    assert window.reserve("pc", 0)
    ticket = window.reserve("pc", 0)
    assert not window.reserve("pc", 1)
    window.success("pc", ticket)
    assert window.reserve("pc", 1)
    assert window.reserve("line", 1)
    assert not window.reserve("unknown", 1)
    assert window.reserve("pc", 61)


def test_member_can_revoke_concurrent_browser_sessions(team):
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN, login

    app, first = team
    second = TestClient(app, base_url=ORIGIN)
    headers = login(first, "member")
    login(second, "member")
    assert first.cookies.get("__Host-mv-session") != second.cookies.get("__Host-mv-session")
    assert first.post("/api/session/logout?everywhere=true", headers=headers).is_success
    assert second.get("/api/session/me").status_code == 401


@pytest.mark.parametrize("filename", ["사진\n이름.jpg", "가" * 90 + ".png", "a\x7fb.jpg"])
def test_import_rejects_invalid_filesystem_component(filename):
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.store import safe_relative_path

    with pytest.raises(ApiV2Error) as failure:
        safe_relative_path(filename)
    assert failure.value.code == "invalid_path"


def test_project_collection_includes_only_granted_projects(team):
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN, login

    app, owner = team
    headers = login(owner, "admin")
    created = owner.post("/api/v2/projects", headers=headers,
                         json={"name": "Factory sample", "task": "classification"})
    assert created.status_code == 201
    path = "/api/v2/projects/" + created.json()["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert owner.put(path + "/access", headers=headers,
                     json={"mode": "assigned", "losingAccess": [uid]}).is_success
    member = TestClient(app, base_url=ORIGIN)
    login(member, "member")
    projects = member.get("/api/v2/projects")
    assert projects.status_code == 200
    assert created.json()["id"] not in {row["id"] for row in projects.json()["items"]}
