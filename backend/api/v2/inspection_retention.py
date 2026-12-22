"""Expire only service-created inspection copies on registered output volumes.

A file is a copy when it carries the time the product copied it. That mark travels with the file into any folder a
person moves or copies it to, so the folder has to be the product's as well: it carries its own inode number, which a
copied folder does not share. Folders from before that mark are recognised by the name the product gives a copy folder,
and a class folder by the record of the run that wrote into it. Anything else stays and is named in the service log.
"""

from contextlib import closing
from dataclasses import dataclass
import errno
from functools import partial
import itertools
import json
import logging
import math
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
ENVIRONMENT = "copy-retention-environment"
COUNT_SECONDS = 10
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


@dataclass(frozen=True)
class Rule:
    """A period applies to the copies written after it was set. An administrator may include the ones that were there."""
    days: int
    after: float | None  # None: every copy
    included: int | None = None  # how many earlier copies the administrator confirmed

    def covers(self, copied_at):
        return self.after is None or copied_at > self.after


def rule(root=None):
    """While it cannot be told since when a period is in force it covers nothing, so nothing is deleted."""
    root = root or _data_folder
    days = retention_days(root)
    unknown = Rule(days, math.inf)
    if not days or root is None:
        return unknown
    try:
        row = server_settings.load(root, SETTING) or server_settings.load(root, ENVIRONMENT)
    except server_settings.SettingUnreadable as exc:
        logging.warning("검사 사본을 지우지 않습니다. %s", exc)
        return unknown
    if not row or row["value"] != days:
        return unknown
    after, included = row.get("after", False), row.get("included")
    if after is None and type(included) is int:
        return Rule(days, None, included)
    return Rule(days, after) if type(after) in (int, float) else unknown


def note_environment(root):
    """The environment file does not say since when it names its period. The first start that meets a period notes it."""
    try:
        days = environment_days()
        noted = server_settings.load(root, ENVIRONMENT)
        if (noted or {}).get("value", 0) != days:
            server_settings.save(root, ENVIRONMENT, days or None, "", after=time.time())
    except (server_settings.SettingUnreadable, OSError) as exc:
        # Without the note nothing is deleted. The server has to start all the same.
        logging.warning("서비스 환경의 검사 사본 보관 기한을 적용한 시각을 기록하지 못해 사본을 지우지 않습니다. %s", exc)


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


def expire_files(directory, cutoff, pattern, covers=lambda copied_at: True):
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
                if copied_at <= cutoff and covers(copied_at) and os.path.samestat(original, current):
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


def expire_batch(output, name, folder, cutoff, covers):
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
                gone = expire_files(category, cutoff, BATCH_FILE, covers)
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


def _made_here(name, folder, marked, recorded):
    """"watch": photos lie in this folder. "batch": in its subfolders. None: the product did not create it."""
    if name in ("합격", "불합격", "재검"):
        return "watch"
    if name.startswith(CLASS_PREFIX):
        return "watch" if marked or marked is None and recorded(folder, name) else None
    return "batch" if marked or marked is None and BATCH_DIRECTORY.fullmatch(name) else None


def sweep(output, cutoff, recorded=lambda folder, label: False, covers=lambda copied_at: True):
    """Delete expired copies the period covers in the folders the product created. Returns the folders that hold
    copies but whose origin the product cannot tell: those stay as they are."""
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
            made = _made_here(name, folder, marked, recorded)
            if made == "watch":
                if marked is None and name.startswith(CLASS_PREFIX):
                    # The record goes away with its project. Keep what it proved.
                    mark_folder(folder)
                expire_files(folder, cutoff, WATCH_FILE, covers)
            elif made == "batch":
                unknown += expire_batch(output, name, folder, cutoff, covers)
            elif holds_copies(folder):
                unknown.append(name)
        except (ApiV2Error, OSError):
            continue
        finally:
            os.close(folder)
    return sorted(unknown)


class CopiesUnknown(Exception):
    """The copies cannot all be counted. Never shown or confirmed as a number."""


def _subfolders(parent):
    for name in os.listdir(parent):
        try:
            fd = os.open(name, DIRECTORY, dir_fd=parent)
        except OSError as exc:
            if exc.errno in (errno.ENOTDIR, errno.ELOOP, errno.ENOENT):
                continue
            raise
        try:
            yield name, fd
        finally:
            os.close(fd)


def _copied_times(directory, pattern):
    for name in os.listdir(directory):
        if not pattern.fullmatch(name):
            continue
        try:
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
                continue
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        except FileNotFoundError:
            continue
        try:
            yield int(os.getxattr(fd, ATTRIBUTE))
        except ValueError:
            continue
        except OSError as exc:
            if exc.errno != getattr(errno, "ENODATA", None):
                raise
        finally:
            os.close(fd)


def count_copies(output, recorded=lambda folder, label: False):
    """The time of every copy ``sweep`` could delete one day. Raises OSError when a folder cannot be read."""
    for name, folder in _subfolders(output):
        if name.startswith("."):
            continue
        marked = folder_owner(folder)
        made = _made_here(name, folder, marked, recorded)
        if made == "watch":
            yield from _copied_times(folder, WATCH_FILE)
        elif made == "batch":
            for _, category in _subfolders(folder):
                if folder_owner(category) is marked:
                    yield from _copied_times(category, BATCH_FILE)


def _outputs(request):
    with inspection_folders.registry(request) as db:
        rows = db.execute("select name, output from folders where output is not null order by name").fetchall()
    outputs = {}
    for row in rows:
        outputs.setdefault(row["output"], []).append(row["name"])
    return outputs


def existing_copies(request, before, covers):
    """(copies written before ``before``, how many of them ``covers`` leaves out) in every registered output folder."""
    if not hasattr(os, "getxattr"):
        return 0, 0  # no copy was ever marked here
    deadline, total, left_out = time.monotonic() + COUNT_SECONDS, 0, 0
    for names in _outputs(request).values():
        recorded = partial(recorded_by_run, request.app.state.project_dir, names)
        try:
            with inspection_folders.registered(request, "output", names[0]) as (_, fd):
                for copied_at in count_copies(fd, recorded):
                    if time.monotonic() > deadline:
                        raise CopiesUnknown("출력 폴더에 사본이 많아 제한 시간 안에 모두 세지 못했습니다.")
                    if copied_at < before:
                        total += 1
                        left_out += not covers(copied_at)
        except (ApiV2Error, OSError) as exc:
            raise CopiesUnknown(f"출력 폴더 ‘{names[0]}’의 사본을 모두 읽을 수 없습니다.") from exc
    return total, left_out


def start(app):
    """At server start, and again when a period is saved. The loop reads the period on every pass."""
    global _data_folder
    project_dir = getattr(app.state, "project_dir", None)
    root = _data_folder = Path(project_dir).resolve().parent if project_dir else None
    if root is not None:
        note_environment(root)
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
                now = rule(root)
                for output, names in (_outputs(request) if now.days else {}).items():
                    recorded = partial(recorded_by_run, app.state.project_dir, names)
                    try:
                        with inspection_folders.registered(request, "output", names[0]) as (_, fd):
                            unknown = sweep(fd, time.time() - now.days * 86400, recorded, now.covers)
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
