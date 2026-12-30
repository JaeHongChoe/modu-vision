"""Process-local times of a live inspection. No photo names or verdicts are kept here."""
from collections import OrderedDict
from contextlib import contextmanager, nullcontext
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


class Times:
    def __init__(self):
        self.lock = Lock()
        self.totals = {key: [0, 0., 0.] for key in WatchTimings.model_fields}
        self.since = {}
        self.behind = False

    def begin(self, key, *, behind=False):
        with self.lock:
            self.since.setdefault(key, monotonic())  # a retry continues the same photo
            self.behind |= behind

    def end(self, key):
        with self.lock:
            elapsed = (monotonic() - self.since.pop(key)) * 1000
            count, total, worst = self.totals[key]
            self.totals[key] = [count + 1, total + elapsed, max(worst, elapsed)]

    @contextmanager
    def measure(self, key):
        self.begin(key, behind=key == "retry")
        try:
            yield
        finally:
            self.end(key)

    def snapshot(self):
        with self.lock:
            return {key: dict(count=n, totalMs=round(total, 3), worstMs=round(worst, 3))
                    for key, (n, total, worst) in self.totals.items()}

    def report(self, jid):
        with self.lock:
            now = monotonic()
            running = {key: round(now - start, 3) for key, start in self.since.items()}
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
        self.finished = OrderedDict()
        self.reporting = False

    def start(self, root):
        with self.lock:
            if not self.reporting:
                Thread(target=self._report, daemon=True, name="WatchTimings").start()
                self.reporting = True
            self.finished.pop(root, None)
            return self.active.setdefault(root, Times())

    def finish(self, root):
        with self.lock:
            if times := self.active.pop(root, None):
                self.finished[root] = times
                if len(self.finished) > 128:
                    self.finished.popitem(last=False)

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
