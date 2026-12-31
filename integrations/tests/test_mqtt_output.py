"""Only loopback listeners. The broker sees actual MQTT packets over a verified TLS connection."""
import asyncio
from contextlib import asynccontextmanager, closing, nullcontext, suppress
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
import socket
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

import doctor
import gateway
import line_platform
from bound_listeners import bound_socket, hand_over
from linesim import PlcLink, free_port
from modu_line import Decision
import mqtt_output
import windows_service

PASSWORD = "fixture-mqtt"
STAMP = "2026-01-01T00:00:00Z"


def outside(tmp_path):
    """A state folder beside tmp_path: tests use tmp_path as the spool, and the outbox never shares it."""
    state = tmp_path.with_name(tmp_path.name + "-state")
    state.mkdir(exist_ok=True)
    return state


def settings(tmp_path, port=None):
    return dict(host=socket.gethostbyname("localhost"), username="fixture", topic="test/result", port=port or free_port(),
                outbox=str(outside(tmp_path) / "outbox.sqlite"))


def verdict(i):
    """A pass with the facts an inspector vouches for (gateway.missing_fact)."""
    return gateway.Judged("합격", ["OK"], [], f"{i:032x}", f"P{i}", "model", "v1", "criterion", STAMP,
                          capture="test exposure", answer="test answer")


def pending(box):
    with closing(sqlite3.connect(box.path, timeout=10)) as db:   # patient, unlike the gateway on a slow disk
        return db.execute("SELECT sequence FROM pending ORDER BY sequence").fetchall()


async def until(predicate):
    async with asyncio.timeout(10):
        while not predicate():
            await asyncio.sleep(.01)


@pytest.fixture
def broker(tmp_path, monkeypatch):
    Broker = pytest.importorskip("amqtt.broker").Broker
    from amqtt.mqtt.protocol.handler import ProtocolHandler
    from amqtt.mqtt.puback import PubackPacket
    from test_doctor import _authority, _leaf

    # Before the broker starts, connections must fail, but nobody else may take its address.
    sock = bound_socket()
    config = settings(tmp_path, sock.getsockname()[1])
    ca = _authority(tmp_path, "authority")
    cert, key = _leaf(tmp_path, "broker", ca)
    config["ca"] = str(tmp_path / "authority.pem")
    listener = dict(type="tcp", bind=f'{config["host"]}:{config["port"]}', ssl=True,
                    certfile=str(cert), keyfile=str(key))
    monkeypatch.setenv("MODU_LINE_MQTT_PASSWORD", PASSWORD)
    state = SimpleNamespace(config=config, messages=[], received=[], arrived=[], hold=None, lose=False)
    publish = ProtocolHandler.handle_publish
    send = ProtocolHandler._send_packet

    async def authenticate(self, session, listener):
        return session.username == config["username"] and session.password == PASSWORD

    async def receive(self, packet):
        # Read the committed row independently at the moment the broker sees the message.
        with sqlite3.connect(config["outbox"]) as db:
            rows = db.execute("SELECT sequence FROM pending ORDER BY sequence").fetchall()
        db.close()
        state.received.append((packet.topic_name, packet.qos, packet.retain_flag, rows))
        state.arrived.append(datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3])
        state.messages.append(json.loads(packet.data))
        await publish(self, packet)

    async def transmit(self, packet, *args, **kwargs):
        if isinstance(packet, PubackPacket):
            if state.hold:
                await state.hold.wait()
            if state.lose:
                state.lose = False
                await self.writer.close()
                return
        await send(self, packet, *args, **kwargs)

    monkeypatch.setattr(Broker, "_authenticate", authenticate)
    monkeypatch.setattr(ProtocolHandler, "handle_publish", receive)
    monkeypatch.setattr(ProtocolHandler, "_send_packet", transmit)

    @asynccontextmanager
    async def running():
        nonlocal sock
        if sock.fileno() == -1:  # a new commissioning after an earlier shutdown
            sock = bound_socket()
            config["port"] = sock.getsockname()[1]
            listener["bind"] = f'{config["host"]}:{config["port"]}'
        server = Broker({"listeners": {"default": listener}, "plugins": {}})
        with hand_over(sock):
            await server.start()
        try:
            yield
        finally:
            if state.hold:
                state.hold.set()
            await server.shutdown()

    state.running = running
    try:
        yield state
    finally:
        sock.close()


def test_broker_down_and_restart_fifo(broker):
    async def exercise():
        # The listener is not up yet. Commit two results and retire this process.
        with mqtt_output.Outbox(broker.config) as first:
            for i in (1, 2):
                first.record(i, verdict(i), first.epoch)
            assert pending(first) == [(1,), (2,)] and not broker.messages
        async with broker.running():
            with mqtt_output.Outbox(broker.config) as box:
                await until(lambda: not pending(box))
                box.record(3, verdict(3), box.epoch)
                await until(lambda: not pending(box))
                assert [m["sequence"] for m in broker.messages] == [1, 2, 3]
                assert [m["late"] for m in broker.messages] == [True, True, False]
                assert [m["time"] for m in broker.messages] == [STAMP] * 3
                for i, (topic, qos, retained, rows) in enumerate(broker.received, 1):
                    assert (topic, qos, retained) == (broker.config["topic"], 1, False)
                    assert rows[0] == (i,)
                assert broker.messages[-1] == dict(sequence=3, partId="P3", trigger=3, cycle=None,
                                                  decisionId=f"{3:032x}", verdict="합격", reasons=["OK"],
                                                  modelId="model", modelVersion="v1", policyVersion="criterion",
                                                  time=STAMP, late=False, stream=box.stream, missed=0)
                assert {m["stream"] for m in broker.messages} == {box.stream}

    asyncio.run(exercise())


def test_lost_puback_reconnect_duplicate_stays_late_and_in_order(broker):
    async def exercise():
        async with broker.running():
            with mqtt_output.Outbox(broker.config) as box:
                await until(lambda: box.epoch)
                broker.lose = True
                broker.hold = asyncio.Event()
                box.record(1, verdict(1), box.epoch)
                await until(lambda: broker.messages)
                box.record(2, verdict(2), box.epoch)
                broker.hold.set()
                await until(lambda: not pending(box))
                assert [m["sequence"] for m in broker.messages] == [1, 1, 2]
                first, duplicate, second = broker.messages
                assert not first["late"] and duplicate == dict(first, late=True)
                assert second["late"] and second["time"] == STAMP

    asyncio.run(exercise())


def test_slow_broker_never_gates_the_plc(broker, tmp_path):
    async def exercise():
        link = PlcLink()
        cfg = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path),
                             poll=.01, watchdog=.5, deadline=.5, mqtt=broker.config)
        async with broker.running():
            with mqtt_output.Outbox(cfg.mqtt) as box:
                await until(lambda: box.epoch)
                broker.hold = asyncio.Event()
                task = asyncio.create_task(gateway.serve(link, cfg, lambda part: verdict(part.seq), publisher=box))
                try:
                    for i in (1, 2):
                        link.seq = 0
                        await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
                        link.seq = i
                        await until(lambda: link.words[:3] == [i, 0, 1])
                        link.take()
                        await until(lambda: len(pending(box)) == i)
                    await until(lambda: broker.messages)
                    assert len(broker.messages) == 1 and pending(box) == [(1,), (2,)]
                    broker.hold.set()
                    await until(lambda: not pending(box))
                    assert [m["sequence"] for m in broker.messages] == [1, 2]
                finally:
                    broker.hold.set()
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    asyncio.run(exercise())


def test_doctor_verifies_broker_certificate_hostname_and_authentication(broker):
    async def probe(config, password=PASSWORD):
        ctx = SimpleNamespace(config=SimpleNamespace(mqtt=config), mqtt_password=password)
        result = await asyncio.to_thread(doctor.mqtt_check, ctx)
        assert PASSWORD not in str(result)
        return result[0]

    async def exercise():
        async with broker.running():
            assert await probe(broker.config) == "pass"
            assert await probe(broker.config, "wrong") == "fail"
            assert await probe({k: v for k, v in broker.config.items() if k != "ca"}) == "fail"
            assert await probe(dict(broker.config, host="localhost",
                                    outbox=broker.config["outbox"] + ".other")) == "fail"
            assert not broker.messages

    asyncio.run(exercise())


@pytest.mark.parametrize("windows", [True, pytest.param(False, marks=pytest.mark.skipif(
    os.name == "nt", reason="POSIX file modes: chmod(0o600) changes nothing on Windows"))])
def test_mqtt_transport_and_secret_rules(tmp_path, monkeypatch, windows):
    from test_windows import fake_acl
    monkeypatch.setattr(line_platform, "WINDOWS", windows)
    monkeypatch.setattr(line_platform, "_powershell", fake_acl(line_platform.GATEWAY))
    config = settings(tmp_path)
    ctx = doctor.Context(tmp_path / "site.toml", key_file=tmp_path / "key.env")
    ctx.config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path), mqtt=config)
    ctx.key_file.write_text("MODU_LINE_KEY=fixture\n", encoding="utf-8")
    ctx.key_file.chmod(0o600)
    assert doctor.key_file_check(ctx)[0] == "fail"
    ctx.key_file.write_text(f"MODU_LINE_KEY=fixture\nMODU_LINE_MQTT_PASSWORD={PASSWORD}\n", encoding="utf-8")
    assert doctor.key_file_check(ctx)[0] == "pass" and ctx.mqtt_password == PASSWORD
    with pytest.raises(ValueError):
        mqtt_output.validate(dict(config, password="inline"))
    config["insecure"] = True
    if windows:
        with pytest.raises(ValueError, match="TLS"):
            mqtt_output.validate(config)
        monkeypatch.setenv("MODU_LINE_MQTT_PASSWORD", "stale")
        monkeypatch.setenv("MODU_LINE_KEY", "stale")
        monkeypatch.setenv("MODU_LINE_PLC_PASSWORD", "stale")
        windows_service.load_environment("gateway", tmp_path)
        assert os.environ["MODU_LINE_MQTT_PASSWORD"] == PASSWORD
        ctx.key_file.write_text("MODU_LINE_KEY=fixture\n", encoding="utf-8")
        windows_service.load_environment("gateway", tmp_path)
        assert "MODU_LINE_MQTT_PASSWORD" not in os.environ
    else:
        mqtt_output.validate(config)
        monkeypatch.setattr(doctor, "CHECKS", [])
        monkeypatch.setattr(doctor, "mqtt_check", lambda ctx: ("pass", "ok"))
        rows, failed = doctor.run(ctx)
        assert not failed and ("mqtt-tls", "warn") in [row[:2] for row in rows]
        ctx.key_file.chmod(0o644)
        assert doctor.key_file_check(ctx)[0] == "fail" and ctx.mqtt_password is None


def test_outbox_never_retargets_old_messages_or_sends_an_unidentified_pass(tmp_path):
    config = settings(tmp_path)
    box = mqtt_output.Outbox(config)
    with pytest.raises(ValueError):
        box.record(3, Decision("합격", [], [], "aa" * 16), None)
    assert not pending(box)
    box.record(3, Decision("재검", ["code_conflict"], [], "ab" * 16, model_id="model", policy_version="rule"), None)
    with box._db() as db:
        payload = json.loads(db.execute("SELECT payload FROM pending").fetchone()[0])
    assert payload["partId"] is None and payload["reasons"] == ["code_conflict"] and payload["verdict"] == "재검"
    # Another recipient never gets the old rows: it has its own queue and stream beside the first (RL12).
    other = mqtt_output.Outbox(dict(config, topic="other"))
    assert other.path != box.path and other.stream != box.stream and not pending(other)
    assert len(pending(box)) == 1
    again = mqtt_output.Outbox(config)
    assert again.path == box.path and again.stream == box.stream and len(pending(again)) == 1


def test_doctor_warns_about_rows_left_for_an_earlier_recipient(tmp_path, monkeypatch):
    status = tmp_path / "gateway.json"
    monkeypatch.setattr(mqtt_output, "connection", lambda *a: nullcontext())
    ctx = SimpleNamespace(config=SimpleNamespace(mqtt=settings(tmp_path), status_file=str(status)),
                          mqtt_password="fixture", now=time.time)
    for left, expected in ((0, "pass"), (2, "warn")):
        status.write_text(json.dumps({"updatedAt": time.time(), "mqtt": {"lost": 0, "otherRecipients": left}}),
                          encoding="utf-8")
        found, detail = doctor.mqtt_check(ctx)
        assert found == expected, detail
    status.write_text('{"updatedAt": ', encoding="utf-8")   # what it says about lost notifications is not known then
    found, detail = doctor.mqtt_check(ctx)
    assert found == "warn" and "확인 필요: 게이트웨이의 상태 파일을 읽지 못했습니다(" in detail


def test_windows_mqtt_paths_checked_before_opening_the_queue(tmp_path, monkeypatch):
    config = dict(settings(tmp_path), ca=str(tmp_path / "ca.pem"))
    monkeypatch.setattr(line_platform, "WINDOWS", True)
    checked = []
    monkeypatch.setattr(line_platform, "require", lambda path, *a, **kw: checked.append(str(path)))
    monkeypatch.setattr(line_platform, "require_output", lambda path, *a: checked.append(str(path)))
    line_platform.require_mqtt(config)
    assert config["ca"] in checked
    assert all(config["outbox"] + suffix in checked for suffix in ("", "-journal", "-wal", "-shm"))
    path = tmp_path / "site.toml"
    path.write_text(f"""inference_url = "https://localhost/infer"
[mqtt]
host = "localhost"
username = "fixture"
topic = "fixture"
outbox = '{config["outbox"]}'
insecure = true
""", encoding="utf-8")
    with pytest.raises(ValueError, match="TLS"):
        line_platform.require_collector_site(tmp_path)


# ------------------------------------------------------------------ outbox off the PLC cycle


async def answer(link, trigger, seconds=10):
    link.take()
    link.seq = 0
    await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
    raised = time.monotonic()
    link.seq = trigger
    async with asyncio.timeout(seconds):
        while not (link.words[:2] == [trigger, 0] and link.words[2] in (1, 2, 3)):
            await asyncio.sleep(.002)
    return time.monotonic() - raised


def stored(box):
    with closing(sqlite3.connect(box.path, timeout=10)) as db:   # patient, unlike the gateway on a slow disk
        return [(epoch, json.loads(payload)) for epoch, payload in
                db.execute("SELECT epoch, payload FROM pending ORDER BY sequence")]


def site(tmp_path, **timing):
    values = dict(poll=.01, watchdog=.5, deadline=.5) | timing
    return gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path),
                          mqtt=settings(tmp_path), **values)


def test_outbox_stalled_for_seconds_never_delays_the_plc(tmp_path):
    """The disk under the outbox stops for 4 s. Three parts are answered on time, the status frame
    keeps its tick, and the three notifications are stored afterwards in order, marked late. When the machine itself
    stands, a thread that waits for no disk stands as well: that time is not the outbox's."""
    gate, stood = threading.Event(), [0.0]

    def look():
        last = time.monotonic()
        while not gate.wait(.005):
            now = time.monotonic()
            stood[0], last = max(stood[0], now - last - .005), now

    class StalledDisk(mqtt_output.Outbox):
        def record(self, *args, **kwargs):
            gate.wait(10)
            return super().record(*args, **kwargs)

    async def exercise():
        link = PlcLink()
        cfg = site(tmp_path)
        box = StalledDisk(cfg.mqtt)
        # As if the sender were connected: only the lateness rule can keep these rows from looking current.
        box.epoch = "connected"
        task = asyncio.create_task(gateway.serve(link, cfg, lambda part: verdict(part.seq), publisher=box))
        try:
            began = time.monotonic()
            threading.Thread(target=look, daemon=True).start()
            times = [await answer(link, i) for i in (1, 2, 3)]
            await asyncio.sleep(max(0, 4 - (time.monotonic() - began)))
            stalled = [t for t, _ in link.writes if t >= began]
            gap = max(b - a for a, b in zip(stalled, stalled[1:]))
            assert not stored(box), "nothing could be stored while the disk was stalled"
            assert max(times) - stood[0] < .3 and gap - stood[0] < .25, (times, gap, stood)
            gate.set()
            link.take()
            await until(lambda: len(stored(box)) == 3)
        finally:
            gate.set()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        rows = stored(box)
        assert [p["trigger"] for _, p in rows] == [1, 2, 3]
        assert all(epoch is None for epoch, _ in rows), "stored seconds after the verdict: late"
        assert box.status()["lost"] == 0

    asyncio.run(exercise())


def test_every_outcome_is_notified_with_its_cycle(tmp_path):
    """A pass and a later deadline for the same part number: the later one is a recheck from another
    cycle, so for this part number the latest message is not a pass."""

    class Inspect:
        def __call__(self, part):
            part.identity = "X"
            if part.seq == 2:
                time.sleep(.6)
            return replace(verdict(part.seq), part_id="X", echoed_part_id="X")

    async def exercise():
        link = PlcLink()
        cfg = site(tmp_path, deadline=.3)
        box = mqtt_output.Outbox(cfg.mqtt)
        task = asyncio.create_task(gateway.serve(link, cfg, Inspect(), publisher=box))
        try:
            await answer(link, 1)
            await answer(link, 2)
            await until(lambda: len(stored(box)) == 2)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        first, second = (p for _, p in stored(box))
        assert (first["partId"], first["verdict"]) == ("X", "합격")
        assert (second["partId"], second["verdict"], second["reasons"]) == ("X", "재검", ["deadline"])
        assert first["cycle"] and second["cycle"] and first["cycle"] != second["cycle"]

    asyncio.run(exercise())


def test_a_result_frame_that_never_reached_the_plc_is_not_ready(tmp_path):
    """The PLC write carrying the pass fails: the link is lost and the notification for that part is
    'not ready', never the pass."""

    async def exercise():
        class Lossy(PlcLink):
            async def write(self, words):
                if words[:3] == [1, 0, 1]:
                    raise ConnectionError("PLC write lost")
                await super().write(words)

        link = Lossy()
        cfg = site(tmp_path)
        box = mqtt_output.Outbox(cfg.mqtt)
        task = asyncio.create_task(gateway.serve(link, cfg, lambda part: verdict(part.seq), publisher=box))
        link.seq = 0
        await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
        link.seq = 1
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(task, 10)
        await until(lambda: len(stored(box)) == 1)
        (_, payload), = stored(box)
        assert (payload["trigger"], payload["verdict"], payload["reasons"]) == (1, "준비 안 됨", ["plc_sync"])
        assert payload["decisionId"] is None

    asyncio.run(exercise())


def test_unarmed_trigger_is_notified(tmp_path):
    async def exercise():
        link = PlcLink()
        link.seq = 9  # already raised when the gateway starts
        cfg = site(tmp_path)
        box = mqtt_output.Outbox(cfg.mqtt)
        task = asyncio.create_task(gateway.serve(link, cfg, lambda part: verdict(part.seq), publisher=box))
        try:
            await until(lambda: len(stored(box)) == 1)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        (_, payload), = stored(box)
        assert (payload["trigger"], payload["verdict"], payload["reasons"]) == (9, "재검", ["not_armed"])
        # Without part codes the trigger is the part: this recheck supersedes an earlier pass for part 9.
        assert payload["partId"] == "9"

    asyncio.run(exercise())


def test_lost_notification_is_counted_announced_and_reported(tmp_path, monkeypatch):
    """Storing fails for longer than the bounded retries: the loss is counted, logged, shown in the
    gateway health and by the doctor, and the next stored message says one was missed."""
    monkeypatch.setattr(mqtt_output, "BUSY_SECONDS", .05)
    monkeypatch.setattr(line_platform, "WINDOWS", False)  # the ACL rules have their own tests
    box = mqtt_output.Outbox(settings(tmp_path))
    other = sqlite3.connect(box.path, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    try:
        box.submit(1, verdict(1), None)
        deadline = time.monotonic() + 10
        while box.status()["lost"] != 1 and time.monotonic() < deadline:
            time.sleep(.01)
    finally:
        other.execute("COMMIT")
        other.close()
    monkeypatch.setattr(mqtt_output, "BUSY_SECONDS", 2.0)  # storing works again
    assert box.status()["lost"] == 1 and not stored(box)
    box.submit(2, verdict(2), None)
    deadline = time.monotonic() + 10
    while not stored(box) and time.monotonic() < deadline:
        time.sleep(.01)
    (_, payload), = stored(box)
    assert (payload["trigger"], payload["missed"]) == (2, 1)

    status_file = tmp_path / "status.json"
    health = gateway.Health(str(status_file), "modbus-server")
    health.update(mqtt=box.status())
    health.flush(force=True)
    assert health.file.wait(10)
    monkeypatch.setattr(mqtt_output, "connection", lambda *args: nullcontext())
    cfg = SimpleNamespace(mqtt=box.settings, status_file=str(status_file))
    ctx = SimpleNamespace(config=cfg, mqtt_password=PASSWORD, now=time.time)
    status, detail = doctor.mqtt_check(ctx)
    assert status == "warn" and "1건" in detail


def test_unavailable_outbox_counts_every_notification(tmp_path):
    stand_in = mqtt_output.Unavailable(OSError("disk"))
    stand_in.submit(1, verdict(1), None)
    stand_in.submit(2, verdict(2), None)
    assert stand_in.status()["lost"] == 2 and stand_in.status()["unavailable"]


def test_record_refuses_a_pass_whose_echo_differs(tmp_path):
    box = mqtt_output.Outbox(settings(tmp_path))
    echoed_other = Decision("합격", [], [], "ae" * 16, "A", "model", "v1", "criterion", STAMP, "B")
    with pytest.raises(ValueError):
        box.record(1, echoed_other, None)
    assert not stored(box)


def test_commissioning_rows_keep_their_topic_and_marker_through_replay(broker):
    """A commissioning run's notifications never reach the production topic, even when they are sent later by
    the same outbox in production mode; production numbering has no gaps for them."""
    run = "0123456789abcdef"

    async def exercise():
        with mqtt_output.Outbox(broker.config) as production:
            production.record(1, verdict(1), production.epoch)
        with mqtt_output.Outbox(broker.config, run) as trial:
            for i in (2, 3):
                trial.record(i, verdict(i), trial.epoch)
        with mqtt_output.Outbox(broker.config) as production:
            production.record(4, verdict(4), production.epoch)
        async with broker.running():
            with mqtt_output.Outbox(broker.config) as box:  # back in production, the stored rows go out now
                await until(lambda: not pending(box))
        topics = [topic for topic, *_ in broker.received]
        commissioning = mqtt_output.commissioning_topic(broker.config["topic"])
        assert topics == [broker.config["topic"], commissioning, commissioning, broker.config["topic"]]
        assert [(m["trigger"], m["sequence"]) for m in broker.messages] == [(1, 1), (2, 1), (3, 2), (4, 2)]
        for message, topic in zip(broker.messages, topics):
            if topic == commissioning:
                assert message["commissioning"] is True and message["run"] == run
            else:
                assert "commissioning" not in message and "run" not in message

    asyncio.run(exercise())


def test_outbox_from_before_channels_keeps_its_numbering(tmp_path):
    """Rows stored by the previous version are sent in production with their sequence; new rows continue above."""
    config = settings(tmp_path)
    with sqlite3.connect(config["outbox"]) as db:
        db.execute("CREATE TABLE pending (sequence INTEGER PRIMARY KEY AUTOINCREMENT, epoch TEXT, payload TEXT NOT NULL)")
        for _ in range(3):
            db.execute("INSERT INTO pending(epoch,payload) VALUES (NULL, '{}')")
        db.execute("DELETE FROM pending WHERE sequence < 3")
    db.close()
    box = mqtt_output.Outbox(config)
    box.record(4, verdict(4), None)
    with box._db() as db:
        rows = db.execute("SELECT sequence, channel, number FROM pending ORDER BY sequence").fetchall()
    assert rows == [(3, None, None), (4, "production", 4)]


def test_sdk_commissioning_requests_name_the_run_and_need_its_confirmation(tmp_path):
    from linesim import InferenceStub
    from modu_line import Client

    run = "0123456789abcdef"
    stub = InferenceStub().start()
    try:
        client = Client(stub.url, "key", retries=0, commissioning=run)
        photo = b"modu-test part=1 token=t want=pass"
        closed = client.inspect_bytes(photo, request_id="k1")
        assert (closed.verdict, closed.reasons) == ("재검", ["commissioning_closed"])
        assert client.commissioning_window(run, 60)["open"] is True
        assert client.inspect_bytes(photo, request_id="k2").verdict == "합격"
        assert stub.records[-1]["commissioning"] == run
        assert client.commissioning_window(run, 0)["open"] is False
        # A server that does not confirm the run (an older one) recorded it as production: never a verdict.
        stub.window = run
        original = stub.server.RequestHandlerClass.do_POST

        def forget(handler):
            handler.path = handler.path.replace("commissioningRun=", "ignored=")
            return original(handler)
        stub.server.RequestHandlerClass.do_POST = forget
        unconfirmed = client.inspect_bytes(photo, request_id="k3")
        assert (unconfirmed.verdict, unconfirmed.reasons) == ("재검", ["commissioning_unconfirmed"])
    finally:
        stub.stop()
    with pytest.raises(ValueError):
        Client("https://example.invalid/api/v2/projects/p/models/m/infer", "key", commissioning="not-a-run")


def test_windows_service_takes_the_run_only_from_start_arguments():
    assert windows_service.start_arguments(1, ["ModuLine"]) is None
    assert windows_service.start_arguments(3, ["ModuLine", "--commissioning", "0123456789abcdef"]) == "0123456789abcdef"
    with pytest.raises(ValueError):
        windows_service.start_arguments(2, ["ModuLine", "--other"])
    with pytest.raises(ValueError):
        gateway.commissioning_run("../../etc")
    assert gateway.commissioning_run("") is None
