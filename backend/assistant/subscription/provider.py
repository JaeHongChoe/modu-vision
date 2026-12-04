import asyncio
import hmac
import json
import secrets

from fastapi import HTTPException

from .subscription_config import config
from .subscription_rpc import Unavailable


NOTICE = (
    "개인 구독 실험 기능입니다. 토큰은 응답 후 확인하며 Codex가 이어서 요청하는 동안 한도를 초과할 수 있습니다. "
    "중단된 응답의 사용량은 보고되지 않을 수 있습니다."
)
END = "실행이 끝났습니다. 추가 작업을 수행할 수 없습니다."


def rate_limits(snapshot):
    summary = {
        key: {
            k: v
            for k, v in window.items()
            if k in ("usedPercent", "windowDurationMins", "resetsAt")
            and type(v) in (float, int)
        }
        for key in ("primary", "secondary")
        if isinstance(window := snapshot.get(key), dict)
    }
    credits = snapshot.get("credits")
    if isinstance(credits, dict):
        summary["credits"] = {
            key: credits[key]
            for key in ("hasCredits", "unlimited", "balance")
            if isinstance(credits.get(key), (str, float, int, bool))
        }
    return summary


class SubscriptionProvider:
    subscription = True

    def __init__(self, manager, actor, home):
        self.manager, self.actor, self.home = manager, actor, home

    async def run(self, runtime, run):
        if self.actor != run["actor"]:
            raise Unavailable()
        runtime.event(run, "plan", NOTICE)
        token = secrets.token_urlsafe(32)
        def catalogue():
            return {t["name"]: t for t in runtime.tools(run)}

        count = 0
        exhausted = False
        lock = asyncio.Lock()
        stop = asyncio.Event()

        async def invoke(name, args):
            nonlocal count, exhausted
            async with lock:
                if (
                    exhausted
                    or count >= run["cfg"]["steps"]
                    or run["usage"] >= run["cfg"]["tokens"]
                ):
                    exhausted = True
                    return {"isError": True, "content": [{"type": "text", "text": END}]}
                count += 1
                if name not in catalogue() or not isinstance(args, dict):
                    raise HTTPException(422)
                if not (await run["client"].get("/api/session/me")).is_success:
                    raise HTTPException(401)
                if name == "ask_user":
                    value = await runtime.pause(
                        run, "question", str(args["text"])[:4000]
                    )
                else:
                    value = await runtime.action(run, name, args)
                return {
                    "content": [
                        {"type": "text", "text": json.dumps(value, ensure_ascii=False)}
                    ]
                }

        async def serve(reader, writer):
            try:
                if not hmac.compare_digest(
                    (await reader.readline()).strip(), token.encode()
                ):
                    return
                while line := await reader.readline():
                    req = json.loads(line)
                    method = req.get("method")
                    if method == "initialize":
                        result = {
                            "protocolVersion": "2025-06-18",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "modu", "version": "1"},
                        }
                    elif method == "tools/list":
                        await runtime.refresh_access(run)
                        result = {
                            "tools": [
                                {
                                    "name": t["name"],
                                    "description": t["description"],
                                    "inputSchema": t["parameters"],
                                }
                                for t in catalogue().values()
                            ]
                        }
                    elif method == "tools/call":
                        try:
                            params = req["params"]
                            result = await invoke(
                                params["name"], params.get("arguments", {})
                            )
                        except (HTTPException, ValueError, TypeError, KeyError):
                            result = {
                                "isError": True,
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "허용되지 않은 작업입니다.",
                                    }
                                ],
                            }
                    else:
                        result = None
                    reply = {"jsonrpc": "2.0", "id": req["id"]}
                    if result is None:
                        reply["error"] = {
                            "code": -32601,
                            "message": "Method unavailable",
                        }
                    else:
                        reply["result"] = result
                    writer.write(json.dumps(reply).encode() + b"\n")
                    await writer.drain()
                    if exhausted:
                        stop.set()
            finally:
                writer.close()

        async with self.manager.open(self.home, config(token=token), serve) as client:
            account = await client.request("account/read", {"refreshToken": False})
            if (account.get("account") or {}).get("type") != "chatgpt":
                raise Unavailable()
            try:
                limits = await client.request("account/rateLimits/read", {})
                runtime.event(
                    run,
                    "usage",
                    "시작 시 구독 한도",
                    rateLimits=rate_limits(limits["rateLimits"]),
                )
            except Unavailable:
                pass
            thread = await client.request(
                "thread/start",
                {
                    "ephemeral": True,
                    "environments": [],
                    "cwd": "/scratch",
                    "baseInstructions": "한국어 검사 도우미입니다. 제품 MCP 도구만 사용하십시오. 도구에서 실행이 끝났다고 하면 즉시 마치십시오. 실제 승인은 서버가 사용자에게 받습니다. access에 필요한 권한이 없으면 현재 역할로 작업을 할 수 없는 이유를 한국어로 설명하십시오.",
                },
            )
            tid = thread["thread"]["id"]
            ctx = runtime.provider_context(run)
            turn = await client.request(
                "turn/start",
                {
                    "threadId": tid,
                    "input": [
                        {"type": "text", "text": json.dumps(ctx, ensure_ascii=False)}
                    ],
                },
            )
            turn_id = turn["turn"]["id"]
            runtime.event(
                run, "plan", "Codex가 응답을 시작했습니다.", modelStarted=True
            )
            final = ""
            stopped = asyncio.create_task(stop.wait())
            try:
                while True:
                    event = asyncio.create_task(client.events.get())
                    try:
                        done, _ = await asyncio.wait(
                            {event, stopped}, return_when=asyncio.FIRST_COMPLETED
                        )
                        if stopped in done:
                            break
                        method, params = event.result()
                    finally:
                        event.cancel()
                        await asyncio.gather(event, return_exceptions=True)
                    if method == "account/rateLimits/updated":
                        runtime.event(
                            run,
                            "usage",
                            "구독 한도",
                            rateLimits=rate_limits(params["rateLimits"]),
                        )
                    elif method in {"error", "closed"}:
                        raise Unavailable()
                    elif params.get("threadId") == tid:
                        if method == "thread/tokenUsage/updated":
                            usage = params["tokenUsage"]["total"]["totalTokens"]
                            if type(usage) is int and usage >= run["usage"]:
                                run["usage"] = usage
                                runtime.event(
                                    run, "usage", "Codex 누적 사용량", usage=usage
                                )
                        elif (
                            method == "item/completed"
                            and params["item"]["type"] == "agentMessage"
                        ):
                            final = params["item"]["text"]
                        elif (
                            method == "turn/completed"
                            and params["turn"]["id"] == turn_id
                        ):
                            if params["turn"]["status"] != "completed":
                                raise Unavailable()
                            break
            finally:
                stopped.cancel()
                await asyncio.gather(stopped, return_exceptions=True)
        run["state"] = (
            "budget" if exhausted or run["usage"] >= run["cfg"]["tokens"] else "done"
        )
        runtime.event(
            run,
            "final",
            END if run["state"] == "budget" else final or "실행을 마쳤습니다.",
            usage=run["usage"],
        )
