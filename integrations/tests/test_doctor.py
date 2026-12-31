"""The commissioning doctor against a healthy line and against each unhealthy state.

Everything runs on loopback: an HTTPS stub with certificates generated here (trusted,
expired, expiring, wrong name, unknown issuer) that answers like the line server, the PLC
simulators, the real gateway process, and, where the tools are installed, the fake GigE
camera and an RTSP server. One test sends the doctor's line-key request to the real team
server application, so the stub's answers are the server's answers.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
import pytest

import doctor
from doctor import Context, run
import gateway
from linesim import Line, MemoryPlc
import receipts
import refusals

DOCTOR = Path(doctor.__file__).resolve()
PROJECT = "0123abcd"
LINE_PATH = f"/api/v2/projects/{PROJECT}/models/operating/infer"
KEY = "line-key-under-test-7f3a"
CLIENT_MODES = ("modbus-client", "melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip")
SERVER_MODES = ("modbus-server", "opcua-server", "ethernet-ip-io")


# --------------------------------------------------------------------------- certificates

def _name(common):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common)])


def _save(folder, name, key, certificate):
    cert_path, key_path = folder / f"{name}.pem", folder / f"{name}-key.pem"
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_path, key_path


def _authority(folder, name):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(_name(name)).issuer_name(_name(name))
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=3650))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                   .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False,
                                                key_encipherment=False, data_encipherment=False,
                                                key_agreement=False, key_cert_sign=True, crl_sign=True,
                                                encipher_only=False, decipher_only=False), critical=True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                   .sign(key, hashes.SHA256()))
    _save(folder, name, key, certificate)
    return key, certificate


def _leaf(folder, name, authority, *, days=400, expired=False, dns=None):
    ca_key, ca = authority
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    start, end = (now - timedelta(days=30), now - timedelta(days=1)) if expired else (now - timedelta(hours=1),
                                                                                         now + timedelta(days=days))
    names = [x509.DNSName(dns)] if dns else [x509.IPAddress(__import__("ipaddress").ip_address("127.0.0.1"))]
    certificate = (x509.CertificateBuilder().subject_name(_name(name)).issuer_name(ca.subject)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(start).not_valid_after(end)
                   .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                   .add_extension(x509.SubjectAlternativeName(names), critical=False)
                   .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                   .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
                                  critical=False)
                   .sign(ca_key, hashes.SHA256()))
    return _save(folder, name, key, certificate)


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pki")
    site_ca = _authority(folder, "site-ca")
    other_ca = _authority(folder, "other-ca")
    return {
        "ca": folder / "site-ca.pem",
        "good": _leaf(folder, "good", site_ca),
        "expired": _leaf(folder, "expired", site_ca, expired=True),
        "soon": _leaf(folder, "soon", site_ca, days=10),
        "wrong-name": _leaf(folder, "wrong-name", site_ca, dns="other-server.invalid"),
        "unknown-issuer": _leaf(folder, "unknown-issuer", other_ca),
    }


# --------------------------------------------------------------------------- line server stub

class LineServer:
    """Answers the doctor's request the way the team server does (see the contract test below)."""

    def __init__(self, certificate=None, *, skew=0.0):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def date_time_string(self, timestamp=None):
                return formatdate(time.time() + outer.skew, usegmt=True)

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.requests += 1
                key = self.headers.get("Authorization", "")[len("Bearer "):]
                if self.path != LINE_PATH:
                    status, extra = 401, {"X-Session-End": "missing"}
                else:
                    status, extra = {KEY: 422, "busy-key": 429}.get(key, 401), {}
                self.send_response(status)
                for name, value in extra.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.skew, self.requests = skew, 0
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.handle_error = lambda request, address: None  # clients that hang up after the answer
        self.scheme = "http"
        if certificate is not None:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*certificate)
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
            self.scheme = "https"
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path=LINE_PATH):
        return f"{self.scheme}://127.0.0.1:{self.port}{path}"

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def servers():
    started = []

    def start(*args, **kwargs):
        server = LineServer(*args, **kwargs)
        started.append(server)
        return server
    yield start
    for server in started:
        server.stop()


# --------------------------------------------------------------------------- the line PC

class Background:
    """An event loop in a thread for the PLC simulator, so the doctor can run its own."""

    def __enter__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        return self

    def run(self, coroutine, timeout=10):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()


class Plc:
    def __init__(self, mode):
        self.mode = mode

    def __enter__(self):
        self.background = Background().__enter__()
        self.end = self.background.run(MemoryPlc(self.mode).start())
        return self

    def endpoint(self):
        return self.end.gateway_endpoint()

    def write(self, seq, beat):
        self.background.run(self.end.write(seq, beat))

    def __exit__(self, *exc):
        self.background.run(self.end.stop())
        self.background.__exit__(*exc)


def free_port(kind="tcp"):
    from linesim import free_port as unused_port
    return unused_port(socket.SOCK_STREAM if kind == "tcp" else socket.SOCK_DGRAM)


def toml(values):
    lines, tables = [], []
    for name, value in values.items():
        if isinstance(value, dict):
            tables.append((name, value))
        elif value is not None:
            lines.append(f"{name} = {json.dumps(value)}")
    for name, table in tables:
        lines.append(f"[{name}]")
        lines += [f"{key} = {json.dumps(value)}" for key, value in table.items() if value is not None]
    return "\n".join(lines) + "\n"


def secret_permissions(path, mode):
    if os.name != "nt":
        path.chmod(mode)
        return
    import line_platform
    reader = line_platform.COLLECTOR if path.name in ("camera.env", "elsewhere.env") else line_platform.GATEWAY
    grants = ["*S-1-5-32-544:F", f"*{reader}:R"]
    subprocess.run(["icacls", str(path), "/setowner", "*S-1-5-32-544"], check=True)
    if mode & 0o077:
        grants.append("*S-1-1-0:R")
    subprocess.run(["icacls", str(path), "/reset"], check=True)
    subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", *grants], check=True)


class Site:
    """The files an integrator writes on the line PC, healthy until a test breaks one thing."""

    def __init__(self, folder, url, *, ca=None, mode="melsec-3e", host="127.0.0.1", port=1):
        self.folder = Path(folder)
        self.spool = self.folder / "spool"
        self.spool.mkdir(exist_ok=True)
        self.gateway_status = self.folder / "gateway-status.json"
        self.collector_status = self.folder / "collector-status.json"
        self.settings = {"mode": mode, "host": host, "port": port, "inference_url": url, "certificate": ca and str(ca),
                         "spool": str(self.spool), "status_file": str(self.gateway_status), "watchdog": 2}
        self.camera = {"spool": str(self.spool), "status_file": str(self.collector_status),
                       "camera": {"kind": "rtsp", "settle_s": .5, "url": "rtsp://127.0.0.1:9/cam"}}
        self.key = self.folder / "key.env"
        self.key.write_text(f"# line key\nMODU_LINE_KEY={KEY}\n", encoding="utf-8")
        secret_permissions(self.key, 0o600)
        self.bin = self.folder / "bin"
        self.bin.mkdir(exist_ok=True)
        self.decoder = sys.executable
        if os.name == "nt":
            self.decoder = str(self.bin / "ffmpeg.exe")
            Path(self.decoder).touch()
            self.camera["camera"]["ffmpeg"] = self.decoder
        self.ntp(True)
        self.service("inactive")
        self.running = {}
        self.collector(camera="up")

    def ntp(self, synchronized):
        if os.name == "nt":
            return
        script = self.bin / "timedatectl"
        script.write_text(f"#!/bin/sh\necho {'yes' if synchronized else 'no'}\n", encoding="utf-8")
        script.chmod(0o755)

    def service(self, state):
        """What the service manager says of both services. Windows is asked itself: they are not installed there."""
        if os.name != "nt":
            script = self.bin / "systemctl"
            script.write_text(f"#!/bin/sh\n{f'echo {state}' if state else 'exit 1'}\n", encoding="utf-8")
            script.chmod(0o755)

    def collector(self, *, age=0.0, **values):
        data = {"camera": "up", "kind": "ffmpeg", "trigger": "free", "lastError": None, "frames": 120,
                "delivered": 4, "updatedAt": time.time() - age, **values}
        self._status(self.collector_status, data, age)

    def gateway(self, *, age=0.0, **values):
        data = {"mode": self.settings["mode"], "connected": True, "linkError": None, "heartbeatAge": .1,
                "updatedAt": time.time() - age, **values}
        self._status(self.gateway_status, data, age)

    def _status(self, path, data, age):
        path.write_text(json.dumps(data), encoding="utf-8")
        self.running[path] = None if age else data

    def write(self):
        site, camera = self.folder / "site.toml", self.folder / "camera.toml"
        site.write_text(toml(self.settings), encoding="utf-8")
        camera.write_text(toml(self.camera), encoding="utf-8")
        return site, camera

    def check(self, monkeypatch, *, camera=True):
        monkeypatch.setenv("PATH", f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        site, camera_file = self.write()
        if os.name == "nt":
            # Each check starts PowerShell there, so a few checks take longer than a status file counts as
            # current. A running service keeps writing its file; one written with an age stays stale.
            for path, data in self.running.items():
                if data is not None:
                    path.write_text(json.dumps({**data, "updatedAt": time.time()}), encoding="utf-8")
        rows, failed = run(Context(site, camera_file if camera else None, self.key))
        return {name: (status, detail) for name, status, detail in rows}, failed


@pytest.fixture
def line_pc(tmp_path, pki, servers):
    server = servers(pki["good"])
    with Plc("melsec-3e") as plc:
        host, port = plc.endpoint()
        plc.write(17, 5)
        yield SimpleNamespace(site=Site(tmp_path, server.url(), ca=pki["ca"], host=host, port=port), server=server,
                              plc=plc)


# --------------------------------------------------------------------------- healthy

def test_a_healthy_line_passes_every_check_and_never_prints_the_key(line_pc):
    site = line_pc.site
    producer = site.folder / "camera.cti"
    producer.touch()   # Windows takes no camera program that is not there
    site.camera["camera"] = {"kind": "genicam", "producer": str(producer), "trigger": "hardware"}
    site.collector(kind="genicam", trigger="hardware", timestamps=True, clockVerified=True)
    config, camera = site.write()
    env = {**os.environ, "PATH": f"{site.bin}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run([sys.executable, str(DOCTOR), *(["--before-start"] if os.name == "nt" else []), str(config), "--camera", str(camera), "--key-file",
                           str(site.key), "--json"], capture_output=True, encoding="utf-8", env=env, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    rows = json.loads(done.stdout)
    assert [row["check"] for row in rows] == ["config", "key-file", "certificate", "line-key", "clock", "plc",
                                               "spool", "camera"]
    assert {row["check"]: row["status"] for row in rows} == dict.fromkeys(
        ["config", "key-file", "certificate", "line-key", "clock", "plc", "spool"], "pass") | {"camera": "warn"}, rows
    by_name = {row["check"]: row["detail"] for row in rows}
    assert "부품 번호 17, 하트비트 5" in by_name["plc"]
    assert KEY not in done.stdout + done.stderr
    assert line_pc.server.requests == 1

    text = subprocess.run([sys.executable, str(DOCTOR), *(["--before-start"] if os.name == "nt" else []), str(config), "--camera", str(camera), "--key-file",
                           str(site.key)], capture_output=True, encoding="utf-8", env=env, timeout=60)
    assert text.returncode == 0 and len(text.stdout.splitlines()) == 8
    # A working camera is a warning in this release: no camera proves what it photographed.
    assert [line.split("\t")[1] for line in text.stdout.splitlines()] == ["pass"] * 7 + ["warn"]


def test_the_command_exits_1_when_a_check_fails(line_pc):
    site = line_pc.site
    secret_permissions(site.key, 0o644)
    config, camera = site.write()
    env = {**os.environ, "PATH": f"{site.bin}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run([sys.executable, str(DOCTOR), *(["--before-start"] if os.name == "nt" else []), str(config), "--camera", str(camera), "--key-file",
                           str(site.key)], capture_output=True, encoding="utf-8", env=env, timeout=60)
    assert done.returncode == 1
    assert "key-file\tfail\t" in done.stdout and KEY not in done.stdout + done.stderr


# --------------------------------------------------------------------------- unhealthy, one at a time

def _expect(rows, name, status, phrase):
    got_status, detail = rows[name]
    assert got_status == status and phrase in detail, (name, got_status, detail)


def test_configuration_faults(line_pc, monkeypatch):
    site = line_pc.site
    site.settings["port"] = 0
    rows, failed = site.check(monkeypatch)
    assert failed
    _expect(rows, "config", "fail", "설정 값이 올바르지 않습니다")
    assert all(rows[name][0] == "skip" for name in ("certificate", "line-key", "plc", "spool"))

    rows, failed = run(Context(site.folder / "missing.toml", None, site.key))
    assert failed and rows[0][:2] == ("config", "fail")

    site.settings["port"] = line_pc.plc.endpoint()[1]
    site.camera["camera"]["kind"] = "usb"
    rows, failed = site.check(monkeypatch)
    _expect(rows, "config", "fail", "카메라 설정이 올바르지 않습니다")


@pytest.mark.parametrize("state, phrase", [
    ("missing", "키 파일이 없습니다"),
    ("readable", "접근 권한" if os.name == "nt" else "다른 계정이 읽을 수 있습니다"),
    ("empty", "MODU_LINE_KEY 값이 없습니다"),
])
def test_key_file_faults(line_pc, monkeypatch, state, phrase):
    site = line_pc.site
    if state == "missing":
        site.key.unlink()
    elif state == "readable":
        secret_permissions(site.key, 0o640)
    else:
        site.key.write_text("MODU_LINE_KEY=\n", encoding="utf-8")
    rows, failed = site.check(monkeypatch)
    assert failed
    _expect(rows, "key-file", "fail", phrase)
    _expect(rows, "line-key", "skip", "키 파일")
    assert line_pc.server.requests == 0


@pytest.mark.parametrize("certificate, status, phrase", [
    ("expired", "fail", "유효 기간이 지났습니다"),
    ("wrong-name", "fail", "이름이 라인 주소와 다릅니다"),
    ("unknown-issuer", "fail", "신뢰할 수 없습니다"),
    ("soon", "warn", "일 뒤 만료됩니다"),
])
def test_server_certificate_faults(line_pc, pki, servers, monkeypatch, certificate, status, phrase):
    server = servers(pki[certificate])
    line_pc.site.settings["inference_url"] = server.url()
    rows, failed = line_pc.site.check(monkeypatch)
    _expect(rows, "certificate", status, phrase)
    assert failed == (status == "fail")
    if status == "fail":
        # The key is never sent to a server whose certificate is refused.
        assert rows["line-key"][0] == "fail" and server.requests == 0


def test_a_quoted_key_and_a_missing_ca_file(line_pc, monkeypatch, tmp_path):
    site = line_pc.site
    site.key.write_text(f'MODU_LINE_KEY="{KEY}"\n', encoding="utf-8")
    rows, failed = site.check(monkeypatch)
    _expect(rows, "line-key", "pass", "받아들였습니다")
    site.settings["certificate"] = str(tmp_path / "no-such-ca.pem")
    rows, failed = site.check(monkeypatch)
    if os.name == "nt":
        _expect(rows, "config", "fail", "CA 파일")  # blocked before any connection
    else:
        _expect(rows, "certificate", "fail", "CA 파일을 읽지 못했습니다")
    assert failed


def test_server_unreachable_and_plain_http(line_pc, servers, monkeypatch):
    site = line_pc.site
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed = sock.getsockname()[1]
    site.settings["inference_url"] = f"https://127.0.0.1:{closed}{LINE_PATH}"
    rows, failed = site.check(monkeypatch)
    _expect(rows, "certificate", "fail", "서버에 연결하지 못했습니다")
    _expect(rows, "line-key", "fail", "요청하지 못했습니다")
    _expect(rows, "clock", "warn", "비교하지 못했습니다")

    plain = servers()
    site.settings["inference_url"], site.settings["certificate"] = plain.url(), None
    rows, failed = site.check(monkeypatch)
    if os.name == "nt":
        _expect(rows, "config", "fail", "HTTPS")
        assert failed and plain.requests == 0
    else:
        _expect(rows, "certificate", "warn", "HTTP")
        _expect(rows, "line-key", "pass", "받아들였습니다")
        assert not failed


@pytest.mark.parametrize("change, status, phrase", [
    ({"key": "revoked-key"}, "fail", "라인 키를 거부했습니다"),
    ({"path": f"/api/v2/projects/{PROJECT}/models/operating/infer/extra"}, "fail", "경로가 올바르지 않습니다"),
    ({"key": "busy-key"}, "warn", "1분 뒤"),
])
def test_line_key_faults(line_pc, monkeypatch, change, status, phrase):
    site = line_pc.site
    if "key" in change:
        site.key.write_text(f"MODU_LINE_KEY={change['key']}\n", encoding="utf-8")
    if "path" in change:
        site.settings["inference_url"] = line_pc.server.url(change["path"])
    rows, failed = site.check(monkeypatch)
    _expect(rows, "line-key", status, phrase)
    assert failed == (status == "fail")


@pytest.mark.parametrize("skew, ntp, status, phrase", [
    (0, True, "pass", "차이입니다"),
    (120, True, "fail", "초 차이가 납니다"),
    (-120, True, "fail", "초 차이가 납니다"),
    (12, True, "warn", "초 차이가 납니다"),
    (0, False, "warn", "시간 동기화(NTP)가 꺼져 있습니다"),
])
def test_clock_faults(line_pc, pki, servers, monkeypatch, skew, ntp, status, phrase):
    site = line_pc.site
    site.settings["inference_url"] = servers(pki["good"], skew=skew).url()
    if os.name == "nt" and not ntp:
        pytest.skip("timedatectl is Linux-only")
    site.ntp(ntp)
    rows, failed = site.check(monkeypatch)
    _expect(rows, "clock", status, phrase)
    assert failed == (status == "fail")
    # The local clock is checked even when the server cannot be asked.
    rows, _ = run(Context(site.write()[0], None, site.key, now=lambda: 1_600_000_000.0))
    assert dict((n, s) for n, s, _ in rows)["clock"] == "fail"


@pytest.mark.parametrize("mode", CLIENT_MODES)
def test_doctor_reads_the_command_words_of_every_client_mode_plc(tmp_path, servers, pki, monkeypatch, mode):
    server = servers(pki["good"])
    with Plc(mode) as plc:
        host, port = plc.endpoint()
        plc.write(23, 7)
        site = Site(tmp_path, server.url(), ca=pki["ca"], mode=mode, host=host, port=port)
        rows, failed = site.check(monkeypatch)
        _expect(rows, "plc", "pass", "부품 번호 23, 하트비트 7")
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "fail", "PLC 명령 워드를 읽지 못했습니다")
    assert failed


def test_plc_states_from_the_gateway_status_file(line_pc, monkeypatch):
    site = line_pc.site
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        nothing = sock.getsockname()[1]
    # While the gateway runs, its status is the answer: no second connection is opened.
    site.settings["port"] = nothing
    site.gateway()
    rows, _ = site.check(monkeypatch)
    _expect(rows, "plc", "pass", "게이트웨이가 PLC와 연결되어 있고")
    site.gateway(connected=False, linkError="ConnectionRefusedError")
    rows, _ = site.check(monkeypatch)
    _expect(rows, "plc", "fail", "ConnectionRefusedError")
    site.gateway(heartbeatAge=9.5)
    rows, _ = site.check(monkeypatch)
    _expect(rows, "plc", "fail", "하트비트가 바뀌지 않습니다")
    # A stale status file means the gateway is not running; a client mode then reads the PLC itself.
    site.gateway(age=60)
    rows, _ = site.check(monkeypatch)
    _expect(rows, "plc", "fail", "PLC 명령 워드를 읽지 못했습니다")
    # In a mode where the PLC connects to the gateway there is nothing to read before it starts:
    # the doctor verifies what it can and says the live check needs the running gateway.
    site.settings["io_port"] = free_port("udp")
    for mode in SERVER_MODES:
        site.settings["mode"] = mode
        rows, failed = site.check(monkeypatch)
        _expect(rows, "plc", "pass", "게이트웨이를 시작한 뒤")
        assert not failed, rows


def test_spool_faults(line_pc, monkeypatch, tmp_path):
    site = line_pc.site
    other = tmp_path / "other-spool"
    other.mkdir()
    site.camera["spool"] = str(other)
    rows, _ = site.check(monkeypatch)
    _expect(rows, "spool", "fail", "스풀 폴더가 다릅니다")
    site.camera["spool"] = str(site.spool)
    if os.name != "nt" and os.geteuid() != 0:
        site.spool.chmod(0o500)
        try:
            rows, _ = site.check(monkeypatch)
            _expect(rows, "spool", "fail", "쓸 수 없습니다")
        finally:
            site.spool.chmod(0o700)
    site.spool.rmdir()
    rows, failed = site.check(monkeypatch)
    if os.name == "nt":
        _expect(rows, "config", "fail", "스풀 폴더")  # blocked before any connection
    else:
        _expect(rows, "spool", "fail", "스풀 폴더가 없습니다")
    assert failed


def test_camera_faults_without_hardware(line_pc, monkeypatch, tmp_path):
    site = line_pc.site
    site.collector(camera="down", lastError="CameraLost: rtsp://operator:secret-word@127.0.0.1/cam timed out")
    rows, _ = site.check(monkeypatch)
    _expect(rows, "camera", "fail", "카메라를 열지 못했습니다")
    assert "secret-word" not in rows["camera"][1] and "***@" in rows["camera"][1]

    site.collector(age=60)  # the collector is stopped: the doctor looks for the camera itself
    site.camera["camera"] = {"kind": "rtsp", "settle_s": .5, "url": "rtsp://127.0.0.1:9/cam", "ffmpeg": str(tmp_path / "no-ffmpeg.exe")}
    rows, _ = site.check(monkeypatch)
    if os.name == "nt":
        _expect(rows, "config", "fail", "ffmpeg 프로그램")  # blocked before any connection
    else:
        _expect(rows, "camera", "fail", "ffmpeg 프로그램이 없습니다")

    site.camera["camera"] = {"kind": "genicam", "producer": str(tmp_path / "missing.cti"), "trigger": "software"}
    rows, failed = site.check(monkeypatch)
    if os.name == "nt":
        _expect(rows, "config", "fail", "GenTL 생산자")  # blocked before any connection
    else:
        _expect(rows, "camera", "fail", "GenTL 생산자(.cti) 파일이 없습니다")
    assert failed

    rows, _ = site.check(monkeypatch, camera=False)
    _expect(rows, "camera", "skip", "--camera")


class Opened:
    """A camera that counts who opens it."""

    def __init__(self, monkeypatch):
        import collector
        self.times = 0
        monkeypatch.setattr(collector, "open_source", self)

    def __call__(self, settings):
        self.times += 1
        raise RuntimeError("opened")


def _refusing(monkeypatch, path, refusals):
    """``path`` refuses its next readers as Windows does while the file is replaced."""
    read, left = Path.read_text, [refusals]

    def refused(self, *args, **more):
        if self == path and left[0]:
            left[0] -= 1
            error = PermissionError(13, "The process cannot access the file")
            error.winerror = 32
            raise error
        return read(self, *args, **more)

    monkeypatch.setattr(Path, "read_text", refused)
    return left


def test_the_moment_in_which_the_status_file_is_replaced_opens_no_camera(line_pc, monkeypatch):
    camera = Opened(monkeypatch)
    left = _refusing(monkeypatch, line_pc.site.collector_status, 3)
    rows, failed = line_pc.site.check(monkeypatch)
    _expect(rows, "camera", "warn", "카메라 수집기가 동작 중입니다")
    assert not failed and left == [0] and camera.times == 0


def test_a_status_file_that_stays_unreadable_is_named_and_opens_no_camera(line_pc, monkeypatch):
    camera = Opened(monkeypatch)
    monkeypatch.setattr(doctor, "SHARED_SECONDS", .1)
    _refusing(monkeypatch, line_pc.site.collector_status, 10 ** 9)
    rows, failed = line_pc.site.check(monkeypatch)
    _expect(rows, "camera", "fail", "확인 필요: 카메라 상태를 알 수 없습니다. 카메라 수집기의 상태 파일을 읽지 못했습니다(PermissionError)")
    assert failed and camera.times == 0


@pytest.mark.parametrize("state,said", [
    ("active", "서비스는 실행 중이지만 상태 파일이 갱신되지 않습니다"), ("activating", "서비스는 실행 중이지만"),
    ("", "멈춰 있는지도 확인하지 못했습니다"), ("inactive", None), ("failed", None)])
@pytest.mark.parametrize("file", ["old", "missing"])
def test_only_a_collector_that_is_stopped_leaves_its_camera_to_the_doctor(line_pc, monkeypatch, state, said, file):
    import line_platform
    site, camera = line_pc.site, Opened(monkeypatch)
    site.collector(age=60)
    if file == "missing":
        site.collector_status.unlink()
    site.camera["camera"]["ffmpeg"] = site.decoder
    if os.name == "nt":
        answer = {"active": True, "activating": True, "": None}.get(state, False)
        monkeypatch.setattr(line_platform, "service_runs", lambda service: answer)
    site.service(state)
    rows, _ = site.check(monkeypatch)
    _expect(rows, "camera", "fail", said or "카메라 영상을 받지 못했습니다")
    assert camera.times == (said is None)


class Linked:
    """Counts who opens a connection to the PLC."""

    def __init__(self, monkeypatch):
        self.times, self.open = 0, gateway.open_link
        monkeypatch.setattr(gateway, "open_link", self)

    def __call__(self, config):
        self.times += 1
        return self.open(config)


def test_the_moment_in_which_the_status_file_is_replaced_opens_no_connection_to_the_plc(line_pc, monkeypatch):
    plc = Linked(monkeypatch)
    line_pc.site.gateway()
    left = _refusing(monkeypatch, line_pc.site.gateway_status, 3)
    rows, failed = line_pc.site.check(monkeypatch)
    _expect(rows, "plc", "pass", "게이트웨이가 PLC와 연결되어 있고")
    assert not failed and left == [0] and plc.times == 0


@pytest.mark.parametrize("how", ["refused", "half written", "no status"])
def test_a_gateway_whose_status_cannot_be_read_keeps_its_connection_to_itself(line_pc, monkeypatch, how):
    """The service manager is not asked: it would say here that the gateway is stopped."""
    site, plc = line_pc.site, Linked(monkeypatch)
    monkeypatch.setattr(doctor, "SHARED_SECONDS", .1)
    site.gateway()
    if how == "refused":
        _refusing(monkeypatch, site.gateway_status, 10 ** 9)
    else:
        site.running.pop(site.gateway_status)   # it is not written again before the check (Windows)
        site.gateway_status.write_text('{"connected": tr' if how == "half written" else "[]", encoding="utf-8")
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "fail", "확인 필요: PLC 상태를 알 수 없습니다. 게이트웨이의 상태 파일을 읽지 못했습니다(")
    assert "점검을 다시 실행하십시오" in rows["plc"][1]
    _expect(rows, "spool", "warn", "확인 필요: 게이트웨이의 상태 파일을 읽지 못했습니다(")
    assert failed and plc.times == 0


@pytest.mark.parametrize("state,said", [
    ("active", "서비스는 실행 중이지만 상태 파일이 갱신되지 않습니다"), ("activating", "서비스는 실행 중이지만"),
    ("", "멈춰 있는지도 확인하지 못했습니다"), ("inactive", None), ("failed", None)])
@pytest.mark.parametrize("file", ["old", "missing"])
def test_only_a_gateway_that_is_stopped_leaves_the_plc_to_the_doctor(line_pc, monkeypatch, state, said, file):
    import line_platform
    site, plc = line_pc.site, Linked(monkeypatch)
    if file == "old":
        site.gateway(age=60)
    if os.name == "nt":
        answer = {"active": True, "activating": True, "": None}.get(state, False)
        monkeypatch.setattr(line_platform, "service_runs", lambda service: answer)
    site.service(state)
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "fail" if said else "pass", said or "PLC 명령 워드를 읽었습니다: 부품 번호 17, 하트비트 5")
    assert failed == bool(said) and plc.times == (said is None)


# --------------------------------------------------------------------------- camera.env, PLC password, server-role modes

def _camera_with_password(monkeypatch, seen):
    """Replace the collector's source factory by one that reports the password it was given."""
    import collector

    def fake(settings):
        from sources import environment_password
        password = environment_password(settings.get("password_env", "MODU_CAMERA_PASSWORD"))
        seen.append(password)
        raise RuntimeError(f"401 Unauthorized for rtsp://operator:{password}@127.0.0.1/cam")
    monkeypatch.setattr(collector, "open_source", fake)


def test_the_doctor_reads_camera_env_like_the_collector_service(line_pc, monkeypatch):
    site = line_pc.site
    site.collector(age=60)  # the collector is stopped: the doctor opens the camera itself
    site.camera["camera"] = {"kind": "rtsp", "settle_s": .5, "url": "rtsp://127.0.0.1:9/cam", "user": "operator",
                             "ffmpeg": site.decoder}
    (site.folder / "camera.env").write_text('# camera\nMODU_CAMERA_PASSWORD="secret-word"\n', encoding="utf-8")
    secret_permissions((site.folder / "camera.env"), 0o600)
    monkeypatch.delenv("MODU_CAMERA_PASSWORD", raising=False)
    seen = []
    _camera_with_password(monkeypatch, seen)
    rows, failed = site.check(monkeypatch)
    assert seen == ["secret-word"]
    _expect(rows, "key-file", "pass", "")
    _expect(rows, "camera", "fail", "카메라 영상을 받지 못했습니다")
    assert "secret-word" not in " ".join(detail for _, detail in rows.values())
    assert "MODU_CAMERA_PASSWORD" not in os.environ  # the file is read for the probe only


def test_camera_env_is_optional_and_checked_like_key_env(line_pc, monkeypatch):
    site = line_pc.site
    rows, failed = site.check(monkeypatch)
    _expect(rows, "key-file", "pass", "")  # no camera.env: cameras without a password
    assert not failed
    camera_env = site.folder / "camera.env"
    camera_env.write_text("MODU_CAMERA_PASSWORD=secret-word\n", encoding="utf-8")
    secret_permissions(camera_env, 0o644)
    rows, failed = site.check(monkeypatch)
    _expect(rows, "key-file", "fail", "camera.env")
    _expect(rows, "key-file", "fail", "접근 권한" if os.name == "nt" else "다른 계정이 읽을 수 있습니다")
    assert failed and "secret-word" not in " ".join(detail for _, detail in rows.values())
    secret_permissions(camera_env, 0o600)
    rows, failed = site.check(monkeypatch)
    assert rows["key-file"][0] == "pass" and not failed


def test_the_camera_env_option_names_another_file(line_pc, monkeypatch, tmp_path):
    site = line_pc.site
    site.collector(age=60)
    site.camera["camera"] = {"kind": "rtsp", "settle_s": .5, "url": "rtsp://127.0.0.1:9/cam", "user": "operator",
                             "ffmpeg": site.decoder}
    other = tmp_path / "elsewhere.env"
    other.write_text("MODU_CAMERA_PASSWORD=other-word\n", encoding="utf-8")
    secret_permissions(other, 0o600)
    monkeypatch.delenv("MODU_CAMERA_PASSWORD", raising=False)
    seen = []
    _camera_with_password(monkeypatch, seen)
    config, camera = site.write()
    done = run(Context(config, camera, site.key, camera_env=other))
    assert seen == ["other-word"] and done[0]


SECURE = {"opcua_certificate": "server.pem", "opcua_key": "server-key.pem", "opcua_trust": "trusted"}


def _secure_opc_ua(site, pki):
    if os.name == "nt":
        secret_permissions(pki["good"][1], 0o600)
    trust = site.folder / "trusted"
    trust.mkdir(exist_ok=True)
    (trust / "plc.pem").write_bytes(pki["ca"].read_bytes())
    site.settings.update(mode="opcua-server", host="127.0.0.1", port=free_port(),
                         opcua_certificate=str(pki["good"][0]), opcua_key=str(pki["good"][1]),
                         opcua_trust=str(trust))
    return trust


def test_signed_opc_ua_needs_the_plc_password_in_the_key_file(line_pc, pki, monkeypatch):
    site = line_pc.site
    _secure_opc_ua(site, pki)
    # The gateway service sees only key.env; a password in this shell's environment does not count.
    monkeypatch.setenv("MODU_LINE_PLC_PASSWORD", "from-the-shell")
    rows, failed = site.check(monkeypatch)
    _expect(rows, "key-file", "fail", "MODU_LINE_PLC_PASSWORD")
    assert failed and rows["line-key"][0] == ("skip" if os.name == "nt" else "pass")
    site.key.write_text(f"MODU_LINE_KEY={KEY}\nMODU_LINE_PLC_PASSWORD=\n", encoding="utf-8")
    rows, failed = site.check(monkeypatch)
    _expect(rows, "key-file", "fail", "MODU_LINE_PLC_PASSWORD")
    site.key.write_text(f"MODU_LINE_KEY={KEY}\nMODU_LINE_PLC_PASSWORD='plc-password-9'\n", encoding="utf-8")
    rows, failed = site.check(monkeypatch)
    _expect(rows, "key-file", "pass", "")
    _expect(rows, "plc", "pass", "게이트웨이를 시작한 뒤")
    assert not failed and "plc-password-9" not in " ".join(detail for _, detail in rows.values())


def test_anonymous_opc_ua_does_not_need_the_plc_password(line_pc, monkeypatch):
    site = line_pc.site
    site.settings.update(mode="opcua-server", host="127.0.0.1", port=free_port())
    rows, failed = site.check(monkeypatch)
    _expect(rows, "key-file", "pass", "")
    assert not failed


@pytest.mark.parametrize("mode", SERVER_MODES)
def test_server_role_modes_are_checked_before_the_gateway_starts(line_pc, monkeypatch, mode):
    site = line_pc.site
    site.settings.update(mode=mode, host="127.0.0.1", port=free_port(), io_port=free_port("udp"))
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "pass", "게이트웨이를 시작한 뒤")
    _expect(rows, "plc", "pass", "확인하지 못했습니다")
    assert not failed

    with socket.socket() as taken:  # something already listens on the gateway's port
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        site.settings["port"] = taken.getsockname()[1]
        rows, failed = site.check(monkeypatch)
        _expect(rows, "plc", "fail", "이미 사용 중")
        assert failed

    site.settings["port"] = free_port()
    site.settings["host"] = "no-such-host.invalid"
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "fail", "주소")
    assert failed


def test_the_enip_io_udp_port_must_be_free_too(line_pc, monkeypatch):
    site = line_pc.site
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as taken:
        taken.bind(("127.0.0.1", 0))
        site.settings.update(mode="ethernet-ip-io", host="127.0.0.1", port=free_port(),
                             io_port=taken.getsockname()[1])
        rows, failed = site.check(monkeypatch)
        _expect(rows, "plc", "fail", "UDP")
        assert failed


def test_the_gateway_is_not_taken_for_stopped_when_its_status_is_fresh(line_pc, monkeypatch):
    site = line_pc.site
    site.settings.update(mode="modbus-server", host="127.0.0.1", port=free_port())
    site.gateway()  # running: the status file is the answer, and the port is rightly in use
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", site.settings["port"]))
        taken.listen()
        rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "pass", "게이트웨이가 PLC와 연결되어 있고")


def test_signed_opc_ua_files_are_verified_before_the_start(line_pc, pki, monkeypatch, tmp_path):
    site = line_pc.site
    site.key.write_text(f"MODU_LINE_KEY={KEY}\nMODU_LINE_PLC_PASSWORD=plc-password-9\n", encoding="utf-8")
    trust = _secure_opc_ua(site, pki)
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "pass", "인증서")
    assert not failed

    site.settings["opcua_key"] = str(tmp_path / "missing-key.pem")
    rows, failed = site.check(monkeypatch)
    if os.name == "nt":
        _expect(rows, "config", "fail", "개인 키")  # blocked before any connection
    else:
        _expect(rows, "plc", "fail", "개인 키")
    assert failed
    site.settings["opcua_key"] = str(pki["good"][1])

    (trust / "broken.pem").write_text("not a certificate\n", encoding="utf-8")
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "fail", "broken.pem")
    (trust / "broken.pem").unlink()

    site.settings["opcua_trust"] = str(tmp_path / "no-trust-folder")
    rows, failed = site.check(monkeypatch)
    if os.name == "nt":
        _expect(rows, "config", "fail", "신뢰")  # blocked before any connection
    else:
        _expect(rows, "plc", "fail", "신뢰")
    assert failed

    empty = tmp_path / "empty-trust"
    empty.mkdir()
    site.settings["opcua_trust"] = str(empty)
    rows, failed = site.check(monkeypatch)
    _expect(rows, "plc", "warn", "접속하지 못합니다")
    assert not failed


# --------------------------------------------------------------------------- the real gateway

def test_the_doctor_follows_a_running_gateway(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "FRESH_SECONDS", 1.5)
    # The gateway of this case is no service: its status alone says that it runs.
    monkeypatch.setattr(doctor.line_platform, "service_runs", lambda service: False)

    def plc_check(line):
        config = SimpleNamespace(status_file=str(line.workdir / "status.json"), watchdog=line.watchdog, spool=line.spool,
                                 mode=line.mode, host="127.0.0.1", port=line.port, io_port=line.io_port,
                                 opcua_certificate=None, opcua_key=None, opcua_trust=None)
        return doctor.plc_check(SimpleNamespace(config=config, now=time.time))

    async def says(line, state, text=""):
        """The gateway writes its status once a second, and later on a busy disk."""
        end = time.monotonic() + 15
        while (found := await asyncio.to_thread(plc_check, line))[0] != state or text not in found[1]:
            assert time.monotonic() < end, found
            await asyncio.sleep(.1)

    async def scenario():
        async with Line("melsec-3e", tmp_path) as line:
            line.port = line.io_port = None
            await line.warm()
            await says(line, "pass")
            line.ladder.freeze = True
            await says(line, "fail", "하트비트")
            line.ladder.freeze = False
            await line.end.server.stop()
            await says(line, "fail", "연결되지 않았습니다")
            await line.end.server.start()
            await line.warm()
            await says(line, "pass")
            line.gateway.kill()
            await asyncio.sleep(2.0)
            # SIGKILL leaves the last status behind; it goes stale and is no longer believed.
            # In a mode where the PLC connects to the gateway the doctor then checks what it can
            # before the start: the gateway's port is free again.
            line.mode, line.port, line.io_port = "modbus-server", free_port(), free_port("udp")
            status, detail = await asyncio.to_thread(plc_check, line)
            assert status == "pass" and "게이트웨이를 시작한 뒤" in detail, detail
            line.mode = "melsec-3e"
    asyncio.run(scenario())


# --------------------------------------------------------------------------- real cameras (development server)

PRODUCER, FAKE = os.environ.get("MODU_GENTL_PRODUCER"), os.environ.get("MODU_FAKE_GV")
MEDIAMTX, FFMPEG = os.environ.get("MODU_MEDIAMTX"), os.environ.get("MODU_FFMPEG")


@pytest.mark.skipif(not (PRODUCER and FAKE), reason="set MODU_GENTL_PRODUCER and MODU_FAKE_GV")
def test_camera_discovery_finds_the_fake_gige_camera(line_pc, monkeypatch):
    from test_gige import SERIAL, FakeCamera
    site = line_pc.site
    site.collector(age=60)
    site.camera["camera"] = {"kind": "genicam", "producer": PRODUCER, "serial": SERIAL, "trigger": "software"}
    rows, _ = site.check(monkeypatch)
    _expect(rows, "camera", "fail", "")
    camera = FakeCamera()
    try:
        camera.start()
        rows, failed = site.check(monkeypatch)
        _expect(rows, "camera", "warn", "GenICam 카메라")
        assert not failed
        site.camera["camera"]["serial"] = "NOSUCHCAM"
        rows, _ = site.check(monkeypatch)
        _expect(rows, "camera", "fail", SERIAL)
    finally:
        camera.close()


@pytest.mark.skipif(not (MEDIAMTX and FFMPEG), reason="set MODU_MEDIAMTX and MODU_FFMPEG")
def test_camera_probe_reads_a_frame_from_an_rtsp_server(line_pc, monkeypatch, tmp_path):
    from test_rtsp import Publisher, RtspServer
    site = line_pc.site
    site.collector(age=60)
    server = RtspServer(tmp_path)
    server.start()
    publisher = Publisher(tmp_path, server.url(), "h264")
    try:
        end = time.monotonic() + 20
        while len(publisher.made()) < 30 and time.monotonic() < end:
            time.sleep(.1)
        rows, _ = site.check(monkeypatch)
        site.camera["camera"] = {"kind": "rtsp", "settle_s": .5, "url": server.url(), "ffmpeg": FFMPEG}
        rows, failed = site.check(monkeypatch)
        _expect(rows, "camera", "warn", "카메라 영상을 받았습니다")
        assert "합격을 내보내지 않습니다" in rows["camera"][1] and "capture_unproven" in rows["camera"][1]
        assert not failed
        site.camera["camera"]["url"] = server.url().replace("/cam", "/nothing")
        site.camera["camera"]["user"] = "operator"
        monkeypatch.setenv("MODU_CAMERA_PASSWORD", "secret-word")
        rows, _ = site.check(monkeypatch)
        _expect(rows, "camera", "fail", "")
        assert "secret-word" not in rows["camera"][1]
    finally:
        publisher.stop()
        server.kill()


def test_a_free_running_camera_without_a_measured_settle_time_fails_and_with_one_never_passes_parts(line_pc, monkeypatch):
    site = line_pc.site
    rows, failed = site.check(monkeypatch)
    assert not failed
    _expect(rows, "camera", "warn", "합격을 내보내지 않습니다")
    del site.camera["camera"]["settle_s"]
    rows, failed = site.check(monkeypatch)
    assert failed
    _expect(rows, "config", "fail", "settle_s")
    assert "밀리초 시계" in rows["config"][1]


def test_photo_files_never_pass_and_their_folder_is_checked(line_pc, monkeypatch, tmp_path):
    site, photos = line_pc.site, tmp_path / "photos"
    del site.settings["spool"]
    site.settings["image"] = str(photos / "{trigger}.jpg")

    def spool():
        return site.check(monkeypatch, camera=False)[0]["spool"]

    if os.name == "nt":
        # The rule for the folders of a line PC asks first, in the first row, and no later row runs then.
        rows, failed = site.check(monkeypatch, camera=False)
        assert failed and rows["config"] == ("fail", f"사진 폴더가 없습니다: {photos}") and rows["spool"][0] == "skip"
    else:
        assert spool()[0] == "fail" and "사진 폴더가 없습니다" in spool()[1]
    photos.mkdir()
    assert spool()[0] == "warn" and "합격을 내보내지 않습니다" in spool()[1] and "'준비'를 받은 뒤" in spool()[1]
    assert not list(photos.iterdir())
    if os.name == "nt":
        # A folder every account can write to is named as well.
        subprocess.run(["icacls", str(photos), "/grant", "*S-1-1-0:(OI)(CI)F"], check=True)
        rows, _ = site.check(monkeypatch, camera=False)
        assert rows["config"][0] == "fail" and rows["config"][1].startswith("사진 폴더 및 상위 폴더")
    elif os.geteuid():
        photos.chmod(0o500)
        try:
            assert spool()[0] == "fail" and "옮길 수 없습니다" in spool()[1]
        finally:
            photos.chmod(0o700)


def test_what_waits_for_the_server_is_shown(line_pc, monkeypatch):
    site = line_pc.site
    folder = Path(site.settings["spool"])
    assert site.check(monkeypatch)[0]["spool"] == ("pass", "스풀 폴더에 쓸 수 있습니다.")
    for name, words in (("unattributed", "사진 2장이 unattributed"), ("held", "사진 2장이 held"), ("discarded", "사진 2장이 discarded")):
        (folder / name).mkdir(exist_ok=True)
        for photo in ("a.jpg", "b.jpg", "a.untimed"):
            (folder / name / photo).write_bytes(b"x")
        assert site.check(monkeypatch)[0]["spool"][0] == "warn" and words in site.check(monkeypatch)[0]["spool"][1]
        for photo in (folder / name).iterdir():
            photo.unlink()
    site.gateway(undelivered=3, unattributedRejects=1)
    state, detail = site.check(monkeypatch)[0]["spool"]
    assert state == "warn" and "합격 3건을 서버에 아직" in detail and "불합격이 1건" in detail


@pytest.mark.parametrize("files", [False, True], ids=["spool", "image"])
def test_what_the_server_refused_fails_until_it_is_sent_again(line_pc, monkeypatch, tmp_path, files):
    site, folder = line_pc.site, Path(line_pc.site.settings["spool"])
    if files:
        folder = tmp_path / "photos"
        folder.mkdir()
        del site.settings["spool"]
        site.settings["image"] = str(folder / "{trigger}.jpg")

    def spool():
        return site.check(monkeypatch, camera=not files)[0]["spool"]

    calm = spool()[0]
    (folder / "unattributed").mkdir()
    for name in ("a 1.jpg", "b.jpg", "c.jpg"):
        (folder / "unattributed" / name).write_bytes(b"x")
    store = refusals.Refusals(folder)
    for name in ("a 1.jpg", "b.jpg"):
        store.add(refusals.PHOTO, name, refusals.photo_id(folder / "unattributed" / name), "http_422")
    store.add(refusals.REPORT, "run-1-1", refusals.identify(refusals.REPORT, "run-1-1"), "http_409")
    state, detail = spool()
    assert state == "fail" and "사진 2장, 전달 실패 보고 1건" in detail and "http_409, http_422" in detail and "--send-again" in detail
    assert "사진 1장이 unattributed" in detail   # the one that still waits is not counted as refused, nor the others as waiting

    assert "3건을 다시 보냅니다" in command(site, "--send-again").stderr and not refusals.records(folder)
    assert len(list((folder / "unattributed").iterdir())) == 3
    assert spool()[0] == "warn"
    for photo in (folder / "unattributed").iterdir():
        photo.unlink()
    assert spool()[0] == calm


def command(site, option):
    """The program itself, as an operator starts it."""
    env = {**os.environ, "PATH": f"{site.bin}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run([sys.executable, str(DOCTOR), *(["--before-start"] if os.name == "nt" else []), str(site.write()[0]), "--key-file",
                           str(site.key), option], capture_output=True, encoding="utf-8", env=env, timeout=60)


def test_the_command_acknowledges_a_different_received_result(line_pc):
    site = line_pc.site
    folder = Path(site.settings["spool"])
    store = receipts.Receipts(folder)
    part = gateway.Part(41, "t", 0, (41, 1, 1))
    part.written = [2]
    store.end(part, 1)
    until = time.monotonic() + 5
    while (not store.stored() or store.writer is not None) and time.monotonic() < until:
        time.sleep(.01)
    shown = command(site, "--before-start" if os.name == "nt" else "--json")
    assert "합격으로 처리했습니다" in shown.stdout
    done = command(site, "--received-checked")
    assert "1건을 확인한 것으로" in done.stderr and "합격으로 처리했습니다" not in done.stdout


def test_an_option_changes_nothing_when_the_settings_are_wrong(line_pc):
    site = line_pc.site
    folder = Path(site.settings["spool"])
    refusals.Refusals(folder).add(refusals.REPORT, "run-1-1", refusals.identify(refusals.REPORT, "run-1-1"), "http_409")
    site.settings["mode"] = "unknown"
    assert "실행하지 않았습니다" in command(site, "--send-again").stderr and len(refusals.records(folder)) == 1


def test_a_refused_line_key_and_a_delayed_sending_are_shown(line_pc, monkeypatch):
    site = line_pc.site
    site.gateway(undelivered=1, sendingDelayed="http_503")
    state, detail = site.check(monkeypatch)[0]["spool"]
    assert state == "warn" and "http_503" in detail
    site.gateway(undelivered=1, sendingStopped="http_401")
    state, detail = site.check(monkeypatch)[0]["spool"]
    assert state == "fail" and "http_401" in detail and "라인 키" in detail


@pytest.mark.parametrize("state,status,words", [
    ({}, "pass", "바뀌었습니다"), ({"receivedUnknown": 2}, "warn", "2건"), ({"receiptsFailed": "OperationalError"}, "fail", "다음 부품을 받지 않습니다"), ({"marksMissing": True}, "fail", "완료 표시")])
def test_the_plc_side_of_the_handshake_is_checked(line_pc, monkeypatch, state, status, words):
    line_pc.site.gateway(**state)
    _expect(line_pc.site.check(monkeypatch)[0], "plc", status, words)


# --------------------------------------------------------------------------- contract with the real server

@pytest.mark.skipif(os.name == "nt", reason="Linux inspection server")
@pytest.mark.usefixtures("opened_release")  # the server's answers to a line's key
def test_the_line_key_probe_against_the_real_team_server(team, tmp_path):
    """The doctor's request, sent to the real application over a socket: 422 means a valid key."""
    import uvicorn
    from backend.tests.test_team_server import login

    app, client = team
    headers = login(client, "admin")
    project = client.post("/api/v2/projects", json={"name": "라인", "task": "classification"},
                          headers=headers).json()["id"]
    other = client.post("/api/v2/projects", json={"name": "다른 라인", "task": "classification"},
                        headers=headers).json()["id"]
    base = "/api/v2/projects/" + project
    key = client.post(base + "/inference-keys", headers=headers, json={"name": "점검"}).json()
    foreign = client.post(f"/api/v2/projects/{other}/inference-keys", headers=headers,
                          json={"name": "다른 라인"}).json()

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        end = time.monotonic() + 15
        while not server.started and time.monotonic() < end:
            time.sleep(.05)
        assert server.started

        def probe(token, path=base + "/models/operating/infer"):
            ctx = SimpleNamespace(config=SimpleNamespace(inference_url=f"http://127.0.0.1:{port}{path}",
                                                         certificate=None),
                                  key=token, now=time.time, server_date=None)
            return doctor.line_key_check(ctx), ctx

        (status, detail), ctx = probe(key["key"])
        assert status == "pass", detail
        assert ctx.server_date is not None and abs(ctx.server_date[0] - ctx.server_date[1]) < 2
        # The probe is refused before any photo exists: nothing is recorded.
        assert client.get(base + "/decisions", headers=headers).json()["items"] == []
        assert probe("not-a-key")[0] == ("fail", "서버가 라인 키를 거부했습니다. 회수되었거나 다른 프로젝트의 키입니다.")
        assert probe(foreign["key"])[0][0] == "fail"
        status, detail = probe(key["key"], base + "/models/operating/infer/extra")[0]
        assert status == "fail" and "경로" in detail
        status, detail = probe(key["key"], "/api/v2/projects/not-hex/models/operating/infer")[0]
        assert status == "fail" and "경로" in detail
        headers = login(client, "admin")
        assert client.delete(base + "/inference-keys/" + key["id"], headers=headers).is_success
        assert probe(key["key"])[0][0] == "fail"
    finally:
        server.should_exit = True
        thread.join(10)


if os.name != "nt":
    from backend.tests.test_team_server import team  # noqa: E402  (fixture)


# --------------------------------------------------------------------------- camera timestamps (hardware trigger)

class _StampProbe:
    """A GenICam camera found by discovery that answers a software trigger with one photo."""

    def __init__(self, settings, stamped, opened):
        self.settings, self.stamped, self.opened = settings, stamped, opened

    def discover(self):
        return [{"serial": "S1"}]

    def open(self):
        self.opened.append(self.settings.get("trigger"))

    def trigger(self):
        pass

    def next(self, timeout):
        from sources import Frame
        return Frame(arrived=time.monotonic(), jpeg=b"x", pixel_format="JPEG",
                     device_seconds=12.5 if self.stamped else None)

    def close(self):
        pass


@pytest.mark.skipif(os.name == "nt", reason="the Windows configuration check needs an installed, protected producer")
@pytest.mark.parametrize("stamped", [False, True])
def test_a_hardware_triggered_camera_without_timestamps_fails_before_start(line_pc, monkeypatch, stamped):
    import collector
    site = line_pc.site
    site.collector(age=60)  # the collector is not running yet: the doctor probes the camera itself
    producer = site.bin / "producer.cti"
    producer.touch()
    site.camera["camera"] = {"kind": "genicam", "producer": str(producer), "trigger": "hardware"}
    opened = []
    monkeypatch.setattr(collector, "open_source", lambda settings: _StampProbe(settings, stamped, opened))
    rows, failed = site.check(monkeypatch)
    assert opened == ["software"]  # one software-triggered photo, never the PLC's hardware line
    if stamped:
        _expect(rows, "camera", "warn", "카메라 시각이 있습니다")
    else:
        _expect(rows, "camera", "fail", "타임스탬프")
        assert "software" in rows["camera"][1] and failed


@pytest.mark.skipif(os.name == "nt", reason="the Windows configuration check needs an installed, protected producer")
def test_the_running_collector_reports_missing_timestamps_and_the_clock_check(line_pc, monkeypatch):
    site = line_pc.site
    producer = site.bin / "producer.cti"
    producer.touch()
    site.camera["camera"] = {"kind": "genicam", "producer": str(producer), "trigger": "hardware"}
    site.collector(trigger="hardware", timestamps=False, clockVerified=False)
    rows, failed = site.check(monkeypatch)
    _expect(rows, "camera", "fail", "타임스탬프")
    site.collector(trigger="hardware", timestamps=True, clockVerified=False)
    rows, _ = site.check(monkeypatch)
    _expect(rows, "camera", "warn", "camera_clock_unverified")
    site.collector(trigger="hardware", timestamps=True, clockVerified=True)
    rows, _ = site.check(monkeypatch)
    assert rows["camera"][0] == "warn" and "camera_clock_unverified" not in rows["camera"][1]
    assert "보관하지 못했습니다" not in rows["camera"][1]
    site.collector(trigger="hardware", timestamps=True, clockVerified=True, not_kept=2)
    rows, _ = site.check(monkeypatch)
    _expect(rows, "camera", "warn", "부품을 알 수 없는 사진 2장을 보관하지 못했습니다")
