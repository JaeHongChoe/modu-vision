import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.assistant import intent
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


def test_photo_summary_counts_only_disclose_aliases_and_measurements(session):
    runtime = session[0].state.assistant
    run = {"labels": {}}
    visible = runtime.compact(run, {"counts": {
        "total": 10, "reviewed": 8, "ready": True,
        "photosPerClass": {"긁힘": 3, "눌림/찍힘": 2}, "unlisted": "내부 자료",
    }})["counts"]
    assert visible["photosPerClass"] == {run["labels"]["긁힘"]: 3, run["labels"]["눌림/찍힘"]: 2}
    assert visible["reviewed"] == 8
    for private in ("긁힘", "눌림", "내부 자료"):
        assert private not in json.dumps(visible, ensure_ascii=False)
    data = dict(total=12, train=8, calibrationGood=2, defects=2, ready=True)
    assert runtime.compact(run, {"counts": data})["counts"] == data


def test_evaluation_summary_keeps_only_consistent_aggregate_counts():
    from backend.assistant.runtime import evaluation_summary

    saved = dict(defects=47, missed=3, overcalls=6, total=101, split="test", missedLocations=5)
    rows = [{"path": "숨김", "name": "사진.png"}] * 105
    assert evaluation_summary({"evaluationFacts": dict(saved, name="숨김", photos=rows), "mistakes": rows}) == {
        "evaluationFacts": saved, "mistakeCount": 105,
    }
    for bad in (None, {}, dict(saved, missed=None), dict(saved, missed=True), dict(saved, defects=0),
                dict(saved, total=43), dict(saved, missed=48)):
        assert evaluation_summary({"evaluationFacts": bad, "validationPolicy": {"counts": {"missed": 0}}}) == {
            "evaluationFacts": None,
        }
    invalid = dict(saved, overcalls=55, missedLocations=48, split="숨김")
    assert evaluation_summary({"evaluationFacts": invalid}) == {
        "evaluationFacts": dict(defects=47, missed=3, total=101),
    }
    assert evaluation_summary({"task": "text_reading"}) == {}


def test_assistant_distinguishes_classification_errors_from_saved_pass_candidates():
    from backend.assistant.runtime import evaluation_summary

    saved = dict(defects=4, missed=0, total=8, split="test", misclassifiedDefects=4)
    assert evaluation_summary({"evaluationFacts": dict(saved, photos=[{"name": "숨김"}])}) == {
        "evaluationFacts": saved,
    }
    for invalid in (True, -1, 5, 1.2, "4"):
        assert evaluation_summary({"evaluationFacts": dict(saved, misclassifiedDefects=invalid)}) == {
            "evaluationFacts": None,
        }
    assert evaluation_summary({"evaluationFacts": dict(saved, missed=3, misclassifiedDefects=2)}) == {
        "evaluationFacts": None,
    }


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
        facts = hist["model_results"]["evaluationFacts"]
        assert facts["total"] == 4 and facts["defects"] == 2 and 0 <= facts["missed"] <= 2
        assert set(facts) <= {"defects", "missed", "overcalls", "total", "split", "missedLocations"}
        if "predict" not in hist:
            return "predict", dict(scope, handle=sample)
        assert hist["predict"]["verdict"] in ("OK", "NG", "REVIEW")
        return "final", {"text": "검증 사진 네 장과 새 사진의 판정을 확인했습니다."}

    rid = start(app, c, scenario, handles=[folder, sample])
    # Every write waits for a card, the new project and the import included (security review RV-8).
    for tool in ("create_project", "import_photos", "patch_project", "start_training"):
        event = wait(c, rid, "approval")["events"][-1]
        assert event["tool"] == tool
        assert c.post(f"{BASE}/runs/{rid}/approval", json={
            "requestId": event["requestId"], "approve": True,
        }).is_success
        if tool != "start_training":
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
    response = c.post(url, json=decision)
    assert response.is_success
    assert response.json() == {"accepted": True, "removal": {"project": project, "complete": True}}
    assert c.post(url, json=decision).status_code in (404, 409)
    # Removal now ends the run immediately, even if the provider would request it again.
    finished = wait(c, rid, "done")["events"]
    assert [e["requestId"] for e in finished if e["type"] == "approval"] == [approval["requestId"]]
    assert [e["approved"] for e in finished if e["type"] == "decision"] == [True]
    assert [e["result"]["deleted"] for e in finished if "deleted" in e.get("result", {})] == [project]
    assert c.get("/api/v2/projects/" + project).status_code == 404
    assert c.post(f"{BASE}/runs/{rid}/cancel").status_code == 404
    p = c.post("/api/v2/projects", json={"name": "다른 검사"}).json()["id"]
    c.headers.update(login(c, "member"))
    assert c.get(f"{BASE}/runs/{rid}/events").status_code == 404
    assert c.put(BASE + "/settings", json={}).status_code == 403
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


def test_request_history_page_only_contains_the_callers_currently_visible_previews(session):
    app, client = session
    users = app.state.accounts.users()
    owner = next(user for user in users if user["administrator"])
    person = next(user for user in users if not user["administrator"])
    name = "기간별 검사 이력"
    pid = client.post("/api/v2/projects", json={"name": name}).json()["id"]
    path = f"/api/v2/projects/{pid}/access"
    start = 1730412345
    with app.state.assistant.db() as db:
        for n in range(103):
            rid = f"record-{n}"
            message = f"{n}번째 요청 " + "자료 확인 " * 50 + "마지막 문구"
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (rid, person["id"], pid, "done", message))
            db.execute("INSERT INTO events VALUES(?,?,?)", (
                rid, 1, json.dumps({"timestamp": start + n, "type": "plan", "text": "계획"}),
            ))
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?)", ("global", person["id"], None, "files", "사진 수 확인"))
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?)", ("different", owner["id"], pid, "done", "다른 사람의 요청"))
        db.commit()
    url = BASE + "/runs"
    assert client.get(url).json() == [{"id": "different", "project": pid, "state": "done"}]
    assert len(client.get(url, params={"previews": True}).json()) == 1
    with TestClient(app, base_url=ORIGIN) as peer:
        peer.headers.update(login(peer, person["username"]))
        normal = peer.get(url, params={"limit": 2}).json()
        assert normal == [{"id": "global", "project": None, "state": "files"},
                          {"id": "record-102", "project": pid, "state": "done"}]
        first = peer.get(url, params={"previews": True, "limit": 9}).json()
        assert len(first) == 9 and first[0]["preview"] == "사진 수 확인"
        assert first[0]["startedAt"] is None and first[0]["projectName"] is None
        assert first[1]["projectName"] == name and first[1]["startedAt"] == start + 102
        assert first[1]["preview"].startswith("102번째 요청 ") and first[1]["preview"].endswith("…")
        assert len(first[1]["preview"]) <= 81 and "마지막 문구" not in json.dumps(first, ensure_ascii=False)
        last = peer.get(url, params={"previews": True, "project": pid, "limit": 9, "offset": 100}).json()
        assert [item["id"] for item in last] == ["record-2", "record-1", "record-0"]
        assert client.put(path, json={"mode": "assigned", "losingAccess": [person["id"]]}).is_success
        assert peer.get(url, params={"previews": True}).json() == first[:1]
        assert peer.get(url, params={"previews": True, "project": pid}).status_code == 404
        assert peer.get(url + "/record-102/events").status_code == 404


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


@pytest.fixture
def gpu_approval_server(monkeypatch, tmp_path):
    from backend.api.v2 import training_device
    from backend.engine import gpu_pool, shared_scheduler

    pool = shared_scheduler.ResourceLeases(tmp_path / "approval")
    with pool.connect() as db:
        gpu_pool.settings(db, 1)
    devices = [dict(index=0, logicalIndex=0, uuid="gpu-a", name="시험 장치", totalMiB=256, freeMiB=128,
                    heldBy=[], externalProcess=False)]
    training = dict(state="ok", preference="auto", visibleDevices=1)
    monkeypatch.setattr(shared_scheduler, "shared_leases", lambda: pool)
    monkeypatch.setattr(gpu_pool, "inventory", lambda leases: [d.copy() for d in devices])
    monkeypatch.setattr(training_device, "status", lambda request: training.copy())
    return pool, devices, training


@pytest.mark.parametrize(("device", "reason"), [
    ("cpu", "gpu_cpu_only"),
    ("absent", "gpu_unavailable"),
    ("hidden", "gpu_unavailable"),
    ("missing_index", "gpu_unavailable"),
    ("unchecked", "gpu_unavailable"),
    ("unavailable", "gpu_unavailable"),
    ("offline", "gpu_unavailable"),
])
def test_gpu_approval_requires_available_devices(session, gpu_approval_server, device, reason, monkeypatch):
    from backend.engine import gpu_pool

    app, client = session
    pool, devices, training = gpu_approval_server
    if device == "absent":
        devices.clear()
    elif device == "hidden":
        devices[0]["logicalIndex"] = None
    elif device == "offline":
        def unavailable(leases):
            raise OSError("장치 조회 실패")

        monkeypatch.setattr(gpu_pool, "inventory", unavailable)
    elif device != "missing_index":
        training["state"] = device
    indices = [1] if device == "missing_index" else None

    def scenario(ctx):
        return "set_gpu_settings", {"body": {"allowedGpuIndices": indices, "maxConcurrentJobs": 2}}

    rid = start(app, client, scenario)
    result = wait(client, rid, "approval", "failed")
    assert result["state"] == "failed"
    assert not any(e["type"] == "approval" for e in result["events"])
    assert result["events"][-1]["reason"] == reason
    assert "GPU" in result["events"][-1]["text"]
    with pool.connect() as db:
        assert gpu_pool.settings(db, -1)["maxConcurrentJobs"] == -1   # nothing was stored


@pytest.mark.parametrize(("change", "reason"), [
    ("cpu", "gpu_cpu_only"),
    ("replaced", "gpu_settings_changed"),
    ("hidden", "gpu_unavailable"),
])
def test_gpu_approval_rechecks_the_device_before_saving(session, gpu_approval_server, change, reason):
    from backend.engine import gpu_pool

    app, client = session
    pool, devices, training = gpu_approval_server

    def scenario(ctx):
        if any(row["tool"] == "set_gpu_settings" for row in ctx["history"]):
            return "final", {"text": "변경했습니다."}
        return "set_gpu_settings", {"body": {"allowedGpuIndices": [0], "maxConcurrentJobs": 1}}

    rid = start(app, client, scenario)
    event = wait(client, rid, "approval", "failed")["events"][-1]
    assert event["type"] == "approval" and "gpu-a" not in json.dumps(event)
    if change == "cpu":
        training["state"] = "cpu"
    elif change == "replaced":
        devices[0]["uuid"] = "gpu-b"
    else:
        devices[0]["logicalIndex"] = None
    assert client.post(
        f"{BASE}/runs/{rid}/approval", json={"requestId": event["requestId"], "approve": True}
    ).is_success
    result = wait(client, rid, "done", "failed")
    assert result["state"] == "failed"
    assert result["events"][-1]["reason"] == reason
    with pool.connect() as db:
        assert gpu_pool.settings(db, -1)["maxConcurrentJobs"] == -1   # nothing was stored


@pytest.mark.parametrize("race", [False, True])
def test_gpu_approval_checks_the_saved_settings_at_write(session, monkeypatch, gpu_approval_server, race):
    from backend.engine import gpu_pool

    app, client = session
    pool, _, _ = gpu_approval_server
    path = "/api/v2/server/gpus/settings"
    before = {"allowedGpuIndices": None, "maxConcurrentJobs": 2}
    proposed = {"allowedGpuIndices": [], "maxConcurrentJobs": 3}
    other = {"allowedGpuIndices": [0], "maxConcurrentJobs": 1}
    assert client.put(path, json=before).is_success
    rt = app.state.assistant
    invoke = rt.invoke

    async def write_after_last_preview(run, name, args):
        if name == "set_gpu_settings" and race:
            with pool.connect() as db:
                gpu_pool.save_settings(db, json.dumps(other))
        return await invoke(run, name, args)

    monkeypatch.setattr(rt, "invoke", write_after_last_preview)

    def scenario(ctx):
        if any(row["tool"] == "set_gpu_settings" for row in ctx["history"]):
            return "final", {"text": "학습 설정을 저장했습니다."}
        return "set_gpu_settings", {"body": proposed}

    rid = start(app, client, scenario)
    event = wait(client, rid, "approval", "failed")["events"][-1]
    assert event["type"] == "approval"
    assert event["target"]["scope"] == "설치 서버 전체"
    assert event["operationTitle"] == "학습 GPU와 동시 실행 수 설정"
    assert any(e.get("operationTitle") == "GPU 허용 범위와 동시 작업 수 확인" for e in wait(
        client, rid, "approval"
    )["events"] if e["type"] == "call")
    for key in before:
        assert event["target"]["current"][key] == before[key]
        assert event["target"][key] == proposed[key]
    assert client.post(
        f"{BASE}/runs/{rid}/approval", json={"requestId": event["requestId"], "approve": True}
    ).is_success
    result = wait(client, rid, "done", "failed")
    assert result["state"] == ("failed" if race else "done")
    if race:
        assert result["events"][-1]["status"] == 409
        assert result["events"][-1]["reason"] == "gpu_settings_changed"
        assert "GPU 설정이 바뀌어 저장하지 않았습니다" in result["events"][-1]["text"]
    assert client.get(path).json() == dict(other if race else proposed, gpuCount=1, defaultConcurrency=1)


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


@pytest.mark.parametrize("message", ["secret-file.png 프로젝트를 확인해 주십시오.",
                                     "secret-file.png 사진으로 새 프로젝트를 만들어 주십시오."])
def test_recorded_provider_run(session, message):
    app, c = session
    turns = []
    read_only = intent.classify(message) == intent.READ_ONLY

    def respond(request):
        payload = json.loads(request.content)
        ctx = json.loads(payload["input"])
        assert payload["store"] is False and payload["parallel_tool_calls"] is False
        specs = {t["name"]: t for t in payload["tools"]}
        assert "approval" not in specs and "settings" not in specs
        if read_only:
            # A question is offered no tool that writes (security review RV-8).
            assert "import_photos" not in specs and "create_project" not in specs
            assert "list_projects" in specs
        else:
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
        BASE + "/runs", json={"message": message}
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
    unseen = peer.post(
        f"{BASE}/runs/{rid}/approval",
        json={"requestId": prompt["requestId"], "approve": True},
    )
    assert unseen.status_code == 409 and "승인 내용" in unseen.text
    assert wait(peer, rid, "approval")["events"][-1] == prompt
    response = peer.post(
        f"{BASE}/runs/{rid}/approval",
        json={"requestId": prompt["requestId"], "approve": True},
    )
    assert response.is_success and response.json().get("removal") is None
    events = wait(peer, rid, "failed")["events"]
    assert events[-1]["status"] == 401
    assert events[-1]["reason"] == "assistant_removal_session_expired"
    assert events[-1]["tool"] == "delete_project"
    assert not any((e.get("operationId") or "").startswith("delete_project_") for e in events)
    assert peer.get("/api/v2/projects/" + pid).is_success


@pytest.fixture
def attachment_session(session):
    app, client = session
    users = app.state.accounts.users()
    person = next(user for user in users if not user["administrator"])
    admin = TestClient(app, base_url=ORIGIN)
    admin.headers.update(login(admin, next(user["username"] for user in users if user["administrator"])))
    pid = admin.post("/api/v2/projects", json={"name": "첨부 권한 확인"}).json()["id"]
    client.headers.update(login(client, person["username"]))

    def assign(role):
        assigned = admin.put(
            f"/api/v2/projects/{pid}/access/assignment",
            json={"userId": person["id"], "role": role},
        )
        assert assigned.is_success, assigned.text

    def stage(purpose="import_photos", *, scoped=True):
        field = "file" if purpose in ("predict", "crop") else "files"
        return client.post(
            BASE + "/uploads",
            params={"purpose": purpose, **({"project": pid} if scoped else {})},
            files={field: ("검사.png", png(), "image/png")},
        )

    return app, client, pid, assign, stage


@pytest.mark.parametrize("role", ["viewer", "inspector", "labeller", "manager"])
def test_upload_follows_project_action_before_storage(attachment_session, role, monkeypatch):
    app, _, _, assign, stage = attachment_session
    assign(role)
    charges = []
    monkeypatch.setattr("backend.assistant.api.charge", lambda *args, **kw: charges.append(1))
    allowed = 0
    for purpose in ("import_photos", "import_labels", "inspect_uploaded", "predict", "crop"):
        permitted = role == "manager" or (role == "labeller" and purpose in ("import_photos", "import_labels"))
        response = stage(purpose)
        assert response.status_code == (200 if permitted else 403), (purpose, response.text)
        allowed += int(permitted)
    assert stage(scoped=False).status_code == (200 if role == "manager" else 403)
    allowed += int(role == "manager")
    assert len(charges) == allowed
    with app.state.assistant.db() as db:
        assert db.execute("SELECT COUNT(*) FROM uploads").fetchone()[0] == allowed


@pytest.mark.parametrize("role", ["viewer", "inspector", "labeller", "changed"])
def test_decline_unscoped_file_request(attachment_session, role, monkeypatch):
    app, client, _, assign, _ = attachment_session
    assign("manager" if role == "changed" else role)
    offered = []

    async def ask(self, context, tools, limit):
        offered.extend(tool["name"] for tool in tools)
        if role == "changed":
            assign("viewer")
        return ("request_files", {"purpose": "predict"}), 1

    monkeypatch.setattr(FakeProvider, "turn", ask)
    rid = start(app, client, None)
    view = wait(client, rid, "failed", "files")
    assert view["state"] == "failed"
    assert not any(event["type"] == "files" for event in view["events"])
    assert view["events"][-1]["status"] == 403
    assert view["events"][-1]["reason"] == "project_creation_not_allowed"
    assert "새 검사를 만들 수 없습니다" in view["events"][-1]["text"]
    assert "list_projects" in offered
    for tool in ("request_files", "create_project", "import_photos"):
        assert (tool in offered) == (role == "changed")
    with app.state.assistant.db() as db:
        assert db.execute("SELECT COUNT(*) FROM uploads").fetchone()[0] == 0


@pytest.mark.parametrize("when", ["start", "pending"])
def test_recheck_permission_before_binding_handles(attachment_session, when):
    app, client, pid, assign, stage = attachment_session
    assign("manager")
    handles = [stage(scoped=scoped).json()["handle"] for scoped in (True, False)]

    def scenario(ctx):
        return ("final", {"text": "접수했습니다."}) if ctx["handles"] else ("request_files", {"purpose": "import_photos"})

    if when == "pending":
        rid = start(app, client, scenario, project=pid)
        req = wait(client, rid, "files")["events"][-1]["requestId"]
        endpoint = f"{BASE}/runs/{rid}/files"
        body = dict(requestId=req, handles=handles)
    else:
        app.state.assistant.provider = FakeProvider(scenario)
        endpoint = BASE + "/runs"
        body = dict(message="사진을 확인해 주십시오.", project=pid, handles=handles)
    assign("viewer")
    assert client.post(endpoint, json=body).status_code == 403
    with app.state.assistant.db() as db:
        assert db.execute("SELECT COUNT(*) FROM uploads WHERE run_id IS NOT NULL").fetchone()[0] == 0
    assign("labeller")
    response = client.post(endpoint, json=body)
    assert response.is_success, response.text
    wait(client, response.json()["id"] if when == "start" else rid, "done")


def test_preexisting_upload_database_gains_nullable_photo_count_once(session, tmp_path):
    import sqlite3

    from backend.assistant.runtime import Runtime

    folder = tmp_path / "prior"
    folder.mkdir()
    with sqlite3.connect(folder / "assistant.sqlite") as db:
        db.execute("""CREATE TABLE uploads(id PRIMARY KEY, actor, project, purpose, mime, expires,
                       content BLOB, run_id TEXT, session_hash TEXT)""")
        db.execute("INSERT INTO uploads(id,purpose) VALUES('old','inspect_uploaded')")
    for _ in range(2):
        runtime = Runtime(session[0].state.core, folder)
        with runtime.db() as db:
            # Unknown counts on old attachments cannot be mistaken for an empty or confirmed inspection.
            assert db.execute("SELECT id,purpose,file_count FROM uploads").fetchall() == [("old", "inspect_uploaded", None)]


@pytest.mark.parametrize("change", ["expired", "count_changed", "wrong_purpose", "missing_model"])
def test_inspection_approval_follows_staged_files(session, change):
    app, client = session
    project = client.post("/api/v2/projects", json={"name": "첨부 확인"}).json()["id"]
    params = {"project": project, "purpose": "inspect_uploaded"}
    files = [("files", (name, png(), "image/png")) for name in ("앞.png", "뒤.png")]
    # An extra upload under a different key must not inflate or hide the inspection count.
    mixed = client.post(BASE + "/uploads", params=params, files=[*files, ("file", ("여분.png", png()))])
    assert mixed.status_code == 422
    if change == "wrong_purpose":
        params["purpose"] = "import_photos"
    response = client.post(BASE + "/uploads", params=params, files=files)
    assert response.status_code == 200
    handle = response.json()["handle"]

    model = "job_abc123"
    if change in {"expired", "count_changed"}:
        from backend.tests.test_api_v2 import imported, train

        imported(client, project)
        model = train(client, project)["modelId"]

    def propose(ctx):
        return "inspect_uploaded", dict(project_id=project, model_id=model, handle=handle)

    rid = start(app, client, propose, project=project, handles=[handle])
    view = wait(client, rid, "approval", "failed")
    if change == "missing_model":
        assert view["state"] == "failed"
        assert view["events"][-1]["reason"] == "inspection_model_missing"
        assert all(row["type"] != "approval" for row in view["events"])
    elif change == "wrong_purpose":
        assert view["state"] == "failed" and view["events"][-1]["status"] == 403
        assert all(row["type"] != "approval" for row in view["events"])
    else:
        event = view["events"][-1]
        assert event["tool"] == "inspect_uploaded"
        assert event["target"]["inspectionPhotoCount"] == 2
        assert event["target"]["trial"] is True
        assert event["projectPhotoCount"] == 16
        assert ".png" not in json.dumps(event)
        with app.state.assistant.db() as db:
            if change == "expired":
                db.execute("UPDATE uploads SET expires=0 WHERE id=?", (handle,))
            else:
                db.execute("UPDATE uploads SET file_count=1 WHERE id=?", (handle,))
            db.commit()
        client.post(f"{BASE}/runs/{rid}/approval", json=dict(requestId=event["requestId"], approve=True)).raise_for_status()
        stopped = wait(client, rid, "failed")["events"]
        assert stopped[-1]["status"] == (409 if change == "expired" else 412)
        if change == "expired":
            assert stopped[-1]["reason"] == "inspection_files_missing"
        assert all(not e.get("operationId", "").startswith("inspect_uploaded_") for e in stopped)
    assert client.get(f"/api/v2/projects/{project}/inspections").json()["items"] == []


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


def test_provider_count_cannot_reduce_the_budget_or_be_a_boolean():
    import asyncio

    def response(request):
        return httpx.Response(200, json=dict(
            status="completed",
            output=[dict(type="message", content=[dict(text="확인했습니다.")])],
            usage=dict(total_tokens=quantity),
        ))

    provider = OpenAIProvider("unused", "gpt-4.1-mini", httpx.MockTransport(response))
    for quantity in (-1, True, False, 0.5):
        with pytest.raises(ValueError):
            asyncio.run(provider.probe())
        with pytest.raises(ValueError):
            asyncio.run(provider.turn({"message": "집계 확인"}, [], 1000))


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
