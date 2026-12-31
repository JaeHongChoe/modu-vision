"""How far behind a folder watch is: what waits, since when, how fast photos come and are finished, and what was lost.

At every moment ``seen = finished + repeats + unsecured + unjudged + lost``: ``finished`` are the records of the inspection
with what was judged or could not be read, ``repeats`` the frames whose bytes were judged before
(``duplicateFrames.skipped``). A lost input has a record too (``replacedPhotos``); it is counted under ``lost`` alone."""
from collections import deque
from datetime import datetime, timezone
import threading
import time

from pydantic import BaseModel, Field

from . import stored_values

LIMIT_KEY = "watchBehindSeconds"
DEFAULT_LIMIT = 300
PACE_SECONDS = 300.
PACE_FROM = 30.   # a pace of a shorter time says nothing
NAMED = 20


class WatchLimit(BaseModel):
    """From which age of the oldest waiting photo a running watch is told to be behind."""
    seconds: int = Field(ge=60, le=86400)


class WatchLimitChange(WatchLimit):
    expected: int | None = Field(default=None, ge=60, le=86400)


class UncopiedPhoto(BaseModel):
    id: int
    name: str
    message: str | None = None   # why, as it is now. None: nothing is found any more that would keep it out


class UncopiedPhotos(BaseModel):
    """Photos of this watch that were judged and that it put into no folder: the stored file was gone or was no longer the
    photo that was judged, or its record cannot be read. The photo stands in the results all the same."""
    count: int
    # The latest of them, at most ``NAMED``.
    recent: list[UncopiedPhoto]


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
    # Photos not counted in ``lost`` although one before them may be gone: the file changed before it was secured, and nothing
    # in it says whether it was whole before (still being written) or not. Only without a completion method. Null: not counted.
    lostUnknown: int | None = None
    # Copies of photos that the server did not remove although no photo names them, because it cannot confirm that they are not
    # needed. A person looks at them. Null: not counted.
    keptCopies: int | None = None
    # Judged photos without a copy in the folder of the results. Null: none, or the watch copies nothing.
    uncopied: UncopiedPhotos | None = None
    behindLimitSeconds: int
    # The watch runs, and its oldest waiting photo is older than the limit.
    behind: bool
    # The longest wait above the limit since the last check for notices, also of a photo that is finished: when that photo
    # was first seen, and for how long it waited. Null when no photo waited longer than the limit.
    lateSince: str | None = None
    lateSeconds: int | None = None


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
        if count:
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
            return tuple(round(max(0, sum(count for at, count in events if at >= now - observed)) * 60 / observed, 1)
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


# (first seen, seconds) of the longest wait above the limit that a reading of this inspection met since the last check.
_late = {}


# A pair that a wait can have left: when it began, and how long it was. Any other one gives way to the next (Z70).
_WAIT = "(" + " and ".join(f"typeof(watch_waits.{name}) in ('real','integer') and watch_waits.{name}>=0 and watch_waits.{name}<253402300800"
                           for name in ("since", "seconds")) + ")"


def finished(db, since, now):
    """In the transaction that ends the wait of a photo, whatever became of it. The next check for notices is told of it,
    also when nothing waits any more. A wait below the least limit is nobody's news."""
    since = stored_values.moment(since)
    if since is None or now - since <= 60:
        return
    db.execute("create table if not exists watch_waits(id integer primary key check(id=1), since real, seconds real)")
    db.execute(f"""insert into watch_waits values(1,?,?) on conflict(id) do update set since=excluded.since,seconds=excluded.seconds
                  where excluded.seconds>seconds or not {_WAIT}""", (since, now - since))


def longest(db, root):
    kept = (db.execute("select since,seconds from watch_waits").fetchone()
            if db.execute("select 1 from sqlite_master where name='watch_waits'").fetchone() else None)
    if kept:   # a length that cannot be read is no wait that anybody can tell of
        kept = None if None in (kept := tuple(map(stored_values.moment, kept))) else kept
    return max((row for row in (kept, _late.get(str(root))) if row), key=lambda row: row[1], default=(None, 0))


def reported(db, root, seconds):
    """A check for notices told of the waits up to this length."""
    if (_late.get(str(root)) or (None, 0))[1] <= seconds:
        _late.pop(str(root), None)
    if db.execute("select 1 from sqlite_master where name='watch_waits'").fetchone():
        db.execute(f"delete from watch_waits where seconds<=? or not {_WAIT}", (seconds,))
        db.commit()


def uncopied(db, root):
    """The rounds of ``inspection.copy_watch_results`` that ended without a copy have an empty folder name on record. A photo
    that was lost before it could be judged has one too, and is told as lost."""
    from . import watch
    if "copiedLabel" not in {row[1] for row in db.execute("pragma table_info(snapshots)")}:
        return None
    lost = ("and not exists(select 1 from watch_replaced r where r.pid=p.id)"
            if db.execute("select 1 from sqlite_master where name='watch_replaced'").fetchone() else "")
    found = f"""from snapshots s join photos p on p.id=s.pid where s.copied=1 and s.copiedLabel='' and p.result is not null {lost}
                and coalesce(case when json_valid(p.result) then json_extract(p.result,'$.reason') end,'')!=?"""
    count, = db.execute(f"select count(*) {found}", (watch.STOPPED_WITHOUT_COPY,)).fetchone()
    if not count:
        return None
    from . import inspection
    from .image_cache import refusals
    rows = db.execute(f"select p.id,p.name,p.result {found} order by p.id desc limit {NAMED}", (watch.STOPPED_WITHOUT_COPY,)).fetchall()
    refused = refusals(root, [pid for pid, _, _ in rows], db)
    spec = stored_values.run_spec(db) if db.execute("select 1 from sqlite_master where name='run'").fetchone() else {}

    def why(pid, result):
        if stored_values.marks(result) or stored_values.no_verdict(result, spec):
            return stored_values.MESSAGE
        return refused[pid] and inspection._why_not_copied(refused[pid])
    return dict(count=count, recent=[dict(id=pid, name=name, message=why(pid, stored_values.photo_text(raw))) for pid, name, raw in rows])


def view(db, root, state, intake=None, *, running, now=None):
    """``db``: the open file of the inspection. ``state``: the project's settings, for the limit. ``intake``:
    ``watch_journal.snapshot``, read before ``db``."""
    from . import watch
    now = time.time() if now is None else now
    clock = watch.clock(root)
    counts = watch.waiting_counts(db, intake, late=clock.still("run", clock.debt("run")))
    if missing := uncopied(db, root):
        counts["uncopied"] = missing
    met, seconds, oldest = pace(root), limit(state), counts.pop("oldest")
    waited = 0 if oldest is None else clock.ahead_of(now) - oldest
    behind = bool(running and waited > seconds)
    if behind and waited > (_late.get(str(root)) or (None, 0))[1]:
        _late[str(root)] = oldest, waited
    since, late = longest(db, root)
    seen, finished = met.rates() if met else (None, None)

    def at(value):
        return None if value is None else datetime.fromtimestamp(value, timezone.utc).isoformat()
    return dict(counts, oldestWaitingAt=at(oldest), lastLookAt=at(met.last_look if met else None),
                receivedPerMinute=seen, finishedPerMinute=finished, behindLimitSeconds=seconds,
                behind=behind, lateSince=at(since) if late > seconds else None, lateSeconds=int(late) if late > seconds else None)
