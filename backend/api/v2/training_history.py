"""Training runs of a project and why a run failed (service-readiness B3).

A run is what a person started: one training job (quick or advanced settings) or one candidate search (the
automatic training behind the default button, or a manual search). Candidate trainings inside a search are part
of their search, not runs of their own. Times come from the job catalogue and the durable job ledger.

Worker errors are internal English text. They are reduced to a small fixed set of causes that the screens explain
in Korean with the next step; the original text is kept as ``detail`` (server paths removed) for administrators.
"""
from __future__ import annotations

import calendar
import logging
import re
import time

from fastapi import APIRouter, Request

from backend.assistant.catalogue import policy
from backend.engine.training_exit import ENGINE_OOM, explain_exit
from backend.engine.training_rounds import NO_DEFECT_PLACED, NOTHING_LEARNED
from . import store
from .model_kind import job_model_kind, project_model_kind
from .response_models import TrainingHistory, TrainingRun  # noqa: F401 (response shapes)

LOG = logging.getLogger(__name__)
router = APIRouter()

ACTIVE = ("queued", "running", "stopping")
TERMINAL = ("done", "failed", "stopped")


_MEMORY = re.compile(r"out of memory|MemoryError|cannot allocate memory|not enough memory|메모리가 부족", re.I)
_DISK = re.compile(r"No space left on device|disk is full|not enough space|ENOSPC|Errno 28|저장 공간", re.I)
_GPU = re.compile(r"\bcuda\b|\bgpu\b|nvidia|nvml|device-side|driver|장치를 쓸 수 없|GPU를 쓸 수", re.I)
_RESTART = re.compile(r"restart|재시작|다시 시작", re.I)
_EXITED = re.compile(r"exited|exit -?\d+|terminal receipt|SIGKILL|killed|강제 종료|프로세스가 .*끝났", re.I)
_PRETRAINED = re.compile(r"사전\s?학습|pretrained|weights?", re.I)
_MISSING = re.compile(r"missing|not found|없습니다|없어|없거나|SHA|해시", re.I)
_DATA = re.compile(r"데이터가 바뀌|해시가 다릅|원본이 없|photo_integrity", re.I)
_NOTHING_LEARNED = re.compile(rf"종료 코드 ({'|'.join(map(str, NOTHING_LEARNED))})\)")
_LEARNED_NOTHING = (*NOTHING_LEARNED.values(), *NO_DEFECT_PLACED.values())
_PATH = re.compile(r"(?:[A-Za-z]:\\|/)(?:[^\s'\"|:]+[/\\])+")


def failure_code(error: str | None, cause: str | None = None, code: str | None = None) -> str:
    text = explain_exit(error or "")
    if code == "photo_integrity" or _DATA.search(text):
        return "data_changed"
    if cause == "disk_full" or code == "disk_nearly_full" or _DISK.search(text):
        return "disk_full"
    if cause == "out_of_memory" or code in ("insufficient_gpu_memory",) or ENGINE_OOM.search(text) or _MEMORY.search(text):
        return "out_of_memory"
    if _GPU.search(text):
        return "gpu_unavailable"
    if _PRETRAINED.search(text) and _MISSING.search(text):
        return "pretrained_missing"
    if cause == "app_restarted" or _RESTART.search(text):
        return "server_restarted"
    if cause in ("killed", "worker_exited", "worker_state_unknown") or _EXITED.search(text):
        return "worker_stopped"
    from backend.engine.synthetic_defects import SYNTHESIS_FAILURES
    for reason, message in SYNTHESIS_FAILURES.items():
        if message in text:
            return reason
    if code and code.endswith("engine_unavailable"):
        return "setup_missing"
    return "unknown"


def redact(error: str | None) -> str | None:
    """The worker's own text without server folder names, shortened for the details fold."""
    if not error:
        return None
    return _PATH.sub("…/", str(error)).strip()[:1000] or None


def explain(error: str | None, cause: str | None = None, code: str | None = None) -> dict:
    # A training that learned nothing carries the product's own sentence, not the worker's text: the cause and what to do.
    if error and (ended := _NOTHING_LEARNED.search(error)):
        return {"code": "nothing_learned", "detail": NOTHING_LEARNED[int(ended[1])]}
    if error and (sentence := next((s for s in _LEARNED_NOTHING if s in error), None)):
        return {"code": "nothing_learned", "detail": sentence}
    if error:
        error = explain_exit(error)
    return {"code": failure_code(error, cause, code), "detail": redact(error)}


def _iso_seconds(value) -> str | None:
    if not value:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(float(value))) + f".{int(float(value) * 1000) % 1000:03d}Z"


def _seconds(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")) + int(iso[20:23] or 0) / 1000
    except (ValueError, IndexError):
        return None


def top_level(project: dict, state: dict) -> list[tuple[str, dict]]:
    """The runs a person started, newest first."""
    kind = project_model_kind(project)
    rows = []
    for jid, job in state["jobs"].items():
        if job.get("kind") == "training":
            if (job_model_kind(job) != kind or job.get("searchId") or job.get("validationOnly")
                    or job.get("ocr")):
                continue
        elif job.get("kind") != "search" or kind != "inspection":
            continue
        rows.append((jid, job))
    rows.sort(key=lambda item: (item[1].get("created_at") or 0, item[0]), reverse=True)
    return rows


def _training_row(jid: str, job: dict) -> dict:
    from . import routes
    state = job.get("last_state")
    if "started_ns" in job:
        started, finished = job["started_ns"] / 1e9, (job.get("finished_ns") or 0) / 1e9 or None
        finished_at = routes._iso(job.get("finished_ns"))
    elif job.get("preparing") and job.get("finished_ns"):
        # A cancelled or failed preparation has no engine attempt. Count from its receipt.
        started = None
        finished = job["finished_ns"] / 1e9
        finished_at = routes._iso(job["finished_ns"])
    else:
        times = routes._job_times(jid, state or "")
        started, finished_at = _seconds(times["startedAt"]), times["finishedAt"]
        finished = _seconds(finished_at)
    if state not in TERMINAL:
        finished_at, finished = None, None
    begin = started or job.get("created_at")
    # Preparation can finish before the engine stores the resolved options.
    advanced = job.get("advancedRequested") or "advanced" in (job.get("durationBasis") or {})
    kind = "advanced" if advanced else "quick"
    if not advanced and job.get("preparing") and "advancedRequested" not in job and not job.get("durationBasis"):
        # Older receipts from interrupted preparation do not identify the requested kind.
        kind = "unrecorded"
    return dict(
        id=jid, kind=kind, state=state, createdAt=_iso_seconds(job.get("created_at")),
        finishedAt=finished_at,
        durationSeconds=round(finished - begin, 1) if finished and begin and finished >= begin else None,
        createdBy=job.get("created_by"), modelId=jid if state == "done" and not job.get("deletedAt") else None,
        failure=explain(job.get("error"), job.get("failureCause"), job.get("code")) if state == "failed" else None)


def _search_row(jid: str, job: dict, jobs: dict) -> dict:
    from . import routes
    state = job.get("last_state")
    children = [jobs.get(c.get("jobId")) or {} for c in job.get("candidates", [])]
    finished = job.get("finished_at")
    if not finished and state in TERMINAL:
        ends = []
        for row in job.get("candidates", []):
            if row.get("jobId"):
                end = _seconds(routes._job_times(row["jobId"], "done")["finishedAt"])
                if end:
                    ends.append(end)
        finished = max(ends) if ends else None
    if state not in TERMINAL:
        finished = None
    failed = sum(1 for row in job.get("candidates", []) if row.get("state") == "failed")
    failure = None
    if state == "failed":
        child = next((c for c in children if c.get("last_state") == "failed"), {})
        failure = explain(job.get("error") or child.get("error"), child.get("failureCause"), child.get("code"))
    created = job.get("created_at")
    return dict(
        id=jid, kind="automatic" if job.get("automatic") else "search", state=state,
        createdAt=_iso_seconds(created), finishedAt=_iso_seconds(finished),
        durationSeconds=round(finished - created, 1) if finished and created and finished >= created else None,
        createdBy=job.get("created_by"), modelId=job.get("selectedModelId") if state == "done" else None,
        failure=failure, candidates=len(job.get("candidates", [])), failedCandidates=failed)


def row(jid: str, job: dict, jobs: dict) -> dict:
    search = job.get("kind") == "search"
    run = _search_row(jid, job, jobs) if search else _training_row(jid, job)
    # Retain the completed run, including the automatic choice, without
    # referring to a deleted checkpoint as a model available for new work.
    model_id = job.get("selectedModelId") if search else jid
    if run["state"] == "done" and model_id and jobs.get(model_id, {}).get("deletedAt"):
        run.update(modelId=None, deletedModelId=model_id)
    return run


def with_retry_settings(run, jobs, actions):
    """Expose only the submitted options, never engine configuration or arbitrary job fields."""
    if ("operate" not in actions or not run or run["kind"] != "advanced"
            or run["state"] not in ("failed", "stopped")):
        return run
    from pydantic import ValidationError
    from .training_settings import Advanced

    job = jobs.get(run["id"], {})
    requested = job.get("requestedSettings")
    if not isinstance(requested, dict):
        return run
    try:
        settings = Advanced.model_validate(requested).model_dump(exclude_none=True)
    except ValidationError:
        return run
    return dict(run, requestedSettings=settings)


def visible_run(run, actor):
    if (run and run.get("failure") and actor and not actor["administrator"]
            and run["failure"].get("code") != "nothing_learned"):
        return {**run, "failure": {**run["failure"], "detail": None}}
    return run


def visible_job(view, actor):
    """Remove worker messages from a response copy, including saved candidate progress."""
    if not actor or actor["administrator"] or view.get("kind") not in ("training", "search"):
        return view

    def redact_progress(value):
        if isinstance(value, list):
            return [redact_progress(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {key: redact_progress(item) for key, item in value.items() if key != "error"}
        return visible_run(result, actor)

    return redact_progress(view)


def runs(project: dict, state: dict, limit: int = 50, actor=None, *, before=None) -> list[dict]:
    ordered = top_level(project, state)
    start = 0
    if before is not None:
        from .errors import ApiV2Error
        # Use the same time and id order as the first page. A newer job may
        # have started since then, even with exactly the same recorded time.
        start = next((i + 1 for i, (jid, _) in enumerate(ordered) if jid == before), 0)
        if not start:
            raise ApiV2Error(404, "not_found", "이 프로젝트의 학습 기록에서 기준이 되는 학습을 찾지 못했습니다.")
    return [visible_run(row(jid, job, state["jobs"]), actor) for jid, job in ordered[start:start + limit]]


def latest(project: dict, state: dict) -> dict | None:
    first = next(iter(top_level(project, state)), None)
    return row(first[0], first[1], state["jobs"]) if first else None


def needs_refresh(project: dict, state: dict) -> bool:
    first = next(iter(top_level(project, state)), None)
    return bool(first and first[1].get("kind") == "training" and first[1].get("last_state") in ACTIVE)


def _history_state(project):
    from . import photo_pages
    with photo_pages.connection(project) as db:
        return {"jobs": photo_pages.records(db, "jobs", "WHERE json_extract(body,'$.kind') IN ('training','search')")}


def _scoped(request: Request, project: dict) -> Request:
    """The request with the scope that ProjectContextMiddleware gives to a request of this project.

    A collection path (the project list) names no project and has no scope. Without one the engine refuses to describe a
    waiting training, and answers for a training that ended without this process as if there were no record of it."""
    state = request.state
    if getattr(state, "project_context", None) is not None and getattr(state, "scoped_project", project)["id"] == project["id"]:
        return request
    context = request.app.state.context_registry.context(project, getattr(state, "account_user", None))
    return Request(dict(request.scope, path_params={"project_id": project["id"]},
                        state=dict(request.scope.get("state") or {}, scoped_project=project, project_context=context)))


def refresh_latest(request: Request, project: dict) -> dict | None:
    """Bring the newest run's recorded state up to date when it still looks active.

    A training job's catalogue state is otherwise written only when someone polls the job, so a worker that was
    killed while nobody watched would keep the project showing "training" (searches update themselves).
    Return the job snapshot only if a refresh could not have changed it."""
    from . import routes
    try:
        with store.project_lock(project):
            state = _history_state(project)
            if not needs_refresh(project, state):
                return state
            first = top_level(project, state)[0]
            routes._job_view(_scoped(request, project), project, first[0], store.job_entry(project, first[0]))
    except Exception:  # a project page must still load when the engine cannot be asked
        LOG.warning("Could not refresh the latest training of %s", project.get("id"), exc_info=True)


@router.get("/projects/{project_id}/trainings", openapi_extra=policy("read"))
def training_history(project_id: str, request: Request, limit: int = 50, before: str | None = None) -> TrainingHistory:
    """Every run a person started in this project, newest first: time, kind, result, duration and who."""
    from . import routes
    project = routes._project(request)
    state = refresh_latest(request, project)
    if state is None:
        with store.project_lock(project):
            state = _history_state(project)
    return {"items": runs(project, state, max(1, min(limit, 200)), getattr(request.state, "team_actor", None),
                          before=before)}
