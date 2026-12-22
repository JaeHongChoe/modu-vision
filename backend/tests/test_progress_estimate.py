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


def test_engine_round_in_progress_is_not_a_completed_round(monkeypatch):
    from backend.api.v2 import routes

    status = dict(job_id="job", status="running", current_epoch=1, total_epochs=5,
                  current_step=2, total_steps=7, loss_history=[])
    monkeypatch.setattr(routes, "_engine", lambda *_args, **_kwargs: status)
    monkeypatch.setattr(routes.training_curves, "observe", lambda *_args: None)

    def read():
        return routes._training_view(None, {"id": "project"}, "job")

    first = read()
    assert (first["stage"], first["epoch"], first["step"]) == ("training", 0, 2)
    assert abs(pe.fraction_of(first) - 2 / 35) < 1e-9
    status.update(current_epoch=4, current_step=7, loss_history=[{"epoch": 4}])
    complete = read()
    assert (complete["epoch"], complete["step"], pe.fraction_of(complete)) == (4, 0, .8)
    status.update(current_epoch=5, current_step=1)
    last = read()
    assert (last["stage"], last["epoch"], last["step"]) == ("training", 4, 1)
    assert abs(pe.fraction_of(last) - 29 / 35) < 1e-9
    key = _key()
    pe.training(first, key=key, now=0)
    assert pe.training(last, key=key, now=27)["remainingSeconds"] == 6.0
    status.update(current_step=7, loss_history=[{"epoch": 5}])
    assert read()["stage"] == "finishing" and pe.fraction_of(read()) == 1
    status.update(status="completed")
    assert read()["state"] == "done" and read()["epoch"] == 5


def test_history_is_used_before_any_progress_and_never_below_zero():
    view = dict(state="running", stage="preparing", elapsedSeconds=30.0, epoch=0, epochs=5)
    assert pe.training(view, 100.0, key=_key(), now=0) == dict(elapsedSeconds=30.0, remainingSeconds=70.0,
                                                                basis="history")
    late = dict(view, elapsedSeconds=130.0)
    assert pe.training(late, 100.0, key=_key(), now=0)["basis"] == "estimating"


def test_ended_and_stopping_have_no_remaining_time():
    for view, basis in ((dict(state="done", elapsedSeconds=9.0), "done"),
                        (dict(state="stopping", elapsedSeconds=9.0), "stopping")):
        estimate = pe.training(view, 100.0, key=_key(), now=0)
        assert estimate["basis"] == basis and estimate["remainingSeconds"] is None


def test_the_final_stage_uses_earlier_trainings_and_otherwise_says_only_that_it_is_finishing():
    view = dict(state="running", stage="finishing", elapsedSeconds=60.0, epoch=5, epochs=5)
    # The stage reports no progress of its own: earlier trainings with this basis give a time.
    assert pe.training(view, 100.0, key=_key(), now=0) == dict(elapsedSeconds=60.0, remainingSeconds=40.0,
                                                                basis="history")
    # Without a history, or when this run is already longer than every earlier one, no number is invented.
    for history in (None, 0, 60.0, 30.0):
        estimate = pe.training(view, history, key=_key(), now=0)
        assert estimate == dict(elapsedSeconds=60.0, remainingSeconds=None, basis="finishing"), history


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


def test_a_short_baseline_does_not_predict_different_candidates_or_unmeasured_validation():
    rows = _rows("done", "queued", "queued", walls=(16,))
    rows[0]["options"] = {}
    rows[1]["options"] = {"augmentation": "strong"}
    rows[2]["options"] = {"inputSize": 320}
    entry = dict(created_at=1000.0, last_state="running", candidates=rows)
    measured = {1: dict(basis="pace", remainingSeconds=12.0, elapsedSeconds=20.0)}

    def estimate(child):
        return pe.search(entry, child, now_wall=1036.0)

    assert estimate({})["remainingSeconds"] is None
    rows[1].update(state="training", startedAt=1016.0)
    assert estimate(measured)["remainingSeconds"] is None
    rows[2]["options"] = dict(rows[1]["options"])
    # The completed baseline is not a timing sample for the two matching recipes.
    assert estimate(measured)["remainingSeconds"] == 12 + 32
    assert estimate({1: dict(basis="finishing")})["remainingSeconds"] is None
    rows.pop()
    assert estimate(measured)["remainingSeconds"] == 12.0
    assert estimate({1: dict(basis="pace", remainingSeconds=0)})["remainingSeconds"] is None
    assert estimate({1: dict(basis="done")})["basis"] == "finishing"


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


def test_a_single_pass_job_gives_no_remaining_time_while_it_runs():
    """An anomaly model reads each photo once (one epoch), then spends most of its time in a final stage that reports
    nothing. Its steps therefore say nothing about the end: no number, whatever the steps and the history show."""
    key = _key()
    # ``epoch`` counts finished rounds (the training view takes the round under way out of it).
    view = dict(state="running", stage="training", elapsedSeconds=5.0, epoch=0, epochs=1, step=20, steps=200)
    pe.training(view, 150.0, key=key, now=0, single_pass=True)
    estimate = pe.training(dict(view, step=120), 150.0, key=key, now=100, single_pass=True)
    assert estimate == dict(elapsedSeconds=5.0, remainingSeconds=None, basis="unmeasured")
    # The same steps of a job that is not single-pass (the flag is the project type) are still paced.
    other = _key()
    pe.training(view, None, key=other, now=0)
    assert pe.training(dict(view, step=120), None, key=other, now=100)["basis"] == "pace"


def test_progress_never_goes_backwards_and_keeps_its_pace_across_epochs(monkeypatch):
    """The last step of an epoch and the report of the epoch's end carry the same numbers; the next epoch's first step
    must not fall below them, or the pace record is thrown away at every epoch boundary. The numbers go through the
    training view, which names the finished rounds."""
    from backend.api.v2 import routes

    epochs, batches = 5, 20
    status = dict(job_id="job", status="running", phase="training", total_epochs=epochs, total_steps=batches,
                  current_epoch=1, current_step=0, loss_history=[])
    monkeypatch.setattr(routes, "_engine", lambda *_args, **_kwargs: status)
    monkeypatch.setattr(routes.training_curves, "observe", lambda *_args: None)
    reports = []
    for epoch in range(1, epochs + 1):
        reports += [(epoch, step, epoch - 1) for step in range(1, batches + 1)]
        reports.append((epoch, batches, epoch))      # the epoch-end report keeps both numbers and adds its loss

    def read(epoch, step, finished):
        status.update(current_epoch=epoch, current_step=step, loss_history=[{"epoch": n} for n in range(1, finished + 1)])
        return routes._training_view(None, {"id": "project"}, "job")

    views = [read(*report) for report in reports]
    fractions = [pe.fraction_of(view) for view in views]
    assert all(b >= a - 1e-9 for a, b in zip(fractions, fractions[1:])), fractions
    assert fractions[-1] == 1.0 and fractions[batches - 1] == 1 / epochs
    key = _key()
    bases = []
    for second, view in enumerate(views):
        view = dict(view, state="running", elapsedSeconds=float(second))
        bases.append(pe.training(view, None, key=key, now=float(second))["basis"])
    first = bases.index("pace")
    assert all(basis in ("pace", "finishing") for basis in bases[first:]), bases


def test_the_training_view_of_an_anomaly_project_gives_no_number(monkeypatch):
    from contextlib import contextmanager

    from backend.api.v2 import routes

    @contextmanager
    def no_store(*args, **kwargs):
        yield {}

    monkeypatch.setattr(routes, "_engine", lambda *a, **kw: dict(
        job_id="job", status="running", phase="training", current_epoch=1, total_epochs=1,
        current_step=30, total_steps=100))
    monkeypatch.setattr(routes.store, "edit_job", no_store)
    for task, basis in (("anomaly", "unmeasured"), ("classification", "estimating")):
        project = {"id": "project", "task": task, "project_dir": f"p-{task}"}
        view = routes._job_state_view(None, project, "job", dict(kind="training"))
        assert view["timeEstimate"]["basis"] == basis and view["timeEstimate"]["remainingSeconds"] is None, task


def test_the_last_epoch_is_training_until_its_steps_are_done(monkeypatch):
    from backend.api.v2 import routes

    def view(step, steps=100, epoch=1, epochs=1):
        # The engine names the round under way; its end is reported with the loss of that round.
        monkeypatch.setattr(routes, "_engine", lambda *a, **kw: dict(
            job_id="job", status="running", phase="training", current_epoch=epoch, total_epochs=epochs,
            current_step=step, total_steps=steps, loss_history=[{"epoch": epoch}] if step >= steps else []))
        return routes._training_view(None, {"id": "project"}, "job")

    assert view(40)["stage"] == "training"
    assert view(100)["stage"] == "finishing"
    assert view(10, epoch=3, epochs=3)["stage"] == "training"
    assert view(100, epoch=3, epochs=3)["stage"] == "finishing"
    assert view(100, epoch=2, epochs=3)["stage"] == "training"
