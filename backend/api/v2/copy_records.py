"""The server's own record of every inspection copy it wrote to a registered output folder.

An output folder is shared: a camera, a downstream machine and people put files there too. A file name, a folder name or
a mark on the file cannot say who wrote it, because all of them travel with a copy. So the server writes down, in its
own data folder, what it wrote: the registration, the path, and the size, modification time, file number and SHA-256 of
the file at that moment. ``inspection_retention`` deletes a file only when it still equals its record.

A copy without a record is never deleted by the product. That covers copies of earlier releases, and a copy whose
record could not be written: sorting the photo matters more than cleaning it up later.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import partial
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import stat
import threading
import time
from weakref import WeakValueDictionary

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy

router = APIRouter()
FILE = "inspection-copies.sqlite"
OUTSIDE_ROOTS = ("이 출력 폴더는 허용한 경로 밖에 있어 서버가 열지 않습니다. "
                 "경로를 다시 허용할 때까지 이 폴더의 검사 사본을 세거나 지우지 않습니다.")
# Earlier checks saved only the form message. Keep reading those reports until the next check.
_OLD_OUTSIDE_ROOTS = "허용한 경로 안의 폴더를 선택하십시오. 등록할 수 있는 경로는 관리 → 서버 폴더에서 추가합니다."
SCHEMA = """
create table if not exists copies(
    registration text not null, output text not null, path text not null, size integer not null,
    mtime_ns integer not null, ino integer not null, sha256 text not null, root_ino integer not null,
    written_at real not null, aside text, primary key(registration, path)) without rowid;
create index if not exists copies_age on copies(registration, written_at);
create table if not exists folders(
    registration text not null, output text not null, path text not null, ino integer not null,
    root_ino integer not null, written_at real not null, primary key(registration, path)) without rowid;
create table if not exists reports(registration text primary key, name text not null, output text not null,
    body text not null) without rowid;
"""


@dataclass(frozen=True)
class Written:
    """A file as the server left it."""
    size: int
    mtime_ns: int
    ino: int
    sha256: str
    # When the server began to write it. A period set meanwhile does not cover it.
    at: float | None = None

    def looks_like(self, info):
        return stat.S_ISREG(info.st_mode) and (info.st_size, info.st_mtime_ns, info.st_ino) == (
            self.size, self.mtime_ns, self.ino)


def digest(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    result = hashlib.sha256()
    while chunk := os.read(fd, 1 << 20):
        result.update(chunk)
    return result.hexdigest()


@contextmanager
def connection(data):
    """``data``: the data folder of the installation. Statements outside ``with db:`` commit one by one."""
    with closing(sqlite3.connect(Path(data) / FILE, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        yield db


class Output:
    """One registered output folder that copies are being written to. Never raises: see the module's last paragraph."""

    def __init__(self, request, name, path, fd, registration=None):
        self.registration = registration
        self.request, self.name, self.path = request, name, str(path)
        self.data = Path(request.app.state.project_dir).resolve().parent
        self.root_ino = os.fstat(fd).st_ino

    def _registration(self):
        from . import inspection_folders

        with inspection_folders.registry(self.request) as db:
            row = db.execute("select id,output from folders where name=?", (self.name,)).fetchone()
        # A registration removed and made again elsewhere meanwhile is not the folder that was opened.
        return row["id"] if row and row["output"] and Path(row["output"]) == Path(self.path) else None

    def wrote(self, copies, folders=()):
        """``copies``: (path below the output, Written). ``folders``: (path, file number) made for them alone."""
        try:
            registration = self.registration or self._registration()
            if registration is None:
                return
            now = time.time()
            with connection(self.data) as db, db:
                db.executemany("insert or replace into copies values(?,?,?,?,?,?,?,?,?,null)", (
                    (registration, self.path, path, item.size, item.mtime_ns, item.ino, item.sha256, self.root_ino,
                     now if item.at is None else item.at)
                    for path, item in copies if item is not None))
                db.executemany("insert or replace into folders values(?,?,?,?,?,?)", (
                    (registration, self.path, path, ino, self.root_ino, now) for path, ino in folders))
        except Exception:
            logging.getLogger(__name__).exception("검사 사본을 기록하지 못했습니다. 이 사본은 자동으로 지우지 않습니다.")


@dataclass
class _Entry:
    write: Callable[[], bool | None] | None = None
    done: threading.Event | None = None
    move: bool = False


class _Changes:
    """One open output (including aliases). Inspection of a private name excludes all renames and their pending
    records. Moves never wait for the record database. Each rename queues its change before another can overtake it.
    The service already has the installation's exclusive data lock. No file on the customer's share serves as a lock.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.queue = deque()
        self.ready = threading.Condition(_guard)
        self.waiters = self.pending_moves = self.revision = self.publications = 0
        # Names reserved by the current page, before it touches the corresponding files.
        self.reserved = None

    def waiting(self):
        with _guard:
            return self.waiters > 0

    @contextmanager
    def changing(self):
        # Count every contender, including one that will eventually decide against the rename.
        with _guard:
            self.waiters += 1
        try:
            self.lock.acquire()
        finally:
            with self.ready:
                self.waiters -= 1
                self.ready.notify_all()
        try:
            yield
        finally:
            self.lock.release()

    @contextmanager
    def checking(self, stop, *, counting=False):
        """Wait in short steps so that a stop or a change of period can interrupt the wait.
        Counting only takes the lock to sample the revision at either end of a read. New
        publications after the count's cut-off do not invalidate it or need to finish first.
        """
        while not stop():
            if not self.lock.acquire(timeout=.02):
                continue
            with self.ready:
                busy = (self.pending_moves or self.reserved is not None) if counting else self.queue
                if not self.waiters and not busy:
                    break
                self.lock.release()
                self.ready.wait(.02)
        else:
            yield None
            return
        try:
            yield self.revision
        finally:
            self.lock.release()

    def append(self, entry):
        # A publication queues an empty entry at rename and fills it after the receipt. A slow drive
        # must not occupy the writer while it waits for that receipt.
        with _guard:
            self.queue.append(entry)
            if entry.move:
                self.pending_moves += 1
            if len(self.queue) == 1 and entry.write is not None:
                _writer.submit(self.drain)

    def drain(self):
        while True:
            with _guard:
                if not self.queue or self.queue[0].write is None:
                    return
                entry = self.queue[0]
            changed = None
            try:
                changed = entry.write()
            except Exception:
                logging.getLogger(__name__).exception("사본의 위치를 기록하지 못했습니다.")
            with self.ready:
                self.queue.popleft()
                if entry.move:
                    self.pending_moves -= 1
                    if changed is not False:  # an uncertain result also requires a fresh look
                        self.revision += 1
                else:
                    self.publications += 1
                self.ready.notify_all()
                if entry.done is not None:
                    entry.done.set()


_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inspection-copy-records")
_guard = threading.Lock()
_outputs = WeakValueDictionary()
_current = ContextVar("copy_move", default=None)


def changes_for(fd):
    info = os.fstat(fd)
    key = info.st_dev, info.st_ino
    with _guard:
        return _outputs.setdefault(key, _Changes())


@contextmanager
def moving(project, opened, snapshot=""):
    """Also used by the worker thread when a rename outlives the request. No project lock is acquired here."""
    output, fd = opened
    data = Path(project["project_dir"]).parent.parent
    changes = changes_for(fd)
    with changes.changing():
        context = _current.set((changes, data, output, getattr(opened, "registration", None),
                                os.fstat(fd).st_ino, snapshot + "/" if snapshot else ""))
        try:
            yield
        finally:
            _current.reset(context)


def renamed(place, name, folder, goes):
    """Only carry existing proof. A file somebody else put there never gets a new record."""
    if (context := _current.get()) is not None:
        changes, data, output, registration, root, prefix = context
        before = f"{prefix}{place}/{name}"
        reservation = (changes.reserved or {}).get(before)
        changes.append(_Entry(partial(moved, data, output, before, f"{prefix}{folder}/{goes}",
                                      registration, root, reservation), move=True))


class Publication:
    """The rename can land after the caller has stopped waiting. Whichever of the two finishes last releases
    the record to the writer. No wait for a database under the project lock or in the thread doing the rename.
    """

    def __init__(self, records, fd):
        self.records = records
        self.changes = changes_for(fd)
        self.entry = _Entry(done=threading.Event())
        self.visible = self.finished = False

    def __enter__(self):
        return self

    @contextmanager
    def rename(self, copies, folders=()):
        changes = self.changes
        with changes.changing():
            yield
            if self.records is not None:
                self.copies, self.folders = copies, folders
                changes.append(self.entry)
                with _guard:
                    self.visible = True
                    if self.finished:
                        self._release()

    def _release(self):
        self.entry.write = partial(self.records.wrote, self.copies, self.folders)
        if self.changes.queue[0] is self.entry:
            _writer.submit(self.changes.drain)
            return True
        return False

    def __exit__(self, *_):
        with _guard:
            self.finished = True
            first = self.visible and self._release()
        if first:
            self.entry.done.wait()


def moved(data, output, before, after, registration, root, reservation=None):
    """The server itself moved a copy inside its output folder. Without this the copy stays for a person to remove."""
    try:
        if (Path(data) / FILE).is_file():
            with connection(data) as db, db:
                # A waiting rename can take a file the check has not reached. Only that
                # unused reservation can be cancelled, never an interrupted private rename.
                cursor = db.execute("""update or replace copies set path=?,aside=null where output=? and path=? and root_ino=?
                                       and (? is null or registration=?) and (aside is null or aside=?)""",
                                    (after, str(output), before, root, registration, registration, reservation))
                return cursor.rowcount > 0
        return False
    except Exception:
        logging.getLogger(__name__).exception("옮긴 검사 사본을 기록하지 못했습니다. 이 사본은 자동으로 지우지 않습니다.")


def save_report(db, registration, name, output, body):
    """Totals add up over the checks; everything else describes the last one."""
    row = db.execute("select body from reports where registration=?", (registration,)).fetchone()
    previous = json.loads(row[0]) if row else {}
    body = {**{key: previous[key] for key in ("unrecorded", "unrecordedAt", "unrecordedFolders", "removedAt")
               if key in previous}, **body}
    body["removedTotal"] = previous.get("removedTotal", 0) + body.get("removed", 0)
    if body.get("removed"):
        body["removedAt"] = body["checkedAt"]
    with db:
        db.execute("insert or replace into reports values(?,?,?,?)",
                   (registration, name, str(output), json.dumps(body, ensure_ascii=False)))
    return body


class CopyReport(BaseModel):
    """What the last check of one output folder removed and left."""
    name: str
    output: str
    checkedAt: float | None = None
    # 0: automatic removal is off. Nothing is deleted, the copies are only counted.
    days: int = Field(default=0, ge=0)
    removed: int = Field(default=0, ge=0)
    removedTotal: int = Field(default=0, ge=0)
    removedAt: float | None = None
    # Recorded copies that stay: not_expired, before_period (written before the period was set and not included by an
    # administrator), changed, owner (another account's file), input, folder_changed, unavailable.
    left: dict[str, int] = Field(default_factory=dict)
    # Files that look like copies but have no record: an earlier release wrote them, or a person moved them.
    unrecorded: int | None = Field(default=None, ge=0)
    unrecordedAt: float | None = None
    unrecordedFolders: list[str] = Field(default_factory=list)
    error: str | None = None
    outsideRoots: bool = False


class CopyReports(BaseModel):
    items: list[CopyReport]


@router.get("/server/copy-reports", openapi_extra=policy("direct", role="admin"))
def copy_reports(request: Request) -> CopyReports:
    from . import inspection_folders

    data = Path(request.app.state.project_dir).resolve().parent
    with inspection_folders.registry(request) as db:
        rows = db.execute("select id,name,output from folders where output is not null order by name").fetchall()
    bodies = {}
    if (data / FILE).is_file():
        with connection(data) as db:
            bodies = {row["registration"]: json.loads(row["body"]) for row in db.execute("select * from reports")}
    for body in bodies.values():
        if body.get("error") == _OLD_OUTSIDE_ROOTS:
            body.update(outsideRoots=True, error=OUTSIDE_ROOTS)
    return CopyReports(items=[CopyReport(**bodies.get(row["id"], {}), name=row["name"], output=row["output"])
                              for row in rows])
