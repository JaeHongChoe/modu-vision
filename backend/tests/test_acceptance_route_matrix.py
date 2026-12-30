"""Acceptance review: every mounted route against every role, built from the route table.

A route the product mounts without a row in the shared policy table fails this file. The
HTTP half calls the team listener the way a browser or a line PC would, on the loopback
test client, and only checks the status. It does not start training or write files.
"""
import re

import pytest
from fastapi.testclient import TestClient

from backend import release_gate
from backend.api.v2.access import ALLOWED, ROUTES
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401

# What this release refuses before the sign-in, whoever asks (backend/tests/test_release_lock_line.py walks the routes).
OF_THE_LINE = {"decided_line_photos", "line_review_photo", "line_original_status", "line_original", "line_response",
               "create_inference_key", "resume_inference_key", "configure_inference_key", "line_answer_not_delivered",
               "line_commissioning_window", "infer", "confirm_line", "settle_line", "line_original_settings",
               "line_pass_basis"}


@pytest.fixture(params=("as shipped", "line opened"))
def release(request):
    if request.param == "line opened":
        request.getfixturevalue("opened_release")


def closed(name):
    return name in OF_THE_LINE and not release_gate.line()


def mounted(app):
    """(method, path, operation name) for every HTTP route the listener actually serves."""
    found = []

    def walk(routes):
        for route in routes:
            if hasattr(route, "effective_candidates"):
                yield from walk(route.effective_candidates())
                continue
            original = getattr(route, "original_route", route)
            path = getattr(route, "path", "") or ""
            name = getattr(original, "name", None) or getattr(route, "name", None)
            for method in getattr(original, "methods", ()) or ():
                if method not in ("HEAD", "OPTIONS"):
                    yield method, path, name

    return list(walk(app.routes))


def served(app):
    """Every route the team listener answers: its own and the core's v2 routes it forwards (one row each)."""
    seen, rows = set(), []
    for row in mounted(app) + mounted(app.state.core):
        if row[:2] not in seen:
            seen.add(row[:2])
            rows.append(row)
    return rows


def fill(template):
    return re.sub(r"\{[^}]+\}", "12345678", template)


def test_every_mounted_v2_route_names_a_policy(team):
    """A new route with no row in ROUTES must fail here, on both listeners."""
    app, _ = team
    missing = []
    for listener in (app, app.state.core):
        for method, path, name in mounted(listener):
            if path.startswith("/api/v2/") and name not in ROUTES:
                missing.append((method, path, name))
    assert not missing, missing


def test_policy_table_matches_the_role_sets():
    unknown = {name: action for name, action in ROUTES.items() if action not in ALLOWED}
    assert not unknown


def test_anonymous_is_refused_before_any_handler(release, team):
    """No login: every v2 route and every account route answers 401, including websockets. What this release does not
    offer answers that instead, to everybody."""
    app, client = team
    checked = 0
    for method, path, name in served(app):
        if path.startswith("/api/v2/"):
            answer = client.request(method, fill(path))
            assert answer.status_code == (403 if closed(name) else 401), (method, path)
            assert (answer.json().get("code") == release_gate.LINE_CODE) == closed(name), (method, path)
            checked += 1
    assert checked >= 200, checked
    for method, path in (("GET", "/api/session/me"), ("POST", "/api/session/logout"),
                         ("GET", "/api/session/users"), ("POST", "/api/session/password")):
        assert client.request(method, path).status_code == 401
    # The team listener does not mount the desktop telemetry sockets.
    assert "/ws/telemetry" not in {path for _, path, _ in mounted(app)}
    assert "/ws/training" not in {path for _, path, _ in mounted(app)}


def test_the_cores_other_routes_are_not_served_by_the_team_listener(team):
    """The core application also mounts the desktop's routes outside /api/v2 (no policy rows, no team roles). The
    team listener forwards only /api/v2: an administrator calling any of the others reaches no core handler."""
    app, client = team
    admin = login(client, "admin")
    own = {(method, path) for method, path, _ in mounted(app)}
    reached, checked = [], 0
    for method, path, _ in mounted(app.state.core):
        if not path.startswith("/api/") or path.startswith("/api/v2/") or (method, path) in own:
            continue
        checked += 1
        response = client.request(method, fill(path), headers=admin)
        if response.status_code not in (404, 405):
            reached.append((method, path, response.status_code))
    assert checked >= 100, checked
    assert not reached, reached


@pytest.mark.usefixtures("opened_release")   # a key can be issued
def test_a_line_key_reaches_only_its_own_infer(team):
    """A line key is one project's inference call. Every other route, and another project's key, is refused."""
    app, client = team
    admin = login(client, "admin")
    first = client.post("/api/v2/projects", headers=admin,
                        json={"name": "line-a", "task": "classification"}).json()["id"]
    second = client.post("/api/v2/projects", headers=admin,
                         json={"name": "line-b", "task": "classification"}).json()["id"]
    issued = client.post(f"/api/v2/projects/{first}/inference-keys", headers=admin,
                         json={"name": "라인 1"}).json()
    key = issued["key"]
    assert "key" not in client.get(f"/api/v2/projects/{first}/inference-keys", headers=admin).text
    bare = TestClient(app, base_url=ORIGIN)
    checked = 0
    for method, path, _ in served(app):
        if not path.startswith("/api/v2/"):
            continue
        checked += 1
        concrete = fill(path).replace("12345678", first, 1)
        response = bare.request(method, concrete, headers={"Authorization": f"Bearer {key}"})
        own_line_route = method == "POST" and concrete in (f"/api/v2/projects/{first}/models/12345678/infer",
                                                            f"/api/v2/projects/{first}/line-commissioning",
                                                            f"/api/v2/projects/{first}/line-answers/not-delivered")
        # A line key is not a session: every other route answers as if no credential came (401). Its own project's
        # infer route, commissioning window and not-delivered call accept it and reach the handler (here: no such model, no body).
        if own_line_route != (response.status_code not in (401, 403)):
            raise AssertionError(f"{method} {path} -> {concrete} got {response.status_code}")
    # A key issued for another project is not a credential for this one: same 401 as no key.
    assert checked >= 200, checked
    other = bare.post(f"/api/v2/projects/{second}/models/12345678/infer",
                      headers={"Authorization": f"Bearer {key}"})
    assert other.status_code == 401
    assert bare.post(f"/api/v2/projects/{second}/models/12345678/infer").status_code == 401
    window = bare.post(f"/api/v2/projects/{second}/line-commissioning", headers={"Authorization": f"Bearer {key}"},
                       json={"run": "0123456789abcdef", "seconds": 60})
    assert window.status_code == 401
    undelivered = bare.post(f"/api/v2/projects/{second}/line-answers/not-delivered", headers={"Authorization": f"Bearer {key}"},
                            json={"requestKey": "part", "decisionId": "1", "reason": "restart"})
    assert undelivered.status_code == 401


def test_every_role_is_refused_where_the_policy_excludes_it(release, team):
    """Each role calls every write route with an empty body.

    The policy check runs before the body is read, so a role the route excludes always gets 403,
    whatever the body. A role the route allows gets past that check (422 for the empty body, or a
    later object check). A 403 there means the route refuses someone the policy says may call it.
    """
    app, client = team
    uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")

    def as_admin():
        return login(client, "admin")

    def set_mode(mode, default=None):
        headers = as_admin()
        preview = client.get(project + "/access", headers=headers, params={"preview": mode}).json()
        body = {"mode": mode, "losingAccess": preview["losingAccess"]}
        if default:
            body["defaultRole"] = default
        changed = client.put(project + "/access", headers=headers, json=body)
        if not changed.is_success:
            raise AssertionError(f"access {changed.status_code} {changed.text} body={body}")
        return headers
    # An allowed call with an empty body can still act (deleting the project needs no body), so each role gets a
    # project of its own and the project's deletion is called last.
    routes = sorted(((method, template, name) for method, template, name in served(app)
                     if template.startswith("/api/v2/projects/") and method not in ("GET", "HEAD")),
                    key=lambda row: row[2] == "delete_project")
    assert len(routes) >= 100, len(routes)
    wrong = []
    for role in ("manager", "team", "labeller", "inspector", "viewer"):
        created = client.post("/api/v2/projects", headers=as_admin(),
                              json={"name": f"matrix {role}", "task": "classification", "teamDefaultRole": "team"}).json()
        project = "/api/v2/projects/" + created["id"]
        if role == "team":
            # "team" is the project default, not an assignable role.
            admin = set_mode("team", "team")
            assert client.put(project + "/access/assignment", headers=admin,
                              json={"userId": uid, "role": None}).is_success
        else:
            admin = set_mode("assigned")
            assert client.put(project + "/access/assignment", headers=admin,
                              json={"userId": uid, "role": role}).is_success
        headers = login(client, "member")
        allowed = {action for action, holders in ALLOWED.items() if role in holders}
        for method, template, name in routes:
            action = ROUTES[name]
            concrete = fill(template).replace("12345678", created["id"], 1)
            status = client.request(method, concrete, headers=headers, json={}).status_code
            if closed(name):
                if status != 403:
                    wrong.append((role, method, template, "not offered", status))
                continue
            if method == "POST" and (template.endswith("/models/{model_id}/infer")
                                     or template.endswith(("/line-commissioning", "/line-answers/not-delivered"))):
                # On the team listener these routes take only a line key: a signed-in session is no credential there.
                if status != 401:
                    wrong.append((role, method, template, "line-key-only", status))
                continue
            excluded = action not in allowed
            if excluded and status != 403:
                wrong.append((role, method, template, action, status))
            if not excluded and status == 403 and name != "activate_model":
                # activate_model adds a designation-owner check on top of operate.
                wrong.append((role, method, template, "allowed-but-403", status))
    assert not wrong, wrong[:16]
