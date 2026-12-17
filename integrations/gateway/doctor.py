"""Commissioning checks for the line PC, run before the first part and whenever the line stops.

    python doctor.py site.toml [--camera camera.toml] [--key-file key.env] [--camera-env camera.env] [--json]

Each check prints its name, a status (pass, warn, fail or skip) and a detail in Korean, and
the command exits 1 when any check fails. It never inspects a part and never prints the key
or a password. It reads key.env and camera.env the way the services' EnvironmentFile does, so
the camera is probed with the password the collector service would use.

While the gateway or the collector is running, its status file is the source: the doctor
does not open a second connection to the PLC or the camera (a MELSEC port or a GigE camera
accepts one owner). When they are stopped, it reads the PLC's command words and looks for
the camera itself. In the modes where the PLC connects to the gateway there is nothing to read
before the gateway runs: the doctor then verifies the settings, the gateway's ports and the
OPC UA files, and says that the live check needs the running gateway.

The line-key check sends the key with an empty request to the line URL. The server checks
the key before anything else: 401 means the key was refused, and 422 means the key was
accepted and the empty request was then refused before any photo was recorded.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPConnection, HTTPSConnection
import errno
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import tomllib
from urllib.parse import quote, urlsplit

HERE = Path(__file__).resolve().parent
FRESH_SECONDS = 5.0
SERVER_ROLE = ("modbus-server", "opcua-server", "ethernet-ip-io")
CERTIFICATE_WARN_DAYS = 30
CLOCK_WARN, CLOCK_FAIL = 5.0, 60.0


class Context:
    def __init__(self, site_path, camera_path=None, key_file=None, now=time.time, camera_env=None):
        self.site_path, self.camera_path = Path(site_path), Path(camera_path) if camera_path else None
        self.key_file = Path(key_file) if key_file else Path.home() / ".config" / "modu-line" / "key.env"
        # camera.env sits next to key.env, where the installation puts both.
        self.camera_env = Path(camera_env) if camera_env else self.key_file.parent / "camera.env"
        self.now = now
        self.site = self.config = self.camera = None
        self.key = self.plc_password = None
        self.camera_values = {}
        self.server_date = None


CHECKS = []


def check(name):
    def wrap(func):
        CHECKS.append((name, func))
        return func
    return wrap


def _path(folder):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


def _masked(text, secrets=()):
    """Camera errors can quote the stream address; a password in it is never printed."""
    text = re.sub(r"://[^/@\s]+@", "://***@", str(text))
    for secret in filter(None, secrets):
        for form in (secret, quote(secret, safe="")):
            text = text.replace(form, "***")
    return text


def read_env_file(path):
    """KEY=VALUE lines as systemd's EnvironmentFile reads them: blank lines and lines starting
    with # or ; are ignored, one pair of surrounding quotes is dropped, a later line wins."""
    values = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line[0] in "#;" or "=" not in line:
            continue
        name, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[name.strip()] = value
    return values


def _signed_opc_ua(config):
    return config is not None and bool(config.opcua_certificate and config.opcua_key and config.opcua_trust)


def _status_file(path, now):
    """The JSON a running service writes, or None when it is missing or older than FRESH_SECONDS."""
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    updated = data.get("updatedAt")
    if not isinstance(updated, (int, float)) or abs(now() - updated) > FRESH_SECONDS:
        return None
    return data


@check("config")
def config_check(ctx):
    try:
        with ctx.site_path.open("rb") as handle:
            ctx.site = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as error:
        return "fail", f"설정 파일을 읽지 못했습니다: {type(error).__name__}"
    _path(HERE)
    from gateway import Config
    try:
        ctx.config = Config(**ctx.site)
    except (TypeError, ValueError) as error:
        return "fail", f"설정 값이 올바르지 않습니다: {error}"
    if ctx.camera_path is not None:
        _path(HERE.parent / "collector")
        from collector import load
        try:
            ctx.camera = load(ctx.camera_path)
        except (OSError, ValueError, tomllib.TOMLDecodeError) as error:
            return "fail", f"카메라 설정이 올바르지 않습니다: {error}"
    return "pass", f"모드 {ctx.config.mode}, PLC {ctx.config.host}:{ctx.config.port}"


def _secret_file(path, label, fix):
    """Problems with a file that holds a secret, and its values when it can be read."""
    if path.stat().st_mode & 0o077:
        return [f"{label}을 다른 계정이 읽을 수 있습니다. {fix}"], {}
    try:
        return [], read_env_file(path)
    except (OSError, UnicodeDecodeError):
        return [f"{label}을 읽지 못했습니다."], {}


@check("key-file")
def key_file_check(ctx):
    path = ctx.key_file
    if not path.is_file():
        return "fail", f"키 파일이 없습니다: {path}"
    problems, values = _secret_file(path, "키 파일", "chmod 600으로 바꾸십시오.")
    ctx.key = values.get("MODU_LINE_KEY") or None
    ctx.plc_password = values.get("MODU_LINE_PLC_PASSWORD") or None
    if not problems and not ctx.key:
        problems.append("키 파일에 MODU_LINE_KEY 값이 없습니다.")
    if not problems and _signed_opc_ua(ctx.config) and not ctx.plc_password:
        # The gateway service sees only key.env, so a password set elsewhere does not count.
        problems.append("서명·암호화 OPC UA에는 키 파일의 MODU_LINE_PLC_PASSWORD 값이 필요합니다. "
                        "없으면 게이트웨이가 시작하지 못합니다.")
    # camera.env is optional (the service reads it with `EnvironmentFile=-`): cameras without a password.
    has_camera_env = ctx.camera_env.is_file()
    if has_camera_env:
        found, ctx.camera_values = _secret_file(ctx.camera_env, "camera.env 파일", "chmod 600으로 바꾸십시오.")
        problems += found
    if problems:
        return "fail", " ".join(problems)
    return "pass", "키 파일이 있고 서비스 계정만 읽을 수 있습니다." + (
        " camera.env도 같습니다." if has_camera_env else "")


def key_probe(key):
    """The request the line-key check sends: the key and a form without a photo."""
    body = b"--modu-doctor--\r\n"
    return body, {"Authorization": "Bearer " + key, "Content-Type": "multipart/form-data; boundary=modu-doctor",
                  "Content-Length": str(len(body))}


def _target(ctx):
    url = urlsplit(ctx.config.inference_url)
    return url, url.hostname, url.port or (443 if url.scheme == "https" else 80)


@check("certificate")
def certificate_check(ctx):
    if ctx.config is None:
        return "skip", "설정을 먼저 고치십시오."
    url, host, port = _target(ctx)
    if url.scheme == "http":
        return "warn", "라인 주소가 HTTP입니다. 공장망 밖으로 나가면 HTTPS를 쓰십시오."
    try:
        context = ssl.create_default_context(cafile=ctx.config.certificate) if ctx.config.certificate \
            else ssl.create_default_context()
    except (OSError, ssl.SSLError):
        return "fail", "certificate에 지정한 CA 파일을 읽지 못했습니다."
    try:
        with socket.create_connection((host, port), 5) as raw, context.wrap_socket(raw, server_hostname=host) as tls:
            certificate = tls.getpeercert()
    except ssl.SSLCertVerificationError as error:
        reason = error.verify_message or str(error)
        if "expired" in reason:
            return "fail", "서버 인증서의 유효 기간이 지났습니다."
        if "Hostname mismatch" in reason or "IP address mismatch" in reason:
            return "fail", "서버 인증서의 이름이 라인 주소와 다릅니다."
        return "fail", f"서버 인증서를 신뢰할 수 없습니다: {reason}"
    except (OSError, ssl.SSLError) as error:
        return "fail", f"서버에 연결하지 못했습니다: {type(error).__name__}"
    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(certificate["notAfter"]), timezone.utc)
    days = (expires - datetime.fromtimestamp(ctx.now(), timezone.utc)).days
    if days < CERTIFICATE_WARN_DAYS:
        return "warn", f"서버 인증서가 {days}일 뒤 만료됩니다."
    return "pass", f"서버 인증서를 신뢰합니다. {days}일 뒤 만료됩니다."


@check("line-key")
def line_key_check(ctx):
    if ctx.config is None or not ctx.key:
        return "skip", "설정과 키 파일을 먼저 고치십시오."
    url, host, port = _target(ctx)
    body, headers = key_probe(ctx.key)
    try:
        if url.scheme == "https":
            context = ssl.create_default_context(cafile=ctx.config.certificate) if ctx.config.certificate \
                else ssl.create_default_context()
            connection = HTTPSConnection(host, port, timeout=5, context=context)
        else:
            connection = HTTPConnection(host, port, timeout=5)
        connection.request("POST", url.path + ("?" + url.query if url.query else ""), body, headers)
        response = connection.getresponse()
        response.read()
        status, date = response.status, response.getheader("Date")
        session_end = response.getheader("X-Session-End")
        connection.close()
    except (OSError, ssl.SSLError) as error:
        return "fail", f"라인 주소에 요청하지 못했습니다: {type(error).__name__}"
    if date:
        try:
            ctx.server_date = (parsedate_to_datetime(date).timestamp(), ctx.now())
        except (TypeError, ValueError):
            pass
    if status == 422:
        return "pass", "서버가 라인 키를 받아들였습니다."
    if status == 401 and session_end:
        # The server treated the request as a screen request: the path is not a line address.
        return "fail", "라인 주소의 경로가 올바르지 않습니다. /api/v2/projects/<프로젝트>/models/<모델>/infer 형식인지 확인하십시오."
    if status == 401:
        return "fail", "서버가 라인 키를 거부했습니다. 폐기되었거나 다른 프로젝트의 키입니다."
    if status == 429:
        return "warn", "요청이 너무 많아 서버가 잠시 거절했습니다. 1분 뒤 다시 확인하십시오."
    if status == 404:
        return "fail", "라인 주소의 경로가 올바르지 않습니다. 프로젝트와 모델 경로를 확인하십시오."
    return "fail", f"예상하지 못한 응답입니다: HTTP {status}"


@check("clock")
def clock_check(ctx):
    if ctx.now() < 1_735_689_600:  # 2025-01-01
        return "fail", "시계가 2025년 이전입니다. 시간 동기화(NTP)를 켜십시오."
    synchronized = None
    if shutil.which("timedatectl"):
        try:
            out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True,
                                 text=True, timeout=5).stdout.strip()
            synchronized = {"yes": True, "no": False}.get(out)
        except (OSError, subprocess.SubprocessError):
            pass
    if ctx.server_date is None:
        if synchronized is False:
            return "warn", "시간 동기화(NTP)가 되어 있지 않고 서버 시각과 비교하지 못했습니다."
        return "warn", "서버 시각과 비교하지 못했습니다(라인 키 확인 실패)."
    server, local = ctx.server_date
    skew = local - server
    if abs(skew) > CLOCK_FAIL:
        return "fail", f"서버 시각과 {skew:+.0f}초 차이가 납니다. 시간 동기화(NTP)를 확인하십시오."
    if abs(skew) > CLOCK_WARN or synchronized is False:
        return "warn", f"서버 시각과 {skew:+.1f}초 차이가 납니다." + (" 시간 동기화(NTP)가 꺼져 있습니다." if synchronized is False else "")
    return "pass", f"서버 시각과 {skew:+.1f}초 차이입니다."


def _bind_problem(host, port, kind):
    """Why the gateway could not listen on host:port, or None. Binds and closes at once; it
    does not accept a connection, so nothing that is running is disturbed."""
    try:
        family, _, proto, _, address = socket.getaddrinfo(host, port, type=kind, flags=socket.AI_PASSIVE)[0]
    except (OSError, IndexError):
        return f"{host} 주소를 찾지 못했습니다."
    with socket.socket(family, kind, proto) as sock:
        if kind == socket.SOCK_STREAM:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the gateway's servers do
        try:
            sock.bind(address)
        except OSError as error:
            name = "UDP" if kind == socket.SOCK_DGRAM else "TCP"
            if error.errno == errno.EADDRINUSE:
                return (f"{name} 포트 {port}를 이미 사용 중입니다. 게이트웨이가 이미 실행 중이라면 site.toml에 "
                        "status_file을 지정해 상태를 확인하십시오.")
            if error.errno == errno.EACCES:
                return f"이 계정은 {name} 포트 {port}를 열 수 없습니다(1024 미만 포트는 권한이 필요합니다)."
            if error.errno == errno.EADDRNOTAVAIL:
                return f"{host}는 이 컴퓨터의 주소가 아닙니다. 게이트웨이의 host를 확인하십시오."
            return f"{name} 포트 {port}를 열 수 없습니다: {type(error).__name__}"
    return None


def _opc_ua_files(config):
    """(problems, warnings) for the signed OPC UA files the gateway loads at start."""
    problems, warnings = [], []
    for label, path in (("서버 인증서(opcua_certificate)", config.opcua_certificate),
                        ("서버 개인 키(opcua_key)", config.opcua_key)):
        if not Path(path).is_file() or not os.access(path, os.R_OK):
            problems.append(f"{label} 파일을 읽지 못했습니다.")
    trust = config.opcua_trust
    if isinstance(trust, (str, os.PathLike)):
        folder = Path(trust)
        if not folder.is_dir() or not os.access(folder, os.R_OK | os.X_OK):
            problems.append("신뢰 폴더(opcua_trust)를 읽지 못했습니다.")
            return problems, warnings
        trusted = sorted(path for path in folder.glob("*.pem") if "-key" not in path.name)  # as the gateway lists them
    else:
        trusted = [Path(path) for path in trust]
    from cryptography import x509
    for path in trusted:
        try:
            x509.load_pem_x509_certificate(path.read_bytes())
        except (OSError, ValueError):
            problems.append(f"신뢰 인증서 {path.name}을 읽지 못했습니다.")
    if not trusted:
        warnings.append("신뢰 폴더에 PLC 인증서(.pem)가 없어 어떤 PLC도 접속하지 못합니다.")
    return problems, warnings


def _before_start(config):
    """The `plc` check in a mode where the PLC connects to the gateway and the gateway is not running."""
    problems, warnings, verified = [], [], [f"{config.host}의 TCP 포트 {config.port}"]
    found = _bind_problem(config.host, config.port, socket.SOCK_STREAM)
    if found:
        problems.append(found)
    if config.mode == "ethernet-ip-io":
        verified.append(f"UDP 포트 {config.io_port}")
        found = _bind_problem(config.host, config.io_port, socket.SOCK_DGRAM)
        if found:
            problems.append(found)
    if _signed_opc_ua(config):
        verified.append("OPC UA 인증서와 신뢰 폴더")
        found, warnings = _opc_ua_files(config)
        problems += found
    if problems:
        return "fail", "게이트웨이를 시작하기 전 확인에서 문제가 있습니다. " + " ".join(problems)
    note = ("게이트웨이가 실행 중이 아니어서 PLC가 접속하는지와 하트비트는 확인하지 못했습니다. "
            "시작 전 확인(설정, " + ", ".join(verified) + " 열기)은 통과했습니다. "
            "게이트웨이를 시작한 뒤 점검 명령을 다시 실행하면 PLC 연결과 하트비트를 확인합니다.")
    if warnings:
        return "warn", " ".join(warnings) + " " + note
    return "pass", note


@check("plc")
def plc_check(ctx):
    config = ctx.config
    if config is None:
        return "skip", "설정을 먼저 고치십시오."
    status = _status_file(config.status_file, ctx.now)
    if status is not None:
        if not status.get("connected"):
            return "fail", f"게이트웨이가 PLC와 연결되지 않았습니다: {status.get('linkError') or '연결 끊김'}"
        age = status.get("heartbeatAge")
        if age is None or age >= config.watchdog:
            return "fail", "PLC 하트비트가 바뀌지 않습니다. PLC 프로그램의 하트비트 증가를 확인하십시오."
        return "pass", f"게이트웨이가 PLC와 연결되어 있고 하트비트가 {age:.1f}초 전에 바뀌었습니다."
    if config.mode in SERVER_ROLE:
        return _before_start(config)
    _path(HERE)
    import asyncio
    from gateway import open_link

    async def read():
        async with asyncio.timeout(5):
            async with open_link(config) as link:
                return await link.read()
    try:
        words = asyncio.run(read())
    except Exception as error:  # every transport error is reported, none is raised
        return "fail", f"PLC 명령 워드를 읽지 못했습니다: {type(error).__name__}: {error}"
    return "pass", f"PLC 명령 워드를 읽었습니다: 부품 번호 {words[0]}, 하트비트 {words[1]}"


@check("spool")
def spool_check(ctx):
    config = ctx.config
    if config is None:
        return "skip", "설정을 먼저 고치십시오."
    if config.spool is None:
        return "skip", "카메라 수집기 대신 사진 경로(image)를 씁니다."
    folder = Path(config.spool)
    if not folder.is_dir():
        return "fail", f"스풀 폴더가 없습니다: {folder}"
    if not os.access(folder, os.W_OK | os.X_OK):
        return "fail", "이 계정이 스풀 폴더에 쓸 수 없습니다."
    if ctx.camera is not None and Path(ctx.camera["spool"]) != folder:
        return "fail", "게이트웨이와 카메라 수집기의 스풀 폴더가 다릅니다."
    return "pass", "스풀 폴더에 쓸 수 있습니다."


@check("camera")
def camera_check(ctx):
    camera = ctx.camera
    if camera is None:
        if ctx.config is not None and ctx.config.spool is None:
            return "skip", "카메라 수집기를 쓰지 않습니다."
        return "skip", "--camera 로 카메라 설정 파일을 지정하십시오."
    status = _status_file(camera.get("status_file"), ctx.now)
    if status is not None:
        if status.get("camera") != "up":
            return "fail", f"카메라 수집기가 카메라를 열지 못했습니다: {_masked(status.get('lastError') or '원인 미상')}"
        return "pass", f"카메라 수집기가 동작 중입니다(사진 {status.get('frames', 0)}장, 전달 {status.get('delivered', 0)}건)."
    with _camera_environment(ctx.camera_values):
        return _probe_camera(camera["camera"], ctx.camera_values)


@contextmanager
def _camera_environment(values):
    """The collector service's environment for the probe: camera.env over this shell's."""
    saved = {name: os.environ.get(name) for name in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _probe_camera(settings, values):
    secrets = [value for name, value in values.items() if "PASSWORD" in name.upper()]
    secrets.append(os.environ.get(settings.get("password_env") or "MODU_CAMERA_PASSWORD", ""))
    masked = lambda error: _masked(error, secrets)  # noqa: E731
    _path(HERE.parent / "collector")
    from collector import open_source
    if settings["kind"] == "genicam":
        producer = settings.get("producer")
        if not producer or not Path(producer).is_file():
            return "fail", "GenTL 생산자(.cti) 파일이 없습니다."
        try:
            devices = open_source(settings).discover()
        except Exception as error:
            return "fail", f"GenICam 카메라를 찾지 못했습니다: {type(error).__name__}: {masked(error)}"
        serials = [device.get("serial") for device in devices]
        wanted = settings.get("serial")
        if wanted and wanted not in serials:
            return "fail", f"일련번호 {wanted} 카메라가 없습니다. 찾은 카메라: {', '.join(map(str, serials)) or '없음'}"
        if not devices:
            return "fail", "GenICam 카메라가 응답하지 않습니다."
        return "pass", f"GenICam 카메라 {len(devices)}대를 찾았습니다."
    ffmpeg = settings.get("ffmpeg", "ffmpeg")
    if not (shutil.which(ffmpeg) or Path(ffmpeg).is_file()):
        return "fail", "ffmpeg 프로그램이 없습니다. RTSP·UVC 카메라에는 ffmpeg가 필요합니다."
    try:
        source = open_source(settings)
        source.open()
        try:
            end = time.monotonic() + 10
            frame = None
            while frame is None and time.monotonic() < end:
                frame = source.next(.2)
        finally:
            source.close()
    except Exception as error:
        return "fail", f"카메라 영상을 받지 못했습니다: {type(error).__name__}: {masked(error)}"
    if frame is None:
        return "fail", "10초 동안 카메라 영상이 한 장도 오지 않았습니다."
    return "pass", "카메라 영상을 받았습니다."


def run(ctx):
    rows, failed = [], False
    for name, func in CHECKS:
        try:
            status, detail = func(ctx)
        except Exception as error:  # a check that breaks is a failed check, not a crash
            status, detail = "fail", f"확인 중 오류: {type(error).__name__}: {error}"
        rows.append((name, status, detail))
        failed = failed or status == "fail"
    return rows, failed


def main(argv):
    parser = argparse.ArgumentParser(prog="doctor")
    parser.add_argument("config", type=Path)
    parser.add_argument("--camera", type=Path)
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--camera-env", type=Path, help="default: camera.env next to the key file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows, failed = run(Context(args.config, args.camera, args.key_file, camera_env=args.camera_env))
    if args.json:
        print(json.dumps([{"check": n, "status": s, "detail": d} for n, s, d in rows], ensure_ascii=False))
    else:
        for name, status, detail in rows:
            print(f"{name}\t{status}\t{detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
