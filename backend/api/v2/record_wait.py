"""SQLite wait limits of a GET. Writers and workers have no reading budget."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
import sqlite3
from threading import Lock
from time import monotonic

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

READ_SECONDS = 5
PROJECT_SECONDS = 1.5
PAGE_SECONDS = 4.5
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
    db.execute("pragma busy_timeout=5")
    try:
        while True:
            try:
                return db.execute(sql, *args)
            except sqlite3.OperationalError as exc:
                if getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY or monotonic() >= end:
                    raise
    finally:
        db.execute(f"pragma busy_timeout={limit}")


@contextmanager
def reading(scope):
    path = scope["path"].rstrip("/")
    across = path in ("/api/v2/home", "/api/v2/projects") or (
        path.endswith("/review") and Request(scope).query_params.get("includeOtherProjects", "").lower()
        in ("true", "1", "on", "yes", "y", "t"))
    page = _Reading()
    token = _current.set((monotonic() + PAGE_SECONDS if across else None, {}, page))
    try:
        yield page
    finally:
        _current.reset(token)


def background():
    _current.set(None)


def remember(directory, exc):
    """On the next page try the real file immediately. Never cache a failure or an access decision."""
    if _current.get() is not None and busy(exc):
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
        if _recent.get(key, 0) > now:
            return 0
    until = projects.setdefault(key, min(end, now + PROJECT_SECONDS))
    return max(0, min(usual, until - now))


def later(path):
    """A GET could only give the cautious answer. Remember the first busy file, not the answers."""
    budget = _current.get()
    if budget and budget[2].file is None:
        budget[2].file = path


class _Reading:
    file = None

    def __init__(self):
        self.until = monotonic() + READ_SECONDS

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

    async def answer(self, app, scope, receive, send):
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
            if not retry:
                return
            await run_in_threadpool(self._wait)
            self.file = None
            scope = dict(initial, state=initial["state"].copy())
