"""Independent line-result cross-check. Only the named safety assertion may xfail."""
import asyncio
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

import collector
import doctor
import line_platform
import gateway
import mqtt_output
from linesim import InferenceStub
from modu_line import Client
from sources import Frame
from test_collector import ScriptedSource
from test_mqtt_output import broker  # noqa: F401 (loopback TLS fixture)
from test_part_code import deliver, photo
from test_review_mqtt_code_2026_12_19 import Link, config, cycle, passed, rows, settings, until


class Finding(AssertionError):
    pass


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Finding, reason=reason)


def require(condition, evidence):
    if not condition:
        raise Finding(str(evidence))


@pytest.fixture
def server():
    stub = InferenceStub().start()
    stub.default_want = "pass"
    try:
        yield stub
    finally:
        stub.stop()


def finish(box):
    if getattr(box, "writer", None) is not None:
        box.writes.put(None, timeout=5)
        box.writer.join(5)
        assert not box.writer.is_alive()


@asynccontextmanager
async def running(cfg, inspect, box=None, link=None):
    link = link or Link()
    task = asyncio.create_task(gateway.serve(link, cfg, inspect, publisher=box))
    try:
        yield link
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        if isinstance(box, mqtt_output.Outbox) and not box.worker.is_alive():
            finish(box)


async def begin(link, seq):
    link.seq = 0
    await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
    link.seq = seq
    await until(lambda: link.words[:2] == [seq, 1])


async def lower(link):
    """The PLC took the result and ends its cycle. Stopping before this withdraws a pass (RL7)."""
    link.seq = 0
    await until(lambda: link.words[:2] == [0, 0])


async def result(link):
    await until(lambda: link.words[:2] == [link.seq, 0])
    return link.words[2]


def test_previous_exposure_after_timeout(tmp_path, server):
    old, new = photo("OLD"), photo("NEW")
    source = ScriptedSource()
    spool = collector.Spool(tmp_path, "camera")
    camera = collector.Collector(source, spool, trigger="hardware")
    frames = gateway.SpoolFrames(tmp_path, part_code="camera")
    inspect = gateway.Inspector(Client(server.url, "fixture"), frames)

    async def run():
        async with running(config(tmp_path, None, part_code="camera", deadline=.4), inspect) as link:
            await begin(link, 1)
            camera.step()
            exposure = time.monotonic()
            assert exposure < spool.armed().deadline_at
            assert await result(link) == 3
            await begin(link, 2)
            assert exposure < spool.armed().armed_at
            deliver(tmp_path, "camera", new, True)
            source.queue.append(Frame(arrived=time.monotonic(), device_seconds=exposure,
                                      pixel_format="JPEG", jpeg=old))
            camera.step()
            return await result(link)

    code = asyncio.run(run())
    require(code != 1, [(r["part"], r["photo"] == sha256(old).hexdigest()) for r in server.records])


@pytest.mark.parametrize("second_camera", [False, True])
def test_second_frame_during_close(tmp_path, server, second_camera):
    mode = "camera" if second_camera else "photo"
    extra = collector.Spool(tmp_path, mode, code_only=second_camera)
    second = photo("OTHER")
    observed = []

    class Interleaved(gateway.SpoolFrames):
        def close(self, part):
            armed = extra.armed()
            if armed is not None:
                assert armed.token == part.token and part.remaining() > 0
                assert not extra.deliver(armed, second)
                observed.append(self.ambiguous(part) or self.conflicting_code(part))
            super().close(part)

    inspect = gateway.Inspector(Client(server.url, "fixture"), Interleaved(tmp_path, part_code=mode))

    async def run():
        async with running(config(tmp_path, None, part_code=mode, deadline=2), inspect) as link:
            await begin(link, 1)
            if second_camera:
                deliver(tmp_path, mode, photo("A"), True)
            deliver(tmp_path, mode, photo("A"))
            return await result(link)

    code = asyncio.run(run())
    assert server.records[0]["part"] == "A"
    require(code != 1 or not any(observed), (code, observed))


def test_deadline_during_disarm(tmp_path, server):
    deadlines = []

    class SlowClose(gateway.SpoolFrames):
        def close(self, part):
            deadlines.append(part.deadline_at)
            time.sleep(max(0, part.remaining()) + .03)
            super().close(part)

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), SlowClose(tmp_path))
        async with running(config(tmp_path, None, deadline=.35, watchdog=1), inspect) as link:
            await begin(link, 1)
            deliver(tmp_path, None, photo())
            code = await result(link)
            return code, link.writes[-1][0]

    code, written = asyncio.run(run())
    assert server.records[0]["answered"] < deadlines[0] < written
    require(code != 1, (code, written - deadlines[0]))


@pytest.mark.parametrize("pattern", ["{trigger}/frame.jpg", "사진[1]-{trigger}.jpg"])
def test_restart_trigger_template(tmp_path, server, pattern):
    root = tmp_path / "검사 사진"
    old = root / pattern.replace("{trigger}", "7")
    old.parent.mkdir(parents=True)
    old.write_bytes(photo("OLD"))
    try:
        cfg = gateway.Config("modbus-server", "localhost", 1502, server.url,
                             image=str(root / pattern), deadline=.3, poll=.01)
    except ValueError:
        return
    frames = gateway.TemplateFrames(cfg.image, cfg.deadline)
    frames.startup()

    async def run():
        async with running(cfg, gateway.Inspector(Client(server.url, "fixture"), frames)) as link:
            await cycle(link, 7)
            return link.words[2]

    require(asyncio.run(run()) != 1, server.records)


@contextmanager
def endpoint(image, echoes):
    requests = []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            requests.append(parse_qs(urlsplit(self.path).query).get("partId", [None])[0])
            body = json.dumps(dict(decisionId=f"{len(requests):032x}", photoHash=sha256(image).hexdigest(),
                                   verdict="합격", partId=echoes.pop(0), reasons=[], regions=[],
                                   modelId="test", policyVersion="v1")).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("localhost", 0), Endpoint) as http:
        thread = threading.Thread(target=http.serve_forever, args=(.02,))
        thread.start()
        try:
            yield Client(f"http://localhost:{http.server_port}/infer", "fixture"), requests
        finally:
            http.shutdown()
            thread.join()


@pytest.mark.parametrize("echo", ["Y", None])
def test_latest_for_part_after_wrong_echo(tmp_path, echo, broker):
    image = photo("X")

    async def run(client):
        frames = gateway.SpoolFrames(tmp_path, part_code="photo")
        inspect = gateway.Inspector(client, frames)
        cfg = config(tmp_path, broker.config, part_code="photo")
        async with broker.running():
            with mqtt_output.Outbox(broker.config) as box:
                await until(lambda: box.epoch)
                async with running(cfg, inspect, box) as link:
                    for seq, expected in [(1, 1), (2, 3)]:
                        await begin(link, seq)
                        deliver(tmp_path, "photo", image)
                        assert await result(link) == expected
                        await until(lambda: len(broker.messages) == seq and not rows(box))

    with endpoint(image, ["X", echo]) as (client, requests):
        asyncio.run(run(client))
    assert requests == ["X", "X"]
    messages = broker.messages
    assert len(messages) == 2 and messages[1]["reasons"] == ["part_unverified"]
    assert [m["sequence"] for m in messages] == [1, 2] and not any(m["late"] for m in messages)
    latest = {m["partId"]: m["verdict"] for m in messages}
    require(latest["X"] != "합격", latest)


def test_no_code_timeout_has_trigger_identity(tmp_path, server):
    box = mqtt_output.Outbox(settings(tmp_path))

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), gateway.SpoolFrames(tmp_path))
        async with running(config(tmp_path, box.settings, deadline=.2), inspect, box) as link:
            await cycle(link, 7)
            assert link.words[2] == 3

    asyncio.run(run())
    [(_, message)] = rows(box)
    assert message["trigger"] == 7 and message["verdict"] == "재검" and not server.records
    require(message["partId"] == "7", message)


def drain(box, on_idle, count):
    sent = []

    class Peer:
        def loop(self, timeout):
            assert not sent and not rows(box)
            on_idle()
            assert rows(box)
            return 0

        def publish(self, topic, body, qos, retain):
            assert qos == 1 and not retain
            sent.append(json.loads(body))
            if len(sent) == count:
                box.stop.set()
            return SimpleNamespace(is_published=lambda: True)

    box._drain(Peer())
    assert not rows(box) and len(sent) == count
    return sent


def test_late_commit_before_newer_reject(tmp_path):
    box = mqtt_output.Outbox(settings(tmp_path))

    def enqueue():
        # A reader permits the INSERT but prevents the writer's COMMIT until it leaves.
        reader = sqlite3.connect(box.path, check_same_thread=False)
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM pending").fetchall()
        timer = threading.Timer(mqtt_output.LATE_SECONDS + .15, reader.close)
        start = time.monotonic()
        timer.start()
        try:
            box.record(1, passed(1), box.epoch, "first", start)
            assert time.monotonic() - start > mqtt_output.LATE_SECONDS
        finally:
            timer.join()
        box.record(2, replace(passed(2), verdict="불합격"), box.epoch, "second", time.monotonic())

    first, second = drain(box, enqueue, 2)
    assert first["partId"] == second["partId"] and second["verdict"] == "불합격"
    require(first["late"] or first["verdict"] != "합격", first)


def test_overflow_location(tmp_path, monkeypatch):
    entered, release = threading.Event(), threading.Event()

    class Held(mqtt_output.Outbox):
        def record(self, *args):
            entered.set()
            assert release.wait(5)
            return super().record(*args)

    monkeypatch.setattr(mqtt_output, "QUEUE_LIMIT", 1)
    box = Held(settings(tmp_path))
    try:
        box.submit(1, passed(1), None)
        assert entered.wait(2)
        box.submit(2, passed(2), None)
        box.submit(3, replace(passed(3), verdict="불합격"), None)
        assert box.status()["lost"] == 1
        release.set()
        asyncio.run(until(lambda: len(rows(box)) == 2))
        box.submit(4, passed(4, "Y"), None)
    finally:
        release.set()
        finish(box)
    locations = [(m["trigger"], m["missed"]) for _, m in rows(box)]
    assert [seq for seq, _ in locations] == [1, 2, 4]
    require(locations == [(1, 0), (2, 0), (4, 1)], locations)


@pytest.mark.parametrize("failure", ["unavailable", "full"])
def test_logging_on_plc_thread(tmp_path, monkeypatch, failure):
    import queue

    if failure == "unavailable":
        box = mqtt_output.Unavailable(OSError("disk full"))
    else:
        box = mqtt_output.Outbox(settings(tmp_path))

        def full(item):
            raise queue.Full

        monkeypatch.setattr(box.writes, "put_nowait", full)

    calls = []

    def slow_log(*args):
        calls.append(threading.get_ident())
        time.sleep(.32)

    monkeypatch.setattr(mqtt_output.LOG, "error", slow_log)

    async def run():
        cfg = config(tmp_path, settings(tmp_path), watchdog=.2)
        async with running(cfg, lambda part: passed(part.seq), box) as link:
            await cycle(link, 1)
            await until(lambda: sum(w[:3] == [1, 0, 1] for _, w in link.writes) >= 2)
            times = [t for t, w in link.writes if w[:3] == [1, 0, 1]]
            await lower(link)
            return times[1] - times[0]

    gap = asyncio.run(run())
    assert box.status()["lost"] == 1
    require(threading.get_ident() not in calls or gap < .2, gap)


def test_outbox_and_status_file_alias(tmp_path):
    path = tmp_path / "상태 저장"
    path.mkdir()
    opts = settings(path, "대기 결과.sqlite")
    try:
        cfg = config(tmp_path, opts, status_file=opts["outbox"])
    except ValueError:
        return
    box = mqtt_output.Outbox(opts)
    box.record(1, replace(passed(1), verdict="불합격"), None)
    assert len(rows(box)) == 1
    gateway.Health(cfg.status_file, cfg.mode).flush(force=True)
    try:
        remaining = len(rows(box))
    except sqlite3.DatabaseError:
        remaining = 0
    require(remaining == 1, "unacknowledged reject lost")


def test_two_different_codes_same_octets(tmp_path, server):
    from io import BytesIO
    import numpy as np
    from PIL import Image
    import zxingcpp as zx

    page = Image.new("L", (760, 320), 255)
    for pos, eci in [(30, 3), (400, 26)]:
        code = zx.create_barcode(b"\xc3\xa9", zx.BarcodeFormat.QRCode, eci=eci)
        page.paste(Image.fromarray(np.asarray(zx.write_barcode_to_image(code, scale=6))), (pos, 30))
    stream = BytesIO()
    page.save(stream, format="JPEG", quality=95)
    symbols = zx.read_barcodes(Image.open(BytesIO(stream.getvalue())))
    assert {s.text for s in symbols if s.valid} == {"Ã©", "é"}
    assert {s.bytes for s in symbols} == {b"\xc3\xa9"}

    async def run():
        frames = gateway.SpoolFrames(tmp_path, part_code="photo")
        inspect = gateway.Inspector(Client(server.url, "fixture"), frames)
        async with running(config(tmp_path, None, part_code="photo"), inspect) as link:
            await begin(link, 1)
            deliver(tmp_path, "photo", stream.getvalue())
            return await result(link)

    code = asyncio.run(run())
    require(code != 1, [r["part"] for r in server.records])


def test_restart_replay_does_not_supersede_latest(tmp_path):
    opts = settings(tmp_path)
    old = mqtt_output.Outbox(opts)
    old.record(1, passed(1), "disconnected", "first")
    old.record(2, replace(passed(2), verdict="불합격"), "disconnected", "second")
    restarted = mqtt_output.Outbox(opts)
    first, second = drain(restarted, None, 2)
    assert first["stream"] == second["stream"] == old.stream
    assert first["late"] and second["late"]
    assert first["sequence"] < second["sequence"]
    assert max([first, second, first], key=lambda m: m["sequence"])["verdict"] == "불합격"


def test_late_answer_and_old_spool_do_not_pass(tmp_path, server):
    frames = gateway.SpoolFrames(tmp_path)
    (tmp_path / "old.jpg").write_bytes(photo("OLD"))
    frames.startup()
    assert (tmp_path / "discarded" / "old.jpg").exists()
    server.mode = "slow"
    server.delay = .55
    box = mqtt_output.Outbox(settings(tmp_path))
    image = photo("CURRENT")

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), frames)
        async with running(config(tmp_path, box.settings, deadline=.25), inspect, box) as link:
            await begin(link, 1)
            deliver(tmp_path, None, image)
            assert await result(link) == 3
            await until(lambda: server.records)
            await asyncio.sleep(.06)
            assert all(w[2] != 1 for _, w in link.writes)

    asyncio.run(run())
    assert server.records[0]["photo"] == sha256(image).hexdigest()
    [(_, message)] = rows(box)
    assert message["verdict"] == "재검" and message["reasons"] == ["deadline"]


def test_http_camera_fragment(tmp_path, server):
    image = photo("OLD")
    requests = []

    class Camera(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.send_header("Content-Length", str(len(image)))
            self.end_headers()
            self.wfile.write(image)

    with ThreadingHTTPServer(("localhost", 0), Camera) as http:
        template = f"http://localhost:{http.server_port}/frame#{{trigger}}"
        try:
            cfg = gateway.Config("modbus-server", "localhost", 1502, server.url, image=template, poll=.01)
        except ValueError:
            return
        frames = gateway.TemplateFrames(cfg.image, cfg.deadline)

        async def run():
            inspect = gateway.Inspector(Client(server.url, "fixture"), frames)
            async with running(cfg, inspect) as link:
                for seq in [1, 2]:
                    await cycle(link, seq)
                return link.words[2]

        thread = threading.Thread(target=http.serve_forever, args=(.02,))
        thread.start()
        try:
            code = asyncio.run(run())
        finally:
            http.shutdown()
            thread.join()
    require(code != 1 or requests != ["/frame", "/frame"], (code, requests))


def test_windows_doctor_outbox_without_service_access(tmp_path, monkeypatch):
    from contextlib import nullcontext

    # Model the descriptor visible to the privileged diagnostic process. The service
    # account has no write grant on the directory where it must create the queue.
    descriptor = dict(owner=line_platform.ADMINISTRATORS,
                      entries=[f"AccessAllowed,{sid},2032127"
                               for sid in (line_platform.ADMINISTRATORS, line_platform.SYSTEM)])
    monkeypatch.setattr(line_platform, "WINDOWS", True)
    monkeypatch.setattr(line_platform, "_path_chain", lambda p: [descriptor] * (1 + len(p.parents)))
    monkeypatch.setattr(mqtt_output, "connection", lambda *a: nullcontext())
    opts = settings(tmp_path, "대기 결과.sqlite")
    ctx = SimpleNamespace(config=config(tmp_path, opts), mqtt_password="fixture")
    status, detail = doctor.mqtt_check(ctx)
    require(status != "pass", detail)


def test_late_plc_ack_before_submit(tmp_path):
    box = mqtt_output.Outbox(settings(tmp_path))
    ready = []

    class Delayed(Link):
        async def write(self, words):
            if words[2] == 1 and not ready:
                ready.append(time.monotonic())
                await asyncio.sleep(mqtt_output.LATE_SECONDS + .1)
            await super().write(words)

    async def run():
        cfg = config(tmp_path, box.settings, deadline=3, watchdog=3)
        async with running(cfg, lambda part: passed(part.seq), box, Delayed()) as link:
            await cycle(link, 1)
            assert link.words[2] == 1
            await lower(link)

    [sent] = drain(box, lambda: asyncio.run(run()), 1)
    assert time.monotonic() - ready[0] > mqtt_output.LATE_SECONDS
    require(sent["late"], sent)


def test_early_second_photo_reason(tmp_path, server):
    box = mqtt_output.Outbox(settings(tmp_path))
    image = photo()

    class TwoFrames(gateway.SpoolFrames):
        def arm(self, part):
            super().arm(part)
            spool = collector.Spool(tmp_path)
            assert spool.deliver(spool.armed(), image)
            assert not spool.deliver(spool.armed(), image)
            assert self.ambiguous(part)

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), TwoFrames(tmp_path))
        async with running(config(tmp_path, box.settings), inspect, box) as link:
            await cycle(link, 1)
            assert link.words[2] == 3

    asyncio.run(run())
    [(_, message)] = rows(box)
    assert not server.records and message["verdict"] == "재검"
    require("second_frame" in message["reasons"], message)


def test_crash_after_plc_before_handover(tmp_path):
    """An acknowledged PLC frame is not a durable MES receipt (manual section 4)."""
    import subprocess
    import sys

    opts = settings(tmp_path)
    initial = mqtt_output.Outbox(opts)
    initial.record(1, passed(1), None, "first")
    program = """
import asyncio
import os
from dataclasses import replace
from pathlib import Path
import sys

import gateway
import mqtt_output
from test_review_mqtt_code_2026_12_19 import Link, config, cycle, passed, settings

folder = Path(sys.argv[1])
link = Link()


class Cut(mqtt_output.Outbox):
    def submit(self, trigger, decision, epoch, cycle=None, ready_at=None):
        os._exit(42 if link.words[:3] == [2, 0, 2] and decision.verdict == "불합격" else 43)


async def run():
    box = Cut(settings(folder))
    inspect = lambda part: replace(passed(part.seq), verdict="불합격")
    task = asyncio.create_task(gateway.serve(link, config(folder, box.settings), inspect, publisher=box))
    await cycle(link, 2)
    await task


asyncio.run(run())
"""
    child = subprocess.run([sys.executable, "-c", program, str(tmp_path)], timeout=15)
    assert child.returncode == 42
    restarted = mqtt_output.Outbox(opts)
    [message] = drain(restarted, None, 1)
    assert message["trigger"] == 1 and message["late"] and message["verdict"] == "합격"
