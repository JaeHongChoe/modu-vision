"""Durable sequential model searches in the project's v2 job catalogue."""

from contextvars import copy_context
import logging
import re
from pathlib import Path
import threading
import time
from uuid import uuid4

from fastapi import Request

from . import photo_pages, store
from .errors import ApiV2Error

TERMINAL = {"done", "failed", "stopped"}
LOG = logging.getLogger(__name__)


def save(project, jid, entry):
    # Caller owns the project lock. Progress reads never rewrite the photo catalogue.
    with photo_pages.connection(project) as db:
        db.execute("DELETE FROM jobs WHERE id=?", (jid,))
        photo_pages.insert_jobs(db, {jid: entry})


def view(project, jid, entry):
    return dict(
        id=jid,
        projectId=project["id"],
        kind="search",
        state=entry["last_state"],
        stage=entry["last_state"],
        candidates=entry["candidates"],
        runs=entry["runs"],
        maxRuns=entry["maxRuns"],
        selectedModelId=entry.get("selectedModelId"),
        error=entry.get("error"),
        split="val",
        usedForSelection=True,
        splitDigest=entry.get("splitDigest"),
        models=[c["validation"] for c in entry["candidates"] if "validation" in c],
    )


def submit(request, project, candidates, budget):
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
        plan = [c.model_dump(exclude_none=True) for c in candidates]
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
                if budget != saved["maxRuns"] or plan != [
                    c["options"] for c in saved["candidates"]
                ]:
                    raise ApiV2Error(
                        409,
                        "idempotency_conflict",
                        "같은 요청 키에 다른 탐색 설정이 있습니다.",
                    )
                return view(project, previous[0], saved)
        routes._refuse_while_busy(request, project, "후보 탐색")
        from backend.member_allowances import thread_slot
        with thread_slot() as wrap:
            entry = dict(
                kind="search",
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
            with photo_pages.connection(project) as db:
                meta, _ = photo_pages.metadata(db)
            entry["policy"] = {
                k: meta.get(k)
                for k in ("normal_label", "review_threshold", "autoOkOverride")
            }
            entry["policy"]["normal_aliases"] = meta.get("normal_aliases", [])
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
    return routes._job_view(request,project,jid,entry)


def status(request, project, jid):

    with store.project_lock(project):
        entry = store.job_entry(project, jid)
        for row in entry["candidates"]:
            if row["state"] != "training":
                continue
            progress = child_view(request, project, row["jobId"])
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
        return view(project, jid, entry)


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


def run(request, project, jid):
    from . import routes, training_options as options

    index = 0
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
                    row.update(state="training", jobId=child)
                    entry.update(last_state="running", runs=index + 1)
                    save(project, jid, entry)
                    from . import training_preparation
                    candidate = options.Advanced(**row["options"])
                    def prepare(child_id, state, candidate=candidate):
                        routes._start_training(request,project,"fast",candidate,validation_only=True,
                                               search_id=jid,child_id=child_id,recorded_state=state)
                    with photo_pages.connection(project) as db:
                        job = training_preparation.dispatch(request,project,db,child,prepare,
                                                           speed="fast",searchId=jid,validationOnly=True)
                    entry.setdefault("inputReference",job["inputReference"])
                    save(project,jid,entry)
                child = row["jobId"]
                trained = store.job_entry(project,child)
                if trained.get("manifestDigest") and not entry.get("manifestDigest"):
                    entry.update(manifestDigest=trained["manifestDigest"],splitDigest=trained["splitDigest"])
                    save(project,jid,entry)
                progress = child_view(request,project,child,trained)
                if progress["state"] in TERMINAL:
                    row["progress"] = progress
                    if (
                        entry["last_state"] == "stopping"
                        or progress["state"] == "stopped"
                    ):
                        row["state"] = (
                            "cancelled"
                            if progress["state"] == "stopped"
                            else progress["state"]
                        )
                        finish(entry, "stopped")
                    elif progress["state"] == "failed":
                        row.update(state="failed", error=progress.get("error"))
                        finish(
                            entry,
                            "failed",
                            progress.get("error") or "후보 학습이 실패했습니다.",
                        )
                    else:
                        evaluate = True
                    if not evaluate:
                        save(project, jid, entry)
                        return
            if evaluate:
                # Validation may take minutes. Keep polling and cancellation responsive.
                metrics = options.compare(
                    request, project, [child], "val", entry["policy"]
                )["models"][0]
                with store.project_lock(project):
                    entry = store.job_entry(project, jid)
                    row = entry["candidates"][index]
                    row.update(state="done", validation=metrics, progress=progress)
                    index += 1
                    if entry["last_state"] == "stopping":
                        finish(entry, "stopped")
                    elif index == len(entry["candidates"]):
                        winner = min(entry["candidates"], key=rank)
                        entry["selectedModelId"] = winner["jobId"]
                        finish(entry, "done")
                    save(project, jid, entry)
                    if entry["last_state"] in TERMINAL:
                        return
            time.sleep(1)
    except Exception as exc:
        LOG.exception("Search %s failed", jid)
        with store.project_lock(project):
            entry = store.job_entry(project, jid)
            row = entry["candidates"][index]
            row.update(state="failed", error=str(exc))
            if row.get("jobId"):
                try:
                    stop_child(request, row["jobId"])
                except Exception:
                    LOG.exception("Could not deliver stop to %s", row["jobId"])
            finish(entry, "failed", str(exc))
            save(project, jid, entry)


def recover(app):
    """Never launch the next candidate on restart. Stop the exact child in its verified project."""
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
            recover_project(directory)
        except (OSError, sqlite3.Error, ValueError, KeyError):
            LOG.exception("Could not recover searches in %s", directory)


def recover_project(directory):
    from backend.api.routes_training import job_ledger
    from backend.engine.job_store import UnknownJob

    project = dict(project_dir=str(directory))
    with store.project_lock(project), photo_pages.connection(project) as db:
        jobs = photo_pages.records(db, "jobs", "WHERE active=1")
    for jid, entry in jobs.items():
        if entry["kind"] != "search":
            continue
        with store.project_lock(project):
            entry["interrupted"] = True
            finish(entry, "failed", "서버 재시작으로 탐색을 중단했습니다.")
            for row in entry["candidates"]:
                if row["state"] != "training":
                    continue
                child = row["jobId"]
                try:
                    native = job_ledger().record(child)
                except UnknownJob:
                    row.update(state="failed", error="학습 접수 전에 중단되었습니다.")
                    continue
                if (
                    native["kind"] != "training"
                    or not re.fullmatch(r"job_[0-9a-f]{32}", child)
                    or Path(native["output_dir"]).resolve()
                    != directory.resolve() / "models" / child
                ):
                    row.update(
                        state="failed",
                        error="프로젝트 학습 기록을 확인할 수 없습니다.",
                    )
                    continue
                if native["state"] in (
                    "completed",
                    "failed",
                    "cancelled",
                    "interrupted",
                    "aborted",
                ):
                    row["state"] = {
                        "completed": "failed",
                        "cancelled": "cancelled",
                        "aborted": "cancelled",
                    }.get(native["state"], "failed")
                    row["error"] = entry["error"]
                else:
                    entry["last_state"] = "stopping"
                    job_ledger().request_cancel(child, "local", entry["error"])
                    stop_child(None, child)
            save(project, jid, entry)
