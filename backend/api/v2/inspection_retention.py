"""Expire only service-created inspection copies on registered output volumes.

A file is a copy when it carries the time the product copied it. That mark travels with the file into any folder a
person moves or copies it to, so the folder has to be the product's as well: it carries its own inode number, which a
copied folder does not share. Folders from before that mark are recognised by the name the product gives a copy folder,
and a class folder by the record of the run that wrote into it. Anything else stays and is named in the service log.
"""

from contextlib import closing
from functools import partial
import itertools
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
import time

from fastapi import Request

from . import inspection_folders
from backend import server_settings
from .display_names import TRIAL_PREFIX
from .errors import ApiV2Error

ATTRIBUTE = "user.modu_inspection_copied_at"
FOLDER = "user.modu_inspection_folder"
CLASS_PREFIX = "분류 · "
WATCH_FILE = re.compile(r"[a-f0-9]{32}-[0-9]+(?:-[^/]+)?\.[^/]+")
BATCH_FILE = re.compile(rf"(?:{re.escape(TRIAL_PREFIX)})?[0-9]+-[^/]+")
# <run id>-<copy id> until 2026-12-13, then <project>_<run time>_<run name>_복사 <copy time>.
BATCH_DIRECTORY = re.compile(r"[a-f0-9]{32}-[a-f0-9]{32}|[^/]+_복사 \d{4}-\d{2}-\d{2}_\d{6}(?:-\d+)?")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW if os.name == "posix" else 0


SETTING = "copy-retention-days"
# Copies are marked deep inside an inspection, without a request at hand. One server has one data folder.
_data_folder = None


def environment_days():
    value = int(os.getenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0"))
    if value < 0:
        raise ValueError("검사 사본 보관 기간은 0 이상의 일수로 지정하십시오.")
    return value


def retention_days(root=None):
    """The period in force now. A period saved on the screen wins over the environment. While the saved period cannot
    be read nothing is deleted: the environment may name a shorter one."""
    root = root or _data_folder
    if root is not None:
        try:
            saved = server_settings.load(root, SETTING)
        except server_settings.SettingUnreadable as exc:
            logging.warning("검사 사본을 지우지 않습니다. %s", exc)
            return 0
        if saved:
            return saved["value"]
    return environment_days()


def supported(fd):
    """Can this folder's volume carry the mark? Without it no copy could be told from other files."""
    if not hasattr(os, "setxattr"):
        return False
    try:
        os.setxattr(fd, "user.modu_retention_probe", b"1")
        os.removexattr(fd, "user.modu_retention_probe")
        return True
    except OSError:
        return False


def mark_copy(fd):
    _mark(fd, ATTRIBUTE, int(time.time()))


def mark_folder(fd):
    _mark(fd, FOLDER, os.fstat(fd).st_ino)


def _mark(fd, attribute, value):
    if retention_days():
        try:
            os.setxattr(fd, attribute, str(value).encode())
        except OSError as exc:
            raise ApiV2Error(503, "copy_retention_unavailable",
                             "검사 사본 보관 기한을 기록할 수 없습니다. 출력 폴더 설정을 확인하십시오.") from exc


def expire_files(directory, cutoff, pattern):
    removed = 0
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
                    removed += 1
            finally:
                os.close(fd)
        except (OSError, ValueError):
            # Unmarked files, unavailable volumes and concurrent removals are safe to leave.
            continue
    return removed


def folder_owner(fd):
    """True: the product created this very folder. False: a copy of such a folder. None: it carries no mark."""
    try:
        return int(os.getxattr(fd, FOLDER)) == os.fstat(fd).st_ino
    except (OSError, ValueError):
        return None


def holds_copies(fd, depth=2):
    """Does the start of this folder hold inspection copies? Only to report it: never a reason to delete."""
    with os.scandir(fd) as entries:
        for entry in itertools.islice(entries, 10):
            try:
                if entry.is_dir(follow_symlinks=False) and depth:
                    child = os.open(entry.name, DIRECTORY, dir_fd=fd)
                    try:
                        if holds_copies(child, depth - 1):
                            return True
                    finally:
                        os.close(child)
                elif entry.is_file(follow_symlinks=False):
                    child = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                    try:
                        os.getxattr(child, ATTRIBUTE)
                        return True
                    finally:
                        os.close(child)
            except OSError:
                continue
    return False


def recorded_by_run(projects, outputs, folder, label):
    """A class folder made before folders were marked: did a run write one of these files here, by its own record?"""
    with os.scandir(folder) as entries:
        names = [entry.name for entry in itertools.islice(entries, 200)]
    for name in names:
        found = re.match(r"([a-f0-9]{32})-([0-9]+)", name)
        for run in Path(projects).glob(f"*/v2/inspections/{found[1]}/run.sqlite") if found else ():
            try:
                with closing(sqlite3.connect(run.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
                    spec = json.loads(db.execute("select spec from run").fetchone()[0])
                    if (spec.get("watch") or {}).get("copyTo") in outputs and db.execute(
                            "select 1 from snapshots where pid=? and copied=1 and copiedLabel=? and copiedName=?",
                            (int(found[2]), label, name)).fetchone():
                        return True
            except (sqlite3.Error, ValueError, TypeError, AttributeError, OSError):
                continue
    return False


def expire_batch(output, name, folder, cutoff):
    """One copy folder made with ``판정별 폴더로 복사``. Returns the subfolders the product cannot vouch for."""
    marked = folder_owner(folder)
    unknown = []
    removed = 0
    for label in os.listdir(folder):
        try:
            category = os.open(label, DIRECTORY, dir_fd=folder)
        except OSError:
            continue
        try:
            # Before the marks existed the whole folder was published at once, subfolders included.
            if folder_owner(category) is marked:
                gone = expire_files(category, cutoff, BATCH_FILE)
                removed += gone
                if gone and not os.listdir(category):
                    os.rmdir(label, dir_fd=folder)
            elif holds_copies(category):
                unknown.append(f"{name}/{label}")
        except OSError:
            continue
        finally:
            os.close(category)
    if removed and not os.listdir(folder):
        os.rmdir(name, dir_fd=output)
    return unknown


def sweep(output, cutoff, recorded=lambda folder, label: False):
    """Delete expired copies in the folders the product created. Returns the folders that hold copies but whose
    origin the product cannot tell: those stay as they are."""
    unknown = []
    for name in os.listdir(output):
        if name.startswith("."):
            continue  # a copy being made
        try:
            folder = os.open(name, DIRECTORY, dir_fd=output)
        except OSError:
            continue
        try:
            marked = folder_owner(folder)
            if name in ("합격", "불합격", "재검"):
                expire_files(folder, cutoff, WATCH_FILE)
            elif name.startswith(CLASS_PREFIX) and (marked or marked is None and recorded(folder, name)):
                if marked is None:
                    # The record goes away with its project. Keep what it proved.
                    mark_folder(folder)
                expire_files(folder, cutoff, WATCH_FILE)
            elif not name.startswith(CLASS_PREFIX) and (marked or marked is None and BATCH_DIRECTORY.fullmatch(name)):
                unknown += expire_batch(output, name, folder, cutoff)
            elif holds_copies(folder):
                unknown.append(name)
        except (ApiV2Error, OSError):
            continue
        finally:
            os.close(folder)
    return sorted(unknown)


def start(app):
    """At server start, and again when a period is saved. The loop reads the period on every pass."""
    global _data_folder
    project_dir = getattr(app.state, "project_dir", None)
    root = _data_folder = Path(project_dir).resolve().parent if project_dir else None
    if not retention_days(root) or getattr(app.state, "copy_retention_loop", None) is app.state.inspection_shutdown:
        return
    if not hasattr(os, "setxattr"):
        raise ValueError("검사 사본 자동 삭제에는 확장 속성을 지원하는 서버가 필요합니다.")
    app.state.copy_retention_loop = app.state.inspection_shutdown
    request = Request({"type": "http", "app": app})
    stop = app.state.inspection_shutdown

    reported = {}

    def loop():
        while not stop.is_set():
            try:
                days = retention_days(root)
                rows = []
                if days:
                    with inspection_folders.registry(request) as db:
                        rows = db.execute("select name, output from folders where output is not null order by name").fetchall()
                outputs = {}
                for row in rows:
                    outputs.setdefault(row["output"], []).append(row["name"])
                for output, names in outputs.items():
                    recorded = partial(recorded_by_run, app.state.project_dir, names)
                    try:
                        with inspection_folders.registered(request, "output", names[0]) as (_, fd):
                            unknown = sweep(fd, time.time() - days * 86400, recorded)
                        if unknown != reported.get(output, []):
                            reported[output] = unknown
                            if unknown:
                                logging.warning("검사 사본 보관 기한 · 제품이 만든 폴더인지 확인할 수 없어 지우지 않았습니다. "
                                                "직접 확인하십시오. %s", ", ".join(map(repr, unknown)))
                    except (ApiV2Error, OSError):
                        logging.warning("검사 사본 보관 기한을 확인할 수 없습니다.")
            except Exception:
                logging.exception("검사 사본 보관 기한 점검 실패")
            stop.wait(3600)

    thread = threading.Thread(target=loop, name="InspectionCopyRetention", daemon=True)
    thread.start()
    from . import decision_records
    decision_records.background(app, thread)
