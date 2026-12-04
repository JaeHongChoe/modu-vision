"""Single-owner JSON-RPC client. Only allow-listed response fields reach the product."""

import asyncio
import json
from contextlib import asynccontextmanager

from .subscription_launch import launch


class Unavailable(Exception):
    pass


class Client:
    def __init__(self, proc):
        self.proc = proc
        self.counter = 0
        self.events = asyncio.Queue(512)
        self.pending = {}

    async def send(self, message):
        self.proc.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        await self.proc.stdin.drain()

    async def read(self):
        try:
            while line := await self.proc.stdout.readline():
                data = json.loads(line)
                if "id" in data:
                    if "method" in data:
                        # App-server approval requests can never grant a permission.
                        await self.send(
                            {
                                "id": data["id"],
                                "error": {"code": -32601, "message": "Denied"},
                            }
                        )
                    elif waiter := self.pending.get(data["id"]):
                        if not waiter.done():
                            if "error" in data:
                                waiter.set_exception(Unavailable())
                            else:
                                waiter.set_result(data["result"])
                elif data.get("method") in {
                    "account/login/completed",
                    "account/rateLimits/updated",
                    "turn/completed",
                    "thread/tokenUsage/updated",
                    "item/completed",
                    "error",
                }:
                    self.events.put_nowait((data["method"], data.get("params", {})))
        finally:
            for waiter in self.pending.values():
                if not waiter.done():
                    waiter.set_exception(Unavailable())
            if self.events.full():
                self.events.get_nowait()
            self.events.put_nowait(("closed", {}))

    async def request(self, method, params):
        self.counter += 1
        n = self.counter
        waiter = asyncio.get_running_loop().create_future()
        self.pending[n] = waiter
        try:
            await self.send(dict(id=n, method=method, params=params))
            async with asyncio.timeout(30):
                return await waiter
        finally:
            self.pending.pop(n)


@asynccontextmanager
async def session(
    tools, home, config, mcp_handler=None, model_fixture=None, online=False
):
    async with launch(
        tools,
        home,
        config,
        "app-server",
        mcp_handler=mcp_handler,
        model_fixture=model_fixture,
        online=online,
    ) as proc:
        client = Client(proc)
        reader = asyncio.create_task(client.read())
        try:
            await client.request(
                "initialize",
                {
                    "clientInfo": {"name": "modu_vision", "version": "0.1"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            await client.send({"method": "initialized"})
            yield client
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
