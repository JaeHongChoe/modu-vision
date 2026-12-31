"""Process-local times of a live inspection. No photo names or verdicts are kept here."""
from contextlib import contextmanager, nullcontext
from functools import wraps
import logging
from threading import Lock, Thread
from time import monotonic

from pydantic import BaseModel


class WatchDuration(BaseModel):
    count: int
    totalMs: float
    worstMs: float


class WatchTimings(BaseModel):
    """Since this service started. Counts include failed attempts. Only a durable verdict ends a photo."""
    photos: WatchDuration
    model: WatchDuration
    projectWait: WatchDuration
    ledgerWait: WatchDuration
    retry: WatchDuration
    writing: WatchDuration


def optional(reading):
    """A broken clock or log handler must never change the outcome of an inspection.
    Apply only to the bookkeeping itself, never around the work between begin and end.
    """
    @wraps(reading)
    def attempt(*args, **kwargs):
        try:
            return reading(*args, **kwargs)
        except Exception:
            return None
    return attempt


class Times:
    def __init__(self):
        self.lock = Lock()
        self.totals = {key: [0, 0., 0.] for key in WatchTimings.model_fields}
        self.since = {}
        self.behind = False

    @optional
    def photo(self, db, pid):
        # The last id is an index lookup. Never hold a cursor over prediction.
        later = db.execute("select max(id) from photos").fetchone()[0]
        self.begin("photos", behind=later > pid)

    @optional
    def begin(self, key, *, behind=False, token=None):
        with self.lock:
            self.since.setdefault((key, token), monotonic())  # a retry continues the same photo
            self.behind |= behind

    @optional
    def end(self, key, *, token=None):
        with self.lock:
            start = self.since.pop((key, token), None)
            if start is None:
                return
            elapsed = (monotonic() - start) * 1000
            count, total, worst = self.totals[key]
            self.totals[key] = [count + 1, total + elapsed, max(worst, elapsed)]

    @contextmanager
    def measure(self, key):
        # A page can start the next worker while the previous worker is still waiting to retry.
        token = object()
        self.begin(key, behind=key == "retry", token=token)
        try:
            yield
        finally:
            self.end(key, token=token)

    @optional
    def snapshot(self):
        with self.lock:
            result = {}
            for key in WatchTimings.model_fields:
                n, total, worst = self.totals[key]
                result[key] = dict(count=n, totalMs=round(total, 3), worstMs=round(worst, 3))
            return result

    @optional
    def report(self, jid):
        with self.lock:
            now = monotonic()
            running = {}
            for (key, _), start in self.since.items():
                running[key] = max(running.get(key, 0), round(now - start, 3))
            if not self.behind and max(running.values(), default=0) < 60:
                return
            self.behind = False
        logging.getLogger(__name__).warning("Watch %s behind, elapsed seconds %s, timings %s", jid, running, self.snapshot())


def measure(times, key):
    return times.measure(key) if times is not None else nullcontext()


class Watches:
    """One reporter for a service with watches. It must run even when the model or a lock is stalled."""
    def __init__(self, shutdown):
        self.shutdown = shutdown
        self.lock = Lock()
        self.active = {}
        self.finished = {}  # a stopped watch can resume at any time in this service
        self.reporting = False

    @optional
    def start(self, root):
        with self.lock:
            if not self.reporting:
                Thread(target=self._report, daemon=True, name="WatchTimings").start()
                self.reporting = True
            if root not in self.active:
                self.active[root] = self.finished.pop(root, None) or Times()
            return self.active[root]

    @optional
    def finish(self, root):
        with self.lock:
            if times := self.active.pop(root, None):
                self.finished[root] = times

    @optional
    def get(self, root):
        with self.lock:
            return self.active.get(root) or self.finished.get(root)

    def _report(self):
        while not self.shutdown.wait(60):
            with self.lock:
                if not self.active:
                    self.reporting = False
                    return
                watches = list(self.active.items())
            for root, times in watches:
                times.report(root.name)
