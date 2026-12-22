"""Resolve and authorize each HTTPS delivery before opening its numeric socket."""
from ipaddress import ip_address, ip_network
import base64
import json
import os
import subprocess
import sys
import time
import socket
from urllib.parse import urlsplit

import psutil
import urllib3


class DestinationError(ValueError):
    def __init__(self, message, code="invalid_url"):
        super().__init__(message)
        self.code = code


def normalized(value):
    address = ip_address(value.split("%", 1)[0])
    return getattr(address, "ipv4_mapped", None) or address


def local_addresses():
    return {
        normalized(item.address)
        for interface in psutil.net_if_addrs().values()
        for item in interface
        if item.family in (socket.AF_INET, socket.AF_INET6)
    }


def permitted_private(host, address):
    for entry in os.getenv("MODU_WEBHOOK_ALLOWLIST", "").lower().split(","):
        rule = entry.strip()
        if rule and rule == host:
            return True
        try:
            if address in ip_network(rule):
                return True
        except ValueError:
            continue
    return False


def destination(url):
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme != "https" or not host or parts.username is not None or parts.password is not None or "%" in host:
        raise DestinationError("인증 정보 없는 HTTPS 주소를 입력하십시오.")
    try:
        answers = socket.getaddrinfo(host, parts.port or 443, type=socket.SOCK_STREAM)
        addresses = [normalized(answer[4][0]) for answer in answers]
        local = local_addresses()
    except (OSError, ValueError) as exc:
        raise DestinationError("수신 주소를 확인할 수 없습니다.", "destination_unresolved") from exc
    for address in addresses:
        if (address in local or address.is_loopback or address.is_link_local or address.is_multicast
                or address.is_unspecified or address.is_reserved or getattr(address, "sixtofour", None)
                or getattr(address, "teredo", None)):
            raise DestinationError("서버 자체 주소 또는 통보 금지 대역입니다.", "destination_forbidden")
    if any(not address.is_global and not permitted_private(host, address) for address in addresses):
        raise DestinationError("설치 관리자가 MES 수신처를 허용 목록에 등록해야 합니다.", "destination_not_allowed")
    if not addresses:
        raise DestinationError("수신 주소를 확인할 수 없습니다.", "destination_unresolved")
    return parts, addresses[0]


def _post(url, data, headers):
    parts, address = destination(url)
    with urllib3.HTTPSConnectionPool(
        str(address), port=parts.port or 443, server_hostname=parts.hostname,
        assert_hostname=parts.hostname, cert_reqs="CERT_REQUIRED",
    ) as pool:
        target = parts.path or "/"
        if parts.query:
            target += "?" + parts.query
        response = pool.urlopen(
            "POST", target, body=data, headers={**headers, "Host": parts.netloc},
            retries=False, redirect=False, preload_content=False,
            timeout=urllib3.Timeout(connect=2, read=3),
        )
        try:
            return response.status
        finally:
            response.close()


DELIVERY_SECONDS = 6
_DELIVERY_HELPER = [sys.executable, os.path.abspath(__file__), "--deliver"]


def post(url, data, headers):
    from backend.engine.process_isolation import session_isolation
    deadline = time.monotonic() + DELIVERY_SECONDS
    payload = json.dumps([url, base64.b64encode(data).decode("ascii"), headers]).encode()
    # A resolver or slow TLS peer can outlive socket timeouts. Reap the whole
    # delivery process before the outbox records failure or starts another try.
    with subprocess.Popen(_DELIVERY_HELPER, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, **session_isolation()) as child:
        try:
            output, _ = child.communicate(payload, timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise urllib3.exceptions.TimeoutError("Webhook delivery timed out") from None
    if child.returncode:
        raise OSError("Webhook delivery failed")
    result = json.loads(output)
    if "refused" in result:
        raise DestinationError(result["refused"], result["code"])
    if "timeout" in result:
        raise urllib3.exceptions.TimeoutError("Webhook delivery timed out")
    return result["status"]


def _deliver_from_stdin():
    url, body, headers = json.load(sys.stdin)
    try:
        result = {"status": _post(url, base64.b64decode(body), headers)}
    except DestinationError as exc:
        result = {"refused": str(exc), "code": exc.code}
    except urllib3.exceptions.TimeoutError:
        result = {"timeout": True}
    print(json.dumps(result))


def list_refused(data):
    """Inspect existing destinations without printing secrets, query strings or paths."""
    from pathlib import Path
    import sqlite3
    from contextlib import closing

    for file in sorted((Path(data) / "projects").glob("*/v2/line-decisions.sqlite")):
        if any(path.is_symlink() for path in (file, file.parent, file.parent.parent)):
            continue
        try:
            with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                if not db.execute("select 1 from sqlite_master where name='hook'").fetchone():
                    continue  # no receiver has ever been registered
                urls = [url for (url,) in db.execute("select url from hook where url is not null")]
        except sqlite3.Error:
            # deploy/upgrade runs this between the new installation and the start. One project's ledger is no reason
            # to leave the server down: the start itself reports a store it cannot use.
            print(file.parent.parent.name, "판정 통보 주소를 확인하지 못했습니다(could not be checked). "
                  "시작한 뒤 이 프로젝트의 판정 기록과 통보 설정을 확인하십시오.", sep=" | ")
            continue
        for url in urls:
            try:
                destination(url)
            except DestinationError as exc:
                print(file.parent.parent.name, urlsplit(url).hostname, str(exc), sep=" | ")
            except ValueError:
                print(file.parent.parent.name, "판정 통보 주소의 형식이 올바르지 않습니다. 주소를 다시 저장하십시오.", sep=" | ")


if __name__ == "__main__":
    if sys.argv[1:] == ["--deliver"]:
        _deliver_from_stdin()
        sys.exit(0)
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("data", help="team data directory")
    list_refused(parser.parse_args().data)
