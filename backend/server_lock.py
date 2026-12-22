"""One server process per projects folder, whichever way the server is started.

The drift hold, the pass copies and the line answers read and write the same project under locks of this process. A
second server on the same folder would not see them, so it does not start."""
import asyncio
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

WAIT = 15.   # a server that was just stopped can still be finishing its last request
BUSY = ("이 데이터 폴더를 쓰는 서버가 이미 실행 중입니다. 데이터 폴더 하나에는 서버를 하나만 실행하십시오. "
        "실행 중인 서버를 중지한 뒤 다시 시작하십시오.")
_LOCK, _HELD = threading.Lock(), {}   # {folder: [descriptor, users]}: apps of one process share its lock


def _take(folder):
    if os.name == "nt":
        import msvcrt
        fd = os.open(folder / ".server.lock", os.O_RDWR | os.O_CREAT)
        take = lambda: msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # noqa: E731
    else:
        import fcntl
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        take = lambda: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # noqa: E731
    try:
        take()
    except OSError:
        os.close(fd)
        return None
    return fd


def acquire(folder):
    """Whether this process holds the folder now. The system frees it when the process ends, however it ends."""
    with _LOCK:
        if folder not in _HELD:
            fd = _take(folder)
            if fd is None:
                return False
            _HELD[folder] = [fd, 0]
        _HELD[folder][1] += 1
        return True


def release(folder):
    with _LOCK:
        held = _HELD[folder]
        held[1] -= 1
        if not held[1]:
            os.close(_HELD.pop(folder)[0])


@asynccontextmanager
async def only_server(folder):
    folder = Path(folder).resolve()
    until = time.monotonic() + WAIT
    while not acquire(folder):
        if time.monotonic() >= until:
            raise RuntimeError(BUSY)
        await asyncio.sleep(.25)
    try:
        yield
    finally:
        release(folder)
