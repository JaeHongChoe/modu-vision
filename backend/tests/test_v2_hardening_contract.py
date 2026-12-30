import re
from pathlib import Path

import pytest

from backend import release_gate
from backend.tests.test_acceptance_route_matrix import release  # noqa: F401  (fixture)
from backend.tests.test_team_server import http_routes, login, team


BY_KEY = ("/infer", "/line-commissioning", "/line-answers/not-delivered")


def test_v2_browser_route_table_rejects_missing_csrf(team, release):  # noqa: F811
    app, client = team
    login(client, "member")
    for listener in (app, app.state.core):
        for method, template in http_routes(listener.routes):
            if not template.startswith("/api/v2/") or method in ("GET", "HEAD"):
                continue
            path = re.sub(r"\{[^}]+\}", "12345678", template)
            refused_first = not release_gate.line() and path.endswith(BY_KEY)
            expected = 401 if not refused_first and path.endswith(BY_KEY) else 403
            assert client.request(method, path).status_code == expected, (method, path)


@pytest.mark.parametrize(("method", "suffix", "body"), [
    ("GET", "/inference-keys", None),
    ("POST", "/inference-keys", None),
    ("DELETE", "/inference-keys/x", None),
    ("GET", "/decision-webhook", None),
    ("PUT", "/decision-webhook", {"url": "https://example.test/mes"}),
    ("POST", "/decision-webhook/test", None),
    ("GET", "/retention", None),
    ("PUT", "/retention", {"keepRecentModels": 2}),
    ("GET", "/artifact-audit", None),
    ("DELETE", "/models/x", None),
    ("POST", "/photos/reindex-preview", None),
    ("POST", "/photos/reindex", None),
    ("POST", "/inspections/x/archive", None),
    ("DELETE", "/inspections/x", None),
])
def test_administrator_routes_refuse_member(team, method, suffix, body):
    _, client = team
    headers = login(client, "admin")
    pid = client.post("/api/v2/projects", headers=headers, json={"name": "authority", "task": "classification"}).json()["id"]
    headers = login(client, "member")
    response = client.request(method, f"/api/v2/projects/{pid}{suffix}", headers=headers, json=body)
    assert response.status_code == 403, response.text


def test_server_queue_uses_claim_order_and_reports_other_projects(team, monkeypatch):
    from backend.api.v2.server_queue import ledger

    app, client = team
    admin = login(client, "admin")
    pids = [client.post("/api/v2/projects", headers=admin, json={"name": name, "task": "classification"}).json()["id"]
            for name in ("first", "second")]
    book = ledger()
    for i, pid in enumerate(pids):
        directory = next(app.state.core.state.project_dir.glob(f"*-{pid}"))
        row = book.submit(dict(workspace_id="local", project_id=pid, actor_id="test", mode="local"),
                          str(directory), "training", {}, job_id=f"queue-{i}")
        book.enqueue(row.id, row.revision, priority=i)
    response = client.get("/api/v2/server/queue")
    assert response.status_code == 200, response.text
    jobs = response.json()["items"]
    assert [(x["id"], x["projectId"], x["projectName"], x["position"]) for x in jobs] == [
        ("queue-1", pids[1], "second", 1), ("queue-0", pids[0], "first", 2)]
    assert all(job["waitReason"] == "priority" and job["gpuIndex"] is None for job in jobs)
    def unbounded(*args):
        raise AssertionError("queue pages must avoid reading every job")
    monkeypatch.setattr(type(book), "active", unbounded)
    assert client.get("/api/v2/server/queue?limit=1&offset=1").json()["items"] == jobs[1:]
    first = client.get("/api/v2/server/queue?limit=1").json()
    assert first["orderRevision"] == response.json()["orderRevision"]
    assert re.fullmatch("[0-9a-f]{64}", first["orderRevision"])
    # A higher priority submission between reads shifts the old first job onto page two.
    row = book.submit(dict(workspace_id="local", project_id=pid, actor_id="test", mode="local"),
                      str(directory), "training", {}, job_id="queue-new")
    book.enqueue(row.id, row.revision, priority=100)
    second = client.get("/api/v2/server/queue?limit=1&offset=1").json()
    assert second["items"][0]["id"] == first["items"][0]["id"]
    assert second["orderRevision"] != first["orderRevision"]
    assert client.get("/api/v2/server/queue?limit=1").json()["orderRevision"] == second["orderRevision"]
    login(client, "member")
    assert client.get("/api/v2/server/queue").status_code == 403


def test_openapi_requires_a_success_schema(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from generate_web_api_types import check_success_responses

    spec = {"paths": {"/api/v2/example": {"get": {"responses": {"200": {
        "content": {"application/json": {"schema": {}}},
    }}}}}}
    with pytest.raises(ValueError, match="GET /api/v2/example"):
        check_success_responses(spec)


@pytest.mark.parametrize(("task", "patch", "model", "code"), [
    ("classification", False, None, "engine_unavailable"),
    ("anomaly", False, None, "anomaly_engine_unavailable"),
    ("classification", True, None, "patch_engine_unavailable"),
    ("detection", False, "rfdetr_nano_obb", "rfdetr_engine_unavailable"),
])
def test_training_engine_errors_identify_family(monkeypatch, task, patch, model, code):
    from types import SimpleNamespace
    from backend.api.v2 import routes
    from backend.api.v2.errors import ApiV2Error

    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "")
    monkeypatch.setenv("MODU_ANOMALY_PYTHON", "")
    monkeypatch.setenv("MODU_RFDETR_OBB_PYTHON", "")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(v2_training_profile="product")))
    with pytest.raises(ApiV2Error) as caught:
        routes._training_request(request, {"task": task}, "fast", patch, model=model)
    assert caught.value.status == 503 and caught.value.code == code
