import asyncio
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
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
from linesim import MemoryPlc, SERVER_ROLE, free_port
from modu_line import Decision
from protocols import transport, NAMESPACE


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
                return 0, 1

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
        try:
            host, port = plc.gateway_endpoint() if plc else (socket.gethostbyname("localhost"), free_port())
            config = Config(mode, host, port, "https://localhost/infer", spool=str(tmp_path),
                            io_port=free_port(socket.SOCK_DGRAM))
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

    asyncio.run(run())


@asynccontextmanager
async def simulation(cfg):
    if cfg.mode == "modbus-client":
        device = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * 15))
        plc = ModbusTcpServer(ModbusServerContext(devices={1: device}, single=False), address=(cfg.host, cfg.port))
        await plc.serve_forever(background=True)
        async def write(seq, beat):
            device.setValues(3, 0, [seq, beat])
        async def read():
            return device.getValues(3, 2, 13)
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
                async def write(seq, beat):
                    await command.write_value(ua.Variant([seq, beat], ua.VariantType.UInt16))
                read = plc.get_node(ua.NodeId("Status", ns)).read_value
                disconnect = plc.disconnect
            else:
                plc = AsyncModbusTcpClient(cfg.host, port=cfg.port)
                assert await plc.connect()
                async def write(seq, beat):
                    assert not (await plc.write_registers(0, [seq, beat], device_id=1)).isError()
                async def read():
                    return (await plc.read_input_registers(0, count=13, device_id=1)).registers
                async def disconnect():
                    plc.close()
            try:
                yield gateway, write, read, disconnect
            finally:
                with suppress(Exception):
                    await disconnect()


@pytest.mark.parametrize("mode", ["modbus-server", "modbus-client", "opcua-server"])
def test_wire_faults(mode, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfg = Config(mode, "127.0.0.1", port, "http://localhost/infer", str(tmp_path / "{trigger}.jpg"),
                 deadline=.2, watchdog=.6, poll=.02)
    calls = []
    def inspect(part):
        seq = part.seq
        calls.append(seq)
        if seq == 2:
            time.sleep(.35)
        if seq == 3:
            raise OSError()
        return Decision("합격", [], [], "ab"*16)
    async def run():
        async with simulation(cfg) as (link, write, read, disconnect):
            task = asyncio.create_task(serve(link, cfg, inspect))
            async def wait(seq, result, error):
                async with asyncio.timeout(3):
                    while True:
                        frame = await read()
                        if frame[:3] == [seq, 0, result] and frame[4] == error:
                            return
                        await asyncio.sleep(.01)
            try:
                await write(0, 1)
                await asyncio.sleep(.05)
                await write(0, 2)
                await wait(0, 3, 0)
                await write(1, 3)
                await wait(1, 1, 0)
                await write(8, 4)  # changed before reset
                await wait(8, 3, 2)
                await write(0, 5)
                await wait(0, 3, 0)
                assert (await read())[5:] == [0xabab] * 8
                await write(2, 6)
                await wait(2, 3, 3)
                await asyncio.sleep(.18)
                await wait(2, 3, 3)  # ignore the late pass
                await write(0, 7)
                await wait(0, 3, 0)
                await write(3, 8)
                await wait(3, 3, 4)
                await disconnect()
                if mode == "modbus-client":
                    with pytest.raises(Exception):
                        await asyncio.wait_for(asyncio.shield(task), 4)
                    assert task.done()
                else:
                    await asyncio.sleep(.75)
                    if mode == "modbus-server":
                        status = link.device.getValues(4, 0, 13)
                    else:
                        status = await link.status.read_value()
                    assert status[1:3] == [0, 3] and status[4] == 1
                assert calls == [1, 2, 3]
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    asyncio.run(run())


def test_invalid_config(tmp_path):
    cfg = Config("opcua-server", "localhost", 4840, "http://localhost/infer", str(tmp_path / "{trigger}.jpg"))
    for changes in [dict(port=0), dict(port=1.5), dict(inference_url="file:///x"), dict(watchdog=.01), dict(image="/tmp/latest.jpg"), dict(deadline=float("nan")),
                    dict(spool="/srv/spool"), dict(image=None), dict(image=None, spool="relative/spool"), dict(mode="melsec-4e"),
                    dict(keep_frames=-1), dict(keep_frames=1.5), dict(keep_frames=100001)]:
        with pytest.raises(ValueError):
            replace(cfg, **changes)


def test_camera_url_uses_current_trigger_and_refuses_missing_image(tmp_path):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from gateway import inspect

    received = []
    class Camera(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(self.path)
            self.send_response(200 if self.path == "/parts/41.jpg" else 404)
            self.end_headers()
            self.wfile.write(b"camera-image")

    class ClientStub:
        def inspect_bytes(self, data, name, request_id=None, part_id=None, **_):
            assert data == b"camera-image" and name == "41.jpg"
            return Decision("불합격", ["NG"], [], "cd"*16)

    camera = ThreadingHTTPServer(("127.0.0.1", 0), Camera)
    thread = Thread(target=camera.serve_forever)
    thread.start()
    try:
        cfg = Config("modbus-server", "localhost", 1502, "http://localhost/infer",
                     f"http://127.0.0.1:{camera.server_port}/parts/{{trigger}}.jpg", deadline=.3)
        assert inspect(cfg, ClientStub(), 41).verdict == "불합격"
        with pytest.raises(OSError):
            inspect(cfg, ClientStub(), 42)
        # a missing photo is polled until the deadline, then refused; it never becomes a result
        assert received[0] == "/parts/41.jpg" and set(received[1:]) == {"/parts/42.jpg"} and len(received) > 2
    finally:
        camera.shutdown()
        thread.join()
        camera.server_close()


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
    every.close(part)
    assert list((tmp_path / "none" / "inspected").iterdir()) == []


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
