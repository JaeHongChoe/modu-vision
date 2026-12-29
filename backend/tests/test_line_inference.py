import time
import threading
import pytest

from backend.api.v2 import line_keys, line_inference as line, store
from backend.tests.test_api_v2 import create, server

pytestmark = pytest.mark.usefixtures("opened_release")


def test_keys_revoked_and_scoped(tmp_path):
    folder = tmp_path / "projects"
    key = line_keys.issue(folder, "p", "admin", "검사 라인")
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
        state["activeModelId"] = "model"
        state["designationHistory"] = [{"modelId": "model"}]  # 운영 모델로 지정한 모델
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
        state["activeModelId"] = "model"
        state["designationHistory"] = [{"modelId": "model"}]  # 운영 모델로 지정한 모델
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = "test"
    started, release = threading.Event(), threading.Event()

    def wait(*args):
        started.set()
        assert release.wait(30)
        return dict(verdict="합격", reasons=[])

    def photo():
        return UploadFile(BytesIO(b"photo"), filename="x.jpg")

    monkeypatch.setattr(line, "evaluate", wait)
    try:
        # The time counts from the arrival, so this one has to last until the evaluation has begun.
        first = line.infer(pid, "model", request, photo(), 3)
        assert started.is_set()
        second = line.infer(pid, "model", request, photo(), 30)   # answered at once: another photo has the place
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
    assert client.post(base + "/inference-keys", headers=headers, json={"name": "  "}).status_code == 422
    key = client.post(base+"/inference-keys", headers=headers, json={"name": "입고 라인"}).json()
    changed = client.put(base + "/inference-keys/" + key["id"], headers=headers,
                         json={"name": "검사 라인", "monitor": True})
    assert changed.is_success, changed.text
    summary, = client.get(base + "/inference-keys").json()["items"]
    assert summary["name"] == "검사 라인" and summary["monitor"] is True
    assert summary["createdBy"] == "admin" and summary["createdAt"]
    assert summary["scope"] == "line_inference" and summary["lastUsedAt"] is None
    assert summary["revoked"] is False and summary["useCount"] == 0 and "key" not in summary
    token = {"Authorization": "Bearer "+key["key"]}
    url = base+"/models/missing/infer"
    client.cookies.clear()
    from types import SimpleNamespace
    from backend import team_server
    with monkeypatch.context() as clock:
        clock.setattr(team_server, "time", SimpleNamespace(time=lambda: 100., monotonic=time.monotonic))
        response = client.post(url, headers=token, files={"file":("x.jpg",b"invalid")})
    assert response.json()["time"] == "1970-01-01T00:01:40+00:00"
    assert response.status_code == 200 and response.json()["verdict"] == "재검"
    assert response.json()["reasons"] == ["not_found"]
    assert client.get(base+"/decisions",headers=token).status_code == 401
    assert client.get(base + "/decision-summary", headers=token).status_code == 401
    assert client.get(base + "/operation-day", headers=token).status_code == 401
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
    first = line_keys.issue(projects, "p", "admin", "검사 라인")["key"]
    second = line_keys.issue(projects, "p", "admin", "검사 라인")["key"]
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
    assert api.get(url).json() == dict(configuredBy="admin", enabled=True, url=address, reentryRequired=False, pendingCount=1, failedCount=0, attempts=[])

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
    assert api.get(url).json() == dict(configuredBy=None, enabled=False, url=None, reentryRequired=False, pendingCount=0, failedCount=0, attempts=[])
    assert api.get(f"/api/v2/projects/{project}/decisions").json()["items"] == []
    bad_range = api.get(f"/api/v2/projects/{project}/decisions",
                        params={"start": "2026-12-02T00:00:00Z", "end": "2026-12-01T00:00:00Z"})
    assert bad_range.status_code == 422 and bad_range.json()["code"] == "invalid_range"


@pytest.mark.parametrize("source", ["photo", "region"])
def test_line_rechecks_if_source_deleted_before_commit(server, source):
    import hashlib
    from backend.tests.test_api_v2 import png
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = server
    pid = create(api)
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    with store.transaction(project) as state:
        state["archivedInspections"] = {"old": {"deletedAt": "2026-01-01"}}
    data = png(7)
    item = dict(decisionId="a", source="api", project=pid, time="2026-02-01T00:00:00+00:00",
                modelId="m", modelVersion=None, policyVersion=None, name="test.png", photoHash=hashlib.sha256(data).hexdigest(),
                overrideHistory=[], policy={}, regions=[], reasons=["operator_decision"], verdict="합격",
                fieldScoreValid=True, modelVerdict="REVIEW", decisionSourceRun="old" if source == "photo" else "another",
                carriedDecision={"decision": "OK"}, regionDecisions=[{"sourceRun": "old" if source == "region" else "another"}])
    line.record_line(project, item, data=data,
                     region_revision=None, wait_limit=None, deadline=None, answering=False)
    assert item["verdict"] == "재검" and item["reasons"] == ["changed_evidence"] and item["fieldImageAvailable"]
    assert not item["decisionSourceRun"] and not item["carriedDecision"] and not item["regionDecisions"]


def test_line_queue_includes_scored_rechecks_without_field_evidence_and_verifies_the_original(team):
    import hashlib
    from backend.api.v2 import line_inference
    from backend.tests.line_photos import damage, lose
    from backend.tests.test_api_v2 import png
    from backend.tests.test_api_v2_lifecycle import routes_project
    from backend.tests.test_team_server import login

    app, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", headers=admin, json={"name": "라인 재검", "task": "classification"}).json()["id"]
    project = routes_project(next(app.state.core.state.project_dir.glob(f"*-{pid}")))
    base = "/api/v2/projects/" + pid
    data = png(7)
    digest = hashlib.sha256(data).hexdigest()
    item = dict(decisionId="a", source="api", project=pid, time="2025-02-01T00:00:00+00:00",
                modelId="m", modelVersion=None, policyVersion=None, name="test.png", photoHash=digest,
                overrideHistory=[], policy={}, regions=[], reasons=["low_confidence"], verdict="재검",
                fieldScoreValid=True, modelVerdict="REVIEW")
    line_inference.record_line(project, dict(item), data=data,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    line_inference.record_line(project, dict(item, decisionId="b", reasons=["timeout"],
                                             fieldScoreValid=False, modelVerdict=None), data=data,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    line_inference.record_line(project, dict(item, decisionId="c", partId="둘째 부품"), data=data,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    queue = base + "/review?kind=line"
    assert [r["id"] for r in api.get(queue).json()["items"]] == ["line/a", "line/c"]
    first, = api.get(queue + "&summary=true").json()["items"]
    assert first["id"] == "line/a" and first["group"]["total"] == 2
    assert "decision" not in first and "defectScore" not in first
    other, = api.get(queue + "&summary=true&focus=line/c").json()["items"]
    assert other["id"] == "line/c" and other["group"]["total"] == 2
    assert other["partId"] == "둘째 부품" and other["at"] == item["time"]
    assert first["at"] == item["time"] and not first.get("partId")
    assert api.get(queue + "&limit=1&offset=1").json()["items"] == [{k: v for k, v in other.items() if k != "group"}]
    assert api.get(first["originalUrl"]).headers["cache-control"] == "no-store"
    path = base + "/line-decisions/a/confirmation"
    claim = api.post(base + "/review/actions", headers=admin, json={"item": "line/a", "action": "claim"}).json()
    expected = {key: claim[key] for key in ("claimedBy", "claimedAt")}
    assert api.post(base + "/review/actions", headers=admin,
                    json={"item": "line/a", "action": "release", "expectedClaim": expected}).is_success
    stale = api.put(path, headers=admin, json={"revision": 0, "verdict": "OK", "expectedClaim": expected})
    assert stale.status_code == 409 and stale.json()["code"] == "review_claim_changed"
    assert api.put(path, headers=admin, json={"revision": 0, "verdict": "NG"}).is_success
    assert api.put(path, headers=admin, json={"revision": 0, "verdict": "OK"}).status_code == 409
    assert api.put(path, headers=admin, json={"revision": 1, "verdict": None}).is_success
    assert api.put(base + "/line-decisions/b/confirmation", headers=admin,
                   json={"revision": 0, "verdict": "OK"}).status_code == 404
    damage(project, digest, png(8))
    assert api.get(first["originalUrl"]).status_code == 409
    # The kept bytes are not the photo that was judged: the photo is refused, and the record is decided like one
    # whose photo was not kept. A pass without the statement that the part itself was checked is not taken.
    unchecked = api.put(path, headers=admin, json={"revision": 2, "verdict": "OK"})
    assert unchecked.status_code == 422 and unchecked.json()["code"] == "part_check_required"
    # Both stored bytes are that digest's (records a and c): they are listed after the records with a photo,
    # marked, in arrival order.
    listed = api.get(queue).json()["items"]
    assert [(r["id"], r["revision"], r.get("photoUnreadable")) for r in listed] == [("line/a", 2, True), ("line/c", 0, True)]
    assert all(r["photoAvailable"] is False and "originalUrl" not in r for r in listed)
    lose(project, digest)
    assert api.get(first["originalUrl"]).status_code == 404
    # The photo is gone: a reject is still one action, and it is recorded as made without the photo.
    rejected = api.put(path, headers=admin, json={"revision": 2, "verdict": "NG"})
    assert rejected.status_code == 200 and rejected.json()["verdict"] == "불합격"
    assert rejected.json()["overrideHistory"][-1]["photoUnreadable"] is True


def test_idempotent_replay_and_conflict(team):
    from backend.tests.test_team_server import login
    _, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", json={"name":"키", "task":"classification"}, headers=admin).json()["id"]
    base = f"/api/v2/projects/{pid}"
    key = api.post(base + "/inference-keys", headers=admin, json={"name": "검사 라인"}).json()["key"]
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
    key = line_keys.issue(projects, "p", "admin", "검사 라인")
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

def test_unfinished_idempotent_line_request_can_resume_in_new_process(server):
    from backend.api.v2 import line_answers
    from backend.api.v2.errors import ApiV2Error
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)

    def take(photo, decision, owner="this-process"):
        return line_answers.take_request(project, "part", photo, None, owner=owner, decision_id=decision, unproven=False,
                                         only_key=lambda: True)

    assert take("same-photo", "first") == (None, "first", False)
    with pytest.raises(ApiV2Error, match="아직 확정"):
        take("same-photo", "second")
    # The same decision goes on: one request key never points to two.
    assert take("same-photo", "third", owner="new-process") == (None, "first", False)
    with pytest.raises(ApiV2Error, match="다른 검사 요청"):
        take("different-photo", "fourth", owner="new-process")


def test_interrupted_line_can_resume_after_restart(tmp_path):
    from backend.tests.release_values import opening
    from backend.tests.test_getitune_journey import live_daemon
    from backend.tests.test_operating_model import mark_designated

    setup = opening() + """
from backend.api.v2 import line_inference
def readiness(request, project, model):
    if model == "sorting":
        raise line_inference.ApiV2Error(409, "line_model_mode", "양불 모델을 지정하십시오.")
line_inference.prepare_line_model = readiness
"""
    with live_daemon(tmp_path, setup=setup) as start:
        api, process = start()
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        key = api.post(base + "/inference-keys", json={"name": "검사 입력", "monitor": True}).json()["id"]
        path = base + f"/inference-keys/{key}/resume"
        folder = tmp_path / "projects"
        mark_designated(folder, pid, "sorting")
        line_keys.set_error(folder, key, time.time(), "양불 모델을 지정하십시오.")
        process.kill()
        process.wait(timeout=10)
        api, _ = start()
        stopped, = api.get(base + "/operations-status").json()["lineKeys"]
        assert stopped["state"] == "stopped" and stopped["canResume"]
        assert api.post(path).json()["code"] == "line_model_mode"
        mark_designated(folder, pid, "binary")
        assert api.post(path).status_code == 200
        resumed, = api.get(base + "/operations-status").json()["lineKeys"]
        assert resumed["state"] == "running" and not resumed["canResume"]
        assert resumed["lastPhotoAt"] is None
        api.delete(base + f"/inference-keys/{key}").raise_for_status()
        assert api.post(path).status_code == 404
