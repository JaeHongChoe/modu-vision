"""Delete expired inspection copies on registered output folders, and only those the server can prove it wrote.

Proof is the record in ``copy_records``, never a name or a mark: the file lies in the registered output, at the recorded
path, and its size, modification time, file number and content are those of the moment it was written. To make sure that
the file which is checked is the file which is removed, it first gets a private name. A file somebody publishes under
the old name meanwhile is not touched.

Everything else stays, is counted per output folder with the reason, and is shown to the administrator.
"""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
import logging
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
LEFT = {"not_expired": "기한 전", "changed": "기록한 뒤 내용이나 파일이 바뀜", "input": "입력 폴더 안",
        "folder_changed": "출력 폴더가 다른 폴더로 바뀜", "unavailable": "읽거나 지울 수 없음"}
SETTING = "copy-retention-days"
# One server has one data folder.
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
                if not record.looks_like(os.stat(path.name, dir_fd=folder, follow_symlinks=False)):
                    raise Kept("changed")
                os.rename(path.name, aside, src_dir_fd=folder, dst_dir_fd=output)
        except FileNotFoundError as exc:
            raise Gone from exc
        same = False
        try:
            fd = os.open(aside, FILE, dir_fd=output)
            try:
                before = os.fstat(fd)
                same = (record.looks_like(before) and copy_records.digest(fd) == record.sha256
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


def sweep(db, registration, output, fd, cutoff, inputs=(), stop=lambda: False):
    """Delete the recorded copies of one registration written up to ``cutoff``. ``fd`` is its opened output folder."""
    report, inputs = Report(), Inputs(inputs)
    own = (registration, str(output))
    root_ino = os.fstat(fd).st_ino
    if inputs.hold(Path(output)) or inputs.are(fd):
        report.left["input"] = db.execute("select count(*) from copies where registration=? and output=?", own).fetchone()[0]
        return report
    # The output folder itself was replaced, or another volume is connected there: nothing in it is the server's.
    report.left["folder_changed"] = db.execute(
        "select count(*) from copies where registration=? and output=? and root_ino<>?", (*own, root_ino)).fetchone()[0]
    report.left["not_expired"] = db.execute(
        "select count(*) from copies where registration=? and output=? and root_ino=? and written_at>? and aside is null",
        (*own, root_ino, cutoff)).fetchone()[0]
    after = ""
    while not stop():
        rows = db.execute("""select * from copies where registration=? and output=? and root_ino=?
                             and (written_at<=? or aside is not null) and path>? order by path limit ?""",
                          (*own, root_ino, cutoff, after, BATCH)).fetchall()
        if not rows:
            break
        after = rows[-1]["path"]
        # The private names are on record first, so a stop in the middle leaves nothing nobody can place.
        names = {row["path"]: row["aside"] or ASIDE + uuid.uuid4().hex for row in rows}
        todo = [row for row in rows if not any(part.startswith(".") for part in PurePosixPath(row["path"]).parts)]
        with db:
            db.executemany("update copies set aside=? where registration=? and path=?",
                           ((names[row["path"]], registration, row["path"]) for row in todo))
        settled, kept = [], []
        for row in todo:
            try:
                if row["written_at"] > cutoff and not _still_aside(fd, row["aside"]):
                    raise Kept("not_expired")  # an interrupted check got no further than the record of a private name
                if inputs.hold(Path(output) / row["path"]):
                    raise Kept("input")
                _remove(fd, row, inputs, names[row["path"]])
                report.removed += 1
                settled.append(row["path"])
            except Gone:
                settled.append(row["path"])
            except Kept as reason:
                report.left[str(reason)] += 1
                if not _still_aside(fd, names[row["path"]]):
                    kept.append(row["path"])
        with db:
            db.executemany("delete from copies where registration=? and path=?", ((registration, path) for path in settled))
            db.executemany("update copies set aside=null where registration=? and path=?",
                           ((registration, path) for path in kept))
    _remove_empty_folders(db, own, root_ino, fd, cutoff, inputs)
    return report


def _still_aside(output, aside):
    try:
        return _exists(output, aside)
    except OSError:
        return True


def _remove_empty_folders(db, own, root_ino, output, cutoff, inputs):
    """A folder the server made for one set of copies goes with its last copy. rmdir refuses one that holds anything."""
    done = []
    for row in db.execute("""select path,ino from folders where registration=? and output=? and root_ino=? and written_at<=?
                             order by length(path) desc, path""", (*own, root_ino, cutoff)).fetchall():
        path = PurePosixPath(row["path"])
        if path.is_absolute() or ".." in path.parts or not path.parts or any(p.startswith(".") for p in path.parts):
            continue
        try:
            parent = _open_folder(output, path.parts[:-1], inputs)
            try:
                info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                if not stat.S_ISDIR(info.st_mode) or info.st_ino != row["ino"]:
                    done.append(row["path"])  # a person's folder now has this name
                elif not inputs.hold(Path(own[1]) / path) and _identity(info) not in inputs.identities:
                    os.rmdir(path.name, dir_fd=parent)
                    done.append(row["path"])
            finally:
                os.close(parent)
        except FileNotFoundError:
            done.append(row["path"])
        except (Kept, OSError):
            continue
    with db:
        db.executemany("delete from folders where registration=? and path=?", ((own[0], path) for path in done))


def survey(db, output, fd, stop=lambda: False):
    """Count the files that look like inspection copies but have no record. Returns (count, first folders, complete)."""
    count, folders, unread = 0, [], []
    for here, names, files, folder in os.fwalk(".", dir_fd=fd, follow_symlinks=False, onerror=unread.append):
        if stop():
            return count, folders, False
        names[:] = sorted(name for name in names if not name.startswith("."))
        parts = PurePosixPath(here).parts
        batch = bool(parts and BATCH_FOLDER.fullmatch(parts[0]))
        for name in files:
            if name.startswith("."):
                continue
            if not (WATCH_FILE.fullmatch(name) or batch and BATCH_FILE.fullmatch(name) or _marked(folder, name)):
                continue
            path = str(PurePosixPath(here, name))
            if db.execute("select 1 from copies where output=? and path=? limit 1", (str(output), path)).fetchone():
                continue
            count += 1
            top = parts[0] if parts else "."
            if top not in folders and len(folders) < 20:
                folders.append(top)
    return count, sorted(folders), not unread


def forget_missing(db, registration, output, fd, before, stop=lambda: False):
    """Drop the records of copies that somebody took away, so the record does not grow for ever."""
    after = ""
    while not stop():
        rows = db.execute("""select path from copies where registration=? and output=? and root_ino=? and written_at<=?
                             and aside is null and path>? order by path limit ?""",
                          (registration, str(output), os.fstat(fd).st_ino, before, after, BATCH)).fetchall()
        if not rows:
            return
        after = rows[-1]["path"]
        missing = []
        for row in rows:
            try:
                os.stat(row["path"], dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                missing.append((registration, row["path"]))
            except OSError:
                continue
        with db:
            db.executemany("delete from copies where registration=? and path=?", missing)


def _marked(folder, name):
    if not hasattr(os, "getxattr"):
        return False
    try:
        os.getxattr(f"/proc/self/fd/{folder}/{name}", EARLIER_MARK, follow_symlinks=False)
        return True
    except OSError:
        return False


def check(request, data, row, inputs, days, stop=lambda: False, survey_due=True):
    """One output folder: clean it, count what stays, and leave the report the administrator reads."""
    now = time.time()
    body = dict(checkedAt=now, days=days, removed=0, left={})
    with copy_records.connection(data) as db:
        try:
            with inspection_folders.registered(request, "output", row["name"], use=dict(
                    project=None, watch=False, copying=True)) as opened:
                output, fd = opened
                if days:
                    done = sweep(db, row["id"], output, fd, now - days * 86400, inputs, stop)
                    body.update(removed=done.removed, left={key: n for key, n in done.left.items() if n})
                else:
                    recorded = db.execute("select count(*) from copies where registration=? and output=?",
                                          (row["id"], str(output))).fetchone()[0]
                    body.update(left={"not_expired": recorded} if recorded else {})
                if survey_due:
                    count, folders, complete = survey(db, output, fd, stop)
                    if complete:
                        body.update(unrecorded=count, unrecordedAt=now, unrecordedFolders=folders)
                    forget_missing(db, row["id"], output, fd, now - SURVEY_SECONDS, stop)
        except ApiV2Error as exc:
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


def start(app):
    """At server start, and again when a period is saved. The loop runs either way and reads the period on every pass."""
    global _data_folder
    project_dir = getattr(app.state, "project_dir", None)
    data = _data_folder = Path(project_dir).resolve().parent if project_dir else None
    if os.name != "posix":
        if retention_days(data):
            raise ValueError("검사 사본 자동 삭제는 Linux 서버에서만 지원합니다.")
        return
    retention_days(data)  # a period of the environment that is no number stops the start
    if data is None or getattr(app.state, "copy_retention_loop", None) is app.state.inspection_shutdown:
        return
    app.state.copy_retention_loop = app.state.inspection_shutdown
    request = Request({"type": "http", "app": app})
    stop = app.state.inspection_shutdown
    surveyed, told = {}, {}

    def loop():
        while not stop.is_set():
            try:
                days = retention_days(data)
                with inspection_folders.registry(request) as db:
                    folders = [dict(row) for row in db.execute("select id,name,input,output from folders order by name")]
                inputs = [row["input"] for row in folders if row["input"]]
                for row in (row for row in folders if row["output"]):
                    due = time.monotonic() - surveyed.get(row["id"], -SURVEY_SECONDS) >= SURVEY_SECONDS
                    if not days and not due:
                        continue
                    body = check(request, data, row, inputs, days, stop.is_set, due)
                    if due and "error" not in body:
                        surveyed[row["id"]] = time.monotonic()
                    if body["removed"]:
                        _tell(row["name"], body, days)
                    if body.get("error") != told.get(row["id"]):
                        told[row["id"]] = body.get("error")
                        if body.get("error"):
                            logging.getLogger(__name__).warning("검사 사본 보관 기한을 확인할 수 없습니다 · 출력 폴더 ‘%s’ · %s",
                                                                row["name"], body["error"])
            except Exception:
                logging.exception("검사 사본 보관 기한 점검 실패")
            stop.wait(3600)

    thread = threading.Thread(target=loop, name="InspectionCopyRetention", daemon=True)
    thread.start()
    from . import decision_records
    decision_records.background(app, thread)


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
        if (data / copy_records.FILE).is_file():
            with closing(sqlite3.connect((data / copy_records.FILE).resolve().as_uri() + "?mode=ro", uri=True)) as source:
                source.backup(recorded)
        for name, output in rows:
            try:
                fd = os.open(output, DIRECTORY)
                try:
                    count, _, complete = survey(recorded, output, fd, lambda: time.monotonic() > deadline)
                finally:
                    os.close(fd)
                told = f"{count:,}장" if complete else f"{count:,}장 이상(시간 안에 모두 세지 못함)"
            except OSError:
                told = "폴더를 읽지 못해 세지 못했습니다"
            lines.append(f"  {name} · 기록이 없는 사본 {told} · {output}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(upgrade_notice(sys.argv[1]))
