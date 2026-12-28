"""Delete expired inspection copies on registered output folders, and only those the server can prove it wrote.

Proof is the record in ``copy_records``, never a name or a mark: the file lies in the registered output, at the recorded
path, it belongs to the account of the service, and its size, modification time, file number and content are those of the
moment it was written. To make sure that the file which is checked is the file which is removed, it first gets a private
name. A file somebody publishes under the old name meanwhile is not touched.

``rule`` says which copies the period covers: those written after it was set. A shorter one, or one after a time without
any, must not delete at once what people kept under the earlier setting. An administrator may include the copies that
were there, with their number (server_care.set_copy_retention). While the period, or since when it is in force, cannot be
read, nothing is deleted.

Everything else stays, is counted per output folder with the reason, and is shown to the administrator.
"""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
import logging
import math
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import sys
import threading
import time
import uuid

from fastapi import Request

from backend import server_settings
from . import copy_records, inspection_folders
from .display_names import TRIAL_PREFIX
from .errors import ApiV2Error

# Releases before the record put this mark on a copy. It travels with the file into any folder, so it proves nothing;
# it only helps to count the copies that are left for a person to remove.
EARLIER_MARK = "user.modu_inspection_copied_at"
WATCH_FILE = re.compile(r"[a-f0-9]{32}-[0-9]+(?:-[^/]+)?\.[^/]+")
BATCH_FILE = re.compile(rf"(?:{re.escape(TRIAL_PREFIX)})?[0-9]+-[^/]+")
# <run id>-<copy id> until 2026-12-13, then <project>_<run time>_<run name>_복사 <copy time>.
BATCH_FOLDER = re.compile(r"[a-f0-9]{32}-[a-f0-9]{32}|[^/]+_복사 \d{4}-\d{2}-\d{2}_\d{6}(?:-\d+)?")
ASIDE = ".modu-expired-"
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW if os.name == "posix" else 0
FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK if os.name == "posix" else 0
BATCH = 200
SURVEY_SECONDS = 86400
LEFT = {"not_expired": "기한 전", "before_period": "보관 기한을 정하기 전에 저장",
        "changed": "기록한 뒤 내용이나 파일이 바뀜", "owner": "서비스 계정의 파일이 아님", "input": "입력 폴더 안",
        "folder_changed": "출력 폴더가 다른 폴더로 바뀜", "unavailable": "읽거나 지울 수 없음"}


SETTING = "copy-retention-days"
ENVIRONMENT = "copy-retention-environment"
COUNT_SECONDS = 10


def environment_days():
    value = int(os.getenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0"))
    if value < 0:
        raise ValueError("검사 사본 보관 기간은 0 이상의 일수로 지정하십시오.")
    return value


@dataclass(frozen=True)
class Rule:
    """Which copies the period covers. Read again at every check, never kept."""
    days: int
    after: float | None  # covers what was written after this. None: every copy. math.inf: none
    included: int | None = None  # how many earlier copies the administrator confirmed
    unknown: str = ""  # why it cannot be told what the period covers; nothing is deleted then

    @property
    def since(self):
        return -math.inf if self.after is None else self.after

    def covers(self, written_at):
        return written_at > self.since


def rule(root):
    """The period in force now. One saved on the screen wins over the environment. While the saved one cannot be read
    the environment does not stand in for it: it may name a shorter one."""
    try:
        saved = server_settings.load(root, SETTING)
        days = saved["value"] if saved else environment_days()
        if not days:
            return Rule(0, math.inf)
        row = saved or server_settings.load(root, ENVIRONMENT)
    except server_settings.SettingUnreadable as exc:
        return Rule(0, math.inf, unknown=f"보관 기한을 읽을 수 없어 사본을 지우지 않습니다. {exc}")
    after, included = (row.get("after", False), row.get("included")) if row and row["value"] == days else (False, None)
    if after is None and type(included) is int:
        return Rule(days, None, included)
    if type(after) in (int, float) and math.isfinite(after):
        return Rule(days, after)
    return Rule(days, math.inf, unknown="보관 기한을 언제부터 적용했는지 확인할 수 없어 사본을 지우지 않습니다. 보관 기한을 다시 저장하십시오.")


def note_environment(root):
    """The environment file does not say since when it names its period. The first start that meets a period notes it."""
    days = environment_days()
    try:
        noted = server_settings.load(root, ENVIRONMENT)
        if (noted or {}).get("value", 0) != days:
            server_settings.save(root, ENVIRONMENT, days or None, "", after=time.time())
    except (server_settings.SettingUnreadable, OSError) as exc:
        # Without the note nothing is deleted. The server has to start all the same.
        logging.getLogger(__name__).warning(
            "서비스 환경의 검사 사본 보관 기한을 적용한 시각을 기록하지 못해 사본을 지우지 않습니다. %s", exc)


def _identity(info):
    return info.st_dev, info.st_ino


class Inputs:
    """The input folders of every registration. Nothing inside one is ever deleted, however the path is written."""

    def __init__(self, paths):
        self.paths = {Path(path) for path in paths} | {Path(os.path.realpath(path)) for path in paths}
        self.identities = set()
        for path in self.paths:
            try:
                self.identities.add(_identity(os.stat(path)))
            except OSError:
                pass

    def hold(self, path):
        return any(path.is_relative_to(own) for own in self.paths)

    def are(self, fd):
        return _identity(os.fstat(fd)) in self.identities


@dataclass
class Report:
    removed: int = 0
    left: Counter = field(default_factory=Counter)


class Kept(Exception):
    """Why a recorded copy stays."""


class Gone(Exception):
    """Nothing is at the recorded path any more."""


def _open_folder(output, parts, inputs):
    """The folder of a recorded copy, opened without following a link. Raises Kept inside an input folder."""
    fd = os.dup(output)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            if inputs.are(fd):
                raise Kept("input")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _put_back(output, aside, folder, name):
    """The file under the private name is not the recorded one. It returns to its name, or beside a newer file."""
    path = PurePosixPath(name)
    for candidate in (name, f"{path.stem} (보존 {uuid.uuid4().hex[:8]}){path.suffix}"):
        try:
            os.link(aside, candidate, src_dir_fd=output, dst_dir_fd=folder, follow_symlinks=False)
            os.unlink(aside, dir_fd=output)
            return
        except FileExistsError:
            continue
        except OSError:
            # No hard links on this volume.
            try:
                os.stat(candidate, dir_fd=folder, follow_symlinks=False)
            except FileNotFoundError:
                os.rename(aside, candidate, src_dir_fd=output, dst_dir_fd=folder)
                return


def _remove(output, row, inputs, aside):
    """Remove one expired copy. Raises Kept or Gone when there is nothing to remove."""
    record = copy_records.Written(row["size"], row["mtime_ns"], row["ino"], row["sha256"])
    path = PurePosixPath(row["path"])
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise Kept("changed")
    try:
        folder = _open_folder(output, path.parts[:-1], inputs)
    except FileNotFoundError as exc:
        raise Gone from exc
    except OSError as exc:
        raise Kept("changed" if stat_is_link_or_file(output, path) else "unavailable") from exc
    try:
        try:
            if row["aside"] is None or not _exists(output, aside):
                info = os.stat(path.name, dir_fd=folder, follow_symlinks=False)
                if not record.looks_like(info):
                    raise Kept("changed")
                if info.st_uid != os.geteuid():
                    raise Kept("owner")
                os.rename(path.name, aside, src_dir_fd=folder, dst_dir_fd=output)
        except FileNotFoundError as exc:
            raise Gone from exc
        same = False
        try:
            fd = os.open(aside, FILE, dir_fd=output)
            try:
                before = os.fstat(fd)
                same = (record.looks_like(before) and before.st_uid == os.geteuid()
                        and copy_records.digest(fd) == record.sha256
                        and record.looks_like(os.fstat(fd))
                        and os.path.samestat(before, os.stat(aside, dir_fd=output, follow_symlinks=False)))
            finally:
                os.close(fd)
            if same:
                os.unlink(aside, dir_fd=output)
        finally:
            if not same:
                _put_back(output, aside, folder, path.name)
        if not same:
            raise Kept("changed")
    except OSError as exc:
        raise Kept("unavailable") from exc
    finally:
        os.close(folder)


def _return(output, row, inputs):
    """An interrupted check gave this copy a private name, and the period in force now does not cover it: its own name
    comes back."""
    path = PurePosixPath(row["path"])
    try:
        folder = _open_folder(output, path.parts[:-1], inputs)
        try:
            _put_back(output, row["aside"], folder, path.name)
        finally:
            os.close(folder)
    except OSError as exc:
        raise Kept("unavailable") from exc


def _exists(folder, name):
    try:
        os.stat(name, dir_fd=folder, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def stat_is_link_or_file(output, path):
    """Did a person put a link or a file where the server had a folder?"""
    for depth in range(1, len(path.parts)):
        try:
            if not stat.S_ISDIR(os.stat(str(PurePosixPath(*path.parts[:depth])), dir_fd=output,
                                        follow_symlinks=False).st_mode):
                return True
        except OSError:
            return False
    return False


def sweep(db, registration, output, fd, cutoff, inputs=(), stop=lambda: False, *, since):
    """Delete the recorded copies of one registration written after ``since`` (``Rule.since``) and up to ``cutoff``.
    ``fd`` is its opened output folder. With ``since`` math.inf nothing is deleted.
    not_expired, before_period and folder_changed are opening counts, while other reasons accrue as encountered
    and can differ for files moved during the pass (a move behind the last path waits for the next check)."""
    report, inputs = Report(), Inputs(inputs)
    own = (registration, str(output))
    root_ino = os.fstat(fd).st_ino
    if inputs.hold(Path(output)) or inputs.are(fd):
        report.left["input"] = db.execute("select count(*) from copies where registration=? and output=?", own).fetchone()[0]
        return report

    changes = copy_records.changes_for(fd)
    with changes.checking(stop) as revision:
        if revision is None:
            return report
    # Even a long scan of copies that have not expired must not hold up a rename.
    report.left["folder_changed"] = db.execute(
        "select count(*) from copies where registration=? and output=? and root_ino<>?",
        (*own, root_ino)).fetchone()[0]
    report.left["before_period"], report.left["not_expired"] = db.execute(
        """select count(*) filter(where written_at<=?), count(*) filter(where written_at>? and written_at>?)
           from copies where registration=? and output=? and root_ino=? and aside is null""",
        (since, since, cutoff, *own, root_ino)).fetchone()
    after = ""
    while True:
        revision = changes.revision
        rows = db.execute("""select * from copies where registration=? and output=? and root_ino=?
                             and (written_at>? and written_at<=? or aside is not null) and path>? order by path limit ?""",
                          (*own, root_ino, since, cutoff, after, BATCH)).fetchall()
        todo = [row for row in rows if not any(part.startswith(".") for part in PurePosixPath(row["path"]).parts)]
        names = {row["path"]: ASIDE + uuid.uuid4().hex for row in todo if row["aside"] is None}
        with changes.checking(stop) as current:
            if current is None:
                return report
            if current != revision:
                continue
            if not rows:
                break
            if not todo:
                after = rows[-1]["path"]
                continue
            changes.reserved = names
            changes.revision += 1  # a count overlapping a private name must start this folder again
            revision = changes.revision
        try:
            finished, stopped = _sweep(db, own, fd, cutoff, inputs, stop, since, changes, revision, todo, report)
            if stopped:
                return report
            if finished:
                after = finished
        finally:
            with changes.ready:
                changes.reserved = None
                changes.ready.notify_all()
    _remove_empty_folders(db, own, root_ino, fd, since, cutoff, inputs, changes, stop)
    return report


def _sweep(db, own, fd, cutoff, inputs, stop, since, changes, revision, rows, report):
    """One page. Both commits are outside the rename lock. A move can cancel a reservation up
    to the moment this check takes the file. The private name identifies exactly the row we
    reserved even if a publication has taken its place before the second commit."""
    registration, output = own
    pending = changes.reserved
    with db:
        db.executemany("""update copies set aside=? where registration=? and path=? and ino=?
                          and written_at=? and aside is null""",
                       ((pending[row["path"]], registration, row["path"], row["ino"], row["written_at"])
                        for row in rows if row["aside"] is None))
    settled = []
    i, stopped = 0, False
    while i < len(rows):
        original = rows[i]
        path = original["path"]
        name = original["aside"] or pending[path]
        # A publication can reuse the same path. Re-read after a handover, never
        # hold the output lock during a database read, and act on one file at most.
        published = changes.publications
        row = db.execute("select * from copies where registration=? and path=? and aside=?",
                         (registration, path, name)).fetchone()
        with changes.checking(stop) as current:
            if current != revision:
                stopped = current is None
                break  # reread only the unfinished part, even if a move crossed the cursor
            if published != changes.publications:
                continue
            i += 1
            pending.pop(path, None)
            if row is None:
                continue  # a newer publication owns this name
            if original["aside"] is None:
                row = dict(row, aside=None)  # reserved by this check, not interrupted
            try:
                _expire(row, output, fd, since, cutoff, inputs, name)
                report.removed += 1
                settled.append((registration, path, name))
            except Gone:
                settled.append((registration, path, name))
            except Kept as reason:
                report.left[str(reason)] += 1
                if not _still_aside(fd, name):
                    pending[path] = name
    with db:
        db.executemany("delete from copies where registration=? and path=? and aside=?", settled)
        db.executemany("update copies set aside=null where registration=? and path=? and aside=?",
                       ((registration, path, name) for path, name in pending.items()))
    return (rows[i - 1]["path"] if i else None), stopped


def _expire(row, output, fd, since, cutoff, inputs, name):
    aside = row["aside"] is not None and _still_aside(fd, name)
    if not row["written_at"] > since:
        if aside:
            _return(fd, row, inputs)
        raise Kept("before_period")
    if row["written_at"] > cutoff and not aside:
        # An interrupted check got no further than the record of a private name.
        raise Kept("not_expired")
    if inputs.hold(Path(output) / row["path"]):
        raise Kept("input")
    _remove(fd, row, inputs, name)


def _still_aside(output, aside):
    try:
        return _exists(output, aside)
    except OSError:
        return True


def _remove_empty_folders(db, own, root_ino, output, since, cutoff, inputs, changes, stop):
    """A folder the server made for one set of copies goes with its last copy. rmdir refuses one that holds anything."""
    done = []
    for row in db.execute("""select path,ino,written_at from folders where registration=? and output=? and root_ino=?
                             and written_at>? and written_at<=? order by length(path) desc, path""",
                          (*own, root_ino, since, cutoff)).fetchall():
        path = PurePosixPath(row["path"])
        if path.is_absolute() or ".." in path.parts or not path.parts or any(p.startswith(".") for p in path.parts):
            continue
        with changes.checking(stop) as revision:
            if revision is None:
                break
            try:
                parent = _open_folder(output, path.parts[:-1], inputs)
                try:
                    info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                    if not stat.S_ISDIR(info.st_mode) or info.st_ino != row["ino"]:
                        done.append((own[0], row["path"], row["ino"], row["written_at"]))  # a person's folder now has this name
                    elif not inputs.hold(Path(own[1]) / path) and _identity(info) not in inputs.identities:
                        os.rmdir(path.name, dir_fd=parent)
                        done.append((own[0], row["path"], row["ino"], row["written_at"]))
                finally:
                    os.close(parent)
            except FileNotFoundError:
                done.append((own[0], row["path"], row["ino"], row["written_at"]))
            except (Kept, OSError):
                continue
    with db:
        db.executemany("delete from folders where registration=? and path=? and ino=? and written_at=?", done)


def _unrecorded(db, output, parts, names):
    """Look up one page of names in the same directory, without holding the output lock."""
    prefix = "/".join(parts) + "/" if parts else ""
    paths = [prefix + name for name in names]
    slots = ",".join(["?"] * len(paths))
    recorded = {row[0] for row in db.execute(
        f"select path from copies where output=? and path in ({slots})", (str(output), *paths))}
    return [name for name, path in zip(names, paths) if path not in recorded]


def _candidate_pages(db, output, fd, stop, unread):
    """The walk holds no output lock. A missing record here is only a reason to look again."""
    for here, names, files, folder in os.fwalk(".", dir_fd=fd, follow_symlinks=False, onerror=unread.append):
        names[:] = sorted(name for name in names if not name.startswith("."))
        parts = PurePosixPath(here).parts
        batch = bool(parts and BATCH_FOLDER.fullmatch(parts[0]))
        # Check even empty directories, and do not spend the entire walk on one large directory.
        for start in range(0, len(files) or 1, BATCH):
            if stop():
                unread.append(None)
                return
            matches = [name for name in files[start:start + BATCH] if not name.startswith(".") and (
                WATCH_FILE.fullmatch(name) or batch and BATCH_FILE.fullmatch(name) or _marked(folder, name))]
            if matches and (missing := _unrecorded(db, output, parts, matches)):
                yield parts, missing


def _count_present(fd, parts, names, changes, expired):
    """Reopen once per page under the output lock. Return the count and the names still to check."""
    try:
        folder = _open_folder(fd, parts, Inputs(()))
    except (FileNotFoundError, NotADirectoryError):
        return 0, []
    count = 0
    try:
        for i, name in enumerate(names):
            if changes.waiting() or (expired is not None and expired()):
                return count, names[i:]
            try:
                info = os.stat(name, dir_fd=folder, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                count += 1
    finally:
        os.close(folder)
    return count, []


def survey(db, output, fd, stop=lambda: False, *, refresh=None, walk_stop=None):
    """Count copies still present and still without a record. Returns (count, first folders, complete)."""
    count, folders, unread = 0, [], []
    pages = _candidate_pages(db, output, fd, walk_stop or stop, unread)
    if refresh is not None:
        # The upgrade tool is a different process: the service can write throughout the walk.
        pages = list(pages)
        if pages:
            if stop():
                return 0, [], False
            refresh()
    changes = copy_records.changes_for(fd)
    for parts, remaining in pages:
        top = parts[0] if parts else "."
        while remaining:
            with changes.checking(stop) as revision:
                if revision is None:
                    return count, sorted(folders), False
                published = changes.publications
            missing = _unrecorded(db, output, parts, remaining)
            with changes.checking(stop) as current:
                if current is None:
                    return count, sorted(folders), False
                if current != revision or published != changes.publications:
                    continue
                if not missing:
                    break
                # Only the upgrade tool checks its clock inside a page. The service reads settings outside the lock.
                found, remaining = _count_present(fd, parts, missing, changes, stop if refresh else None)
            count += found
            if found and top not in folders and len(folders) < 20:
                folders.append(top)
    return count, sorted(folders), not unread


def forget_missing(db, registration, output, fd, before, stop=lambda: False):
    """Drop the records of copies that somebody took away, so the record does not grow for ever."""
    changes = copy_records.changes_for(fd)
    after = ""
    while True:
        revision = changes.revision
        rows = db.execute("""select path,ino,written_at from copies where registration=? and output=? and root_ino=?
                             and written_at<=? and aside is null and path>? order by path limit ?""",
                          (registration, str(output), os.fstat(fd).st_ino, before, after, BATCH)).fetchall()
        missing = []
        with changes.checking(stop) as current:
            if current is None:
                return
            if current != revision:
                continue
            if not rows:
                return
            for row in rows:
                if changes.waiting():
                    break
                after = row["path"]
                try:
                    os.stat(after, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    missing.append((registration, after, row["ino"], row["written_at"]))
                except OSError:
                    continue
        with db:
            db.executemany("""delete from copies where registration=? and path=? and ino=?
                              and written_at=? and aside is null""", missing)


def _marked(folder, name):
    if not hasattr(os, "getxattr"):
        return False
    try:
        os.getxattr(f"/proc/self/fd/{folder}/{name}", EARLIER_MARK, follow_symlinks=False)
        return True
    except OSError:
        return False


class CopiesUnknown(Exception):
    """The copies cannot all be counted. Never shown or confirmed as a number."""


def existing_copies(request, before, covers):
    """(copies written before ``before``, how many of them ``covers`` leaves out) in every registered output folder: the
    ones ``sweep`` could delete one day, now or after the folder of their record is back. Copies without a record are
    not among them; no period deletes those."""
    data = Path(request.app.state.project_dir).resolve().parent
    if not (data / copy_records.FILE).exists():
        return 0, 0
    deadline, total, left_out = time.monotonic() + COUNT_SECONDS, 0, 0
    folders = [row for row in _registered(request, data) if row["output"]]
    try:
        with copy_records.connection(data) as db:
            for folder in folders:
                own = (folder["id"], str(Path(folder["output"])), before)
                if not db.execute("select 1 from copies where registration=? and output=? and written_at<? limit 1",
                                  own).fetchone():
                    continue
                with inspection_folders.registered(request, "output", folder["name"]) as (_, fd):
                    counted, uncovered = _count(db, own, fd, deadline, covers)
                    total += counted
                    left_out += uncovered
    except (ApiV2Error, OSError) as exc:
        raise CopiesUnknown(f"출력 폴더 ‘{folder['name']}’의 사본을 모두 읽을 수 없습니다.") from exc
    except sqlite3.Error as exc:
        raise CopiesUnknown("서버가 기록한 사본 목록을 읽을 수 없습니다.") from exc
    return total, left_out


def _count(db, own, fd, deadline, covers):
    """Count without holding up a publication. A move can cross the page boundary in either
    direction, so discard this folder's subtotals if a recorded path changed during the read."""
    def expired():
        if time.monotonic() > deadline:
            raise CopiesUnknown("출력 폴더에 사본이 많아 제한 시간 안에 모두 세지 못했습니다.")
        return False

    changes, root_ino = copy_records.changes_for(fd), os.fstat(fd).st_ino
    while True:
        with changes.checking(expired, counting=True) as before:
            total, left_out, after = 0, 0, ""
        while rows := db.execute("""select * from copies where registration=? and output=? and written_at<?
                                    and path>? order by path limit ?""", (*own, after, BATCH)).fetchall():
            after = rows[-1]["path"]
            for row in rows:
                expired()
                # A different volume: these copies will be covered when their volume is back.
                if row["root_ino"] == root_ino and row["aside"] is None and not _there(fd, row):
                    continue
                total += 1
                left_out += not covers(row["written_at"])
        with changes.checking(expired, counting=True) as now:
            if before == now:
                return total, left_out


def _there(fd, row):
    try:
        return copy_records.Written(row["size"], row["mtime_ns"], row["ino"], row["sha256"]).looks_like(
            os.stat(row["path"], dir_fd=fd, follow_symlinks=False))
    except (FileNotFoundError, NotADirectoryError):
        return False


def check(request, data, row, inputs, now, stop=lambda: False, survey_due=True):
    """One output folder: clean it, count what stays, and leave the report the administrator reads. ``now``: the rule."""
    at = time.time()
    body = dict(checkedAt=at, days=now.days, removed=0, left={})
    with copy_records.connection(data) as db:
        try:
            use = dict(project=None, watch=False, copying=True)
            with inspection_folders.registered(request, "output", row["name"], use=use) as opened:
                output, fd = opened
                if opened.registration != row["id"] or str(output) != row["output"]:
                    raise OSError("folder registration changed")
                if opened.marks[0] is not None:
                    inspection_folders.confirmed(opened)

                def interrupted():
                    if stop():
                        return True
                    inspection_folders.still_marked(opened, fd)
                    return False

                # Without a period this deletes nothing. It only gives a copy back the name an interrupted check took.
                done = sweep(db, row["id"], output, fd, at - now.days * 86400, inputs, interrupted, since=now.since)
                left = {key: n for key, n in done.left.items() if n}
                if not now.days:
                    left = {"not_expired": sum(left.values())} if left else {}
                body.update(removed=done.removed, left=left)
                if survey_due:
                    count, folders, complete = survey(db, output, fd, stop)
                    if complete:
                        body.update(unrecorded=count, unrecordedAt=at, unrecordedFolders=folders)
                    forget_missing(db, row["id"], output, fd, at - SURVEY_SECONDS, interrupted)
                if now.unknown:
                    body["error"] = now.unknown
        except ApiV2Error as exc:
            if exc.code == "folder_outside_roots":
                body.update(outsideRoots=True, error=copy_records.OUTSIDE_ROOTS)
            else:
                body["error"] = exc.message
        except OSError:
            body["error"] = "출력 폴더를 읽을 수 없습니다."
        return copy_records.save_report(db, row["id"], row["name"], row["output"], body)


def _tell(name, body, days):
    """One line per check that removed something. Never a photo's name: the log is read by more people than the photos."""
    left = ", ".join(f"{LEFT[key]} {n:,}장" for key, n in body["left"].items() if key in LEFT) or "없음"
    limit = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(body["checkedAt"] - days * 86400))
    logging.getLogger(__name__).warning("검사 사본 정리 · 출력 폴더 ‘%s’ · 지운 사본 %s장 · 남긴 사본 %s · 기준 시각 %s",
                                        name, f"{body['removed']:,}", left, limit)


def _registered(request, data):
    """The registrations, without creating the store of an installation that has none."""
    if not (data / "inspection-folders.sqlite").exists() and not os.getenv("MODU_INSPECTION_FOLDERS"):
        return []
    with inspection_folders.registry(request) as db:
        return [dict(row) for row in db.execute("select id,name,input,output from folders order by name")]


class Checks:
    """The checks of one running server, one at a time: every hour, and after a period was saved."""

    def __init__(self, app):
        self.request, self.stop = Request({"type": "http", "app": app}), app.state.inspection_shutdown
        self.data = Path(app.state.project_dir).resolve().parent
        self.surveyed, self.told, self.last, self.lock = {}, {}, None, threading.Lock()

    def run(self):
        with self.lock:
            try:
                self._run()
            except Exception:
                logging.getLogger(__name__).exception("검사 사본 보관 기한 점검 실패")

    def _run(self):
        now = rule(self.data)

        def stop():
            # A period changed on the screen meanwhile counts from the next copies on, not from the next hour.
            return self.stop.is_set() or rule(self.data) != now

        folders = _registered(self.request, self.data)
        inputs = [row["input"] for row in folders if row["input"]]
        for row in (row for row in folders if row["output"]):
            due = time.monotonic() - self.surveyed.get(row["id"], -SURVEY_SECONDS) >= SURVEY_SECONDS
            if stop():
                return
            if not now.days and now == self.last and not due:
                continue
            body = check(self.request, self.data, row, inputs, now, stop, due)
            if due and body.get("error", "") in ("", now.unknown):
                self.surveyed[row["id"]] = time.monotonic()
            if body["removed"]:
                _tell(row["name"], body, now.days)
            if body.get("error") != self.told.get(row["id"]):
                self.told[row["id"]] = body.get("error")
                if body.get("error"):
                    logging.getLogger(__name__).warning("검사 사본 보관 기한을 확인할 수 없습니다 · 출력 폴더 ‘%s’ · %s",
                                                        row["name"], body["error"])
        self.last = now


def _checks(app):
    checks = getattr(app.state, "copy_checks", None)
    if checks is None or checks.stop is not app.state.inspection_shutdown:  # an application started again
        checks = app.state.copy_checks = Checks(app)
    return checks


def _begin(app, run):
    from . import decision_records

    thread = threading.Thread(target=run, name="InspectionCopyRetention", daemon=True)
    thread.start()
    decision_records.background(app, thread)


def start(app):
    """At server start."""
    root = Path(app.state.project_dir).resolve().parent
    note_environment(root)
    if os.name != "posix":
        if rule(root).days:
            raise ValueError("검사 사본 자동 삭제는 Linux 서버에서만 지원합니다.")
        return
    checks = _checks(app)

    def loop():
        while not checks.stop.is_set():
            checks.run()
            checks.stop.wait(3600)

    _begin(app, loop)


def check_now(app):
    """A period was saved."""
    if os.name == "posix":
        _begin(app, _checks(app).run)


def upgrade_notice(data, seconds=60):
    """For deploy/upgrade, before the service stops: the copies each output holds that no later release will delete."""
    data = Path(data)
    lines = ["검사 사본 · 이 버전부터 서버가 직접 기록한 사본만 보관 기한에 따라 지웁니다. "
             "기록이 없는 이전 사본은 자동으로 지우지 않으므로 직접 지우십시오."]
    path = data / "inspection-folders.sqlite"
    rows = []
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
            if db.execute("select 1 from sqlite_master where name='folders'").fetchone():
                rows = db.execute("select name,output from folders where output is not null order by name").fetchall()
    if not rows:
        lines.append("  등록한 출력 폴더가 없습니다.")
    deadline = time.monotonic() + seconds
    with closing(sqlite3.connect(":memory:")) as recorded:
        recorded.executescript(copy_records.SCHEMA)

        def refresh():
            path = data / copy_records.FILE
            if path.is_file():
                with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
                    source.backup(recorded)

        refresh()
        for index, (name, output) in enumerate(rows):
            # Share unused time with later outputs. Leave a third for refreshing and checking again.
            start = time.monotonic()
            share = (deadline - start) / (len(rows) - index)
            walk_until, finish = start + share * 2 / 3, start + share
            try:
                fd = os.open(output, DIRECTORY)
                try:
                    count, _, complete = survey(recorded, output, fd, lambda: time.monotonic() >= finish,
                                                refresh=refresh, walk_stop=lambda: time.monotonic() >= walk_until)
                finally:
                    os.close(fd)
                told = f"{count:,}장" if complete else f"{count:,}장 이상(시간 안에 모두 세지 못함)"
            except OSError:
                told = "폴더를 읽지 못해 세지 못했습니다"
            lines.append(f"  {name} · 기록이 없는 사본 {told} · {output}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(upgrade_notice(sys.argv[1]))
