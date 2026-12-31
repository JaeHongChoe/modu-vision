import asyncio
from contextlib import ExitStack, asynccontextmanager, suppress
from dataclasses import replace
import logging
import socket
import threading
import time

from asyncua import Client as UaClient, ua
import pytest
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
from pymodbus.server import ModbusTcpServer
import gateway
from gateway import Config, serve
from line_platform import COMMAND_WORDS, STATUS_WORDS
from bound_listeners import listener
from linesim import MemoryPlc, PlcLink, SERVER_ROLE
from modu_line import Decision
from protocols import transport, NAMESPACE
from test_review_mqtt_code_2026_12_19 import passed


@pytest.mark.parametrize("mode", gateway.MODES)
def test_stop_during_translated_write_cancellation_leaves_link_not_ready(mode, tmp_path, monkeypatch):
    import enip_io

    stop = threading.Event()
    writes = []
    open_link = gateway.open_link
    monkeypatch.setenv("MODU_LINE_KEY", "fixture")
    # The implicit adapter normally lives for the lifetime of the event loop.
    monkeypatch.setattr(enip_io, "_RUNNING", {})

    @asynccontextmanager
    async def delayed_ack(config):
        if writes:
            pytest.fail("reconnected after stop")
        async with open_link(config) as link:
            write = link.write

            async def read():
                return [0, 1, 1, 1, 0, 1, 1, 0, 1]

            async def pending_write(frame):
                await write(frame)
                writes.append(frame)
                if frame != gateway.INITIAL:
                    # The PLC has the frame. Stop before the caller sees the acknowledgement.
                    stop.set()
                    try:
                        await asyncio.Future()
                    except asyncio.CancelledError as error:
                        raise ConnectionError("request cancelled") from error

            link.read, link.write = read, pending_write
            yield link

    monkeypatch.setattr(gateway, "open_link", delayed_ack)

    async def run():
        plc = None if mode in SERVER_ROLE else await MemoryPlc(mode).start()
        stack = ExitStack()
        try:
            host, port = plc.gateway_endpoint() if plc else ("127.0.0.1", stack.enter_context(listener()))
            config = Config(mode, host, port, "https://localhost/infer", spool=str(tmp_path),
                            io_port=stack.enter_context(listener(socket.SOCK_DGRAM)))
            task = asyncio.create_task(gateway.run(config, stop))
            done, _ = await asyncio.wait({task}, timeout=10)
            assert done, "gateway did not stop"
            await task
            assert writes[-2] != gateway.INITIAL and writes[-1] == gateway.INITIAL
            if plc:
                assert await plc.read() == gateway.INITIAL
        finally:
            if plc:
                await plc.stop()
            for adapter in enip_io._RUNNING.values():
                await adapter.stop()
            stack.close()

    asyncio.run(run())


@asynccontextmanager
async def simulation(cfg):
    if cfg.mode == "modbus-client":
        device = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * (COMMAND_WORDS + STATUS_WORDS)))
        plc = ModbusTcpServer(ModbusServerContext(devices={1: device}, single=False), address=(cfg.host, cfg.port))
        await plc.serve_forever(background=True)
        async def write(words):
            device.setValues(3, 0, words)
        async def read():
            return device.getValues(3, COMMAND_WORDS, STATUS_WORDS)
        try:
            async with transport(cfg.mode, cfg.host, cfg.port) as gateway:
                yield gateway, write, read, plc.shutdown
        finally:
            await plc.shutdown()
    else:
        async with transport(cfg.mode, cfg.host, cfg.port) as gateway:
            if cfg.mode == "opcua-server":
                plc = UaClient(f"opc.tcp://{cfg.host}:{cfg.port}/modu/")
                await plc.connect()
                ns = await plc.get_namespace_index(NAMESPACE)
                command = plc.get_node(ua.NodeId("Command", ns))
                async def write(words):
                    await command.write_value(ua.Variant(words, ua.VariantType.UInt16))
                read = plc.get_node(ua.NodeId("Status", ns)).read_value
                disconnect = plc.disconnect
            else:
                plc = AsyncModbusTcpClient(cfg.host, port=cfg.port)
                assert await plc.connect()
                async def write(words):
                    assert not (await plc.write_registers(0, words, device_id=1)).isError()
                async def read():
                    return (await plc.read_input_registers(0, count=STATUS_WORDS, device_id=1)).registers
                async def disconnect():
                    plc.close()
            try:
                yield gateway, write, read, disconnect
            finally:
                with suppress(Exception):
                    await disconnect()


@pytest.mark.parametrize("mode", ["modbus-server", "modbus-client", "opcua-server"])
def test_wire_faults(mode, tmp_path):
    calls = []
    def inspect(part):
        seq = part.seq
        calls.append(seq)
        if seq == 2:
            time.sleep(1.4)
        if seq == 3:
            raise OSError()
        return replace(passed(seq), decision_id="ab" * 16)
    async def run(port):
        cfg = Config(mode, "127.0.0.1", port, "http://localhost/infer", str(tmp_path / "{trigger}.jpg"),
                     deadline=1, watchdog=.6, poll=.02)   # 1 s: a machine that stands for a moment costs no part
        async with simulation(cfg) as (link, write, read, disconnect):
            task = asyncio.create_task(serve(link, cfg, inspect))
            ladder = PlcLink()
            async def scan():   # the PLC: its words out, the gateway's words in
                while True:
                    await write(list(await ladder.read()))
                    await ladder.write(list(await read()))
                    await asyncio.sleep(.01)
            plc = asyncio.create_task(scan())
            async def wait(seq, result, error):
                async with asyncio.timeout(3):
                    while True:
                        frame = await read()
                        if frame[:3] == [seq, 0, result] and frame[4] == error:
                            return
                        await asyncio.sleep(.01)
            try:
                await wait(0, 3, 0)
                ladder.seq = 1
                await wait(1, 1, 0)
                ladder.take()
                ladder.seq = 8  # changed before reset
                await wait(8, 3, 2)
                ladder.seq = 0
                await wait(0, 3, 0)
                assert (await read())[5:13] == [0xabab] * 8
                ladder.seq = 2
                await wait(2, 3, 3)
                await asyncio.sleep(.7)
                await wait(2, 3, 3)  # ignore the late pass
                ladder.seq = 0
                await wait(0, 3, 0)
                ladder.seq = 3
                await wait(3, 3, 4)
                plc.cancel()
                await asyncio.gather(plc, return_exceptions=True)
                await disconnect()
                if mode == "modbus-client":
                    with pytest.raises(Exception):
                        await asyncio.wait_for(asyncio.shield(task), 4)
                    assert task.done()
                else:
                    await asyncio.sleep(.75)
                    async with asyncio.timeout(5):
                        while True:
                            if mode == "modbus-server":
                                status = link.device.getValues(4, 0, STATUS_WORDS)
                            else:
                                status = await link.status.read_value()
                            assert status[1:3] == [0, 3]
                            if status[4] == 1:
                                break
                            await asyncio.sleep(.02)
                assert calls == [1, 2, 3]
            finally:
                for running in (plc, task):
                    running.cancel()
                await asyncio.gather(plc, task, return_exceptions=True)
    async def exercise():
        with listener() as port:
            await run(port)
    asyncio.run(exercise())


def test_a_plc_session_that_timed_out_leaves_one_line_in_the_log(tmp_path):
    """OPC UA: the PLC goes silent for longer than its session lasts, then its connection closes. The library (asyncua
    1.1.8) ends the session, and stumbles over its own clean-up when it closes the connection: no gateway fault."""
    lines, records = [], []

    class Lines(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    class Raw(logging.Handler):
        def emit(self, record):
            records.append((record.name, record.exc_info and record.exc_info[1]))
    raw, shown = Raw(), Lines()
    shown.addFilter(gateway._ProtocolErrorsOnOneLine())
    root = logging.getLogger()

    async def run(port):
        async with transport("opcua-server", "127.0.0.1", port):
            plc = UaClient(f"opc.tcp://127.0.0.1:{port}/modu/")
            plc.session_timeout = 500
            await plc.connect()
            closing = []
            for task in asyncio.all_tasks():     # the client's own sign of life
                if "_monitor_server_loop" in repr(task) or "_renew_channel_loop" in repr(task):
                    task.cancel()
                    closing.append(task)
            assert closing
            async with asyncio.timeout(10):
                while not any("Session timed out" in line for line in lines):
                    await asyncio.sleep(.02)
            await asyncio.sleep(.1)
            plc.uaclient.protocol.transport.abort()
            await asyncio.sleep(.3)
            await asyncio.gather(*closing, return_exceptions=True)
    async def exercise():
        with listener() as port:
            await run(port)
    root.addHandler(raw)      # first: the filter takes the traceback out of the record
    root.addHandler(shown)
    try:
        asyncio.run(exercise())
    finally:
        root.removeHandler(raw)
        root.removeHandler(shown)
    assert [error for name, error in records if isinstance(error, RuntimeError)], (records, lines)   # it still does that
    assert not [line for line in lines if "Traceback" in line], lines
    assert sum("OPC UA session that had timed out" in line for line in lines) == 1, lines


def test_an_error_that_only_looks_like_it_keeps_its_traceback():
    for name, error in (("asyncua.server.binary_server_asyncio", RuntimeError("no running event loop")),
                        ("modu.gateway", RuntimeError("Task cannot await on itself: x"))):
        record = logging.LogRecord(name, logging.ERROR, "", 0, "Unexpected crash", (), (type(error), error, None))
        assert gateway._ProtocolErrorsOnOneLine().filter(record) and record.exc_info and record.levelno == logging.ERROR


def test_invalid_config(tmp_path):
    cfg = Config("opcua-server", "localhost", 4840, "http://localhost/infer", str(tmp_path / "{trigger}.jpg"))
    for changes in [dict(port=0), dict(port=1.5), dict(inference_url="file:///x"), dict(watchdog=.01), dict(image="/tmp/latest.jpg"), dict(image="http://localhost/{trigger}.jpg"), dict(image="{trigger}.jpg"), dict(deadline=float("nan")),
                    dict(spool="/srv/spool"), dict(image=None), dict(image=None, spool="relative/spool"), dict(mode="melsec-4e"),
                    dict(keep_frames=-1), dict(keep_frames=1.5), dict(keep_frames=100001)]:
        with pytest.raises(ValueError):
            replace(cfg, **changes)


def test_photo_file_uses_current_trigger_and_refuses_missing_image(tmp_path):
    from gateway import Inspector, Part, TemplateFrames

    class ClientStub:
        def inspect_bytes(self, data, name, request_id=None, part_id=None, **_):
            assert data == b"camera-image" and name == "41.jpg"
            return Decision("불합격", ["NG"], [], "cd"*16)

    inspector = Inspector(ClientStub(), TemplateFrames(str(tmp_path / "{trigger}.jpg"), .3))
    parts = [Part(seq, f"run-{seq}", time.monotonic() + .3) for seq in (41, 42)]
    for part in parts:
        inspector.arm(part)
    time.sleep(.02)
    (tmp_path / "41.jpg").write_bytes(b"camera-image")
    assert inspector(parts[0]).verdict == "불합격"
    with pytest.raises(TimeoutError):  # a missing photo is awaited until the deadline and never becomes a result
        inspector(parts[1])


def test_frame_folders_keep_only_the_latest_frames(tmp_path):
    """The server keeps every photo; the gateway keeps the latest few for troubleshooting."""
    import os
    from gateway import Part, SpoolFrames
    spool = tmp_path / "spool"
    frames = SpoolFrames(str(spool), keep=3)
    frames.startup()
    for n in range(1, 46):
        part = Part(n, f"run-{n:03d}-{n}", time.monotonic() + 1)
        frames.arm(part)
        frame = spool / f"{part.token}.jpg"
        frame.write_bytes(b"frame")
        os.utime(frame, ns=(n * 10**9, n * 10**9))
        assert frames.take(part)[0] == b"frame"
        frames.acknowledged(part)   # the server has it
        frames.close(part)
    kept = sorted(path.name for path in (spool / "inspected").iterdir())
    # Pruned every 20 parts down to 3, so after 45 parts: 38..40 plus the five since.
    assert kept == [f"run-{n:03d}-{n}.jpg" for n in range(38, 46)]
    every = SpoolFrames(str(tmp_path / "none"), keep=0)
    every.startup()
    part = Part(1, "run-x-1", time.monotonic() + 1)
    every.arm(part)
    (tmp_path / "none" / "run-x-1.jpg").write_bytes(b"frame")
    every.take(part)
    every.acknowledged(part)
    every.close(part)
    assert list((tmp_path / "none" / "inspected").iterdir()) == []
    # One the server does not have stays, whatever the setting says.
    part = Part(2, "run-x-2", time.monotonic() + 1)
    every.arm(part)
    (tmp_path / "none" / "run-x-2.jpg").write_bytes(b"only copy")
    every.take(part)
    every.close(part)
    assert [p.name for p in (tmp_path / "none" / "taken").iterdir()] == ["run-x-2.jpg"]


def test_listener_ports_stay_out_of_the_ephemeral_range():
    """A port picked for a listener a test starts later must not be one that the system can hand to a
    port-0 bind or an outgoing connection in the meantime (a fault proxy once took the gateway's)."""
    import asyncio
    from pathlib import Path
    from linesim import FaultProxy, free_port

    range_file = Path("/proc/sys/net/ipv4/ip_local_port_range")
    floor = int(range_file.read_text().split()[0]) if range_file.exists() else 49152
    ports = {free_port() for _ in range(50)} | {free_port(socket.SOCK_DGRAM) for _ in range(10)}
    if floor > 21000:
        assert all(20000 <= port < floor for port in ports)

    async def own_port():
        proxy = await FaultProxy(0).start()
        port = proxy.port
        await proxy.stop()
        with pytest.raises(OSError, match="own target"):
            await FaultProxy(port).start(port)

    asyncio.run(own_port())
