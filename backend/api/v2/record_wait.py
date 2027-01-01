"""SQLite wait limits of a GET. Writers and workers have no reading budget."""
import asyncio
from collections import Counter
from contextlib import asynccontextmanager, closing, contextmanager, suppress
from contextvars import ContextVar
from itertools import count
import logging
import re
import sqlite3
import sys
from threading import Event, Lock
from time import monotonic, sleep
from weakref import WeakKeyDictionary

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import at_rest

READ_SECONDS = 5
PROJECT_SECONDS = 1.5
PAGE_SECONDS = 4.5
ROOM = 6   # requests for home, as many for the list of projects and as many for 오늘, that hold a thread of the service at the same time
_rooms = WeakKeyDictionary()   # event loop -> {path: its semaphore}
_pragmas = count()
HELD_SECONDS = 2   # a transaction that writes to the ledger for longer is named in the log (``Ledger``)
_WRITES = re.compile(r"""\s*(begin\s+(immediate|exclusive)|((insert|replace)\s+(or\s+\w+\s+)?into|update(\s+or\s+\w+)?|delete\s+from
    |(?P<schema>create\s[\w\s]+?|drop\s[\w\s]+?|alter\s+table))\s+mes\.)""", re.IGNORECASE | re.VERBOSE)
_recent = {}
_lock = Lock()
_current = ContextVar("record_wait", default=None)


def busy(exc):
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    code = getattr(exc, "sqlite_errorcode", None)
    if code is not None:
        return code & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    return any(word in str(exc).lower() for word in ("locked", "busy"))


def first(db, sql, *args):
    """A first read or ATTACH, before taking a snapshot. SQLite's backoff reaches 100 ms.
    Between successive commits the file can be free for only a few ms. Keep the caller's
    limit (especially zero), but give the reader a chance to enter those gaps."""
    limit = db.execute("pragma busy_timeout").fetchone()[0]
    if limit <= 5:
        return db.execute(sql, *args)
    end = monotonic() + limit / 1000
    # Repeated reservations at a fixed 5 ms can take every opening from a writer
    # using SQLite's ordinary backoff. Leave widening gaps only between writers.
    pause = .005 if sql.strip().lower() == "begin immediate" else 0
    # SQLite applies this pragma on prepare. Reusing Python's cached statement would leave
    # the old handler installed on the next read through the same connection.
    attempt = next(_pragmas)
    db.execute(f"pragma busy_timeout=5 /*{attempt}*/")
    try:
        while True:
            try:
                return db.execute(sql, *args)
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", 0)
                # Recovery can end while we wait. A stale snapshot needs a new transaction.
                if code & 255 != sqlite3.SQLITE_BUSY or code == sqlite3.SQLITE_BUSY_SNAPSHOT:
                    raise
                left = end - monotonic()
                if left <= 0:
                    raise
                if pause:
                    sleep(min(pause, left))
                    if monotonic() >= end:
                        raise
                    pause = min(.1, pause * 2)
    finally:
        db.execute(f"pragma busy_timeout={limit} /*{attempt}*/")


@contextmanager
def reading(scope):
    path = scope["path"].rstrip("/")
    across = path in ("/api/v2/home", "/api/v2/projects") or (
        path.endswith("/review") and Request(scope).query_params.get("includeOtherProjects", "").lower()
        in ("true", "1", "on", "yes", "y", "t"))
    page = _Reading(across)
    # 오늘 asks for all projects, whichever of them its address names.
    page.room = None if not across else path if path in ("/api/v2/home", "/api/v2/projects") else "/review"
    token = _current.set((monotonic() + PAGE_SECONDS if across else None, {}, page))
    try:
        yield page
    finally:
        _current.reset(token)


def at_most(directory, usual):
    """The page that is answered now waits for the files of this project no longer than this from here on."""
    budget = _current.get()
    if budget and budget[0] is not None:
        until = monotonic() + usual
        budget[1][str(directory)] = min(budget[1].get(str(directory), until), until)


@contextmanager
def patiently(directory, within):
    """For a reader that no page waits for (``shared_cards._read_on``): all of this time belongs to this one project."""
    page, end = _Reading(), monotonic() + within
    page.patient = True
    token = _current.set((end, {str(directory): end}, page))
    try:
        yield
    finally:
        _current.reset(token)


def background():
    _current.set(None)


def began():
    """When the page that is answered now was asked for (monotonic)."""
    budget = _current.get()
    return budget[2].began if budget else monotonic()


def gone():
    """Did the client of the page that is answered now leave, and everybody who waits for the same answer?"""
    budget = _current.get()
    return bool(budget and budget[2].gone.is_set() and all(page.gone.is_set() for page in budget[2].shared))


def current():
    """The page that is answered now, None outside of one."""
    budget = _current.get()
    return budget[2] if budget else None


def remember(directory, exc):
    """On the next page try the real file immediately. Never cache a failure or an access decision."""
    if (budget := _current.get()) is not None and not budget[2].patient and busy(exc):
        now = monotonic()
        with _lock:
            for key in list(_recent):
                if _recent[key] <= now:
                    del _recent[key]
            _recent[str(directory)] = now + 5


def seconds(directory, usual):
    budget = _current.get()
    if budget is None:
        return usual
    end, projects, _ = budget
    now, key = monotonic(), str(directory)
    if end is None:
        return min(usual, READ_SECONDS)
    with _lock:
        if _recent.get(key, 0) > now and not budget[2].patient:
            return 0
    until = projects.setdefault(key, min(end, now + PROJECT_SECONDS))
    return max(0, min(usual, until - now))


@contextmanager
def before_inspections(directory):
    """Leave the project its remaining file wait while home reads the ledger, or waits for the computation of another page.

    The shared page deadline and the fast retry for a recently busy file
    still apply. A retry cannot restore time already spent on inspections.
    """
    budget = _current.get()
    if not budget or budget[0] is None:
        yield
        return
    end, projects, _ = budget
    key = str(directory)
    began = monotonic()
    try:
        yield
    finally:
        if key in projects:
            projects[key] = min(end, projects[key] + (monotonic() - began))


def later(path):
    """A GET could only give the cautious answer. Remember the first busy file, not the answers."""
    from .shared_cards import cautious

    cautious()
    budget = _current.get()
    if budget and budget[2].file is None:
        budget[2].file = path


def fill_until(deadline):
    """One refill allowance for a page of projects, including retries."""
    budget = _current.get()
    if not budget or budget[0] is None:
        return deadline
    end, _, page = budget
    if page.fill_by is None:
        page.fill_by = min(end, deadline)
    return min(deadline, page.fill_by)


class _Reading:
    file = None
    patient = False   # ``patiently``
    fill_by = None
    room = None

    def __init__(self, across=False):
        self.began, self.across, self.gone = monotonic(), across, Event()
        self.shared = []   # the pages that take the answer of this one (``shared_cards.one_answer``)
        self.until = self.began + READ_SECONDS

    def _remaining(self):
        return seconds(self.file.parent.parent.parent, max(0, self.until - monotonic()))

    def _wait(self):
        # The handler has returned. Its cursors, write reservations and inspection readers are gone.
        try:
            with closing(sqlite3.connect(self.file.resolve().as_uri() + "?mode=ro", uri=True,
                                         timeout=self._remaining())) as db:
                first(db, "select 1 from sqlite_master limit 1").fetchone()
        except (sqlite3.Error, OSError):
            self.until = 0   # one final reading, with the normal conservative answer if still unavailable

    @asynccontextmanager
    async def _listening(self, receive):
        """What the client sends, for the application, and meanwhile whether it left. Only a computation over many projects is
        worth asking: nobody else reads the connection while the application computes."""
        if not self.across:
            yield receive
            return
        messages, self.left = asyncio.Queue(), asyncio.Event()

        async def listen():
            while True:
                message = await receive()
                messages.put_nowait(message)
                if message["type"] == "http.disconnect":
                    self.gone.set()
                    self.left.set()
                    return

        async def next_message():
            if self.gone.is_set() and messages.empty():
                return {"type": "http.disconnect"}
            return await messages.get()

        listener = asyncio.create_task(listen())
        try:
            yield next_message
        finally:
            listener.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await listener

    async def answer(self, app, scope, receive, send):
        async with self._listening(receive) as asked:
            if not self.room:
                return await self._answer(app, scope, asked, send)
            rooms = _rooms.setdefault(asyncio.get_running_loop(), {})
            room = rooms.setdefault(self.room, asyncio.Semaphore(ROOM))
            if not await self._enter(room):
                from .errors import page_not_in_time
                # Also to a connection that was closed, which nobody reads.
                told = page_not_in_time()
                return await JSONResponse(dict(code=told.code, message=told.message), told.status)(scope, asked, send)
            try:
                await self._answer(app, scope, asked, send)
            finally:
                room.release()

    async def _enter(self, room):
        """Wait for a place without a thread of the service, so that however many pages count, everything else is answered.
        False: the client left meanwhile, or no place came in the time that the page has (``PAGE_SECONDS``). The time spent
        here is part of it."""
        turn, left = asyncio.create_task(room.acquire()), asyncio.create_task(self.left.wait())
        entered = False
        try:
            await asyncio.wait((turn, left), timeout=max(0, self.began + PAGE_SECONDS - monotonic()),
                               return_when=asyncio.FIRST_COMPLETED)
            entered = turn.done() and not self.gone.is_set()
            return entered
        finally:
            left.cancel()
            if not entered and not turn.cancel() and not turn.cancelled() and turn.exception() is None:
                room.release()   # the place came at the very moment at which nobody needed it any more

    async def _answer(self, app, scope, receive, send):
        # Decide before sending even the headers. Never splice two readings of a page or restart a stream.
        async def deliver(message):
            nonlocal retry
            if self.file and message["type"] == "http.response.start" and message["status"] == 200:
                # A spooled inspection CSV has a length too. A download must be sent exactly once.
                headers = {key.lower() for key, _ in message.get("headers", ())}
                retry = b"content-length" in headers and b"content-disposition" not in headers and self._remaining() > 0
            if not retry:
                await send(message)

        initial = dict(scope, state=dict(scope.get("state", {})))
        while True:
            retry = False
            await app(scope, receive, deliver)
            if not retry or self.gone.is_set():
                return
            await run_in_threadpool(self._wait)
            self.file = None
            scope = dict(initial, state=initial["state"].copy())


# An overwrite of the file itself fires no SQLite trigger. At startup
# record_recovery.set_aside examines every body. Until the next start, a
# change outside the observed writers puts the daily reader back on bodies.
_ledger_files = {}
_ledger_writers = Counter()


def _ledger_path(db):
    return next((p for _, name, p in sqlite3.Connection.execute(db, "pragma database_list") if name == "mes"), None)


def ledger_intact(db):
    path = _ledger_path(db)
    if not path:   # private in-memory ledger
        return True
    with _lock:
        return _observed(path)


def _observed(path):
    """Under _lock. A commit can already be visible while its writer is
    about to record the stamp. Use bodies for that look only."""
    stamp = at_rest.store_mark(path)
    known = _ledger_files.setdefault(path, stamp)
    if known is None:
        return False
    if stamp == known:
        return True
    if not _ledger_writers[path]:
        _ledger_files[path] = None
        logging.getLogger(__name__).warning(
            "The decision ledger changed outside the observed writes. Daily reports will read records until restart.")
    return False


class Ledger(sqlite3.Connection):
    """A connection that can write to the decision ledger (attached as ``mes``). Nobody else can store there while its
    transaction is open: one that lasted longer than ``HELD_SECONDS`` leaves one line with the functions that began it and
    its duration (R184). Neither the statement nor a value is named: they are text of records."""
    began = None
    _writing = None

    def _run(self, call, sql, *given):
        write = _WRITES.match(sql)
        if not write:
            return call(sql, *given)
        if self.began:
            result = call(sql, *given)
            if write["schema"]:
                self._ddl = True
            return result
        self._writing = _ledger_path(self)
        self._changes, self._ddl = self.total_changes, False
        if self._writing:
            with _lock:
                _observed(self._writing)
                _ledger_writers[self._writing] += 1
        start = monotonic()
        try:
            result = call(sql, *given)
            self._ddl = bool(write["schema"])
            return result
        finally:
            if self.in_transaction:
                now, frame, codes = monotonic(), sys._getframe(2), []
                while frame and len(codes) < 12:
                    codes.append(frame.f_code)
                    frame = frame.f_back
                # The wait for another writer lies before the return of ``begin immediate``. A transaction that begins with a
                # change itself does not tell the two apart.
                opened = write.group(2)
                self.began = now if opened else start, 0 if opened else now - start, codes

    def _ended(self):
        if not (self.began or self._writing) or self.in_transaction:
            return
        if self._writing:
            # DDL can commit a statement on its own without increasing
            # total_changes or ever leaving an open transaction.
            path, self._writing = self._writing, None
            with _lock:
                if _ledger_files.get(path) is not None and (self._ddl or self.total_changes != self._changes):
                    _ledger_files[path] = at_rest.store_mark(path)
                _ledger_writers[path] -= 1
                if not _ledger_writers[path]:
                    del _ledger_writers[path]
        if self.began:
            (start, first, codes), self.began = self.began, None
            if (held := monotonic() - start) > HELD_SECONDS and self._has_ledger():
                logging.getLogger(__name__).warning(
                    "The decision ledger was held for writing for %.1f s by %s%s", held, _origin(codes),
                    f" (its first change took {first:.1f} s, the wait for another writer included)" if first > 1 else "")

    def _has_ledger(self):
        """An inspection's file is written alone as well (nothing is attached inside a transaction)."""
        try:
            return any(name == "mes" and path for _, name, path in super().execute("pragma database_list"))
        except sqlite3.Error:
            return False

    def execute(self, sql, *given):
        try:
            return self._run(super().execute, sql, *given)
        finally:
            self._ended()

    def executemany(self, sql, *given):
        try:
            return self._run(super().executemany, sql, *given)
        finally:
            self._ended()

    def commit(self):
        try:
            super().commit()
        finally:
            self._ended()

    def rollback(self):
        try:
            super().rollback()
        finally:
            self._ended()

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self._ended()

    def close(self):
        if self.began:   # what is open is taken back by it
            self.rollback()
        super().close()


def _origin(codes):
    """The function that began it and the two that called it, without the helpers of the language."""
    own = [f"{code.co_filename.replace(chr(92), '/').rpartition('/')[2].removesuffix('.py')}.{code.co_name}" for code in codes
           if "/backend/" in code.co_filename.replace(chr(92), "/")]
    return " < ".join(own[:3]) or "a function outside the product"
