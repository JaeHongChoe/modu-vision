"""/api/v2: the image-classification journey for the new web frontend, as one small project-scoped contract.

Every route under /api/v2/projects/{project_id} runs with that project already resolved by ProjectScopeMiddleware (see
scope.py): request.state.scoped_project, the project context and the storage contextvars all name the path's project,
so the old engine functions called here read and write that project only, never the process-global current project.
Ids of photos, jobs and models are looked up in the project's own v2 state; an id from another project is 404.

The handlers call the existing engine and route functions directly (import jobs, training start/status/stop,
evaluation, flow execution) instead of making HTTP calls to the old routes, which stay unchanged.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import re
import subprocess
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from backend.member_allowances import charge
from .paging import Limit, Offset, project_page
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.assistant.catalogue import policy
from backend.api.v2 import anomaly, detection, durations, import_files, moves, photo_pages, receiving, segmentation, store, training_options, search_jobs
from backend.api.v2.errors import ApiV2Error, from_http, not_available, not_found
from . import response_models as output
from .original_input import require_original, require_original_bytes
from .model_kind import active_model, job_model_kind, project_model_kind, require_model_kind
from .ocr_family import OCRModelResults
from .enhancement_options import RestorationTraining

router = APIRouter(prefix="/api/v2", tags=["API v2"])

router.include_router(training_options.router)
router.include_router(segmentation.router)

Task = output.ProjectTask
MAX_FILES = 5000
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_UPLOAD_BYTES = 256 * 1024 * 1024
TRAINING_ACTIVE = ("queued", "running", "stopping")
IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
IDEMPOTENCY_KEPT = 500


# ---------------------------------------------------------------- request bodies (validated by hand, so the generated
# renderer types stay unchanged: these models are not FastAPI signature parameters)


class CreateProjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    task: Task = "classification"
    directionEnabled: bool = False
    variant: Optional[str] = Field(default=None, max_length=50)
    normalLabel: Optional[str] = Field(default=None, max_length=store.MAX_LABEL + 20)
    missRateTarget: Optional[float] = Field(default=None, ge=.001, le=.50)
    targetReviewShare: Optional[float] = Field(default=None, ge=0., le=1.)
    reviewThreshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class ProjectPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    directionEnabled: bool = False
    variant: Optional[str] = Field(default=None, max_length=50)
    normalLabel: Optional[str] = Field(default=None, max_length=store.MAX_LABEL + 20)
    missRateTarget: Optional[float] = Field(default=None, ge=.001, le=.50)
    targetReviewShare: Optional[float] = Field(default=None, ge=0., le=1.)
    reviewThreshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class LabelBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str


class DeletePhotosBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: List[str] = Field(min_length=1, max_length=5000)


class MovePhotosBody(DeletePhotosBody):
    label: Optional[str] = Field(max_length=store.MAX_LABEL + 20)


class PhotoPatchBody(BaseModel):
    groupKey: Optional[str] = Field(default=None,max_length=128)
    model_config = ConfigDict(extra="forbid")
    label: Optional[str] = Field(default=None, max_length=store.MAX_LABEL + 20)


class TrainingBody(BaseModel):
    advanced: training_options.Advanced | None = None
    restoration: "RestorationTraining | None" = None
    model_config = ConfigDict(extra="forbid")
    speed: Literal["fast", "precise"] = "fast"


async def _body(request: Request, model):
    raw = await request.body()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        raise ApiV2Error(422, "invalid_request", "본문이 올바른 JSON이 아닙니다.") from None
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first.get("loc", ()))
        raise ApiV2Error(422, "invalid_request", f"{where}: {first.get('msg')}") from None


def _engine(call, *args, code: Optional[str] = None, **kwargs):
    """Call an old route/engine function; its HTTPException becomes the v2 error shape with the same status."""
    try:
        return call(*args, **kwargs)
    except HTTPException as exc:
        raise from_http(exc, code) from None


# ---------------------------------------------------------------- project helpers

def _project(request: Request) -> dict:
    """The path's project, already resolved and bound to this request by ProjectContextMiddleware; projects of the
    old desktop app (without v2 state) are not addressable here."""
    project = getattr(request.state, "scoped_project", None)
    if (project is None or project.get("id") != request.path_params.get("project_id")
            or not store.is_v2_project(Path(project["project_dir"]))):
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    import_files.recover(project)
    moves.recover(project)
    from . import original_transfer
    original_transfer.start(project)
    return project


def _classification(project: dict) -> None:
    if project.get("task") != "classification":
        raise not_available({"detection": "검출", "segmentation": "분할"}.get(project.get("task"), str(project.get("task"))))


def _server_device(request: Request) -> str:
    """The device the server was started for (--device, default auto); the client never chooses it."""
    from backend.engine.device import get_device
    preference = getattr(request.app.state, "device_preference", None) or "auto"
    return str(get_device(preference))


def _input_changes(project, state):
    model = active_model(project, state) or _latest_model(state, kind=project_model_kind(project))
    return model_manifests.changes(project, state, model)


def _project_view(project: dict, state: dict, actor=None) -> dict:
    from .access import effective_access
    from .sample_project import sample_owner
    photos = state["photos"]
    labels = store.all_labels(state)
    trainings = [(jid, job) for jid, job in state["jobs"].items() if job["kind"] == "training"
                 and job_model_kind(job) == project_model_kind(project)]
    trainings.sort(key=lambda item: item[1]["created_at"])
    latest = trainings[-1] if trainings else None
    latest_search = None
    if latest:
        latest_search = latest[1].get("searchId")
        if latest[1].get("validationOnly") and not latest_search:
            latest_search = next((jid for jid, entry in state["jobs"].items()
                                  if entry["kind"] == "search" and
                                  any(c.get("jobId") == latest[0] for c in entry["candidates"])), None)
    latest_model = _latest_model(state, kind=project_model_kind(project))
    resume = "results" if latest_model else "train" if latest else "photos" if photos else "photos"
    cover = next(iter(sorted(photos.items(), key=lambda item: item[1]["added_at"])), None)
    roles = _roles(project, state)
    return {"supportsEvaluationPolling": True, "access": effective_access(state, actor), "id": project["id"], "name": project["name"], "task": project["task"], "directionEnabled": state.get("directionEnabled", False), "variant": state.get("variant"),
            "sample": bool(sample_owner(project)),
            "createdBy": state.get("created_by"), "createdAt": project.get("created_at"), "resume": resume, "photoCount": len(photos), "labels": labels,
            "latestJob": ({"id": latest[0], "kind": "training", "createdBy": latest[1].get("created_by"), "state": latest[1].get("last_state"), "searchId": latest_search, "validationOnly": bool(latest[1].get("validationOnly"))} if latest else None),
            "latestSearchId": max(((j["created_at"], jid) for jid, j in state["jobs"].items() if j["kind"] == "search"), default=(None, None))[1],
            "latestPrelabelJobId": max(((j["created_at"], jid) for jid, j in state["jobs"].items()
                                        if j["kind"] == "prelabel"), default=(None, None))[1],
            "activeModelId": active_model(project, state),
            "latestModelId": latest_model,
            "coverUrl": _thumbnail_url(project, cover[0]) if cover else None,
            **roles}


def _latest_model(state, *, kind="inspection"):
    searches = [job for job in state["jobs"].values() if job["kind"] == "search"]
    candidates = {c.get("jobId") for search in searches for c in search["candidates"]}
    selected = {search.get("selectedModelId") for search in searches}
    eligible = ((job["created_at"], jid) for jid, job in state["jobs"].items()
                if job["kind"] == "training" and job.get("last_state") == "done" and not job.get("deletedAt")
                and job_model_kind(job) == kind
                and (jid in selected or not (jid in candidates or job.get("searchId") or job.get("validationOnly"))))
    return max(eligible, default=(None, None))[1]


def _roles(project: dict, state: dict) -> dict:
    """Project-level controls describe the latest completed classification model."""
    roles = {"normalLabel": store.normal_label(state), "reviewThreshold": store.review_threshold(state)}
    if project["task"] in ("classification", "anomaly"):
        roles["missRateTarget"] = state.get("missRateTarget", .05)
        roles["targetReviewShare"] = state.get("targetReviewShare", .10)
    if project["task"] == "anomaly":
        model_id = _latest_model(state)
        roles["reviewThreshold"] = state.get("review_threshold")
        if model_id:
            facts = _anomaly_data(project,model_id)[2]
            roles.update(reviewThreshold=facts["threshold"],validationPolicy=facts)
    if project["task"] == "classification":
        model_id = _latest_model(state)
        if model_id:
            from backend.engine.getitune_runtime import classifier
            model = classifier(model_id, Path(project["models_dir"]))
            policy = _field_policy(project, model_id, model, state)
            if policy:
                roles.update(reviewThreshold=policy["effectiveThreshold"], validationPolicy=policy)
    if project["task"] in ("detection", "segmentation"):
        model_id = _latest_model(state)
        if model_id:
            from .localization_gate import current
            gate = current(project, model_id, state)
            roles["validationPolicy"] = dict(gate, modelId=model_id)
    return roles


def _thumbnail_url(project: dict, photo_id: str) -> str:
    return f"/api/v2/projects/{project['id']}/photos/{photo_id}/thumbnail"


# ---------------------------------------------------------------- projects

@router.get("/projects", responses=output.json_response(output.ProjectListResponse), openapi_extra=policy('read'))
def list_projects(request: Request, limit: Limit = 100, offset: Offset = 0):
    from .access import role
    rows = []
    actor = getattr(request.state, "team_actor", None)
    for project in project_page(request, offset, limit):
        state = store.read_state(project)
        if role(state, actor):
            rows.append(_project_view(project, state, actor))
    return {"items": rows}


@router.post("/projects", status_code=201, responses=output.json_response(output.ProjectResponse, 201), openapi_extra=policy('write', CreateProjectBody))
async def create_project(request: Request):
    body = await _body(request, CreateProjectBody)
    name = body.name.strip()
    if not name:
        raise ApiV2Error(422, "invalid_request", "프로젝트 이름을 입력하십시오.")
    normal = store.clean_label(body.normalLabel) if body.normalLabel else None  # validated before anything exists
    project = await run_in_threadpool(_create_project, request, name, body.task)
    with store.transaction(project) as state:
        state["directionEnabled"] = body.directionEnabled
        state["created_by"] = getattr(request.state, "team_actor", {}).get("username", "process-token")
        state["variant"] = body.variant
        if body.task == "anomaly":
            state["labels"] = ["good","defect"]
        # At creation no label exists yet: the role applies when a label of that name (any case) arrives.
        store.set_normal_label(state, normal)
        state["review_threshold"] = body.reviewThreshold
        if body.missRateTarget is not None:
            state["missRateTarget"] = body.missRateTarget
        if body.targetReviewShare is not None:
            state["targetReviewShare"] = body.targetReviewShare
    return _project_view(project, store.read_state(project), getattr(request.state, "team_actor", None))


def _create_project(request: Request, name: str, task: str, *, staging_root: Path | None = None) -> dict:
    """Like /api/project/create, but never activates the project as the process-global current project."""
    from backend.api.routes_project import ProjectConfigResponse, _write_json
    from backend.engine.project_labelsets import load_labelsets
    root = staging_root or Path(request.app.state.project_dir).resolve()
    project_id = uuid.uuid4().hex[:8]
    slug = re.sub(r"[^\w-]+", "_", name.lower(), flags=re.UNICODE).strip("_")[:40]
    path = root / (f"{slug}-{project_id}" if slug else f"project-{project_id}")
    path.mkdir(parents=False, exist_ok=False)
    for folder in ("dataset", "models", "reports", "annotations"):
        (path / folder).mkdir()
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    project = ProjectConfigResponse(
        id=project_id, name=name, task=task, project_dir=str(path), dataset_dir=str(path / "dataset"),
        models_dir=str(path / "models"), reports_dir=str(path / "reports"), annotations_dir=str(path / "annotations"),
        created_at=now, updated_at=now).model_dump()
    load_labelsets(path)
    _write_json(path / "project.json", project)
    store.init_project(project)
    if staging_root is None:
        request.app.state.context_registry.register_project(project)
    return project


@router.get("/projects/{project_id}", responses=output.json_response(output.ProjectResponse), openapi_extra=policy('read'))
def get_project(project_id: str, request: Request, response: Response):
    project = _project(request)
    _finalize_imports(request, project)
    with store.project_lock(project):
        state = store.read_state(project)
        view = _project_view(_project(request), state, getattr(request.state, "team_actor", None))
        view["inputChanges"] = model_manifests.changes(project, state, view["activeModelId"] or view["latestModelId"])
        response.headers["etag"] = _policy_revision(state)
        if request.headers.get("x-mv-approval-preview") == "1":
            response.headers["etag"] = _approval_revision(state)
            view["modelCount"] = sum(job.get("kind") == "training" and job.get("last_state") == "done"
                                     and job_model_kind(job) == project_model_kind(project)
                                     for job in state["jobs"].values())
        return view


def _approval_revision(state):
    return '"' + hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest() + '"'


def _policy_revision(state):
    settings = {key: state.get(key) for key in ("normal_label", "normal_aliases", "review_threshold",
                                                  "targetReviewShare", "missRateTarget", "autoOkOverride", "activeModelId")}
    settings["completedModels"] = sorted(jid for jid, job in state["jobs"].items()
                                         if job["kind"] == "training" and job.get("last_state") == "done")
    return _approval_revision(settings)


def _check_approval_revision(request, state):
    expected = request.headers.get("if-match")
    if expected and expected != _approval_revision(state):
        raise ApiV2Error(412, "revision_changed", "확인 후 프로젝트가 변경되었습니다. 다시 확인하십시오.")


@router.patch("/projects/{project_id}", responses=output.json_response(output.ProjectResponse), openapi_extra=policy('write', ProjectPatchBody))
async def patch_project(project_id: str, request: Request):
    """``{"name"?, "variant"?}``. ``variant`` is free text the server keeps and returns unchanged (the frontend's
    좋음/나쁨 versus 종류); ``null`` clears it."""
    project = _project(request)
    body = await _body(request, ProjectPatchBody)
    return await run_in_threadpool(_patch_project, request, project, body)


def _patch_project(request: Request, project: dict, body: "ProjectPatchBody") -> dict:
    from backend.api import routes_project as projects
    fields = body.model_fields_set
    with store.project_lock(project):
        from .access import PATCH_MANAGED_FIELDS, audit, role
        if fields & PATCH_MANAGED_FIELDS:
            if role(store.read_state(project), getattr(request.state, "team_actor", None)) not in ("manager", "admin"):
                raise ApiV2Error(403, "forbidden", "담당자만 검사 목표를 변경할 수 있습니다.")
        if fields & {"normalLabel", "reviewThreshold", "targetReviewShare", "missRateTarget"}:
            expected = request.headers.get("if-match")
            if expected and expected != _policy_revision(store.read_state(project)):
                raise ApiV2Error(409, "policy_changed", "프로젝트 설정이 변경되었습니다. 다시 확인하십시오.")
        if "name" in fields and body.name is not None:
            name = body.name.strip()
            if not name:
                raise ApiV2Error(422, "invalid_request", "프로젝트 이름을 입력하십시오.")
            with projects._project_context_mutation(project) as fresh:
                fresh["name"] = name
                fresh["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                validated = projects.ProjectConfigResponse.model_validate(fresh).model_dump()
                projects._write_json(Path(validated["project_dir"]) / "project.json", validated)
            project.update(validated)
            request.state.scoped_project = project
        if fields & {"variant", "normalLabel", "reviewThreshold", "directionEnabled", "targetReviewShare", "missRateTarget"}:
            with store.transaction(project) as state:
                if "directionEnabled" in fields:
                    state["directionEnabled"] = body.directionEnabled
                if "variant" in fields:
                    state["variant"] = body.variant
                if "normalLabel" in fields:
                    if body.normalLabel is None:
                        store.set_normal_label(state, None)
                    else:
                        # Later the role names an existing label (any case), so a typo is refused, not stored.
                        found = store.find_label(state, store.clean_label(body.normalLabel))
                        if found is None:
                            raise not_found("이름표")
                        store.set_normal_label(state, found)
                for field, default in (("missRateTarget", .05), ("targetReviewShare", .10)):
                    if field in fields:
                        previous = state.get(field, default)
                        value = getattr(body, field)
                        value = default if value is None else value
                        if previous != value:
                            audit(state, request, "policy_target_changed", field=field, previous=previous, value=value)
                if "missRateTarget" in fields:
                    state["missRateTarget"] = body.missRateTarget or .05
                    state.pop("autoOkOverride", None)
                if "targetReviewShare" in fields:
                    state["targetReviewShare"] = .10 if body.targetReviewShare is None else body.targetReviewShare
                if "reviewThreshold" in fields:
                    if project["task"] == "anomaly" and state.get("review_threshold") != body.reviewThreshold:
                        state.pop("autoOkOverride",None)
                    state["review_threshold"] = body.reviewThreshold  # null returns to the default
    state = store.read_state(project)
    view = _project_view(project, state, getattr(request.state, "team_actor", None))
    if project["task"] == "detection" and view["latestModelId"] and "reviewThreshold" in fields:
        from backend.api.v2.verdict import detection_validation_policy
        root = Path(project["models_dir"])/view["latestModelId"]
        if (root/"patch.onnx").is_file():
            view["validationPolicy"] = {"suspendOK":True,"threshold":json.loads((root/"model_meta.json").read_text(encoding="utf-8"))["threshold"]}
            return view
        evaluation = _evaluate(request, project, view["latestModelId"])
        from .localization_gate import policy
        gate = policy(project, view["latestModelId"], state, evaluation["perClass"])
        view["validationPolicy"] = detection_validation_policy(evaluation["validationScores"], state.get("review_threshold"), suspend=gate["reviewAllNormal"])
    return view


@router.delete("/projects/{project_id}", responses=output.json_response(output.ProjectDeleted), openapi_extra=policy('destructive', role="admin"))
def delete_project(project_id: str, request: Request):
    """Deletes the project permanently: its whole folder (project.json, photos, unlabeled photos, trained models,
    evaluations, saved split, v2 state). Refused while a training job or an import runs (409), and while the old
    desktop renderer has this project open as its current project (409 project_open). Nothing is recoverable from
    the facade: there is no trash. Records outside the folder stay as metadata only (see docs/rebuild/api-v2.md)."""
    import shutil
    from backend.api.v2.inspection import protect_deletion
    from backend.api import routes_project as projects
    project = _project(request)
    root = Path(request.app.state.project_dir).resolve()
    folder = Path(project["project_dir"]).resolve()
    if folder.parent != root or folder.is_symlink():
        raise ApiV2Error(409, "project_outside_root", "서버 프로젝트 폴더 밖에 있는 프로젝트는 여기서 지울 수 없습니다.")
    with store.project_lock(project):
        protect_deletion(project)
        if model_manifests.pinned(project):
            raise ApiV2Error(409,"project_busy","자료를 읽는 작업이 진행 중입니다.")
        _refuse_while_busy(request, project, "프로젝트를 지울")
        with projects._ACTIVATION_LOCK:
            current = getattr(request.app.state, "current_project", None)
            if current is not None and current.get("id") == project["id"]:
                raise ApiV2Error(409, "project_open", "기존 데스크톱 화면에서 열려 있는 프로젝트라 지울 수 없습니다.")
        state = store.read_state(project)
        _check_approval_revision(request, state)
        removed = {"photos": len(state["photos"]),
                   "models": sum(1 for job in state["jobs"].values() if job["kind"] == "training" and job.get("last_state") == "done"),
                   "trainingRuns": sum(1 for job in state["jobs"].values() if job["kind"] == "training"),
                   "imports": sum(1 for job in state["jobs"].values() if job["kind"] == "import"),
                   "bytes": sum(f.stat().st_size for f in folder.rglob("*") if f.is_file() and not f.is_symlink())}
        # First an atomic rename to a hidden name, so a half-removed folder is never listed or opened as a project.
        tombstone = root / f".deleted-{project['id']}-{uuid.uuid4().hex[:8]}"
        os.replace(folder, tombstone)
        shutil.rmtree(tombstone, ignore_errors=True)
        leftover = tombstone.exists()
    return {"deleted": project["id"], "name": project["name"], "removed": removed, "recoverable": False,
            "complete": not leftover,
            "kept": ["job_ledger", "import_index", "local_training_journals", "project_location_registry"]}


# ---------------------------------------------------------------- imports

def _active_jobs(request: Request, project: dict, *, exclude=None) -> Dict[str, str]:
    """{job id: v2 state} of this project's unfinished jobs."""
    active = {}
    with photo_pages.connection(project) as db:
        jobs = photo_pages.records(db,"jobs","WHERE active=1")
    for job_id, entry in jobs.items():
        if job_id == exclude or entry.get("last_state") in ("done", "failed", "stopped"):
            continue
        view = _job_view(request, project, job_id, entry)
        if view["state"] in TRAINING_ACTIVE:
            active[job_id] = view["state"]
    return active


def _refuse_while_busy(request: Request, project: dict, action: str, *, allow_uploads=False, exclude=None, photo_edit=False) -> None:
    if not allow_uploads and receiving.active(project):
        raise ApiV2Error(409,"import_running",f"사진 가져오기가 진행 중이라 {action}할 수 없습니다.")
    active = _active_jobs(request, project, exclude=exclude)
    if photo_edit:
        active = {jid: status for jid, status in active.items()
                  if not (store.job_entry(project, jid).get("manifestDigest") or store.job_entry(project,jid).get("inputReference"))}
    if active:
        kinds = {store.job_entry(project, jid)["kind"] for jid in active}
        if "prelabel" in kinds:
            raise ApiV2Error(409, "prelabel_running", "사전 박스 작업이 끝난 뒤 다시 시도하십시오.")
        what = "학습" if kinds & {"training", "search"} else "사진 가져오기"
        raise ApiV2Error(409, "training_running" if kinds & {"training", "search"} else "import_running",
                         f"{what}이 진행 중이라 {action}할 수 없습니다. 끝나거나 중지된 뒤 다시 시도하십시오.")


@router.post("/projects/{project_id}/imports/reserve", status_code=201, responses=output.json_response(output.JobResponse, 201), openapi_extra=policy("write"))
def reserve_import(project_id: str, request: Request):
    return receiving.reserve(_project(request))


@router.post("/projects/{project_id}/imports", status_code=202, responses=output.json_response(output.JobResponse, 202), openapi_extra=policy('upload', upload='files'))
async def import_photos(project_id: str, request: Request, jobId: Optional[str] = None):
    """Multipart: repeated ``files`` with repeated ``relativePaths`` in the same order (browser folder drop), and an
    optional ``label`` that puts every file under that label. Top-level folder names become labels.

    An ``Idempotency-Key`` header (1-128 of A-Z a-z 0-9 . _ : -) makes a resend safe: the same key with the same
    files, paths and label answers the first request's job again (``idempotentReplay: true``) without adding
    photos; the same key with different content is 409 ``idempotency_conflict``."""
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    key = request.headers.get("idempotency-key")
    if key is not None and not IDEMPOTENCY_KEY.fullmatch(key):
        raise ApiV2Error(422, "invalid_request", "Idempotency-Key는 영문자, 숫자, . _ : - 로 1~128자여야 합니다.")
    jid = jobId or receiving.reserve(project)["id"]
    receiving.advance(project, jid, "receiving", "waiting")
    try:
        result = await _receive_files(request, project, key, jid)
    except BaseException:
        receiving.finish(project, jid, False)
        raise
    receiving.finish(project, jid, True)
    return result


async def _receive_files(request, project, key, jid, *, handler=None):
    from starlette.formparsers import MultiPartException

    received_bytes = 0
    try:
        async def receive():
            nonlocal received_bytes
            reading = asyncio.create_task(request.receive())
            cancelled = asyncio.create_task(receiving.signal(project,jid).wait())
            try:
                await asyncio.wait((reading,cancelled),return_when=asyncio.FIRST_COMPLETED)
                if cancelled.done():
                    # Starlette closes partially spooled files on a multipart error.
                    raise MultiPartException("cancelled")
                message = reading.result()
                received_bytes += len(message.get("body", b""))
                if received_bytes > MAX_UPLOAD_BYTES:
                    raise MultiPartException("upload too large")
                return message
            finally:
                for task in (reading,cancelled):
                    task.cancel()
                await asyncio.gather(reading,cancelled,return_exceptions=True)
        incoming = Request(request.scope,receive)
        form = await incoming.form(max_files=MAX_FILES, max_fields=MAX_FILES + 10)
    except Exception as exc:  # multipart parsing limits or a malformed body
        if receiving.signal(project,jid).is_set():
            raise ApiV2Error(409, "import_cancelled", "사진 가져오기가 중지되었습니다.") from None
        if received_bytes > MAX_UPLOAD_BYTES:
            raise ApiV2Error(413, "too_large", "가져오기 묶음이 너무 큽니다.") from None
        raise ApiV2Error(422, "invalid_request", f"사진을 읽지 못했습니다: {exc}") from None
    try:
        charge(request, (v for _, v in form.multi_items()))
        files = [item for item in form.getlist("files") if hasattr(item, "read")]
        paths = [str(item) for item in form.getlist("relativePaths")]
        label = form.get("label")
        if not files:
            raise ApiV2Error(422, "no_files", "보낼 사진이 없습니다. files 필드에 사진을 넣으십시오.")
        if paths and len(paths) != len(files):
            raise ApiV2Error(422, "invalid_request", "relativePaths는 files와 같은 개수·순서여야 합니다.")
        entries = []
        for index, upload in enumerate(files):
            relative = store.safe_relative_path(paths[index] if paths else (upload.filename or ""))
            entries.append((relative, upload))
        receiving.advance(project, jid, "queued", "receiving")
        if handler is not None:
            return await run_in_threadpool(handler, entries)
        return await run_in_threadpool(_import, request, project, entries,
                                       None if label in (None, "") else str(label), key, jid)
    finally:
        await form.close()


def _importable_name(name: str) -> bool:
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
    return not name.startswith(".") and os.path.splitext(name)[1].lower() in SUPPORTED_IMAGE_EXTENSIONS


def _plan(entries, forced_label: Optional[str]):
    """(label or None, file name, upload) per file. A shared single top folder over label folders is dropped, so
    dropping 'dataset/' that holds 'OK/' and 'NG/' gives the labels OK and NG."""
    parts = [entry[0].parts for entry in entries]
    # Decide on the image files only: a stray .DS_Store or memo beside the label folders must not keep the wrapper.
    images = [p for p in parts if _importable_name(p[-1])]
    if images and all(len(p) >= 3 for p in images) and len({p[0] for p in images}) == 1:
        wrapper = images[0][0]
        parts = [p[1:] if len(p) >= 2 and p[0] == wrapper else p for p in parts]
    planned = []
    for (relative, upload), part in zip(entries, parts):
        name = part[-1]
        if forced_label is not None:
            label = forced_label
        else:
            label = part[0] if len(part) >= 2 else None
        planned.append((label, name, upload))
    return planned


def _request_fingerprint(entries, forced_label: Optional[str], hashes) -> str:
    """What the request asks for: every relative path with its content hash, and the label field."""
    digest = hashlib.sha256(json.dumps(forced_label).encode())
    for relative, upload in entries:
        upload.file.seek(0)
        content = hashlib.sha256()
        for block in iter(lambda: upload.file.read(1 << 20), b""):
            content.update(block)
        upload.file.seek(0)
        hashes[id(upload)] = content.hexdigest()
        digest.update(f"\0{relative.as_posix()}\0{hashes[id(upload)]}".encode())
    return digest.hexdigest()


def _import(request: Request, project: dict, entries, forced_label: Optional[str], key: Optional[str], jid: str,
            *, exchange=None) -> dict:
    from PIL import Image, UnidentifiedImageError
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
    if forced_label is not None:
        forced_label = store.clean_label(forced_label)
    hashes = {}
    fingerprint = _request_fingerprint(entries, forced_label, hashes) if key is not None else None
    with store.project_lock(project), photo_pages.connection(project) as db:
        receiving.advance(project,jid,"indexing","queued")
        state, counts = photo_pages.metadata(db)
        state.update(photos={}, jobs={})
        if key is not None:
            seen = state.get("import_keys", {}).get(key)
            if seen is not None:
                if seen["fingerprint"] != fingerprint:
                    raise ApiV2Error(409, "idempotency_conflict",
                                     "이 Idempotency-Key는 다른 사진 묶음에 이미 쓰였습니다. 새 키로 보내십시오.")
                view = _job_view(request, project, seen["job_id"], store.job_entry(project, seen["job_id"]))
                return {**view, "idempotentReplay": True}
        _finalize_imports(request, project)
        _refuse_while_busy(request, project, "사진을 더할", allow_uploads=True, photo_edit=True)
        exchanged, expected_hashes = exchange if exchange is not None else ({}, {})
        planned = _plan(entries, forced_label) if exchange is None else [
            (exchanged[path].get("label"), path.name, upload) for path, upload in entries
        ]
        from backend.api.v2 import labelme
        annotations, sidecars = (labelme.annotations(entries, MAX_FILE_BYTES)
                                 if exchange is None and project["task"] in ("anomaly","detection","segmentation") else ({}, set()))
        started = time.time_ns()
        added, skipped = [], []
        batch_files = import_files.BatchFiles(project,jid)
        labels_seen = {label.casefold(): label for label in [*state.get("labels",[]), *counts.get("labels",{})]}
        existing_labels = set(labels_seen)
        folder_names = {}
        try:
            for (relative, _), (label, name, upload) in zip(entries, planned):
                receiving.advance(project, jid, "indexing", "indexing")
                if relative in sidecars:
                    continue
                if project["task"] in ("detection","segmentation","text_reading","image_enhancement"):
                    label = None
                if project["task"] == "anomaly":
                    roles = {"ok": "good", "good": "good", "ng": "defect", "defect": "defect"}
                    label = roles.get((label or "").casefold())
                    if relative in annotations and annotations[relative]["boxes"]:
                        label = "defect"
                if name.startswith("."):
                    skipped.append({"name": name, "reason": "hidden"})
                    continue
                if os.path.splitext(name)[1].lower() not in SUPPORTED_IMAGE_EXTENSIONS:
                    skipped.append({"name": name, "reason": "not_image"})
                    continue
                if label is not None:
                    label = store.clean_label(label)
                    if label.casefold() not in labels_seen:
                        store.label_taken(state, label)  # a new label that reuses an old name of the normal label
                    label = labels_seen.setdefault(label.casefold(), label)
                folder = store.photos_dir(project) / store.class_folder(label) if label else store.unlabeled_dir(project)
                if project["task"] in ("detection","segmentation"):
                    folder = store.photos_dir(project)
                upload.file.seek(0, io.SEEK_END)
                size = upload.file.tell()
                upload.file.seek(0)
                if size > MAX_FILE_BYTES:
                    if exchange is not None:
                        raise ApiV2Error(409, "preview_changed", "가져올 사진이 바뀌었습니다.")
                    skipped.append({"name": name, "reason": "too_large"})
                    continue
                data = upload.file.read(MAX_FILE_BYTES + 1)
                digest = hashes.get(id(upload)) or hashlib.sha256(data).hexdigest()
                if digest in state.get("fieldHoldout",{}):
                    raise ApiV2Error(409,"reserved_holdout","고정 평가 사진은 학습에 사용할 수 없습니다.")
                if exchange is not None and digest != expected_hashes[relative]:
                    raise ApiV2Error(409, "preview_changed", "가져올 사진이 바뀌었습니다.")
                try:
                    with Image.open(io.BytesIO(data)) as opened:
                        require_original(opened)
                        width, height = opened.size
                        if opened.getexif().get(274) in (5, 6, 7, 8):
                            width, height = height, width
                    with Image.open(io.BytesIO(data)) as opened:
                        opened.verify()
                    with Image.open(io.BytesIO(data)) as opened:
                        opened.load()
                except ApiV2Error as exc:
                    if exchange is not None:
                        raise
                    skipped.append({"name": name, "reason": exc.code})
                    continue
                except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    skipped.append({"name": name, "reason": "unreadable"})
                    continue
                if folder not in folder_names:
                    if folder.is_symlink() or folder.parent.is_symlink():
                        raise ApiV2Error(409,"photo_integrity","사진 폴더의 심볼릭 링크를 제거한 뒤 다시 시도하십시오.")
                    folder_names[folder] = set()
                taken = folder_names[folder]
                file_name = photo_pages.upload_name(db,folder,label,name,taken)
                batch_files.add(folder/file_name,data)
                batch_files.original(digest, data)
                photo_id = store.new_photo_id()
                state["photos"][photo_id] = {"name": name, "label": label, "file": file_name, "split": None,
                                             "width": width, "height": height, "sha256": digest, "added_at": time.time()}
                if label:
                    state["photos"][photo_id]["storageFolder"] = folder.name
                if project["task"] in ("detection","segmentation"):
                    state["photos"][photo_id].update(width=width, height=height, reviewed=False, boxes=[], revision=0)
                    if relative in annotations:
                        annotation = annotations[relative]
                        for box in annotation["boxes"]:
                            box["cls"] = store.canonical_label(state, box["cls"])
                            if box["cls"] not in state.setdefault("labels", []):
                                state["labels"].append(box["cls"])
                        if project["task"] == "segmentation":
                            segmentation.imported(state["photos"][photo_id], annotation, state.get("labels", []))
                        else:
                            state["photos"][photo_id].update(annotation)
                        state["photos"][photo_id]["labelSource"] = "labelme"
                if project["task"] == "anomaly" and relative in annotations:
                    state["photos"][photo_id]["labelmeShapes"] = annotations[relative]["labelmeShapes"]
                if exchange is not None:
                    state["photos"][photo_id].update(exchanged[relative])
                    for cls in [*(b["cls"] for b in exchanged[relative].get("boxes", [])),
                                *exchanged[relative].get("maskClasses", [])]:
                        if cls not in state.setdefault("labels", []):
                            state["labels"].append(cls)
                added.append(photo_id)
            if not added:
                if any(row["reason"] == "derived_image" for row in skipped):
                    raise ApiV2Error(422, "derived_image", "화질 개선 파생 사진은 원본 사진으로 가져올 수 없습니다.")
                if any(row["reason"] == "synthetic" for row in skipped):
                    raise ApiV2Error(422,"synthetic_only","합성 사진은 실제 사진으로 가져올 수 없습니다.")
                raise ApiV2Error(422, "no_images", "가져올 수 있는 사진이 없습니다. PNG·JPG 같은 이미지 파일을 보내십시오.")
            imported_classes = {*state.get("labels", []), *(p["label"] for p in state["photos"].values() if p["label"])}
            if project["task"] != "anomaly" and any(label.casefold() not in existing_labels for label in imported_classes):
                _refuse_while_busy(request, project, "이름표를 추가", allow_uploads=True)
            receiving.advance(project, jid, "committing", "indexing")
            job_id = jid
            _link_source(request, project)
            store.add_job(state, jid, "import", added=len(added), skipped=skipped, kept=added,
                          finalized=True, last_state="done", started_ns=started, finished_ns=time.time_ns())
            if key is not None:
                keys = state.setdefault("import_keys", {})
                keys[key] = {"job_id": job_id, "fingerprint": fingerprint, "at": time.time()}
                for old in sorted(keys, key=lambda k: keys[k]["at"])[:-IDEMPOTENCY_KEPT]:
                    del keys[old]  # the newest keys are kept; a resend comes soon after its request
            batch_files.publish()
            photo_pages.append(db,project,state,counts)
            db.commit()
        except BaseException:
            batch_files.rollback()
            raise
        finally:
            batch_files.close()
        changes = (_input_changes(project, store.read_state(project))
                   if state.get("activeModelId") or db.execute("SELECT 1 FROM jobs WHERE active=1 LIMIT 1").fetchone()
                   else [])
    return {**_job_view(request, project, job_id, store.job_entry(project, job_id)),
            "idempotentReplay": False, "inputChanges": changes}


def _finalize_imports(request: Request, project: dict) -> None:
    """A completed import's revision is accepted and the photo folder linked as the project's source. Runs lazily in
    the next request of this project, so it always runs with this project's request scope."""
    from backend.api.routes_dataset_imports import _jobs, _scope
    with photo_pages.connection(project) as db:
        pending = [row[0] for row in db.execute("SELECT id FROM jobs WHERE pending=1")]
    if not pending:
        return
    context, project_key, _ = _scope(request)
    jobs = _jobs(request)
    with store.project_lock(project):
        for job_id in pending:
            try:
                view = jobs.view(job_id, project_key)
            except KeyError:
                continue
            if view["state"] not in ("completed", "failed", "aborted", "interrupted"):
                continue
            revision = ((view.get("result") or {}).get("revision") or {}).get("revision_id")
            if view["state"] == "completed" and revision:
                active = jobs.index.active(project_key)
                if active != revision:
                    try:
                        jobs.accept(job_id, project_key, revision, active)
                    except Exception as exc:  # a newer import already moved the active revision
                        logging.getLogger(__name__).warning("v2 import %s revision not accepted: %s", job_id, exc)
                _link_source(request, project)
            with store.edit_job(project,job_id) as entry:
                entry.update(finalized=True, revision=revision)


def _link_source(request: Request, project: dict, source=None) -> None:
    """Register the photo folder as the project's source, without changing the process-global current project."""
    from backend.api import routes_project as projects
    target = str(source or store.photos_dir(project))
    if project.get("source_dataset_dir") == target:
        return
    with projects._project_context_mutation(project) as fresh:
        if fresh.get("source_dataset_dir") != target:
            fresh["source_dataset_dir"] = target
            fresh["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            validated = projects.ProjectConfigResponse.model_validate(fresh).model_dump()
            projects._write_json(Path(validated["project_dir"]) / "project.json", validated)
            fresh = validated
    request.state.scoped_project = fresh
    project.update(fresh)
    with projects._ACTIVATION_LOCK:
        current = getattr(request.app.state, "current_project", None)
        if current is not None and current.get("id") == fresh["id"]:
            # The old renderer has this same project open: keep its cached copy truthful (no project switch).
            request.app.state.current_project = fresh


# ---------------------------------------------------------------- photos

def _photo_view(project: dict, state: dict, photo_id: str, duplicates: Optional[Dict[str, str]] = None) -> dict:
    photo = state["photos"][photo_id]
    view = {"id": photo_id, "name": photo["file"], "thumbnailUrl": _thumbnail_url(project, photo_id),
            "label": photo["label"], "split": photo.get("split")}
    if photo.get("groupKey"):
        view["groupKey"] = photo["groupKey"]
    for key in ("labelSource", "pendingLabel", "importedImageLabels", "reviewedBy", "reviewedAt"):
        if key in photo:
            view[key] = photo[key]
    if project["task"] == "classification":
        view.update(width=photo.get("width"), height=photo.get("height"),
                    originalUrl=f"/api/v2/projects/{project['id']}/photos/{photo_id}/original")
        if "reviewed" in photo:
            view["reviewed"] = photo["reviewed"]
    if project["task"] == "detection":
        view["originalUrl"] = f"/api/v2/projects/{project['id']}/photos/{photo_id}/original"
        view.update({key: photo[key] for key in ("width", "height", "reviewed", "revision")})
        view.update(photoVersion=photo["sha256"], boxes=[{k: b[k] for k in ("id", "cls", "x", "y", "w", "h","rotated") if k in b}
                                                        for b in photo["boxes"]],
                    boxAuthors={b["id"]: {k: b[k] for k in ("createdBy", "createdAt")}
                                for b in photo["boxes"] if "createdBy" in b},
                    warnings=detection.large_box_warnings(photo, photo["boxes"]))
    if project["task"] == "text_reading":
        view.update(width=photo["width"], height=photo["height"], originalUrl=f"/api/v2/projects/{project['id']}/photos/{photo_id}/original")
    if project["task"] == "anomaly":
        view.update(groupKey=photo.get("groupKey"),originalUrl=f"/api/v2/projects/{project['id']}/photos/{photo_id}/original")
    if project["task"] == "segmentation":
        view.update(segmentation.view(project,photo_id,photo))
    if duplicates is None:
        duplicates = _duplicates(state)
    if photo_id in duplicates:
        view["duplicateOf"] = duplicates[photo_id]
    return view


def _ordered(state: dict) -> List[str]:
    return sorted(state["photos"], key=lambda pid: (state["photos"][pid]["added_at"], pid))


def _duplicates(state: dict) -> Dict[str, str]:
    """{photo id: id of the first photo with identical bytes}."""
    first: Dict[str, str] = {}
    result = {}
    for pid in _ordered(state):
        digest = state["photos"][pid].get("sha256")
        if digest in first:
            result[pid] = first[digest]
        elif digest:
            first[digest] = pid
    return result


def _counts(state: dict, project=None) -> dict:
    if project and project["task"] == "segmentation":
        return segmentation.counts(state)
    if project and project["task"] == "anomaly":
        return anomaly.readiness(state["photos"])
    if project and project["task"] == "detection":
        return detection.counts(state)
    photos = state["photos"].values()
    labels: Dict[str, int] = {name: 0 for name in state.get("labels", [])}
    for photo in photos:
        if photo["label"]:
            labels[photo["label"]] = labels.get(photo["label"], 0) + 1
    split = {name: sum(1 for p in photos if p["label"] and p.get("split") == name) for name in ("train", "val", "test")}
    return {"total": len(state["photos"]), **split, "unlabeled": sum(1 for p in photos if not p["label"]),
            "labels": dict(sorted(labels.items(), key=lambda item: item[0].casefold()))}


@router.get("/projects/{project_id}/photos", responses=output.json_response(output.PhotoPageResponse), openapi_extra=policy('read'))
def list_photos(project_id: str, request: Request, cursor: Optional[str] = None, limit: int = 100,
                label: Optional[str] = None, split: Optional[str] = None, duplicate: Optional[bool] = None, role: Optional[str] = None):
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    if not 1 <= limit <= 500:
        raise ApiV2Error(422, "invalid_request", "limit은 1~500이어야 합니다.")
    return photo_pages.page(project, cursor, limit, label, split, duplicate, role)


@router.get("/projects/{project_id}/photos/counts", responses=output.json_response(output.PhotoCountResponse), openapi_extra=policy("read"))
def photo_counts(project_id: str, request: Request):
    project = _project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        state, counts = photo_pages.metadata(db)
        if state.get("partitionsPending"):
            photo_pages.finish_partitions(db,project,state)
            _,counts = photo_pages.metadata(db)
        counts.pop("_label_splits",None)
        return dict(duplicateCount=counts.pop("_duplicates"),counts=photo_pages.view_counts(db, project, counts))


def _photo(project: dict, state: dict, photo_id: str) -> dict:
    if not isinstance(photo_id, str) or not store.PHOTO_ID.match(photo_id) or photo_id not in state["photos"]:
        raise not_found("사진")
    return state["photos"][photo_id]


@router.get("/projects/{project_id}/photos/{photo_id}/thumbnail", response_class=Response, responses={200: {"content": {"image/jpeg": {}}}}, openapi_extra=policy('read'))
def photo_thumbnail(project_id: str, photo_id: str, request: Request, size: int = 256):
    return _preview(request, photo_id, max(32, min(size, 1024)))


@router.get("/projects/{project_id}/photos/{photo_id}/preview", response_class=Response,
            responses={200: {"content": {"image/jpeg": {}}}}, openapi_extra=policy("read"))
def photo_preview(project_id: str, photo_id: str, request: Request, size: int = 2048):
    return _preview(request, photo_id, max(32, min(size, 2560)))


def _preview(request, photo_id, size):
    project = _project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        row = db.execute("SELECT body FROM photos WHERE id=?",(photo_id,)).fetchone()
        if not row:
            raise not_found("사진")
        photo = json.loads(row[0])
        etag = f'"{photo["sha256"]}-{size}"'
        headers = {"ETag":etag,"Cache-Control":"private, max-age=3600"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304,headers=headers)
        from .image_cache import cached
        try:
            path = model_manifests.preserve(project, photo)
        except FileNotFoundError:
            raise ApiV2Error(409, "photo_integrity", "원본 사진을 찾을 수 없습니다.") from None
        return Response(cached(f"photo-v2:{photo['sha256']}:{size}", lambda: _cached_jpeg(path,photo["sha256"],size)),media_type="image/jpeg",headers=headers)


@lru_cache(maxsize=8)
def _cached_jpeg(path, digest, size):
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((size,size))
            out = io.BytesIO()
            image.save(out,format="JPEG",quality=85)
            return out.getvalue()
    except (OSError,ValueError):
        raise ApiV2Error(422,"unreadable","사진을 열 수 없습니다.") from None


@router.post("/projects/{project_id}/photos/move", responses=output.json_response(output.PhotosMoved), openapi_extra=policy("write", MovePhotosBody))
async def bulk_move(project_id: str, request: Request):
    project = _project(request)
    if project["task"] != "anomaly":
        _classification(project)
    body = await _body(request, MovePhotosBody)
    return await run_in_threadpool(_bulk_move, request, project, body)


def _bulk_move(request, project, body):
    with store.project_lock(project):
        _refuse_while_busy(request, project, "사진을 옮길", photo_edit=True)
        state = store.read_state(project)
        selected = list(dict.fromkeys(body.ids))
        for pid in selected:
            _photo(project,state,pid)
        label = store.canonical_label(state, store.clean_label(body.label)) if body.label else None
        if project["task"] == "classification" and label and label not in store.all_labels(state):
            _refuse_while_busy(request, project, "이름표를 추가")
        if project["task"] == "anomaly" and (label not in ("good","defect",None) or
                label == "good" and any(state["photos"][pid].get("labelmeShapes") for pid in selected)):
            raise ApiV2Error(422,"invalid_role","위치를 표시한 사진은 불량으로 지정하십시오.")
        from .access import check_photo_claim
        for pid in selected:
            check_photo_claim(request, state, pid)
            _review_label(request, state["photos"][pid], label is not None)
        moves.apply(project,state,selected,label)
        duplicates = _duplicates(state)
        return dict(inputChanges=_input_changes(project, state), items=[_photo_view(project,state,pid,duplicates) for pid in selected],counts=_counts(state,project))


@router.patch("/projects/{project_id}/photos/{photo_id}", responses=output.json_response(output.PhotoChanged), openapi_extra=policy('write', PhotoPatchBody))
async def patch_photo(project_id: str, photo_id: str, request: Request):
    """``{"label": "NG"}`` moves the photo to that label; ``{"label": null}`` clears it (the photo is kept but not
    used for training until it gets a label again)."""
    project = _project(request)
    body = await _body(request, PhotoPatchBody)
    if project["task"] != "anomaly" and body.model_fields_set == {"groupKey"}:
        def group():
            with store.transaction(project) as state:
                _refuse_while_busy(request,project,"부품 키를 바꿀", photo_edit=True)
                photo = _photo(project,state,photo_id)
                photo["groupKey"] = body.groupKey
                return {"inputChanges": _input_changes(project, state), "photo":_photo_view(project,state,photo_id),"counts":_counts(state,project)}
        return await run_in_threadpool(group)
    if project["task"] != "anomaly":
        _classification(project)
    if project["task"] == "anomaly":
        return await run_in_threadpool(_anomaly_patch,request,project,photo_id,body)
    if "groupKey" in body.model_fields_set:
        raise ApiV2Error(422, "invalid_request", "부품 키는 정상 참조 검사에서 지정할 수 있습니다.")
    return await run_in_threadpool(_patch_photo, request, project, photo_id, body.label)


def _anomaly_patch(request, project, photo_id, body):
    with store.transaction(project) as state:
        _refuse_while_busy(request, project, "사진을 바꿀", photo_edit=True)
        photo = _photo(project, state, photo_id)
        if "label" in body.model_fields_set:
            if body.label not in ("good", "defect", None) or (
                body.label == "good" and photo.get("labelmeShapes")
            ):
                raise ApiV2Error(422, "invalid_role", "양품 또는 불량을 선택하십시오.")
            store.move_photo(project, state, photo_id, body.label)
            _review_label(request, photo, body.label is not None)
        if "groupKey" in body.model_fields_set:
            photo["groupKey"] = body.groupKey
        _assign(project, state)
        return {
            "inputChanges": _input_changes(project, state),
            "photo": _photo_view(project, state, photo_id),
            "counts": _counts(state, project),
        }


def _assign(project, state):
    if project["task"] == "segmentation":
        return
    if project["task"] == "anomaly":
        splits = anomaly.partitions(state["photos"])
        for pid, p in state["photos"].items():
            p["split"] = splits.get(pid)
    else:
        store.assign_splits(state)


def _review_label(request, photo, confirmed):
    photo["reviewedBy"] = getattr(request.state, "team_actor", {}).get("username", "process-token")
    photo["reviewedAt"] = time.time()
    photo["revision"] = photo.get("revision", 0) + 1
    if "labelSource" in photo:
        photo.pop("pendingLabel", None)
        photo["reviewed"] = confirmed


def _patch_photo(request: Request, project: dict, photo_id: str, label: Optional[str]) -> dict:
    with store.project_lock(project):
        state = store.read_state(project)
        _photo(project, state, photo_id)
        label = None if label is None else store.canonical_label(state, store.clean_label(label))
        _refuse_while_busy(request, project, "이름표를 바꿀", photo_edit=True)
        if label and label not in store.all_labels(state):
            _refuse_while_busy(request, project, "이름표를 추가")
        store.move_photo(project, state, photo_id, label)
        photo = state["photos"][photo_id]
        _review_label(request, photo, label is not None)
        if project["task"] in ("anomaly", "segmentation"):
            _assign(project, state)
            store.write_state(project, state)
        # Classification preserves assigned splits. Other rows only need a rewrite
        # when assigning previously unassigned labeled photos (including older data).
        elif store.assign_splits(state):
            store.write_state(project, state)
        else:
            with photo_pages.connection(project) as db:
                db.execute("DELETE FROM photos WHERE id=?", (photo_id,))
                photo_pages.insert_photos(db, {photo_id: photo})
                photo_pages.write_metadata(db, project, state)
        store.write_split_manifest(project, state)
        return {"inputChanges": _input_changes(project, state),
                "photo": _photo_view(project, state, photo_id), "counts": _counts(state)}


def _commit_photos(project: dict, state: dict) -> None:
    _assign(project,state)
    store.write_state(project, state)
    store.write_split_manifest(project, state)


@router.delete("/projects/{project_id}/photos/{photo_id}", responses=output.json_response(output.PhotosDeleted), openapi_extra=policy('destructive'))
def delete_photo(project_id: str, photo_id: str, request: Request):
    """Removes the photo and its file. Its label stays (empty, if it was the last photo)."""
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    return _delete_photos(request, project, [photo_id])


@router.post("/projects/{project_id}/photos/delete", responses=output.json_response(output.PhotosDeleted), openapi_extra=policy('destructive', DeletePhotosBody))
async def delete_photos(project_id: str, request: Request):
    """``{"ids": [...]}``: several photos in one call (duplicate cleanup). All ids must belong to this project, or
    nothing is deleted (404)."""
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    body = await _body(request, DeletePhotosBody)
    return await run_in_threadpool(_delete_photos, request, project, list(dict.fromkeys(body.ids)))


def _delete_photos(request: Request, project: dict, ids: List[str]) -> dict:
    with store.project_lock(project):
        state = store.read_state(project)
        _check_approval_revision(request, state)
        for photo_id in ids:
            _photo(project, state, photo_id)
        _refuse_while_busy(request, project, "사진을 뺄", photo_edit=True)
        for photo_id in ids:
            store.delete_photo(project, state, photo_id)
        _commit_photos(project, state)
        model_manifests.collect(project, state)
        return {"inputChanges": _input_changes(project, state), "deleted": ids, "counts": _counts(state, project), "labels": store.all_labels(state), **_roles(project, state)}


def _label(state: dict, name: str) -> str:
    found = store.find_label(state, name) if isinstance(name, str) else None
    if found is None:
        raise not_found("이름표")
    return found


@router.post("/projects/{project_id}/labels", status_code=201, responses=output.json_response(output.LabelsChanged, 201), openapi_extra=policy('write', LabelBody))
async def create_label(project_id: str, request: Request):
    """``{"name"}``: an empty label. It has no folder until a photo gets it, so training never sees a class without
    photos; training refuses while any label has fewer than two photos (422 not_enough_photos)."""
    project = _project(request)
    if project["task"] not in ("detection","segmentation"):
        _classification(project)
    body = await _body(request, LabelBody)
    return await run_in_threadpool(_create_label, request, project, body.name)


def _create_label(request: Request, project: dict, name: str) -> dict:
    with store.project_lock(project):
        name = store.clean_label(name)
        state = store.read_state(project)
        if store.find_label(state, name) is not None:
            raise ApiV2Error(409, "label_exists", f"같은 이름표가 이미 있습니다: {store.find_label(state, name)}")
        _refuse_while_busy(request, project, "이름표를 만들")
        state.setdefault("labels", []).append(name)
        store.label_taken(state, name)
        store.write_state(project, state)
        return {"labels": store.all_labels(state), "counts": _counts(state, project), **_roles(project, state)}


@router.patch("/projects/{project_id}/labels", responses=output.json_response(output.LabelsChanged), openapi_extra=policy('write', LabelBody))
@router.patch("/projects/{project_id}/labels/{label}", name="rename_label_legacy", responses=output.json_response(output.LabelsChanged), openapi_extra=policy('write', LabelBody))
async def rename_label(project_id: str, label: str, request: Request):
    """``{"name"}``: renames the label; its photos keep their ids and splits. Renaming onto another existing label
    is refused (409 label_exists): labels are never merged implicitly."""
    project = _project(request)
    if project["task"] not in ("detection","segmentation"):
        _classification(project)
    body = await _body(request, LabelBody)
    return await run_in_threadpool(_rename_label, request, project, label, body.name)


def _rename_label(request: Request, project: dict, label: str, name: str) -> dict:
    with store.project_lock(project):
        state = store.read_state(project)
        old = _label(state, label)
        new = store.clean_label(name)
        other = store.find_label(state, new)
        if other is not None and other != old:
            raise ApiV2Error(409, "label_exists", f"같은 이름표가 이미 있습니다: {other}")
        _refuse_while_busy(request, project, "이름표 이름을 바꿀")
        if new != old:
            if project["task"] == "segmentation":
                for photo in state["photos"].values():
                    if old in photo.get("maskClasses",[]):
                        photo["maskClasses"] = [new if c==old else c for c in photo["maskClasses"]]
                        if old in photo["defectPixels"]:
                            photo["defectPixels"][new] = photo["defectPixels"].pop(old)
                        photo["revision"] += 1
                state["labels"] = [new if c==old else c for c in state["labels"]]
            elif project["task"] == "detection":
                for photo in state["photos"].values():
                    changed = False
                    for box in photo["boxes"]:
                        if box["cls"] == old:
                            box["cls"] = new
                            changed = True
                    photo["revision"] += int(changed)
                state["labels"] = [new if n == old else n for n in state["labels"]]
            else:
                store.rename_label(project, state, old, new)
        _commit_photos(project, state)
        return {"labels": store.all_labels(state), "counts": _counts(state, project), **_roles(project, state)}


@router.delete("/projects/{project_id}/labels", responses=output.json_response(output.LabelsChanged), openapi_extra=policy('destructive'))
@router.delete("/projects/{project_id}/labels/{label}", name="delete_label_legacy", responses=output.json_response(output.LabelsChanged), openapi_extra=policy('destructive'))
def delete_label(project_id: str, label: str, request: Request):
    """Deletes an empty label; a label that still has photos is refused (409 label_not_empty)."""
    project = _project(request)
    if project["task"] not in ("detection","segmentation"):
        _classification(project)
    with store.project_lock(project):
        state = store.read_state(project)
        _check_approval_revision(request, state)
        name = _label(state, label)
        count = sum(1 for p in state["photos"].values() if p["label"] == name)
        if project["task"] == "detection":
            count = detection.counts(state)["boxesPerClass"][name]
        if project["task"] == "segmentation":
            count = sum(name in p.get("defectPixels",{}) for p in state["photos"].values())
        if count:
            raise ApiV2Error(409, "label_not_empty", f"사진이 {count}장 있는 이름표는 지울 수 없습니다. 사진을 먼저 옮기거나 빼십시오.")
        _refuse_while_busy(request, project, "이름표를 지울")
        state["labels"] = [n for n in state.get("labels", []) if n != name]
        if store.normal_label(state) == name:
            store.set_normal_label(state, None)  # the role goes with its label
        store.write_state(project, state)
        return {"labels": store.all_labels(state), "counts": _counts(state, project), **_roles(project, state)}


# ---------------------------------------------------------------- training and jobs

def _training_profile(request: Request) -> str:
    return getattr(request.app.state, "v2_training_profile", None) or os.environ.get("MODU_V2_TRAINING_PROFILE") or "product"


def _getitune_device(request: Request, variable="MODU_GETITUNE_PYTHON", *, code="engine_unavailable") -> str:
    python = os.environ.get(variable, "")
    if not Path(python).is_absolute() or not os.access(python, os.X_OK) or not Path(python).is_file():
        raise ApiV2Error(503, code, "서버에 학습 환경을 설정하십시오.", details={"environmentVariable": variable})
    preference = getattr(request.app.state, "device_preference", None) or "auto"
    if preference != "auto" and not preference.startswith("cuda"):
        return "cpu"
    # The backend can have CPU-only torch while its isolated trainer supports CUDA.
    try:
        count = int(subprocess.check_output(
            [python, "-I", "-c", "import torch; print(torch.cuda.device_count() if torch.cuda.is_available() else 0)"],
            text=True, encoding="utf-8", timeout=30,
        ))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise ApiV2Error(503, code, "학습 환경의 CUDA 장치를 확인할 수 없습니다.") from exc
    if preference == "auto":
        return "cuda:0" if count else "cpu"
    match = re.fullmatch(r"cuda(?::([0-9]+))?", preference)
    if not match or int(match[1] or 0) >= count:
        raise ApiV2Error(503, code, f"학습 환경에서 요청한 {preference} 장치를 쓸 수 없습니다.",
                         details={"environmentVariables": [variable, "CUDA_VISIBLE_DEVICES"]})
    return f"cuda:{int(match[1] or 0)}"


def _pretrained(task: str) -> bool:
    if task in ("detection", "segmentation"):
        from backend.engine.training_recipes import initialization
        return initialization(task)["initialization"] == "pretrained"
    setting = os.environ.get("MODU_GETITUNE_PRETRAINED")
    if setting is not None:
        return setting == "1"
    data = Path(os.environ.get("VISION_AI_STUDIO_USER_DATA_DIR") or Path.home() / ".modu_vision")
    cache = Path(os.environ.get("PRETRAINED_WEIGHTS_CACHE_DIR") or data / "getitune-weights")
    filename = "yolox_tiny_8x8.pth" if task == "detection" else "efficientnet_b0-0752-0e386130.pth"
    return (cache / filename).is_file()


def _training_request(request: Request, project: dict, speed: str, patch=False, *, detection_geometry=None, model=None, input_state=None):
    from backend.api.routes_training import TrainingStartRequest
    if project.get("task") == "detection" and model == "rfdetr_nano_obb":
        device = _getitune_device(request, "MODU_RFDETR_OBB_PYTHON", code="rfdetr_engine_unavailable")
        return TrainingStartRequest(
            task="detection", preset="fast" if speed == "fast" else "precision",
            dataset_path=project["source_dataset_dir"], device="cpu", queue=True,
            config_overrides=dict(engine="getitune", input_size=384, epochs=8, batch_size=4,
                                  pretrained=True, getitune_device=device),
        )
    if project.get("task") == "anomaly":
        device = _getitune_device(request, "MODU_ANOMALY_PYTHON", code="anomaly_engine_unavailable")
        return TrainingStartRequest(
            task="anomaly", preset="fast", dataset_path=project["source_dataset_dir"],
            device="cpu", config_overrides={"engine": "anomalib", "getitune_device": device,
                "targetReviewShare": (input_state if input_state is not None else store.read_state(project)).get("targetReviewShare", .10)}, queue=True,
        )
    profile = _training_profile(request)
    product_engine = project.get("task") in ("detection","segmentation") or (patch or profile not in ("legacy", "smoke"))
    if (project.get("task") == "classification" and product_engine and not patch
            and (model == "frozen_resnet18" or model is None and training_options.frozen_available())):
        state = input_state if input_state is not None else store.read_state(project)
        if any(p.get("label") and not p.get("split") for p in state["photos"].values()):
            state = {**state, "photos": {pid: dict(p) for pid,p in state["photos"].items()}}
            store.assign_splits(state)
        train = [p["label"] for p in state["photos"].values() if p.get("label") and p.get("split") == "train"]
        labels = set(train)
        eligible = (len(labels) == 2 and len(store.all_labels(state)) == 2
                    and len(train) <= training_options.FROZEN_BINARY_MAX_TRAIN_PHOTOS)
        if model == "frozen_resnet18" or (model is None and eligible):
            device = _getitune_device(request, "MODU_ANOMALY_PYTHON")
            from .verdict import normal_classes
            normal = sorted(normal_classes(labels, store.normal_names(state), None))
            return TrainingStartRequest(
                task="classification", preset="fast", dataset_path=project["source_dataset_dir"],
                device="cpu", queue=True, config_overrides=dict(
                    engine="getitune", frozen_backbone="resnet18", backbone="frozen_resnet18",
                    input_size=256, batch_size=8, epochs=1, pretrained=True, targetReviewShare=state.get("targetReviewShare", .10),
                    getitune_device=device, normal_classes=normal, missRateTarget=state.get("missRateTarget", .05)))
    if patch:
        device = _getitune_device(request, "MODU_ANOMALY_PYTHON", code="patch_engine_unavailable")
    else:
        device = _getitune_device(request) if product_engine else _server_device(request)
    if project["task"] in ("detection", "segmentation"):
        from backend.engine.training_recipes import dense_pretrained_status
        pretrained = dense_pretrained_status(project["task"])
    if project.get("task") == "detection":
        from backend.engine.getitune_adapter import detection_input_policy
        train_path = Path(project["source_dataset_dir"]) / "annotations_train.json"
        train = detection_geometry if detection_geometry is not None else json.loads(train_path.read_text(encoding="utf-8"))
        sizing = detection_input_policy(train, device)
        if sizing["inputSize"] == 640:
            try:
                fits = training_options.memory_estimate("detection", 4, 640, device)["fits"]
            except ApiV2Error as exc:
                if exc.code != "memory_unknown":
                    raise
                sizing.update(inputSize=416, reason="gpu_memory_unknown")
            else:
                if not fits:
                    sizing.update(inputSize=416, reason="gpu_memory_limit")
        size = sizing["inputSize"]
        from .training_options import dense_epochs
        fast_epochs = dense_epochs(len(train.get("images", [])), device)
        overrides = dict(engine="getitune", input_size=size, input_size_policy=sizing, epochs=fast_epochs if speed == "fast" else max(50, fast_epochs),
                         batch_size=4, pretrained=pretrained["used"], pretrained_weights=pretrained, dense_defaults=True)
    elif project["task"] == "segmentation":
        # The recipe chooses 256 or 512 from training masks. Reserve for the largest possible input.
        from .training_options import dense_epochs
        state = input_state if input_state is not None else store.read_state(project)
        reviewed = sum(bool(p.get("reviewed")) for p in state["photos"].values())
        epoch_limit = dense_epochs(round(reviewed * .7), device)
        overrides = dict(engine="getitune", input_size=max(training_options.SIZES["segmentation"]),
                         epochs=epoch_limit if speed == "fast" else max(50, epoch_limit),
                         batch_size=4, pretrained=pretrained["used"], pretrained_weights=pretrained, dense_defaults=model is None)
    elif profile == "legacy" and not patch:
        overrides = {}
    elif profile == "smoke" and not patch:
        overrides = {"backbone": "resnet18", "pretrained": False, "image_size": 64, "batch_size": 4,
                     "num_workers": 0, "epochs": 1 if speed == "fast" else 100}
    else:
        overrides = {"engine": "getitune", "backbone": "efficientnet_b0", "epochs": 5 if speed == "fast" else 25,
                     "batch_size": 16 if device.startswith("cuda") else 8,
                     "pretrained": _pretrained("classification")}
    if product_engine and project.get("task") == "classification":
        from backend.api.v2.verdict import normal_classes
        state = input_state if input_state is not None else store.read_state(project)
        overrides["normal_classes"] = sorted(normal_classes(store.all_labels(state), store.normal_names(state), None))
        if overrides["normal_classes"]:
            overrides["requirePassEvidence"] = True
    if product_engine:
        # The owned supervisor runs in the CPU backend. Its child uses the isolated engine device.
        overrides["getitune_device"] = device
        device = "cpu"
    return TrainingStartRequest(task=project["task"], preset="fast" if speed == "fast" else "precision",
                                dataset_path=project["source_dataset_dir"], device=device,
                                config_overrides=overrides or None, queue=True)


def _duration_basis(request, project, state, speed):
    basis = durations.basis(request,project,state,speed,_training_profile(request))
    if project["task"] in ("detection", "segmentation"):
        from backend.engine.training_recipes import initialization
        basis.update(recipeVersion="dense-defaults-2", initialization=initialization(project["task"])["initialization"])
    return basis


@router.get("/projects/{project_id}/training/estimate", responses=output.json_response(output.TrainingEstimateResponse), openapi_extra=policy("read"))
def training_estimate(project_id: str, request: Request, speed: Literal["fast","precise"]="fast"):
    project = _project(request)
    if project["task"] == "image_enhancement":
        return dict(estimatedSeconds=None, basis=None)
    basis = _duration_basis(request,project,store.read_state(project),speed)
    from backend.engine.training_recipes import initialization
    return dict(durations.estimate(request,project_id,basis), **initialization(project["task"]))


def _training_preview(request, project, body, *, preview_split=True):
    if project["task"] == "text_reading":
        raise ApiV2Error(409, "not_available", "문자 읽기는 사전 학습 모델을 구성하십시오.")
    with store.project_lock(project):
        if body.advanced and body.advanced.warmStart:
            require_model_kind(project, body.advanced.warmStart, kind="inspection")
        state = store.read_state(project)
        assigned = _prepare_split(project, state, body.advanced) if preview_split else None
        geometry = None
        if project["task"] == "detection":
            photos = [(pid, p) for pid, p in sorted(state["photos"].items()) if p["reviewed"]]
            detection.assign_splits(photos, assigned)
            if body.advanced and body.advanced.model in ("oriented_yolox_tiny", "rfdetr_nano_obb"):
                detection.require_rotated_labels(p for _,p in photos)
            geometry = detection.training_geometry(p for _, p in photos)
        is_patch = bool(body.advanced and body.advanced.model in training_options.PATCH_MODELS)
        config = _training_request(request, {**project, "source_dataset_dir": str(store.photos_dir(project))},
                                   body.speed, patch=is_patch, detection_geometry=geometry,
                                   model=(body.advanced.model or "recipe") if body.advanced else None, input_state=state)
        defaults = config.config_overrides or {}
        options = None
        if body.advanced is not None:
            if defaults.get("engine") not in ("getitune", "anomalib"):
                training_options.invalid("제품 엔진에서만 고급 학습을 사용할 수 있습니다.")
            options = training_options.resolve(project["task"], body.advanced, defaults,
                                               defaults["getitune_device"], enforce_memory=False)
        return state, defaults, options, is_patch


@router.post("/projects/{project_id}/training/preflight", responses=output.json_response(output.TrainingPreflightResponse), openapi_extra=policy("compute", TrainingBody))
async def training_preflight(project_id: str, request: Request):
    project = _project(request)
    body = await _body(request, TrainingBody)
    return await run_in_threadpool(_preflight, request, project, body)


def _preflight(request, project, body):
    if project["task"] == "image_enhancement" or body.restoration is not None:
        from .enhancement import engine, split_pairs, INSPECTION_TASKS, TASK
        if body.advanced or not body.restoration or project["task"] not in INSPECTION_TASKS | {TASK}:
            raise ApiV2Error(422, "enhancement_options_required", "사진 쌍 복원 설정을 입력하십시오.")
        if not engine():
            raise ApiV2Error(409, "enhancement_engine_unavailable", "화질 개선 학습 환경을 설치하십시오.")
        split_pairs(project, store.read_state(project), body.restoration)
        return dict(device="cpu", memory=None, status="cpu", epochs=body.restoration.epochs)
    if project["task"] == "text_reading":
        from .ocr_learning import options
        parent, tune = options(project,body.advanced)
        _model(request,project,parent)
        return dict(device="cpu",memory=None,status="cpu",warmStart=parent,epochs=tune.epochs)
    _, defaults, options, patch = _training_preview(request, project, body)
    device = defaults.get("getitune_device") or _server_device(request)
    memory = None
    checked = (options is not None or project["task"] == "segmentation") and (
        (options or {}).get("model") != "rfdetr_nano_obb" and not patch
        and project["task"] != "anomaly" and device.startswith("cuda")
    )
    if checked:
        batch, size = training_options.memory_inputs(project["task"], options or {}, defaults)
        memory = training_options.memory_estimate(project["task"], batch, size, device)
    from backend.engine.training_recipes import initialization
    return dict(**initialization(project["task"], options), device=device, memory=memory,
                status=("fits" if memory["fits"] else "insufficient") if memory else
                       "cpu" if device == "cpu" else "not_estimated")


@router.post("/projects/{project_id}/training/estimate", responses=output.json_response(output.TrainingEstimateResponse), openapi_extra=policy("read", TrainingBody))
async def candidate_training_estimate(project_id: str, request: Request, validationOnly: bool = True):
    project = _project(request)
    body = await _body(request, TrainingBody)
    return await run_in_threadpool(_candidate_estimate, request, project, body, validationOnly)


def _candidate_estimate(request, project, body, validation_only):
    if project["task"] == "image_enhancement" or body.restoration is not None:
        return dict(estimatedSeconds=None, basis=None)
    if project["task"] == "text_reading":
        from .ocr_learning import options
        options(project,body.advanced)
        return dict(estimatedSeconds=None,basis=None)
    state, _, options, _ = _training_preview(request, project, body)
    basis = _duration_basis(request, project, state, body.speed)
    if options is not None:
        basis["advanced"] = options
    if validation_only:
        basis["validationOnly"] = True
    return durations.estimate(request, project["id"], basis)


@router.post("/projects/{project_id}/training", status_code=202, responses=output.json_response(output.JobResponse, 202), openapi_extra=policy('compute', TrainingBody))
async def start_training(project_id: str, request: Request):
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    body = await _body(request, TrainingBody)
    if project["task"] == "image_enhancement" or body.restoration is not None:
        from .enhancement import INSPECTION_TASKS, TASK, submit
        if body.advanced or not body.restoration or project["task"] not in INSPECTION_TASKS | {TASK}:
            raise ApiV2Error(422, "enhancement_options_required", "사진 쌍 복원 설정을 입력하십시오.")
        return await run_in_threadpool(submit, request, project, body.restoration)
    from . import training_preparation
    return await run_in_threadpool(training_preparation.submit, request, project, body.speed, body.advanced)


def _prepare_split(project, state, advanced):
    assigned = None
    is_patch = advanced and advanced.model in training_options.PATCH_MODELS
    if (is_patch or (advanced and advanced.synthesis)) and not state.get("customSplit") and advanced.splitRatios is None and not any(
        j["kind"] == "training" and job_model_kind(j) == "inspection"
        for j in state["jobs"].values()
    ):
        count = sum(bool(p.get("label") or p.get("reviewed")) for p in state["photos"].values())
        state["customSplit"] = dict(ratios=[.7,.15,.15] if count>=30 else [.75,.25,0],seed=42)
    if state.get("customSplit") and not (advanced and advanced.splitRatios is not None):
        assigned = training_options.apply_split(project, state, **state["customSplit"])
    if advanced and advanced.splitRatios is not None:
        ratios = advanced.splitRatios
        if min(ratios[:2]) <= 0 or ratios[2] < 0 or abs(sum(ratios)-1) > 1e-9:
            training_options.invalid("학습·검증·시험 비율을 확인하십시오.")
        new_split = dict(ratios=ratios, seed=advanced.seed if advanced.seed is not None else 42)
        has_inspection_training = any(j["kind"] == "training" and job_model_kind(j) == "inspection"
                                      for j in state["jobs"].values())
        if has_inspection_training and state.get("customSplit") != new_split:
            training_options.invalid("기존 학습의 분할 비율과 시드를 유지하거나 새 프로젝트에서 선택하십시오.")
        state["customSplit"] = new_split
        assigned = training_options.apply_split(project, state, **state["customSplit"])
    return assigned


from . import model_manifests


def _start_training(request: Request, project: dict, speed: str, advanced=None, validation_only=False, search_id=None, *, child_id, recorded_state) -> dict:
    from backend.api import routes_training
    from . import lifecycle, training_preparation
    if advanced and advanced.warmStart:
        require_model_kind(project, advanced.warmStart, kind="inspection")
    lifecycle.check_space(project["project_dir"])
    state = recorded_state
    search_manifest = state["jobs"][search_id].get("manifestDigest") if search_id else None
    if search_manifest:
        recorded = model_manifests.read(project, search_manifest)["state"]
        state = dict(recorded, jobs=state["jobs"],
                     frozenTrainingSplits={p["sha256"]: p["split"] for p in recorded["photos"].values() if p.get("split")})
    if any(p.get("sha256") in state.get("fieldHoldout",{}) for p in state["photos"].values()):
        raise ApiV2Error(409,"holdout_overlap","학습 사진과 평가 사진이 겹칩니다.")
    source = store.photos_dir(project)
    previous_splits = {pid:p.get("split") for pid,p in state["photos"].items()}
    assigned = _prepare_split(project, state, advanced)
    if project["task"] == "anomaly":
        ready = anomaly.readiness(state["photos"])
        if not ready["ready"]:
            raise ApiV2Error(422,ready["code"],ready["reason"])
        source = anomaly.snapshot(project,state,assigned) if assigned else anomaly.snapshot(project,state)
    elif project["task"] in ("detection","segmentation"):
        module = detection if project["task"] == "detection" else segmentation
        ready = module.counts(state)
        synthesis = advanced.synthesis if advanced and project["task"] == "segmentation" else None
        if not ready["ready"] and not (synthesis and ready["reviewed"] >= 10 and synthesis.targetClass):
            raise ApiV2Error(422, ready["code"], ready["reason"])
        if synthesis:
            source = module.snapshot(project,state,assigned,synthetic_class=synthesis.targetClass)
        else:
            source = module.snapshot(project, state, assigned) if assigned else module.snapshot(project, state)
        if advanced and advanced.model in ("oriented_yolox_tiny", "rfdetr_nano_obb") and project["task"] == "detection":
            detection.require_rotated_labels(p for p in state["photos"].values() if p["reviewed"])
        if project["task"] == "detection" and not any(
            p["reviewed"] and p.get("split") == "val" for p in state["photos"].values()
        ):
            raise ApiV2Error(422, "no_detection_validation", "학습과 분리할 검증 사진이 필요합니다.")
    else:
        counts = _counts(state)["labels"]
        if len(counts) < 2 and not (advanced and advanced.synthesis and len(counts)==1):
            raise ApiV2Error(422, "not_enough_labels", "이름표가 두 개 이상 있어야 학습할 수 있습니다.")
        small = sorted(name for name, count in counts.items() if count < 2)
        if small:
            raise ApiV2Error(422, "not_enough_photos", f"이름표마다 사진이 두 장 이상 있어야 합니다: {', '.join(small)}")
        store.assign_splits(state)

    if not any(job["kind"] == "import" and (job.get("revision") or job.get("kept")) for job in state["jobs"].values()):
        raise ApiV2Error(409, "import_not_finished", "사진 가져오기가 아직 끝나지 않았습니다.")
    config = _training_request(request, {**project, "source_dataset_dir": str(source)}, speed, patch=bool(advanced and advanced.model in training_options.PATCH_MODELS),
                               model=(advanced.model or "recipe") if advanced else None,input_state=state)
    if advanced is not None:
        training_options.configure(request, project, source, state, advanced, config, validation_only)
    if state.get("enhancementRecipe"):
        from .enhancement import attach_training
        attach_training(project, state, config)

    pref = getattr(request.app.state, "device_preference", None) or "auto"
    if pref.startswith("cuda:") and config.config_overrides:
        config.config_overrides["pinned_gpu"] = int(pref.partition(":")[2] or 0)
    options = config.model_dump(mode="json", exclude={"dataset_path"})
    if search_id is None:
        lifecycle.enforce_retention(request, project, advanced.warmStart if advanced else None, protected_source=source,exclude_job=child_id)
    digest = model_manifests.freeze(project, state, options)
    if not search_manifest:
        photo_pages.publish_splits(project,state["photos"],previous_splits)
    if project["task"] == "classification":
        source = model_manifests.directory(project, digest) / "photos"
        config.dataset_path = str(source)
        store.write_split_manifest(project, state, source)
    _link_source(request, project, source)
    from .drift import training_baseline
    baseline = training_baseline(project,state["photos"].values())
    job_id = child_id
    config._search_child_id = job_id
    config._on_reserved = lambda link: training_preparation.forward_cancel(project, job_id, link.store)
    fresh = {"jobs": {}}
    splits = {p["sha256"]: p["split"] for p in state["photos"].values() if p.get("sha256") and p.get("split")}
    # Which photo each trained file was: results find a wrong photo by this id even after it is moved.
    photos_at_start = {f"{store.photo_folder(p)}/{p['file']}": pid for pid, p in state["photos"].items() if p["label"]}
    store.add_job(fresh, job_id, "training", speed=speed, photos=photos_at_start, manifestDigest=digest, frozenSource=str(source),
                  driftBaseline=baseline,
                  usedFieldCandidates=any(p.get("sha256") in state.get("fieldCandidates",{}) and p.get("split")=="train" for p in state["photos"].values()),
                  splitDigest=training_options.split_digest(state), validationOnly=validation_only, searchId=search_id,
                  splitCounts={k:sum(p.get("split")==k for p in state["photos"].values()) for k in ("train","val","test")},
                  reviewedBy=sorted({p["reviewedBy"] for p in state["photos"].values()
                                     if p.get("split") and p.get("reviewedBy")}),
                  durationBasis={**_duration_basis(request,project,state,speed), **({"advanced": config.config_overrides["advanced"]} if advanced else {}),
                                 **({"validationOnly": True} if validation_only else {})},
                  created_by=getattr(request.state, "team_actor", {}).get("username", "process-token"))
    if state.get("enhancementRecipe"):
        fresh["jobs"][job_id]["enhancement"] = state["enhancementRecipe"]
    if project["task"] in ("detection","segmentation"):
        from backend.engine.training_recipes import initialization
        fresh["jobs"][job_id].update(initialization(project["task"], config.config_overrides.get("advanced")))
        fresh["jobs"][job_id]["signature"] = detection.signature(state)
    if project["task"] == "detection":
        fresh["jobs"][job_id]["trainMembership"] = {
            pid: [p["sha256"], p.get("groupKey")] for pid, p in state["photos"].items()
            if p["reviewed"] and p.get("split") == "train"
        }
    receipt = fresh["jobs"][job_id]
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        meta.setdefault("frozenTrainingSplits", {}).update(splits)
        if "customSplit" in state:
            meta["customSplit"] = state["customSplit"]
        if project["task"] == "anomaly":
            meta.pop("autoOkOverride",None)
        training_preparation.check(project,job_id,"starting")
        pending = store.job_entry(project,job_id)
        receipt.update(inputReference=pending["inputReference"], preparing=pending["preparing"],
                       last_state="queued",stage="starting")
        db.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        photo_pages.insert_jobs(db,{job_id:receipt})
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
    started = _engine(routes_training.start_training, config, request)
    if started["job_id"] != job_id:
        raise ApiV2Error(409,"idempotency_conflict","같은 키로 접수된 학습 작업이 있습니다.")
    with store.edit_job(project,job_id) as entry:
        cancelled = entry.get("last_state") == "stopping"
        entry.pop("preparing",None)
    if cancelled:
        _engine(routes_training.stop_training,routes_training.TrainingStopRequest(job_id=job_id),request)
    return _job_view(request, project, job_id, store.job_entry(project, job_id))


def _training_view(request: Request, project: dict, job_id: str) -> dict:
    from backend.api.routes_training import get_training_status
    status = _engine(get_training_status, job_id=job_id, request=request)
    raw = status.get("status")
    cancel = ((status.get("observation") or {}).get("cancel") or {})
    requested = bool(cancel.get("requested_at")) or raw in ("stopping", "aborted", "cancelled", "stopped")
    confirmed = bool(cancel.get("exit_confirmed")) and bool(cancel.get("reservation_released"))
    error = None
    if raw == "completed":
        state = "done"
    elif raw in ("failed","interrupted"):
        state = "failed"
        payload = status.get("error")
        error = payload.get("message") if isinstance(payload, dict) else str(payload) if payload else "학습이 실패했습니다."
    elif requested:
        # Stopped only once the worker's exit is confirmed and its device reservation released; until then stopping.
        state = "stopped" if confirmed and raw not in ("running", "stopping", "queued", "disconnected") else "stopping"
    elif raw == "queued":
        state = "queued"
    elif raw == "idle" or status.get("job_id") is None:
        state, error = "failed", "학습 기록을 찾을 수 없습니다."
    else:
        state = "running"
    epoch, epochs = status.get("current_epoch") or 0, status.get("total_epochs") or 0
    step = status.get("current_step") or 0
    phase = status.get("phase") or raw
    if state != "running":
        stage = {"queued": "waiting"}.get(state, state)
    elif phase == "completed" or (epochs and epoch >= epochs):
        stage = "finishing"  # every round ran; the worker is saving the model and its receipt
    elif epoch == 0 and step == 0:
        stage = "preparing"  # the worker is starting: no training step has been reported yet
    else:
        stage = "training"
    view = {"id": job_id, "projectId": project["id"], "kind": "training", "state": state,
            "stage": stage, "engineStage": phase, "epoch": status.get("current_epoch"),
            "epochs": status.get("total_epochs"), "step": status.get("current_step"),
            "steps": status.get("total_steps"), "device": status.get("device_name"),
            "cancel": {"requested": requested, "exitConfirmed": bool(cancel.get("exit_confirmed")),
                       "reservationReleased": bool(cancel.get("reservation_released"))}}
    if state == "queued":
        view["waitReason"] = status.get("wait_reason")
    if state == "done":
        view["modelId"] = job_id
    if error:
        view["error"] = error
    return view


def _import_view(request: Request, project: dict, job_id: str, entry: dict) -> dict:
    if "kept" in entry:
        return dict(id=job_id, projectId=project["id"], kind="import", state="done", stage="done",
                    engineStage="indexed", keptPhotoIds=entry["kept"],
                    **{"import":{"added":entry["added"], "skipped":entry["skipped"]}})
    from backend.api.routes_dataset_imports import _jobs, _scope
    _, project_key, _ = _scope(request)
    try:
        raw = _jobs(request).view(job_id, project_key)
    except KeyError:
        raise not_found("작업") from None
    engine_state = raw["state"]
    if engine_state == "completed":
        state = "done" if entry.get("finalized") else "running"
    elif engine_state in ("failed", "interrupted"):
        state = "failed"
    elif engine_state == "aborted":
        state = "stopped"
    elif raw.get("cancel_requested"):
        state = "stopping"
    else:
        state = "queued" if engine_state in ("accepted", "queued") else "running"
    progress = raw.get("progress") or {}
    if state == "running" and engine_state == "completed":
        stage = "finishing"  # indexed; the revision is accepted and linked by the next request of this project
    elif state == "running":
        stage = "indexing"
    else:
        stage = {"queued": "waiting"}.get(state, state)
    view = {"id": job_id, "projectId": project["id"], "kind": "import", "state": state,
            "stage": stage, "engineStage": progress.get("phase") or engine_state,
            "progress": ({"done": progress.get("processed"), "total": progress.get("total")}
                         if progress.get("total_known") else None),
            "import": {"added": entry.get("added", 0), "skipped": entry.get("skipped", [])}}
    if state == "failed":
        result = raw.get("result") or {}
        view["error"] = result.get("message") or result.get("error") or "사진 가져오기가 실패했습니다."
    return view


def _iso(ns: Optional[int]) -> Optional[str]:
    if not ns:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ns / 1e9)) + f".{int(ns % 1_000_000_000) // 1_000_000:03d}Z"


def _job_times(job_id: str, state: str) -> dict:
    """When the job was created, first ran and ended, from the durable job ledger's own events (never guessed).
    elapsedSeconds is measured on the server (from start to end, or to now while running)."""
    from backend.engine.job_state import TERMINAL
    from backend.engine.job_store import ledger
    try:
        store_ = ledger()
        record = store_.record(job_id)
        events = store_.events(job_id)
    except Exception:  # an unreadable ledger leaves the times unknown rather than invented
        return {"createdAt": None, "startedAt": None, "finishedAt": None, "elapsedSeconds": None}
    started = next((e["at_ns"] for e in events if e["to_state"] == "running"), None)
    finished = next((e["at_ns"] for e in reversed(events) if e["to_state"] in TERMINAL), None)
    if state not in ("done", "failed", "stopped"):
        finished = None  # e.g. an import whose revision is sealed but not yet linked
    end = finished or time.time_ns()
    return {"createdAt": _iso(record.get("created_ns")), "startedAt": _iso(started), "finishedAt": _iso(finished),
            "elapsedSeconds": round((end - started) / 1e9, 1) if started else None}


def _job_view(request: Request, project: dict, job_id: str, entry: dict, *, evaluate_on_completion=False) -> dict:
    if entry.get("preparing"):
        from .training_preparation import status
        return status(project,job_id,entry)
    if entry.get("deletedAt"):
        return dict(id=job_id, projectId=project["id"], kind="training", modelKind=job_model_kind(entry), state="done",
                    stage="done", deletedAt=entry["deletedAt"], createdBy=entry.get("created_by"),
                    inputReference=entry.get("inputReference"))
    if entry.get("enhancementFit"):
        from .enhancement import status
        return status(project, job_id)
    if entry.get("ocrTune"):
        from .ocr_learning import status
        return status(project,job_id)
    if entry.get("ocr"):
        return dict(id=job_id, projectId=project["id"], kind="training", modelKind="ocr", state="done", stage="pretrained")
    if entry["kind"] == "prelabel":
        from . import prelabel
        return prelabel.job_view(job_id, entry)
    if entry["kind"] == "search":
        return search_jobs.status(request, project, job_id)
    view = (_training_view(request, project, job_id) if entry["kind"] == "training"
            else _import_view(request, project, job_id, entry))
    view.update({k:entry[k] for k in ("initialization", "weightFile", "weightsSha256", "initializationWarning") if k in entry})
    view["createdBy"] = entry.get("created_by")
    view["manifestDigest"] = entry.get("manifestDigest")
    if entry["kind"] == "training":
        view["modelKind"] = "inspection"
        if entry.get("inputReference"):
            view["inputReference"] = entry["inputReference"]
    if "started_ns" in entry:
        view.update(createdAt=_iso(entry["started_ns"]), startedAt=_iso(entry["started_ns"]),
                    finishedAt=_iso(entry["finished_ns"]), elapsedSeconds=(entry["finished_ns"]-entry["started_ns"])/1e9)
    else:
        view.update(_job_times(job_id, view["state"]))
    if (entry.get("durationBasis") and view["state"] == "done" and view["finishedAt"]
            and view["elapsedSeconds"] and not entry.get("durationRecorded")):
        durations.record(request,project["id"],job_id,entry["durationBasis"],view["elapsedSeconds"])
        with store.edit_job(project,job_id) as current:
            current["durationRecorded"] = True
    # Release evidence can arrive just before the ledger commits its terminal event.
    if entry["kind"] == "training" and view["state"] == "stopped" and view["createdAt"] and not view["finishedAt"]:
        view.update(state="stopping", stage="stopping")
    cancel = view.get("cancel") or {}
    updated_cancel = cancel.get("requested") and cancel != entry.get("cancel")
    if entry.get("last_state") != view["state"] or updated_cancel:
        with store.edit_job(project,job_id) as current:
            current["last_state"] = view["state"]
            if updated_cancel:
                current["cancel"] = cancel
        if (evaluate_on_completion and entry.get("manifestDigest") and project["task"] in ("classification", "detection")
                and entry["kind"] == "training" and view["state"] == "done" and not entry.get("evaluation")
                and not entry.get("validationOnly") and not (Path(project["models_dir"])/job_id/"patch.onnx").is_file()):
            # Evaluate once while the data is exactly the training data, before any later photo change can
            # make the engine refuse (results keep this copy; see _evaluate).
            try:
                _evaluate(request, project, job_id)
            except ApiV2Error as exc:
                logging.getLogger(__name__).warning("v2 evaluation of %s at completion failed: %s", job_id, exc.message)
    return view


@router.get("/projects/{project_id}/jobs/{job_id}", responses=output.json_response(output.JobResponse), openapi_extra=policy('read'))
def get_job(project_id: str, job_id: str, request: Request):
    project = _project(request)
    if job_id.startswith("eval_"):
        from . import evaluation_jobs
        return evaluation_jobs.status(project,job_id)
    pending = receiving.view(project, job_id)
    if pending and pending["stage"] != "committing":
        return pending
    with store.project_lock(project):
        entry = store.job_entry(project, job_id)
        if entry["kind"] == "import" and not entry.get("finalized"):
            _finalize_imports(request, project)
            entry = store.job_entry(project, job_id)
    return _job_view(request, project, job_id, entry, evaluate_on_completion=True)


@router.post("/projects/{project_id}/jobs/{job_id}/cancel", status_code=202, responses=output.json_response(output.JobResponse, 202), openapi_extra=policy('destructive'))
def cancel_job(project_id: str, job_id: str, request: Request):
    """Requests the stop. The job answers "stopping" until the worker's exit is confirmed and its reservation
    released; only then "stopped". A finished job cannot be cancelled (409)."""
    project = _project(request)
    if request.headers.get("if-match"):
        with store.project_lock(project):
            _check_approval_revision(request, store.read_state(project))
    pending = receiving.cancel(project, job_id)
    if pending:
        return pending
    with store.project_lock(project):
        entry = store.job_entry(project, job_id)
        if entry.get("cancel") and entry["last_state"] in ("stopping", "stopped"):
            return _job_view(request, project, job_id, entry)
        if entry.get("preparing") and entry["last_state"] in TRAINING_ACTIVE:
            from . import training_preparation
            return training_preparation.cancel(request, project, job_id)
        if entry.get("enhancementFit"):
            from .enhancement import cancel
            return cancel(project, job_id)
        if entry.get("ocrTune"):
            from .ocr_learning import cancel
            return cancel(project,job_id)
        if entry["kind"] == "prelabel":
            from . import prelabel
            return prelabel.cancel(project, job_id, entry)
        if entry["kind"] == "search":
            return search_jobs.cancel(request, project, job_id)
        view = _job_view(request, project, job_id, entry)
    if view["state"] in ("done", "failed"):
        raise ApiV2Error(409, "job_finished", "이미 끝난 작업은 중지할 수 없습니다.")
    if view["state"] in ("stopped", "stopping"):
        return view
    if entry["kind"] == "training":
        from backend.api.routes_training import TrainingStopRequest, stop_training
        _engine(stop_training, TrainingStopRequest(job_id=job_id), request)
    else:
        from backend.api.routes_dataset_imports import _jobs, _scope
        context, project_key, _ = _scope(request)
        _jobs(request).cancel(job_id, project_key, context.actor_id)
    view = _job_view(request, project, job_id, entry)
    if view["state"] in ("running", "queued"):
        view["state"] = view["stage"] = "stopping"  # the intent is recorded; exit is not yet confirmed
    return view


# ---------------------------------------------------------------- models

def _model(request: Request, project: dict, model_id: str, *, kind=None) -> dict:
    entry = require_model_kind(project, model_id, kind=kind)
    if entry.get("deletedAt"):
        raise ApiV2Error(410, "model_deleted", "저장 파일이 삭제된 모델입니다.")
    view = _job_view(request, project, model_id, entry)
    if view["state"] != "done":
        raise ApiV2Error(409, "model_not_ready", "학습이 끝난 모델만 쓸 수 있습니다.")
    return entry


def _confidence(value) -> Optional[float]:
    return round(float(value), 4) if isinstance(value, (int, float)) else None


def _evaluate(request: Request, project: dict, model_id: str) -> dict:
    """Run (or load) the engine's evaluation of the model and keep it with the model, its wrong photos by photo id.

    The engine evaluates a model only while the source still holds the data it was trained on: after a photo is
    moved, added or removed it refuses (404, "데이터가 바뀌었습니다"). The kept copy lets results keep showing what the
    model got wrong, by photo id, after such a change. Raises ApiV2Error from the engine."""
    from backend.api.routes_evaluation import _matches_source_dataset, run_or_load_evaluation
    from backend.engine.getitune_runtime import classifier
    if project["task"] == "detection":
        from backend.engine.getitune_detection import Detector
        try:
            return Detector(project, model_id).saved_evaluation()
        except (OSError, ValueError, RuntimeError) as exc:
            raise ApiV2Error(502, "engine_error", str(exc)) from None
    model = classifier(model_id, Path(project["models_dir"]))
    entry = store.job_entry(project, model_id)
    if entry.get("evaluation") is not None:
        return entry["evaluation"]
    source = entry.get("frozenSource")
    if not source:
        raise ApiV2Error(409, "model_stale", "학습 입력 기록과 저장된 평가가 없습니다.")
    if model:
        if not _matches_source_dataset(model.root, source, "classification"):
            raise ApiV2Error(404, "dataset_changed", "학습 이후 데이터가 바뀌었습니다.")
        kept = store.job_entry(project, model_id).get("evaluation")
        if kept:
            return kept
        result = model.evaluate(source)
    else:
        result = _engine(run_or_load_evaluation, job_id=model_id, source_dataset_path=source,
                         local_device=_server_device(request))
    root = Path(source)
    # While the engine evaluates, the source is as it was at training: map its files by the photos of that moment.
    at_training = {str((root / relative).resolve()): pid
                   for relative, pid in (entry.get("photos") or {}).items()}

    metrics = result.get("metrics") or {}
    split = metrics.get("evaluated_split")
    predictions = result.get("test_predictions") or []
    mistakes = []
    prediction_rows = []
    for row in predictions:
        key = str(Path(row.get("file_path", "")).resolve())
        truth, prediction, confidence = row.get("ground_truth"), row.get("predicted_class"), _confidence(row.get("confidence"))
        decision = dict(photoId=at_training.get(key), name=row.get("file_name"),
                        truth=truth, prediction=prediction, confidence=confidence)
        prediction_rows.append(decision)
        if row.get("is_correct"):
            continue
        summary = f"정답 {truth}, 모델 판정 {prediction}"
        if confidence is not None:
            summary += f" (확신도 {confidence:.0%})"
        summary += f". {'검증' if split == 'val' else '시험'} 사진입니다."
        mistakes.append({**decision, "summary": summary})
    matrix = result.get("confusion_matrix") or {}
    labels = matrix.get("classes") or matrix.get("class_names")
    cells = matrix.get("matrix")
    evaluation = {"split": split, "usedForSelection": bool(metrics.get("selection_overlap")),
                  "correct": sum(1 for row in predictions if row.get("is_correct")), "total": len(predictions),
                  "mistakes": mistakes, "predictionRows": prediction_rows, "evaluatedAt": result.get("evaluated_at"),
                  "confusion": {"labels": labels, "cells": cells} if labels and isinstance(cells, list) else None}
    with store.edit_job(project,model_id) as current:
        current["evaluation"] = evaluation
    return evaluation


def _field_policy(project, model_id, model, state):
    from . import field_evidence
    facts = _validation_policy(model, state)
    if facts and facts.get("source") == "training_crossfit" and facts.get("reason") != "no_training_pass_cutoff":
        normal = model.metadata.get("passGate", {}).get("normalClass")
        return field_evidence.apply(project, model_id, state, dict(facts, normalLabel=normal))
    return facts


def _validation_policy(model, state):
    from backend.api.v2 import verdict as rule
    if model is None:
        return None
    classes = model.metadata["classes"]
    normal = rule.normal_classes(classes, store.normal_names(state), None)
    rows = model.validation_scores()
    if not normal:
        return None
    if "passGate" in model.metadata:
        rows = rows or []
        from .classification_gate import policy
        path = model.root / "validation-groups.json"
        groups = json.loads(path.read_text(encoding="utf-8")) if path.is_file() and not path.is_symlink() else []
        if len(groups) != len(rows) or state.get("jobs", {}).get(model.root.name, {}).get("searchId"):
            groups = [None] * len(rows)
        return policy(rows, normal, model.metadata, groups, state, model.root.name)
    if rows is None:
        return None
    return rule.validation_policy(rows, normal, state.get("review_threshold"), model.metadata.get("targetReviewShare"))


@router.get("/projects/{project_id}/models/{model_id}/results",
            responses=output.json_response(OCRModelResults | output.ModelResultsResponse),
            openapi_extra=policy('read'))
def model_results(project_id: str, model_id: str, request: Request):
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    entry = require_model_kind(project, model_id, kind="managed")
    from .display_names import model_reference
    name = model_reference(project, model_id, entry=entry)
    if entry.get("deletedAt"):
        return {**entry["resultSummary"], "deletedAt":entry["deletedAt"], "modelDisplayName":name,
                "manifestDigest":entry.get("manifestDigest"), "legacyModel":not bool(entry.get("manifestDigest"))}
    _model(request, project, model_id, kind="managed")
    project = _project(request)
    entry = store.job_entry(project, model_id)
    if "frozenResults" in entry:
        result = {**entry["frozenResults"], "modelDisplayName": name}
        if project["task"] in ("detection", "segmentation") and "pretrainedWeights" not in result:
            meta = Path(project["models_dir"]) / model_id / "model_meta.json"
            if meta.is_file() and not meta.is_symlink():
                from backend.engine.training_recipes import recorded_pretrained_status
                result["pretrainedWeights"] = recorded_pretrained_status(json.loads(meta.read_text(encoding="utf-8")))
    else:
        result = _record_results(request, project, model_id, name, entry)
    if project["task"] in ("detection", "segmentation") and not result.get("family") == "patch" and "perClass" in result:
        from .localization_gate import policy, segmentation_counts, validation_recall
        state = store.metadata(project)[0]
        counts = result["perClass"] if project["task"] == "detection" else segmentation_counts(result.get("photos", []))
        facts = policy(project, model_id, state, counts)
        result = dict(result, validationRecall=validation_recall(project["task"], result, counts),
                      operatingEvidence=_evidence_view(model_id, facts, state.get("missRateTarget", .05)),
                      passEvidence=dict(result.get("passEvidence") or {}, allowAutomaticPass=not facts["reviewAllNormal"]))
        result.pop("fieldConfig", None)
    if project["task"] in ("classification", "anomaly"):
        result = dict(result, operatingEvidence=_operating_evidence(project, model_id, result))
    return result


def _operating_evidence(project, model_id, result):
    state = store.read_state(project)
    target = state.get("missRateTarget", .05)
    anomaly_task = project["task"] == "anomaly"
    recorded = result if anomaly_task else result.get("validationPolicy") or {}
    missing = dict(modelId=model_id, status="no_evidence", reason="no_recorded_policy", missRateTarget=target)
    if "missRateUpper95" not in recorded and not recorded.get("onlyGoodCalibration"):
        # Earlier anomaly releases stored the scored cohort instead of the gate.
        # Reconstruct only from an actual immutable score file and its recipe.
        root = Path(project["models_dir"]) / model_id
        if not (anomaly_task and result.get("photos") and (root / "anomaly-results.json").is_file()
                and (root / "patchcore-input.json").is_file()):
            return missing
    if anomaly_task:
        facts = _anomaly_data(project, model_id, state)[2]
    else:
        from backend.engine.getitune_runtime import classifier
        facts = _field_policy(project, model_id, classifier(model_id, Path(project["models_dir"])), state) or {}
    if "missRateUpper95" not in facts and not facts.get("onlyGoodCalibration"):
        return missing
    return _evidence_view(model_id, facts, target)


def _evidence_view(model_id, facts, target):
    n = facts.get("independentDefects", 0)
    misses = facts.get("independentMisses", 0)
    held = bool(facts.get("reason") and not facts.get("autoOkOverride"))
    return dict(modelId=model_id, status="held" if held else "open", missRateTarget=target,
                independentDefects=n, independentMisses=misses, caught=n-misses,
                **{key: facts.get(key) for key in ("reason", "missRateUpper95", "additionalZeroMissDefectsNeeded",
                   "autoOkOverride", "onlyGoodCalibration", "targetReviewShare", "validationReviewRanking",
                   "fieldEvidence", "verified", "closedAgainReason")},
                validationDefects=(facts.get("fieldConfig") or {}).get("validationDefects", n),
                validationMisses=(facts.get("fieldConfig") or {}).get("validationMisses", misses),
                threshold=facts.get("effectiveThreshold", facts.get("threshold")))


def _record_results(request, project, model_id, name, entry):
    folder = Path(project["models_dir"]) / model_id
    if entry.get("manifestDigest") or entry.get("enhancementFit") or project["task"] == "text_reading":
        result = _model_results(request, project, model_id)
    else:
        result = _legacy_results(project, model_id, folder, entry)
    meta = folder / ("patchcore-input.json" if project["task"] == "anomaly" else "model_meta.json")
    if meta.is_file():
        saved = json.loads(meta.read_text(encoding="utf-8"))
        result["trainingOptions"] = saved.get("trainingOptions", saved.get("advanced", {}))
        if project["task"] in ("detection", "segmentation"):
            from backend.engine.training_recipes import recorded_pretrained_status
            result["pretrainedWeights"] = recorded_pretrained_status(saved)
    entry = store.job_entry(project,model_id)
    if entry.get("enhancement"):
        result["enhancement"] = entry["enhancement"]
    result["splitCounts"] = entry.get("splitCounts")
    result["splitDigest"] = entry.get("splitDigest")
    result["modelDisplayName"] = name
    result["manifestDigest"] = entry.get("manifestDigest")
    result["legacyModel"] = not bool(entry.get("manifestDigest"))
    if entry.get("manifestDigest"):
        prefix = f"/api/v2/projects/{project['id']}/photos/"
        replacement = f"/api/v2/projects/{project['id']}/models/{model_id}/evidence/photos/"
        rows = [*result.get("photos", []), *result.get("explanationPhotos", [])]
        rows.extend(m["photo"] for m in result.get("mistakes", []) if m.get("photo"))
        for row in rows:
            for field in ("thumbnailUrl", "originalUrl", "previewUrl"):
                if isinstance(row.get(field), str) and row[field].startswith(prefix):
                    row[field] = replacement + row[field][len(prefix):]
    with store.edit_job(project,model_id) as current:
        return current.setdefault("frozenResults", result)


def _legacy_results(project, model_id, folder, entry):
    """Never initiate engine evaluation or infer historic policy from today's catalogue."""
    result = dict(modelId=model_id, task=project["task"])
    if entry.get("resultSummary"):
        return {**result, **entry["resultSummary"]}
    if evaluation := entry.get("evaluation"):
        return {**result, **{k: evaluation[k] for k in (
            "split", "usedForSelection", "correct", "total", "evaluatedAt", "confusion", "mistakes"
        ) if k in evaluation}}
    saved = folder / "detection_evaluation.json"
    if saved.is_file() and not saved.is_symlink():
        return {**result, **{k: v for k, v in json.loads(saved.read_text(encoding="utf-8")).items()
                             if k != "validationScores"}}
    for name in ("patch-results.json", "segmentation-results.json", "anomaly-results.json", "validation-only.json"):
        saved = folder / name
        if saved.is_file() and not saved.is_symlink():
            result["photos"] = json.loads(saved.read_text(encoding="utf-8"))
            if name == "segmentation-results.json":
                from .localization_gate import segmentation_counts, validation_recall
                result["validationRecall"] = validation_recall("segmentation", result, segmentation_counts(result["photos"]))
            return result
    raise ApiV2Error(409, "model_stale", "학습 입력 기록과 저장된 평가가 없습니다.")


def _model_results(request, project, model_id):
    if store.job_entry(project, model_id).get("enhancementFit"):
        from .enhancement import results
        return results(project, model_id)
    if project["task"] == "text_reading":
        from .ocr_family import read
        return dict(task="text_reading", modelId=model_id, **read(project, model_id))
    root = Path(project["models_dir"])/model_id
    if (root/"patch.onnx").is_file():
        from .patch_family import results
        return results(project,model_id)
    if project["task"] == "segmentation":
        return segmentation.results(project,model_id,model_manifests.model_state(project, model_id))
    if project["task"] == "anomaly":
        return _anomaly_results(project,model_id)
    stale = False
    try:
        evaluation = _evaluate(request, project, model_id)
    except ApiV2Error as exc:
        kept = store.job_entry(project,model_id).get("evaluation")
        if exc.status != 404 or kept is None:
            if exc.status == 404:  # the engine's "data changed since training", with no kept evaluation
                raise ApiV2Error(409, "model_stale", exc.message) from None
            raise
        evaluation, stale = kept, True
    state = model_manifests.model_state(project, model_id)
    if project["task"] == "detection":
        from backend.api.v2.verdict import detection_validation_policy
        rows = evaluation.get("validationScores", [])
        from .localization_gate import policy as localization_policy
        gate = localization_policy(project, model_id, state, evaluation["perClass"])
        policy = detection_validation_policy(rows, state.get("review_threshold"), suspend=gate["reviewAllNormal"])
        evidence = policy["passEvidence"]
        scores = [score for defective, score, _ in rows if defective and score is not None]
        warnings = []
        if evaluation.get("truncatedPhotos"):
            warnings.append({"code": "box_limit", "message":
                             f'검증 사진 {evaluation["truncatedPhotos"]}장에서 박스가 상한 '
                             f'{evaluation["boxLimit"]}개를 넘었습니다. 표시된 박스까지만 집계했습니다.'})
        if not evidence["allowAutomaticPass"]:
            warnings.append({"code": "unverified_empty_detection", "message":
                             "검증에서 빈 검출 결과의 양품 통과를 확인하지 못해 재검으로 보냅니다."})
        return {**{k: v for k, v in evaluation.items() if k != "validationScores"},
                "trainingOptions": json.loads((root / "model_meta.json").read_text(encoding="utf-8")).get("trainingOptions"),
                "qualityWarnings": warnings, "validationPolicy": policy,
                "passEvidence": evidence, "modelId":model_id,
                "defectivePhotosWithPrediction": sum(score > evaluation["confidenceThreshold"] for score in scores),
                "stale": detection.signature(state) != state["jobs"][model_id]["signature"]}
    duplicates = _duplicates(state)
    mistakes = [{"photo": (_photo_view(project, state, m["photoId"], duplicates)
                           if m.get("photoId") in state["photos"] else None),
                 **{k: m[k] for k in ("name", "truth", "prediction", "confidence", "summary")}}
                for m in evaluation["mistakes"]]
    from backend.engine.getitune_runtime import classifier
    from .explanations import result_photos
    model = classifier(model_id, Path(project["models_dir"]))
    policy = _validation_policy(model, state)
    explanation_photos = result_photos(project, model, model_id, state)
    return {"modelId": model_id, "stale": stale, "validationPolicy": policy,
            **({"explanationPhotos": explanation_photos} if explanation_photos is not None else {}),
            **{k: evaluation[k] for k in ("split", "usedForSelection", "correct", "total", "evaluatedAt", "confusion")},
            "mistakes": mistakes}


@router.post("/projects/{project_id}/models/{model_id}/predict", responses=output.json_response(output.PredictionResponse), openapi_extra=policy('upload', upload='file'))
async def predict(project_id: str, model_id: str, request: Request, explain: bool = False):
    """Multipart with one image in ``file``."""
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    try:
        form = await request.form(max_files=2, max_fields=5)
    except Exception as exc:
        raise ApiV2Error(422, "invalid_request", f"사진을 읽지 못했습니다: {exc}") from None
    try:
        charge(request, (v for _, v in form.multi_items()))
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise ApiV2Error(422, "no_files", "판정할 사진을 file 필드에 넣으십시오.")
        data = await upload.read(MAX_FILE_BYTES + 1)
        name = upload.filename or "photo.png"
    finally:
        await form.close()
    if len(data) > MAX_FILE_BYTES:
        raise ApiV2Error(413, "too_large", "사진이 너무 큽니다 (50MB 이하).")
    started = time.monotonic()
    result = await run_in_threadpool(_predict, request, project, model_id, data, name)
    if explain and result.get("prediction") and project["task"] == "classification":
        from .explanations import single
        try:
            result.update(await run_in_threadpool(single, project, model_id, data, result["prediction"]))
        except (OSError, ValueError):
            logging.getLogger(__name__).exception("Classification preview unavailable")
    return dict(result, processingMs=round((time.monotonic() - started) * 1000, 2))


def _predict(request: Request, project: dict, model_id: str, data: bytes, name: str, *, policy_state=None, runtime=None, audit=False) -> dict:
    from backend.engine.enhancement_runtime import LEARNED
    require_original_bytes(data)
    entry = require_model_kind(project, model_id)
    spec = entry.get("enhancement")
    if spec:
        root = Path(project["models_dir"]) / model_id
        sidecar = root / "model_meta.json"
        if sidecar.is_symlink() or not sidecar.is_file() or json.loads(sidecar.read_text(encoding="utf-8")).get("enhancement") != spec:
            raise ApiV2Error(409, "enhancement_mismatch", "학습에 기록된 화질 개선 레시피를 확인하십시오.")
    result = _predict_model(request, project, model_id, data, name, policy_state=policy_state, runtime=runtime)
    if spec and not audit:
        result["enhancement"] = spec
        if spec["method"] in LEARNED:
            result.update(verdict="REVIEW", reason="learned_enhancement_requires_review")
    return result


def _predict_model(request: Request, project: dict, model_id: str, data: bytes, name: str, *, policy_state=None, runtime=None) -> dict:
    """The classifier's top label and confidence for every classification project; the verdict (OK / NG / REVIEW,
    or null without a normal label) comes from verdict.py."""
    import numpy as np
    from PIL import Image, ImageOps, UnidentifiedImageError
    from backend.api.routes_evaluation import _evaluation_class_semantics
    from backend.engine.checkpoint_paths import trusted_checkpoint
    _model(request, project, model_id)
    if project["task"] == "image_enhancement":
        from .enhancement import prediction
        return prediction(project, model_id, data, name)
    if project["task"] == "text_reading":
        from .ocr_family import prediction
        return prediction(project, model_id, data, name)
    from backend.engine.patch_runtime import Runtime, load
    patch = runtime if isinstance(runtime,Runtime) else load(Path(project["models_dir"])/model_id)
    if patch:
        from backend.engine.patch_runtime import save_overlay
        result = patch.predict(io.BytesIO(data))
        digest = save_overlay(Path(project["models_dir"]) / model_id, result)
        return dict(modelId=model_id, name=name, **result,
                    heatmapUrl=_heatmap_url(project, model_id, digest) if digest else None)
    if project["task"] == "anomaly":
        return _anomaly_predict(project,model_id,data,name,policy_state)
    try:
        with Image.open(io.BytesIO(data)) as opened:
            opened.verify()
        with Image.open(io.BytesIO(data)) as opened:
            rgb = np.array(ImageOps.exif_transpose(opened).convert("RGB"))
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "이미지로 읽을 수 없는 파일입니다.") from None
    if project["task"] == "segmentation":
        return segmentation.predict(project,model_id,rgb,name,policy_state,runtime=runtime)
    from backend.engine.getitune_runtime import classifier
    try:
        if project["task"] == "detection":
            from backend.engine.getitune_detection import Detector
            from backend.api.v2.verdict import detection_pass_evidence, detection_verdict
            image = Image.fromarray(rgb)
            threshold = store.review_threshold(policy_state or store.read_state(project))
            floor = min(threshold, max(.3, threshold - .2))
            detector = runtime or Detector(project, model_id)
            boxes = detector.predict(image, minimum_score=floor)
            truncated = detector.overflow_score is not None
            verdict = "REVIEW" if truncated else detection_verdict(boxes, threshold)
            reason = "box_limit" if truncated else None
            if verdict == "OK":
                from .localization_gate import policy
                gate = policy(project, model_id, policy_state or store.read_state(project),
                              detector.saved_evaluation().get("perClass", {}))
                if gate["reviewAllNormal"]:
                    verdict, reason = "REVIEW", "unverified_empty_detection"
            extra = {}
            if getattr(detector, "meta", {}).get("family") == "oriented":
                from backend.engine.oriented_portable import alignment
                extra["alignment"] = alignment(boxes,threshold,truncated)
                if (policy_state or store.read_state(project)).get("directionEnabled",False):
                    extra["upright"] = alignment(boxes,threshold,truncated,directed=True)
            return dict(**extra,modelId=model_id,name=name,width=image.width,height=image.height,boxes=boxes,
                        threshold=threshold, truncated=truncated,
                        verdict=verdict, reason=reason)
        model = runtime or classifier(model_id, Path(project["models_dir"]))
        if model:
            prediction, confidence = model.predict(Image.fromarray(rgb))
            metadata = model.metadata
        else:
            checkpoint = trusted_checkpoint(model_id)
            if checkpoint is None:
                raise ApiV2Error(409, "model_not_ready", "이 모델의 학습 결과 파일을 찾을 수 없습니다.")
            from backend.engine.trainer import infer
            result = infer("classification", checkpoint, rgb, device=_server_device(request))
            metadata = result.metadata
            prediction = result.predictions.get("predicted_class")
            confidence = result.predictions.get("confidence")
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        raise ApiV2Error(502, "engine_error", f"판정하지 못했습니다: {exc}") from None
    classes = [str(name) for name in (metadata.get("classes") or [])]
    roles = (_evaluation_class_semantics({**metadata, "classes": classes}, "classification") or {}).get("roles")
    confidence = _confidence(confidence)
    from backend.api.v2 import verdict as rule
    state = policy_state or store.read_state(project)
    normal = rule.normal_classes(classes, store.normal_names(state), roles)
    policy = _field_policy(project, model_id, model, state)
    threshold = store.review_threshold(state)
    if policy:
        threshold = policy["effectiveThreshold" if prediction in normal else "effectiveDefectThreshold"]
    decision = rule.verdict(prediction, confidence, normal, threshold)
    held = bool(policy and policy["reviewAllNormal"] and decision == "OK")
    if held:
        decision = "REVIEW"
    return {"modelId": model_id, "name": name, "prediction": prediction, "confidence": confidence,
            "verdict": decision, "heldModelGood": held}


@router.put("/projects/{project_id}/photos/{photo_id}/annotation", responses=output.json_response(output.PhotoChanged), openapi_extra=policy('write', detection.Annotation))
async def put_annotation(project_id: str, photo_id: str, request: Request):
    project = _project(request)
    if project["task"] != "detection":
        raise not_available("박스 주석")
    body = await _body(request, detection.Annotation)
    return await run_in_threadpool(_put_annotation, request, project, photo_id, body)


def _put_annotation(request, project, photo_id, body):
    with store.transaction(project) as state:
        _refuse_while_busy(request, project, "박스를 수정", photo_edit=True)
        photo = _photo(project, state, photo_id)
        if not state.get("directionEnabled") and any(b.rotated and b.rotated.direction is not None for b in body.boxes):
            raise ApiV2Error(422,"direction_disabled","방향 있음 설정을 먼저 선택하십시오.")
        detection.update(photo, body, state.get("labels", []))
        if body.reviewed:
            photo.pop("pendingLabel", None)
            photo["reviewedAt"] = time.time()
            photo["reviewedBy"] = getattr(request.state, "team_actor", {}).get("username", "process-token")
        else:
            photo.pop("reviewedBy", None)
        return {"inputChanges": _input_changes(project, state), "photo": _photo_view(project, state, photo_id), "counts": detection.counts(state)}


@router.get("/projects/{project_id}/models/{model_id}/evidence/photos/{photo_id}/{rendition}", response_class=Response,
            responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}}, openapi_extra=policy("read"))
def model_photo(project_id: str, model_id: str, photo_id: str, rendition: Literal["original", "preview", "thumbnail"],
                request: Request, size: int | None = None):
    from PIL import Image, ImageOps
    project = _project(request)
    with store.project_lock(project):
        entry = require_model_kind(project, model_id, kind="managed")
        if entry.get("deletedAt") or not entry.get("manifestDigest"):
            raise not_found("모델의 원본 사진")
        photo = _photo(project, model_manifests.model_state(project, model_id), photo_id)
        path = model_manifests.object_path(project, photo["sha256"])
        if rendition != "original":
            edge = max(32, min(size or (256 if rendition == "thumbnail" else 2048), 2560))
            return Response(_cached_jpeg(path, photo["sha256"], edge), media_type="image/jpeg")
        with Image.open(path) as image:
            out = io.BytesIO()
            ImageOps.exif_transpose(image).convert("RGB").save(out, format="PNG")
        return Response(out.getvalue(), media_type="image/png")


@router.get("/projects/{project_id}/photos/{photo_id}/original", response_class=Response, responses={200: {"content": {"image/png": {}}}}, openapi_extra=policy('read'))
def detection_original(project_id: str, photo_id: str, request: Request):
    from PIL import Image, ImageOps
    project = _project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        row = db.execute("SELECT body FROM photos WHERE id=?", (photo_id,)).fetchone()
        if not row:
            raise not_found("사진")
        try:
            with Image.open(model_manifests.preserve(project, json.loads(row[0]))) as image:
                out = io.BytesIO()
                ImageOps.exif_transpose(image).convert("RGB").save(out, format="PNG")
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.") from None
    return Response(out.getvalue(), media_type="image/png", headers={"Cache-Control": "private"})


def _anomaly_data(project, model_id, policy_state=None, *, operating=True):
    from backend.engine.checkpoint_paths import trusted_job_dir

    root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
    training_options.finish_evidence(project, root, "anomaly")
    if not root or not (root / "anomaly-results.json").is_file():
        raise not_found("이상 탐지 모델")
    rows = json.loads((root / "anomaly-results.json").read_text(encoding="utf-8"))
    recipe = root / "patchcore-input.json"
    saved = json.loads(recipe.read_text(encoding="utf-8")) if recipe.is_file() else {}
    state = policy_state if policy_state is not None else store.read_state(project)
    facts = anomaly.assessment(rows, state, model_id, saved.get("targetReviewShare"),
                               require_release=saved.get("anomalyPolicyVersion") == 3, field_gate=operating)
    from . import field_evidence
    if operating and (facts.get("onlyGoodCalibration") or "missRateUpper95" in facts):
        facts = field_evidence.apply(project, model_id, state, facts)
    return root, rows, facts


def _heatmap_url(project, model_id, key):
    return f"/api/v2/projects/{project['id']}/models/{model_id}/heatmaps/{key}"


def _anomaly_results(project, model_id):
    state = model_manifests.model_state(project, model_id)
    _, rows, facts = _anomaly_data(project, model_id, state, operating=False)
    photos = state["photos"]
    for row in rows:
        row["originalUrl"] = (
            f"/api/v2/projects/{project['id']}/photos/{row['photoId']}/original"
            if row["photoId"] in photos else None
        )
        row["thumbnailUrl"] = _thumbnail_url(project, row["photoId"]) if row["photoId"] in photos else None
        row["previewUrl"] = row["originalUrl"].removesuffix("/original") + "/preview" if row["originalUrl"] else None
        row["verdictAtThreshold"] = anomaly.verdict(row["score"], facts["threshold"])
        row["verdict"] = anomaly.decision(row["score"], facts)
        row["heatmapUrl"] = (
            _heatmap_url(project, model_id, row["photoId"])
            if row["score"] is not None
            else None
        )
        for polygon in row["polygons"]:
            polygon["overlaps"] = polygon["score"] >= facts["threshold"]
    return dict(modelId=model_id, photos=rows, **facts)


def _anomaly_predict(project, model_id, data, name, policy_state=None):
    output = dict(modelId=model_id, name=name, regions=[], score=None, verdict="REVIEW",
                  heatmapUrl=None, threshold=None, reason="model_evidence_unavailable", autoOkOverride=None)
    try:
        root, _, facts = _anomaly_data(project, model_id, policy_state)
        output.update(facts)
        from backend.engine.patchcore_runtime import evaluate, render
        from .image_cache import save_mask
        from PIL import Image
        scores, _ = evaluate(root, io.BytesIO(data))
        png, regions = render(scores, facts["threshold"])
        with Image.open(io.BytesIO(png)) as overlay:
            key = save_mask(store.v2_dir(project), model_id, overlay)
        score = float(scores.max())
        output.update(
            score=score,
            verdict=anomaly.decision(score, facts),
            heldModelGood=anomaly.decision(score, facts) == "REVIEW" and
                          anomaly.decision(score, dict(facts, reason=None)) == "OK",
            reason=facts["reason"],
            width=scores.shape[1],
            height=scores.shape[0],
            regions=regions,
            heatmapUrl=_heatmap_url(project, model_id, key),
        )
    except Exception:
        logging.getLogger(__name__).exception("PatchCore prediction failed")
        output["processingError"] = "processing_failed"
    return output


@router.get(
    "/projects/{project_id}/models/{model_id}/heatmaps/{key}",
    response_class=Response, responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}},
    openapi_extra=policy("read"),
)
def anomaly_heatmap(project_id: str, model_id: str, key: str, request: Request):
    from fastapi.responses import FileResponse
    from backend.engine.patchcore_runtime import render
    import numpy as np

    project = _project(request)
    _model(request, project, model_id, kind="inspection")
    from .image_cache import mask_path, save_mask
    from PIL import Image

    if re.fullmatch("[0-9a-f]{64}", key):
        root = Path(project["models_dir"]) / model_id
        folder = root / "patch-heatmaps"
        image = folder / (key + ".jpg")
        if not any(p.is_symlink() for p in (root.parent, root, folder, image)) and image.is_file():
            return FileResponse(image, media_type="image/jpeg", headers={"Cache-Control": "private"})
        cached = mask_path(store.v2_dir(project), model_id, key)
        if not cached.is_file() or cached.is_symlink():
            raise not_found("히트맵")
        return FileResponse(cached, media_type="image/png", headers={"Cache-Control": "private"})
    root, rows, facts = _anomaly_data(project, model_id)
    if store.PHOTO_ID.fullmatch(key) and any(
        r["photoId"] == key and r["score"] is not None for r in rows
    ):
        png, _ = render(
            np.load(root / (key + ".scores.npy"), allow_pickle=False),
            facts["threshold"],
        )
        with Image.open(io.BytesIO(png)) as overlay:
            digest = save_mask(store.v2_dir(project), model_id, overlay)
        return FileResponse(mask_path(store.v2_dir(project), model_id, digest),
                            media_type="image/png", headers={"Cache-Control": "private, no-store"})
    if (
        not re.fullmatch("[0-9a-f]{32}", key)
        or not (root / "heatmaps" / (key + ".png")).is_file()
    ):
        raise not_found("히트맵")
    return FileResponse(
        root / "heatmaps" / (key + ".png"),
        media_type="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


class AutoOkBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    reason: Literal[
        "miss_bound_exceeded",
        "independent_defect_missed",
        "no_independent_defect_check",
        "calibration_defect_missed",
        "scratch_initialization",
    ]
    threshold: float = Field(ge=0, le=1)


@router.put(
    "/projects/{project_id}/models/{model_id}/auto-ok",
    responses=output.json_response(output.ModelResultsResponse), openapi_extra=policy("destructive", AutoOkBody),
)
async def anomaly_auto_ok(project_id: str, model_id: str, request: Request):
    project = _project(request)
    body = await _body(request, AutoOkBody)
    with store.transaction(project) as state:
        expected = request.headers.get("if-match")
        if expected and expected not in (_approval_revision(state), _policy_revision(state)):
            raise ApiV2Error(409, "limitation_changed", "현재 모델과 기준을 다시 확인하십시오.")
        _model(request, project, model_id, kind="inspection")
        latest = max(
            (j["created_at"], key)
            for key, j in state["jobs"].items()
            if j["kind"] == "training" and job_model_kind(j) == "inspection"
        )
        extra = {}
        if project["task"] == "classification":
            from .access import role
            from backend.engine.getitune_runtime import classifier
            if role(state, getattr(request.state, "team_actor", None)) not in ("manager", "admin"):
                raise ApiV2Error(403, "forbidden", "담당자만 자동 합격을 승인할 수 있습니다.")
            facts = _field_policy(project, model_id, classifier(model_id, Path(project["models_dir"])), state) or {}
            if facts.get("reason") != "miss_bound_exceeded":
                raise ApiV2Error(409, "limitation_changed", "현재 모델의 독립 검증 결과를 확인하십시오.")
            facts["threshold"] = facts["effectiveThreshold"]
        elif project["task"] in ("detection", "segmentation"):
            from .localization_gate import current
            facts = current(project, model_id, state)
            if facts["reason"] != "scratch_initialization":
                raise ApiV2Error(409, "limitation_changed", "현재 모델의 위치 검증 결과를 확인하십시오.")
        else:
            _, _, facts = _anomaly_data(project, model_id)
        if "missRateUpper95" in facts:
            from .access import role
            if role(state, getattr(request.state, "team_actor", None)) not in ("manager", "admin"):
                raise ApiV2Error(403, "forbidden", "담당자만 자동 합격을 승인할 수 있습니다.")
            legacy_good_reason = facts.get("onlyGoodCalibration") and facts.get("reason") == "no_independent_defect_check"
            if facts.get("reason") not in ("miss_bound_exceeded", "scratch_initialization") and not legacy_good_reason:
                raise ApiV2Error(409, "limitation_changed", "현재 모델의 독립 검증 결과를 확인하십시오.")
            extra = {k: facts[k] for k in ("missRateTarget", "missRateUpper95", "independentMisses", "independentDefects")}
        if latest[1] != model_id or (body.reason, body.threshold) != (facts["reason"], facts["threshold"]):
            raise ApiV2Error(
                409,
                "limitation_changed",
                "현재 모델과 기준의 제한 사항을 다시 확인하십시오.",
            )
        record = dict(
            modelId=model_id,
            enabled=body.enabled,
            reason=body.reason,
            threshold=body.threshold,
            actor=getattr(request.state, "team_actor", {}).get(
                "username", "process-token"
            ),
            at=time.time(), **extra,
        )
        state.setdefault("autoOkHistory", []).append(record)
        state["autoOkOverride"] = record if body.enabled else None
    if project["task"] == "classification":
        return dict(modelId=model_id, validationPolicy=_field_policy(project, model_id, classifier(model_id, Path(project["models_dir"])), state))
    if project["task"] in ("detection", "segmentation"):
        return dict(modelId=model_id, validationPolicy=current(project, model_id, state))
    if "missRateUpper95" in facts:
        return dict(modelId=model_id, **_anomaly_data(project, model_id, state)[2])
    return _anomaly_results(project, model_id)


def _disk_photos(project):
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
    for root in (store.photos_dir(project), store.unlabeled_dir(project)):
        if root.is_symlink():
            raise ApiV2Error(409,"photo_integrity","사진 폴더의 심볼릭 링크를 제거한 뒤 다시 검사하십시오.")
        for path in root.rglob("*"):
            if path.is_symlink():
                raise ApiV2Error(409, "photo_integrity", "사진 폴더에서 심볼릭 링크를 제거한 뒤 다시 검사하십시오.")
            if path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS:
                yield path


def verify_files(project, state):
    started = time.monotonic()
    expected = {store.photo_path(project, p): p["sha256"] for p in state["photos"].values()}
    for path in _disk_photos(project):
        if expected.pop(path, None) != store.sha256_file(path):
            break
    else:
        if not expected:
            return {"verified":len(state["photos"]), "elapsedSeconds":time.monotonic()-started}
    raise ApiV2Error(409, "photo_integrity", "사진 파일이 추가, 변경 또는 삭제되었습니다. 관리자에게 전체 재색인을 요청하십시오.")


class GPUSettings(BaseModel):
    allowedGpuIndices: list[int] | None
    maxConcurrentJobs: int = Field(ge=1, le=64)


class GPUSettingsView(BaseModel):
    allowedGpuIndices: list[int] | None
    maxConcurrentJobs: int
    gpuCount: int = 0
    defaultConcurrency: int = 0


class GPUDevice(BaseModel):
    index: int
    logicalIndex: int | None
    uuid: str
    name: str
    totalMiB: int
    freeMiB: int
    heldBy: list[str]
    heldByProjects: dict[str, str]
    externalProcess: bool


class GPUInventory(BaseModel):
    weightFiles: dict[str, str] = Field(default_factory=dict)
    devices: list[GPUDevice]
    settings: GPUSettingsView


@router.get("/server/gpus", response_model=GPUInventory, openapi_extra=policy("read"))
def server_gpus(request: Request):
    from backend.engine import gpu_pool
    from backend.engine.shared_scheduler import shared_leases
    pool = shared_leases()
    try:
        leases = pool.list()
        projects = {row["job_id"]: row["project_id"] for row in leases if row.get("project_id")}
        devices = gpu_pool.inventory(leases)
        for device in devices:
            device["heldByProjects"] = {jid: projects[jid] for jid in device["heldBy"] if jid in projects}
    except FileNotFoundError:
        devices = []
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise ApiV2Error(503, "gpu_inventory_unavailable", "GPU 사용 상태를 읽을 수 없습니다.") from exc
    count = len(devices)
    with pool.connect() as db:
        settings = gpu_pool.settings(db, count)
    from backend.engine.training_recipes import DENSE_WEIGHTS, weight_state
    return dict(devices=devices, weightFiles={v[0]: weight_state(k) for k,v in DENSE_WEIGHTS.items()},
                settings=dict(settings, gpuCount=count, defaultConcurrency=count))


@router.get("/server/gpus/settings", response_model=GPUSettingsView, openapi_extra=policy("read"))
def get_gpu_settings(request: Request):
    return server_gpus(request)["settings"]


@router.put("/server/gpus/settings", response_model=GPUSettingsView, openapi_extra=policy("write", GPUSettings, role="admin"))
def set_gpu_settings(request: Request, body: GPUSettings):
    from backend.engine.shared_scheduler import shared_leases
    indices = body.allowedGpuIndices or []
    if len(indices) != len(set(indices)) or any(i < 0 for i in indices):
        raise ApiV2Error(422, "invalid_gpu_indices", "GPU 번호를 확인하십시오.")
    current = get_gpu_settings(request)
    with shared_leases().connect() as db:
        db.execute("insert or replace into gpu_settings values(1,?)", (body.model_dump_json(),))
    return dict(current, **body.model_dump())


@router.post("/projects/{project_id}/photos/verify", responses=output.json_response(output.PhotoVerification), openapi_extra=policy("read", role="admin"))
def verify_photos(project_id: str, request: Request):
    project = _project(request)
    with store.project_lock(project):
        return verify_files(project, store.read_state(project))


@router.post("/projects/{project_id}/photos/reindex", responses=output.json_response(output.PhotoReindex), openapi_extra=policy("destructive", role="admin"))
def reindex_photos(project_id: str, request: Request):
    from PIL import Image, ImageOps
    project = _project(request)
    with store.project_lock(project):
        _refuse_while_busy(request, project, "재색인", photo_edit=True)
        state = store.read_state(project)
        old = {store.photo_path(project,p): (pid,p) for pid,p in state["photos"].items()}
        existing_labels = set(store.all_labels(state))
        _check_approval_revision(request, state)
        by_folder = {store.class_folder(label): label for label in existing_labels}
        rebuilt = {}
        for path in _disk_photos(project):
            digest = store.sha256_file(path)
            if path in old and digest == old[path][1]["sha256"]:
                pid, photo = old[path]
            else:
                label = None
                if path.parent not in (store.unlabeled_dir(project), store.photos_dir(project)):
                    if path.parent.parent != store.photos_dir(project) or project["task"] in ("detection","segmentation"):
                        raise ApiV2Error(422, "invalid_layout", "사진 폴더 구조를 확인하십시오.")
                    label = by_folder.get(path.parent.name) or store.clean_label(path.parent.name)
                    if project["task"] == "classification" and label not in existing_labels:
                        _refuse_while_busy(request, project, "이름표를 추가")
                elif path.parent != (store.photos_dir(project) if project["task"] in ("detection","segmentation") else store.unlabeled_dir(project)):
                    raise ApiV2Error(422, "invalid_layout", "사진 폴더 구조를 확인하십시오.")
                try:
                    with Image.open(path) as image:
                        require_original(image)
                        width,height = ImageOps.exif_transpose(image).size
                except OSError:
                    raise ApiV2Error(422, "unreadable", "읽을 수 없는 사진을 복원한 뒤 다시 시도하십시오.") from None
                pid = store.new_photo_id()
                if path in old:
                    state.setdefault("replacedPhotos", {})[old[path][0]] = pid
                photo = dict(label=label, file=path.name, name=path.name, split=None, sha256=digest,
                             added_at=time.time(), width=width, height=height)
                if label and path.parent.name in by_folder:
                    photo["storageFolder"] = path.parent.name
                if project["task"] in ("detection","segmentation"):
                    photo.update(reviewed=False, boxes=[], revision=0)
            rebuilt[pid] = photo
        state.setdefault("photoTombstones", {}).update(
            {pid: state["photos"][pid]["sha256"] for pid in state["photos"].keys() - rebuilt.keys()}
        )
        for photo in rebuilt.values():
            model_manifests.preserve(project, photo)
        state["photos"] = rebuilt
        _commit_photos(project,state)
        model_manifests.collect(project, state)
        return {"indexed":len(rebuilt)}


@router.post("/projects/{project_id}/models/{model_id}/evaluations", status_code=201,
             response_model=output.ManifestEvaluation, responses=output.json_response(output.EvaluationPending,202), openapi_extra=policy("compute"))
def reevaluate(project_id: str, model_id: str, request: Request):
    project = _project(request)
    from . import evaluation_jobs
    return evaluation_jobs.run(project,"reevaluation",_reevaluate,request,project,model_id)


def _reevaluate(request,project,model_id):
    job = _model(request, project, model_id, kind="managed")
    if job.get("enhancementFit"):
        training_options.invalid("복원 모델은 고정된 입력·목표 사진 쌍으로 평가합니다. 현재 이름표로 다시 평가할 수 없습니다.")
    if not job.get("manifestDigest"):
        raise ApiV2Error(409, "model_stale", "기존 모델에는 시험 사진 기록이 없습니다.")
    state = model_manifests.model_state(project, model_id)
    cohort = {pid: p for pid, p in state["photos"].items() if p.get("split") == "test"}
    if not cohort:
        raise ApiV2Error(409, "no_test_photos", "학습 때 분리한 시험 사진이 없습니다.")
    live = store.snapshot_state(project)
    _check_approval_revision(request, live)
    current = live["photos"]
    included, excluded = {}, {}
    for pid, original in cohort.items():
        photo = current.get(pid)
        if photo is None:
            excluded[pid] = "replaced" if pid in live.get("replacedPhotos", {}) else "removed"
        elif photo["sha256"] != original["sha256"]:
            excluded[pid] = "replaced"
        elif job.get("ocrTune") and not photo.get("ocrTranscripts", {}).get(job["parent"], {}).get("accepted"):
            excluded[pid] = "unlabelled"
        elif not job.get("ocrTune") and not (photo.get("reviewed") or photo.get("label")):
            excluded[pid] = "unlabelled"
        else:
            included[pid] = dict(photo, split="test")
    state["photos"] = included
    digest = model_manifests.freeze(project, state, {"evaluationOf": job["manifestDigest"]})
    scores = None
    if included:
        if job.get("ocrTune"):
            from . import ocr_learning
            scores = ocr_learning.score_current(project, model_id, job["parent"], included)
        else:
            scores = training_options._score(request, project, [model_id], "test", state)["models"][0]
    share = len(included) / len(cohort)
    report = dict(id=uuid.uuid4().hex, modelId=model_id, manifestDigest=digest, trainingManifestDigest=job["manifestDigest"],
                  label="현재 이름표로 다시 평가", evaluatedAt=time.time(),
                  evaluatedBy=getattr(request.state, "team_actor", {}).get("username", "process-token"),
                  originalTotal=len(cohort), evaluated=len(included), excluded=len(excluded), exclusions=excluded,
                  excludedPhotos=[dict(id=pid, name=cohort[pid]["file"]) for pid in sorted(excluded)],
                  coverage=share, partial=share < 0.9, rankingAllowed=share >= 0.9, metrics=scores)
    with store.edit_job(project,model_id) as entry:
        if entry.get("deletedAt"):
            raise ApiV2Error(410,"model_deleted","삭제된 모델입니다.")
        entry.setdefault("evaluations", []).append(report)
    return report


@router.get("/projects/{project_id}/models/{model_id}/evaluations", response_model=list[output.ManifestEvaluation],
            openapi_extra=policy("read"))
def model_evaluations(project_id: str, model_id: str, request: Request):
    return store.job_entry(_project(request), model_id).get("evaluations", [])
