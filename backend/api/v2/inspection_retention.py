"""Expire only service-created inspection copies on registered output volumes."""

import logging
import os
import re
import stat
import threading
import time

from fastapi import Request

from . import inspection_folders
from .errors import ApiV2Error

ATTRIBUTE = "user.modu_inspection_copied_at"
WATCH_FILE = re.compile(r"[a-f0-9]{32}-[0-9]+(?:-[^/]+)?\.[^/]+")
BATCH_DIRECTORY = re.compile(r"[a-f0-9]{32}-[a-f0-9]{32}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW if os.name == "posix" else 0


def retention_days():
    value = int(os.getenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0"))
    if value < 0:
        raise ValueError("검사 사본 보관 기간은 0 이상의 일수로 지정하십시오.")
    return value


def mark_copy(fd):
    if retention_days():
        try:
            os.setxattr(fd, ATTRIBUTE, str(int(time.time())).encode())
        except OSError as exc:
            raise ApiV2Error(503, "copy_retention_unavailable",
                             "검사 사본 보관 기한을 기록할 수 없습니다. 출력 폴더 설정을 확인하십시오.") from exc


def expire_files(directory, cutoff, pattern):
    for name in os.listdir(directory):
        if not pattern.fullmatch(name):
            continue
        try:
            original = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(original.st_mode) or original.st_uid != os.geteuid():
                continue
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            try:
                if not os.path.samestat(original, os.fstat(fd)):
                    continue
                copied_at = int(os.getxattr(fd, ATTRIBUTE))
                current = os.stat(name, dir_fd=directory, follow_symlinks=False)
                if copied_at <= cutoff and os.path.samestat(original, current):
                    os.unlink(name, dir_fd=directory)
            finally:
                os.close(fd)
        except (OSError, ValueError):
            # Unmarked files, unavailable volumes and concurrent removals are safe to leave.
            continue


def sweep(output, cutoff):
    for name in os.listdir(output):
        watch = name in ("합격", "불합격", "재검")
        if not watch and not BATCH_DIRECTORY.fullmatch(name):
            continue
        try:
            folder = os.open(name, DIRECTORY, dir_fd=output)
        except OSError:
            continue
        try:
            if watch:
                expire_files(folder, cutoff, WATCH_FILE)
                continue
            for label in os.listdir(folder):
                try:
                    category = os.open(label, DIRECTORY, dir_fd=folder)
                except OSError:
                    continue
                try:
                    expire_files(category, cutoff, re.compile(r"[0-9]+-.+"))
                finally:
                    os.close(category)
        finally:
            os.close(folder)


def start(app):
    days = retention_days()
    if not days:
        return
    if not hasattr(os, "setxattr"):
        raise ValueError("검사 사본 자동 삭제에는 확장 속성을 지원하는 서버가 필요합니다.")
    request = Request({"type": "http", "app": app})
    stop = app.state.inspection_shutdown

    def loop():
        while not stop.is_set():
            try:
                with inspection_folders.registry(request) as db:
                    rows = db.execute("select min(name) as name from folders where output is not null group by output").fetchall()
                for row in rows:
                    try:
                        with inspection_folders.registered(request, "output", row["name"], use=dict(
                                project=None, watch=False, copying=True)) as (_, fd):
                            sweep(fd, time.time() - days * 86400)
                    except (ApiV2Error, OSError):
                        logging.warning("검사 사본 보관 기한을 확인할 수 없습니다.")
            except Exception:
                logging.exception("검사 사본 보관 기한 점검 실패")
            stop.wait(3600)

    thread = threading.Thread(target=loop, name="InspectionCopyRetention", daemon=True)
    thread.start()
    from . import decision_records
    decision_records.background(app, thread)
