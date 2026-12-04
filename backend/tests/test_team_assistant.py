import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.assistant.catalogue import catalogue, operation_coverage
from backend.assistant.provider import FakeProvider, OpenAIProvider
from backend.tests.test_api_v2 import folder_drop, png
from backend.tests.test_team_server import ORIGIN, http_routes, login

pytest_plugins = ["backend.tests.test_team_server"]

BASE = "/api/v2/assistant"


@pytest.fixture
def session(team):
    app, _ = team
    app.state.core.state.v2_training_profile = "smoke"
    with TestClient(app, base_url=ORIGIN) as client:
        client.headers.update(login(client, "admin"))
        yield app, client


def wait(client, rid, *states):
    until = time.monotonic() + 180
    while time.monotonic() < until:
        view = client.get(f"{BASE}/runs/{rid}/events").json()
        if view["state"] in states:
            return view
        assert view["state"] in ("running", "approval", "question", "files"), view
        time.sleep(0.1)
    pytest.fail("시간 초과")


def start(app, client, scenario, **kw):
    app.state.assistant.provider = FakeProvider(scenario)
    r = client.post(
        BASE + "/runs",
        json=dict(message="이 폴더로 양불 검사 모델을 만들어 주십시오.", **kw),
    )
    assert r.status_code == 202, r.text
    return r.json()["id"]


def test_journey(session):
    app, c = session
    files, data = folder_drop()
    folder = c.post(
        BASE + "/uploads?purpose=import_photos", files=files, data=data
    ).json()["handle"]
    sample = c.post(
        BASE + "/uploads?purpose=predict",
        files={"file": ("secret.png", png(), "image/png")},
    ).json()["handle"]

    def scenario(ctx):
        assert ".png" not in json.dumps(ctx)
        scope = dict(project_id=ctx["project"])
        hist = {h["tool"]: h["result"] for h in ctx["history"]}
        if not scope["project_id"]:
            return "create_project", {"body": {"name": "양불 검사"}}
        if "import_photos" not in hist:
            return "import_photos", dict(scope, handle=folder)
        if "list_photos" not in hist:
            return "list_photos", scope
        if "patch_project" not in hist:
            assert hist["list_photos"]["counts"]["total"] == 16
            return "patch_project", dict(scope, body={"normalLabel": "OK"})
        if "start_training" not in hist:
            return "start_training", dict(scope, body={"speed": "fast"})
        scope["model_id"] = hist["get_job"]["modelId"]
        if "model_results" not in hist:
            return "model_results", scope
        assert hist["model_results"]["total"] == 4
        if "predict" not in hist:
            return "predict", dict(scope, handle=sample)
        assert hist["predict"]["verdict"] in ("OK", "NG", "REVIEW")
        return "final", {"text": "검증 사진 네 장과 새 사진의 판정을 확인했습니다."}

    rid = start(app, c, scenario, handles=[folder, sample])
    for tool in ("patch_project", "start_training"):
        event = wait(c, rid, "approval")["events"][-1]
        assert event["tool"] == tool
        assert c.post(f"{BASE}/runs/{rid}/approval", json={
            "requestId": event["requestId"], "approve": True,
        }).is_success
        if tool == "patch_project":
            while c.get(f"{BASE}/runs/{rid}/events").json()["events"][-1] == event:
                time.sleep(0.01)
    events = wait(c, rid, "done")["events"]
    assert events[-1]["type"] == "final"
    listing = next(e for e in events if e.get("operationId","").startswith("list_photos_")
                   and e["type"] == "result")
    for photo in listing["result"]["items"]:
        assert listing["displayNames"][photo["id"]].endswith(".png")
        assert listing["displayNames"][photo["label"]] in {"OK","NG"}
        assert "name" not in photo
    assert c.get(f"{BASE}/runs/{rid}/events").json()["events"] == events


def test_controls_and_scope(session):
    app, c = session
    project = c.post("/api/v2/projects", json={"name": "검사"}).json()["id"]

    def call(ctx):
        return "delete_project", {"project_id": project}

    rid = start(app, c, call, project=project)
    approval = wait(c, rid, "approval")["events"][-1]
    assert c.get("/api/v2/projects/" + project).status_code == 200
    url = f"{BASE}/runs/{rid}/approval"
    assert (
        c.post(url, json={"requestId": "unknown", "approve": True}).status_code == 409
    )
    other = start(app, c, call, project=project)
    wait(c, other, "approval")
    assert (
        c.post(
            f"{BASE}/runs/{other}/approval",
            json={"requestId": approval["requestId"], "approve": True},
        ).status_code
        == 409
    )
    c.post(f"{BASE}/runs/{other}/cancel")
    wait(c, other, "cancelled")
    decision = {"requestId": approval["requestId"], "approve": True}
    assert c.post(url, json=decision).is_success
    assert c.post(url, json=decision).status_code in (404, 409)
    wait(c, rid, "approval", "failed")
    assert c.get("/api/v2/projects/" + project).status_code == 404
    c.post(f"{BASE}/runs/{rid}/cancel")
    c.headers.update(login(c, "member"))
    assert c.get(f"{BASE}/runs/{rid}/events").status_code == 404
    assert c.put(BASE + "/settings", json={}).status_code == 403
    p = c.post("/api/v2/projects", json={"name": "다른 검사"}).json()["id"]
    for tool, identifier in [("delete_project", p), ("get_project", project)]:
        run = start(app, c, lambda ctx: (tool, {"project_id": identifier}), project=p)
        assert wait(c, run, "failed")["events"][-1]["status"] == 403


def test_budget_and_catalogue(session):
    app, c = session
    c.put(BASE + "/settings", json={"steps": 1})
    rid = start(app, c, lambda ctx: ("list_projects", {}))
    wait(c, rid, "budget")
    entries = app.state.assistant.entries
    coverage = [
        row
        for spec in (app.state.core.openapi(), app.openapi())
        for row in operation_coverage(spec)
    ]
    assert {(m.upper(), p) for _, m, p, _, _ in coverage} == {
        (m, p)
        for routes in (app.state.core.routes, app.routes)
        for m, p in http_routes(routes)
        if p.startswith("/api/v2/")
    }
    assert {name for name, _, _, _, rule in coverage if rule["exposed"]} == entries.keys()
    assert all(rule["risk"] and rule["role"] and rule["action"] for _, _, _, _, rule in coverage)
    assert all(rule.get("reason") for _, _, _, _, rule in coverage if not rule["exposed"])
    with pytest.raises(KeyError):
        catalogue({"paths": {"/api/v2/new": {"post": {}}}})


def test_provider_shape():
    import asyncio

    def respond(req):
        body = json.loads(req.content)
        assert body["store"] is False and body["model"] == "gpt-4.1-mini"
        assert req.headers["authorization"] == "Bearer mock"
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "function_call",
                        "name": "list_projects",
                        "arguments": "{}",
                    }
                ],
                "usage": {"total_tokens": 41},
            },
        )

    provider = OpenAIProvider("mock", "gpt-4.1-mini", httpx.MockTransport(respond))
    assert asyncio.run(provider.turn({"message": "확인"}, [], 500)) == (
        ("list_projects", {}),
        41,
    )


def test_question_and_secret(session):
    app, c = session
    secret = "sk-test-this-is-only-a-placeholder"
    assert secret not in c.put(BASE + "/settings", json={"key": secret}).text
    assert secret not in c.get(BASE + "/settings").text

    def scenario(ctx):
        if not ctx["history"]:
            return "ask_user", {"text": "어떤 이름표가 정상입니까?"}
        assert ctx["history"][-1]["answer"] == "정상"
        return "final", {"text": "확인했습니다."}

    rid = start(app, c, scenario)
    prompt = wait(c, rid, "question")["events"][-1]
    c.post(
        f"{BASE}/runs/{rid}/answer",
        json={"requestId": prompt["requestId"], "answer": "정상"},
    )
    wait(c, rid, "done")


def test_live_provider():
    import asyncio
    import os
    from backend.assistant.provider import KEY_ENV

    key = os.environ.get(KEY_ENV)
    if not key or not os.environ.get("MODU_ASSISTANT_LIVE_SMOKE"):
        pytest.skip("회사 키와 명시적 실시간 시험 설정이 필요합니다.")
    result, usage = asyncio.run(
        OpenAIProvider(key, "gpt-4.1-mini").turn(
            {"message": "한국어로 연결되었다고 답하십시오."}, [], 5000
        )
    )
    assert result[0] == "final" and usage > 0


def test_stale_approval_and_rejection(session):
    app, c = session
    pid = c.post("/api/v2/projects", json={"name": "검사"}).json()["id"]
    for approve in (False, True):
        rid = start(
            app, c, lambda ctx: ("delete_project", {"project_id": pid}), project=pid
        )
        event = wait(c, rid, "approval")["events"][-1]
        if approve:
            assert c.post(
                f"/api/v2/projects/{pid}/labels", json={"name": "새 이름표"}
            ).is_success
        decision = {"requestId": event["requestId"], "approve": approve}
        assert c.post(f"{BASE}/runs/{rid}/approval", json=decision).is_success
        assert wait(c, rid, "failed")["events"][-1]["status"] == (
            412 if approve else 403
        )
        assert c.get("/api/v2/projects/" + pid).is_success


def test_time_and_token_limits(session):
    app, c = session
    c.put(BASE + "/settings", json={"seconds": 1})
    rid = start(app, c, lambda ctx: ("ask_user", {"text": "확인하시겠습니까?"}))
    wait(c, rid, "budget")
    c.put(BASE + "/settings", json={"tokens": 1})
    rid = start(app, c, lambda ctx: ("list_projects", {}))
    ledger = wait(c, rid, "budget")
    assert len([e for e in ledger["events"] if e["type"] == "call"]) == 1


def test_recorded_provider_run(session):
    app, c = session
    turns = []

    def respond(request):
        payload = json.loads(request.content)
        ctx = json.loads(payload["input"])
        assert payload["store"] is False and payload["parallel_tool_calls"] is False
        specs = {t["name"]: t for t in payload["tools"]}
        assert "approval" not in specs and "settings" not in specs
        assert "handle" in specs["import_photos"]["parameters"]["required"]
        assert (
            specs["create_project"]["parameters"]["properties"]["body"]["properties"][
                "name"
            ]["type"]
            == "string"
        )
        assert "secret-file.png" not in payload["input"]
        if turns:
            assert ctx["history"][-1] == {
                "tool": "list_projects",
                "result": {"items": []},
            }
            item = {
                "type": "message",
                "content": [{"type": "output_text", "text": "프로젝트가 없습니다."}],
            }
        else:
            item = {
                "type": "function_call",
                "name": "list_projects",
                "arguments": "{}",
                "call_id": "call_1",
            }
        turns.append(item)
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [item],
                "usage": {"total_tokens": 101},
            },
        )

    app.state.assistant.provider = OpenAIProvider(
        "recorded", "gpt-4.1-mini", httpx.MockTransport(respond)
    )
    rid = c.post(
        BASE + "/runs", json={"message": "secret-file.png 프로젝트를 확인해 주십시오."}
    ).json()["id"]
    assert wait(c, rid, "done")["events"][-1]["usage"] == 202


def test_subject_bound_upload_and_revoked_session(session):
    app, c = session
    handle = c.post(
        BASE + "/uploads?purpose=predict", files={"file": ("x.png", png(), "image/png")}
    ).json()["handle"]
    peer = TestClient(app, base_url=ORIGIN)
    peer.headers.update(login(peer, "admin"))
    app.state.assistant.provider = FakeProvider(
        lambda ctx: ("final", {"text": "확인했습니다."})
    )
    assert (
        peer.post(
            BASE + "/runs", json={"message": "확인", "handles": [handle]}
        ).status_code
        == 404
    )
    pid = c.post("/api/v2/projects", json={"name": "검사"}).json()["id"]
    rid = start(
        app, c, lambda ctx: ("delete_project", {"project_id": pid}), project=pid
    )
    prompt = wait(c, rid, "approval")["events"][-1]
    assert c.post("/api/session/logout").is_success
    assert peer.post(
        f"{BASE}/runs/{rid}/approval",
        json={"requestId": prompt["requestId"], "approve": True},
    ).is_success
    assert wait(peer, rid, "failed")["events"][-1]["status"] == 401
    assert peer.get("/api/v2/projects/" + pid).is_success


def test_midrun_files_and_usage(session, monkeypatch):
    app, c = session
    monkeypatch.setenv("MODU_ASSISTANT_OPENAI_API_KEY","sample")
    assert c.get(BASE+"/status").json()["provider"] == "openai"
    async def probe(self):
        return "OK", 7
    monkeypatch.setattr(OpenAIProvider,"probe",probe)
    assert c.post(BASE+"/settings/test").json()["answer"] == "OK"
    rid = start(app,c,lambda ctx: ("final",{"text":"완료"}) if ctx["handles"] else
                ("request_files",{"purpose":"predict"}))
    paused = wait(c,rid,"files")
    req = paused["events"][-1]["requestId"]
    handle = c.post(BASE+"/uploads?purpose=predict", files={"file":("secret.png",png(),"image/png")}).json()["handle"]
    assert c.post(f"{BASE}/runs/{rid}/files",json=dict(requestId=req,handles=[handle])).is_success
    wait(c,rid,"done")
    assert any(row["tokens"] == 2 for row in c.get(BASE+"/usage").json()["items"])
    c.headers.update(login(c,"member"))
    assert c.get(BASE+"/status").json() == {"configured":True,"provider":"openai","model":"gpt-4.1-mini"}
    assert c.get(BASE+"/usage").json()["items"] == []
    assert c.post(BASE+"/settings/test").status_code == 403


def test_provider_probe_minimal_response():
    import asyncio
    def recorded(request):
        payload = json.loads(request.content)
        assert payload["max_output_tokens"] == 16 and "tools" not in payload
        return httpx.Response(200,json=dict(status="completed",output=[dict(content=[dict(text="provider reply")])],
                                             usage=dict(total_tokens=11)))
    provider = OpenAIProvider("example","gpt-4.1-mini",httpx.MockTransport(recorded))
    assert asyncio.run(provider.probe()) == ("provider reply",11)


def test_progress_updates_share_one_row(session):
    app,c = session
    rt = app.state.assistant
    rid = start(app,c,lambda ctx:("final",{"text":"끝"}))
    wait(c,rid,"done")
    with rt.db() as db:
        actor, = db.execute("SELECT actor FROM runs WHERE id=?",(rid,)).fetchone()
    run = dict(id=rid,actor=actor,project=None,state="done",message="테스트",usage=2,seq=2)
    rt.event(run,"progress","진행",progressId="job",epoch=1)
    feed = c.get(f"{BASE}/runs/{rid}/events").json()
    rt.event(run,"progress","진행",progressId="job",epoch=2)
    update, = c.get(f"{BASE}/runs/{rid}/events",params=dict(after=feed["cursor"])).json()["events"]
    assert update["progressId"] == "job" and update["epoch"] == 2
    assert sum(e["type"] == "progress" for e in c.get(f"{BASE}/runs/{rid}/events").json()["events"]) == 1


def test_delete_stored_assistant_key_requires_admin_and_csrf(session, monkeypatch):
    app, client = session
    from backend.assistant.api import KEY_ENV

    monkeypatch.delenv(KEY_ENV, raising=False)
    with app.state.assistant.db() as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES(1,?,?)", ("{}", "temporary-test-key"))
        db.commit()
    url = BASE + "/settings/key"
    denied = client.delete(url, headers={"X-CSRF-Token": "wrong"})
    assert denied.status_code in (401, 403)
    with TestClient(app, base_url=ORIGIN) as member:
        member.headers.update(login(member, "member"))
        assert member.delete(url).status_code == 403
    assert client.delete(url).json() == {"configured": False}
    assert app.state.assistant.config()[1] is None
