"""Last completed measurement of folders left by a rollback. Never walk them on the request thread."""
from pathlib import Path
import os
import stat
import threading
import time

from backend.upgrade_return import AFTER


def _measure(data):
    folders = []
    for parent, prefix in ((data.parent, data.name), (data, ""), (data / "backups", "")):
        if parent.is_symlink() or not parent.exists():
            continue
        for path in parent.iterdir():
            if (path.name.startswith(prefix) and AFTER.fullmatch(path.name[len(prefix):])
                    and not path.is_symlink() and path.is_dir()):
                folders.append(path)

    def failed(error):
        raise error

    total, linked = 0, set()
    for path in folders:
        for _, _, names, fd in os.fwalk(path, onerror=failed, follow_symlinks=False):
            for name in names:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    continue
                if info.st_nlink > 1:
                    key = info.st_dev, info.st_ino
                    if key in linked:
                        continue
                    linked.add(key)
                total += info.st_size
    return len(folders), total


_lock = threading.Lock()
_cached = {}
_active = set()


def _refresh(data):
    result = "업데이트를 되돌린 뒤 남은 폴더의 용량을 확인하지 못했습니다. 관리자는 폴더의 읽기 권한을 확인하십시오."
    try:
        count, size = _measure(data)
        result = None
        if count:
            unit = "GiB" if size >= 1024**3 else "MiB" if size >= 1024**2 else None
            amount = f"{size / (1024**3 if unit == 'GiB' else 1024**2):,.1f} {unit}" if unit else f"{size:,}바이트"
            result = (f"업데이트를 되돌린 뒤 남은 .after-upgrade 폴더 {count:,}개에 {amount}의 파일이 있습니다. "
                      "관리자는 사진과 판정을 현장 기록과 대조하고 별도 저장 장치에 백업한 뒤 필요한 기록을 모두 옮겼는지 확인하고 정리하십시오.")
    except OSError:
        pass
    finally:
        with _lock:
            _cached[data] = (time.monotonic(), result)
            _active.remove(data)


def notice(data: Path):
    with _lock:
        previous = _cached.get(data)
        if data not in _active and (not previous or time.monotonic() - previous[0] >= 3600):
            _active.add(data)
            try:
                threading.Thread(target=_refresh, args=(data,), daemon=True).start()
            except RuntimeError:   # no room for one more thread now: the next look tries again
                _active.discard(data)
        return previous[1] if previous else None
