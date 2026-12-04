"""Two PLC-owned words and one coherent thirteen-word gateway status frame."""
from contextlib import asynccontextmanager
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
from pymodbus.server import ModbusTcpServer
from asyncua import Server, ua

NAMESPACE = "urn:modu:line:v1"
INITIAL = [0, 0, 3, 0, 1] + [0] * 8


class LocalModbus:
    def __init__(self):
        self.device = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0, 0]),
                                          ir=ModbusSequentialDataBlock(1, INITIAL.copy()))

    async def read(self):
        return self.device.getValues(3, 0, 2)

    async def write(self, frame):
        self.device.setValues(4, 0, frame)


class RemoteModbus:
    def __init__(self, client):
        self.client = client

    async def read(self):
        reply = await self.client.read_holding_registers(0, count=2, device_id=1)
        if reply.isError():
            raise ConnectionError(str(reply))
        return reply.registers

    async def write(self, frame):
        reply = await self.client.write_registers(2, frame, device_id=1)
        if reply.isError():
            raise ConnectionError(str(reply))


class Opc:
    def __init__(self, command, status):
        self.command, self.status = command, status

    async def read(self):
        return await self.command.read_value()

    async def write(self, frame):
        await self.status.write_value(ua.Variant(frame, ua.VariantType.UInt16))


@asynccontextmanager
async def transport(mode, host, port):
    if mode == "modbus-client":
        client = AsyncModbusTcpClient(host, port=port, timeout=1, retries=0)
        try:
            if not await client.connect():
                raise ConnectionError("PLC unavailable")
            yield RemoteModbus(client)
        finally:
            client.close()
    elif mode == "modbus-server":
        link = LocalModbus()
        context = ModbusServerContext(devices={1: link.device}, single=False)
        server = ModbusTcpServer(context, address=(host, port))
        await server.serve_forever(background=True)
        try:
            yield link
        finally:
            await server.shutdown()
    else:
        server = Server()
        await server.init()
        server.set_endpoint(f"opc.tcp://{host}:{port}/modu/")
        ns = await server.register_namespace(NAMESPACE)
        async def node(name, value):
            return await server.nodes.objects.add_variable(ua.NodeId(name, ns), name,
                                                           ua.Variant(value, ua.VariantType.UInt16))
        command = await node("Command", [0, 0])
        await command.set_writable()
        status = await node("Status", INITIAL)
        async with server:
            yield Opc(command, status)
