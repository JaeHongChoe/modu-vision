"""Elapsed time, remaining time and throughput of long work, measured on the server.

Every screen shows these values as the server gives them, so the training screen, the candidate list and the
inspection screen agree. A remaining time is given only when there is data for it; otherwise ``basis`` is
``"estimating"`` and ``remainingSeconds`` is None. Nothing is invented.

- A single-pass training (anomaly detection reads each photo once, then spends most of its time on a final stage
  that reports nothing) has no honest remaining time. Measured on this server with three real trainings (12 photos
  of 2400x1800, 12 of 4000x3000, 24 of 2400x1800; 28, 75 and 58 seconds, sampled each second), the pace estimate
  gave a number in only 6, 34 and 29 of 27, 74 and 57 samples and was within a factor of two of the time actually
  left in 0, 16 and 18 of them (as little as 0.04 of it early on); the same job size varied by about 35 percent
  between two runs, so an earlier run is no better. It shows elapsed time and ``"unmeasured"`` (no number) while
  it runs, and ``"finishing"`` in its last stage.
- The final stage of a training (finishing) has no progress of its own: its remaining time comes from the median of
  earlier trainings with the same basis, or the answer is ``"finishing"`` with no number.
- One training: from the pace this server has observed for this run (completed epochs and steps per second between
  the first and the latest progress it saw), or, before any progress, from the median duration of earlier successful
  trainings with the same basis on this server (``durations.py``).
- Automatic training and candidate searches: only extend a pace to candidates with the same settings. A quick
  baseline cannot time the next, different recipe. Keep the current candidate's own time available separately.
- Inspection of uploaded photos or a folder: photos per minute since the run started processing and the time for the
  photos left at that pace. Live inspection: photos per minute over the last minutes and the time to clear the queue.

Observations are kept in memory: after a restart the pace is measured again from the next progress.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from statistics import median
from typing import Literal

from pydantic import BaseModel

# A pace needs this much progress and time between the first and the latest observation.
MIN_FRACTION = 0.01
MIN_SECONDS = 5.0
MIN_PHOTOS = 3
WATCH_WINDOW = 300.0
WATCH_MIN_SECONDS = 20.0
_MAX_TRACKED = 512

Basis = Literal["pace", "history", "estimating", "unmeasured", "finishing", "stopping", "done"]
PaceBasis = Literal["measured", "estimating", "idle"]


class TimeEstimate(BaseModel):
    """Elapsed and remaining seconds of a training or a search, as this server measured them."""
    elapsedSeconds: float | None = None
    remainingSeconds: float | None = None
    basis: Basis
    # Automatic training and searches: candidates finished and in total.
    finishedCandidates: int | None = None
    totalCandidates: int | None = None


class InspectionPace(BaseModel):
    """Throughput of an inspection run and the time for the photos still waiting."""
    elapsedSeconds: float | None = None
    photosPerMinute: float | None = None
    remainingSeconds: float | None = None
    waiting: int | None = None
    basis: PaceBasis


_lock = threading.Lock()
_progress: dict[tuple, dict] = {}
_counts: dict[tuple, deque] = {}


def _trim(table):
    while len(table) > _MAX_TRACKED:
        table.pop(next(iter(table)))


def observe(key, fraction, now=None):
    """Record the progress fraction (0..1) of one run. Returns (first, latest) observations as (time, fraction)."""
    now = time.monotonic() if now is None else now
    with _lock:
        seen = _progress.get(key)
        if seen is None or fraction < seen["latest"][1] - 1e-9:
            seen = _progress[key] = dict(first=(now, fraction), latest=(now, fraction))
            _trim(_progress)
        elif fraction > seen["latest"][1] + 1e-9:
            seen["latest"] = (now, fraction)
        return seen["first"], seen["latest"]


def forget(key):
    with _lock:
        _progress.pop(key, None)
        _counts.pop(key, None)


def fraction_of(view):
    """Share of the training done: completed epochs plus the share of steps in the current epoch.

    ``epoch`` is already the number of finished epochs (the training view takes the round under way out of it), so
    the steps of the round under way are the share on top of it."""
    epochs = view.get("epochs") or 0
    if not epochs:
        return None
    epoch = max(0, view.get("epoch") or 0)
    steps = view.get("steps") or 0
    inside = min(1.0, max(0.0, (view.get("step") or 0) / steps)) if steps and epoch < epochs else 0.0
    # Until a round can be kept, allow for another full start.
    return min(1.0, (epoch + inside) / epochs) / (2 if view.get("engineStage") == "scratch_first" else 1)


def paced_remaining(first, latest, now):
    """Seconds left at the pace between two observations, counted from the latest one; None without enough data."""
    (t0, f0), (t1, f1) = first, latest
    if f1 - f0 < MIN_FRACTION or t1 - t0 < MIN_SECONDS:
        return None
    per_unit = (t1 - t0) / (f1 - f0)
    return max(0.0, (1.0 - f1) * per_unit - (now - t1))


def training(view, history_seconds=None, key=None, now=None, *, single_pass=False):
    """The estimate for one training job view (routes._training_view plus the ledger times).

    ``single_pass``: the job reads its photos once and then runs a long final stage (anomaly detection). Its progress
    covers only a small part of the time, so no remaining time is given (see the module note)."""
    now = time.monotonic() if now is None else now
    elapsed = view.get("elapsedSeconds")
    state, stage = view.get("state"), view.get("stage")
    if state in ("done", "failed", "stopped"):
        return dict(elapsedSeconds=elapsed, remainingSeconds=None, basis="done")
    if state == "stopping":
        return dict(elapsedSeconds=elapsed, remainingSeconds=None, basis="stopping")
    if state == "queued":
        return dict(elapsedSeconds=elapsed, remainingSeconds=None, basis="estimating")
    if view.get("engineStage") == "scratch_first":
        return dict(elapsedSeconds=elapsed, remainingSeconds=None, basis="estimating")
    if view.get("engineStage") == "scratch_second":
        history_seconds = None  # ordinary trainings cannot time the second start
    if single_pass and state == "running":
        return dict(elapsedSeconds=elapsed, remainingSeconds=None, basis="finishing" if stage == "finishing" else "unmeasured")
    if stage == "finishing":
        # The last stage (saving, and for some models scoring the photos) reports no progress of its own. Earlier
        # trainings with the same basis on this server give a time; without one only "finishing" is honest.
        left = history_seconds - (elapsed or 0) if history_seconds else 0
        if left > 0:
            return dict(elapsedSeconds=elapsed, remainingSeconds=round(left, 1), basis="history")
        return dict(elapsedSeconds=elapsed, remainingSeconds=None, basis="finishing")
    fraction = fraction_of(view) if state == "running" else None
    if fraction is not None and key is not None and fraction > 0:
        first, latest = observe(key, fraction, now)
        remaining = paced_remaining(first, latest, now)
        if remaining is not None:
            return dict(elapsedSeconds=elapsed, remainingSeconds=round(remaining, 1), basis="pace")
    # History covers processing time only. The duration of an unassigned device wait is unknown.
    if history_seconds and state == "running":
        left = history_seconds - (elapsed or 0)
        if left > 0:
            return dict(elapsedSeconds=elapsed, remainingSeconds=round(left, 1), basis="history")
    return dict(elapsedSeconds=elapsed, remainingSeconds=None, basis="estimating")


def history(request, project_id, entry):
    """Median seconds of earlier successful trainings with this job's basis on this server, or None."""
    basis = entry.get("durationBasis")
    if not basis or request is None:
        return None
    from . import durations
    try:
        return durations.estimate(request, project_id, basis).get("estimatedSeconds")
    except Exception:  # an unreadable history leaves the estimate to the observed pace
        return None


def search(entry, rows_progress, now_wall=None, history_seconds=None):
    """The estimate for a search: ``rows_progress`` maps candidate index to its child's training estimate."""
    now_wall = time.time() if now_wall is None else now_wall
    created = entry.get("created_at")
    finished_at = entry.get("finished_at")
    elapsed = round((finished_at or now_wall) - created, 1) if created is not None else None
    rows = entry["candidates"]
    finished = sum(row["state"] in ("done", "failed", "cancelled") for row in rows)
    base = dict(elapsedSeconds=elapsed, finishedCandidates=finished, totalCandidates=len(rows))
    state = entry.get("last_state")
    if state in ("done", "failed", "stopped"):
        return dict(base, remainingSeconds=None, basis="done")
    if state == "stopping":
        return dict(base, remainingSeconds=None, basis="stopping")
    waiting = sum(row["state"] == "queued" for row in rows)
    current = next((i for i, row in enumerate(rows) if row["state"] == "training"), None)
    if state == "queued" or (waiting and current is None):
        return dict(base, remainingSeconds=None, basis="estimating")
    if current is None:
        return dict(base, remainingSeconds=None, basis="finishing")
    row = rows[current]
    if (row.get("progress") or {}).get("state") == "queued" or any(
        other["state"] == "queued" and other.get("options") != row.get("options") for other in rows
    ):
        return dict(base, remainingSeconds=None, basis="estimating")
    child = rows_progress.get(current) or {}
    current_left = child.get("remainingSeconds")
    if current_left is None:
        final = not waiting and child.get("basis") in ("finishing", "done")
        return dict(base, remainingSeconds=None, basis="finishing" if final else "estimating")
    # A duration measured for training rounds does not predict how long scoring and saving will take.
    if current_left <= 0:
        return dict(base, remainingSeconds=None, basis="estimating")
    walls = [other["finishedAt"] - other["startedAt"] for other in rows
             if other["state"] == "done" and other.get("options") == row.get("options")
             and other.get("startedAt") is not None and other.get("finishedAt") is not None]
    started = row.get("startedAt")
    current_total = ((now_wall - started) if started is not None else (child.get("elapsedSeconds") or 0)) + current_left
    per_candidate = median(walls) if walls else history_seconds or current_total
    if waiting and not per_candidate:
        return dict(base, remainingSeconds=None, basis="estimating")
    remaining = current_left + waiting * (per_candidate or 0)
    basis = "pace" if child.get("basis") == "pace" or (waiting and walls) else "history"
    return dict(base, remainingSeconds=round(remaining, 1), basis=basis)


def _started_ns(job_id):
    from backend.engine.job_store import ledger
    try:
        events = ledger().events(job_id)
    except Exception:  # no ledger record: the pace stays unknown rather than guessed
        return None
    return next((e["at_ns"] for e in events if e["to_state"] == "running"), None)


def inspection(job_id, status, now=None):
    """Throughput of an active inspection run. ``status`` is inspection.status() without this field."""
    state = status.get("state")
    if state not in ("accepted", "running", "paused", "stopping"):
        return None
    processed, total = status.get("processed") or 0, status.get("total") or 0
    if status.get("watch"):
        # A photo that was replaced before it was read took no inspection time.
        judged = max(0, processed - (status.get("replacedPhotos") or {}).get("count", 0))
        return _watch(job_id, judged, status.get("queueLength"), state, now)
    started = _started_ns(job_id)
    now_ns = time.time_ns() if now is None else int(now * 1e9)
    elapsed = (now_ns - started) / 1e9 if started else None
    left = max(0, total - processed)
    # The first few photos include model initialization. Wait for at least
    # the same observation window as training before extrapolating a folder.
    if state in ("running", "stopping") and elapsed and elapsed >= MIN_SECONDS and processed >= MIN_PHOTOS:
        rate = processed / elapsed
        return dict(elapsedSeconds=round(elapsed, 1), photosPerMinute=round(rate * 60, 1),
                    remainingSeconds=round(left / rate, 1), waiting=left, basis="measured")
    return dict(elapsedSeconds=round(elapsed, 1) if elapsed else None, photosPerMinute=None,
                remainingSeconds=None, waiting=left, basis="estimating")


def _watch(job_id, processed, queue, state, now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        samples = _counts.get(("watch", job_id))
        if samples is None or (samples and processed < samples[-1][1]):
            samples = _counts[("watch", job_id)] = deque()
            _trim(_counts)
        if not samples or samples[-1][1] != processed or now - samples[-1][0] >= 5:
            samples.append((now, processed))
        while len(samples) > 2 and now - samples[1][0] > WATCH_WINDOW:
            samples.popleft()
        (t0, n0), (t1, n1) = samples[0], samples[-1]
    rate = None
    if state != "paused" and now - t0 >= WATCH_MIN_SECONDS and n1 > n0:
        rate = (n1 - n0) / (now - t0)
    # Finishing the current queue does not end a watch. Keep its recent rate and never project new arrivals.
    if queue == 0:
        basis, seconds = "idle", 0
    elif queue is None or rate is None:
        basis, seconds = "estimating", None
    else:
        basis, seconds = "measured", round(queue / rate, 1)
    return dict(elapsedSeconds=None, photosPerMinute=round(rate * 60, 1) if rate is not None else None,
                remainingSeconds=seconds, waiting=queue, basis=basis)
