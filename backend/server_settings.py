"""Settings an administrator saves on the screen, one small file each under ``<data>/server-settings``.

A saved value wins over the environment value, because the installer always writes the environment file and a value
nobody can override there would make the screen useless. Clearing the saved value returns to the environment.
A file that cannot be read is an error, never a default: these values decide what the server deletes.

Standard library only. The scheduled backup reads them while the server is stopped.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import tempfile
from threading import RLock

# The single server process handles concurrent administrator requests on different threads.
# Hold through comparison and replacement, including the files describing the copy period.
backup_lock = RLock()
retention_lock = RLock()

FOLDER = "server-settings"
LIMITS = {"backup-keep": (1, 9999), "copy-retention-days": (0, 36500),
          # Not saved by a person: since when the environment names this period (inspection_retention.rule).
          "copy-retention-environment": (1, 36500),
          # Nor this one: the data was put back to an earlier time, so an administrator has to save the period again.
          "copy-retention-confirm": (1, 1)}


class SettingUnreadable(ValueError):
    """The file exists but does not hold a value this version understands."""


def _path(root, name):
    if name not in LIMITS:
        raise KeyError(name)
    return Path(root) / FOLDER / f"{name}.json"


def valid(name, value):
    low, high = LIMITS[name]
    return type(value) is int and low <= value <= high


def load(root, name):
    """``{"value", "at", "by"}`` and what was saved with it, or None when nothing was saved."""
    path = _path(root, name)
    try:
        if path.parent.is_symlink():
            raise SettingUnreadable(f"서버 설정 폴더가 바로 가기입니다. {path.parent}")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SettingUnreadable(f"서버 설정 파일을 읽을 수 없습니다. {path}") from exc
    with os.fdopen(fd, "rb") as stream:
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError
            row = json.loads(stream.read(4096))
            if not isinstance(row, dict) or not valid(name, row.get("value")):
                raise ValueError
            return dict(row, at=str(row["at"]), by=str(row["by"]))
        except (OSError, ValueError, KeyError, RecursionError) as exc:
            raise SettingUnreadable(f"서버 설정 파일의 내용을 확인할 수 없습니다. {path}") from exc


def _sync(folder):
    fd = os.open(folder, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(root, name, value, by, **more):
    """Replace the saved value in one step; None removes it. A full disk leaves the previous value in place.
    ``more``: what the reader of this one setting needs beside the value."""
    path = _path(root, name)
    if path.parent.is_symlink():
        raise SettingUnreadable(f"서버 설정 폴더가 바로 가기입니다. {path.parent}")
    if value is None:
        path.unlink(missing_ok=True)
        if path.parent.is_dir():
            _sync(path.parent)
        return
    if not valid(name, value):
        raise ValueError("허용 범위를 벗어난 값입니다.")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    row = dict(more, value=value, at=datetime.now(timezone.utc).isoformat(), by=by)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{name}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(row, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _sync(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)
