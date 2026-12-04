import time
import threading
import pytest

from backend.api.v2 import line_keys, line_inference as line, store
from backend.tests.test_api_v2 import create, server


def test_keys_revoked_and_scoped(tmp_path):
    folder = tmp_path / "projects"
    key = line_keys.issue(folder, "p", "admin")
    assert line_keys.authorize(folder, "p", key["key"])[0] == 200
    assert line_keys.authorize(folder, "other", key["key"])[0] == 401
    assert line_keys.revoke(folder, "p", key["id"], "admin")
    assert line_keys.authorize(folder, "p", key["key"])[0] == 401
    assert key["key"].encode() not in (tmp_path / "line-keys.sqlite").read_bytes()


def test_fail_closed(server, monkeypatch):
    from fastapi import Request, UploadFile
    from io import BytesIO
    app, api = server
    pid = create(api)
    from backend.api.routes_project import _load_project_unfenced
    project = next(p for d in app.state.project_dir.iterdir() if (d / "project.json").is_file() and (p := _load_project_unfenced(d))["id"] == pid)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
    request = Request(dict(type="http",app=app,path_params={"project_id":pid}))
    request.state.scoped_project = project
    request.state.line_key_id = "test"
    def crash(*args):
        raise RuntimeError()
    file = lambda: UploadFile(BytesIO(b"fail"), filename="x.jpg")
    monkeypatch.setattr(line, "evaluate", crash)
    assert line.infer(pid, "model", request, file(), 1)["verdict"] == "재검"
    release = threading.Event()
    monkeypatch.setattr(line, "evaluate", lambda *args: release.wait())
    try:
        decision = line.infer(pid, "model", request, file(), .001)
        assert decision["verdict"] == "재검" and decision["reasons"] == ["timeout"]
    finally:
        release.set()
        assert line._slot.acquire(timeout=10)
        line._slot.release()


def test_timed_out_line_request_keeps_slot_until_worker_exits(server, monkeypatch):
    import threading
    from fastapi import Request, UploadFile
    from io import BytesIO
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = server
    pid = create(api)
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = "test"
    release = threading.Event()

    def wait(*args):
        assert release.wait(10)
        return dict(verdict="합격", reasons=[])

    def photo():
        return UploadFile(BytesIO(b"photo"), filename="x.jpg")

    monkeypatch.setattr(line, "evaluate", wait)
    try:
        first = line.infer(pid, "model", request, photo(), .001)
        second = line.infer(pid, "model", request, photo(), .1)
        assert first["verdict"] == second["verdict"] == "재검"
        assert first["reasons"] == ["timeout"] and second["reasons"] == ["inference_busy"]
    finally:
        release.set()
        assert line._slot.acquire(timeout=10)
        line._slot.release()


def test_team_line_authentication_and_export(team, monkeypatch):
    from backend.tests.test_team_server import login
    app, client = team
    headers = login(client, "admin")
    project = client.post("/api/v2/projects",json={"name":"라인","task":"classification"},headers=headers).json()["id"]
    base = "/api/v2/projects/" + project
    key = client.post(base+"/inference-keys", headers=headers).json()
    summary, = client.get(base + "/inference-keys").json()["items"]
    assert summary["createdBy"] == "admin" and summary["createdAt"]
    assert summary["scope"] == "line_inference" and summary["lastUsedAt"] is None
    assert summary["revoked"] is False and summary["useCount"] == 0 and "key" not in summary
    token = {"Authorization": "Bearer "+key["key"]}
    url = base+"/models/missing/infer"
    client.cookies.clear()
    response = client.post(url, headers=token, files={"file":("x.jpg",b"invalid")})
    assert response.status_code == 200 and response.json()["verdict"] == "재검"
    assert response.json()["reasons"] == ["not_found"]
    assert client.get(base+"/decisions",headers=token).status_code == 401
    headers = login(client, "admin")
    summary, = client.get(base + "/inference-keys").json()["items"]
    assert summary["useCount"] == 1 and summary["lastUsedAt"]
    assert client.get(base+"/decisions?format=jsonl").json()["decisionId"] == response.json()["decisionId"]
    assert client.delete(base+"/inference-keys/"+key["id"],headers=headers).is_success
    assert client.get(base + "/inference-keys").json()["items"][0]["revoked"] is True
    assert client.post(url,headers=token,files={"file":("x.jpg",b"invalid")}).status_code == 401


from backend.tests.test_team_server import team


def test_webhook_retries_signed_record(tmp_path, monkeypatch):
    from backend.api.v2 import decision_records as records
    import hmac
    import hashlib
    with records.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'https://example.test/quality','test')")
        records.save(db,dict(decisionId="1",time="2026-01-01T00:00:00+00:00",verdict="재검"))
    statuses = iter([503,200])
    def post(url, data, headers, **kwargs):
        assert hmac.compare_digest(headers["X-Modu-Signature"],hmac.new(b"test",data,hashlib.sha256).hexdigest())
        timestamp = headers["X-Modu-Timestamp"]
        delivery = headers["X-Modu-Delivery-Id"]
        signed = timestamp.encode() + b"." + delivery.encode() + b"." + data
        assert abs(time.time() - int(timestamp)) < 60
        assert hmac.compare_digest(headers["X-Modu-Signature-V2"], hmac.new(b"test", signed, hashlib.sha256).hexdigest())
        return next(statuses)
    monkeypatch.setattr(records.webhook_transport,"post",post)
    records.deliver(tmp_path)
    with records.connection(tmp_path) as db:
        assert db.execute("select attempts,due from mes.outbox").fetchone()[0] == 1
        db.execute("update mes.outbox set due=0")
    records.deliver(tmp_path)
    with records.connection(tmp_path) as db:
        assert db.execute("select count(*) from mes.outbox").fetchone()[0] == 0


def test_key_rate_limit_is_per_key_and_expires(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    monkeypatch.setattr(line_keys.time, "time", lambda: 1000)
    first = line_keys.issue(projects, "p", "admin")["key"]
    second = line_keys.issue(projects, "p", "admin")["key"]
    for _ in range(120):
        assert line_keys.authorize(projects, "p", first)[0] == 200
    assert line_keys.authorize(projects, "p", first)[0] == 429
    assert line_keys.authorize(projects, "p", second)[0] == 200
    monkeypatch.setattr(line_keys.time, "time", lambda: 1060)
    assert line_keys.authorize(projects, "p", first)[0] == 200


def test_webhook_state_and_signed_test_delivery(team, monkeypatch):
    from backend.api.v2 import decision_records as records
    from backend.tests.test_team_server import login
    import hashlib
    import hmac
    import json

    app, api = team
    admin = login(api, "admin")
    project = api.post("/api/v2/projects", json={"name":"webhook","task":"classification"}, headers=admin).json()["id"]
    url = f"/api/v2/projects/{project}/decision-webhook"
    assert api.post(url + "/test", headers=admin).json()["code"] == "webhook_disabled"
    address = "https://example.test/mes"
    monkeypatch.setattr(records.webhook_transport, "destination", lambda url: None)
    secret = api.put(url, headers=admin, json={"url": address}).json()["secret"]
    queued = api.post(url + "/test", headers=admin)
    assert queued.status_code == 202
    delivery = queued.json()["deliveryId"]
    assert api.get(url).json() == dict(configuredBy="admin", enabled=True, url=address, pendingCount=1, attempts=[])

    def post(url, data, headers, **kwargs):
        assert url == address
        assert json.loads(data)["type"] == "test"
        assert headers["X-Modu-Signature"] == hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()
        return 503

    monkeypatch.setattr(records.webhook_transport, "post", post)
    directory = next(app.state.core.state.project_dir.glob(f"*-{project}")) / "v2"
    records.deliver(directory)
    result = api.get(url).json()
    attempt, = result["attempts"]
    assert result["pendingCount"] == 1 and attempt["deliveryId"] == delivery
    assert attempt["status"] == 503 and attempt["error"] == "http_error" and attempt["attemptedAt"]
    assert api.put(url, headers=admin, json={"url": None}).json() == {"enabled": False}
    assert api.get(url).json() == dict(configuredBy=None, enabled=False, url=None, pendingCount=0, attempts=[])
    assert api.get(f"/api/v2/projects/{project}/decisions").json()["items"] == []
    bad_range = api.get(f"/api/v2/projects/{project}/decisions",
                        params={"start": "2026-12-02T00:00:00Z", "end": "2026-12-01T00:00:00Z"})
    assert bad_range.status_code == 422 and bad_range.json()["code"] == "invalid_range"


def test_idempotent_replay_and_conflict(team):
    from backend.tests.test_team_server import login
    _, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", json={"name":"키", "task":"classification"}, headers=admin).json()["id"]
    base = f"/api/v2/projects/{pid}"
    key = api.post(base + "/inference-keys", headers=admin).json()["key"]
    api.cookies.clear()
    def post(data, idem="part-1"):
        return api.post(base + "/models/missing/infer", files={"file": ("x.png", data)},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": idem})
    first = post(b"photo")
    assert first.status_code == 200 and post(b"photo").json() == first.json()
    assert post(b"changed").status_code == 409
    assert post(b"photo", "a/b").status_code == 422
    login(api, "admin")
    assert len(api.get(base + "/decisions").json()["items"]) == 1


def test_rate_refusals_and_history_are_bounded(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    now = 1_000_000
    monkeypatch.setattr(line_keys.time, "time", lambda: now)
    key = line_keys.issue(projects, "p", "admin")
    for _ in range(120):
        assert line_keys.authorize(projects, "p", key["key"])[0] == 200
    for _ in range(3):
        assert line_keys.authorize(projects, "p", key["key"])[0] == 429
    with line_keys.connect(projects) as db:
        assert db.execute("select count(*) from audit where event='429'").fetchone()[0] == 1
    now += 100 * 86400
    assert line_keys.authorize(projects, "p", key["key"])[0] == 200
    with line_keys.connect(projects) as db:
        assert db.execute("select count(*) from audit").fetchone()[0] == 1
    item, = line_keys.list_keys(projects, "p")
    assert item["createdBy"] == "admin" and item["useCount"] == 121
