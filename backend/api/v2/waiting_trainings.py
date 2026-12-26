"""What a training that waits for the device may say about the trainings before it.

Two numbers leave this module and nothing else: how many trainings of all projects on this server come before the
waiting one, and how long they still take. A person may have no right to see the other projects, so no name, id or
project of a training ahead is returned or logged.

The time is given only when it is measured. Every training ahead needs earlier trainings of its own basis that finished
on this server (``durations.py``); one without them leaves the whole time unknown. Trainings that hold the device at the
same time do not add up, so with more than one of them there is no time either. The number alone is always true.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from pathlib import Path

from backend.engine.job_store import UnknownJob, ledger

LOG = logging.getLogger(__name__)
UNKNOWN = dict(trainingsAhead=None, trainingsAheadSeconds=None)


def ahead(request, job_id: str) -> dict:
    from backend.api.routes_training import training_job_manager
    from backend.engine.job_scheduler import JobScheduler
    try:
        rows = JobScheduler(ledger(), training_job_manager._leases).trainings_ahead(job_id)
    except (OSError, ValueError, sqlite3.Error):
        LOG.warning("The trainings before a waiting one could not be counted", exc_info=True)
        return UNKNOWN
    if rows is None:
        return UNKNOWN
    return dict(trainingsAhead=len(rows), trainingsAheadSeconds=_seconds(request, rows))


def _seconds(request, rows: list[dict]) -> float | None:
    if not rows or sum(row["state"] != "queued" for row in rows) > 1:
        return None
    total = 0.0
    for row in rows:
        left = _left(request, row)
        if left is None:
            return None
        total += left
    return round(total, 1) or None  # still waiting: do not report zero seconds


def _left(request, row: dict) -> float | None:
    """Seconds one training still takes by the earlier trainings of its basis; None when that is not known."""
    from . import progress_estimate
    if row["state"] not in ("queued", "accepted", "preparing", "running"):
        return None  # stopping, or its worker cannot be confirmed: when it ends is not known
    try:
        usual = progress_estimate.history(request, row["project_id"], _entry(request, row))
        if not usual or row["state"] == "queued":
            return usual or None
        started = next((e["at_ns"] for e in ledger().events(row["id"]) if e["to_state"] == "running"), None)
    except Exception as exc:  # another project's record cannot be read now: its name stays out of the log
        LOG.info("The time of a training ahead is unknown (%s)", type(exc).__name__)
        return None
    left = usual - ((time.time_ns() - started) / 1e9 if started else 0)
    return left if left > 0 else None  # it already takes longer than the earlier ones did


def _entry(request, row: dict) -> dict:
    from backend.api.routes_project import _load_project_unfenced
    from . import store
    root = Path(request.app.state.project_dir).resolve()
    directory = Path(row["project_dir"] or "")
    if not row["project_dir"] or directory.is_symlink() or directory.resolve().parent != root:
        raise UnknownJob(row["id"])
    return store.job_entry(_load_project_unfenced(directory), row["id"])
