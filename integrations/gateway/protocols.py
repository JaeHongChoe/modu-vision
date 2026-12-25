"""The command words of the PLC and the status words of the gateway (handshake.py) over Modbus TCP and OPC UA."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
from pymodbus.server import ModbusTcpServer
from asyncua import Server, ua

from line_platform import COMMAND_WORDS, IDLE_FRAME

NAMESPACE = "urn:modu:line:v1"
INITIAL = IDLE_FRAME


class ClientTrust:
    """Accept only the certificates the integrator placed in the trust directory.

    An unknown certificate and an expired or not yet valid certificate both fail closed. The
    check uses the cryptography library that asyncua already depends on; it does not call a
    network. asyncua runs it when a session is created (`__call__`), and `PlcSession` runs it
    again when the session is activated.
    """

    def __init__(self, paths):
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding
        self.trusted = {}
        for path in paths:
            certificate = x509.load_pem_x509_certificate(Path(path).read_bytes())
            self.trusted[certificate.public_bytes(Encoding.DER)] = certificate

    def check(self, der):
        from datetime import datetime, timezone
        from asyncua.ua.uaerrors import UaStatusCodeError
        certificate = self.trusted.get(bytes(der))
        if certificate is None:
            raise UaStatusCodeError(ua.StatusCodes.BadSecurityChecksFailed)
        now = datetime.now(timezone.utc)
        if certificate.not_valid_before_utc > now or certificate.not_valid_after_utc < now:
            raise UaStatusCodeError(ua.StatusCodes.BadCertificateTimeInvalid)

    async def __call__(self, certificate, description):
        from cryptography.hazmat.primitives.serialization import Encoding
        self.check(certificate.public_bytes(Encoding.DER))


class PlcSession:
    """asyncua user manager: a session is activated only for the user "plc" with the configured
    password, on a channel signed and encrypted with a trusted, currently valid client certificate.

    asyncua lets any client open an unsecured channel for discovery and, unless stopped here,
    would create and activate a session on it even when no unsecured endpoint is offered. Such
    a channel carries no client certificate, so it is refused. asyncua passes the channel's
    client certificate as `certificate`. (Assigning a function to `Server.user_manager`, as an
    earlier version did, is silently ignored by asyncua.)
    """

    def __init__(self, expected, trust):
        self.expected, self.trust = expected.encode(), trust

    def get_user(self, iserver, username=None, password=None, certificate=None):
        import hmac
        from asyncua.server.user_managers import User, UserRole
        from asyncua.ua.uaerrors import UaStatusCodeError
        if certificate is None or password is None:
            return None
        try:
            self.trust.check(certificate)
        except UaStatusCodeError:
            return None
        given = password.encode() if isinstance(password, str) else bytes(password)
        if username == "plc" and hmac.compare_digest(given, self.expected):
            return User(role=UserRole.User, name="plc")
        return None


class LocalModbus:
    def __init__(self):
        self.device = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * COMMAND_WORDS),
                                          ir=ModbusSequentialDataBlock(1, INITIAL.copy()))

    async def read(self):
        return self.device.getValues(3, 0, COMMAND_WORDS)

    async def write(self, frame):
        self.device.setValues(4, 0, frame)


class RemoteModbus:
    def __init__(self, client):
        self.client = client

    async def read(self):
        reply = await self.client.read_holding_registers(0, count=COMMAND_WORDS, device_id=1)
        if reply.isError():
            raise ConnectionError(str(reply))
        return reply.registers

    async def write(self, frame):
        reply = await self.client.write_registers(COMMAND_WORDS, frame, device_id=1)
        if reply.isError():
            raise ConnectionError(str(reply))


class Opc:
    def __init__(self, command, status):
        self.command, self.status = command, status

    async def read(self):
        return await self.command.read_value()

    async def write(self, frame):
        await self.status.write_value(ua.Variant(frame, ua.VariantType.UInt16))


def configure_secure(server, trusted_clients):
    """Sign and encrypt the OPC UA channel. Called only when both certificate files are set;
    without them the server is the plain, anonymous one for a closed cell network.

    Only Basic256Sha256 with SignAndEncrypt is offered, sessions need the user "plc" with the
    password from MODU_LINE_PLC_PASSWORD (there is no default), and the client certificate must
    be one of trusted_clients (PEM paths) and currently valid. An empty list accepts no client.
    """
    expected = os.environ.get("MODU_LINE_PLC_PASSWORD")
    if not expected:
        raise ValueError("signed and encrypted OPC UA needs MODU_LINE_PLC_PASSWORD in the environment file")
    server.set_security_policy([ua.SecurityPolicyType.Basic256Sha256_SignAndEncrypt])
    server.set_identity_tokens([ua.UserNameIdentityToken])
    trust = ClientTrust(trusted_clients or [])
    # asyncua calls the validator with the client certificate during CreateSession, and the
    # user manager during ActivateSession.
    server.iserver.certificate_validator = trust
    server.iserver.set_user_manager(PlcSession(expected, trust))


@asynccontextmanager
async def transport(mode, host, port, *, certificate=None, private_key=None, trusted_clients=None):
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
        if certificate and private_key:
            configure_secure(server, trusted_clients or [])
            await server.load_certificate(certificate)
            # asyncua names this argument format but the function reads extension.
            await server.load_private_key(private_key, None, "PEM")
        ns = await server.register_namespace(NAMESPACE)
        async def node(name, value):
            return await server.nodes.objects.add_variable(ua.NodeId(name, ns), name,
                                                           ua.Variant(value, ua.VariantType.UInt16))
        command = await node("Command", [0] * COMMAND_WORDS)
        await command.set_writable()
        status = await node("Status", INITIAL)
        async with server:
            yield Opc(command, status)
