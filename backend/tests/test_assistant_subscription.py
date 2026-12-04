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
        if mcp_handler:
            path = socket_dir / "mcp"
            server = await asyncio.start_unix_server(mcp_handler, path=path)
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
