"""Commissioning checks for the line PC, run before the first part and whenever the line stops.

    python doctor.py site.toml [--camera camera.toml] [--key-file key.env] [--camera-env camera.env] [--json]

Each check prints its name, a status (pass, warn, fail or skip) and a detail in Korean, and
the command exits 1 when any check fails. It never inspects a part and never prints the key
or a password. It reads key.env and camera.env the way the services' EnvironmentFile does, so
the camera is probed with the password the collector service would use.

While the gateway or the collector is running, its status file is the source: the doctor
does not open a second connection to the PLC or the camera (a MELSEC port or a GigE camera
accepts one owner). When they are stopped, it reads the PLC's command words and looks for
the camera itself. It opens either one only where the service manager says that the service is
stopped: a status that is missing, old or cannot be read does not show that. In the modes where the PLC connects to the gateway there is nothing to read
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

import line_platform

HERE = Path(__file__).resolve().parent
FRESH_SECONDS = 5.0
SHARED_SECONDS = 2.0   # Windows refuses a reader for the moment in which a service replaces its status file
SERVER_ROLE = ("modbus-server", "opcua-server", "ethernet-ip-io")
CERTIFICATE_WARN_DAYS = 30
CLOCK_WARN, CLOCK_FAIL = 5.0, 60.0


class Context:
    def __init__(self, site_path, camera_path=None, key_file=None, now=time.time, camera_env=None):
        self.site_path, self.camera_path = Path(site_path), Path(camera_path) if camera_path else None
        self.key_file = Path(key_file) if key_file else line_platform.config_dir() / "key.env"
        # camera.env sits next to key.env, where the installation puts both.
        self.camera_env = Path(camera_env) if camera_env else self.key_file.parent / "camera.env"
        self.now = now
        self.site = self.config = self.camera = None
        self.key = self.plc_password = self.mqtt_password = None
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
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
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


def _read_status(path, wait=0.0):
    """``(what a service wrote last, None)``, ``(None, None)`` where there is no file, or ``(None, why it cannot be read)``.
    Windows refuses a reader for the moment in which the service replaces the file: look again for ``wait`` seconds."""
    end = time.monotonic() + wait
    while path:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("no status")
            return data, None
        except FileNotFoundError:
            break
        except (OSError, ValueError) as error:
            if not line_platform.sharing_error(error) or time.monotonic() >= end:
                return None, (f"상태 파일을 읽지 못했습니다({type(error).__name__}). 점검을 다시 실행하십시오. 계속되면 이 파일을 열어 둔 "
                              "프로그램과 파일 권한을 확인하십시오.")
            time.sleep(.02)
    return None, None


def _status_file(path, now):
    """The JSON a running service writes, or None when it is missing or older than FRESH_SECONDS. One look: for a caller
    that asks again itself (``commission``)."""
    return _fresh(_read_status(path)[0], now)


def _fresh(data, now):
    updated = (data or {}).get("updatedAt")
    if not isinstance(updated, (int, float)) or abs(now() - updated) > FRESH_SECONDS:
        return None
    return data


def _gateway_status(config, now):
    """``(what the running gateway writes or None, a sentence where its file cannot be read)``, for the rows that open
    nothing themselves."""
    data, unread = _read_status(getattr(config, "status_file", None), SHARED_SECONDS)
    return _fresh(data, now), unread and f"확인 필요: 게이트웨이의 {unread}"


def _service_status(service, path, now):
    """``(what the running service writes, None)``, or ``(None, why its state is not known)``. Neither: the service is
    stopped, and only then may the doctor open the camera or the PLC connection that it holds."""
    name, short = {"gateway": ("게이트웨이", "게이트웨이"), "collector": ("카메라 수집기", "수집기")}[service]
    data, unread = _read_status(path, SHARED_SECONDS)
    if unread:
        return None, f"{name}의 {unread}"
    if status := _fresh(data, now):
        return status, None
    runs = line_platform.service_runs(service)
    if runs is None:
        return None, (f"{name}의 최근 상태가 없고 {short} 서비스가 멈춰 있는지도 확인하지 못했습니다. {short} 서비스를 실행하는 계정으로 점검을 "
                      "다시 실행하십시오.")
    return None, (f"{name} 서비스는 실행 중이지만 상태 파일이 갱신되지 않습니다. {short} 로그와 라인 PC의 디스크를 확인한 뒤 점검을 다시 "
                  "실행하십시오." if runs else None)


def _old_status(path, now):
    """A sentence when the gateway's status file is there but too old to be used. None otherwise."""
    try:
        age = now() - float((_read_status(path, SHARED_SECONDS)[0] or {})["updatedAt"])
    except (ValueError, KeyError, TypeError):
        return None
    if abs(age) <= FRESH_SECONDS:
        return None
    since = f"{age:.0f}초" if age < 120 else f"{age / 60:.0f}분" if age < 7200 else f"{age / 3600:.0f}시간"
    return (f"게이트웨이 상태 파일이 {since} 전의 것이어서 쓰지 않았습니다. 게이트웨이를 멈춘 상태라면 정상입니다. 실행 중이라면 다른 프로그램이 "
            "이 파일을 열어 두었거나 라인 PC의 디스크가 느린 것입니다. 상태 폴더를 바이러스 검사와 백업에서 제외하십시오. 부품 판정은 이 "
            "파일과 관계없이 계속됩니다.")


@check("config")
def config_check(ctx):
    if line_platform.WINDOWS:
        try:
            line_platform.require_python()
            line_platform.require_system_path()
        except (ValueError, OSError) as error:
            return "fail", str(error)
    try:
        if line_platform.WINDOWS:
            line_platform.require_config(ctx.site_path)
            if ctx.camera_path is not None:
                line_platform.require_config(ctx.camera_path)
    except PermissionError as error:
        return "fail", str(error)   # which file or folder the path rule refuses
    try:
        ctx.site = tomllib.loads(ctx.site_path.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        return "fail", f"설정 파일을 읽지 못했습니다: {type(error).__name__}"
    _path(HERE)
    from gateway import Config
    try:
        ctx.config = Config(**ctx.site)
    except line_platform.EndpointError as error:
        return "fail", str(error)
    except (TypeError, ValueError) as error:
        return "fail", f"설정 값이 올바르지 않습니다: {error}"
    if ctx.camera_path is not None:
        _path(HERE.parent / "collector")
        from collector import load
        try:
            ctx.camera = load(ctx.camera_path)
        except (OSError, ValueError, tomllib.TOMLDecodeError) as error:
            return "fail", f"카메라 설정이 올바르지 않습니다: {error}"
    if line_platform.WINDOWS:
        try:
            line_platform.require_gateway(ctx.config)
            if ctx.camera:
                line_platform.require_camera(ctx.camera)
        except (PermissionError, ValueError) as error:
            return "fail", str(error)
    return "pass", f"모드 {ctx.config.mode}, PLC {ctx.config.host}:{ctx.config.port}"


def _secret_file(path, label, fix, reader=line_platform.GATEWAY):
    """Problems with a file that holds a secret, and its values when it can be read."""
    if not line_platform.private_file(path, reader):
        if line_platform.WINDOWS:
            return [f"{label}의 접근 권한을 확인하십시오. 서비스 계정과 관리자만 허용합니다."], {}
        return [f"{label}을 다른 계정이 읽을 수 있습니다. {fix}"], {}
    try:
        return [], read_env_file(path)
    except (OSError, UnicodeDecodeError):
        return [f"{label}을 읽지 못했습니다."], {}


@check("key-file")
def key_file_check(ctx):
    path = ctx.key_file
    if line_platform.WINDOWS:
        line_platform.local_path(path)
        line_platform.local_path(ctx.camera_env)
    if not path.is_file():
        return "fail", f"키 파일이 없습니다: {path}"
    problems, values = _secret_file(path, "키 파일", "chmod 600으로 바꾸십시오.")
    ctx.key = values.get("MODU_LINE_KEY") or None
    ctx.plc_password = values.get("MODU_LINE_PLC_PASSWORD") or None
    ctx.mqtt_password = values.get("MODU_LINE_MQTT_PASSWORD") or None
    if not problems and ctx.config and ctx.config.mqtt and not ctx.mqtt_password:
        problems.append("MQTT를 사용하려면 키 파일에 MODU_LINE_MQTT_PASSWORD를 지정하십시오.")
    if not problems and not ctx.key:
        problems.append("키 파일에 MODU_LINE_KEY 값이 없습니다.")
    if not problems and _signed_opc_ua(ctx.config) and not ctx.plc_password:
        # The gateway service sees only key.env, so a password set elsewhere does not count.
        problems.append("서명·암호화 OPC UA에는 키 파일의 MODU_LINE_PLC_PASSWORD 값이 필요합니다. "
                        "없으면 게이트웨이가 시작하지 못합니다.")
    # camera.env is optional (the service reads it with `EnvironmentFile=-`): cameras without a password.
    has_camera_env = ctx.camera_env.is_file()
    if has_camera_env:
        found, ctx.camera_values = _secret_file(ctx.camera_env, "camera.env 파일", "chmod 600으로 바꾸십시오.", line_platform.COLLECTOR)
        problems += found
    if problems:
        return "fail", " ".join(problems)
    return "pass", "키 파일과 접근 권한을 확인했습니다." + (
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
        return "fail", "서버가 라인 키를 거부했습니다. 회수되었거나 다른 프로젝트의 키입니다."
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
    if not line_platform.WINDOWS and shutil.which("timedatectl"):
        try:
            out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True,
                                 encoding="utf-8", timeout=5).stdout.strip()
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
        if kind == socket.SOCK_STREAM and not line_platform.WINDOWS:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the gateway's servers do
        try:
            sock.bind(address)
        except OSError as error:
            name = "UDP" if kind == socket.SOCK_DGRAM else "TCP"
            if error.errno in (errno.EADDRINUSE, 10048):
                return (f"{name} 포트 {port}를 이미 사용 중입니다. 게이트웨이가 이미 실행 중이라면 site.toml에 "
                        "status_file을 지정해 상태를 확인하십시오.")
            if line_platform.WINDOWS and error.errno in (errno.EACCES, 10013):
                return f"{name} 포트 {port}의 사용 권한과 예약 여부를 확인하십시오."
            if error.errno == errno.EACCES:
                return f"이 계정은 {name} 포트 {port}를 열 수 없습니다(1024 미만 포트는 권한이 필요합니다)."
            if error.errno in (errno.EADDRNOTAVAIL, 10049):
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


def spool_trouble(status, config):
    """A sentence when a file of the spool could not be changed for the last part, or kept the gateway's PLC cycle
    standing long enough to stop its heartbeat or to use up the part's time. None otherwise."""
    spool = status.get("spool") or {}
    if spool.get("part") is None or spool["part"] != status.get("lastPart"):
        return None
    if spool.get("error"):
        return (f"마지막 부품에서 게이트웨이가 스풀 파일을 바꾸지 못했습니다({spool['error']}). 게이트웨이 서비스 계정에 스풀 폴더의 "
                "쓰기 권한이 있는지, 다른 프로그램이 이 파일을 열어 두지 않는지 확인하십시오.")
    hold = spool.get("hold")
    if not isinstance(hold, (int, float)) or hold < min(config.watchdog, config.deadline) / 2:
        return None
    return (f"마지막 부품에서 게이트웨이가 스풀 파일 작업에 {hold:.1f}초 동안 멈춰 있었습니다. 그동안 게이트웨이 하트비트와 "
            "부품 처리가 함께 멈춥니다. 라인 PC의 디스크 상태와 스풀 폴더의 백신 검사 설정을 확인하십시오.")


def store_trouble(status, config):
    """A sentence when the last part spent the larger part of its time waiting for its own record on disk, long enough
    to run out of time or to miss the PLC's heartbeat. None otherwise."""
    stores = status.get("stores") or {}
    if stores.get("part") is None or stores["part"] != status.get("lastPart"):
        return None
    record, result, seconds = (stores.get(name) or 0 for name in ("record", "result", "seconds"))
    waited = record + result
    if waited <= seconds / 2 or waited < min(config.watchdog, config.deadline) / 2:
        return None
    return (f"마지막 부품은 {seconds:.1f}초 가운데 {waited:.1f}초를 라인 PC의 디스크 저장에 썼습니다(부품 기록 {record:.1f}초 · 판정 결과 "
            f"{result:.1f}초). "
            + ("게이트웨이는 부품 기록을 저장한 뒤에만 사진을 요청합니다. " if record >= result else
               "게이트웨이는 판정 결과의 저장을 부품의 기한까지 기다립니다. 기한이 되면 불합격은 저장 전이라도 PLC에 내보내고, 그 밖의 판정은 "
               "재검이 됩니다. ")
            + "라인 PC의 디스크 상태와 스풀 폴더의 백신 검사 설정을 확인하십시오.")


def cycle_trouble(status, config):
    """A sentence when the gateway's PLC cycle stood during the last part, long enough to stop its heartbeat or to use up
    the part's time. The disk with the records of the parts cannot do that: the cycle does not wait for it."""
    cycle = status.get("cycle") or {}
    if cycle.get("part") is None or cycle["part"] != status.get("lastPart"):
        return None
    seconds = cycle.get("seconds") or 0
    if seconds < min(config.watchdog, config.deadline) / 2:
        return None
    return (f"마지막 부품에서 게이트웨이의 PLC 주기가 {seconds:.1f}초 동안 멈춰 있었습니다. 그동안 게이트웨이 하트비트와 부품 처리가 함께 "
            "멈춥니다. 라인 PC의 부하와 절전 설정, PLC 통신 상태를 확인하십시오.")


def time_trouble(status, config):
    """What on the line PC took the time of the last part, as one text, or None."""
    return " ".join(filter(None, (cycle_trouble(status, config), store_trouble(status, config)))) or None


def received(config):
    """What the PLC says it took differs from what the gateway answered (receipts.py), as one text, or None."""
    _path(HERE)
    from receipts import differences
    found = differences(photo_folder(config))
    if not found or not found["count"]:
        return None
    parts = ", ".join(map(str, found["passed"][:20])) + (" 등" if len(found["passed"]) > 20 else "")
    return (f"PLC가 받은 결과가 게이트웨이가 보낸 결과와 다른 부품이 {found['count']}건 있습니다. {found['last']}"
            + (f" 합격으로 처리된 부품 {len(found['passed'])}건의 번호: {parts}." if found["passed"] else "")
            + ("" if found["told"] else " 이 사실을 서버에 아직 알리지 못했습니다.")
            + " 확인을 마치면 점검 명령에 --received-checked를 붙여 실행하십시오. 그 전에는 같은 종류를 다시 알리지 않습니다.")


def photo_folder(config):
    from gateway import TemplateFrames
    return Path(config.spool) if config.spool else TemplateFrames(config.image, config.deadline).folder


@check("plc")
def plc_check(ctx):
    config = ctx.config
    if config is None:
        return "skip", "설정을 먼저 고치십시오."
    status, unknown = _service_status("gateway", config.status_file, ctx.now)
    if status is not None:
        if status.get("commissioning"):
            # Left over from an interrupted commissioning run: every part is a recheck until restarted.
            return "fail", "게이트웨이가 시운전 모드로 실행 중입니다. 게이트웨이 서비스를 다시 시작하십시오."
        if not status.get("connected"):
            return "fail", f"게이트웨이가 PLC와 연결되지 않았습니다: {status.get('linkError') or '연결 끊김'}"
        age, stood = status.get("heartbeatAge"), spool_trouble(status, config) or time_trouble(status, config)
        if age is None or age >= config.watchdog:
            # While the gateway stands it does not read the PLC's heartbeat either: name its own stop first.
            return "fail", ((f"{stood} " if stood else "")
                            + "PLC 하트비트가 바뀌지 않습니다. PLC 프로그램의 하트비트 증가를 확인하십시오.")
        if status.get("marksMissing"):
            return "fail", ("PLC가 명령 워드를 바꾸면서 시작 표시와 완료 표시를 바꾸지 않습니다. 이 명령은 처리하지 않습니다. PLC "
                            "프로그램을 명령 9워드, 상태 18워드의 예제에 맞추십시오.")
        detail = f"게이트웨이가 PLC와 연결되어 있고 하트비트가 {age:.1f}초 전에 바뀌었습니다."
        if status.get("receiptsFailed"):
            return "fail", (f"PLC가 받은 결과를 라인 PC에 저장하지 못해 다음 부품을 받지 않습니다({status['receiptsFailed']}). 스풀이 있는 "
                            "디스크의 여유 공간과 폴더 권한을 확인하십시오.")
        found = received(config)
        if found:
            return "fail", f"{detail} {found}"
        if stood:
            return "warn", f"{detail} {stood}"
        if status.get("receivedUnknown"):
            return "warn", (f"{detail} 시작한 뒤 PLC가 무엇을 받았는지 확인하지 못한 부품이 {status['receivedUnknown']}건 있습니다. PLC 프로그램이 "
                            "결과를 정한 스캔에 단계 3과 받은 결과를 함께 쓰고 대기 응답까지 유지하는지 확인하십시오.")
        if status.get("rejectsAsRecheck"):
            return "warn", (f"{detail} 시작한 뒤 불합격을 보냈으나 PLC가 재검으로 정한 부품이 {status['rejectsAsRecheck']}건 있습니다. PLC의 부품 "
                            "타이머가 먼저 끝났으면 정상이며, 되풀이되면 부품 타이머와 PLC 프로그램을 확인하십시오.")
        return "pass", detail
    old = _old_status(config.status_file, ctx.now)
    if unknown:
        return "fail", " ".join(filter(None, (
            received(config), old, f"확인 필요: PLC 상태를 알 수 없습니다. {unknown} 게이트웨이가 사용 중일 수 있는 PLC 연결은 점검에서 열지 "
            "않습니다.")))
    state, detail = _without_status(config)
    return state, " ".join(filter(None, (old, detail)))


def _without_status(config):
    """The `plc` check when the gateway is stopped."""
    found = received(config)
    if found:
        return "fail", found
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


# One fact about this version, not about the site: it is shown wherever photos come from.
NO_PASS = (" 이 버전은 라인에서 합격을 내보내지 않습니다. 사진이 어느 트리거의 부품을 촬영한 것인지 증명하는 카메라가 아직 없으므로, "
           "모델이 합격으로 본 부품은 재검입니다(사유 capture_unproven 또는 line_pass_not_released). 불합격은 그대로 PLC에 전달됩니다.")
FILE_PHOTOS = ("사진 폴더에 쓸 수 있습니다. 카메라는 PLC가 '준비'를 받은 뒤에 촬영하고 저장해야 합니다. 그 전에 저장된 사진은 이 부품에 "
               "사용하지 않고 따로 검사합니다.")


def _refused(folder, status=None):
    """What the server does not take, as a text or None, and how many photos and reports were put aside."""
    _path(HERE)
    from refusals import PHOTO, records
    found, status, texts = records(folder), status or {}, []
    photos = sum(record["kind"] == PHOTO for record in found)
    if found:
        reasons = ", ".join(sorted({record["reason"] for record in found})[:5])
        texts.append(f"서버가 거절해 더 보내지 않는 사진 {photos}장, 전달 실패 보고 {len(found) - photos}건이 있습니다(사유 {reasons}). 사진은 "
                     "unattributed 폴더에 그대로 있고 검사되지 않았습니다. 원인을 고친 뒤 점검 명령에 --send-again을 붙여 실행하면 다시 "
                     "보냅니다. 고칠 수 없으면 사진을 사람이 확인하십시오.")
    if status.get("sendingStopped"):
        texts.append(f"서버가 라인 키를 거절해 부품 번호 없는 사진과 보고를 보내지 않습니다(사유 {status['sendingStopped']}). 라인 키를 확인해 "
                     "key.env를 고치고 게이트웨이를 다시 시작하십시오.")
    return " ".join(texts) or None, photos


def _waiting(folder, status):
    """What the gateway still owes the server, and rejects that no PLC and no part number got."""
    def photos(name):
        try:
            return sum(entry.name.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"))
                       for entry in os.scandir(folder / name))
        except OSError:
            return 0

    apart, old, status = photos("unattributed") - _refused(folder)[1], photos("discarded"), status or {}
    held = photos("held")
    if status.get("sendingDelayed") and (apart or status.get("undelivered")):
        yield f"마지막 전송이 실패해 간격을 두고 다시 보냅니다(사유 {status['sendingDelayed']})."
    if apart > 0:
        yield (f"서버가 아직 받지 못했거나 어느 부품인지 확인되지 않은 사진 {apart}장이 unattributed 폴더에서 검사를 기다립니다. "
               "게이트웨이가 부품 사이에 검사합니다. 시운전 중에는 운영 사진이 시운전이 끝날 때까지 기다립니다. 줄지 않으면 검사 서버 연결을 확인하십시오.")
    if held:
        yield (f"운영 중에 찍혔는지 시운전 중에 찍혔는지 알 수 없는 사진 {held}장이 held 폴더에 있습니다. 자동으로 검사하지 않으므로 "
               "사람이 사진을 확인한 뒤 옮기거나 삭제하십시오.")
    if old:
        yield (f"이전 버전이 남긴 사진 {old}장이 discarded 폴더에 있습니다. 서버가 받았는지 알 수 없고 자동으로 검사하거나 지우지 "
               "않으므로, 확인한 뒤 옮기거나 삭제하십시오.")
    if status.get("undelivered"):
        yield (f"PLC에 전달하지 않은 합격 {status['undelivered']}건을 서버에 아직 알리지 못했습니다. 서버 기록에는 합격으로 남아 있으므로 "
               "서버 연결과 버전을 확인하십시오.")
    if status.get("unattributedRejects"):
        yield (f"부품을 알 수 없는 사진에서 불합격이 {status['unattributedRejects']}건 나왔습니다. PLC에는 전달되지 않습니다. 서버의 "
               "결정 기록에서 부품 번호가 없는 불합격을 확인하십시오.")


@check("spool")
def spool_check(ctx):
    config = ctx.config
    if config is None:
        return "skip", "설정을 먼저 고치십시오."
    if config.spool is None:
        folder = photo_folder(config)
        if not folder.is_dir():
            return "fail", f"{line_platform.NO_PHOTO_FOLDER}{folder}"
        if not os.access(folder, os.W_OK | os.X_OK):
            return "fail", f"이 계정이 사진 폴더의 파일을 옮길 수 없습니다: {folder}"
        status, unread = _gateway_status(config, ctx.now)
        refused, waiting = _refused(folder, status)[0], list(filter(None, (*_waiting(folder, status), unread)))
        return ("fail", " ".join([refused, *waiting])) if refused else ("warn", " ".join([FILE_PHOTOS + NO_PASS, *waiting]))
    folder = Path(config.spool)
    if not folder.is_dir():
        return "fail", f"스풀 폴더가 없습니다: {folder}"
    if line_platform.WINDOWS:
        try:
            line_platform.require_spool(folder)
        except OSError:
            return "fail", "스풀 폴더의 소유자와 두 서비스의 수정 권한을 확인하십시오."
    elif not os.access(folder, os.W_OK | os.X_OK):
        return "fail", "이 계정이 스풀 폴더에 쓸 수 없습니다."
    if ctx.camera is not None and Path(ctx.camera["spool"]) != folder:
        return "fail", "게이트웨이와 카메라 수집기의 스풀 폴더가 다릅니다."
    status, unread = _gateway_status(config, ctx.now)
    refused, waiting = _refused(folder, status)[0], list(filter(None, (*_waiting(folder, status), unread)))
    if refused:
        return "fail", " ".join([refused, *waiting])
    return "warn" if waiting else "pass", " ".join(["스풀 폴더에 쓸 수 있습니다.", *waiting])


@check("camera")
def camera_check(ctx):
    camera = ctx.camera
    if camera is None:
        if ctx.config is not None and ctx.config.spool is None:
            return "skip", "카메라 수집기를 쓰지 않습니다."
        return "skip", "--camera 로 카메라 설정 파일을 지정하십시오."
    return _camera_check(ctx, camera["camera"], camera.get("status_file"))


NO_TIMESTAMP = ("하드웨어 트리거 카메라의 사진에 카메라 시각(타임스탬프)이 없습니다. 이 상태에서는 모든 부품이 "
                "재검입니다. 카메라 설정 도구에서 장치 타임스탬프(청크 데이터의 Timestamp 또는 카메라의 타임스탬프 "
                "기능)를 켜거나 camera.trigger를 software로 바꾸십시오.")


def _hardware_trigger(settings):
    return settings.get("trigger", "hardware" if settings["kind"] == "genicam" else "free") == "hardware"


def _camera_check(ctx, settings, path):
    state, detail = _camera_state(ctx, settings, path)
    return ("warn", detail + NO_PASS) if state == "pass" else (state, detail)


def _camera_state(ctx, settings, path):
    status, unknown = _service_status("collector", path, ctx.now)
    if unknown:
        return "fail", (f"확인 필요: 카메라 상태를 알 수 없습니다. {unknown} 수집기가 사용 중일 수 있는 카메라는 점검에서 열지 않습니다.")
    if status is not None:
        if status.get("camera") != "up":
            return "fail", f"카메라 수집기가 카메라를 열지 못했습니다: {_masked(status.get('lastError') or '원인 미상')}"
        if _hardware_trigger(settings) and status.get("timestamps") is False:
            return "fail", NO_TIMESTAMP
        detail = f"카메라 수집기가 동작 중입니다(사진 {status.get('frames', 0)}장, 전달 {status.get('delivered', 0)}건)."
        if status.get("trigger") in ("hardware", "software") and not status.get("clockVerified"):
            detail += " 카메라 시각 확인 전이므로 다음 부품 몇 개는 재검입니다(사유 camera_clock_unverified)."
        if status.get("not_kept"):
            detail += f" 부품을 알 수 없는 사진 {status['not_kept']}장을 보관하지 못했습니다. 수집기 로그를 확인하십시오."
        return "pass", detail
    values = ctx.camera_values
    if line_platform.WINDOWS:
        settings = settings.copy()
        name = settings.pop("password_env", "MODU_CAMERA_PASSWORD")
        values = {"MODU_CAMERA_PASSWORD": values.get(name, "")}
    with _camera_environment(values):
        return _probe_camera(settings, values)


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
        if _hardware_trigger(settings):
            return _probe_timestamp(settings, masked, len(devices))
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


def _probe_timestamp(settings, masked, count):
    """A hardware-triggered camera fires only for the PLC: take one software-triggered photo instead
    and check that it carries the camera's own time. The collector sets the trigger again on start."""
    from collector import open_source
    try:
        source = open_source(dict(settings, trigger="software"))
        source.open()
        try:
            end, frame = time.monotonic() + 5, None
            while frame is None and time.monotonic() < end:
                source.trigger()
                frame = source.next(.5)
        finally:
            source.close()
    except Exception as error:
        return "fail", f"카메라 시각을 확인할 사진을 받지 못했습니다: {type(error).__name__}: {masked(error)}"
    if frame is None:
        return "fail", "촬영 명령에 응답한 사진이 없어 카메라 시각(타임스탬프)을 확인하지 못했습니다."
    if frame.device_seconds is None:
        return "fail", NO_TIMESTAMP
    return "pass", f"GenICam 카메라 {count}대를 찾았고 사진에 카메라 시각이 있습니다."


def part_code_check(ctx):
    if not ctx.camera or ctx.camera.get("part_code") != ctx.config.part_code:
        return "fail", "두 설정 파일의 part_code를 맞추고 --camera로 카메라 설정을 지정하십시오."
    try:
        import zxingcpp
        from part_code import decode
        if not callable(zxingcpp.read_barcodes) or not callable(decode):
            raise ImportError
    except (ImportError, AttributeError):
        return "fail", "부품 코드 판독기를 설치하십시오."
    if "code_camera" in ctx.camera:
        path = ctx.camera.get("status_file")
        return _camera_check(ctx, ctx.camera["code_camera"], Path(path).with_suffix(".code.json") if path else None)
    return "pass", "검사 사진에서 부품 코드를 읽도록 설정했습니다."


def mqtt_check(ctx):
    from mqtt_output import connection, Outbox
    settings = ctx.config.mqtt
    if not ctx.mqtt_password:
        return "fail", "키 파일의 MQTT 암호와 접근 권한을 확인하십시오."
    try:
        if line_platform.WINDOWS:
            line_platform.require_mqtt(settings)
            # This check runs as an administrator; the gateway runs as its own service account.
            line_platform.require_service_outbox(settings)
        Outbox(settings)
        with connection(settings, ctx.mqtt_password):
            pass
    except PermissionError as error:
        return "fail", str(error)
    except Exception as error:
        return "fail", f"MQTT 대기열, 브로커 연결 및 인증을 확인하십시오({type(error).__name__})."
    # A running gateway reports notifications it could not store (counted since it started).
    status, unread = _gateway_status(getattr(ctx, "config", None), getattr(ctx, "now", None))
    state = (status or {}).get("mqtt") or {}
    if state.get("unavailable"):
        return "fail", "실행 중인 게이트웨이가 MQTT 대기열을 열지 못했습니다. 게이트웨이 로그를 확인하십시오."
    lost = state.get("lost")
    if isinstance(lost, int) and lost > 0:
        return "warn", (f"실행 중인 게이트웨이가 시작 후 MQTT 알림 {lost}건을 저장하지 못했습니다. "
                        "해당 부품은 PLC 기록과 대조하고 게이트웨이 로그와 디스크를 확인하십시오.")
    others = state.get("otherRecipients")
    if isinstance(others, int) and others > 0:
        return "warn", (f"MQTT 수신처를 바꾸기 전의 알림 {others}건이 이전 대기열에 남아 있습니다. 새 수신처로는 보내지 않습니다. "
                        "해당 부품은 PLC 기록과 대조하거나 이전 수신처로 되돌려 전송을 마치십시오.")
    if unread:
        return "warn", f"MQTT 대기열과 브로커 인증을 확인했습니다. 저장하지 못한 알림이 있는지는 확인하지 못했습니다. {unread}"
    return "pass", "MQTT 대기열과 브로커 인증을 확인했습니다. 메시지는 발행하지 않았습니다."


def services_check(ctx):
    return line_platform.service_status(ctx.camera_path is not None)


def run(ctx, *, services=False):
    rows, failed = [], False
    for name, func in CHECKS + ([("services", services_check)] if services else []):
        try:
            status, detail = func(ctx)
        except Exception as error:  # a check that breaks is a failed check, not a crash
            status, detail = "fail", f"확인 중 오류: {type(error).__name__}: {error}"
        rows.append((name, status, detail))
        failed = failed or status == "fail"
        if line_platform.WINDOWS and status == "fail" and name in ("config", "key-file"):
            # Never connect, launch a decoder or read a key on an untrusted site.
            rows.extend((n, "skip", "설정과 키 파일을 먼저 확인하십시오.") for n, _ in CHECKS[len(rows):])
            break
    else:
        if ctx.config and (ctx.config.part_code or (ctx.camera and ctx.camera.get("part_code"))):
            status, detail = part_code_check(ctx)
            rows.append(("part-code", status, detail))
            failed |= status == "fail"
        if ctx.config and ctx.config.mqtt:
            if ctx.config.mqtt.get("insecure"):
                rows.append(("mqtt-tls", "warn", "MQTT 암호와 결과가 평문으로 전송됩니다. TLS를 사용하십시오."))
            status, detail = mqtt_check(ctx)
            rows.append(("mqtt", status, detail))
            failed |= status == "fail"
    return rows, failed


def main(argv):
    parser = argparse.ArgumentParser(prog="doctor")
    parser.add_argument("config", type=Path)
    parser.add_argument("--camera", type=Path)
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--camera-env", type=Path, help="default: camera.env next to the key file")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--received-checked", action="store_true",
                        help="PLC가 받은 결과의 차이를 모두 확인했습니다. 다음 차이는 다시 알립니다.")
    parser.add_argument("--send-again", action="store_true",
                        help="서버가 거절한 사진과 보고를 다시 보냅니다. 원인을 고친 뒤에 쓰십시오.")
    if line_platform.WINDOWS:
        parser.add_argument("--before-start", action="store_true", help="Windows 서비스 상태 점검만 생략합니다.")
    args = parser.parse_args(argv)
    try:
        if line_platform.WINDOWS:
            line_platform.require_cold_boot()
        ctx = Context(args.config, args.camera, args.key_file, camera_env=args.camera_env)
    except (OSError, ValueError, KeyError):
        rows, failed = [("config", "fail", "Windows 빠른 시작을 끄고 설정 경로와 레지스트리 조회 권한을 확인하십시오.")], True
    else:
        if args.received_checked or args.send_again:
            if config_check(ctx)[0] == "fail":   # it reads the settings; nothing is changed for a site that is not right
                print("설정이 올바르지 않아 --received-checked와 --send-again을 실행하지 않았습니다.", file=sys.stderr)
            else:
                _path(HERE)
                from receipts import acknowledge
                from refusals import send_again
                folder = photo_folder(ctx.config)
                if args.received_checked:
                    print(f"받은 결과의 차이 {acknowledge(folder)}건을 확인한 것으로 기록했습니다.", file=sys.stderr)
                if args.send_again:
                    print(f"거절된 {send_again(folder)}건을 다시 보냅니다.", file=sys.stderr)
        rows, failed = run(ctx, services=line_platform.WINDOWS and not args.before_start)
    if args.json:
        print(json.dumps([{"check": n, "status": s, "detail": d} for n, s, d in rows], ensure_ascii=False))
    else:
        for name, status, detail in rows:
            print(f"{name}\t{status}\t{detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
