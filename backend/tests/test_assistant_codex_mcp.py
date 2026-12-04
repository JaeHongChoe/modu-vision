import asyncio
import json
import os
from pathlib import Path

import pytest
from backend.tests.fixtures.codex_subscription.subscription_provider import ToolScope
from backend.assistant.subscription.subscription_config import config
from backend.assistant.subscription.subscription_rpc import session


@pytest.mark.skipif(
    "MV_CODEX_PROBE_INSTALL" not in os.environ,
    reason="requires pinned development installation",
)
@pytest.mark.parametrize(
    "mode", ["normal", "budget_one", "interrupt_immediate", "interrupt_delayed"]
)
def test_catalogue_in_isolated_thread(tmp_path, mode):
    async def run():
        tools = Path(os.environ["MV_DEV"]) / "tools"
        scope = ToolScope(
            [
                {
                    "name": "check_fixture",
                    "description": "Inspect sample.",
                    "parameters": {"type": "object", "properties": {}},
                }
            ],
            hold=mode.startswith("interrupt"),
        )
        cfg = config(token=scope.token, budget=1 if mode == "budget_one" else 100) + (
            'model_provider="probe"\nmodel_providers.probe.name="probe"\n'
            'model_providers.probe.base_url="http://127.0.0.1:8080/v1"\n'
            "model_providers.probe.supports_websockets=false\n"
        )
        offered = []

        async def respond(r, w):
            headers = (await r.readuntil(b"\r\n\r\n")).decode().lower().splitlines()
            length = int(
                next(
                    h.split(":")[1] for h in headers if h.startswith("content-length:")
                )
            )
            body = json.loads(await r.readexactly(length))
            offered.append(body.get("tools"))
            names = [
                tool.get("name", tool.get("type")) for tool in body.get("tools", [])
            ]
            assert set(names) == {
                "list_mcp_resources",
                "list_mcp_resource_templates",
                "read_mcp_resource",
                "mcp__modu",
            }
            namespace = next(t for t in body["tools"] if t["name"] == "mcp__modu")
            assert [t["name"] for t in namespace["tools"]] == ["check_fixture"]
            events = [{"type": "response.created", "response": {"id": "fixture"}}]
            if len(offered) == 1:
                for tool in body.get("tools", []):
                    name = tool.get("name", "")
                    if name.endswith("check_fixture"):
                        call = dict(
                            type="function_call",
                            name=name,
                            call_id="fixture",
                            arguments="{}",
                        )
                    elif name == "mcp__modu":
                        call = dict(
                            type="function_call",
                            namespace=name,
                            name="check_fixture",
                            call_id="fixture",
                            arguments="{}",
                        )
                    else:
                        continue
                    events.append({"type": "response.output_item.done", "item": call})
            events.append(
                {
                    "type": "response.completed",
                    "response": {
                        "id": "fixture",
                        "usage": {
                            "input_tokens": 20,
                            "output_tokens": 5,
                            "total_tokens": 25,
                        },
                    },
                }
            )
            chunks = [f"data: {json.dumps(e)}\n\n".encode() for e in events]
            data = b"".join(chunks)
            w.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: "
                + str(len(data)).encode()
                + b"\r\nConnection: close\r\n\r\n"
                + b"".join(chunks[:-1])
            )
            await w.drain()
            await asyncio.sleep(2 if mode == "interrupt_delayed" else 0)
            w.write(chunks[-1])
            await w.drain()
            w.close()

        sock = tmp_path / "mock"
        home = tmp_path / "connection"
        home.mkdir()
        async with await asyncio.start_unix_server(respond, path=sock):
            async with session(tools, home, cfg, scope.serve, sock) as client:
                result = await client.request(
                    "thread/start",
                    {"ephemeral": True, "environments": [], "cwd": "/scratch"},
                )
                tid = result["thread"]["id"]
                started = await client.request(
                    "turn/start",
                    {"threadId": tid, "input": [{"type": "text", "text": "Test."}]},
                )
                if mode.startswith("interrupt"):
                    await asyncio.wait_for(scope.call, 5)
                    await client.request(
                        "turn/interrupt",
                        {"threadId": tid, "turnId": started["turn"]["id"]},
                    )
                events = []
                counts = []
                while True:
                    method, body = await asyncio.wait_for(client.events.get(), 15)
                    events.append(method)
                    if method == "thread/tokenUsage/updated":
                        counts.append(body["tokenUsage"]["total"]["totalTokens"])
                    if method in {"turn/completed", "closed"}:
                        break
        assert len(offered) == (2 if mode == "normal" else 1)
        assert scope.call.done() == (mode != "budget_one")
        if scope.call.done():
            assert scope.call.result() == ("check_fixture", {})
        if mode == "interrupt_delayed":
            assert not counts
        elif mode in ("budget_one", "normal"):
            assert 25 in counts
        else:
            # Even immediate delivery can race with the interrupt.
            assert counts in ([], [25])

    asyncio.run(run())
