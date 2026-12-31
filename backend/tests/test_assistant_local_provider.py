"""On-premises OpenAI-compatible provider: address limits, key storage, tool-calling detection, runs.

Every model server here is the loopback stub in openai_compatible_stub.py or an httpx.MockTransport;
nothing leaves the machine.
"""

import asyncio
import json
import shutil
import socket
import subprocess
import threading

import httpx
import pytest

from backend.assistant import local_provider as lp
from backend.assistant.local_provider import LocalProvider, LocalProviderError
from backend.assistant.provider import OpenAIProvider
from backend.tests.openai_compatible_stub import serve
from backend.tests.test_api_v2 import folder_drop
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]

KEY = "site-model-key-0001"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def stub(tmp_path):
    log = tmp_path / "stub.jsonl"
    # Let the listener choose the port and own it until teardown. A probe would release it.
    server = serve(0, KEY, str(log))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def rows():
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", rows
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.fixture
def no_external(monkeypatch):
    """Fail the test if the external provider or a personal subscription is used."""
    monkeypatch.setenv("MODU_ASSISTANT_OPENAI_API_KEY", "external-key-must-not-be-used")

    async def refuse(*args, **kwargs):
        raise AssertionError("external provider used")

    monkeypatch.setattr(OpenAIProvider, "turn", refuse)
    monkeypatch.setattr(OpenAIProvider, "probe", refuse)


def configure(client, url, model="stub-tools", **extra):
    body = dict(provider="local", local_url=url, local_model=model, local_key=KEY, **extra)
    return client.put(BASE + "/settings", json=body)


def run(app, client, message="프로젝트 목록을 확인해 주십시오.", **kw):
    app.state.assistant.provider = None
    r = client.post(BASE + "/runs", json=dict(message=message, **kw))
    assert r.status_code == 202, r.text
    return r.json()["id"]


@pytest.mark.parametrize("url, stored", [
    ("http://127.0.0.1:8000/v1/", "http://127.0.0.1:8000/v1"),
    ("https://llm.site.internal/v1", "https://llm.site.internal/v1"),
    ("http://[::1]:11434/v1", "http://[::1]:11434/v1"),
    ("HTTP://127.0.0.1", "http://127.0.0.1"),
])
def test_base_address_is_normalized(url, stored):
    assert lp.normalize_url(url) == stored


@pytest.mark.parametrize("url", [
    "ftp://127.0.0.1/v1", "http://user:pw@127.0.0.1/v1", "http://127.0.0.1/v1?x=1", "http://127.0.0.1/v1#a",
    "http://127.0.0.1/../v1", "http:///v1", "http://127.0.0.1:99999/v1", "http://127.0.0.1 /v1", "127.0.0.1:8000",
    "http://127.0.0.1\\v1",
])
def test_malformed_addresses_are_refused(url):
    with pytest.raises(LocalProviderError) as caught:
        lp.normalize_url(url)
    assert caught.value.code == "assistant_local_url"


def test_networks_default_and_administrator_override(monkeypatch):
    monkeypatch.delenv(lp.NETWORKS_ENV, raising=False)
    assert lp.allowed("10.1.2.3") and lp.allowed("192.168.0.9") and lp.allowed("127.0.0.1") and lp.allowed("::1")
    assert lp.allowed("::ffff:10.0.0.1")
    # Link-local (cloud metadata) and public addresses are outside the default site networks.
    assert not lp.allowed("169.254.169.254") and not lp.allowed("203.0.113.10") and not lp.allowed("2001:db8::1")
    monkeypatch.setenv(lp.NETWORKS_ENV, "10.20.0.0/16, 198.51.100.7/32")
    assert lp.allowed("10.20.3.4") and lp.allowed("198.51.100.7")
    assert not lp.allowed("10.21.0.1") and not lp.allowed("127.0.0.1")
    monkeypatch.setenv(lp.NETWORKS_ENV, "not-a-network")
    with pytest.raises(LocalProviderError) as caught:
        lp.allowed("10.0.0.1")
    assert caught.value.code == "assistant_local_networks"


def fake_dns(monkeypatch, answers):
    async def getaddrinfo(self, host, port, **kw):
        if host not in answers:
            raise socket.gaierror("unknown")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in answers[host]]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", getaddrinfo)


def test_every_resolved_address_must_be_inside_the_site(monkeypatch):
    fake_dns(monkeypatch, {"llm.site.internal": ["10.0.0.5"], "mixed.site.internal": ["10.0.0.5", "203.0.113.10"]})
    assert asyncio.run(lp.resolve("llm.site.internal", 443)) == "10.0.0.5"
    for host, code in (("mixed.site.internal", "assistant_local_address"), ("gone.site.internal", "assistant_local_unresolved")):
        with pytest.raises(LocalProviderError) as caught:
            asyncio.run(lp.resolve(host, 443))
        assert caught.value.code == code


def test_connection_is_pinned_to_the_checked_address(monkeypatch):
    fake_dns(monkeypatch, {"llm.site.internal": ["10.0.0.5"]})
    seen = []

    def record(request):
        seen.append(request)
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content="OK"))], usage=dict(total_tokens=3)))

    provider = LocalProvider("https://llm.site.internal:8443/v1", "m", "k", transport=httpx.MockTransport(record))
    ((name, args), usage) = asyncio.run(provider.turn({"message": "x"}, [], 4000))
    assert (name, args, usage) == ("final", {"text": "OK"}, 3)
    request, = seen
    assert str(request.url) == "https://10.0.0.5:8443/v1/chat/completions"
    assert request.headers["host"] == "llm.site.internal:8443"
    assert request.extensions["sni_hostname"] == "llm.site.internal"
    assert request.headers["authorization"] == "Bearer k"
    # The name later resolving outside the site stops the next request before it is sent.
    fake_dns(monkeypatch, {"llm.site.internal": ["203.0.113.10"]})
    with pytest.raises(LocalProviderError) as caught:
        asyncio.run(provider.turn({"message": "x"}, [], 4000))
    assert caught.value.code == "assistant_local_address" and len(seen) == 1


@pytest.mark.parametrize("response, code", [
    (httpx.Response(307, headers={"Location": "http://127.0.0.2/v1/chat/completions"}), "assistant_local_redirect"),
    (httpx.Response(401, json={"error": {"message": "bad key"}}), "assistant_local_auth"),
    (httpx.Response(404, json={"error": {"message": "The model `m` does not exist."}}), "assistant_local_model"),
    (httpx.Response(404, text="Not Found"), "assistant_local_not_found"),
    (httpx.Response(503, text="busy"), "assistant_local_status"),
    (httpx.Response(200, text="<html>proxy login</html>"), "assistant_local_format"),
    (httpx.Response(200, json={"choices": [{"message": {"content": '{"name": "list_projects", "arguments": {}}'}}]}),
     "assistant_local_tool_format"),
    (httpx.Response(200, json={"choices": [{"message": {"tool_calls": [
        {"type": "function", "function": {"name": "list_projects", "arguments": "{not json"}}]}}]}),
     "assistant_local_tool_format"),
])
def test_server_answers_map_to_codes(response, code):
    tool = dict(type="function", name="list_projects", description="", parameters={"type": "object"})
    provider = LocalProvider("http://127.0.0.1:9/v1", "m", tools=True,
                             transport=httpx.MockTransport(lambda request: response))
    with pytest.raises(LocalProviderError) as caught:
        asyncio.run(provider.turn({"message": "x"}, [tool], 4000))
    assert caught.value.code == code


def test_tool_refusal_falls_back_to_text_answers_for_the_run():
    sent = []

    def respond(request):
        body = json.loads(request.content)
        sent.append(body)
        if body.get("tools"):
            return httpx.Response(400, json={"error": {"message": "this model does not support tools"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "<think>x</think>화면에서 확인하십시오."}}]})

    tool = dict(type="function", name="list_projects", description="", parameters={"type": "object"})
    provider = LocalProvider("http://127.0.0.1:9/v1", "m", transport=httpx.MockTransport(respond))
    ((name, args), usage) = asyncio.run(provider.turn({"message": "x"}, [tool], 100000))
    assert name == "final" and args == {"text": "화면에서 확인하십시오.", "toolless": True} and usage > 0
    assert [bool(b.get("tools")) for b in sent] == [True, False]
    assert "도구를 사용할 수 없습니다" in sent[1]["messages"][0]["content"]
    # A context-length 400 is a real error, not a missing tool parser.
    provider = LocalProvider("http://127.0.0.1:9/v1", "m", transport=httpx.MockTransport(
        lambda r: httpx.Response(400, json={"error": {"message": "maximum context length is 8192"}})))
    with pytest.raises(LocalProviderError):
        asyncio.run(provider.turn({"message": "x"}, [tool], 100000))


def test_settings_refuse_addresses_outside_the_site_without_contacting_them(session, monkeypatch):
    app, c = session
    fake_dns(monkeypatch, {"llm.site.internal": ["10.0.0.5"], "cloud.example.invalid": ["203.0.113.10"]})
    for url, code in (
        ("http://203.0.113.10:8000/v1", "assistant_local_address"),
        ("http://cloud.example.invalid/v1", "assistant_local_address"),
        ("http://169.254.169.254/v1", "assistant_local_address"),
        ("http://nowhere.site.internal/v1", "assistant_local_unresolved"),
        ("ftp://10.0.0.5/v1", "assistant_local_url"),
    ):
        r = configure(c, url)
        assert r.status_code == 422 and r.json()["code"] == code, (url, r.text)
    assert c.get(BASE + "/settings").json()["provider"] == "openai"
    r = configure(c, "http://llm.site.internal:8000/v1/", local_ca="not a certificate")
    assert r.status_code == 422 and r.json()["code"] == "assistant_local_ca"
    assert configure(c, "http://llm.site.internal:8000/v1/").status_code == 200
    view = c.get(BASE + "/settings").json()
    assert view["local_url"] == "http://llm.site.internal:8000/v1" and view["local_key_set"] is True
    assert KEY not in json.dumps(view) and "10.0.0.0/8" in view["local_networks"]
    with app.state.assistant.db() as db:
        assert db.execute("SELECT secret FROM local_secret").fetchone() == (KEY,)
    # Missing address or model while choosing the on-premises provider
    r = c.put(BASE + "/settings", json=dict(provider="local", local_model="stub-tools"))
    assert r.status_code == 422
    c.headers.update(login(c, "member"))
    assert configure(c, "http://llm.site.internal:8000/v1").status_code == 403
    assert c.delete(BASE + "/settings/key?provider=local").status_code == 403


def test_local_token_estimate_remains_visible_after_a_reported_turn(session, stub, no_external):
    app, client = session
    assert configure(client, stub[0]).is_success
    rid = run(app, client, message="[토큰 추정] 프로젝트 목록을 확인하십시오.")
    events = wait(client, rid, "done")["events"]
    estimated = next(event for event in events if event["type"] == "call")
    assert estimated["usage"] > 0
    assert events[-1]["usage"] == estimated["usage"] + 41
    assert events[-1]["usageSource"] == estimated["usageSource"] == "estimated"
    summary = client.get(BASE + "/usage").json()
    for scope in ("items", "byUser", "byProject"):
        row, = summary[scope]
        assert row["runs"] == row["estimatedRuns"] == 1
        assert row["tokens"] == events[-1]["usage"] and not row.get("missingRuns")


def test_local_count_requires_an_integer_and_keeps_the_budget(session, stub, no_external, monkeypatch):
    from backend.tests import openai_compatible_stub

    app, client = session
    assert configure(client, stub[0]).is_success
    answer = openai_compatible_stub.answer
    count = True

    def malformed(body):
        status, data = answer(body)
        data["usage"] = {"total_tokens": count}
        return status, data

    monkeypatch.setattr(openai_compatible_stub, "answer", malformed)
    for count in (True, False, None, -5, "3", 0.25):
        result = client.post(BASE + "/settings/test").json()
        assert result["tokens"] > 2 and result["tokensEstimated"] is True
    count = False
    rid = run(app, client)
    final = wait(client, rid, "done")["events"][-1]
    assert final["usage"] > 2 and final["usageSource"] == "estimated"
    # One estimate leaves too little for another step. No later turn can run for free.
    assert configure(client, stub[0], tokens=final["usage"] // 2 + 500).is_success
    rid = run(app, client)
    assert wait(client, rid, "budget", "done")["state"] == "budget"
    count = 0
    assert configure(client, stub[0]).is_success
    result = client.post(BASE + "/settings/test").json()
    assert result["tokens"] == 0 and not result.get("tokensEstimated")
    rid = run(app, client)
    final = wait(client, rid, "done")["events"][-1]
    assert final["usage"] == 0 and final["usageSource"] == "reported"


def test_old_usage_zero_is_unverified_and_positive_counts_stay_in_the_total(session, stub, no_external):
    app, client = session
    assert configure(client, stub[0]).is_success
    rt = app.state.assistant
    earlier = []
    for count in (0, 19):
        rid = run(app, client)
        wait(client, rid, "done")
        with rt.db() as db:
            db.execute("UPDATE events SET event=json_set(json_remove(event,'$.usageSource'),'$.usage',?) "
                       "WHERE run_id=?", (count, rid))
            db.commit()
        earlier.append(rid)
    summary = client.get(BASE + "/usage").json()
    for scope in ("items", "byUser", "byProject"):
        row, = summary[scope]
        assert (row["runs"], row["tokens"], row["missingRuns"], row["legacyRuns"]) == (2, 19, 1, 1)
    with rt.db() as db:
        for rid, count in zip(earlier, (0, 19)):
            before = db.execute("SELECT event FROM events WHERE run_id=? ORDER BY seq", (rid,)).fetchall()
            final = client.get(BASE + f"/runs/{rid}/events").json()["events"][-1]
            assert final["usage"] == (count or None)
            assert final["usageSource"] == ("legacy" if count else "missing")
            assert db.execute("SELECT event FROM events WHERE run_id=? ORDER BY seq", (rid,)).fetchall() == before


def test_probe_rejects_an_unreadable_first_answer_without_reporting_tool_support(session, stub, no_external, monkeypatch):
    from backend.tests import openai_compatible_stub as model_server

    _, client = session
    url, rows = stub
    assert configure(client, url).is_success
    answer = model_server.answer

    def reply(body):
        if body.get("tools"):
            return answer(body)
        return 200, model_server.completion(body["model"], message)

    monkeypatch.setattr(model_server, "answer", reply)
    for i, message in enumerate([
        {}, {"content": "<think>검토</think>  "}, {"content": "\u200b"}, {"content": "\x00OK"},
        {"content": "<think>답변이 끝나지 않았습니다."},
        {"content": "\u200b" * 200 + "OK"}, {"content": "A" * 200 + "\x00"},
    ], start=1):
        result = client.post(BASE + "/settings/test")
        assert result.status_code == 502 and result.json()["code"] == "assistant_local_format"
        assert client.get(BASE + "/status").json()["toolCalling"] is None
        assert len(rows()) == i


def test_only_a_valid_probe_call_enables_tools(session, stub, no_external, monkeypatch):
    from backend.tests import openai_compatible_stub as model_server

    app, client = session
    url, rows = stub
    assert configure(client, url).is_success
    answer = model_server.answer

    def reply(body):
        if body.get("tools"):
            return 200, model_server.completion(body["model"], {"tool_calls": calls})
        return answer(body)

    def tool(arguments):
        return {"type": "function", "function": {"name": lp.PROBE_TOOL, "arguments": arguments}}

    monkeypatch.setattr(model_server, "answer", reply)
    valid = tool({"status": "ok"})
    for calls, expected in [
        ([valid], True), ([tool('{"status": "ok"}')], True),
        ([valid, valid], False), ([tool(None)], False), ([tool("{")], False),
        ([tool('{"status":"no"}')], False), ([tool("[]")], False), ([tool({})], False),
        ([tool({"status": "ok", "other": 1})], False), ([dict(valid, type="other")], False),
    ]:
        result = client.post(BASE + "/settings/test")
        assert result.json()["toolCalling"] is expected
        assert client.get(BASE + "/status").json()["toolCalling"] is expected
    before = len(rows())
    final = wait(client, run(app, client), "done")["events"][-1]
    assert final["toolless"] is True
    assert [row["tools"] for row in rows()[before:]] == [[]]


def test_model_list_preserves_the_configured_entry_and_distinguishes_unavailable_from_empty(stub, no_external):
    from backend.tests.openai_compatible_stub import answer

    def reply(request):
        if request.method == "GET":
            return httpx.Response(200, json=listing)
        status, data = answer(json.loads(request.content))
        return httpx.Response(status, json=data)

    model = "stub-tools"
    provider = LocalProvider(stub[0], model, transport=httpx.MockTransport(reply))
    names = [f"model-{n:02d}" for n in range(60)]
    for listing, expected in [
        ({"data": []}, []), ({}, None), ({"data": None}, None),
        ({"data": "missing"}, None), ({"data": [{"id": "bad model"}, 1]}, None),
    ]:
        result = asyncio.run(provider.probe())
        assert result["models"] == expected and result.get("modelsTotal") is None
    for requested in (True, False):
        listing = {"data": [{"id": name} for name in names + names + ([model] if requested else [])]}
        result = asyncio.run(provider.probe())
        assert len(result["models"]) == len(set(result["models"])) == 50
        assert (model in result["models"]) is requested
        assert result["modelsTotal"] == len(names) + int(requested)


def test_external_probe_rejects_empty_messages_and_unreadable_answers():
    def reply(request):
        return httpx.Response(200, json=dict(status="completed", output=output, usage=dict(total_tokens=12)))

    provider = OpenAIProvider("unused", "m", httpx.MockTransport(reply))
    for output in (None, [None], [{"content": None}], *[
        [{"content": [{"text": value}]}] for value in ("", "   ", "\u200b", "OK\x00", 12, None)
    ]):
        with pytest.raises(ValueError):
            asyncio.run(provider.probe())


def test_local_provider_end_to_end_keeps_data_on_site(session, stub, no_external):
    app, c = session
    url, rows = stub
    assert configure(c, url + "/").status_code == 200
    status = c.get(BASE + "/status").json()
    assert status == {"configured": True, "provider": "local", "model": "stub-tools", "toolCalling": None}
    test = c.post(BASE + "/settings/test")
    assert test.status_code == 200, test.text
    assert test.json() | {"tokens": 0} == dict(provider="local", model="stub-tools", answer="OK", tokens=0,
                                                toolCalling=True, models=["stub-notools", "stub-texttool", "stub-tools"])
    assert c.get(BASE + "/status").json()["toolCalling"] is True
    # A personal subscription cannot be connected while the on-premises model is in use.
    assert c.post(BASE + "/subscription/login").status_code == 409

    files, data = folder_drop()
    project = c.post("/api/v2/projects", json={"name": "사내 검사"}).json()["id"]
    imported = c.post(f"/api/v2/projects/{project}/imports", files=files, data=data)
    assert imported.status_code in (200, 202), imported.text
    rid = run(app, c, project=project)
    view = wait(c, rid, "done")
    final = view["events"][-1]
    assert final["type"] == "final" and final["text"] == "사내 모델이 프로젝트 1개를 확인했습니다."
    assert "toolless" not in final
    chats = [row for row in rows() if row["path"] == "/v1/chat/completions"]
    assert len(chats) >= 4 and all(row["authorized"] for row in rows())
    assert {row["host"] for row in rows()} == {url.split("/")[2]}
    assert not any(row["imageData"] for row in rows())
    assert "list_projects" in chats[-2]["tools"]


@pytest.mark.parametrize(
    "model, marker",
    [("stub-notools", "[근거 없는 완료]"), ("stub-tools", "[실행 없는 변경]")],
    ids=["text-only", "without-execution"],
)
def test_run_never_reports_a_write_without_an_operation(session, stub, no_external, model, marker):
    app, client = session
    assert configure(client, stub[0], model).status_code == 200
    assert client.post(BASE + "/settings/test").json()["toolCalling"] == (model == "stub-tools")
    rid = run(app, client, message=marker + " 요청을 처리하십시오.")
    view = wait(client, rid, "done")
    events = view["events"]
    assert not any(e["type"] in {"call", "result", "approval"} for e in events)
    final = events[-1]
    assert final["type"] == "final" and final["usage"] == 12
    assert "요청한 작업은 실행하지 않았습니다." in final["text"]
    assert "삭제했습니다" not in final["text"] and "허용했습니다" not in final["text"]
    assert bool(final.get("toolless")) == (model == "stub-notools")


@pytest.mark.parametrize(
    "marker", ["[형식 없는 질문]", "[빈 질문]", "[잘못된 마무리]"],
    ids=["object-question", "blank-question", "unoffered-final-tool"],
)
def test_invalid_provider_text_does_not_leave_a_run_waiting(session, stub, no_external, marker):
    app, client = session
    assert configure(client, stub[0]).status_code == 200
    rid = run(app, client, message=marker)
    view = wait(client, rid, "question", "done", "failed")
    assert view["state"] == "failed"
    assert view["events"][-1]["reason"] in {"assistant_reply_format", "assistant_local_tool_format"}
    assert not any(e["type"] in {"question", "approval", "call", "final"} for e in view["events"])
    assert all(isinstance(e["text"], str) for e in view["events"])


def test_unconfirmed_claim_in_question_never_waits(session, stub, no_external):
    app, client = session
    assert configure(client, stub[0]).status_code == 200
    rid = run(app, client, message="[실행 없는 질문]")
    view = wait(client, rid, "failed", "done", "question")
    assert view["state"] == "failed"
    assert view["events"][-1]["reason"] == "assistant_unconfirmed_action"
    assert not any(event["type"] in {"call", "question", "approval"} for event in view["events"])
    assert all("허용했습니다." not in event["text"] for event in view["events"])


def test_history_of_malformed_questions_is_readable_without_overwriting_events(session, stub, no_external):
    app, client = session
    assert configure(client, stub[0]).status_code == 200
    rid = run(app, client)
    view = wait(client, rid, "done")
    assert view["events"][-1]["replyKind"] == "read_only"
    cursor = view["cursor"]
    bad = {"type": "question", "text": {"older": 1}, "requestId": "old"}
    prose = {"type": "final", "text": "사진을 삭제했습니다.", "toolless": True}
    with app.state.assistant.db() as db:
        db.executemany(
            "INSERT INTO events VALUES(?,?,?)",
            [(rid, cursor + i, json.dumps(event)) for i, event in enumerate([bad, prose], 1)],
        )
        db.commit()
    page = client.get(f"{BASE}/runs/{rid}/events", params={"after": cursor}).json()
    assert page["cursor"] == cursor + 2 and page["state"] == "done"
    question, final = page["events"]
    assert question["requestId"] == "old" and question["reason"] == "assistant_reply_format"
    assert "이전 기록" in question["text"] and "삭제했습니다" not in final["text"]
    assert final["replyKind"] == "unconfirmed"
    with app.state.assistant.db() as db:
        saved = db.execute("SELECT event FROM events WHERE run_id=? AND seq>? ORDER BY seq", (rid, cursor))
        assert [json.loads(row[0]) for row in saved] == [bad, prose]


def test_untested_model_without_tool_calling_degrades_with_a_notice(session, stub, no_external):
    app, c = session
    url, rows = stub
    assert configure(c, url, model="stub-notools").status_code == 200
    rid = run(app, c)
    final = wait(c, rid, "done")["events"][-1]
    assert final["toolless"] is True and "시작 화면" in final["text"]
    assert [bool(r["tools"]) for r in rows()] == [True, False]
    # After the connection test records the result, runs no longer offer tools at all.
    test = c.post(BASE + "/settings/test").json()
    assert test["toolCalling"] is False and test["answer"] == "OK"
    assert c.get(BASE + "/status").json()["toolCalling"] is False
    before = len(rows())
    wait(c, run(app, c), "done")
    assert [bool(r["tools"]) for r in rows()[before:]] == [False]
    # Changing the model forgets the tested result.
    assert configure(c, url, model="stub-tools").status_code == 200
    assert c.get(BASE + "/settings").json()["local_tools"] is None


def test_textual_tool_call_and_unreachable_server_end_with_clear_codes(session, stub, no_external):
    app, c = session
    url, _ = stub
    assert configure(c, url, model="stub-texttool").status_code == 200
    view = wait(c, run(app, c), "failed")
    assert view["events"][-1]["reason"] == "assistant_local_tool_format"
    assert configure(c, url, model="no-such-model").status_code == 200
    r = c.post(BASE + "/settings/test")
    assert r.status_code == 502 and r.json()["code"] == "assistant_local_model"
    assert configure(c, f"http://127.0.0.1:{free_port()}/v1").status_code == 200
    r = c.post(BASE + "/settings/test")
    assert r.status_code == 502 and r.json()["code"] == "assistant_local_unreachable"
    view = wait(c, run(app, c), "failed")
    assert view["events"][-1]["reason"] == "assistant_local_unreachable"
    assert view["events"][-1]["text"] == lp.MESSAGES["assistant_local_unreachable"]


def test_wrong_key_and_key_removal(session, stub, no_external):
    app, c = session
    url, rows = stub
    assert c.put(BASE + "/settings", json=dict(provider="local", local_url=url, local_model="stub-tools",
                                               local_key="wrong")).status_code == 200
    r = c.post(BASE + "/settings/test")
    assert r.status_code == 502 and r.json()["code"] == "assistant_local_auth"
    assert c.delete(BASE + "/settings/key?provider=local").json() == {"configured": True}
    assert c.get(BASE + "/settings").json()["local_key_set"] is False
    assert c.post(BASE + "/settings/test").json()["code"] == "assistant_local_auth"
    assert rows()[-1]["authorized"] is False


def test_switching_back_to_the_external_provider(session, stub):
    app, c = session
    url, _ = stub
    assert configure(c, url).status_code == 200
    body = dict(provider="openai", model="gpt-4.1-mini", local_url=url, local_model="stub-tools")
    assert c.put(BASE + "/settings", json=body).status_code == 200
    assert c.get(BASE + "/status").json()["provider"] is None
    r = c.post(BASE + "/runs", json={"message": "안녕하십니까"})
    assert r.status_code == 503


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is needed to make a test certificate")
def test_https_with_the_site_certificate_authority(session, tmp_path, no_external):
    app, c = session
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=site-llm",
                    "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    server = serve(0, KEY, None, str(cert), str(key))
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"https://127.0.0.1:{port}/v1"
        assert configure(c, url).status_code == 200
        assert c.post(BASE + "/settings/test").json()["code"] == "assistant_local_tls"
        assert configure(c, url, local_ca=cert.read_text()).status_code == 200
        r = c.post(BASE + "/settings/test")
        assert r.status_code == 200 and r.json()["toolCalling"] is True, r.text
        assert c.get(BASE + "/settings").json()["local_ca"].startswith("-----BEGIN CERTIFICATE-----")
        label = "PRIVATE KEY"
        mixed = cert.read_text() + f"-----BEGIN {label}-----\nno-credential-marker\n-----END {label}-----"
        refused = configure(c, url, local_ca=mixed)
        assert refused.status_code == 422 and refused.json()["code"] == "assistant_local_ca"
        assert c.get(BASE + "/settings").json()["local_ca"].strip() == cert.read_text().strip()
        # An accepted PEM must still fit the settings field when the administrator reopens the form.
        pem = cert.read_text().strip()
        padded = "#" + "x" * (lp.MAX_CA_BYTES - len(pem) - 2) + "\n" + pem
        assert len(padded) == lp.MAX_CA_BYTES
        assert configure(c, url, local_ca=padded).is_success
        before = c.get(BASE + "/settings").json()
        assert len(before["local_ca"]) == lp.MAX_CA_BYTES
        assert c.put(BASE + "/settings", json=dict(before, steps=18)).is_success
        assert c.post(BASE + "/settings/test").json()["toolCalling"] is True
        # A certificate authority makes no sense for plain http.
        r = configure(c, f"http://127.0.0.1:{port}/v1", local_ca=cert.read_text())
        assert r.status_code == 422 and r.json()["code"] == "assistant_local_url"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.parametrize("refused", [False, True], ids=["explanation-only", "after-rejection"])
@pytest.mark.parametrize("answer", ["call", "legacy", "markup"], ids=["function", "legacy", "text"])
def test_explanations_never_launch_unsolicited_tools(stub, refused, answer):
    sent = []
    call = {"name": "delete_project", "arguments": "{}"}

    def respond(request):
        body = json.loads(request.content)
        sent.append(body)
        if body.get("tools"):
            return httpx.Response(400, text="tools are not supported")
        message = {
            "call": {"tool_calls": [{"type": "function", "function": call}]},
            "legacy": {"function_call": call},
            "markup": {"content": json.dumps(call)},
        }[answer]
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": {"total_tokens": 17}})

    provider = LocalProvider(stub[0], "m", tools=None if refused else False,
                             transport=httpx.MockTransport(respond))
    tool = {"type": "function", "name": "delete_project", "parameters": {"type": "object"}}
    ((name, args), usage) = asyncio.run(provider.turn({"message": "프로젝트를 지우십시오."}, [tool], 10000))
    assert name == "final" and usage == 17 and args["toolless"] is True
    assert "실행하지 않았습니다" in args["text"] and "delete_project" not in args["text"]
    assert [bool(body.get("tools")) for body in sent] == ([True, False] if refused else [False])
    instructions = sent[-1]["messages"][0]["content"]
    assert "합니다체" in instructions and "도구를 사용할 수 없습니다" in instructions


@pytest.mark.parametrize("change", ["remove", "replace", "switch"])
def test_outdated_probe_does_not_mark_new_settings_as_tested(session, stub, monkeypatch, change):
    app, c = session
    url, _ = stub
    assert configure(c, url).status_code == 200

    async def late_probe(self):
        # Other administrators can save or remove the key during a long request.
        with app.state.assistant.db() as db:
            if change == "remove":
                db.execute("delete from local_secret")
            elif change == "replace":
                db.execute("update local_secret set secret=?", ("changed",))
            else:
                db.execute("update settings set config=json_set(config,'$.provider','openai')")
            db.commit()
        return dict(answer="OK", tokens=12, toolCalling=True, models=[])

    monkeypatch.setattr(LocalProvider, "probe", late_probe)
    assert c.post(BASE + "/settings/test").status_code == 409
    assert c.get(BASE + "/settings").json()["local_tools"] is None


def test_local_probe_deadline_includes_silent_server(monkeypatch):
    monkeypatch.setattr(lp, "PROBE_SECONDS", 1, raising=False)

    async def check():
        received = asyncio.Event()

        async def silent(reader, writer):
            try:
                await reader.readuntil(b"\r\n\r\n")
                received.set()
                await reader.read()
            finally:
                writer.close()

        async with await asyncio.start_server(silent, "localhost", 0, family=socket.AF_INET) as server:
            host, port = server.sockets[0].getsockname()
            provider = LocalProvider(f"http://{host}:{port}/v1", "m")
            with pytest.raises(LocalProviderError) as error:
                await asyncio.wait_for(provider.probe(), 3)
            assert received.is_set()
            assert error.value.code == "assistant_local_probe_timeout"
            assert "30초" in error.value.message

    asyncio.run(check())


def test_local_probe_one_deadline_for_chat_tools_and_listing(monkeypatch):
    monkeypatch.setattr(lp, "PROBE_SECONDS", 1, raising=False)
    paths = []

    async def reply(request):
        paths.append(request.url.path)
        await asyncio.sleep(0.8 if request.method == "GET" else 0.25)
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    provider = LocalProvider("http://localhost/v1", "m", transport=httpx.MockTransport(reply))
    with pytest.raises(LocalProviderError) as error:
        asyncio.run(provider.probe())
    assert error.value.code == "assistant_local_probe_timeout"
    assert paths == ["/v1/chat/completions", "/v1/chat/completions", "/v1/models"]
