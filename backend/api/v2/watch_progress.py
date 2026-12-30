"""How far behind a folder watch is: what waits, since when, how fast photos come and are finished, and what was lost.

At every moment ``seen = finished + repeats + unsecured + unjudged + lost``: ``finished`` are the records of the inspection
with what was judged or could not be read, ``repeats`` the frames whose bytes were judged before
(``duplicateFrames.skipped``). A lost input has a record too (``replacedPhotos``); it is counted under ``lost`` alone."""
from collections import deque
from datetime import datetime, timezone
import threading
import time

from pydantic import BaseModel, Field

LIMIT_KEY = "watchBehindSeconds"
DEFAULT_LIMIT = 300
PACE_SECONDS = 300.
PACE_FROM = 30.   # a pace of a shorter time says nothing


class WatchLimit(BaseModel):
    """From which age of the oldest waiting photo a running watch is told to be behind."""
    seconds: int = Field(ge=60, le=86400)


class WatchLimitChange(WatchLimit):
    expected: int | None = Field(default=None, ge=60, le=86400)


class WatchProgress(BaseModel):
    # Contents published in the folder so far, each counted once. Null when an earlier version did not count them.
    seen: int | None = None
    # Seen in the folder, and the server has no copy of its own yet.
    unsecured: int = Field(ge=0)
    # The server has its own copy, and there is no verdict yet.
    unjudged: int = Field(ge=0)
    # When the oldest of these was first seen. Null when nothing waits.
    oldestWaitingAt: str | None = None
    # The end of the last complete look into the folder. Null until the first one after a start of the service.
    lastLookAt: str | None = None
    # Contents seen and finished (judged, or known as a repeat) per minute, over at most the last five minutes. Null while
    # less than half a minute was observed since the start of the service.
    receivedPerMinute: float | None = None
    finishedPerMinute: float | None = None
    # Contents that were gone before the server had its own copy. Names and times: ``replacedPhotos``.
    lost: int = Field(ge=0)
    behindLimitSeconds: int
    # The watch runs, and its oldest waiting photo is older than the limit.
    behind: bool


def limit(state):
    value = (state or {}).get(LIMIT_KEY)
    return value if type(value) is int and 60 <= value <= 86400 else DEFAULT_LIMIT


class Pace:
    """What one running watch met lately. In memory: after a restart it is measured again."""

    def __init__(self):
        self.began, self.last_look = time.monotonic(), None
        self._seen, self._finished, self._lock = deque(), deque(), threading.Lock()

    def looked(self):
        self.last_look = time.time()

    def came(self, count=1):
        self._note(self._seen, count)

    def done(self, count=1):
        self._note(self._finished, count)

    def _note(self, events, count):
        if count > 0:
            with self._lock:
                events.append((time.monotonic(), count))
                while events[0][0] < time.monotonic() - PACE_SECONDS:
                    events.popleft()

    def rates(self):
        now = time.monotonic()
        observed = min(PACE_SECONDS, now - self.began)
        if observed < PACE_FROM:
            return None, None
        with self._lock:
            return tuple(round(sum(count for at, count in events if at >= now - observed) * 60 / observed, 1)
                         for events in (self._seen, self._finished))


_paces = {}


def pace(root):
    """The one of the worker that runs this inspection now, or None."""
    return _paces.get(str(root))


def begin(root):
    _paces[str(root)] = found = Pace()
    return found


def end(root, own):
    if _paces.get(str(root)) is own:
        del _paces[str(root)]


def view(db, root, state, intake=None, *, running, now=None):
    """``db``: the open file of the inspection. ``state``: the project's settings, for the limit. ``intake``:
    ``watch_journal.snapshot``, read before ``db``."""
    from . import watch
    now = time.time() if now is None else now
    counts = watch.waiting_counts(db, intake)
    met, seconds, oldest = pace(root), limit(state), counts.pop("oldest")
    seen, finished = met.rates() if met else (None, None)

    def at(value):
        return None if value is None else datetime.fromtimestamp(value, timezone.utc).isoformat()
    return dict(counts, oldestWaitingAt=at(oldest), lastLookAt=at(met.last_look if met else None),
                receivedPerMinute=seen, finishedPerMinute=finished, behindLimitSeconds=seconds,
                behind=bool(running and oldest is not None and now - oldest > seconds))
