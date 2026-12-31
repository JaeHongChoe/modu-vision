import asyncio
from contextlib import asynccontextmanager
import hashlib
import os
from pathlib import Path
import sys
import time
import tomllib

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.assistant.subscription import subscription_rpc
from backend.tests.test_team_assistant import wait, BASE
from backend.tests.test_team_server import ORIGIN, login

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def accounts(team, monkeypatch, tmp_path_factory):
    # Unix socket paths have a short OS limit, including the shard/worktree prefix.
    socket_dir = tmp_path_factory.mktemp("rpc")
    app, _ = team
    rt = app.state.assistant
    monkeypatch.setattr(rt.connections, "verify", lambda tools: True)

    @asynccontextmanager
    async def fake_launch(tools, home, cfg, *args, mcp_handler=None, **kwargs):
        env = {"CODEX_HOME": str(home)}
        server = None
        handlers = set()
        if mcp_handler:
            # As in the product launcher, a client can stop while waiting for a reply from the user.
            def serve(reader, writer):
                task = asyncio.create_task(mcp_handler(reader, writer))
                handlers.add(task)
                task.add_done_callback(handlers.discard)

            path = socket_dir / "mcp"
            server = await asyncio.start_unix_server(serve, path=path)
            env.update(
                TEST_SOCKET=str(path),
                TEST_TOKEN=tomllib.loads(cfg)["mcp_servers"]["modu"]["env"][
                    "MV_RUN_CAPABILITY"
                ],
            )
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            str(Path(__file__).parent / "fixtures/codex_subscription/fake_cli.py"),
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            yield child
        finally:
            if child.returncode is None:
                child.kill()
            await child.wait()
            if server:
                server.close()
                for task in list(handlers):
                    task.cancel()
                await asyncio.gather(*handlers, return_exceptions=True)
                await server.wait_closed()
                path.unlink(missing_ok=True)

    monkeypatch.setattr(subscription_rpc, "launch", fake_launch)
    with (
        TestClient(app, base_url=ORIGIN) as admin,
        # Independent cookies, one app lifespan and event loop for background runs.
        httpx.Client(transport=admin._transport, base_url=ORIGIN) as member,
    ):
        admin.headers.update(login(admin, "admin"))
        member.headers.update(login(member, "member"))
        yield admin, member, rt


CONN = BASE + "/subscription"


def connect(c):
    result = c.post(CONN + "/login")
    assert result.status_code == 200 and set(result.json()) == {
        "userCode",
        "verificationUrl",
    }
    for _ in range(80):
        state = c.get(CONN).json()
        if state["state"] == "connected":
            return state["account"]
        time.sleep(0.025)
    pytest.fail("Sign-in did not complete")


def test_subscription_usage_distinguishes_an_explicit_zero_from_no_count(accounts):
    admin, member, _ = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    for message, count in [("usage-missing", None), ("usage-zero", 0), ("who", 25)]:
        rid = admin.post(BASE + "/runs", json={"message": message}).json()["id"]
        events = wait(admin, rid, "done")["events"]
        assert events[-1]["usage"] == count
        assert events[-1]["usageSource"] == ("missing" if count is None else "reported")
        assert events[0]["usage"] is None
    summary = admin.get(BASE + "/usage").json()
    for scope in ("items", "byUser", "byProject"):
        row, = summary[scope]
        assert row["runs"] == 3 and row["tokens"] == 25
        assert row["missingRuns"] == 1 and not row.get("estimatedRuns")
        assert member.get(BASE + "/usage").json()[scope] == []


def test_per_user_accounts_and_runs(accounts):
    admin, member, rt = accounts
    assert not member.get(CONN).json()["enabled"]
    assert member.put(CONN + "/admin", json={"enabled": True}).status_code == 403
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    aid = admin.get("/api/session/me").json()["id"]
    mid = member.get("/api/session/me").json()["id"]
    emails = [connect(c) for c in (admin, member)]
    assert emails == [
        hashlib.sha256(i.encode()).hexdigest() + "@example.invalid" for i in (aid, mid)
    ]
    summary = admin.get(CONN + "/admin").json()
    assert set(summary["users"]) == {aid, mid} and "@" not in str(summary)
    assert member.delete(CONN + "/admin/" + aid).status_code == 403
    for c, email in zip((admin, member), emails):
        rid = c.post(BASE + "/runs", json={"message": "who", "actor": aid}).json()["id"]
        events = wait(c, rid, "done")["events"]
        assert events[-1]["text"] == email and events[-1]["usage"] == 25
        assert any(
            e.get("rateLimits", {}).get("primary", {}).get("usedPercent") == 5
            for e in events
        )
    assert admin.delete(CONN + "/admin/" + mid).is_success
    assert not member.get(CONN).json()["account"]
    assert admin.get(CONN).json()["account"] == emails[0]
    assert member.post(BASE + "/runs", json={"message": "who"}).status_code == 503
    assert admin.delete(CONN).is_success
    assert not (rt.connections.home(aid) / "auth.json").exists()


@pytest.mark.parametrize("message,reason", [
    ("question-long", "assistant_reply_format"),
    ("question-invalid", "assistant_reply_format"),
    ("question-arguments", "assistant_reply_format"),
    ("question-empty", "assistant_reply_format"),
    ("question-false", "assistant_unconfirmed_action"),
])
def test_subscription_stops_before_answering_an_incomplete_question(accounts, message, reason):
    admin, _, _ = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    rid = admin.post(BASE + "/runs", json={"message": message}).json()["id"]
    result = wait(admin, rid, "failed", "question", "done")
    assert result["state"] == "failed"
    events = result["events"]
    assert events[-1]["type"] == "error" and events[-1]["reason"] == reason
    assert not any(event["type"] in {"question", "answer", "final"} or event.get("operationId") for event in events)


def test_subscription_keeps_the_whole_question_at_the_character_limit(accounts):
    admin, _, _ = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    rid = admin.post(BASE + "/runs", json={"message": "question-limit"}).json()["id"]
    prompt = wait(admin, rid, "question")["events"][-1]
    assert prompt["text"] == "가" * 3999 + "🟡"
    assert admin.post(BASE + f"/runs/{rid}/answer", json={
        "requestId": prompt["requestId"], "answer": "조회만 하십시오.",
    }).is_success
    events = wait(admin, rid, "done")["events"]
    assert [e["type"] for e in events if e["type"] in {"question", "answer", "final"}] == [
        "question", "answer", "final",
    ]


def test_cancelling_a_subscription_question_never_runs_a_followup(accounts):
    admin, _, _ = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    rid = admin.post(BASE + "/runs", json={"message": "question-limit"}).json()["id"]
    wait(admin, rid, "question")
    assert admin.post(BASE + f"/runs/{rid}/cancel").is_success
    events = wait(admin, rid, "cancelled")["events"]
    assert not any(e["type"] == "answer" or e.get("operationId") for e in events)


def test_changed_disclosure_during_subscription_approval_can_be_refused(accounts):
    admin, _, _ = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    project = admin.post("/api/v2/projects", json={"name": "승인 대기"}).json()["id"]
    status = admin.get(BASE + "/status")
    header = "X-Modu-Assistant-Connection"
    assert status.json()["provider"] == "subscription"
    start = admin.post(BASE + "/runs", json={
        "message": "remove", "project": project, "expectedConnection": status.headers[header],
    })
    rid = start.json()["id"]
    path = BASE + f"/runs/{rid}/approval"
    approval = wait(admin, rid, "approval")["events"][-1]
    assert admin.put(BASE + "/settings", json={"allow_filenames": True}).is_success
    assert admin.get(BASE + "/status").headers[header] != status.headers[header]
    assert admin.post(path, json={"requestId": approval["requestId"], "approve": True}).status_code == 412
    assert admin.post(path, json={"requestId": approval["requestId"], "approve": False}).is_success
    events = wait(admin, rid, "failed")["events"]
    assert any(event["type"] == "decision" for event in events)
    assert events[-1]["reason"] == "assistant_destination_changed"
    assert admin.get("/api/v2/projects/" + project).is_success


@pytest.mark.parametrize("status,reason", [(409, "assistant_copy_incomplete"), (507, "disk_nearly_full"),
                                           (503, "assistant_records_preparing")])
def test_subscription_stops_before_a_second_call_or_success_after_a_product_error(accounts, monkeypatch, status, reason):
    from backend.assistant import operation_preview, records_preparing

    admin, _, rt = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    calls = []
    invoke = rt.invoke

    async def fail_once(run, name, args):
        if name == "list_projects":
            calls.append(name)
            if len(calls) == 1:
                if status == 503:
                    raise records_preparing.RecordsPreparing()
                raise HTTPException(status, operation_preview.INCOMPLETE if status == 409 else "공간 부족")
        return await invoke(run, name, args)

    monkeypatch.setattr(rt, "invoke", fail_once)
    # The local subscription fixture asks for two calls, then sends a final answer.
    rid = admin.post(BASE + "/runs", json={"message": "who"}).json()["id"]
    events = wait(admin, rid, "failed")["events"]
    assert calls == ["list_projects"]
    assert events[-1]["type"] == "error" and events[-1]["reason"] == reason and events[-1]["status"] == status
    if status == 409:
        assert events[-1]["tool"] == "list_projects"
    assert not any(event["type"] == "final" for event in events)


def test_qualification_and_process_limits(accounts, monkeypatch):
    admin, _, rt = accounts
    monkeypatch.setattr(rt.connections, "verify", lambda _: False)
    assert admin.put(CONN + "/admin", json={"enabled": True}).status_code == 503
    monkeypatch.setattr(rt.connections, "verify", lambda _: True)
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    assert admin.put(BASE + "/settings", json={"steps": 1}).is_success
    rid = admin.post(BASE + "/runs", json={"message": "step"}).json()["id"]
    events = wait(admin, rid, "budget")["events"]
    assert len([e for e in events if e["type"] == "call"]) == 1
    aid = admin.get("/api/session/me").json()["id"]
    pidpath = rt.connections.home(aid) / "child.pid"
    for cancel in (True, False):
        pidpath.unlink(missing_ok=True)
        admin.put(BASE + "/settings", json={"seconds": 10 if cancel else 1})
        rid = admin.post(BASE + "/runs", json={"message": "wait"}).json()["id"]
        for _ in range(100):
            if pidpath.exists():
                break
            time.sleep(0.01)
        pid = int(pidpath.read_text(encoding="ascii"))
        if cancel:
            assert admin.post(BASE + f"/runs/{rid}/cancel").is_success
        wait(admin, rid, "cancelled" if cancel else "budget")
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)


def test_subscription_ends_with_the_server_receipt_when_a_project_is_removed(accounts):
    admin, _, _ = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    project = admin.post("/api/v2/projects", json={"name": "삭제 승인 확인"}).json()["id"]
    rid = admin.post(BASE + "/runs", json={"message": "remove", "project": project}).json()["id"]
    approval = wait(admin, rid, "approval")["events"][-1]
    result = admin.post(BASE + f"/runs/{rid}/approval",
                        json={"requestId": approval["requestId"], "approve": True})
    assert result.json() == dict(accepted=True, removal=dict(project=project, complete=True, secondChecks=0, undecided=0, undeliveredCorrections=0, correctionIds=[], correctionMessage=""))
    events = wait(admin, rid, "done")["events"]
    assert events[-1]["type"] == "final" and events[-1]["text"] == (
        "프로젝트를 삭제했습니다. 미전송 정정 통보 0건입니다. 두 번째 확인 대기 0장입니다. 판정하지 않은 재검 0장입니다.")
    assert admin.get("/api/v2/projects/" + project).status_code == 404


def test_refusal_and_post_response_budget(accounts):
    admin, _, _ = accounts
    assert admin.put(CONN + "/admin", json={"enabled": True}).is_success
    connect(admin)
    project = admin.post("/api/v2/projects", json={"name": "approval fixture"}).json()[
        "id"
    ]
    rid = admin.post(
        BASE + "/runs", json={"message": "remove", "project": project}
    ).json()["id"]
    events = wait(admin, rid, "approval")["events"]
    approval = next(e for e in events if e["type"] == "approval")
    assert admin.post(
        BASE + f"/runs/{rid}/approval",
        json={"requestId": approval["requestId"], "approve": False},
    ).is_success
    events = wait(admin, rid, "done")["events"]
    assert any(e["type"] == "decision" for e in events)
    assert admin.get("/api/v2/projects/" + project).is_success
    admin.put(BASE + "/settings", json={"tokens": 10})
    rid = admin.post(BASE + "/runs", json={"message": "over"}).json()["id"]
    events = wait(admin, rid, "budget")["events"]
    assert events[-1]["usage"] == 25 and not any(e["type"] == "call" for e in events)
