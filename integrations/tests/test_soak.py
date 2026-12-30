"""Real HTTP, decision ledger and Modbus TCP, using generated JPEGs and optional CPU smoke training."""
import asyncio
import contextlib
import math
import os
import socket
import time

import pytest
import uvicorn
from PIL import Image

from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers
from backend.tests.test_line_prerequisites_2026_12_22 import line_key, own_pass, recorded
from backend.tests.test_team_server import team, login
from gateway import Config, Inspector, TemplateFrames, serve
from protocols import transport
from linesim import Ladder, decision_of, free_port, plc_end
from modu_line import Client
from proven_gateway import proven  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")  # the server's answers to a line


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
        end = await plc_end("modbus-server").start()
        cfg = Config("modbus-server", *end.gateway_endpoint(), f"http://127.0.0.1:{http_port}{base}/models/{model}/infer?timeoutSeconds=15",
                     str(tmp_path / "{trigger}.jpg"), poll=.02, deadline=20, watchdog=5)
        client = Client(cfg.inference_url, key, timeout=cfg.deadline)
        ids, latencies, outputs = [], [], {}

        async def photograph(ladder, seq):
            """The photo is taken after "ready" and saved under a temporary name."""
            while ladder.phase != 2:
                await asyncio.sleep(.005)
            await asyncio.sleep(.02)   # Linux stamps files with a clock up to 10 ms behind
            Image.new("RGB", (32, 32), (seq % 256, seq // 256, 100)).save(tmp_path / f"new-{seq}.jpg")
            os.replace(tmp_path / f"new-{seq}.jpg", tmp_path / f"{seq}.jpg")

        try:
            async with transport(cfg.mode, cfg.host, cfg.port) as link:
                gateway = asyncio.create_task(serve(link, cfg, Inspector(client, TemplateFrames(cfg.image, cfg.deadline))))
                try:
                    async with Ladder(end, beat_period=.3, part_deadline=25, gateway_watchdog=5) as ladder:
                        start = time.monotonic()
                        while time.monotonic()-start < float(os.getenv("MODU_SOAK_SECONDS", "2")):
                            seq = len(ids)+1
                            assert await ladder.idle(25)
                            async with asyncio.TaskGroup() as group:
                                group.create_task(photograph(ladder, seq))
                                cycle = group.create_task(ladder.cycle(seq, idle_timeout=25))
                            entry = cycle.result()
                            words = entry["words"]
                            assert words and words[:2] == [seq, 0] and words[4] == 0, words
                            ids.append(decision_of(words))
                            outputs[ids[-1]] = words[2]
                            latencies.append((entry["finished"]-entry["raised"])*1000)
                            await asyncio.sleep(1.3)
                        duration = time.monotonic()-start
                finally:
                    gateway.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await gateway
                    await end.stop()
        finally:
            server.should_exit = True
            await http
        rows = api.get(base+"/decisions?limit=1000").json()["items"]
        assert ids and len(rows) == len(ids) == len(set(ids))
        assert {r["decisionId"] for r in rows} == set(ids)
        for row in rows:
            # A pass of the model reaches the PLC as a recheck: this release passes no part.
            assert outputs[row["decisionId"]] == {"합격":3, "불합격":2, "재검":3}[row["verdict"]]
            if model != "missing":
                assert row["policyVersion"] and row["modelVersion"], row
        print(dict(model=model, seconds=duration, triggers=len(ids), decisions=len(rows), lost=0, duplicates=0,
                   latency_ms={p: sorted(latencies)[math.ceil(len(ids)*p/100)-1] for p in [50,95,99,100]}))
    asyncio.run(run())


def test_code_pass_requires_the_http_response_to_echo_the_identity(own_pass, reviewers, tmp_path, proven):  # noqa: F811
    """Exercise the deployed response model: the answer names the part number the server stored. The classifier is
    deterministic; everything after it, the record included, is the product. A pass leaves only with the fixture
    ``line_passes`` (part of ``own_pass``) and with the stand-in for capture evidence (proven_gateway.py)."""
    from collector import Spool
    from gateway import Part, SpoolFrames
    from test_part_code import photo

    api, _, base, project = reviewers
    app = api.app
    key = line_key(api, base, "부품 코드 확인")["key"]

    async def exercise():
        http_port = port()
        server = uvicorn.Server(uvicorn.Config(app, host="localhost", port=http_port, lifespan="off", log_level="error"))
        http = asyncio.create_task(server.serve())
        try:
            while not server.started:
                if http.done():
                    await http
                await asyncio.sleep(.01)
            client = Client(f"http://localhost:{http_port}{base}/models/operating/infer", key)
            inspector = Inspector(client, SpoolFrames(tmp_path, part_code="photo"))
            part = Part(7, "echo-7", time.monotonic() + 5)
            inspector.arm(part)
            try:
                camera = Spool(tmp_path, "photo", trigger="hardware")
                assert camera.deliver(camera.armed(), photo("P-1234"))
                result = await asyncio.to_thread(inspector, part)
                # The ledger says 합격 once the answer has left (``line_answers.finish``), which can be just after the client has it.
                async with asyncio.timeout(5):
                    while (record := recorded(project, dict(decisionId=result.decision_id))).get("answerState") == "unconfirmed":
                        await asyncio.sleep(.02)
                assert (record["partId"], record["verdict"]) == ("P-1234", "합격"), record["reasons"]
                assert result.policy_version == record["policyVersion"]
                # The server now echoes the stored part number, so the pass stands.
                assert (result.verdict, result.part_id) == ("합격", "P-1234")
            finally:
                inspector.close(part)
        finally:
            server.should_exit = True
            await http

    asyncio.run(exercise())


@pytest.mark.parametrize("echo", ["same", "other", "none"])
def test_a_pass_reaches_the_plc_only_with_the_echo_of_the_read_code(own_pass, reviewers, tmp_path, monkeypatch, proven, echo):  # noqa: F811
    """Real HTTP server, gateway cycle and Modbus PLC: a pass whose answer names the part code read from the
    photo is written to the PLC as a pass. An answer naming another part, or none, is written as a recheck.

    Capture evidence is a stand-in (proven_gateway.py): without it no pass reaches the PLC at all."""
    from backend.api.v2 import line_inference
    from collector import Spool
    from gateway import SpoolFrames
    from test_part_code import photo

    api, _, base, project = reviewers
    app = api.app
    key = line_key(api, base, "부품 코드 연동")["key"]
    received, handed_out = [], line_inference.handed_out

    # The classifier is deterministic; the record, the response, the SDK, the gateway and the PLC frame are the real path.
    # Only the part number of the answer is changed, at the exit.
    def answer(item):
        received.append((recorded(project, item)["partId"], item["verdict"]))
        item = dict(handed_out(item))
        if echo == "other":
            item["partId"] = "P-9999"
        elif echo == "none":
            item.pop("partId", None)
        return item

    monkeypatch.setattr(line_inference, "handed_out", answer)

    async def exercise():
        http_port = free_port()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=http_port, lifespan="off", log_level="error"))
        http = asyncio.create_task(server.serve())
        try:
            while not server.started:
                if http.done():
                    await http
                await asyncio.sleep(.01)
            end = await plc_end("modbus-server").start()
            cfg = Config("modbus-server", *end.gateway_endpoint(), f"http://127.0.0.1:{http_port}{base}/models/operating/infer",
                         spool=str(tmp_path), part_code="photo", poll=.02, deadline=10, watchdog=5)
            client = Client(cfg.inference_url, key, timeout=cfg.deadline)
            camera = Spool(tmp_path, "photo", trigger="hardware")

            async def deliver():
                # The camera answers every armed token once with a photo that carries the part code.
                done = set()
                while True:
                    armed = camera.armed()
                    if armed and armed.token not in done:
                        done.add(armed.token)
                        assert camera.deliver(armed, photo("P-1234"))
                    await asyncio.sleep(.02)

            async with transport(cfg.mode, cfg.host, cfg.port) as link:
                gateway = asyncio.create_task(serve(link, cfg, Inspector(client, SpoolFrames(
                    cfg.spool, cfg.keep_frames, cfg.part_code, cfg.code_wait))))
                shutter = asyncio.create_task(deliver())
                try:
                    async with Ladder(end, beat_period=.3, part_deadline=25, gateway_watchdog=5) as ladder:
                        frame = (await ladder.cycle(1, idle_timeout=25))["words"]
                    assert received == [("P-1234", "합격")]
                    if echo == "same":
                        assert (frame[2], frame[4]) == (1, 0), frame
                    else:
                        assert frame[2] == 3, frame
                finally:
                    shutter.cancel()
                    gateway.cancel()
                    for task in (shutter, gateway):
                        with contextlib.suppress(asyncio.CancelledError):
                            await task
                    await end.stop()
        finally:
            server.should_exit = True
            await http

    asyncio.run(exercise())
