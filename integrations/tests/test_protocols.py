import asyncio
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
import socket
import time

from asyncua import Client as UaClient, ua
import pytest
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
from pymodbus.server import ModbusTcpServer
from gateway import Config, serve
from modu_line import Decision
from protocols import transport, NAMESPACE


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
    def inspect(seq):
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
    for changes in [dict(port=0), dict(port=1.5), dict(inference_url="file:///x"), dict(watchdog=.01), dict(image="/tmp/latest.jpg"), dict(deadline=float("nan"))]:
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
        def inspect_bytes(self, data, name):
            assert data == b"camera-image" and name == "41.jpg"
            return Decision("불합격", ["NG"], [], "cd"*16)

    camera = ThreadingHTTPServer(("127.0.0.1", 0), Camera)
    thread = Thread(target=camera.serve_forever)
    thread.start()
    try:
        cfg = Config("modbus-server", "localhost", 1502, "http://localhost/infer",
                     f"http://127.0.0.1:{camera.server_port}/parts/{{trigger}}.jpg")
        assert inspect(cfg, ClientStub(), 41).verdict == "불합격"
        with pytest.raises(OSError):
            inspect(cfg, ClientStub(), 42)
        assert received == ["/parts/41.jpg", "/parts/42.jpg"]
    finally:
        camera.shutdown()
        thread.join()
        camera.server_close()
