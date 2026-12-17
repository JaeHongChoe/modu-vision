"""Elapsed and remaining time measured on the server (follow-up r3-progress, row 5).

The screens show these values as given, so the estimate must say "estimating" until there is data and never invent
a number.
"""
from __future__ import annotations

from uuid import uuid4

from backend.api.v2 import progress_estimate as pe


def _key():
    return ("project", uuid4().hex)


def test_training_says_estimating_until_progress_is_measured():
    key = _key()
    view = dict(state="running", stage="preparing", elapsedSeconds=4.0, epoch=0, epochs=5)
    assert pe.training(view, None, key=key, now=0)["basis"] == "estimating"
    first = dict(view, stage="training", epoch=1, elapsedSeconds=20.0)
    assert pe.training(first, None, key=key, now=10)["remainingSeconds"] is None
    second = dict(first, epoch=2, elapsedSeconds=30.0)
    estimate = pe.training(second, None, key=key, now=20)
    # One epoch took 10 s between the observations; three are left.
    assert estimate == dict(elapsedSeconds=30.0, remainingSeconds=30.0, basis="pace")
    # Between epoch reports the time since the last report is counted down, never below zero.
    assert pe.training(second, None, key=key, now=25)["remainingSeconds"] == 25.0
    assert pe.training(second, None, key=key, now=90)["remainingSeconds"] == 0.0


def test_steps_inside_an_epoch_count_as_progress():
    key = _key()
    view = dict(state="running", stage="training", elapsedSeconds=1.0, epoch=0, epochs=2, step=10, steps=100)
    pe.training(view, None, key=key, now=0)
    estimate = pe.training(dict(view, step=60), None, key=key, now=50)
    # 50 steps of 200 in 50 s: 140 steps left at one step per second.
    assert estimate["basis"] == "pace" and abs(estimate["remainingSeconds"] - 140.0) < 1e-6


def test_history_is_used_before_any_progress_and_never_below_zero():
    view = dict(state="running", stage="preparing", elapsedSeconds=30.0, epoch=0, epochs=5)
    assert pe.training(view, 100.0, key=_key(), now=0) == dict(elapsedSeconds=30.0, remainingSeconds=70.0,
                                                                basis="history")
    late = dict(view, elapsedSeconds=130.0)
    assert pe.training(late, 100.0, key=_key(), now=0)["basis"] == "estimating"


def test_ended_stopping_and_finishing_have_no_remaining_time():
    for view, basis in ((dict(state="done", elapsedSeconds=9.0), "done"),
                        (dict(state="stopping", elapsedSeconds=9.0), "stopping"),
                        (dict(state="running", stage="finishing", elapsedSeconds=9.0, epoch=5, epochs=5), "finishing")):
        estimate = pe.training(view, 100.0, key=_key(), now=0)
        assert estimate["basis"] == basis and estimate["remainingSeconds"] is None


def _rows(*states, walls=()):
    rows = [dict(state=s) for s in states]
    for row, wall in zip(rows, walls):
        if wall is not None:
            row.update(startedAt=1000.0, finishedAt=1000.0 + wall)
    return rows


def test_search_adds_the_current_candidate_and_the_waiting_ones():
    entry = dict(created_at=1000.0, last_state="running",
                 candidates=_rows("done", "done", "training", "queued", walls=(100, 140)))
    entry["candidates"][2]["startedAt"] = 1240.0
    estimate = pe.search(entry, {2: dict(remainingSeconds=30.0, basis="pace")}, now_wall=1300.0)
    # The running candidate's 30 s plus one waiting candidate at the median of the finished ones (120 s).
    assert estimate["remainingSeconds"] == 150.0 and estimate["elapsedSeconds"] == 300.0
    assert (estimate["finishedCandidates"], estimate["totalCandidates"]) == (2, 4)


def test_search_estimates_from_history_or_the_running_candidate_and_otherwise_waits():
    entry = dict(created_at=0.0, last_state="running", candidates=_rows("training", "queued"))
    entry["candidates"][0]["startedAt"] = 0.0
    assert pe.search(entry, {0: dict(remainingSeconds=None, basis="estimating")}, now_wall=10.0)["basis"] == "estimating"
    from_history = pe.search(entry, {0: dict(remainingSeconds=50.0, basis="history")}, now_wall=10.0,
                             history_seconds=80.0)
    assert from_history["remainingSeconds"] == 130.0
    # Without history the running candidate's projected total (10 s so far + 50 s) stands for the next one.
    projected = pe.search(entry, {0: dict(remainingSeconds=50.0, basis="pace")}, now_wall=10.0)
    assert projected["remainingSeconds"] == 110.0 and projected["basis"] == "pace"
    last = dict(entry, candidates=_rows("done", "training", walls=(60, None)))
    assert pe.search(last, {1: dict(remainingSeconds=None, basis="finishing")}, now_wall=10.0)["basis"] == "finishing"
    ended = dict(entry, last_state="done", finished_at=95.0)
    assert pe.search(ended, {}, now_wall=500.0) == dict(elapsedSeconds=95.0, finishedCandidates=0, totalCandidates=2,
                                                        remainingSeconds=None, basis="done")


def test_inspection_pace_from_the_ledger_start(monkeypatch):
    monkeypatch.setattr(pe, "_started_ns", lambda job: 100 * 10**9)
    status = dict(state="running", processed=60, total=360)
    pace = pe.inspection("run", status, now=130.0)
    # 60 photos in 30 s: 120 per minute, 300 left take 150 s.
    assert pace == dict(elapsedSeconds=30.0, photosPerMinute=120.0, remainingSeconds=150.0, waiting=300,
                        basis="measured")
    assert pe.inspection("run", dict(status, processed=2), now=130.0)["basis"] == "estimating"
    warmup = pe.inspection("run", dict(status, processed=4, total=3344), now=101.3)
    assert warmup == dict(elapsedSeconds=1.3, photosPerMinute=None, remainingSeconds=None,
                          waiting=3340, basis="estimating")
    assert pe.inspection("run", status, now=105.0)["photosPerMinute"] == 720.0
    assert pe.inspection("run", dict(status, state="completed"), now=130.0) is None


def test_live_inspection_pace_over_recent_minutes():
    job = uuid4().hex
    status = dict(state="running", processed=10, total=10, watch={"folder": "x"}, queueLength=6)
    assert pe.inspection(job, status, now=0.0)["basis"] == "estimating"
    pace = pe.inspection(job, dict(status, processed=40), now=60.0)
    assert pace["photosPerMinute"] == 30.0 and pace["remainingSeconds"] == 12.0 and pace["waiting"] == 6
    idle = pe.inspection(job, dict(status, processed=40, queueLength=0), now=70.0)
    assert idle["remainingSeconds"] == 0 and idle["basis"] == "idle"
    assert idle["photosPerMinute"] == 25.7
    unknown = pe.inspection(job, dict(status, processed=40, queueLength=None), now=71.0)
    assert unknown["remainingSeconds"] is None and unknown["basis"] == "estimating"
    resumed = pe.inspection(job, dict(status, processed=41, queueLength=2), now=72.0)
    assert resumed["remainingSeconds"] > 0 and resumed["basis"] == "measured"

def test_reservation_wait_is_not_a_promise_of_training_or_search_time():
    queued = dict(state="queued", stage="waiting", elapsedSeconds=1.0, waitReason="uncertain_reservation")
    estimate = pe.training(queued, history_seconds=90, key=_key(), now=0)
    assert estimate == dict(basis="estimating", elapsedSeconds=1.0, remainingSeconds=None)
    rows = _rows("done", "training", "queued", walls=(60,))
    rows[1]["progress"] = queued
    # A saved child from an older server can still carry a history estimate during the wait.
    old = {1: dict(basis="history", remainingSeconds=89)}
    entry = dict(created_at=1000.0, last_state="running", candidates=rows)
    assert pe.search(entry, old, now_wall=1100.0, history_seconds=90) == dict(
        basis="estimating", elapsedSeconds=100.0, remainingSeconds=None, finishedCandidates=1, totalCandidates=3,
    )
    pending = dict(entry, last_state="queued", candidates=_rows("queued", "queued"))
    assert pe.search(pending, {}, now_wall=1100.0, history_seconds=90)["remainingSeconds"] is None
    rows[1]["progress"]["state"] = "running"
    assert pe.search(entry, old, now_wall=1100.0, history_seconds=90)["remainingSeconds"] == 149.0
