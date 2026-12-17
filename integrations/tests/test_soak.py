"""Real HTTP, decision ledger and Modbus TCP, using generated JPEGs and optional CPU smoke training."""
import asyncio
import contextlib
import math
import os
import socket
import struct
import time

import uvicorn
from PIL import Image
from pymodbus.client import AsyncModbusTcpClient

from backend.tests.test_team_server import team, login
from gateway import Config, Inspector, TemplateFrames, serve
from protocols import transport
from modu_line import Client


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_soak(team, tmp_path):
    app, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", json={"name":"soak","task":"classification"}, headers=admin).json()["id"]
    base = "/api/v2/projects/" + pid
    key = api.post(base+"/inference-keys", headers=admin, json={"name": "지속 실행"}).json()["key"]
    model = "missing"
    if os.getenv("MODU_SOAK_TRAIN") == "1":
        from backend.tests.test_api_v2 import imported, train
        app.state.core.state.v2_training_profile = "smoke"
        api.headers.update(admin)
        imported(api, pid)
        model = train(api, pid)["modelId"]
    async def run():
        http_port = port()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=http_port, lifespan="off", log_level="error"))
        http = asyncio.create_task(server.serve())
        while not server.started:
            if http.done():
                await http
            await asyncio.sleep(.01)
        cfg = Config("modbus-server", "127.0.0.1", port(), f"http://127.0.0.1:{http_port}{base}/models/{model}/infer?timeoutSeconds=15",
                     str(tmp_path / "{trigger}.jpg"), poll=.02, deadline=20, watchdog=5)
        client = Client(cfg.inference_url, key, timeout=cfg.deadline)
        ids, latencies, outputs = [], [], {}
        try:
            async with transport(cfg.mode, cfg.host, cfg.port) as link:
                gateway = asyncio.create_task(serve(link, cfg, Inspector(client, TemplateFrames(cfg.image, cfg.deadline))))
                plc = AsyncModbusTcpClient(cfg.host, port=cfg.port)
                beat = 0
                async def command(seq):
                    nonlocal beat
                    beat = (beat + 1) % 65536
                    assert not (await plc.write_registers(0, [seq, beat], device_id=1)).isError()
                async def wait(seq):
                    last_heartbeat = time.monotonic()
                    async with asyncio.timeout(25):
                        while True:
                            if time.monotonic() - last_heartbeat > .3:
                                await command(seq)
                                last_heartbeat = time.monotonic()
                            frame = (await plc.read_input_registers(0, count=13, device_id=1)).registers
                            if frame[0:2] == [seq, 0] and frame[4] == 0:
                                return frame
                            assert seq == 0 or frame[0] != seq or frame[4] == 0, frame
                            await asyncio.sleep(.01)
                try:
                    assert await plc.connect()
                    await command(0)
                    await asyncio.sleep(.05)
                    start = time.monotonic()
                    while time.monotonic()-start < float(os.getenv("MODU_SOAK_SECONDS", "2")):
                        seq = len(ids)+1
                        await command(0)
                        await wait(0)
                        Image.new("RGB", (32, 32), (seq % 256, seq // 256, 100)).save(tmp_path / f"{seq}.jpg")
                        t = time.monotonic()
                        await command(seq)
                        frame = await wait(seq)
                        assert frame[2] in (1, 2, 3)
                        ids.append(struct.pack(">8H", *frame[5:]).hex())
                        outputs[ids[-1]] = frame[2]
                        latencies.append((time.monotonic()-t)*1000)
                        await asyncio.sleep(1.3)
                    duration = time.monotonic()-start
                finally:
                    gateway.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await gateway
                    plc.close()
        finally:
            server.should_exit = True
            await http
        rows = api.get(base+"/decisions?limit=1000").json()["items"]
        assert ids and len(rows) == len(ids) == len(set(ids))
        assert {r["decisionId"] for r in rows} == set(ids)
        for row in rows:
            assert outputs[row["decisionId"]] == {"합격":1, "불합격":2, "재검":3}[row["verdict"]]
            if model != "missing":
                assert row["policyVersion"] and row["modelVersion"], row
        print(dict(model=model, seconds=duration, triggers=len(ids), decisions=len(rows), lost=0, duplicates=0,
                   latency_ms={p: sorted(latencies)[math.ceil(len(ids)*p/100)-1] for p in [50,95,99,100]}))
    asyncio.run(run())
