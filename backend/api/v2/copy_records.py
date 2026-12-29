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
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import partial
import hashlib
from itertools import islice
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
    written_at real not null, aside text, root_dev integer, primary key(registration, path)) without rowid;
create index if not exists copies_age on copies(registration, written_at);
create index if not exists copies_path on copies(path, output);
create table if not exists folders(
    registration text not null, output text not null, path text not null, ino integer not null,
    root_ino integer not null, written_at real not null, primary key(registration, path)) without rowid;
create table if not exists reports(registration text primary key, name text not null, output text not null,
    body text not null) without rowid;
create table if not exists answers(registration text primary key, output text not null, until real not null,
    count integer not null, at real not null, by text not null) without rowid;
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


def _knows_the_device(db):
    """``root_dev`` is null in a record of an earlier version: it has only the file number of its output folder."""
    return "root_dev" in {row[1] for row in db.execute("pragma table_info(copies)")}


@contextmanager
def connection(data):
    """``data``: the data folder of the installation. Statements outside ``with db:`` commit one by one."""
    with closing(sqlite3.connect(Path(data) / FILE, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        if not _knows_the_device(db):
            with db:
                db.execute("begin immediate")
                if not _knows_the_device(db):   # another thread was first
                    db.execute("alter table copies add column root_dev integer")
        yield db


class Output:
    """One registered output folder that copies are being written to. Never raises: see the module's last paragraph."""

    def __init__(self, request, name, path, fd, registration=None):
        self.registration = registration
        self.request, self.name, self.path = request, name, str(path)
        self.data = Path(request.app.state.project_dir).resolve().parent
        root = os.fstat(fd)
        self.root_ino, self.root_dev = root.st_ino, root.st_dev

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
                db.executemany("insert or replace into copies values(?,?,?,?,?,?,?,?,?,null,?)", (
                    (registration, self.path, path, item.size, item.mtime_ns, item.ino, item.sha256, self.root_ino,
                     now if item.at is None else item.at, self.root_dev)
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
        alone = 0   # how many of the next ones are written by themselves, after they could not be written together
        while True:
            with _guard:
                if not self.queue or self.queue[0].write is None:
                    return
                entries = [self.queue[0]] if alone else _together(self.queue)
            results = _moved_together(entries) if len(entries) > 1 else None
            if results is None:   # one, or they could not be written together: each by itself, in the same order
                alone = max(alone, len(entries)) - 1
                entries, results = entries[:1], [None]
                try:
                    results = [entries[0].write()]
                except Exception:
                    logging.getLogger(__name__).exception("사본의 위치를 기록하지 못했습니다.")
            with self.ready:
                for entry, changed in zip(entries, results):
                    self.queue.popleft()
                    if entry.move:
                        self.pending_moves -= 1
                        if changed is not False:  # an uncertain result also requires a fresh look
                            self.revision += 1
                    else:
                        self.publications += 1
                    if entry.done is not None:
                        entry.done.set()
                self.ready.notify_all()


WRITTEN_AT_ONCE = 500   # how many moves are recorded in one step, which holds the store


def _together(queue):
    """The first entry, and the moves right behind it that one transaction can record with it. A folder of an earlier release
    leaves the pass folder with thousands of renames in a moment (``live_copies._leave``): with a transaction for each, the
    store is locked for minutes, and the status page and the move of the next folder wait for it until they give up."""
    first, taken = queue[0], []
    for entry in islice(queue, WRITTEN_AT_ONCE):
        if not (entry.move and entry.done is None and getattr(entry.write, "func", None) is _MOVED
                and entry.write.args[0] == getattr(first.write, "args", (None,))[0]):
            break
        taken.append(entry)
    return taken or [first]


def _moved_together(entries):
    """What ``moved`` answers for each of them, in their order, or None when nothing of it was written."""
    data = entries[0].write.args[0]
    try:
        if not (Path(data) / FILE).is_file():
            return [False] * len(entries)
        with connection(data) as db, db:
            return [_move(db, *entry.write.args[1:], **entry.write.keywords) for entry in entries]
    except Exception:
        logging.getLogger(__name__).warning("옮긴 사본의 위치를 한꺼번에 기록하지 못해 하나씩 기록합니다.", exc_info=True)
        return None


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
                                os.fstat(fd).st_ino, snapshot + "/" if snapshot else "", fd))
        try:
            yield
        finally:
            _current.reset(context)


def current_output():
    context = _current.get()
    return context[2], context[-1]


def publishing():
    """Called under the output lock, before reading the records. A publication may still be waiting for its receipt."""
    if (context := _current.get()) is None:
        return False
    changes = context[0]
    with _guard:
        return len(changes.queue) > changes.pending_moves


def renamed(place, name, folder, goes, number=None, made=None, aside=None, *, expected=None):
    """Only carry existing proof. A file somebody else put there never gets a new record."""
    if (context := _current.get()) is not None:
        changes, data, output, registration, root, prefix, _ = context
        before = f"{prefix}{place}/{name}"
        reservation = aside or (changes.reserved or {}).get(before)
        write = partial(moved, data, output, before, f"{prefix}{folder}/{goes}", registration, root, reservation, number, made)
        if expected is not None:
            write = partial(write, expected=expected)
        changes.append(_Entry(write, move=True))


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


def moved(data, output, before, after, registration, root, reservation=None, number=None, made=None, *, expected=None):
    """The server itself moved a copy inside its output folder. Without this the copy stays for a person to remove."""
    try:
        if (Path(data) / FILE).is_file():
            with connection(data) as db, db:
                return _move(db, output, before, after, registration, root, reservation, number, made, expected=expected)
        return False
    except Exception:
        logging.getLogger(__name__).exception("옮긴 검사 사본을 기록하지 못했습니다. 이 사본은 자동으로 지우지 않습니다.")


_MOVED = moved


def _move(db, output, before, after, registration, root, reservation=None, number=None, made=None, *, expected=None):
    # A waiting rename can take a file the check has not reached. Only that
    # unused reservation can be cancelled, never an interrupted private rename.
    query = """update or replace copies set path=?,aside=null where output=? and path=? and root_ino=?
               and (? is null or registration=?) and (aside is null or aside=?)"""
    args = (after, str(output), before, root, registration, registration, reservation)
    if expected is not None:
        # Only a matching original that appeared ahead of this move in the same writer can follow it.
        query += " and ino=? and size=? and mtime_ns=?"
        args += (expected.st_ino, expected.st_size, expected.st_mtime_ns)
    cursor = db.execute(query, args)
    if cursor.rowcount and number:
        db.execute("update copies set ino=? where output=? and path=? and root_ino=?", (number, str(output), after, root))
    if cursor.rowcount and made and after.count("/") > 1:
        db.execute("""insert or replace into folders select registration,output,?,?,root_ino,written_at
                      from folders where output=? and path=? and root_ino=?""",
                   (after.rpartition("/")[0], made, str(output), after.partition("/")[0], root))
    return cursor.rowcount > 0


@dataclass(frozen=True)
class Record:
    """One row of ``copies``: the file as it was written, the output folder it was written to (its file number and device),
    and ``aside``, the private name somebody is giving it or gave it."""
    item: Written
    root_ino: int
    root_dev: int | None
    path: str
    aside: str | None


def written_to(data, output, paths):
    """What the server wrote to any of these paths of the output folder: ``[Record]``. The record follows a moved file a
    moment later (``moved``), so the caller names every folder the file may have come from. A store that cannot be read
    names nothing: such a file has no record."""
    if not (Path(data) / FILE).is_file():
        return []
    query = f"select * from copies where path in ({','.join('?' * len(paths))}) and output=?"

    def rows(db):
        return [Record(Written(row["size"], row["mtime_ns"], row["ino"], row["sha256"]), row["root_ino"],
                       row["root_dev"] if "root_dev" in row.keys() else None, row["path"], row["aside"])
                for row in db.execute(query, (*paths, str(output)))]
    try:
        try:
            # Read only: a full disk keeps nobody from reading what is on record.
            with closing(sqlite3.connect((Path(data) / FILE).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
                db.row_factory = sqlite3.Row
                return rows(db)
        except sqlite3.Error:   # what a stop left has to be put right first
            with connection(data) as db:
                return rows(db)
    except (OSError, sqlite3.Error):
        logging.getLogger(__name__).exception("검사 사본의 기록을 읽지 못했습니다. 기록으로 확인해야 하는 사본은 옮기지 않습니다.")
        return []


_moving, _moving_guard = Counter(), threading.Lock()


def claiming(output, paths):
    """The server is about to rename these copies. Until the returned function is called, their records are not dropped
    because the file is not at its recorded place (``is_moving``). Call it when the new place is on record."""
    held = [(str(output), path) for path in paths]
    with _moving_guard:
        _moving.update(held)

    def done():
        with _moving_guard:
            while held:
                key = held.pop()
                _moving[key] -= 1
                if not _moving[key]:
                    del _moving[key]
    return done


def is_moving(output, path):
    with _moving_guard:
        return (str(output), path) in _moving


def set_aside(data, output, record, path, aside):
    """The mover is about to give this copy, which lies at ``path``, the private name ``aside`` at the top of the output
    folder (``live_copies._Copy.hold``). On record first: after a stop the next check of the folder gives it its own name
    back, as it does with a name of its own (``inspection_retention.sweep``). False: the record is gone, or that check has
    the copy."""
    with connection(data) as db, db:
        return db.execute("update or replace copies set aside=?, path=? where output=? and path=? and ino=? and aside is ?",
                          (aside, path, str(output), record.path, record.item.ino, record.aside)).rowcount == 1


def back(data, output, aside):
    """The copy has its own name again."""
    with connection(data) as db, db:
        db.execute("update copies set aside=null where output=? and aside=?", (str(output), aside))


def moved_files(data, output, renamed, found=(), made=(), numbers=()):
    """The server itself moved a copy inside its output folder. Without this the copy stays for a person to remove.
    ``renamed``: (path before, path now), in their order; a copy that was replaced loses its record. ``found``: the same
    of a copy that lies in its place and may have been moved there by an attempt that was cut short; a record of that
    place stays. ``made``: (path, file number) of the folders made for it inside a folder of the server's own. ``numbers``:
    (path now, file number) of what could only be copied and not renamed (``live_copies._rename``)."""
    try:
        if (Path(data) / FILE).is_file():
            with connection(data) as db, db:
                for change, paths in (("replace", renamed), ("ignore", found)):
                    db.executemany(f"update or {change} copies set path=?{', aside=null' if paths is renamed else ''} "
                                   "where output=? and path=?", ((after, output, before) for before, after in paths))
                db.executemany("update copies set ino=? where output=? and path=?",
                               ((ino, output, path) for path, ino in numbers))
                db.executemany("""insert or replace into folders
                                  select registration, output, ?1, ?2, root_ino, written_at from folders
                                  where output=?3 and path=?4""",
                               ((path, ino, output, path.partition("/")[0]) for path, ino in made))
    except Exception:
        logging.getLogger(__name__).exception("옮긴 검사 사본을 기록하지 못했습니다. 이 사본은 자동으로 지우지 않습니다.")


def report_of(db, registration, output):
    """What the last check of this output folder left, or {}."""
    row = db.execute("select body from reports where registration=? and output=?", (registration, str(output))).fetchone()
    return json.loads(row[0]) if row else {}


def answer(db, registration, output, question, by):
    """An administrator confirmed the number of ``question`` (inspection_retention._question)."""
    with db:
        db.execute("insert or replace into answers values(?,?,?,?,?,?)",
                   (registration, str(output), question["until"], question["count"], time.time(), by))
        db.execute("""update reports set body=json_set(body, '$.question.confirmedAt', ?)
                      where registration=? and output=? and json_extract(body, '$.question.count')=?
                      and json_extract(body, '$.question.until')=?""",
                   (time.time(), registration, str(output), question["count"], question["until"]))


def forget_answer(db, registration):
    db.execute("delete from answers where registration=?", (registration,))
    db.commit()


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


class CopyQuestion(BaseModel):
    """A check would have removed more than half of the copies on record of this output folder at once. It removed none
    and waits: a server clock that runs ahead looks the same. POST /server/copy-reports/confirm answers it."""
    count: int = Field(ge=1)
    total: int = Field(ge=1)
    serverTime: float
    newestAt: float
    # Copies written up to this moment would go. It names the check that asked: the answer sends it back.
    until: float
    # Set when an administrator has confirmed; the check that follows deletes them.
    confirmedAt: float | None = None


class OpenQuestion(BaseModel):
    """A CopyQuestion nobody has answered yet: the output folder, how many copies would go, and out of how many."""
    name: str
    output: str
    count: int = Field(ge=1)
    total: int = Field(ge=1)


def open_questions(data):
    """``[OpenQuestion as a dict]``. Asked on every status poll, so it only reads, and an installation without a store
    gets none."""
    data, found = Path(data), []
    paths = [data / FILE, data / "inspection-folders.sqlite"]
    if not all(path.is_file() for path in paths):
        return found
    with closing(sqlite3.connect(paths[0].resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
        rows = db.execute("select registration,output,body from reports").fetchall() if db.execute(
            "select 1 from sqlite_master where name='reports'").fetchone() else []
    asked = {(registration, output): question for registration, output, body in rows
             if (question := json.loads(body).get("question")) and not question.get("confirmedAt")}
    if asked:
        with closing(sqlite3.connect(paths[1].resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
            for registration, name, output in db.execute("select id,name,output from folders order by name"):
                if question := asked.get((registration, output)):
                    found.append(dict(name=name, output=output, count=question["count"], total=question["total"]))
    return found


class CopyReport(BaseModel):
    """What the last check of one output folder removed and left."""
    # The registration. Names can be exchanged between two of them; an answer to ``question`` sends it back.
    folderId: str
    name: str
    output: str
    checkedAt: float | None = None
    # 0: automatic removal is off. Nothing is deleted, the copies are only counted.
    days: int = Field(default=0, ge=0)
    removed: int = Field(default=0, ge=0)
    removedTotal: int = Field(default=0, ge=0)
    removedAt: float | None = None
    # Recorded copies that stay: not_expired, before_period (written before the period was set and not included by an
    # administrator), changed, owner (another account's file), input, folder_changed, unavailable, unconfirmed (question).
    left: dict[str, int] = Field(default_factory=dict)
    # Files that look like copies but have no record: an earlier release wrote them, or a person moved them.
    unrecorded: int | None = Field(default=None, ge=0)
    unrecordedAt: float | None = None
    unrecordedFolders: list[str] = Field(default_factory=list)
    # {private name: recorded path or ""}: files at the top of the output folder that an interrupted check renamed and
    # that could not get their own name back yet.
    waiting: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    outsideRoots: bool = False
    question: CopyQuestion | None = None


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
    return CopyReports(items=[CopyReport(**bodies.get(row["id"], {}), folderId=row["id"], name=row["name"], output=row["output"])
                              for row in rows])
