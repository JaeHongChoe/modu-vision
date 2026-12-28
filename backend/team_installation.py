"""Linux host-level discovery for team installations, using kernel socket metadata."""

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import socket
import sys

PREFIX = "@modu-vision-team:"
WARNING = (
    "경고 [another_installation] 같은 서버에서 다른 검사 서비스가 실행 중입니다. "
    "여러 설치의 GPU 공유는 지원하지 않습니다. 기존 서비스를 임의로 중지하지 마십시오. "
    "관리자가 운영할 설치를 정하고 나머지 설치의 종료를 확인할 때까지 학습을 시작하지 마십시오."
)


def identity(data):
    return sha256(os.fsencode(Path(data).resolve())).hexdigest()


def warn_other_installation(data):
    own_identity = identity(data)
    try:
        with open("/proc/net/unix", encoding="utf-8", errors="replace") as table:
            for line in table:
                path = line.split(maxsplit=7)[-1].strip()
                if not path.startswith(PREFIX):
                    continue
                marker = re.fullmatch(r"([0-9a-f]{64}):[1-9][0-9]*", path[len(PREFIX):])
                if marker and marker[1] != own_identity:
                    print(WARNING, file=sys.stderr)
                    return
    except OSError:
        pass


@contextmanager
def running_installation(data):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as marker:
        try:
            marker.bind(f"\0{PREFIX[1:]}{identity(data)}:{os.getpid()}")
        except OSError:
            pass
        warn_other_installation(data)
        yield


PROXY_WARNING = (
    "경고 [proxy_client_address] 역방향 프록시가 접속한 기기의 주소(X-Forwarded-For)를 보내지 않은 요청이 "
    "{when}에 있었습니다. 이런 요청은 모두 같은 주소로 세므로 로그인 시도 한도를 모든 사용자가 함께 씁니다. "
    "프록시 설정에 'proxy_set_header X-Forwarded-For $remote_addr;'를 추가하고 프록시를 다시 읽게 하십시오."
)


def warn_proxy_address(data):
    """Behind a reverse proxy: say so when requests arrived without the client address in the last day."""
    from backend.credential_admission import proxy_warning

    seen = proxy_warning(data)
    if seen is not None:
        print(PROXY_WARNING.format(when=seen.astimezone().strftime("%Y-%m-%d %H:%M")), file=sys.stderr)


if __name__ == "__main__":
    warn_other_installation(sys.argv[1])
    warn_proxy_address(sys.argv[1])
