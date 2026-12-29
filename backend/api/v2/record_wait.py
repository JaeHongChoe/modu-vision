"""SQLite wait limits of a GET. Writers and workers have no reading budget."""
from contextlib import contextmanager
from contextvars import ContextVar
import sqlite3
from threading import Lock
from time import monotonic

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


@contextmanager
def reading(scope):
    path = scope["path"].rstrip("/")
    across = path in ("/api/v2/home", "/api/v2/projects") or (
        path.endswith("/review") and Request(scope).query_params.get("includeOtherProjects", "").lower()
        in ("true", "1", "on", "yes", "y", "t"))
    token = _current.set((monotonic() + PAGE_SECONDS, {}) if across else (None, {}))
    try:
        yield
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
    end, projects = budget
    now, key = monotonic(), str(directory)
    if end is None:
        return min(usual, READ_SECONDS)
    with _lock:
        if _recent.get(key, 0) > now:
            return 0
    until = projects.setdefault(key, min(end, now + PROJECT_SECONDS))
    return max(0, min(usual, until - now))
