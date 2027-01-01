"""Signed and encrypted OPC UA, with certificates generated in the test.

The gateway's OPC UA server, with a certificate and key configured, offers only
Basic256Sha256 SignAndEncrypt and the user "plc" with the password from the environment.
A client certificate must be in the trust list and currently valid. Every refusal below is
checked against a control that differs in one thing only, so the refusal has that cause.
None of these certificates leave the test directory, and none are committed.
"""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import socket

from asyncua import Client, ua
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import pytest

from bound_listeners import listener
from gateway import Config
from linesim import Line, audit
from protocols import COMMAND_WORDS, NAMESPACE, transport

PASSWORD = "plant-secret"


@asynccontextmanager
async def serving(**options):
    with listener() as port:
        async with transport("opcua-server", "127.0.0.1", port, **options) as link:
            yield port, link


def _port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _key_and_cert(path, name, *, not_before=None, not_after=None):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, name),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "modu-line-test"),
    ])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before or now - timedelta(hours=1))
        .not_valid_after(not_after or now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.UniformResourceIdentifier(f"urn:modu:test:{name}")]),
                       critical=False)
        .sign(key, hashes.SHA256())
    )
    path.mkdir(parents=True, exist_ok=True)
    # asyncua 1.1.8 chooses PEM or DER from the file suffix.
    key_path = path / f"{name}-key.pem"
    cert_path = path / f"{name}.pem"
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return key_path, cert_path


@pytest.fixture
def certs(tmp_path):
    now = datetime.now(timezone.utc)
    made = {name: _key_and_cert(tmp_path / "pki", name) for name in ("server", "trusted", "stranger")}
    made["expired"] = _key_and_cert(tmp_path / "pki", "expired", not_before=now - timedelta(days=3),
                                    not_after=now - timedelta(days=1))
    made["future"] = _key_and_cert(tmp_path / "pki", "future", not_before=now + timedelta(days=1),
                                   not_after=now + timedelta(days=3))
    return made


async def _session(port, certs, name="trusted", *, password=PASSWORD, user="plc", secure=True):
    client = Client(f"opc.tcp://127.0.0.1:{port}/modu/", timeout=3)
    if user is not None:
        client.set_user(user)
        client.set_password(password)
    if secure:
        key, cert = certs[name]
        await client.set_security(SecurityPolicyBasic256Sha256, str(cert), str(key),
                                  server_certificate=str(certs["server"][1]),
                                  mode=ua.MessageSecurityMode.SignAndEncrypt)
    await asyncio.wait_for(client.connect(), 10)
    return client


async def _refusal(port, certs, **kw):
    """The exception a connection attempt ends with, or None if a session was created."""
    try:
        client = await _session(port, certs, **kw)
    except Exception as error:  # the cause is pinned by the one-difference control and the type check below
        return error
    await client.disconnect()
    return None


def _status(error):
    return getattr(error, "code", None)


def test_only_a_trusted_current_certificate_with_the_password_gets_a_session(certs, monkeypatch):
    monkeypatch.setenv("MODU_LINE_PLC_PASSWORD", PASSWORD)
    trust = [str(certs[name][1]) for name in ("trusted", "expired", "future")]

    async def body():
        async with serving(certificate=str(certs["server"][1]),
                           private_key=str(certs["server"][0]), trusted_clients=trust) as (port, link):
            # Control: the trusted, current certificate with the right password reads and writes.
            client = await _session(port, certs)
            try:
                ns = await client.get_namespace_index(NAMESPACE)
                await client.get_node(ua.NodeId("Command", ns)).write_value(ua.Variant([7, 1, 1, 1, 1, 1, 1], ua.VariantType.UInt16))
                assert await link.read() == [7, 1, 1, 1, 1, 1, 1]
                await link.write([7, 0, 1, 1, 0] + [0] * 13)
                assert list(await client.get_node(ua.NodeId("Status", ns)).read_value())[:3] == [7, 0, 1]
                endpoints = await client.get_endpoints()
                assert {(e.SecurityPolicyUri.rsplit("#", 1)[-1], e.SecurityMode) for e in endpoints} == {
                    ("Basic256Sha256", ua.MessageSecurityMode.SignAndEncrypt)}
            finally:
                await client.disconnect()

            untrusted = await _refusal(port, certs, name="stranger")
            expired = await _refusal(port, certs, name="expired")
            future = await _refusal(port, certs, name="future")
            wrong_password = await _refusal(port, certs, password="guess")
            wrong_user = await _refusal(port, certs, user="admin")
            anonymous = await _refusal(port, certs, user=None)
            plain = await _refusal(port, certs, secure=False)
        return untrusted, expired, future, wrong_password, wrong_user, anonymous, plain

    untrusted, expired, future, wrong_password, wrong_user, anonymous, plain = asyncio.run(body())
    print("refusals", [type(e).__name__ + ":" + str(_status(e)) for e in
                       (untrusted, expired, future, wrong_password, wrong_user, anonymous, plain)])
    assert _status(untrusted) == ua.StatusCodes.BadSecurityChecksFailed
    assert _status(expired) == ua.StatusCodes.BadCertificateTimeInvalid
    assert _status(future) == ua.StatusCodes.BadCertificateTimeInvalid
    for error in (wrong_password, wrong_user, anonymous):
        assert _status(error) in (ua.StatusCodes.BadUserAccessDenied, ua.StatusCodes.BadIdentityTokenInvalid,
                                  ua.StatusCodes.BadIdentityTokenRejected), repr(error)
    assert plain is not None, "a client without signing and encryption got a session"


def test_an_unsecured_channel_gets_no_session_even_with_the_right_password(certs, monkeypatch):
    """asyncua opens unsecured channels for discovery and would activate a session on one.

    This client speaks the raw services (the library's own client refuses to try), sends the
    right user and password in clear, and then tries to write the command words.
    """
    import os
    monkeypatch.setenv("MODU_LINE_PLC_PASSWORD", PASSWORD)

    async def body():
        async with serving(certificate=str(certs["server"][1]),
                           private_key=str(certs["server"][0]), trusted_clients=[str(certs["trusted"][1])]) as (port, link):
            url = f"opc.tcp://127.0.0.1:{port}/modu/"
            client = Client(url, timeout=3)
            await client.connect_socket()
            try:
                await client.open_secure_channel()
                params = ua.CreateSessionParameters()
                params.ClientNonce = os.urandom(32)
                params.ClientDescription = ua.ApplicationDescription()
                params.ClientDescription.ApplicationUri = "urn:modu:test:probe"
                params.EndpointUrl, params.SessionName = url, "probe"
                params.RequestedSessionTimeout, params.MaxResponseMessageSize = 60000, 0
                await client.uaclient.create_session(params)
                activate = ua.ActivateSessionParameters()
                token = ua.UserNameIdentityToken()
                token.UserName, token.Password, token.PolicyId = "plc", PASSWORD.encode(), "username"
                activate.UserIdentityToken = token
                activate.ClientSignature, activate.UserTokenSignature = ua.SignatureData(), ua.SignatureData()
                refused = None
                try:
                    await client.uaclient.activate_session(activate)
                except ua.UaStatusCodeError as error:
                    refused = error
                written = None
                try:
                    ns = await client.get_namespace_index(NAMESPACE)
                    await client.get_node(ua.NodeId("Command", ns)).write_value(
                        ua.Variant([9] * COMMAND_WORDS, ua.VariantType.UInt16))
                    written = True
                except Exception as error:
                    written = error
            finally:
                client.disconnect_socket()
            return refused, written, await link.read()

    refused, written, command = asyncio.run(body())
    assert _status(refused) == ua.StatusCodes.BadUserAccessDenied
    assert written is not True
    assert command == [0] * COMMAND_WORDS


def test_an_empty_trust_list_accepts_no_client(certs, monkeypatch):
    monkeypatch.setenv("MODU_LINE_PLC_PASSWORD", PASSWORD)

    async def body():
        async with serving(certificate=str(certs["server"][1]),
                           private_key=str(certs["server"][0]), trusted_clients=[]) as (port, _):
            return await _refusal(port, certs)

    assert _status(asyncio.run(body())) == ua.StatusCodes.BadSecurityChecksFailed


def test_signed_mode_does_not_start_without_a_password(certs, monkeypatch):
    monkeypatch.delenv("MODU_LINE_PLC_PASSWORD", raising=False)

    async def body():
        async with transport("opcua-server", "127.0.0.1", _port(), certificate=str(certs["server"][1]),
                           private_key=str(certs["server"][0]), trusted_clients=[str(certs["trusted"][1])]):
            pass

    with pytest.raises(ValueError, match="MODU_LINE_PLC_PASSWORD"):
        asyncio.run(body())


@pytest.mark.parametrize("settings", [
    {"opcua_certificate": "/c.pem", "opcua_key": "/k.pem"},                          # no trust list
    {"opcua_certificate": "/c.pem", "opcua_trust": "/trust"},                        # no key
    {"opcua_trust": "/trust"},                                                       # trust without a server certificate
    {"mode": "modbus-server", "opcua_certificate": "/c.pem", "opcua_key": "/k.pem", "opcua_trust": "/t"},
])
def test_incomplete_signed_settings_are_refused(settings, tmp_path):
    base = {"mode": "opcua-server", "host": "127.0.0.1", "port": 4840, "inference_url": "https://server.invalid/x",
            "spool": str(tmp_path)}
    with pytest.raises(ValueError, match="signed OPC UA"):
        Config(**{**base, **settings})


def test_the_gateway_serves_parts_over_signed_and_encrypted_opc_ua(certs, tmp_path, monkeypatch):
    """The real gateway process with a trust directory, and a PLC client that signs and encrypts."""
    monkeypatch.setenv("MODU_LINE_PLC_PASSWORD", PASSWORD)
    trust = tmp_path / "trust"
    trust.mkdir()
    (trust / "plc.pem").write_bytes(certs["trusted"][1].read_bytes())
    settings = {"opcua_certificate": str(certs["server"][1]), "opcua_key": str(certs["server"][0]),
                "opcua_trust": str(trust)}
    security = {"certificate": str(certs["trusted"][1]), "key": str(certs["trusted"][0]),
                "server_certificate": str(certs["server"][1]), "password": PASSWORD}

    async def body():
        plan = lambda seq: ("pass" if seq % 3 else "reject", "now")  # noqa: E731
        async with Line("opcua-server", tmp_path / "line", plan=plan, settings=settings, plc_security=security, proven=True,
                        watchdog=1.0, deadline=2.0) as line:
            await line.warm(40)
            for seq in range(1, 13):
                await line.ladder.cycle(seq)
            port = line.end.gateway_port
            stranger = await _refusal(port, certs, name="stranger")
            return line.ladder.outputs, audit(line.ladder.outputs, line.stub), stranger, line.gateway.lines()

    outputs, wrong, stranger, log = asyncio.run(body())
    assert wrong == []
    assert [o["output"] for o in outputs] == ["pass" if seq % 3 else "reject" for seq in range(1, 13)]
    assert _status(stranger) == ua.StatusCodes.BadSecurityChecksFailed
    assert not any("Traceback" in line for line in log)
