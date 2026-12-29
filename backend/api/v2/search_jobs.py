"""Durable sequential model searches in the project's v2 job catalogue."""

from contextlib import contextmanager
from contextvars import ContextVar, copy_context
import json
import logging
import re
from pathlib import Path
import threading
import time
from uuid import uuid4

from fastapi import Request

from . import label_names, photo_pages, store
from .errors import ApiV2Error

TERMINAL = {"done", "failed", "stopped"}
END_CHECKS = 10  # about one per second; an unreadable ledger must not hold the search
LOG = logging.getLogger(__name__)


def save(project, jid, entry):
    # Caller owns the project lock. Progress reads never rewrite the photo catalogue.
    now = time.time()
    for row in entry["candidates"]:
        # Each candidate's wall time (training and its validation) feeds the remaining-time estimate.
        if row["state"] in ("done", "failed", "cancelled") and row.get("startedAt") and not row.get("finishedAt"):
            row["finishedAt"] = now
    with photo_pages.connection(project) as db:
        jobs = {jid: entry}
        for row in entry["candidates"]:
            if row.get("jobId") and row["state"] != "training":
                jobs.update(_answered(db, row))
        for job, body in jobs.items():
            db.execute("DELETE FROM jobs WHERE id=?", (job,))
            photo_pages.insert_jobs(db, {job: body})


# A candidate of a comparison is no model until the comparison has answered for it (R322). Its training carries
# ``comparison``: "waiting" from its start, nothing once the search has scored it, "unanswered" when the search ended
# without a score. ``routes._job_state_view`` reads it through ``hold``, and every door and list asks that view or the
# ``last_state`` it keeps. Trainings from before this rule carry no such field.
UNANSWERED = "후보 시험이 이 후보를 비교하기 전에 끝나 모델로 사용할 수 없습니다. 후보 시험을 다시 시작하십시오."


def _answered(db, row):
    """The training of a candidate whose row was settled, to be written with the search in one step; {} when the
    training needs no change."""
    from backend.api.routes_training import job_ledger
    from backend.engine.job_store import UnknownJob

    stored = db.execute("SELECT body FROM jobs WHERE id=?", (row["jobId"],)).fetchone()
    child = json.loads(stored[0]) if stored else {}
    if child.get("comparison") != "waiting":
        return {}
    if row["state"] == "done":
        del child["comparison"]
        child["last_state"] = "done"
        return {row["jobId"]: child}
    child["comparison"] = "unanswered"
    if child.get("last_state") not in TERMINAL:
        child["error"] = row.get("error") or UNANSWERED
        try:
            if job_ledger().record(row["jobId"])["state"] == "completed":
                child["last_state"] = "failed"  # nobody has to open it first; one that still runs ends by itself
        except UnknownJob:
            pass
    return {row["jobId"]: child}


# The search alone sees that the training of its candidate has ended: it has to score it before it is a model. The
# scoring asks the same doors as everybody else, so the search names the candidate for its own thread.
_own = ContextVar("candidate the search works on", default=None)


@contextmanager
def working_on(job):
    token = _own.set(job)
    try:
        yield
    finally:
        _own.reset(token)


def works_on(job):
    return _own.get() == job


def hold(project, entry, view):
    """What everybody but the search is shown of a finished training: no model while its comparison has not answered."""
    if view["state"] != "done" or not entry.get("comparison"):
        return view
    view = {k: v for k, v in view.items() if k != "modelId"}
    if entry["comparison"] == "waiting":
        try:
            search = store.job_entry(project, entry["searchId"])
        except ApiV2Error:
            search = {}
        if search.get("last_state", "failed") not in TERMINAL:
            return dict(view, state="running", stage="finishing")
    # Also a search that a restored backup or a lost record ended without settling its candidates.
    return dict(view, state="failed", stage="failed", error=entry.get("error") or UNANSWERED)


def _candidate_view(row, project=None):
    """A failed candidate carries the same short cause as a failed training; its raw error stays for administrators."""
    # Older detector searches stored zero false rejects even with no good validation photos.
    if project and project.get("task") == "detection" and row.get("jobId") and row.get("validation"):
        from . import missed_evidence, stored_results
        from .training_options import detector_history
        model = row["jobId"]
        try:
            entry = store.job_entry(project, model)
        except ApiV2Error as exc:
            if exc.code != "not_found":
                raise
            # A search can outlive its candidate. There is no record to check the old zero against.
            validation = None
        else:
            validation = missed_evidence.or_unknown(
                project, model, lambda: detector_history(
                    stored_results.row(project, model, entry), Path(project["models_dir"]) / model, row["validation"], project))
        row = dict(row, validation=validation)
    if not row.get("error"):
        return row
    from .training_history import explain
    return {**row, "failure": explain(row["error"])}


def view(project, jid, entry, history_seconds=None):
    from . import progress_estimate
    progress = {i: (row.get("progress") or {}).get("timeEstimate") or {}
                for i, row in enumerate(entry["candidates"]) if row["state"] == "training"}
    estimate = progress_estimate.search(entry, progress, history_seconds=history_seconds)
    shown = [_candidate_view(row, project) for row in entry["candidates"]]
    return dict(
        id=jid,
        projectId=project["id"],
        kind="search",
        state=entry["last_state"],
        stage=entry["last_state"],
        candidates=shown,
        runs=entry["runs"],
        maxRuns=entry["maxRuns"],
        selectedModelId=entry.get("selectedModelId"),
        error=entry.get("error"),
        split="val",
        usedForSelection=len(entry["candidates"]) > 1,
        automatic=entry.get("automatic", False),
        singleReason=entry.get("singleReason"),
        splitDigest=entry.get("splitDigest"),
        models=[c["validation"] for c in shown if "validation" in c],
        elapsedSeconds=estimate["elapsedSeconds"],
        timeEstimate=estimate,
    )


def submit(request, project, candidates, budget, *, automatic=False, confirmations=None):
    from . import routes

    jid = "search_" + uuid4().hex
    # Keep only the ASGI scope. The submitting socket and its receive stream end at 202.
    scope = dict(request.scope, state=dict(request.scope.get("state", {})))
    scope["headers"] = [
        (k, v)
        for k, v in scope["headers"]
        if k.lower() not in (b"idempotency-key", b"if-match")
    ]
    worker_request = Request(scope)
    with store.project_lock(project):
        key = request.headers.get("Idempotency-Key")
        actor = getattr(request.state, "team_actor", {}).get(
            "username", "process-token"
        )
        plan = [c.model_dump(exclude_none=True) for c in candidates] if candidates is not None else None
        if key is not None:
            if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", key):
                raise ApiV2Error(422, "invalid_key", "탐색 요청 키 형식을 확인하십시오.")
            with photo_pages.connection(project) as db:
                previous = db.execute(
                    "SELECT id FROM jobs WHERE json_extract(body,'$.kind')='search' AND "
                    "json_extract(body,'$.requestKey')=? AND json_extract(body,'$.created_by')=?",
                    (key, actor),
                ).fetchone()
            if previous:
                saved = store.job_entry(project, previous[0])
                changed_options = not automatic and plan != [c["options"] for c in saved["candidates"]]
                if budget != saved["maxRuns"] or automatic != saved.get("automatic", False) or changed_options:
                    raise ApiV2Error(
                        409,
                        "idempotency_conflict",
                        "같은 요청 키에 다른 탐색 설정이 있습니다.",
                    )
                return view(project, previous[0], saved)
        from .legacy_inputs import require_catalogue
        with photo_pages.connection(project) as db:
            require_catalogue(db)
            _, counts = photo_pages.metadata(db)
            if project["task"] == "classification":
                store.distinct_labels(counts["labels"])
            elif project["task"] == "detection":
                from . import detection
                detection.require_ready(counts)
            elif project["task"] == "segmentation":
                from . import segmentation
                names = segmentation.active_classes(counts["photosPerClass"])
                for candidate in candidates or [None]:
                    segmentation.require_training_classes(names, candidate)
            if candidates:
                from .training_options import require_class_weights, require_synthesis_catalogue, require_weights
                for candidate in candidates:
                    if candidate.warmStart:
                        from . import model_description
                        routes.require_model_kind(project, candidate.warmStart, kind="inspection")
                        model_description.contract(project, candidate.warmStart)
                    require_weights(project["task"], candidate)
                    require_class_weights(project["task"], counts, candidate)
                    require_synthesis_catalogue(db, candidate)
        from .task_availability import require_engine
        require_engine(project)
        if confirmations is not None:
            # A manual search asks what a single training asks, after the options are known to be valid.
            routes.search_gate(project, candidates, confirmations)
        if automatic:
            from . import automatic_training
            routes._finalize_imports(request, project)
            candidates, single = automatic_training.plan(request, project, budget)
        routes._refuse_while_busy(request, project, "후보 탐색")
        from backend.member_allowances import thread_slot
        with thread_slot() as wrap:
            entry = dict(
                kind="search",
                automatic=automatic,
                requestKey=key,
                created_by=actor,
                created_at=time.time(),
                last_state="queued",
                runs=0,
                maxRuns=budget,
                candidates=[
                    dict(
                        options=c.model_dump(exclude_none=True), state="queued", jobId=None
                    )
                    for c in candidates
                ],
            )
            if automatic and single:
                entry["singleReason"] = single
            with photo_pages.connection(project) as db:
                meta, counts = photo_pages.metadata(db)
            entry["policy"] = {
                k: meta.get(k)
                for k in ("normal_label", "review_threshold", "autoOkOverride", "inspectionRegion")
            }
            roles = store.without_photos(meta, counts)
            entry["policy"]["normalRevision"] = meta.get("normalRevision", 0)
            entry["policy"]["normal_aliases"] = label_names.good_aliases(roles)
            if others := label_names.of_others(roles):
                entry["policy"]["namesOfOthers"] = sorted(others)
            save(project, jid, entry)
            thread = threading.Thread(
                target=copy_context().run,
                args=(wrap(run), worker_request, project, jid),
                name="v2-search-" + jid,
                daemon=True,
            )
            try:
                thread.start()
            except RuntimeError:
                finish(entry, "failed", "탐색 실행기를 시작하지 못했습니다.")
                save(project, jid, entry)
                raise
            return view(project, jid, entry)


def finish(entry, state, error=None):
    entry["last_state"] = state
    if state in TERMINAL:
        entry["finished_at"] = time.time()
    if error:
        entry["error"] = error
    for row in entry["candidates"]:
        if row["state"] == "queued":
            row["state"] = "cancelled"


def stop_child(request, jid):
    from backend.api.routes_training import TrainingStopRequest, stop_training
    from .routes import _engine

    _engine(stop_training, TrainingStopRequest(job_id=jid), request)


def child_view(request,project,jid,entry=None):
    from . import training_preparation, routes
    entry = entry or store.job_entry(project,jid)
    if entry.get("preparing"):
        return training_preparation.status(project,jid,entry)
    with working_on(jid):
        return routes._job_state_view(request,project,jid,entry)


def status(request, project, jid):
    from . import progress_estimate

    history_seconds = None
    with store.project_lock(project):
        entry = store.job_entry(project, jid)
        for row in entry["candidates"]:
            if row["state"] != "training":
                continue
            child = store.job_entry(project, row["jobId"])
            history_seconds = progress_estimate.history(request, project["id"], child)
            progress = child_view(request, project, row["jobId"], child)
            row["progress"] = progress
            if entry.get("interrupted") and progress["state"] in TERMINAL:
                row["state"] = {
                    "done": "failed",
                    "failed": "failed",
                    "stopped": "cancelled",
                }[progress["state"]]
                row["error"] = entry["error"]
                finish(entry, "failed", entry["error"])
                save(project, jid, entry)
        return view(project, jid, entry, history_seconds)


def cancel(request, project, jid):
    with store.project_lock(project):
        entry = store.job_entry(project, jid)
        if entry["last_state"] in TERMINAL:
            raise ApiV2Error(409, "job_finished", "종료된 탐색입니다.")
        active = next(
            (c for c in entry["candidates"] if c["state"] == "training"), None
        )
        finish(entry, "stopping" if active else "stopped")
        save(project, jid, entry)
        if active:
            child = store.job_entry(project,active["jobId"])
            if child.get("preparing"):
                from . import training_preparation
                training_preparation.cancel(request,project,active["jobId"])
            else:
                stop_child(request,active["jobId"])
        return view(project, jid, entry)


def rank(candidate):
    metrics = candidate["validation"]
    rejects = metrics["falseRejects"] or 0
    if metrics["missed"] is None:
        return metrics["wrong"], metrics["review"], rejects
    return metrics["missed"], metrics["review"] + rejects, 0


def learned_nothing(metrics):
    """True when the candidate missed every defect or gave every good photo the answer of the defects.

    None of its counts can say so for a classification without a good label or for scores of an earlier version."""
    from backend.engine.training_rounds import tells_nothing

    counts = {k: metrics.get(k) for k in ("defects", "goods", "missed", "rejectedGoods")}
    if any(v is None for v in counts.values()):
        return False
    return tells_nothing(dict(counts, rejected=counts["rejectedGoods"], placed=bool(metrics.get("locationHits"))))


def _learned_nothing_text(project, row):
    from backend.engine.training_rounds import nothing_learned_text

    recipe = {"pretrained": True}
    try:
        recipe = json.loads((Path(project["models_dir"]) / row["jobId"] / "getitune-input.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        pass  # an anomaly model has no such file and always starts from learned weights
    return nothing_learned_text(recipe)


def drop_unlearned(project, row):
    """A compared candidate that told nothing apart fails, and so does its own training: the model list, a judgement
    and the designation ask the training and not the search. Both are settled again after a restart in between."""
    text = _learned_nothing_text(project, row)
    row.update(state="failed", error=text)
    with store.edit_job(project, row["jobId"]) as child:
        child.pop("comparison", None)
        child.update(learnedNothing=True, last_state="failed", error=text)


def select(entry, project=None):
    """Choose among the candidates that told good photos and defects apart. One that did not is no choice, however few
    defects it missed: a model that rejects every photo misses none."""
    from . import automatic_training

    useless = None
    for row in entry["candidates"]:
        if row.get("validation") and learned_nothing(row["validation"]):
            if row["state"] == "done":
                drop_unlearned(project, row)
            useless = useless or row.get("error")
    rows = [c for c in entry["candidates"]
            if c["state"] == "done" and c.get("validation") and not c["validation"].get("failed")]
    if not rows:
        first = next((c["error"] for c in entry["candidates"] if c.get("error")), None)
        finish(entry, "failed", useless or first or
               "검증 사진을 모두 판정한 후보가 없습니다. 각 후보의 검증 기록을 확인하십시오.")
        return
    if entry.get("automatic"):
        best = automatic_training.winner(rows, baseline=rows[0] is entry["candidates"][0])
    else:
        best = min(rows, key=rank)
    entry["selectedModelId"] = best["jobId"]
    finish(entry, "done")


def run(request, project, jid, index=0):
    """Train the candidates in order from ``index``; a resumed search starts at its first unfinished candidate."""
    from . import routes, training_options as options

    unended = {}  # child -> how often it was seen complete without the time it ended
    try:
        while not getattr(request.app.state, "search_shutdown", False):
            evaluate = False
            with store.project_lock(project):
                entry = store.job_entry(project, jid)
                if (
                    entry["last_state"] in TERMINAL
                    or entry.get("interrupted")
                    or getattr(request.app.state, "search_shutdown", False)
                ):
                    return
                row = entry["candidates"][index]
                if row["state"] == "queued":
                    # Publish intent with the child's actual ledger ID before spawning anything.
                    child = "job_" + uuid4().hex
                    row.update(state="training", jobId=child, startedAt=time.time())
                    row.pop("finishedAt", None)
                    entry.update(last_state="running", runs=index + 1)
                    save(project, jid, entry)
                    from . import training_preparation
                    candidate = options.Advanced(**row["options"])
                    if entry.get("automatic"):
                        from . import automatic_training
                        speed, candidate, selection = automatic_training.run_settings(
                            entry["maxRuns"], len(entry["candidates"]), index, candidate)
                    else:
                        speed, selection = "fast", len(entry["candidates"]) > 1
                    def prepare(child_id, state, candidate=candidate):
                        routes._start_training(request,project,speed,candidate,validation_only=selection,
                                               search_id=jid,child_id=child_id,recorded_state=state)
                    with photo_pages.connection(project) as db:
                        job = training_preparation.dispatch(request,project,db,child,prepare,
                                                           speed=speed,searchId=jid,validationOnly=selection,
                                                           **({"comparison": "waiting"} if selection else {}))
                    entry.setdefault("inputReference",job["inputReference"])
                    save(project,jid,entry)
                child = row["jobId"]
                trained = store.job_entry(project,child)
                if trained.get("manifestDigest") and not entry.get("manifestDigest"):
                    entry.update(manifestDigest=trained["manifestDigest"],splitDigest=trained["splitDigest"])
                    save(project,jid,entry)
                progress = child_view(request,project,child,trained)
                checks = unended.get(child, 0)
                if progress["state"] == "done" and not progress.get("finishedAt") and checks < END_CHECKS:
                    # The model can be complete just before the ledger commits its end. Wait for the
                    # terminal event so that the search can record the actual training time.
                    unended[child] = checks + 1
                elif progress["state"] in TERMINAL:
                    # The worker holds this child at "finishing" until we score it. Its training
                    # time is already known, even when the search later rejects the model.
                    if (progress["state"] == "done" and trained.get("comparison") == "waiting"
                            and trained.get("durationBasis") and not trained.get("durationRecorded")):
                        with store.edit_job(project, child) as current:
                            routes._record_training_duration(request, project, child, current, progress)
                    row["progress"] = progress
                    if (
                        entry["last_state"] == "stopping"
                        or progress["state"] == "stopped"
                    ):
                        # One that finished has no answer of the comparison, and there will be none.
                        row["state"] = "failed" if progress["state"] == "failed" else "cancelled"
                        finish(entry, "stopped")
                    elif progress["state"] == "failed":
                        row.update(state="failed", error=progress.get("error"))
                        from .training_history import explain
                        # An automatic search tries every candidate, also after a first one that failed. A manual one
                        # stops at a failure, but a candidate that learned nothing is a result like any other, and one
                        # whose pretrained file went away says nothing about the others.
                        if entry.get("automatic") or explain(row["error"])["code"] in ("nothing_learned", "pretrained_missing"):
                            index += 1
                            if index == len(entry["candidates"]):
                                select(entry, project)
                            else:
                                save(project, jid, entry)
                                continue
                        else:
                            finish(entry, "failed", progress.get("error") or "후보 학습이 실패했습니다.")
                    elif entry.get("automatic") and len(entry["candidates"]) == 1:
                        row["state"] = "done"
                        entry["selectedModelId"] = child
                        finish(entry, "done")
                    else:
                        evaluate = True
                    if not evaluate:
                        save(project, jid, entry)
                        return
            if evaluate:
                # Validation may take minutes. Keep polling and cancellation responsive.
                try:
                    if trained.get("comparison") == "waiting":
                        routes.record_training_files(project, child, trained, progress.get("finishedAt"))
                    with working_on(child):
                        metrics = options.compare(request, project, [child], "val", entry["policy"])["models"][0]
                    evaluation_error = None
                except Exception as exc:
                    if not entry.get("automatic"):
                        raise
                    LOG.exception("Automatic candidate %s could not be scored", child)
                    evaluation_error = exc.message if isinstance(exc, ApiV2Error) else "평가를 완료하지 못했습니다. 관리자가 서버 로그를 확인하십시오."

                with store.project_lock(project):
                    entry = store.job_entry(project, jid)
                    row = entry["candidates"][index]
                    if evaluation_error is None:
                        row.update(state="done", validation=metrics, progress=progress)
                        if learned_nothing(metrics):  # at once: the search may be stopped before it chooses
                            drop_unlearned(project, row)
                    else:
                        row.update(state="failed", error=evaluation_error, progress=progress)
                    index += 1
                    if entry["last_state"] == "stopping":
                        finish(entry, "stopped")
                    elif index == len(entry["candidates"]):
                        select(entry, project)
                    save(project, jid, entry)
                    if entry["last_state"] in TERMINAL:
                        return
            time.sleep(1)
    except Exception as exc:
        LOG.exception("Search %s failed", jid)
        with store.project_lock(project):
            entry = store.job_entry(project, jid)
            row = entry["candidates"][index]
            message = exc.message if isinstance(exc, ApiV2Error) else "모델 비교를 완료하지 못했습니다. 관리자가 서버 로그를 확인하십시오."
            row.update(state="failed", error=message)
            if row.get("jobId"):
                try:
                    stop_child(request, row["jobId"])
                except Exception:
                    LOG.exception("Could not deliver stop to %s", row["jobId"])
            finish(entry, "failed", message)
            save(project, jid, entry)


RESTARTED = "서버 재시작으로 탐색을 중단했습니다."
CANDIDATE_LOST = "서버 재시작으로 이 후보의 학습이 끊겨 처음부터 다시 학습합니다."
CANDIDATE_LOST_TWICE = "서버 재시작으로 이 후보의 학습이 두 번 끊겼습니다. 다시 학습하지 않습니다."
MAX_RESTARTS = 1
ACCOUNT_GONE = "이 학습을 시작한 계정이 없거나 사용 중지되어, 서버 재시작 뒤 남은 후보를 학습하지 않았습니다."


def recover(app):
    """Continue each unfinished search after a restart from its persisted plan.

    A candidate whose training worker outlived the restart is followed to its end. A candidate whose training was
    lost with the server (not yet handed to the engine, or interrupted) is trained again once from the start, with
    the reason recorded on the candidate; a second loss marks it failed with that reason. A search that was being
    stopped finishes stopping. A search that cannot be resumed (its project cannot be loaded) fails with the reason,
    and its running child is stopped, as before."""
    import sqlite3

    root = getattr(app.state, "project_dir", None)
    if not root:
        return
    for directory in Path(root).glob("*"):
        if directory.is_symlink() or not store.is_v2_project(directory):
            continue
        if not (directory / "v2" / "catalog.sqlite").is_file():
            continue
        try:
            resumable = recover_project(directory, resume=True)
        except Exception:   # whatever one project holds, the others start
            LOG.exception("Could not recover searches in %s", directory)
            continue
        if not resumable:
            continue
        try:
            from backend.api.routes_project import _load_project_unfenced
            project = _load_project_unfenced(directory)
        except Exception:
            LOG.exception("Could not load %s to resume its searches", directory)
            recover_project(directory, resume=False)
            continue
        for jid, index in resumable:
            resume(app, project, jid, index)


def _role_changed(project, policy):
    """Older searches carry the original name only. A rename leaves the role in force."""
    if "normal_label" not in policy:
        return False
    from .verdict import project_normal_classes
    state = store.without_photos(*store.metadata(project))
    if policy.get("normalRevision", state.get("normalRevision", 0)) != state.get("normalRevision", 0):
        return True
    old = policy["normal_label"]
    if not old or not state.get("normal_label"):
        return old != state.get("normal_label")
    return old not in project_normal_classes([old], state)


def recover_project(directory, *, resume=False):
    """Settle each unfinished search of one project after a restart.

    With ``resume`` the searches are prepared to continue and returned as (search id, first unfinished candidate);
    without it they fail with the restart as the reason and their running child is stopped."""
    from backend.api.routes_training import job_ledger
    from backend.engine.job_store import UnknownJob

    project = dict(project_dir=str(directory))
    with store.project_lock(project), photo_pages.connection(project) as db:
        jobs = photo_pages.records(db, "jobs", "WHERE active=1")
    resumable = []
    for jid, entry in jobs.items():
        if entry["kind"] != "search" or entry["last_state"] in TERMINAL:
            continue
        with store.project_lock(project):
            if not resume:
                entry["interrupted"] = True
                finish(entry, "failed", RESTARTED)
            stopping = entry["last_state"] == "stopping"
            for row in entry["candidates"]:
                if row["state"] != "training":
                    continue
                child = row["jobId"]
                try:
                    native = job_ledger().record(child)
                except UnknownJob:
                    native = None
                if native is not None and (
                    native["kind"] != "training"
                    or not re.fullmatch(r"job_[0-9a-f]{32}", child)
                    or Path(native["output_dir"]).resolve()
                    != directory.resolve() / "models" / child
                ):
                    row.update(state="failed", error="프로젝트 학습 기록을 확인할 수 없습니다.")
                    continue
                lost = native is None or native["state"] == "interrupted"
                if resume and not stopping:
                    if lost:
                        restarts = row.get("restarts", 0)
                        if restarts >= MAX_RESTARTS:
                            row.update(state="failed", error=CANDIDATE_LOST_TWICE)
                        else:
                            # The lost child keeps its own failed record; the candidate is trained again.
                            row.setdefault("lostJobIds", []).append(child)
                            row.update(state="queued", jobId=None, restarts=restarts + 1, note=CANDIDATE_LOST)
                            row.pop("progress", None)
                            row.pop("startedAt", None)
                    continue
                if native is None:
                    row.update(state="failed" if not stopping else "cancelled",
                               error="학습 접수 전에 중단되었습니다.")
                    continue
                if native["state"] in ("completed", "failed", "cancelled", "interrupted", "aborted"):
                    if resume:
                        continue  # the resumed loop reads the child's end and finishes stopping
                    row["state"] = {
                        "completed": "failed",
                        "cancelled": "cancelled",
                        "aborted": "cancelled",
                    }.get(native["state"], "failed")
                    row["error"] = entry["error"]
                else:
                    entry["last_state"] = "stopping"
                    job_ledger().request_cancel(child, "local", RESTARTED if not resume else "stop requested")
                    stop_child(None, child)
            if resume and not stopping and _role_changed(project, entry.get("policy") or {}):
                # The running child, if any, was checked against this project's ledger above.
                save(project, jid, entry)
                abandon(project, jid, "탐색을 시작한 뒤 양품 이름표가 바뀌어 같은 기준으로 후보를 비교할 수 없습니다. "
                        "양품 이름표를 확인한 뒤 탐색을 다시 시작하십시오.")
                continue
            if resume:
                index = next((i for i, row in enumerate(entry["candidates"])
                              if row["state"] in ("queued", "training")), None)
                if index is None:
                    if stopping:
                        finish(entry, "stopped")
                    else:
                        try:
                            select(entry, dict(project, models_dir=str(directory / "models")))
                        except (KeyError, ValueError):
                            finish(entry, "failed", RESTARTED)
                elif stopping and entry["candidates"][index]["state"] == "queued":
                    finish(entry, "stopped")
                else:
                    entry["resumedAt"] = time.time()
                    resumable.append((jid, index))
            save(project, jid, entry)
    return resumable


def resume_actor(app, entry):
    """The account that started the search, as the team server's sign-in gives it (or None for a single-user server
    and for searches started with the process token). LookupError when that account is gone or disabled: a resumed
    search must not continue with more rights than the person who started it."""
    created_by = entry.get("created_by")
    accounts = getattr(app.state, "team_accounts", None)
    if not created_by or created_by == "process-token" or accounts is None:
        return None, None
    actor = next((u for u in accounts.users() if u["username"] == created_by), None)
    if actor is None or actor["disabled"]:
        raise LookupError(created_by)
    return actor, accounts


def resume_request(app, project, entry):
    """A request scope for a search the server resumes without a client request: the project, its context and the
    person who started the search. It carries no headers, cookies or tokens."""
    registry = app.state.context_registry
    registry.register_project(project)
    state = {"scoped_project": project, "project_context": registry.context(project, None)}
    actor, accounts = resume_actor(app, entry)
    if actor is not None:
        state.update(team_actor=actor, team_accounts=accounts)
    return Request(dict(type="http", app=app, method="POST", headers=[], query_string=b"", state=state,
                        path=f"/api/v2/projects/{project['id']}/training", path_params={"project_id": project["id"]}))


def abandon(project, jid, reason):
    """End a search the server cannot resume: it fails with ``reason`` and its running candidate is stopped."""
    from backend.api.routes_training import job_ledger
    with store.project_lock(project):
        entry = store.job_entry(project, jid)
        for row in entry["candidates"]:
            if row["state"] == "training" and row.get("jobId"):
                try:
                    job_ledger().request_cancel(row["jobId"], "local", reason)
                    stop_child(None, row["jobId"])
                except Exception:  # the child may already be gone; the search still ends with its reason
                    LOG.warning("Could not stop candidate %s of search %s", row["jobId"], jid)
                row.update(state="cancelled", error=reason)
            elif row["state"] == "queued":
                row["state"] = "cancelled"
        finish(entry, "failed", reason)
        save(project, jid, entry)


def resume(app, project, jid, index):
    """Continue the search in its own thread with the storage scope of its project."""
    from contextvars import Context
    from backend.contracts.context import current_project_context
    from backend.engine.annotation_storage import (set_request_annotation_root, set_request_project_root,
                                                   set_request_shared_scope)
    from backend.engine.dataset_loaders import set_request_split_root

    entry = store.job_entry(project, jid)
    try:
        request = resume_request(app, project, entry)
    except Exception as exc:
        if isinstance(exc, LookupError):
            LOG.warning("Not resuming search %s: the account that started it is gone or disabled", jid)
        else:
            LOG.exception("Could not build the scope to resume search %s", jid)
        abandon(project, jid, ACCOUNT_GONE if isinstance(exc, LookupError) else RESTARTED)
        return
    from backend.member_allowances import member_context
    actor = getattr(request.state, "team_actor", None)
    accounts = getattr(request.state, "team_accounts", None)

    def scoped():
        current_project_context.set(request.state.project_context)
        set_request_project_root(Path(project["project_dir"]))
        set_request_shared_scope(False)
        set_request_annotation_root(Path(project["annotations_dir"]))
        set_request_split_root(Path(project["dataset_dir"]) / "splits")
        # The same member scope as the request that started the search (job allowances count the member's work).
        with member_context(actor, accounts):
            run(request, project, jid, index)

    LOG.info("Resuming search %s at candidate %d after a restart", jid, index + 1)
    try:
        threading.Thread(target=Context().run, args=(scoped,), name="v2-search-" + jid, daemon=True).start()
    except RuntimeError:
        abandon(project, jid, "탐색 실행기를 시작하지 못했습니다.")
