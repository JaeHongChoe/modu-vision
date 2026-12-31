"""Admission to durable writes by the inspection workers of one service."""

from collections import Counter
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import logging
import threading
import time

from . import watch_timing


# Prediction is shared with the line and the single-photo page. Only a worker of an
# inspection supplies this context, and only actual side writes count toward shutdown.
_prediction = ContextVar("inspection_prediction", default=None)


def prediction_write():
    active = _prediction.get()
    if active is None:
        return nullcontext()
    writes, jid = active
    return writes.store(jid)


class InspectionStopped(Exception):
    """No new write. Leave the inspection for the next service start."""


class InspectionWrites:
    def __init__(self):
        self.shutdown = threading.Event()
        self.watches = watch_timing.Watches(self.shutdown)
        self._changed = threading.Condition()
        self._writing = Counter()

    @contextmanager
    def predicting(self, jid):
        token = _prediction.set((self, jid))
        try:
            yield
        finally:
            _prediction.reset(token)

    @contextmanager
    def store(self, jid, db=None):
        # Never hold the condition while doing I/O, taking a project lock or judging a photo.
        with self._changed:
            if self.shutdown.is_set():
                raise InspectionStopped
            self._writing[jid] += 1
        try:
            yield
        except BaseException:
            # A worker keeps the run connection across photos. Finish its transaction before
            # reporting this write over, even when the outer connection has not closed yet.
            if db is not None and db.in_transaction:
                db.rollback()
            raise
        finally:
            with self._changed:
                self._writing[jid] -= 1
                if not self._writing[jid]:
                    del self._writing[jid]
                if not self._writing:
                    self._changed.notify_all()

    def close(self, until):
        with self._changed:
            self.shutdown.set()
            self._changed.wait_for(lambda: not self._writing, max(0, until - time.monotonic()))
            pending = tuple(self._writing)
        for jid in pending:
            logging.getLogger(__name__).warning("Inspection %s still writing at the shutdown deadline", jid)


def start(app):
    app.state.inspection_writes = InspectionWrites()
    app.state.inspection_shutdown = app.state.inspection_writes.shutdown
