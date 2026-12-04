"""A single test-scoped MCP tool with no product access."""

import asyncio
import hmac
import json
import secrets


class ToolScope:
    def __init__(self, tools, hold=False):
        self.hold = hold
        self.token = secrets.token_urlsafe(32)
        self.entries = {entry["name"]: entry for entry in tools}
        self.call = asyncio.get_running_loop().create_future()

    async def serve(self, reader, writer):
        try:
            supplied = (await reader.readline()).rstrip(b"\n")
            if not hmac.compare_digest(self.token.encode("ascii"), supplied):
                return
            while line := await reader.readline():
                request = json.loads(line)
                method = request.get("method")
                if method == "initialize":
                    result = {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "modu", "version": "1"},
                    }
                elif method == "tools/list":
                    result = {
                        "tools": [
                            {
                                "name": op["name"],
                                "description": op["description"],
                                "inputSchema": op["parameters"],
                            }
                            for op in self.entries.values()
                        ]
                    }
                elif method == "tools/call":
                    params = request["params"]
                    if params["name"] not in self.entries or self.call.done():
                        return
                    self.call.set_result((params["name"], params.get("arguments", {})))
                    if self.hold:
                        await reader.read(1)
                        return
                    result = {"content": [{"type": "text", "text": "Fixture accepted"}]}
                else:
                    error = {"code": -32601, "message": "Method unavailable"}
                    result = None
                reply = {"jsonrpc": "2.0", "id": request["id"]}
                if result is None:
                    reply["error"] = error
                else:
                    reply["result"] = result
                writer.write(
                    json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n"
                )
                await writer.drain()
        finally:
            writer.close()
