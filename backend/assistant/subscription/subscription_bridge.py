"""Connect a private loopback listener to the local synthetic response fixture."""

import asyncio
import os
import sys


async def pipe(reader, writer):
    try:
        while chunk := await reader.read(65536):
            writer.write(chunk)
            await writer.drain()
    finally:
        writer.close()


async def forward(client, outgoing):
    reader, writer = client
    try:
        peer, upstream = await outgoing
        await asyncio.gather(pipe(reader, upstream), pipe(peer, writer))
    except (ConnectionError, OSError):
        writer.close()


ENDPOINTS = {"auth.openai.com": "127.0.0.2", "chatgpt.com": "127.0.0.3"}


async def relay():
    servers = []
    for domain, address in ENDPOINTS.items():
        if os.path.exists("/bridge/" + domain):

            async def proxy(reader, writer, domain=domain):
                await forward(
                    (reader, writer), asyncio.open_unix_connection("/bridge/" + domain)
                )

            servers.append(await asyncio.start_server(proxy, address, 443))
    if os.path.exists("/bridge/fixture"):

        async def fixture(reader, writer):
            await forward(
                (reader, writer), asyncio.open_unix_connection("/bridge/fixture")
            )

        servers.append(await asyncio.start_server(fixture, "127.0.0.1", 8080))
    os.write(ready, b"1")
    os.close(ready)
    await asyncio.gather(*(server.serve_forever() for server in servers))


if __name__ == "__main__":
    reader, ready = os.pipe()
    if os.fork() == 0:
        os.close(reader)
        with open(os.devnull, "r+b", buffering=0) as null:
            for fd in (0, 1, 2):
                os.dup2(null.fileno(), fd)
        asyncio.run(relay())
    os.close(ready)
    if os.read(reader, 1) != b"1":
        sys.exit(1)
    os.close(reader)
    os.execv(sys.argv[1], sys.argv[1:])
