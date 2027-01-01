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
import sqlite3
import subprocess
from collections import Counter
import time
import unicodedata
import uuid
from functools import lru_cache
from itertools import islice
from pathlib import Path
from typing import Annotated, Any, Dict, List, Literal, Optional

from backend.member_allowances import charge
from .paging import Limit, Offset, visible_projects
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.assistant.catalogue import policy
from backend.api.v2 import anomaly, detection, durations, evaluation_jobs, import_files, moves, pass_line, photo_pages, receiving
from backend.api.v2 import segmentation, splits, store, training_options, search_jobs
from backend.api.v2.errors import ApiV2Error, NotKnownYet, from_http, not_available, not_found
from . import response_models as output, one_press
from .access import DefaultRole
from . import duplicate_labels, evidence_units, field_settings, label_names, missed_evidence, stored_results
from . import training_history, training_curves, model_timing
from . import inspection_region, evaluation_orientation, inspection_writes, sample_recipe, scratch_recipe
from backend.engine import model_files
from . import model_description, model_version, read_form
from . import approval_revision, listed_files, record_wait, release_answers, shared_cards
from .original_input import INPUT_GUIDANCE, require_original, require_original_bytes
from . import legacy_inputs, model_binding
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
    teamDefaultRole: DefaultRole = "viewer"
    directionEnabled: bool = False
    variant: Optional[str] = Field(default=None, max_length=50)
    normalLabel: Optional[str] = Field(default=None, max_length=store.MAX_LABEL + 20)
    missRateTarget: Optional[float] = Field(default=None, ge=.001, le=store.DEFAULT_MISS_RATE_TARGET)
    targetReviewShare: Optional[float] = Field(default=None, ge=0., le=1.)
    reviewThreshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class ProjectPatchBody(BaseModel):
    expectedName: str | None = None
    expectedDirectionEnabled: bool | None = None
    expectedVariant: str | None = None
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    directionEnabled: bool = False
    variant: Optional[str] = Field(default=None, max_length=50)
    normalLabel: Optional[str] = Field(default=None, max_length=store.MAX_LABEL + 20)
    missRateTarget: Optional[float] = Field(default=None, ge=.001, le=store.DEFAULT_MISS_RATE_TARGET)
    targetReviewShare: Optional[float] = Field(default=None, ge=0., le=1.)
    reviewThreshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    fieldSettings: Optional[field_settings.FieldSettingsChange] = None


class ConfirmedProjectPatch(ProjectPatchBody):
    """What a person can add and the assistant cannot: how many photos with a missed defect that is not settled have
    the label that becomes the good one (``label_requests.refuse_good_class``)."""
    unsettledMisses: Optional[int] = Field(default=None, ge=0)
    # 사람의 수정 요청은 기존대로 _patch_project에서 권한 확인 후 상한을 검사한다.
    missRateTarget: Optional[Annotated[float, Field(
        ge=.001, json_schema_extra={"maximum": store.DEFAULT_MISS_RATE_TARGET})]] = None


class LabelBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str


class PhotoSelectionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: List[str] = Field(min_length=1, max_length=5000)


class DeletePhotosBody(PhotoSelectionBody):
    revisions: dict[str, int] | None = None
    # Optional for ordinary deletion. Duplicate cleanup must preserve the exact reviewed pairs.
    duplicateChecks: dict[str, str] | None = Field(default=None, max_length=5000)
    resolveDuplicate: bool = False


class MovePhotosBody(PhotoSelectionBody):
    expectedNormal: bool | None = None
    reason: str | None = Field(default=None, max_length=500)
    revisions: dict[str, int] | None = None
    label: Optional[str] = Field(max_length=store.MAX_LABEL + 20)


class PhotoPatchBody(BaseModel):
    expectedNormal: bool | None = None
    reason: str | None = Field(default=None, max_length=500)
    existingLabelOnly: bool = False
    revision: Optional[int] = Field(default=None, ge=0)
    groupKey: Optional[str] = Field(default=None,max_length=128)
    expectedGroupKey: Optional[str] = Field(default=None, max_length=128)
    model_config = ConfigDict(extra="forbid")
    label: Optional[str] = Field(default=None, max_length=store.MAX_LABEL + 20)


class TrainingBody(BaseModel):
    advanced: training_options.Advanced | None = None
    restoration: "RestorationTraining | None" = None
    model_config = ConfigDict(extra="forbid")
    speed: Literal["fast", "precise"] = "fast"


class StartTrainingBody(TrainingBody):
    candidateBudget: Literal[1, 2, 4] = 1
    # What the person confirmed after the pre-start check named it (``designationBlocker.code``).
    confirmations: list[Literal["pretrained_required"]] = []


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
        if where == "missRateTarget" and first["type"] == "less_than_equal":
            store.require_target_within_default(float(first["input"]))
        raise ApiV2Error(422, "invalid_request", f"{where}: {first.get('msg')}") from None


def _engine(call, *args, code: Optional[str] = None, **kwargs):
    """Call an old route/engine function; its HTTPException becomes the v2 error shape with the same status."""
    try:
        return call(*args, **kwargs)
    except HTTPException as exc:
        raise from_http(exc, code) from None


# ---------------------------------------------------------------- project helpers

def _project(request: Request, *, read_only=False, removing=False) -> dict:
    """The path's project, already resolved and bound to this request by ProjectContextMiddleware; projects of the
    old desktop app (without v2 state) are not addressable here."""
    project = getattr(request.state, "scoped_project", None)
    if (project is None or project.get("id") != request.path_params.get("project_id")
            or not store.is_v2_project(Path(project["project_dir"]))):
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    from . import carried
    # While the project's inspections are being read again after an upgrade or a restore, nothing of it is
    # answered from records that are still being compared: 503 with the progress (start-check reads it).
    try:
        carried.require_ready(project, line=bool(getattr(request.state, "line_key_id", None)))
    except ApiV2Error as exc:
        from . import unstarted
        if (exc.code not in (carried.CHECK_FAILED, "record_file_unreadable")
                or not (removing or unstarted.removal_read(request))):
            raise
        return project  # no import, move or transfer can start on this exception
    if read_only:
        return project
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


def unlinked_inspections(request, project):
    """Recovery quarantines receipts whose installation job cannot be verified."""
    state = getattr(getattr(request, "app", None), "state", None)
    return getattr(state, "unlinked_inspections", {}).get(project["project_dir"], ())


def _project_view(project: dict, state: dict, actor=None, *, request=None, detector_evaluation=None, brief=False) -> dict:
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
    cover = min((item for item in photos.items() if not item[1].get("inputIssue")),
                key=lambda item: item[1]["added_at"], default=None)
    roles = _brief_roles(project, state) if brief else _roles(project, state, detector_evaluation=detector_evaluation)
    if missing := unlinked_inspections(request, project):
        roles["unlinkedInspections"] = len(missing)
    if project["task"] == "classification" and store.normal_names(state) == []:
        # Only older projects without an explicit role still infer good classes
        # from their names. Empty labels never reach the training engine.
        from .verdict import project_normal_classes
        populated = (set(state["photoLabels"]) if not photos and state.get("photoLabels") is not None else
                     {photo["label"] for photo in photos.values() if photo.get("label")})
        roles["legacyNormalLabels"] = sorted(project_normal_classes(populated, state))
    blocked = [mid for mid, entry in trainings if entry.get("inputFormatBlocked") and not entry.get("deletedAt")]
    if blocked:
        roles["blockedModelIds"] = blocked
    if "passesBeforeTightening" in state:
        from .access import role
        if role(state, actor) in ("admin", "manager"):
            roles["passesBeforeTightening"] = state["passesBeforeTightening"]
    return {"supportsEvaluationPolling": True, "access": effective_access(state, actor), "id": project["id"], "name": project["name"], "task": project["task"], "directionEnabled": state.get("directionEnabled", False), "variant": state.get("variant"),
            "sample": bool(sample_owner(project)),
            "createdBy": state.get("created_by"), "createdAt": project.get("created_at"), "resume": resume, "photoCount": len(photos), "labels": labels,
            "latestJob": ({"id": latest[0], "kind": "training", "createdBy": latest[1].get("created_by"), "state": latest[1].get("last_state"), "searchId": latest_search, "validationOnly": bool(latest[1].get("validationOnly"))} if latest else None),
            "latestSearchId": max(((j["created_at"], jid) for jid, j in state["jobs"].items() if j["kind"] == "search"), default=(None, None))[1],
            "latestPrelabelJobId": max(((j["created_at"], jid) for jid, j in state["jobs"].items()
                                        if j["kind"] == "prelabel"), default=(None, None))[1],
            "activeModelId": active_model(project, state),
            "modelFilesChangedAt": model_binding.changed_at(state),
            "latestModelId": latest_model,
            # Count completed trainings for history, including deleted and validation-only models.
            "modelCount": sum(job.get("last_state") == "done" for _, job in trainings),
            "latestAutoModelId": latest_model if latest_model and any(j.get("automatic") and j.get("selectedModelId") == latest_model for j in state["jobs"].values()) else None,
            "coverUrl": _thumbnail_url(project, cover[0]) if cover else None,
            "lastTraining": training_history.visible_run(training_history.latest(project, state), actor),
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


def _unread_policy(state):
    """The permission by an evaluation that cannot be read: automatic pass stays held, and no number is given."""
    threshold = store.review_threshold(state)
    return dict(threshold=threshold, effectiveThreshold=threshold, effectiveDefectThreshold=threshold,
                reason="model_evidence_unavailable", reviewAllNormal=True,
                missRateUpper95=None, missRateTarget=store.miss_rate_target(state), autoOkOverride=None)


def has_evaluation(state):
    """Does a finished training keep results that a first good label would give a meaning?"""
    return any(job["kind"] == "training" and job.get("last_state") == "done" and not job.get("deletedAt")
               for job in state.get("jobs", {}).values())


def _brief_roles(project, state):
    """The settings alone. A model whose permission nobody computed is one of which it is not known."""
    roles = {"normalLabel": store.normal_label(state)}
    if active_model(project, state) or _latest_model(state):
        roles["automaticPassState"] = "unknown"
    return roles


def _roles(project: dict, state: dict, *, detector_evaluation=None) -> dict:
    """Project-level controls describe the operating model or, before designation, the latest selected model.

    A model without ``validationPolicy`` has ``automaticPassState`` instead: "unknown" while its first job evaluates it,
    "held" when its evaluation failed. No page takes either for a model that may pass."""
    roles = {"normalLabel": store.normal_label(state), "reviewThreshold": store.review_threshold(state)}
    if project["task"] in ("classification", "anomaly", "detection", "segmentation"):
        roles["missRateTarget"] = store.miss_rate_target(state)
    if project["task"] in ("classification", "anomaly"):
        roles["targetReviewShare"] = state.get("targetReviewShare", .10)
    active = active_model(project, state)
    model_id = active or _latest_model(state)
    if model_id and model_description.unreadable(project, model_id):
        return dict(roles, automaticPassState="held", validationPolicy=_unread_policy(state))
    if model_id and state["jobs"][model_id].get("inputFormatBlocked"):
        model_id = None
    if project["task"] == "anomaly":
        roles["reviewThreshold"] = state.get("review_threshold")
        if model_id:
            try:
                with evaluation_jobs.only_looking():
                    # With this state: default_review_threshold asks for the project without its stored override.
                    facts = missed_evidence.or_unknown(project, model_id, lambda: _anomaly_data(project, model_id, state)[2])
                    facts = facts or _unread_policy(state)
                roles.update(reviewThreshold=facts["threshold"],validationPolicy=facts)
            except NotKnownYet as pending:
                roles["automaticPassState"] = "held" if pending.failed else "unknown"
                # Search has already calibrated the threshold on validation.
                # Reading it starts no job and gives no test evidence.
                try:
                    validation = stored_results.file(project, model_id, "validation-only.json")
                    if validation:
                        saved = stored_results.described(project, model_id, "patchcore-input.json")
                        roles["reviewThreshold"] = anomaly.assessment(
                            validation, state, model_id, saved.get("targetReviewShare"),
                            require_release=saved.get("anomalyPolicyVersion") == 3)["threshold"]
                except stored_results.Unread:
                    roles["automaticPassState"] = "held"
            except ApiV2Error as exc:
                if exc.code not in ("photo_integrity", "manifest_integrity", model_binding.REASON):
                    raise  # no evaluation, so no policy: the results page of the model says which photo it is
                roles["automaticPassState"] = "held"
    if project["task"] == "classification":
        # A cleared role already has a revision in older projects. An explicit null can also
        # precede the first role, when there is no earlier decision to invalidate.
        if state.get("normalLabelRequired"):
            roles["normalLabelRequired"] = True
        roles["normalLabelCleared"] = not roles["normalLabel"] and not state.get("normalLabelRequired") and bool(
            state.get("normalRevision") or state.get("normalLabelCleared"))
        if model_id:
            from backend.engine.getitune_runtime import classifier
            from .inspection import classification_mode
            model = classifier(model_id, Path(project["models_dir"]))
            roles["classificationMode"] = classification_mode(project, model_id, state, meta=getattr(model, "metadata", None))
            policy = missed_evidence.or_unknown(project, model_id, lambda: _field_policy(project, model_id, model, state),
                                                _unread_policy(state))
            if policy:
                roles.update(reviewThreshold=policy["effectiveThreshold"], validationPolicy=policy)
    if project["task"] in ("detection", "segmentation"):
        if model_id:
            from . import localization_gate
            # A threshold edit already checked the selected evaluation under this project lock.
            try:
                with evaluation_jobs.only_looking():
                    gate = (localization_gate.current(project, model_id, state) if detector_evaluation is None
                            else localization_gate.policy(project, model_id, state, detector_evaluation))
                roles["validationPolicy"] = dict(gate, modelId=model_id)
            except NotKnownYet:
                roles["automaticPassState"] = "unknown"
                gate = localization_gate.policy(project, model_id, state, {})   # for its threshold only
            if project["task"] == "detection":
                roles["reviewThreshold"] = gate["threshold"]
    if active and (policy := roles.get("validationPolicy")):
        from . import designation
        criterion = designation.operating_criterion(project, state, active)
        roles["validationPolicy"] = designation.describe_field_policy(policy, criterion)
    if roles.get("validationPolicy") and state.get(inspection_region.KEY):
        roles["validationPolicy"]["regionRevision"] = inspection_region.revision(state)
    if facts := roles.get("validationPolicy"):
        roles["validationPolicy"] = release_answers.public(dict(facts, releaseRevision=_release_revision(state, facts)))
    return roles


def default_review_threshold(project, state, changes=None, *, detector_evaluation=None):
    """The threshold that a reset leaves in force, for every task: what the project shows once the override is gone, under
    the other values of the same request. None: nothing decides it yet (an anomaly project without a trained model).
    The refusal of a looser reset, the assistant's card and the page (``defaultReviewThreshold``) all take it from here.
    ``detector_evaluation``: the evaluation of a detector that was read already; the default does not depend on it."""
    state = dict(state, review_threshold=None)
    for key in ("missRateTarget", "targetReviewShare"):
        if key in (changes or {}):
            state[key] = changes[key] if changes[key] is not None else {"missRateTarget": .05, "targetReviewShare": .10}[key]
    if "normalLabel" in (changes or {}):
        state.update(normal_label=changes["normalLabel"], explicit_roles=True, normal_aliases=[])
    return _roles(project, state, detector_evaluation=detector_evaluation or {})["reviewThreshold"]


def _thumbnail_url(project: dict, photo_id: str) -> str:
    return f"/api/v2/projects/{project['id']}/photos/{photo_id}/thumbnail"


# ---------------------------------------------------------------- projects

LIST_COMPUTE_SECONDS, LIST_WAIT_SECONDS = 1.2, 1.5   # as in ``home_summary``
LATE_SECONDS = 4.   # the same for a project without what its model may pass (``_late_card``)
PARTITIONS_WAIT = .25


def _arrange(project, db):
    """Finish the splits that an import left open, for the next reader too. The list does not wait for whoever works in the
    project: none of what it says depends on a split."""
    lock = store.project_lock(project)
    if photo_pages.metadata(db)[0].get("partitionsPending") and lock.acquire(
            timeout=record_wait.seconds(store.v2_dir(project), PARTITIONS_WAIT)):
        try:
            photo_pages.finish_partitions(db, project, photo_pages.metadata(db)[0])
            db.commit()
        finally:
            lock.release()


def _list_card(request, project, actor, *, brief=False):
    """No model needs a photo-level policy check before the first training. ``brief``: the page has no time left. The project
    is in the list with its name, its kind and who may do what; what its model may pass is said to be unknown. So is a project
    whose records are being compared after an upgrade: nothing passes in it until then, and its own pages say how far it is."""
    from . import carried
    from .access import role

    if carried.checking(project):
        brief = True
        shared_cards.not_kept()
    with photo_pages.connection(project) as db:
        if not brief:
            _arrange(project, db)
        db.execute("begin")
        settings, counts = photo_pages.metadata(db)
        if not role(settings, actor):
            return None
        if settings.get("partitionsPending"):   # somebody worked in the project: the next list tries again
            shared_cards.not_kept()
        jobs = photo_pages.records(db, "jobs")
        full = not brief and (any(job["kind"] == "training" for job in jobs.values()) or settings.get("photoLabels") is None)
        if full:
            state = dict(settings, photos=photo_pages.records(db, "photos"), jobs=jobs)
        else:
            # Keep the first usable photo in catalogue order when addition times tie.
            cover = db.execute("""SELECT id FROM photos WHERE coalesce(json_extract(body,'$.inputIssue'), '') = ''
                                  ORDER BY added,rowid LIMIT 1""").fetchone()
            state = dict(store.without_photos(settings, counts), jobs=jobs)
    if any(job.get("last_state") in ("queued", "running", "stopping") for job in jobs.values()):
        shared_cards.not_kept()
    view = _project_view(project, state, actor, request=request, brief=brief)
    if listed_files.waits():
        shared_cards.not_kept()
    if full:
        return view
    return dict(view, photoCount=counts["total"], coverUrl=_thumbnail_url(project, cover[0]) if cover else None)


@router.get("/projects", responses=output.json_response(output.ProjectListResponse), openapi_extra=policy('read'))
def list_projects(request: Request, limit: Limit = 100, offset: Offset = 0):
    from fastapi.encoders import jsonable_encoder
    from fastapi.responses import JSONResponse

    return shared_cards.one_answer(request, ("projects", limit, offset), LIST_WAIT_SECONDS,
                                   lambda: _listed_projects(request, limit, offset), ahead=True,
                                   render=lambda value: JSONResponse(jsonable_encoder(value)).body)


def _late_card(page, request, project, actor):
    """The project without what its model may pass, for a page that has no time left. Kept as every other answer of a project is,
    so that the pages which come while the projects are computed for the first time do not open all of them again and again."""
    read = lambda: _list_card(request, project, actor, brief=True)
    try:
        return page.ask(project, read)[0]
    except shared_cards.NotInTime:
        return page.alone(project, read)


def _listed_projects(request, limit, offset):
    from . import unstarted
    rows, seen = [], []
    actor = getattr(request.state, "team_actor", None)
    page, late = shared_cards.Page(request, "projects", LIST_COMPUTE_SECONDS, LIST_WAIT_SECONDS), None
    for project in islice(visible_projects(request), offset, None):
        try:
            try:
                view, _, at = page.figures(project, lambda project: _list_card(request, project, actor))
                if at:
                    view = dict(view, readAt=at)
            except shared_cards.NotInTime:
                late = late or shared_cards.Page(request, "projects without their models", LATE_SECONDS, LATE_SECONDS)
                late.patient = True   # it does not stand behind the projects that are computed in full
                view = _late_card(late, request, project, actor)
            if view:
                rows.append(view)
                seen.append(project)
        except (*unstarted.UNREADABLE, OSError, shared_cards.NotInTime) as exc:
            unstarted.say(store.v2_dir(project), "The project list goes on without a project", exc)
            unstarted.leave_out(request, project)
        if len(rows) == limit:
            break
    return {"items": rows, "stoppedProjects": unstarted.listed(request, seen)}


@router.post("/projects", status_code=201, responses=output.json_response(output.ProjectResponse, 201), openapi_extra=policy('write', CreateProjectBody))
async def create_project(request: Request):
    body = await _body(request, CreateProjectBody)
    number = one_press.number(request, "project")
    return await run_in_threadpool(_publish_project, request, body, number)


def _publish_project(request, body, number):
    from backend.api.routes_project import _load_project_unfenced
    from .access import effective_access, role
    from itertools import chain
    prefix = number[:8] if number else None
    with one_press.admission(prefix):
        if number:
            root = Path(request.app.state.project_dir).resolve()
            # Only a collision needs a second suffix. Neither lookup depends on the displayed name.
            for path in chain(root.glob(f"*-{prefix}"), root.glob(f"*-{prefix}-????????")):
                if path.name.startswith(".deleted-") or path.is_symlink() or not store.is_v2_project(path):
                    continue
                project = _load_project_unfenced(path)
                state, _ = store.metadata(project)
                receipt = state.get("creationReceipt") or {}
                if receipt.get("requestDigest") != number:
                    continue
                actor = getattr(request.state, "team_actor", None)
                if not role(state, actor):
                    raise not_found("프로젝트")
                one_press.check(receipt.get("inputDigest"), one_press.digest(body.model_dump(exclude_unset=True)))
                return dict(receipt["result"], access=effective_access(state, actor), idempotentReplay=True)
            from .project_removal import made_and_deleted
            if made_and_deleted(root, number, request.app.state.context_registry):
                raise one_press.deleted("프로젝트")
        return _publish_new(request, body, number)


def _publish_new(request, body, number):
    name = body.name.strip()
    if not name:
        raise ApiV2Error(422, "invalid_request", "프로젝트 이름을 입력하십시오.")
    store.require_target_within_default(body.missRateTarget)
    from .task_availability import unavailable_reason
    if reason := unavailable_reason(body.task):
        raise ApiV2Error(409, "task_engine_unavailable", reason)
    normal = store.clean_label(body.normalLabel) if body.normalLabel else None  # validated before anything exists
    from tempfile import TemporaryDirectory
    from backend.api.routes_project import _write_json
    root = Path(request.app.state.project_dir).resolve()
    with TemporaryDirectory(prefix=".creating-", dir=root) as staging:
        project = _create_project(request, name, body.task, staging_root=Path(staging),
                                  team_default_role=body.teamDefaultRole, number=number)
        result = _initialize_project(request, project, body, normal)
        path = Path(project["project_dir"])
        published = root / path.name
        for key in ("dataset_dir", "models_dir", "reports_dir", "annotations_dir"):
            project[key] = str(published / Path(project[key]).relative_to(path))
        project["project_dir"] = str(published)
        _write_json(path / "project.json", project)
        request.app.state.context_registry.register_project(project)
        path.rename(published)
    return result or _project_view(project, store.read_state(project), getattr(request.state, "team_actor", None))


def _initialize_project(request, project, body, normal):
    with store.transaction(project) as state:
        state["directionEnabled"] = body.directionEnabled
        state["created_by"] = getattr(request.state, "team_actor", {}).get("username", "process-token")
        state["variant"] = body.variant
        if body.task == "anomaly":
            from .field_evidence import DEFAULT_GOOD_ONLY_MODE
            state["goodOnlyStartingMode"] = DEFAULT_GOOD_ONLY_MODE
            state["labels"] = ["good","defect"]
        # At creation no label exists yet: the role applies when a label of that name (any case) arrives.
        store.set_normal_label(state, normal)
        if body.task == "classification":
            state["explicit_roles"] = store.explicit_roles(state) or "normalLabel" in body.model_fields_set
            if "normalLabel" in body.model_fields_set:
                if normal is None:
                    state["normalLabelCleared"] = True
                from .access import audit
                audit(state, request, "policy_target_changed", field="normalLabel", previous=None, value=normal)
        state["review_threshold"] = body.reviewThreshold
        if body.missRateTarget is not None:
            state["missRateTarget"] = body.missRateTarget
        if body.targetReviewShare is not None:
            state["targetReviewShare"] = body.targetReviewShare
        if number := one_press.number(request, "project"):
            # A later retry must not read a catalogue that may have grown to millions of photos.
            result = _project_view(project, state, getattr(request.state, "team_actor", None))
            state["creationReceipt"] = dict(requestDigest=number,
                                            inputDigest=one_press.digest(body.model_dump(exclude_unset=True)),
                                            result={k: v for k, v in result.items() if k != "access"})
            return result


def _create_project(request: Request, name: str, task: str, *, staging_root: Path | None = None,
                    team_default_role: DefaultRole = "viewer", number=None) -> dict:
    """Like /api/project/create, but never activates the project as the process-global current project."""
    from backend.api.routes_project import ProjectConfigResponse, _write_json
    from backend.engine.project_labelsets import load_labelsets
    root = staging_root or Path(request.app.state.project_dir).resolve()
    project_id = uuid.uuid4().hex[:8]
    slug = re.sub(r"[^\w-]+", "_", name.lower(), flags=re.UNICODE).strip("_")[:40]
    if number:
        published = Path(request.app.state.project_dir).resolve()
        if any(published.glob(f"*-{number[:8]}")):
            slug = f"{slug or 'project'}-{number[:8]}"
            while any(published.glob(f"*-{project_id}")):
                project_id = uuid.uuid4().hex[:8]
        else:
            project_id = number[:8]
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
    store.init_project(project, team_default_role=team_default_role)
    if staging_root is None:
        request.app.state.context_registry.register_project(project)
    return project


class StartCheck(BaseModel):
    """Whether the project's inspections are being read again after an upgrade or a restore, and how far
    (inspections, or the unit named by recount). While it runs every other request of the project answers 503
    ``upgrade_check_running``."""
    running: bool
    done: int | None = None
    total: int | None = None
    recount: str | None = None


@router.get("/projects/{project_id}/start-check", response_model_exclude_unset=True, openapi_extra=policy('direct'))
def project_start_check(project_id: str, request: Request) -> StartCheck:
    # Not through ``_project``: this is the one request of the project that answers during the check.
    project = getattr(request.state, "scoped_project", None)
    if project is None or project.get("id") != project_id or not store.is_v2_project(Path(project["project_dir"])):
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    from . import carried
    state = carried.checking(project)
    return dict(running=bool(state), **(state or dict(done=None, total=None)))


@router.get("/projects/{project_id}", responses=output.json_response(output.ProjectResponse), openapi_extra=policy('read'))
def get_project(project_id: str, request: Request, response: Response, latestInputs: bool = False):
    project = _project(request)
    preview = request.headers.get("x-mv-approval-preview") == "1"
    if not preview:
        _finalize_imports(request, project)
    with store.project_lock(project):
        state = store.preview_state(project) if preview else store.read_state(project)
        view = _project_view(project, state, getattr(request.state, "team_actor", None), request=request)
        used = view["activeModelId"] or view["latestModelId"]
        compare = view["latestModelId"] if latestInputs else used
        view["inputChanges"] = model_manifests.changes(project, state, compare)
        if compare != used:
            for change in view["inputChanges"]:
                change["active"] = change["modelId"] == used
        view["defaultReviewThreshold"] = (view["reviewThreshold"] if state.get("review_threshold") is None else
                                          default_review_threshold(project, state))
        view["lastTraining"] = training_history.with_retry_settings(
            view["lastTraining"], state["jobs"], view["access"]["actions"])
        response.headers["etag"] = _policy_revision(state)
        if preview:
            response.headers["x-mv-policy-review"] = response.headers["etag"]
            response.headers["etag"] = approval_revision.revision(state)
        return view


def _approval_revision(state):
    return '"' + hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest() + '"'


def _policy_revision(state):
    settings = {key: state.get(key) for key in ("normal_label", "normalRevision", "review_threshold",
                                                  "targetReviewShare", "missRateTarget", "autoOkOverride", "activeModelId",
                                                  "autoPassException", "passRuleRevision", inspection_region.KEY)}
    # Every creation, renaming and deletion of a label (photo_pages). A good-label answer names a label by its text,
    # so it is only valid for the labels that were on the screen.
    if state.get("labelRevision"):
        settings["labelRevision"] = state["labelRevision"]
    # Importing the first label materializes an empty alias list without changing the role.
    settings["normal_aliases"] = state.get("normal_aliases", [])
    settings["explicitRoles"] = store.explicit_roles(state)
    if state.get("normalLabelCleared"):
        settings["normalLabelCleared"] = True
    if state.get("normalLabelRequired"):
        settings["normalLabelRequired"] = True
    settings["completedModels"] = sorted(jid for jid, job in state["jobs"].items()
                                         if job["kind"] == "training" and job.get("last_state") == "done")
    return _approval_revision(settings)


def _release_revision(state, facts):
    """Bind a pass exception to the rule, decision history and evidence in its confirmation."""
    controls = {key: state.get(key) for key in
                ("autoPassMinimumDefects", "autoPassException", "goodOnlyStartingMode",
                 "fieldAuditPercent", "fieldPendingHours", "secondCheckPercent")}
    config = facts.get("fieldConfig") or {}
    evidence = {key: facts.get(key) for key in
                ("reason", "missRateTarget", "independentDefects", "independentMisses",
                 "missRateUpper95", "additionalZeroMissDefectsNeeded", "autoOkOverride")}
    evidence.update(validationDefects=config.get("validationDefects"),
                    validationMisses=config.get("validationMisses"),
                    fieldChange=(facts.get("fieldEvidence") or {}).get("lastChange"))
    # A grant followed by revocation can restore exactly the same settings.
    version = _approval_revision(dict(policy=_policy_revision(state), controls=controls, evidence=evidence,
                                      changes=len(state.get("autoOkHistory", [])),
                                      decisions=len(state.get("passCriterionHistory", []))))
    return '"release-' + version[1:]


def project_change_revision(revision, name):
    # The name is stored in project.json, outside the state covered by the approval ETag.
    return approval_revision.with_name(revision, name)


def _check_approval_revision(request, state):
    expected = request.headers.get("if-match")
    if expected and expected != (current := approval_revision.revision(state)):
        raise ApiV2Error(412, "revision_changed", approval_revision.message(approval_revision.changed(expected, current)))


def _approved_state(request, project, *, few=False):
    """The state a change starts from, for a caller that holds the project lock. The approval is compared first: a
    refusal finishes nothing that an import left open."""
    if request.headers.get("if-match"):
        _check_approval_revision(request, store.preview_state(project))
    return store.read_state(project, few=few)


@router.patch("/projects/{project_id}", responses=output.json_response(output.ProjectResponse), openapi_extra=policy('write', ProjectPatchBody))
async def patch_project(project_id: str, request: Request, response: Response):
    """``{"name"?, "variant"?}``. ``variant`` is free text the server keeps and returns unchanged (the frontend's
    좋음/나쁨 versus 종류); ``null`` clears it."""
    project = _project(request)
    body = await _body(request, ConfirmedProjectPatch)
    return await run_in_threadpool(_patch_project, request, project, body, response)


def _refuse_looser_than_training(project, state, value):
    """A classification model with a training cutoff accepts only a stricter (higher) project cutoff."""
    model_id = active_model(project, state) or _latest_model(state)
    if not model_id or state["jobs"][model_id].get("inputFormatBlocked"):
        return
    from backend.engine.getitune_runtime import classifier
    model = classifier(model_id, Path(project["models_dir"]))
    cutoff = ((model.metadata.get("passGate") or {}).get("cutoff") if model else None)
    if cutoff is not None and value < cutoff:
        raise ApiV2Error(422, "looser_than_training",
                         "학습에서 정한 판정 기준보다 느슨한 기준은 저장할 수 없습니다. 같거나 더 엄격한 값을 고르십시오.",
                         details={"trainingThreshold": cutoff})


LOOSER_RULE = "지금보다 합격이 쉬워지는 판정 기준은 저장할 수 없습니다. 지금과 같거나 더 엄격한 값을 고르십시오."
LOOSER_RESET = "기본값은 지금 기준보다 합격이 쉬워 되돌릴 수 없습니다. 지금과 같거나 더 엄격한 값을 고르십시오."


def loosens_pass_rule(project, state, changes, *, detector_evaluation=None):
    """Does the ``reviewThreshold`` of a project change make a pass easier than the threshold in force? The stored one
    counts, else the default in force; None in ``changes`` is a reset to the default."""
    from .verdict import looser_threshold
    now, proposed = state.get("review_threshold"), changes["reviewThreshold"]
    if now is None and proposed is None:
        return False
    if now is None:
        now = default_review_threshold(project, state, detector_evaluation=detector_evaluation)
    if proposed is None:
        proposed = default_review_threshold(project, state, changes, detector_evaluation=detector_evaluation)
        if proposed is None:
            return True   # nobody can say that it is as strict as the stored value
    return looser_threshold(project["task"], now, proposed)


def check_pass_rule(project, state, changes, *, detector_evaluation=None):
    """Refuse a ``reviewThreshold`` that the project cannot take. No project change makes a pass easier for
    classification and detection, whoever sends it: the pages offer none. The results of an anomaly or a segmentation
    model are where a person sets the rule in both directions, with the counts on the stored results in front of them."""
    if project["task"] == "classification" and changes["reviewThreshold"] is not None:
        _refuse_looser_than_training(project, state, changes["reviewThreshold"])
    if project["task"] in ("classification", "detection") and loosens_pass_rule(
            project, state, changes, detector_evaluation=detector_evaluation):
        raise ApiV2Error(422, "looser_pass_rule", LOOSER_RESET if changes["reviewThreshold"] is None else LOOSER_RULE)


def changed_settings(project, state, body):
    """``body`` without the values that equal the stored ones, as the settings page sends a change: only what differs.
    Compared with what is stored, not with what is shown: a looser target of an earlier version is shown as the default."""
    from backend.api import routes_project as projects

    def same(key, value):
        if key == "name":
            return (value or "").strip() == projects._load_project(Path(project["project_dir"]))["name"]
        if key in ("missRateTarget", "targetReviewShare"):
            default = {"missRateTarget": .05, "targetReviewShare": .10}[key]
            return state.get(key, default) == (default if value is None else value)
        if key == "directionEnabled":
            return value is not None and value == state.get("directionEnabled", False)
        if key == "reviewThreshold":
            return value == state.get("review_threshold")
        if key == "normalLabel":
            now = state.get("normal_label")
            if not store.explicit_roles(state):
                return False
            if value is None:   # the page also notes that the label was taken away
                return now is None and bool(state.get("normalRevision") or state.get("normalLabelCleared"))
            try:
                return now is not None and store.find_label(state, store.clean_label(value)) == now
            except ApiV2Error:
                return False   # the change itself says what is wrong with the label
        if key == "fieldSettings" and value:
            # The page sends the three together when one of them differs, so they stay or go together.
            now = field_settings.snapshot(state).model_dump()
            return all(now[field] == value[field] for field in value.keys() - {"expected"})
        return False
    return {key: value for key, value in body.items() if not same(key, value)}


def _existing_label(state, label):
    store.distinct_labels(store.all_labels(state))
    found = store.canonical_label(state, store.clean_label(label))
    if found not in store.all_labels(state):
        raise not_found("이름표")
    return found


def _detection_threshold_previews(request, project, state, threshold):
    """Finish fallible evaluation and validation before either the name or the rule changes."""
    from .localization_gate import sufficient_localization, validation_part, weaker_counts
    from .verdict import detection_validation_policy

    model_id = active_model(project, state) or _latest_model(state, kind=project_model_kind(project))
    if not model_id:
        return None, None
    root = Path(project["models_dir"]) / model_id
    try:
        if (root / "patch.onnx").is_file():
            value = model_description.require(project, model_id)["threshold"]
            return {}, {held: dict(suspendOK=True, threshold=value) for held in (True, False)}

        measured = _evaluate(request, project, model_id, threshold)
        evaluation = validation_part(measured)
        rows = evaluation["validationScores"]
        default = evaluation["defaultThreshold"]
        effective = default if threshold is None else threshold
        if (type(default) not in (float, int) or not 0 <= default <= 1
                or evaluation.get("confidenceThreshold", effective) != effective
                or evaluation.get("totalPhotos", len(rows)) != len(rows)
                or any(type(defect) is not bool or any(
                    n is not None and (type(n) not in (float, int) or not 0 <= n <= 1)
                    for n in (score, limit)) for defect, score, limit in rows)):
            raise ValueError("invalid validation scores")
        counts = weaker_counts(measured)
        sufficient_localization(counts)
        # The final suspension state includes revocation of any prior exception and fresh field evidence.
        previews = {held: detection_validation_policy(rows, threshold, suspend=held, default=default)
                    for held in (True, False)}
        return measured, previews
    except ApiV2Error as exc:
        if exc.code not in ("engine_error", "evaluation_not_made"):
            raise
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError):
        pass
    raise ApiV2Error(502, "threshold_evaluation_failed",
                     "새 기준으로 검증 결과를 확인할 수 없어 변경 사항을 저장하지 않았습니다. "
                     "모델의 평가 자료와 서버 저장 공간, 쓰기 권한을 확인하십시오.")


@missed_evidence.reads_first
def _patch_project(request: Request, project: dict, body: "ProjectPatchBody", response: Response) -> dict:
    from backend.api import routes_project as projects
    from . import label_requests
    fields = body.model_fields_set
    confirmed = getattr(body, "unsettledMisses", None)
    previous_target = None
    with store.project_lock(project):
        from .access import PATCH_MANAGED_FIELDS, audit, require_action, role
        if fields & PATCH_MANAGED_FIELDS:
            require_action(role(store.metadata(project)[0], getattr(request.state, "team_actor", None)), "manage")
        # After the permission check, so a member is told "not allowed" rather than how loose a target may be.
        if "missRateTarget" in fields:
            store.require_target_within_default(body.missRateTarget)
        if "fieldSettings" in fields:
            # Never commit a separate name change before a combined criteria edit is checked.
            if body.fieldSettings is None or fields - {"missRateTarget", "targetReviewShare", "fieldSettings"}:
                raise ApiV2Error(422, "invalid_request", "표본 설정은 자동 합격 목표와만 함께 저장할 수 있습니다.")
            if not request.headers.get("if-match") or body.fieldSettings.expected is None:
                raise ApiV2Error(409, "revision_required", "현재 자동 합격 기준을 다시 불러온 뒤 저장하십시오.")
        reviewed = request.headers.get("x-mv-project-review")
        if fields & {"normalLabel", "reviewThreshold", "targetReviewShare", "missRateTarget", "fieldSettings"}:
            expected = request.headers.get("if-match")
            # The assistant's approval names the reviewed project in its own header, checked below.
            if "normalLabel" in fields and not expected and reviewed is None:
                raise ApiV2Error(409, "revision_required", "이름표를 다시 불러온 뒤 양품 이름표를 정하십시오.")
            if expected and expected != _policy_revision(store.preview_state(project)):
                raise ApiV2Error(409, "policy_changed", "프로젝트 설정이 변경되었습니다. 다시 확인하십시오.")
        if reviewed is not None:
            current_name = projects._load_project(Path(project["project_dir"]))["name"]
            if reviewed != (current := project_change_revision(approval_revision.revision(store.preview_state(project)), current_name)):
                raise ApiV2Error(412, "revision_changed", approval_revision.message(approval_revision.changed(reviewed, current)))
        # Before the name, which is stored in a file of its own.
        store.require_approved(project)
        if fields & {"name", "directionEnabled", "variant"}:
            meta = store.metadata(project)[0]
            actual = {"directionEnabled": meta.get("directionEnabled", False), "variant": meta.get("variant")}
            if "name" in fields:
                actual["name"] = projects._load_project(Path(project["project_dir"]))["name"]
                project["name"] = actual["name"]
            fields = fields.copy()
            for key, value in actual.items():
                if key not in fields:
                    continue
                guard = "expected" + key[0].upper() + key[1:]
                wanted = body.name.strip() if key == "name" and body.name else getattr(body, key)
                if wanted == value:
                    fields.discard(key)
                elif guard in fields and getattr(body, guard) != value:
                    raise ApiV2Error(409, "project_setting_changed", "프로젝트 정보가 바뀌었으니 현재 값을 다시 확인하십시오.",
                                     details=actual)
        detector_evaluation = previews = None
        if project["task"] == "detection" and "reviewThreshold" in fields:
            detector_evaluation, previews = _detection_threshold_previews(
                request, project, store.read_state(project), body.reviewThreshold)
        if "reviewThreshold" in fields:
            # Under the lock that is held until the change is stored, and before the name, which is stored first.
            check_pass_rule(project, store.read_state(project), body.model_dump(include=fields), detector_evaluation=detector_evaluation)
        if "name" in fields and body.name is not None:
            name = body.name.strip()
            if not name:
                raise ApiV2Error(422, "invalid_request", "프로젝트 이름을 입력하십시오.")
            # The project name lives in a separate file. Validate the policy part before
            # replacing it and recheck against the transaction's own state below.
            if "normalLabel" in fields:
                current = store.read_state(project)
                missed_evidence.require_read(project, current)
                if body.normalLabel is None:
                    missed_evidence.require_all_read(project, current)
                else:
                    label_requests.refuse_good_class(project, current, _existing_label(current, body.normalLabel), confirmed, keep=False)
                    # Not after the new name is written: the act may start again.
                    store.set_normal_label(current, _existing_label(current, body.normalLabel))
                    missed_evidence.require_read(project, current)
            with projects._project_context_mutation(project) as fresh:
                if reviewed is not None and current_name != fresh["name"]:
                    raise ApiV2Error(412, "revision_changed", approval_revision.message([approval_revision.NAME[1]]))
                if "expectedName" in fields and body.expectedName != fresh["name"] and name != fresh["name"]:
                    raise ApiV2Error(409, "project_setting_changed", "프로젝트 정보가 바뀌었으니 현재 값을 다시 확인하십시오.",
                                     details={"name": fresh["name"]})
                fresh["name"] = name
                fresh["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                validated = projects.ProjectConfigResponse.model_validate(fresh).model_dump()
                projects._write_json(Path(validated["project_dir"]) / "project.json", validated)
            project.update(validated)
            request.state.scoped_project = project
        if fields - {"name"}:
            with store.transaction(project) as state:
                if body.fieldSettings is not None:
                    field_settings.apply(state, request, body.fieldSettings, project=project)
                if "directionEnabled" in fields:
                    state["directionEnabled"] = body.directionEnabled
                if "variant" in fields:
                    # A change to presentation text alone must not change how classes are interpreted.
                    state.setdefault("explicit_roles", store.explicit_roles(state))
                    state["variant"] = body.variant
                if "normalLabel" in fields:
                    from .designation import _actor
                    previous_role = (state.get("normal_label"), store.explicit_roles(state))
                    missed_evidence.require_read(project, state)
                    if body.normalLabel is None:
                        missed_evidence.require_all_read(project, state)
                        label_requests.keep_all_found_misses(project, state)
                        store.set_normal_label(state, None, actor=_actor(request))
                        if not state.get("normalRevision"):
                            state["normalLabelCleared"] = True
                    else:
                        # Later the role names an existing label (any case), so a typo is refused, not stored.
                        chosen = _existing_label(state, body.normalLabel)
                        missed = label_requests.refuse_good_class(project, state, chosen, confirmed)
                        if missed:
                            audit(state, request, "good_label_with_missed_defects", label=chosen,
                                  previous=store.normal_label(state), unsettledMisses=len(missed),
                                  **({"photoIds": missed} if len(missed) <= 100 else {}))
                        store.set_normal_label(state, chosen, actor=_actor(request))
                        state.pop("normalLabelCleared", None)
                    state["explicit_roles"] = True
                    if previous_role != (state.get("normal_label"), True):
                        audit(state, request, "policy_target_changed", field="normalLabel",
                              previous=previous_role[0], value=state.get("normal_label"))
                    missed_evidence.require_read(project, state)
                rule_changed = False
                for field, default in (("missRateTarget", .05), ("targetReviewShare", .10)):
                    if field in fields:
                        previous = state.get(field, default)
                        value = getattr(body, field)
                        value = default if value is None else value
                        if previous != value:
                            rule_changed = True
                            audit(state, request, "policy_target_changed", field=field, previous=previous, value=value)
                if "missRateTarget" in fields:
                    previous_target = store.miss_rate_target(state)
                    state["missRateTarget"] = body.missRateTarget or .05
                if "targetReviewShare" in fields:
                    state["targetReviewShare"] = .10 if body.targetReviewShare is None else body.targetReviewShare
                if "reviewThreshold" in fields:
                    if state.get("review_threshold") != body.reviewThreshold:
                        rule_changed = True
                        audit(state, request, "policy_target_changed", field="reviewThreshold",
                              previous=state.get("review_threshold"), value=body.reviewThreshold)
                        from .designation import _actor
                        store.criterion_event(state, "threshold", _actor(request))
                    state["review_threshold"] = body.reviewThreshold  # null returns to the default
                if rule_changed:
                    from .designation import _actor
                    store.invalidate_pass_exceptions(
                        state, _actor(request), "판정 기준 또는 자동 합격 목표가 바뀌어 자동 합격 예외를 해제했습니다.")
                elif "missRateTarget" in fields:
                    # An explicit target save clears the model's early release, even if unchanged. An approved card sends
                    # no value that is stored already (``changed_settings``).
                    state.pop("autoOkOverride", None)
        if previous_target is not None:
            from . import field_evidence
            state = store.read_state(project)
            passed = field_evidence.change_target(project, state)
            if state["missRateTarget"] < previous_target:
                with store.transaction(project) as current:
                    current["passesBeforeTightening"] = passed
        # Return the settings revision for the exact saved view, before another editor can change it.
        state = store.read_state(project)
        view = _project_view(project, state, getattr(request.state, "team_actor", None),
                             request=request, detector_evaluation=detector_evaluation)
        response.headers["etag"] = _policy_revision(state)
        if previews is not None:
            held = (view.get("validationPolicy") or {}).get("reviewAllNormal", True)
            view["validationPolicy"] = previews[held is not False]
    if "reviewThreshold" in fields and (model_id := active_model(project, state)):
        from . import localization_gate
        view["inspectionRefusal"] = (localization_gate.inspection_refusal("detection", detector_evaluation)
                                     if detector_evaluation is not None else
                                     localization_gate.operating_refusal(project, model_id, state))
    return view


@router.delete("/projects/{project_id}", responses=output.json_response(output.ProjectDeleted), openapi_extra=policy('destructive'))
def delete_project(project_id: str, request: Request, expectedName: str | None = None,
                   expectedPhotos: int | None = None, expectedModels: int | None = None,
                   expectedHolds: str | None = None, expectedExcluded: int | None = None,
                   expectedUndeliveredCorrections: str | None = None, expectedCorrectionIds: str | None = None):
    """Deletes the project permanently: its whole folder (project.json, photos, unlabeled photos, trained models,
    evaluations, saved split, v2 state). Refused while a training job or an import runs (409), and while the old
    desktop renderer has this project open as its current project (409 project_open). Nothing is recoverable from
    the facade: there is no trash. Records outside the folder stay as metadata only (see docs/rebuild/api-v2.md)."""
    import shutil
    from backend.api.v2.inspection import protect_deletion
    from backend.api import routes_project as projects
    project = _project(request, removing=True)
    root = Path(request.app.state.project_dir).resolve()
    folder = Path(project["project_dir"]).resolve()
    if folder.parent != root or folder.is_symlink():
        raise ApiV2Error(409, "project_outside_root", "서버 프로젝트 폴더 밖에 있는 프로젝트는 여기서 지울 수 없습니다.")
    # The request that made it, sent again, waits until the deletion is recorded.
    number = (store.metadata(project)[0].get("creationReceipt") or {}).get("requestDigest")
    from .project_removal import counting_work
    with one_press.admission(number[:8] if number else None), store.project_lock(project), counting_work(project):
        from .access import require_action, role
        require_action(role(store.metadata(project)[0], getattr(request.state, "team_actor", None)), "manage")
        protect_deletion(project)
        if model_manifests.pinned(project):
            raise ApiV2Error(409,"project_busy","자료를 읽는 작업이 진행 중입니다.")
        _refuse_while_busy(request, project, "프로젝트를 지울")
        with projects._ACTIVATION_LOCK:
            current = getattr(request.app.state, "current_project", None)
            if current is not None and current.get("id") == project["id"]:
                raise ApiV2Error(409, "project_open", "기존 데스크톱 화면에서 열려 있는 프로젝트라 지울 수 없습니다.")
        # Read without storing anything: the project is refused or deleted, never changed first.
        state = store.preview_state(project)
        _check_approval_revision(request, state)
        from .project_removal import accepts_counts, check_summary, inventory, page_change, reviewed_removal, summary
        from .decision_records import corrections_on_removal, settle_removal
        corrections = corrections_on_removal(project, state)
        shown = summary(project, state, corrections)
        # Older pages only confirmed the other counts. They cannot approve losing
        # corrections. A card carries its own snapshot, checked by settle_removal.
        missing = expectedUndeliveredCorrections is None and reviewed_removal.get() is None
        legacy = any(value is not None for value in (expectedName, expectedPhotos, expectedModels, expectedExcluded, expectedHolds))
        unknown = corrections.count is None and (corrections.receiver is not False or corrections.lost_ledger)
        if (missing and (legacy and corrections.count != 0 or unknown)
                or not check_summary(shown, expectedHolds, expectedUndeliveredCorrections, expectedCorrectionIds)):
            raise ApiV2Error(409, "project_removal_changed", page_change(project, expectedHolds, corrections), details=shown)
        if (expectedName is not None and expectedName != shown["name"]
                or expectedPhotos is not None and expectedPhotos != shown["photos"]
                or expectedExcluded is not None and expectedExcluded != shown["excluded"]
                or expectedModels is not None and expectedModels != shown["models"]):
            raise ApiV2Error(409, "project_removal_changed", "삭제할 자료가 바뀌었으니 이름과 수량을 다시 확인하십시오.",
                             details=shown)
        project["name"] = shown["name"]
        removed = {"photos": shown["photos"], "excluded": shown["excluded"], "models": shown["models"],
                   "trainingRuns": sum(1 for job in state["jobs"].values() if job["kind"] == "training"),
                   "imports": sum(1 for job in state["jobs"].values() if job["kind"] == "import"),
                   "bytes": sum(size for _, size, _ in inventory(project))}
        # First an atomic rename to a hidden name, so a half-removed folder is never listed or opened as a project.
        tombstone = root / f".deleted-{project['id']}-{uuid.uuid4().hex[:8]}"
        from .inspection import actor
        from . import unstarted
        from .project_removal import guard_removal, write_record
        covered = settle_removal(project, removed, corrections, state=state)
        with guard_removal(project) as review:
            current = review.corrections if review else corrections_on_removal(project, state)
            final = summary(project, state, current, review=review)
            # The sender can acknowledge named corrections after the approval.
            # No new decision or revision may be lost during this step.
            if not set(current.revisions) <= covered or not accepts_counts(shown, final):
                raise ApiV2Error(409, "project_removal_changed", "삭제할 자료가 바뀌었습니다. 수량을 다시 확인하십시오.", details=final)
            work = final["secondChecks"], final["undecided"]
            holds = final["holds"]
            if holds:
                holds = {key: value for key, value in holds.items() if key not in ("secondChecks", "undecided", "correctionSet")}
                if holds["pictures"] is None:
                    holds = None
            parts = list(current.unreadable)
            if None in work:
                parts.append("두 번째 확인 대기 및 판정하지 않은 재검")
            removed.update(secondChecks=work[0], undecided=work[1], **current.fields())
            if parts:
                removed["unreadableParts"] = parts
            if number:   # Before the folder goes: a deletion that nobody can tell of later is not begun.
                try:
                    request.app.state.context_registry.request_deleted(number, project["id"])
                except (OSError, sqlite3.Error) as exc:
                    raise ApiV2Error(503, "storage_unavailable",
                                     "삭제 기록을 저장하지 못해 프로젝트를 지우지 않았습니다. 저장 공간을 확인한 뒤 다시 시도하십시오.") from exc
            os.replace(folder, tombstone)
        unstarted.removed(project)
        write_record(root, project, actor(request), removed, work, holds, request=number)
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


class ImportReservation(BaseModel):
    paths: list[str] = Field(default_factory=list, max_length=MAX_FILES)


@router.post("/projects/{project_id}/imports/reserve", status_code=201, responses=output.json_response(output.JobResponse, 201),
             openapi_extra=policy("write", ImportReservation))
def reserve_import(project_id: str, request: Request, body: ImportReservation | None = None):
    paths = [store.safe_relative_path(path).as_posix() for path in body.paths] if body else []
    return receiving.reserve(_project(request), paths, durable=True)


@router.post("/projects/{project_id}/imports", status_code=202, responses=output.json_response(output.JobResponse, 202), openapi_extra=policy('upload', upload='files'))
async def import_photos(project_id: str, request: Request, jobId: Optional[str] = None, expectedNormalLabel: str | None = None):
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
    jid = jobId or receiving.reserve(project, durable=True)["id"]
    try:
        receiving.advance(project, jid, "receiving", "waiting")
    except ApiV2Error as exc:
        if exc.status == 404 and receiving.interrupted(project, jid):
            raise ApiV2Error(409, "upload_interrupted", receiving.INTERRUPTED) from None
        raise
    try:
        result = await _receive_files(request, project, key, jid, expected_normal=expectedNormalLabel)
    except BaseException as exc:
        receiving.finish(project, jid, False, lost=isinstance(exc, asyncio.CancelledError)
                         or getattr(exc, "code", None) == "upload_interrupted")
        raise
    receiving.finish(project, jid, True)
    return result


async def _receive_files(request, project, key, jid, *, handler=None, expected_normal=None):
    from starlette.formparsers import MultiPartException
    from starlette.requests import ClientDisconnect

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
        if isinstance(exc, ClientDisconnect):
            raise ApiV2Error(409, "upload_interrupted", receiving.INTERRUPTED) from None
        if received_bytes > MAX_UPLOAD_BYTES:
            raise ApiV2Error(
                413, "too_large", "사진과 이름표, 전송 정보를 합친 묶음이 256 MiB를 넘습니다. 이름표와 함께 가져오는 큰 자료는 서버에 등록한 폴더로 가져오십시오.",
                details={"scope": "upload", "limitBytes": MAX_UPLOAD_BYTES},
            ) from None
        logging.getLogger(__name__).exception("Could not read uploaded photos")
        raise ApiV2Error(422, "invalid_request", "사진을 읽지 못했습니다. 사진을 확인한 뒤 다시 시도하십시오.") from exc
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
                                       None if label in (None, "") else str(label), key, jid, expected_normal=expected_normal)
    finally:
        await form.close()


def _importable_name(name: str) -> bool:
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
    return not name.startswith(".") and os.path.splitext(name)[1].lower() in SUPPORTED_IMAGE_EXTENSIONS


# Only the anomaly role is normalized. Keep the user's photo and classification names unchanged.
_ANOMALY_ROLES = {"ok": "good", "good": "good", "양품": "good", "ng": "defect", "defect": "defect", "불량": "defect"}


def _anomaly_role(name):
    return _ANOMALY_ROLES.get(unicodedata.normalize("NFC", name or "").casefold())


def _photo_roles(relative):
    # 상위 폴더 옆에 사진이 있거나 폴더가 여러 겹이어도 불량 표시를 잃지 않는다.
    return {role for part in relative.parts[:-1] if (role := _anomaly_role(part))}


def _class_folder_conflict(relative, label, existing, normal):
    """Check the original hierarchy before discarding it. Never infer a normal class here."""
    from backend.engine.class_semantics import folder_role

    target = store.label_key(label)
    selected = ("normal" if store.label_key(normal) == target else "defect") if normal else None
    target_role = folder_role(target) or selected
    for folder in relative.parts[:-1]:
        part = store.label_key(folder.strip())
        if part == target:
            continue
        meaning = folder_role(part)
        if part in existing or (meaning and (meaning != target_role or (selected and meaning != selected))):
            return True
    return False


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


def register_imported_classes(state, annotation):
    for cls in [*(b["cls"] for b in annotation.get("boxes", [])), *annotation.get("maskClasses", [])]:
        if cls not in state.setdefault("labels", []):
            state["labels"].append(cls)


def _import_receipt(db, state, number):
    """What this number of a request imported, however long ago."""
    if found := (state.get("import_keys") or {}).get(number):
        return found
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_receipts'").fetchone():
        if row := db.execute("SELECT body FROM import_receipts WHERE number=?", (number,)).fetchone():
            return json.loads(row[0])


def _sent_by(db, job_id, request):
    """Whether the person of this request sent an import whose number was kept without the person. Its photos tell it, the
    excluded ones too. Where none does, the request is refused: a second import and another person's answer are both wrong."""
    actor = getattr(request.state, "team_actor", None)
    row = db.execute("SELECT body FROM jobs WHERE id=?", (job_id,)).fetchone()
    ids = json.dumps((json.loads(row[0]).get("kept") if row else None) or [])
    owners = set()
    for table in ("photos", "excluded_photos"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            owners.update(owner for owner, in db.execute(
                f"SELECT DISTINCT json_extract(body,'$.addedById') FROM {table} WHERE id IN (SELECT value FROM json_each(?))", (ids,)))
    owners.discard(None)
    if owners:
        return actor is not None and owners == {actor["id"]}
    if actor is None:
        return True   # a server without accounts has one person
    raise ApiV2Error(409, "import_sender_unknown",
                     "이전 버전에서 받은 요청 번호라 누가 보냈는지 확인할 수 없어 가져오지 않았습니다. "
                     "사진 목록에 이미 있는지 확인한 뒤, 없으면 새 요청으로 가져오십시오.")


def _import(request: Request, project: dict, entries, forced_label: Optional[str], key: Optional[str], jid: str,
            *, exchange=None, part_key=None, expected_normal=None) -> dict:
    from PIL import Image, UnidentifiedImageError
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
    if forced_label is not None:
        forced_label = store.clean_label(forced_label)
    hashes = {}
    fingerprint = _request_fingerprint(entries, forced_label, hashes) if key is not None else None
    number = one_press.number(request, "import", key) if key is not None else None  # of this person, like every other request
    with store.project_lock(project), photo_pages.connection(project) as db:
        receiving.advance(project,jid,"indexing","queued")
        state, counts = photo_pages.metadata(db)
        state.update(photos={}, jobs={})
        if key is not None:
            seen = _import_receipt(db, state, number)
            if seen is None:   # An earlier version kept the bare number: only the same photos of the same person repeat it.
                bare = _import_receipt(db, state, key)
                if bare and bare["fingerprint"] == fingerprint and _sent_by(db, bare["job_id"], request):
                    seen = bare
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
        if project["task"] == "classification":
            check_import_roles(store.without_photos(state, counts), (label for label, _, _ in planned), expected_normal)
        from backend.api.v2 import labelme
        annotations, sidecars = (labelme.annotations(entries, MAX_FILE_BYTES)
                                 if exchange is None and project["task"] in ("anomaly","detection","segmentation") else ({}, set()))
        started = time.time_ns()
        actor = getattr(request.state, "team_actor", None)
        added, skipped, received_paths = [], [], []
        # Folder names can be absent even for separate photos (e.g. uploads to one label).
        # Preserve the multipart position for ambiguous names, including a skipped second copy.
        display_names = [
            f"{label}_{name}" if project["task"] == "image_enhancement" and label and not name.startswith(".") else name
            for label, name, _ in planned
        ]
        frequencies = Counter(display_names)
        known = [*state.get("labels", []), *counts.get("labels", {})]
        labels_seen = (store.distinct_labels(known) if project["task"] == "classification"
                       else {store.label_key(label): label for label in known})
        label_key = store.label_key
        batch_files = import_files.BatchFiles(project, jid)
        existing_labels = set(labels_seen)
        listed = dict(state, labels=known)  # As it was before the first of these photos.
        first_normal = (state.get("normal_label") if project["task"] == "classification"
                        and not known and not state.get("activeModelId") else None)
        folder_names = {}
        from . import missed_evidence
        evidence, recorded_defects = missed_evidence.load(project, state, db), 0
        returned = set()  # Classes a recorded miss brings back are no new labels.
        try:
            for position, ((relative, _), (label, name, upload)) in enumerate(zip(entries, planned)):
                receiving.advance(project, jid, "indexing", "indexing")
                if relative in sidecars:
                    continue
                source_folder = None
                if project["task"] == "image_enhancement" and label and not name.startswith("."):
                    # Pairs usually arrive as two folders with the same file names (sharp/scene01.png and
                    # blurred/scene01.png). There are no labels here, so keep the folder in the photo name;
                    # otherwise the pair becomes scene01.png and scene01-2.png and nobody can tell them apart.
                    source_folder = label
                    name = display_names[position]
                skipped_file = {"name": name}
                if frequencies[name] > 1:
                    skipped_file["sourceIndex"] = position
                if project["task"] in ("detection","segmentation","text_reading","image_enhancement"):
                    label = None
                if project["task"] in ("anomaly", "segmentation") and _importable_name(name):
                    roles = _photo_roles(relative)
                    if _anomaly_role(forced_label) == "good" and "defect" in roles:
                        raise ApiV2Error(422, "defect_folder", "불량 폴더의 사진을 한꺼번에 양품으로 지정할 수 없습니다.")
                    if project["task"] == "anomaly" and forced_label is None:
                        # 양품과 불량 폴더를 모두 거친 사진은 사람이 확인할 때까지 분류하지 않는다.
                        label = next(iter(roles)) if len(roles) == 1 else None
                if project["task"] == "anomaly":
                    label = _anomaly_role(label)
                    if relative in annotations and annotations[relative]["boxes"]:
                        label = "defect"
                if name.startswith("."):
                    skipped.append({**skipped_file, "reason": "hidden"})
                    continue
                if os.path.splitext(name)[1].lower() not in SUPPORTED_IMAGE_EXTENSIONS:
                    skipped.append({**skipped_file, "reason": "not_image"})
                    continue
                if label is not None:
                    label = store.clean_label(label)
                    if (project["task"] == "classification" and exchange is None
                            and _class_folder_conflict(relative, label, existing_labels, state.get("normal_label"))):
                        if forced_label is not None:
                            raise ApiV2Error(422, "label_folder_conflict",
                                             "지정한 이름표와 다른 폴더에 있는 사진이 있습니다. 사진이 있는 폴더를 확인하십시오.")
                        label = None
                if label is not None:
                    # A project may declare the normal name before its first import. Keep the folder's
                    # spelling when it already matches that role under ``store.normal_label``.
                    if (first_normal and label_key(label) == label_key(first_normal)
                            and store.role_key(label) != store.role_key(first_normal)):
                        label = first_normal
                    seen = labels_seen.setdefault(label_key(label), label)
                    label = seen if label == seen else label_names.folded(dict(listed, labels=[seen, *known]), label)
                folder = store.photos_dir(project) / store.class_folder(label) if label else store.unlabeled_dir(project)
                if project["task"] in ("detection","segmentation"):
                    folder = store.photos_dir(project)
                upload.file.seek(0, io.SEEK_END)
                size = upload.file.tell()
                upload.file.seek(0)
                if size > MAX_FILE_BYTES:
                    if exchange is not None:
                        raise ApiV2Error(409, "preview_changed", "가져올 사진이 바뀌었습니다.")
                    skipped.append({**skipped_file, "reason": "too_large"})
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
                        pixel_digest = duplicate_labels.pixel_digest(opened)
                except ApiV2Error as exc:
                    if exchange is not None:
                        raise
                    skipped.append({**skipped_file, "reason": exc.code})
                    continue
                except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    skipped.append({**skipped_file, "reason": "unreadable"})
                    continue
                record = evidence.of(None, dict(sha256=digest, pixelSha256=pixel_digest))
                if record and label and project["task"] in ("classification", "anomaly") and not (
                        missed_evidence.shows_defect(project, state, record, dict(label=label))):
                    # The same picture was recorded as a missed defect. Another copy cannot arrive as a good photo.
                    label = missed_evidence.recorded_label(project, state, record)
                    label = labels_seen.setdefault(label_key(label), label) if label else None
                    returned.add(label)
                    folder = store.photos_dir(project) / store.class_folder(label) if label else store.unlabeled_dir(project)
                    recorded_defects += 1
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
                                             "width": width, "height": height, "sha256": digest, "added_at": time.time(),
                                             "pixelSha256": pixel_digest}
                if part_key:
                    state["photos"][photo_id]["groupKey"] = part_key
                if source_folder:
                    state["photos"][photo_id]["restorationSource"] = {
                        "folder": source_folder, "name": relative.name,
                    }
                if actor:
                    state["photos"][photo_id]["addedById"] = actor["id"]
                if label:
                    state["photos"][photo_id]["storageFolder"] = folder.name
                if project["task"] in ("detection","segmentation"):
                    state["photos"][photo_id].update(width=width, height=height, reviewed=False, boxes=[], revision=0)
                    if project["task"] == "segmentation" and forced_label == "good" and not sidecars:
                        state["photos"][photo_id]["reviewed"] = True
                        _review_label(request, state["photos"][photo_id], True)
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
                    register_imported_classes(state, exchanged[relative])
                    if record and project["task"] in ("classification", "anomaly"):
                        state["photos"][photo_id]["label"] = label
                if record and project["task"] in ("detection", "segmentation"):
                    photo = state["photos"][photo_id]
                    if missed_evidence.confirmed(project, photo) and not missed_evidence.shows_defect(
                            project, state, record, photo):
                        missed_evidence.restore_marks(state, record, photo)
                        returned.update([*(box["cls"] for box in photo["boxes"]), *(photo.get("maskClasses") or [])])
                        recorded_defects += 1
                added.append(photo_id)
                received_paths.append(relative.as_posix())
            if not added:
                if any(row["reason"] == "derived_image" for row in skipped):
                    raise ApiV2Error(422, "derived_image", "화질 개선 파생 사진은 원본 사진으로 가져올 수 없습니다.")
                if any(row["reason"] == "synthetic" for row in skipped):
                    raise ApiV2Error(422,"synthetic_only","합성 사진은 실제 사진으로 가져올 수 없습니다.")
                affected = [row for row in skipped if row["reason"] in INPUT_GUIDANCE]
                if affected:
                    reason = affected[0]["reason"]
                    raise ApiV2Error(422, reason, INPUT_GUIDANCE[reason], details={"skipped": skipped})
                raise ApiV2Error(422, "no_images", "가져올 수 있는 사진이 없습니다. PNG·JPG 같은 이미지 파일을 보내십시오.")
            imported_classes = {*state.get("labels", []), *(p["label"] for p in state["photos"].values() if p["label"])}
            # One that only looks like a label of the project is new too, if it was another label's (``folded``).
            new_labels = {label for label in imported_classes if label_key(label) not in existing_labels
                          or label not in known and label_names.folded(listed, label) == label}
            if project["task"] != "anomaly" and new_labels:
                _refuse_while_busy(request, project, "이름표를 추가", allow_uploads=True)
                # A recorded miss may bring its own class back. It cannot reclaim an earlier good name.
                aliases = {store.role_key(value) for value in state.get("normal_aliases") or ()}
                restored = {name for name in returned if name and store.role_key(name) not in aliases}
                label_names.add(project, state, sorted(new_labels - restored), db,
                                source=None if exchange is not None or forced_label is not None else
                                "folder" if project["task"] == "classification" else "file")
            receiving.advance(project, jid, "committing", "indexing")
            job_id = jid
            _link_source(request, project)
            store.add_job(state, jid, "import", added=len(added), skipped=skipped, kept=added, receivedPaths=received_paths,
                          recordedDefects=recorded_defects,
                          finalized=True, last_state="done", started_ns=started, finished_ns=time.time_ns())
            if key is not None:
                keys = state.setdefault("import_keys", {})
                keys[number] = {"job_id": job_id, "fingerprint": fingerprint, "at": time.time()}
                # The settings of the project keep the newest. The others go to a table, and none is ever forgotten.
                older = sorted(keys, key=lambda k: keys[k]["at"])[:-IDEMPOTENCY_KEPT]
                if older:
                    db.execute("CREATE TABLE IF NOT EXISTS import_receipts(number TEXT PRIMARY KEY, body TEXT NOT NULL)")
                    db.executemany("INSERT OR REPLACE INTO import_receipts VALUES(?,?)",
                                   [(old, json.dumps(keys.pop(old))) for old in older])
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
    for key in ("labelSource", "pendingLabel", "importedImageLabels", "reviewedBy", "reviewedAt", "inputIssue"):
        if key in photo:
            view[key] = photo[key]
    if project["task"] == "classification":
        view.update(width=photo.get("width"), height=photo.get("height"), revision=photo.get("revision", 0),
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
    if project["task"] == "image_enhancement" and "restorationSource" in photo:
        view["restorationSource"] = photo["restorationSource"]
    if project["task"] == "anomaly":
        view.update(groupKey=photo.get("groupKey"), revision=photo.get("revision", 0), originalUrl=f"/api/v2/projects/{project['id']}/photos/{photo_id}/original")
    if project["task"] == "segmentation":
        view.update(segmentation.view(project,photo_id,photo))
    if duplicates is None:
        duplicates = _duplicates(state, [photo_id])
    if photo_id in duplicates:
        view["duplicateOf"] = duplicates[photo_id]
    return view


def _ordered(state: dict) -> List[str]:
    return sorted(state["photos"], key=lambda pid: (state["photos"][pid]["added_at"], pid))


def _duplicates(state: dict, ids=None) -> Dict[str, str]:
    """{photo id: id of the first photo with identical bytes or identical pixels (duplicate_labels)}. ``ids``: the photos
    that somebody asks about."""
    photos = state["photos"]
    return photos.copies(state, ids) if hasattr(photos, "copies") else duplicate_labels.copies(state)


def _counts(state: dict, project=None) -> dict:
    if project and project["task"] == "segmentation":
        return segmentation.counts(state)
    if project and project["task"] == "anomaly":
        return anomaly.readiness(state["photos"], splits.record(state), state=state)
    if project and project["task"] == "detection":
        return detection.counts(state)
    labels: Dict[str, int] = {name: 0 for name in state.get("labels", [])}
    if hasattr(state["photos"], "sides"):
        split = dict(train=0, val=0, test=0)
        for (label, side), n in state["photos"].sides().items():
            if label:
                labels[label] = labels.get(label, 0) + n
                if side in split:
                    split[side] += n
        total = len(state["photos"])
        return {"total": total, **split, "unlabeled": total - sum(labels.values()),
                "labels": dict(sorted(labels.items(), key=lambda item: item[0].casefold()))}
    photos = state["photos"].values()
    for photo in photos:
        if photo["label"]:
            labels[photo["label"]] = labels.get(photo["label"], 0) + 1
    split = {name: sum(1 for p in photos if p["label"] and p.get("split") == name) for name in ("train", "val", "test")}
    return {"total": len(state["photos"]), **split, "unlabeled": sum(1 for p in photos if not p["label"]),
            "labels": dict(sorted(labels.items(), key=lambda item: item[0].casefold()))}


@router.get("/projects/{project_id}/photos", responses=output.json_response(output.PhotoPageResponse), openapi_extra=policy('read'))
def list_photos(project_id: str, request: Request, cursor: Optional[str] = None, limit: int = 100,
                label: Optional[str] = None, split: Optional[str] = None, duplicate: Optional[bool] = None,
                role: Optional[str] = None, fieldPending: bool = False, photoId: Optional[str] = None,
                order: Literal["added", "name"] = "added"):
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    if not 1 <= limit <= 500:
        raise ApiV2Error(422, "invalid_request", "limit은 1~500이어야 합니다.")
    where = ()
    if fieldPending:
        where = (("""p.label IS NULL AND json_extract(p.body,'$.labelSource')='field'
                     AND json_extract(p.body,'$.pendingLabel') IS NOT NULL
                     AND NOT coalesce(json_extract(p.body,'$.reviewed'),0)""", ()),)
        from .field_learning import out_of_force

        state, _ = store.metadata(project)
        if held := out_of_force(project, state):
            where += (("p.digest NOT IN (SELECT value FROM json_each(?))", (json.dumps(sorted(held)),)),)
    if photoId is not None:
        if not store.PHOTO_ID.fullmatch(photoId):
            raise ApiV2Error(422, "invalid_request", "사진 번호가 올바르지 않습니다.")
        where += (("p.id = ?", (photoId,)),)
    return photo_pages.page(project, cursor, limit, label, split, duplicate, role, where=where, order=order,
                            actor=getattr(request.state, "team_actor", None))


@router.get("/projects/{project_id}/photos/counts", responses={**output.json_response(output.PhotoCountResponse), 204: {"description": "Photo revision only"}}, openapi_extra=policy("read"))
def photo_counts(project_id: str, request: Request, response: Response):
    """The labels with their photo counts. ``X-Mv-Settings-Revision`` is the settings revision at the same moment:
    a good-label answer given on these counts carries it, so it cannot reach labels that changed since."""
    # Use the catalogue revision of the same read as the counts. A returning tab only needs this
    # header, never a walk through imported labels, input issues, review records or photo rows.
    minimal = request.headers.get("prefer") == "return=minimal"
    project = _project(request, read_only=minimal)
    with store.project_lock(project), photo_pages.connection(project) as db:
        if minimal:
            revision, = db.execute("SELECT coalesce(json_extract(body,'$.stateRevision'),0) FROM meta WHERE id=1").fetchone()
            return Response(status_code=204, headers={"X-Mv-Photo-Revision": str(revision), "Cache-Control": "no-store"})
        state, counts = photo_pages.metadata(db)
        if state.get("partitionsPending"):
            photo_pages.finish_partitions(db,project,state)
            state,counts = photo_pages.metadata(db)
        response.headers["x-mv-photo-revision"] = str(state.get("stateRevision", 0))
        response.headers["x-mv-settings-revision"] = _policy_revision(dict(state, jobs=photo_pages.finished_trainings(db)))
        counts.pop("_label_splits",None)
        from .label_order import view as board
        return dict(duplicateCount=counts.pop("_duplicates"),counts=board(db, project, photo_pages.view_counts(db, project, counts)),
                    **legacy_inputs.summary(db, state, getattr(request.state, "team_actor", None)))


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
    return _preview(request, photo_id, max(32, min(size, 2560)), full_colour=True)


def _preview(request, photo_id, size, *, full_colour=False):
    project = _project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        row = db.execute("SELECT body FROM photos WHERE id=?",(photo_id,)).fetchone()
        if not row:
            raise not_found("사진")
        photo = json.loads(row[0])
        legacy_inputs.require_readable(photo)
        version = "photo-v3" if full_colour else "photo-v2"
        etag = f'"{photo["sha256"]}-{size}{"-444" if full_colour else ""}"'
        headers = {"ETag":etag,"Cache-Control":"private, max-age=3600"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304,headers=headers)
        from .image_cache import cached
        try:
            path = model_manifests.preserve(project, photo)
        except FileNotFoundError:
            raise ApiV2Error(409, "photo_integrity", "원본 사진을 찾을 수 없습니다.") from None
        return Response(cached(f"{version}:{photo['sha256']}:{size}", lambda: _cached_jpeg(path,photo["sha256"],size,full_colour)),media_type="image/jpeg",headers=headers)


@lru_cache(maxsize=8)
def _cached_jpeg(path, digest, size, full_colour=False):
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((size,size))
            out = io.BytesIO()
            image.save(out, format="JPEG", quality=85, subsampling=0 if full_colour else 2)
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


def _record_corrections(request, project, state, ids, label, reason):
    """Keep the reason of an ordinary relabel. A missed defect needs a second person before it becomes good."""
    from .label_requests import identity, refuse_label, refuse_open
    if len(ids) > 1:  # names the missed photos first, so that the page can offer to move the others
        refuse_label(project, state, ids, label, identity(request))
    refuse_open(state, ids, identity(request))
    refuse_label(project, state, ids, label, identity(request))
    from .label_undo import remember; remember(request, project, state, ids, label)
    from .shown import by_assistant
    source = by_assistant(request)
    clean = (reason or "").strip()
    for pid in ids:
        photo = state["photos"][pid]
        if (clean or (source and photo.get("label"))) and label and photo.get("label") != label:
            photo.setdefault("labelCorrections", []).append(dict(
                previous=photo.get("label"), label=label, reason=clean, at=time.time(), **source,
                actor=getattr(request.state, "team_actor", {}).get("username", "process-token"),
                revision=photo.get("revision", 0) + 1))


def check_destination(state, label, expected):
    if expected is None or not label:
        return
    current = label_names.is_good(state, label)
    if current != expected:
        raise ApiV2Error(409, "label_role_changed", "양품 지정이 바뀌었으니 대상 이름표를 다시 확인하십시오.",
                         details={"label": label, "normal": current, "normalLabel": state.get("normal_label")})


def check_import_roles(state, labels, expected):
    """``expected``: the good label that the person saw. Is each of these names good by it, and by the one of now?"""
    if expected is not None:
        seen = dict(state, normal_label=expected or None, normal_aliases=[])
        for name in set(labels):
            if name:
                check_destination(state, name, label_names.is_good(seen, name))


def _bulk_move(request, project, body):
    with store.project_lock(project):
        _refuse_while_busy(request, project, "사진을 옮길", photo_edit=True)
        state = store.read_state(project, few=True)
        selected = list(dict.fromkeys(body.ids))
        state["photos"].load(selected)
        for pid in selected:
            photo = _photo(project,state,pid)
            if body.revisions is None or pid not in body.revisions:
                raise ApiV2Error(409, "revision_required", "사진을 다시 연 뒤 저장하십시오.")
            detection.check_revision(photo, body.revisions.get(pid))
            legacy_inputs.require_readable(photo)
        label = store.canonical_label(state, store.clean_label(body.label)) if body.label else None
        if project["task"] == "classification":
            if label and label not in store.all_labels(state):
                _refuse_while_busy(request, project, "이름표를 추가")
                label_names.add(project, state, [label])
            else:
                check_destination(state, label, body.expectedNormal)
        if project["task"] == "anomaly" and (label not in ("good","defect",None) or
                label == "good" and any(state["photos"][pid].get("labelmeShapes") for pid in selected)):
            raise ApiV2Error(422,"invalid_role","위치를 표시한 사진은 불량으로 지정하십시오.")
        from .access import check_photo_claim
        _record_corrections(request, project, state, selected, label, body.reason)
        for pid in selected:
            check_photo_claim(request, state, pid)
            _review_label(request, state["photos"][pid], label is not None)
        moves.apply(project,state,selected,label)
        duplicates = _duplicates(state, selected)
        return dict(inputChanges=_input_changes(project, state), items=[_photo_view(project,state,pid,duplicates) for pid in selected],counts=_counts(state,project))


@router.patch("/projects/{project_id}/photos/{photo_id}", responses=output.json_response(output.PhotoChanged), openapi_extra=policy('write', PhotoPatchBody))
async def patch_photo(project_id: str, photo_id: str, request: Request):
    """``{"label": "NG"}`` moves the photo to that label; ``{"label": null}`` clears it (the photo is kept but not
    used for training until it gets a label again)."""
    project = _project(request)
    body = await _body(request, PhotoPatchBody)
    if project["task"] != "anomaly" and "groupKey" in body.model_fields_set and "label" not in body.model_fields_set:
        def group():
            with store.transaction(project, few=True) as state:
                _set_part_key(request, project, state, photo_id, body)
                _assign(project, state)
                return {"inputChanges": _input_changes(project, state), "photo":_photo_view(project,state,photo_id),"counts":_counts(state,project)}
        return await run_in_threadpool(group)
    if project["task"] != "anomaly":
        _classification(project)
    if project["task"] == "anomaly":
        return await run_in_threadpool(_anomaly_patch,request,project,photo_id,body)
    return await run_in_threadpool(_patch_photo, request, project, photo_id, body.label, body.revision,
                                   existing_label_only=body.existingLabelOnly, reason=body.reason, part_key=body)


def _set_part_key(request, project, state, photo_id, body):
    """The one way to set a part key: the same checks for every task, with or without a label in the same request.
    Photos of one part share a split (``splits``); a conflict with earlier trainings is named at the training start."""
    from .access import check_photo_claim

    _refuse_while_busy(request, project, "부품 키를 바꿀", photo_edit=True)
    photo = _photo(project, state, photo_id)
    check_photo_claim(request, state, photo_id)
    if body.revision is not None:
        detection.check_revision(photo, body.revision)
    current = photo.get("groupKey")
    if "expectedGroupKey" in body.model_fields_set and body.expectedGroupKey != current:
        shown = f"‘{current}’" if current else "미지정"
        raise ApiV2Error(409, "group_key_changed", f"부품 묶음이 바뀌었습니다. 현재 값은 {shown}입니다. 확인한 뒤 다시 저장하십시오.",
                         details={"groupKey": current})
    photo["groupKey"] = body.groupKey


def _check_label_revision(photo, revision):
    try:
        detection.check_revision(photo, revision)
    except ApiV2Error as exc:
        exc.details = dict(revision=photo.get("revision", 0), label=photo.get("label"))
        raise


def _anomaly_patch(request, project, photo_id, body):
    with store.project_lock(project), moves.journaled(project), store.transaction(project, few=True) as state:
        _refuse_while_busy(request, project, "사진을 바꿀", photo_edit=True)
        from .access import check_photo_claim
        check_photo_claim(request, state, photo_id)
        photo = _photo(project, state, photo_id)
        if "label" in body.model_fields_set and body.revision is None:
            raise ApiV2Error(409, "revision_required", "사진을 다시 연 뒤 저장하십시오.")
        if body.revision is not None:
            _check_label_revision(photo, body.revision)
        if "groupKey" in body.model_fields_set:
            _set_part_key(request, project, state, photo_id, body)
        if "label" in body.model_fields_set:
            legacy_inputs.require_readable(photo)
            if body.label not in ("good", "defect", None) or (
                body.label == "good" and photo.get("labelmeShapes")
            ):
                raise ApiV2Error(422, "invalid_role", "양품 또는 불량을 선택하십시오.")
            _record_corrections(request, project, state, [photo_id], body.label, body.reason)
            store.move_photo(project, state, photo_id, body.label)
            _review_label(request, photo, body.label is not None)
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
        anomaly.divide(state)
    else:
        store.assign_splits(state)


def _review_label(request, photo, confirmed):
    photo["reviewedBy"] = getattr(request.state, "team_actor", {}).get("username", "process-token")
    photo["reviewedAt"] = time.time()
    photo["revision"] = photo.get("revision", 0) + 1
    if "labelSource" in photo:
        photo.pop("pendingLabel", None)
        photo["reviewed"] = confirmed


def _patch_photo(request: Request, project: dict, photo_id: str, label: Optional[str], revision: int | None,
                 *, existing_label_only=False, reason=None, part_key=None) -> dict:
    with store.project_lock(project), moves.journaled(project):
        state = store.read_state(project, few=True)
        photo = _photo(project, state, photo_id)
        # Two people can edit the same photo. A save must name the revision it read.
        if revision is None:
            raise ApiV2Error(409, "revision_required", "사진을 다시 연 뒤 저장하십시오.")
        _check_label_revision(photo, revision)
        from .access import check_photo_claim
        check_photo_claim(request, state, photo_id)
        legacy_inputs.require_readable(photo)
        if existing_label_only and label not in store.all_labels(state):
            raise ApiV2Error(409, "revision_conflict", "이름표가 바뀌었습니다. 현재 이름표를 확인하십시오.")
        label = None if label is None else store.canonical_label(state, store.clean_label(label))
        _refuse_while_busy(request, project, "이름표를 바꿀", photo_edit=True)
        if label and label not in store.all_labels(state):
            _refuse_while_busy(request, project, "이름표를 추가")
            if project["task"] == "classification":
                label_names.add(project, state, [label])
        elif project["task"] == "classification":
            check_destination(state, label, getattr(part_key, "expectedNormal", None))

        keyed = part_key is not None and "groupKey" in part_key.model_fields_set
        if keyed:
            _set_part_key(request, project, state, photo_id, part_key)
        _record_corrections(request, project, state, [photo_id], label, reason)
        store.move_photo(project, state, photo_id, label)
        photo = state["photos"][photo_id]
        _review_label(request, photo, label is not None)
        if project["task"] in ("anomaly", "segmentation"):
            _assign(project, state)
            store.write_state(project, state)
        # Classification preserves assigned splits. Other rows only need a rewrite
        # when assigning previously unassigned labeled photos (including older data).
        elif store.assign_splits(state) or keyed:
            store.write_state(project, state)
        else:
            state["photos"][photo_id] = state["photos"].pop(photo_id)   # its row goes to the end
            photo_pages.save(project, state)
        store.write_split_manifest(project, state)
        return {"inputChanges": _input_changes(project, state),
                "photo": _photo_view(project, state, photo_id), "counts": _counts(state)}


def _commit_photos(project: dict, state: dict) -> None:
    _assign(project,state)
    store.write_state(project, state)
    store.write_split_manifest(project, state)


@router.delete("/projects/{project_id}/photos/{photo_id}", responses=output.json_response(output.PhotosDeleted), openapi_extra=policy('destructive'))
def delete_photo(project_id: str, photo_id: str, request: Request, revision: int | None = None):
    """Removes the photo and its file. Its label stays (empty, if it was the last photo)."""
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    return _delete_photos(request, project, [photo_id], single=True,
                          revisions={photo_id: revision} if revision is not None else None)


@router.post("/projects/{project_id}/photos/delete", responses=output.json_response(output.PhotosDeleted), openapi_extra=policy('destructive', DeletePhotosBody))
async def delete_photos(project_id: str, request: Request):
    """Remove selected photos. For duplicate cleanup send duplicateChecks mapping copy ids to preview
    stamps. A single explicit choice can keep either photo by setting resolveDuplicate."""
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    body = await _body(request, DeletePhotosBody)
    return await run_in_threadpool(_delete_photos, request, project, list(dict.fromkeys(body.ids)),
                                   revisions=body.revisions, checks=body.duplicateChecks, resolve=body.resolveDuplicate)


def _delete_photos(request: Request, project: dict, ids: List[str], *, single=False,
                   revisions=None, checks=None, resolve=False) -> dict:
    with store.project_lock(project), moves.journaled(project):
        state = _approved_state(request, project)
        from . import access
        actor = getattr(request.state, "team_actor", None)
        access.require_action(access.role(state, actor), "label" if single else "manage")
        moves.check_selected(state["photos"], ids, revisions)
        for photo_id in ids:
            photo = _photo(project, state, photo_id)
            if not access.can_delete_photo(state, actor, photo):
                raise ApiV2Error(403, "forbidden", "본인이 등록한 사진만 삭제할 수 있습니다.")
            access.check_photo_claim(request, state, photo_id)
        _refuse_while_busy(request, project, "사진을 뺄", photo_edit=True)
        if checks is not None or resolve:
            from . import photo_duplicates
            photo_duplicates.verify(request, project, state, ids, checks, resolve)
        from .label_requests import keep_found_misses
        keep_found_misses(project, state, ids)
        with moves.deletion_plan(project):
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
    # The first line record can be getting its sequence number. On the event
    # loop require_ready cannot wait for that writer, even for a single row.
    project = await run_in_threadpool(_project, request)
    if project["task"] not in ("detection","segmentation"):
        _classification(project)
    body = await _body(request, LabelBody)
    return await run_in_threadpool(_create_label, request, project, body.name)


def _create_label(request: Request, project: dict, name: str) -> dict:
    with store.project_lock(project):
        name = store.clean_label(name)
        if project["task"] == "segmentation":
            segmentation.require_classes([name])
        state = _approved_state(request, project)
        if store.find_label(state, name) is not None:
            raise ApiV2Error(409, "label_exists", f"같은 이름표가 이미 있습니다: {store.find_label(state, name)}")
        _refuse_while_busy(request, project, "이름표를 만들")
        label_names.add(project, state, [name])
        state.setdefault("labels", []).append(name)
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


@missed_evidence.reads_first
def _rename_label(request: Request, project: dict, label: str, name: str) -> dict:
    with store.project_lock(project):
        state = _approved_state(request, project)
        old = _label(state, label)
        new = store.clean_label(name)
        if project["task"] == "segmentation":
            segmentation.require_classes([new])
        other = store.find_label(state, new)
        if other is not None and other != old:
            raise ApiV2Error(409, "label_exists", f"같은 이름표가 이미 있습니다: {other}")
        label_names.refuse_other(project, state, [new], old)
        _refuse_while_busy(request, project, "이름표 이름을 바꿀")
        from . import label_requests
        if project["task"] == "classification" and label_requests.is_good(project, state, dict(label=new)):
            # A project without a recorded good label reads the role from the name.
            label_requests.refuse_good_class(project, state, old)
        elif project["task"] == "classification" and (
                store.leaves_good_role_behind(state, old)
                or store.normal_label(state) != old and label_requests.is_good(project, state, dict(label=old))):
            label_requests.keep_all_found_misses(project, state)   # The role stays with the name, not with the label.
        waiting = label_requests.standing(state)
        if store.normal_label(state) == old:  # Its earlier names stay good, so the good label has one name more.
            # Preview all labels after the move. A photo still at its old path must not make the old name
            # look occupied and force a second reading of all results inside the commit.
            after = store.without_photos(state, {"labels": store.all_labels(state)})
            after["labels"] = [new if label == old else label for label in after["labels"]]
            after.update(normal_label=new, normal_aliases=store.renamed_aliases(state, old, new),
                         labelRenames=[*(state.get("labelRenames") or []), [old, new]])
            missed_evidence.require_read(project, after)
        if new != old:
            state.setdefault("labelRenames", []).append([old, new])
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
                for photo in state["photos"].values():
                    # Imported suggestions follow their class without confirming the photo. A field decision is history.
                    pending = photo.get("pendingLabel")
                    if (not photo["label"] and photo.get("labelSource") != "field"
                            and isinstance(pending, str) and store.same_label(pending, old)):
                        photo["pendingLabel"] = new
                    elif photo["label"] != old:
                        continue
                    photo["revision"] = photo.get("revision", 0) + 1
                if store.normal_label(state) == old:
                    from .access import audit
                    audit(state, request, "policy_target_changed", field="normalLabel", previous=old, value=new)
                store.rename_label(project, state, old, new)
            label_requests.follow(state, waiting, (old, new))
        _commit_photos(project, state)
        return {"labels": store.all_labels(state), "counts": _counts(state, project), **_roles(project, state)}


@router.delete("/projects/{project_id}/labels", responses=output.json_response(output.LabelsChanged), openapi_extra=policy('destructive'))
@router.delete("/projects/{project_id}/labels/{label}", name="delete_label_legacy", responses=output.json_response(output.LabelsChanged), openapi_extra=policy('destructive'))
def delete_label(project_id: str, label: str, request: Request):
    """Deletes an empty label; a label that still has photos is refused (409 label_not_empty)."""
    project = _project(request)
    if project["task"] not in ("detection","segmentation"):
        _classification(project)
    return _delete_label(request, project, label)


@missed_evidence.reads_first
def _delete_label(request: Request, project: dict, label: str) -> dict:
    with store.project_lock(project):
        state = _approved_state(request, project)
        name = _label(state, label)
        count = sum(1 for p in state["photos"].values() if p["label"] == name)
        if project["task"] == "detection":
            count = detection.counts(state)["boxesPerClass"][name]
        if project["task"] == "segmentation":
            count = sum(name in p.get("defectPixels",{}) for p in state["photos"].values())
        if count:
            raise ApiV2Error(409, "label_not_empty", f"사진이 {count}장 있는 이름표는 지울 수 없습니다. 사진을 먼저 옮기거나 빼십시오.")
        was_normal = store.normal_label(state) == name or store.leaves_good_role_behind(state, name)
        if was_normal:  # The role goes with its label.
            from .access import require_action, role
            require_action(role(state, getattr(request.state, "team_actor", None)), "manage")
            missed_evidence.require_read(project, state)
            missed_evidence.require_all_read(project, state)
        if name in missed_evidence.names_in_use(project, state):
            raise ApiV2Error(409, "label_in_record", "모델이 놓친 불량의 기록이나 확인을 기다리는 요청에서 쓰는 이름표입니다. "
                             "두 사람이 해당 사진을 확정한 뒤 지울 수 있습니다. 이름은 바꿀 수 있습니다.")
        _refuse_while_busy(request, project, "이름표를 지울")
        from . import label_requests
        if was_normal or project["task"] == "classification" and label_requests.is_good(project, state, dict(label=name)):
            label_requests.keep_all_found_misses(project, state)
        # In the spelling of the label, as long as it is there; a label that only looks like it ends the role as well.
        state["labels"] = [n for n in state.get("labels", []) if n != name]
        if was_normal:
            from .access import audit
            from .designation import _actor
            store.set_normal_label(state, None, actor=_actor(request))
            state["explicit_roles"] = True
            audit(state, request, "policy_target_changed", field="normalLabel", previous=name, value=None)
        # Another label that looks the same stays another one: the log names it, so that nobody takes it for this one, back.
        twins = [label for label in store.all_labels(state) if label != name and store.same_label(label, name)]
        state.setdefault("labelRenames", []).extend([*([twin, twin] for twin in twins), [name, None]])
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
    # The GPU page and the home screen report the same state with the same sentence (training_device).
    from . import training_device
    count = training_device.visible_devices(python, fresh=True)
    if count is None:
        raise ApiV2Error(503, code, training_device.UNCHECKED)
    if preference == "auto":
        return "cuda:0" if count else "cpu"
    index = training_device.requested_index(preference)
    if index is None or index >= count:
        raise ApiV2Error(503, code, training_device.UNAVAILABLE,
                         details={"environmentVariables": [variable, "CUDA_VISIBLE_DEVICES"]})
    return f"cuda:{index}"


def _training_request(request: Request, project: dict, speed: str, patch=False, *, detection_geometry=None, model=None, input_state=None,
                      advanced=None):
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
        state = scratch_recipe.with_splits(input_state if input_state is not None else store.read_state(project))
        train = [p["label"] for p in state["photos"].values() if p.get("label") and p.get("split") == "train"]
        labels = set(train)
        # Two or more labels, each with a training photo. On real boards with three and four labels this model met the
        # measure in 8 of 18 trainings and the fine-tuned network with its file in 2 of 54
        # (docs/rebuild/small-project-without-pretrained-2026-12-24.md, section 15).
        # Above the measured size 분류 경량형 is the default, but only with its file: no training the server chooses starts
        # from nothing while one of these two has its file (R357).
        other = training_options.starts_from_file("efficientnet_b0")
        eligible = (len(labels) >= 2 and len(store.all_labels(state)) == len(labels)
                    and (len(train) <= training_options.FROZEN_MAX_TRAIN_PHOTOS or not other))
        if model == "frozen_resnet18" or (model is None and eligible):
            device = _getitune_device(request, "MODU_ANOMALY_PYTHON")
            from .verdict import project_normal_classes
            normal = sorted(project_normal_classes(labels, state))
            return TrainingStartRequest(
                task="classification", preset="fast", dataset_path=project["source_dataset_dir"],
                device="cpu", queue=True, config_overrides=dict(
                    engine="getitune", frozen_backbone="resnet18", backbone="frozen_resnet18",
                    input_size=256, batch_size=8, epochs=1, pretrained=True, targetReviewShare=state.get("targetReviewShare", .10),
                    getitune_device=device, normal_classes=normal, missRateTarget=store.miss_rate_target(state)))
    if patch:
        device = _getitune_device(request, "MODU_ANOMALY_PYTHON", code="patch_engine_unavailable")
    else:
        device = _getitune_device(request) if product_engine else _server_device(request)
    if project["task"] in ("detection", "segmentation"):
        from backend.engine.training_recipes import dense_pretrained_status
        pretrained = dense_pretrained_status(project["task"])
    if project.get("task") == "detection":
        from backend.engine import dense_auto
        train_path = Path(project["source_dataset_dir"]) / "annotations_train.json"
        train = detection_geometry if detection_geometry is not None else json.loads(train_path.read_text(encoding="utf-8"))
        plan = dense_auto.detection_plan(train, device, lambda model, size: training_options.detection_memory_fits(model, size, device))
        if plan["model"] != "yolox_tiny":
            pretrained = dict(used=True, reason=None)
        overrides = dict(engine="getitune", input_size=plan["inputSize"], input_size_policy=plan["inputSizePolicy"],
                         epochs=plan["epochs"] if speed == "fast" else max(50, plan["epochs"]),
                         batch_size=4, pretrained=pretrained["used"], pretrained_weights=pretrained, dense_defaults=True,
                         automatic_setting=plan)
    elif project["task"] == "segmentation":
        # The recipe chooses 256 or 512 from training masks. Reserve for the largest possible input.
        from .training_options import dense_epochs
        state = input_state if input_state is not None else store.read_state(project)
        reviewed = sum(bool(p.get("reviewed")) for p in state["photos"].values())
        # GPU: the same step budget as detection (dense_auto); CPU keeps dense_epochs (equal values).
        from backend.engine.dense_auto import training_length
        epoch_limit = training_length(round(reviewed * .7), device)["epochs"] if device.startswith("cuda") \
            else dense_epochs(round(reviewed * .7), device)
        overrides = dict(engine="getitune", input_size=max(training_options.SIZES["segmentation"]),
                         epochs=epoch_limit if speed == "fast" else max(50, epoch_limit),
                         batch_size=4, pretrained=pretrained["used"], pretrained_weights=pretrained, dense_defaults=model is None)
    elif profile == "legacy" and not patch:
        overrides = {}
    elif profile == "smoke" and not patch:
        overrides = {"backbone": "resnet18", "pretrained": False, "image_size": 64, "batch_size": 4,
                     "num_workers": 0, "epochs": 1 if speed == "fast" else 100}
    else:
        batch = 16 if device.startswith("cuda") else 8
        network = model if model in training_options.MODELS["classification"] else training_options.default_network()
        overrides = {"engine": "getitune", "backbone": network, "epochs": 5 if speed == "fast" else 25,
                     "batch_size": batch, "pretrained": training_options.starts_from_file(network)}
        if (project.get("task") == "classification" and not patch
                and scratch_recipe.from_nothing(overrides["pretrained"], advanced)):
            state = input_state if input_state is not None else store.read_state(project)
            speed = "precise"  # one setting, whatever strength arrives
            photos, labels = scratch_recipe.training_set(state)
            overrides["epochs"] = scratch_recipe.rounds(photos, (advanced and advanced.batchSize) or batch, labels)
    if product_engine and project.get("task") == "classification":
        from backend.api.v2.verdict import project_normal_classes
        state = input_state if input_state is not None else store.read_state(project)
        overrides["normal_classes"] = sorted(project_normal_classes(store.all_labels(state), state))
        if overrides["normal_classes"]:
            overrides["requirePassEvidence"] = True
    if product_engine:
        # The owned supervisor runs in the CPU backend. Its child uses the isolated engine device.
        overrides["getitune_device"] = device
        device = "cpu"
    return TrainingStartRequest(task=project["task"], preset="fast" if speed == "fast" else "precision",
                                dataset_path=project["source_dataset_dir"], device=device,
                                config_overrides=overrides or None, queue=True)


PRETRAINED_MESSAGE = ("승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 지정할 수 없습니다. "
                      "학습은 시작할 수 있지만 결과는 시험용으로만 볼 수 있습니다.")
# Measured for detection only: up to 160 photos with boxes on real boards the model found few or none of the defects
# (docs/rebuild/small-project-without-pretrained-2026-12-24.md, section 12).
DETECTION_FROM_NOTHING = "파일 없이 학습한 모델은 불량을 거의 찾지 못할 수 있으며, 그 결과로 검출 성능을 판단할 수 없습니다."
PRETRAINED_REGISTER = "서버 관리자가 관리 → 사전 학습 파일 화면에서 승인한 파일을 등록하면 운영에 지정할 수 있는 모델을 학습할 수 있습니다."

ROTATED_REGISTER = ("서버 관리자가 관리 → 사전 학습 파일 화면이나 deploy/register-pretrained 명령으로 회전 박스 모델의 사전 학습 파일을 승인하면 "
                    "운영에 지정할 수 있습니다.")

def pretrained_message(task):
    """The rule, and for detection the measured fact beside it."""
    return f"{PRETRAINED_MESSAGE} {DETECTION_FROM_NOTHING}" if task == "detection" else PRETRAINED_MESSAGE


def _designation_blocker(task, options=None):
    """The pre-start check names what an unapproved start costs; the training start demands a confirmation of it."""
    from backend.engine import training_recipes
    if task == "detection" and (options or {}).get("model") == "rfdetr_nano_obb":
        unapproved, register = training_recipes.rotated_weight_state() != "verified", ROTATED_REGISTER
    else:
        unapproved = training_recipes.initialization(task, options).get("initialization") == "scratch"
        register = PRETRAINED_REGISTER
    return dict(code="pretrained_required", message=PRETRAINED_MESSAGE if register == ROTATED_REGISTER else pretrained_message(task), howToRegister=register) if unapproved else None


def _confirmation_required(blocker):
    # The screens show the same note from the refusal: their own check before the start covers the default model only.
    return ApiV2Error(409, "confirmation_required", blocker["message"] + " " + blocker["howToRegister"],
                      details=dict(required=[blocker["code"]], designationBlocker=blocker))


def _large_photos(project, state, options=None):
    if project["task"] != "anomaly":
        return None
    from . import training_cost
    return training_cost.estimate(state, options)


def _duration_device(request, project):
    """What a basic training of this project would run on now (``cpu`` or ``cuda``)."""
    if project["task"] == "classification" and _training_profile(request) in ("legacy", "smoke"):
        return durations.device_kind(_server_device(request))
    from . import training_device
    return training_device.used(
        request, "MODU_ANOMALY_PYTHON" if project["task"] == "anomaly" else "MODU_GETITUNE_PYTHON")


def _scratch_facts(request, project, state, speed, advanced=None):
    """What the page says before a one-click classification training that starts from nothing; None for all others.
    With ``advanced`` the same question about a further candidate of the automatic training."""
    return _scratch_and_backbone(request, project, state, speed, advanced)[0]


def _scratch_and_backbone(request, project, state, speed, advanced=None):
    if project["task"] != "classification":
        return None, None
    state = {**state, "photos": {pid: dict(p) for pid, p in state["photos"].items()}}
    try:
        _prepare_split(project, state, None)
        config = _training_request(request, {**project, "source_dataset_dir": str(store.photos_dir(project))}, speed,
                                   input_state=state, advanced=advanced,
                                   model=(advanced.model or "recipe") if advanced else None)
    except ApiV2Error:  # no engine or no usable GPU: the page says that instead
        return None, None
    chosen = sample_recipe.settings(project, state, config, advanced, advanced is not None)
    defaults = config.config_overrides or {}
    return scratch_recipe.facts(state, defaults, chosen and chosen.model_dump(exclude_none=True)), defaults.get("backbone")


def _duration_basis(request, project, state, speed, scratch=None, backbone=None):
    basis = durations.basis(request, project, state, speed, _training_profile(request), backbone)
    if scratch:  # every strength trains alike; times of the shorter trainings from before this rule do not count
        basis.update(preset="precise", scratchRounds=scratch["rounds"])
    if sample_recipe.is_sample(project, state):
        basis["sample"] = True  # its times say nothing about a customer's small project, and the other way round
    if project["task"] in ("detection", "segmentation"):
        from backend.engine.training_recipes import initialization
        basis.update(recipeVersion="dense-defaults-3", initialization=initialization(project["task"])["initialization"])
    return basis


@router.get("/projects/{project_id}/training/estimate", responses=output.json_response(output.TrainingEstimateResponse), openapi_extra=policy("read"))
def training_estimate(project_id: str, request: Request, speed: Literal["fast","precise"]="fast", measuredTimes: bool = False):
    project = _project(request)
    if project["task"] == "image_enhancement":
        return dict(estimatedSeconds=None, basis=None)
    if measuredTimes:  # the settings page asks only for the per-photo times this server recorded for each model kind
        return dict(estimatedSeconds=None, basis=None, measuredTimes=model_timing.measured_times(request, project))
    state = store.read_state(project)
    scratch, backbone = _scratch_and_backbone(request, project, state, speed)
    basis = _duration_basis(request, project, state, speed, scratch, backbone)
    from backend.engine.training_recipes import initialization
    from . import model_use, review_queue, task_availability, training_device
    # The training screen states an unusable GPU before anyone presses start (same sentence as the preflight).
    device = training_device.problem(request) if project["task"] in ("classification", "detection", "segmentation", "anomaly") else None
    device = task_availability.engine_problem(project, request) or device
    from . import automatic_training
    checks = review_queue.training_label_checks(state, request, project["task"]) if project["task"] in (
        "classification", "anomaly", "detection", "segmentation") else {}
    from . import duplicate_labels
    init = initialization(project["task"])
    single = automatic_training.single_reason(request, project, state)
    return dict(durations.estimate(request, project_id, basis, lambda: _duration_device(request, project)), **init,
                trainingDevice=device, fromNothing=scratch, **model_use.evaluation_plan(project, state),
                singleReason=single, **checks, designationBlocker=_designation_blocker(project["task"]),
                largePhotos=_large_photos(project, state),
                **(pass_line.before_default(state, bool(single)) if project["task"] == "classification"
                   and _training_profile(request) not in ("legacy", "smoke") else {}),
                conflictingDuplicates=duplicate_labels.conflicts(project, state))


def _training_preview(request, project, body, *, preview_split=True, automatic=False):
    if project["task"] == "text_reading":
        raise ApiV2Error(409, "not_available", "문자 읽기는 사전 학습 모델을 구성하십시오.")
    with store.project_lock(project):
        if body.advanced and body.advanced.warmStart:
            require_model_kind(project, body.advanced.warmStart, kind="inspection")
            model_description.require(project, body.advanced.warmStart)
        state = store.read_state(project)
        legacy_inputs.training_guard(sum(bool(p.get("inputIssue")) for p in state["photos"].values()))
        if project["task"] == "classification":
            store.distinct_labels(store.all_labels(state))
        elif project["task"] == "segmentation":
            names = (name for p in state["photos"].values() if p.get("reviewed") for name in p.get("defectPixels", {}))
            segmentation.require_training_classes(names, body.advanced)
        if body.advanced and body.advanced.synthesis:
            training_options.require_synthesis_fit(body.advanced, (
                (p.get("width"), p.get("height")) for p in state["photos"].values()))
        if body.advanced and body.advanced.classWeights is not None:
            training_options.require_class_weights(project["task"], _counts(state, project), body.advanced)
        assigned = _prepare_split(project, state, body.advanced) if preview_split else None
        from . import duplicate_labels
        duplicate_labels.require_none(project, state)
        geometry = None
        if project["task"] == "detection":
            detection.require_ready(detection.counts(state))
            photos = [(pid, p) for pid, p in sorted(state["photos"].items()) if p["reviewed"]]
            detection.assign_state(state, photos, assigned)
            if body.advanced and body.advanced.model in ("oriented_yolox_tiny", "rfdetr_nano_obb"):
                detection.require_rotated_labels(p for _,p in photos)
            geometry = detection.training_geometry(p for _, p in photos)
        from .task_availability import require_engine
        require_engine(project)
        is_patch = bool(body.advanced and body.advanced.model in training_options.PATCH_MODELS)
        config = _training_request(request, {**project, "source_dataset_dir": str(store.photos_dir(project))},
                                   body.speed, patch=is_patch, detection_geometry=geometry,
                                   model=training_options.requested_model(project["task"], body.advanced), input_state=state,
                                   advanced=body.advanced)
        defaults = config.config_overrides or {}
        # The same question as at the actual start: the built-in sample fills in the options that nobody chose.
        chosen = sample_recipe.settings(project, state, config, body.advanced, automatic)
        options = None
        if chosen is not None and not training_options.trains_plainly(project["task"], chosen, defaults):
            if defaults.get("engine") not in ("getitune", "anomalib"):
                training_options.invalid("제품 엔진에서만 고급 학습을 사용할 수 있습니다.")
            options = training_options.resolve(project["task"], chosen, defaults,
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
    from backend.engine.dense_auto import memory_model
    from . import training_device
    from contextlib import nullcontext

    chosen = body.advanced.model if body.advanced else None
    estimate = project["task"] != "anomaly" and chosen not in training_options.PATCH_MODELS
    with training_device.memory_snapshot(training_device.preference(request)) if estimate else nullcontext():
        state, defaults, options, patch = _training_preview(request, project, body)
        device = defaults.get("getitune_device") or _server_device(request)
        memory = None
        if estimate and not patch and device.startswith("cuda") and defaults.get("engine") == "getitune":
            if body.advanced and training_options.keeps_default(project["task"], body.advanced):
                model = memory_model(project["task"], {}, defaults)
            else:
                model = memory_model(project["task"], options or {}, defaults)
            batch, size = training_options.memory_inputs(project["task"], options or {}, defaults)
            memory = training_options.memory_estimate(project["task"], batch, size, device, model)
    from backend.engine.training_recipes import initialization
    init = initialization(project["task"], options)
    from . import model_use
    host = training_device.frozen_memory(state, defaults)
    return dict(**init, device=device, memory=memory, **({"serverMemory": host} if host else {}), fromNothing=scratch_recipe.facts(state, defaults, options),
                designationBlocker=_designation_blocker(project["task"], options),
                largePhotos=_large_photos(project, state, options),
                heldOutOutlook=model_use.evaluation_plan(project, state)["heldOutOutlook"],
                passLineNotice=pass_line.before_training(state, (options or {}).get("model") or defaults.get("backbone"))
                if project["task"] == "classification" else None,
                status="insufficient" if host and not host["fits"] else
                       ("fits" if memory["fits"] else "insufficient") if memory else
                       "cpu" if device == "cpu" else "not_estimated")


@router.post("/projects/{project_id}/training/estimate", responses=output.json_response(output.TrainingEstimateResponse), openapi_extra=policy("read", TrainingBody))
async def candidate_training_estimate(project_id: str, request: Request, validationOnly: bool = True,
                                      automaticRuns: int | None = Query(default=None, ge=1, le=4)):
    """The time of one candidate, or with ``automaticRuns`` of the whole automatic training with that budget."""
    project = _project(request)
    body = await _body(request, TrainingBody)
    if automaticRuns is not None:
        return await run_in_threadpool(_automatic_estimate, request, project, automaticRuns)
    return await run_in_threadpool(_candidate_estimate, request, project, body, validationOnly)


def _candidate_estimate(request, project, body, validation_only, *, automatic=False):
    if project["task"] == "image_enhancement" or body.restoration is not None:
        return dict(estimatedSeconds=None, basis=None)
    if project["task"] == "text_reading":
        from .ocr_learning import options
        options(project,body.advanced)
        return dict(estimatedSeconds=None,basis=None)
    state, defaults, options, _ = _training_preview(request, project, body, automatic=automatic)
    scratch = scratch_recipe.facts(state, defaults, options)
    basis = dict(_duration_basis(request, project, state, body.speed, scratch, defaults.get("backbone")),
                 device=durations.device_kind(defaults.get("getitune_device") or _server_device(request)))
    if body.advanced is not None:  # a one-button run records the sample and rounds, not advanced options
        basis["advanced"] = options
    if validation_only:
        basis["validationOnly"] = True
    # The form of a search says it at the candidate, as the page of a single training does before its start.
    return dict(durations.estimate(request, project["id"], basis), **({"fromNothing": scratch} if scratch else {}))


def _automatic_estimate(request, project, runs):
    """The sum over the candidates that an automatic training would run now, or nothing: the first candidate can end
    in seconds while the next one takes many minutes, so a partial sum would promise too little."""
    nothing = dict(estimatedSeconds=None, basis=None)
    if project["task"] not in training_options.MODELS:
        return nothing
    from . import automatic_training
    plans, _ = automatic_training.plan(request, project, runs)
    total = shortest = longest = 0
    for index, plan in enumerate(plans):
        speed, candidate, selection = automatic_training.run_settings(runs, len(plans), index, plan)
        found = _candidate_estimate(request, project, TrainingBody(speed=speed, advanced=candidate), selection,
                                    automatic=True)
        if found["estimatedSeconds"] is None:
            return nothing
        total += found["estimatedSeconds"]
        seconds = [s["seconds"] for s in (found["basis"] or {}).get("samples", [])]
        shortest += min(seconds, default=found["estimatedSeconds"])
        longest += max(seconds, default=found["estimatedSeconds"])
    return dict(estimatedSeconds=total, basis=dict(automaticRuns=len(plans), shortest=shortest, longest=longest))


@router.post("/projects/{project_id}/training", status_code=202, responses=output.json_response(output.JobResponse, 202), openapi_extra=policy('compute', StartTrainingBody))
async def start_training(project_id: str, request: Request):
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    body = await _body(request, StartTrainingBody)
    await run_in_threadpool(_start_gate, request, project, body)
    if body.candidateBudget > 1:
        if body.advanced or body.restoration or project["task"] not in training_options.MODELS:
            training_options.invalid("자동 비교는 검사 프로젝트의 기본 학습에서 사용하십시오.")
        from .training_history import visible_job
        response = await run_in_threadpool(search_jobs.submit, request, project, None, body.candidateBudget, automatic=True)
        return visible_job(response, getattr(request.state, "team_actor", None))
    if project["task"] == "image_enhancement" or body.restoration is not None:
        from .enhancement import INSPECTION_TASKS, TASK, submit
        if body.advanced or not body.restoration or project["task"] not in INSPECTION_TASKS | {TASK}:
            raise ApiV2Error(422, "enhancement_options_required", "사진 쌍 복원 설정을 입력하십시오.")
        return await run_in_threadpool(submit, request, project, body.restoration)
    from . import training_preparation
    return await run_in_threadpool(training_preparation.submit, request, project, body.speed, body.advanced)


def _start_gate(request, project, body):
    """Refusals that belong before any job exists: identical photos under two class names, and an unconfirmed
    start whose model cannot be designated. Option errors are reported first, as they always were."""
    if body.restoration is not None or project["task"] in ("text_reading", "image_enhancement"):
        return
    from . import duplicate_labels
    duplicate_labels.require_none(project, store.read_state(project))
    if project["task"] in ("detection", "segmentation"):
        options = body.advanced.model_dump(exclude_none=True) if body.advanced else {}
        module = detection if project["task"] == "detection" else segmentation
        synthesis = body.advanced.synthesis if body.advanced and project["task"] == "segmentation" else None
        counts = module.counts(store.read_state(project))
        if not counts["ready"] and not (synthesis and counts["reviewed"] >= 10 and synthesis.targetClass):
            return   # the start itself reports what is missing (not enough photos or masks) first
        blocker = _designation_blocker(project["task"], options)
        if blocker and blocker["code"] not in body.confirmations:
            _training_preview(request, project, body, preview_split=False)
            raise _confirmation_required(blocker)


def search_gate(project, candidates, confirmations):
    """The same start refusals for a candidate search as for a single training (``_start_gate``): identical photos
    under two class names, and a candidate that could not be designated without the person's confirmation."""
    from . import duplicate_labels
    state = store.read_state(project)
    duplicate_labels.require_none(project, state)
    if project["task"] in ("detection", "segmentation") and "pretrained_required" not in confirmations:
        counts = (detection if project["task"] == "detection" else segmentation).counts(state)
        if not counts["ready"]:
            return   # the search itself reports what is missing (not enough photos or masks) first
        for candidate in candidates:
            if blocker := _designation_blocker(project["task"], candidate.model_dump(exclude_none=True)):
                raise _confirmation_required(blocker)


def _prepare_split(project, state, advanced):
    stored = splits.chosen(project["task"], state)
    if (state.get(duplicate_labels.UPRIGHT) or {}).get("hashes") and (kept := splits.record(state)):
        # A background check may have joined pictures that earlier trainings used on opposite sides.
        splits.require_recorded_groups(project["task"], state, kept)
    if advanced and advanced.splitRatios is not None:
        ratios = advanced.splitRatios
        if min(ratios[:2]) <= 0 or ratios[2] < 0 or abs(sum(ratios)-1) > 1e-9:
            training_options.invalid("학습·검증·시험 비율을 확인하십시오.")
        if not ratios[2] and splits.needs_test(project["task"], state):
            training_options.invalid(f"사진이 {splits.WITH_TEST}장 이상인 프로젝트에는 시험 사진이 필요합니다. "
                                     "시험 비율을 0보다 크게 입력해 주십시오.")
        new_split = dict(ratios=ratios, seed=advanced.seed if advanced.seed is not None else 42)
        has_inspection_training = any(j["kind"] == "training" and job_model_kind(j) == "inspection"
                                      for j in state["jobs"].values())
        if has_inspection_training and stored != new_split:
            training_options.invalid("기존 학습의 분할 비율과 시드를 유지하거나 새 프로젝트에서 선택하십시오.")
        state["customSplit"] = stored = new_split
    if advanced and advanced.warmStart:
        assigned = splits.warm_assignment(project, state, advanced.warmStart, stored)
        if assigned is not None:
            return assigned
    return training_options.apply_split(project, state, **stored) if stored else None


from . import model_manifests


def _start_training(request: Request, project: dict, speed: str, advanced=None, validation_only=False, search_id=None, *, child_id, recorded_state) -> dict:
    from backend.api import routes_training
    from . import lifecycle, missed_evidence, training_preparation
    if advanced and advanced.warmStart:
        require_model_kind(project, advanced.warmStart, kind="inspection")
        model_description.require(project, advanced.warmStart)
    lifecycle.check_space(project["project_dir"])
    state = recorded_state
    search_manifest = state["jobs"][search_id].get("manifestDigest") if search_id else None
    if search_manifest:
        recorded = model_manifests.read(project, search_manifest)["state"]
        left_out = {pid: p for pid, p in recorded["photos"].items() if missed_evidence.flag(p, "carried")}
        recorded["photos"] = {pid: p for pid, p in recorded["photos"].items() if pid not in left_out}
        state = dict(inspection_region.training_state(recorded), jobs=state["jobs"],
                     frozenTrainingSplits={p["sha256"]: p["split"] for p in recorded["photos"].values() if p.get("split")})
    else:
        state = missed_evidence.trainable(project, state)
    if any(p.get("sha256") in state.get("fieldHoldout",{}) for p in state["photos"].values()):
        raise ApiV2Error(409,"holdout_overlap","학습 사진과 평가 사진이 겹칩니다.")
    from .field_learning import shares_a_part
    if shares_a_part(project, state):
        raise ApiV2Error(409, "holdout_overlap", "같은 부품의 사진이 학습 사진과 평가 사진에 함께 있습니다. 부품 키를 확인하십시오.")
    source = store.photos_dir(project)
    previous_splits = {pid:p.get("split") for pid,p in state["photos"].items()}
    kept = splits.record(state)
    assigned = _prepare_split(project, state, advanced)
    from . import duplicate_labels
    duplicate_labels.require_none(project, state)
    if project["task"] == "anomaly":
        ready = anomaly.readiness(state["photos"], kept, state=state)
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
        store.distinct_labels(counts)
        if len(counts) < 2 and not (advanced and advanced.synthesis and len(counts)==1):
            raise ApiV2Error(422, "not_enough_labels", "이름표가 두 개 이상 있어야 학습할 수 있습니다.")
        small = sorted(name for name, count in counts.items() if count < 2)
        if small:
            raise ApiV2Error(422, "not_enough_photos", f"이름표마다 사진이 두 장 이상 있어야 합니다: {', '.join(small)}")
        if assigned is None:
            store.assign_splits(state)
    for photo in state["photos"].values():
        if not splits.takes_part(project["task"], photo):
            photo["split"] = None  # left over from before its review was taken back
    splits.require_consistent(project["task"], state["photos"], kept, state)
    source = inspection_region.training_source(project, state, source)
    if project["task"] == "segmentation":
        segmentation.samples(source)

    if not any(job["kind"] == "import" and (job.get("revision") or job.get("kept")) for job in state["jobs"].values()):
        raise ApiV2Error(409, "import_not_finished", "사진 가져오기가 아직 끝나지 않았습니다.")
    config = _training_request(request, {**project, "source_dataset_dir": str(source)}, speed, patch=bool(advanced and advanced.model in training_options.PATCH_MODELS),
                               model=training_options.requested_model(project["task"], advanced),
                               input_state=state, advanced=advanced)
    from .training_device import check_frozen_memory
    check_frozen_memory(state, config.config_overrides or {})
    chosen = sample_recipe.settings(project, state, config, advanced, bool(search_id and state["jobs"][search_id].get("automatic")))
    if chosen is not None:
        training_options.configure(request, project, source, state, chosen, config, validation_only)
    elif validation_only:
        config.config_overrides["validation_only"] = True
    if state.get("enhancementRecipe"):
        from .enhancement import attach_training
        attach_training(project, state, config)

    pref = getattr(request.app.state, "device_preference", None) or "auto"
    if pref.startswith("cuda:") and config.config_overrides:
        config.config_overrides["pinned_gpu"] = int(pref.partition(":")[2] or 0)
    scratch = scratch_recipe.facts(state, config.config_overrides or {}, (config.config_overrides or {}).get("advanced"))
    options = config.model_dump(mode="json", exclude={"dataset_path"})
    if search_id is None:
        lifecycle.enforce_retention(request, project, advanced.warmStart if advanced else None, protected_source=source,exclude_job=child_id)
    if not search_manifest:
        left_out = missed_evidence.left_out(project, state)
    # Recorded misses that left the project are held out: the input record keeps them, the training files do not.
    digest = model_manifests.freeze(project, dict(state, photos={**state["photos"], **left_out}), options)
    if not search_manifest:
        photo_pages.publish_splits(project,state["photos"],previous_splits)
    if project["task"] == "classification":
        source = model_manifests.directory(project, digest) / "photos"
        config.dataset_path = str(source)
        store.write_split_manifest(project, state, source)
    _link_source(request, project, source)
    from .drift import training_baseline
    baseline = training_baseline(project,state["photos"].values())
    from .label_quality import imported_label, training_importers
    job_id = child_id
    config._search_child_id = job_id
    config._on_reserved = lambda link: training_preparation.forward_cancel(project, job_id, link.store)
    fresh = {"jobs": {}}
    from . import field_learning
    # A manifest does not say which photos came from the field. The candidates of a search share their photos.
    from_field = field_learning.search_used_field_photos(project, search_id) if search_manifest else any(
        p.get("sha256") in state.get("fieldCandidates", {}) and p.get("split") == "train"
        for p in state["photos"].values())
    used = {p["sha256"]: p["split"] for p in state["photos"].values() if p.get("sha256") and p.get("split")}
    # Which photo each trained file was: results find a wrong photo by this id even after it is moved.
    photos_at_start = {f"{store.photo_folder(p)}/{p['file']}": pid for pid, p in state["photos"].items() if p["label"]}
    store.add_job(fresh, job_id, "training", speed=speed, photos=photos_at_start, manifestDigest=digest, frozenSource=str(source),
                  driftBaseline=baseline,
                  usedFieldCandidates=from_field,
                  splitDigest=training_options.split_digest(state), validationOnly=validation_only, searchId=search_id,
                  recordedMissesLeftOut=len(left_out),
                  splitCounts={k:sum(p.get("split")==k for p in state["photos"].values()) for k in ("train","val","test")},
                  **training_importers(state["photos"].values()),
                  reviewedBy=sorted({p["reviewedBy"] for p in state["photos"].values() if not imported_label(p)
                                     if p.get("split") and p.get("reviewedBy")}),
                  durationBasis={**_duration_basis(request, project, state, speed, scratch,
                                                    (config.config_overrides or {}).get("backbone")),
                                 "device": durations.device_kind((config.config_overrides or {}).get("getitune_device") or config.device), **({"advanced": given} if advanced and (given := config.config_overrides.get("advanced")) else {}),
                                 **({"validationOnly": True} if validation_only else {})},
                  created_by=getattr(request.state, "team_actor", {}).get("username", "process-token"))
    if project["task"] == "classification":
        fresh["jobs"][job_id][model_manifests.PIXELS] = model_manifests.UPRIGHT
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
        # Another training may have recorded these photos while this one was being prepared.
        recorded_now = meta.setdefault("frozenTrainingSplits", {})
        splits.require_consistent(project["task"], state["photos"], recorded_now, meta)
        splits.remember(recorded_now, used)
        if "customSplit" in state:
            meta["customSplit"] = state["customSplit"]
        if project["task"] == "anomaly":
            meta.pop("autoOkOverride",None)
        training_preparation.check(project,job_id,"starting")
        pending = store.job_entry(project,job_id)
        receipt.update({k: pending[k] for k in ("requestedSettings", "comparison") if k in pending})
        receipt.update(inputReference=pending["inputReference"], preparing=pending["preparing"],
                       last_state="queued",stage="starting")
        db.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        photo_pages.insert_jobs(db,{job_id:receipt})
        model_manifests.check_catalogue(project, db, meta, {job_id: receipt})
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
    started = _engine(routes_training.start_training, config, request)
    if started["job_id"] != job_id:
        raise ApiV2Error(409,"idempotency_conflict","같은 키로 접수된 학습 작업이 있습니다.")
    with store.edit_job(project,job_id) as entry:
        cancelled = entry.get("last_state") == "stopping"
        entry.pop("preparing",None)
    follow_training(request, project, job_id)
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
        if isinstance(payload, dict):
            message = str(payload.get("message") or "").strip()
            details = str(payload.get("details") or "").strip()
            error = " | ".join(part for part in (message, details if details not in message else "") if part)
        elif payload:
            error = str(payload).strip()
        error = error or "학습이 실패했습니다."
        from backend.engine.training_exit import explain_exit
        error = explain_exit(error)
    elif requested:
        # Stopped only once the worker's exit is confirmed and its device reservation released; until then stopping.
        state = "stopped" if confirmed and raw not in ("running", "stopping", "queued", "disconnected") else "stopping"
    elif raw == "queued":
        state = "queued"
    elif raw == "idle" or status.get("job_id") is None:
        state, error = "failed", "학습 기록을 찾을 수 없습니다."
    else:
        state = "running"
    epoch, epochs = status.get("current_epoch"), status.get("total_epochs")
    step = status.get("current_step")
    phase = status.get("phase") or raw
    # The engine counts the current round from its first batch. The web API counts
    # finished rounds plus the steps in the next one. An epoch callback leaves the
    # last step in the engine status, so never count that batch a second time.
    if state == "running" and phase != "completed" and epoch and step and status.get("total_steps"):
        if any(isinstance(row, dict) and row.get("epoch") == epoch for row in status.get("loss_history") or []):
            step = 0
        else:
            epoch -= 1
    # Keep the job clock and round count across starts. The engine and the curve count from one each time.
    metrics = status.get("metrics") if isinstance(status.get("metrics"), dict) else {}
    previous = metrics.get("firstRounds", 0)
    if type(previous) is not int or previous < 0:
        previous = 0
    if previous:
        epoch, epochs = previous + (epoch or 0), previous + (epochs or 0)
    pending = metrics.get("scratchPending") and phase != "completed"
    if state != "running":
        stage = {"queued": "waiting"}.get(state, state)
    elif pending and (epoch or step):
        stage = "training"
    elif phase == "completed" or (epochs and epoch and epoch >= epochs
                                  and not 0 < (step or 0) < (status.get("total_steps") or 0)):
        # every round ran (the last one's steps are done); the worker is saving the model and its receipt
        stage = "finishing"
    elif not epoch and not step:
        stage = "preparing"  # the worker is starting: no training step has been reported yet
    else:
        stage = "training"
    view = {"id": job_id, "projectId": project["id"], "kind": "training", "state": state,
            "stage": stage, "engineStage": phase, "epoch": epoch,
            "epochs": epochs, "step": step,
            "steps": status.get("total_steps"), "device": status.get("device_name"),
            "cancel": {"requested": requested, "exitConfirmed": bool(cancel.get("exit_confirmed")),
                       "reservationReleased": bool(cancel.get("reservation_released"))}}
    if state == "running" and stage in ("preparing", "training") and (pending or previous):
        view["engineStage"] = "scratch_second" if previous else "scratch_first"
    if state == "queued":
        from . import waiting_trainings
        view["waitReason"] = status.get("wait_reason")
        view.update(waiting_trainings.ahead(request, job_id))
    if state == "done":
        view["modelId"] = job_id
    if error:
        view["error"] = error
        view["failureCause"] = (status.get("observation") or {}).get("cause")
    return view


def _import_view(request: Request, project: dict, job_id: str, entry: dict) -> dict:
    if "kept" in entry:
        return dict(id=job_id, projectId=project["id"], kind="import", state="done", stage="done",
                    engineStage="indexed", keptPhotoIds=entry["kept"], receivedPaths=entry.get("receivedPaths"),
                    **{"import":{"added":entry["added"], "skipped":entry["skipped"],
                                 "recordedDefects":entry.get("recordedDefects")}})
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
            "import": {"added": entry.get("added", 0), "skipped": entry.get("skipped", []),
                       "recordedDefects": entry.get("recordedDefects")}}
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


def follow_training(request, project, job_id):
    from . import inspection
    from backend.api.routes_training import training_job_manager
    # Keep only the project scope, never the original upload, cookies or credentials.
    scoped = training_history._scoped(inspection.project_request(request.app, project), project)
    def publish():
        # Legacy checkpoint lookup and evaluation read their roots from context variables.
        # A worker or restart runs without the middleware that normally sets them.
        from backend.contracts.context import current_project_context
        from backend.engine.annotation_storage import (set_request_annotation_root, set_request_project_root,
                                                       set_request_shared_scope)
        from backend.engine.dataset_loaders import set_request_split_root
        current_project_context.set(scoped.state.project_context)
        set_request_project_root(Path(project["project_dir"]))
        set_request_shared_scope(False)
        set_request_annotation_root(Path(project["annotations_dir"]))
        set_request_split_root(Path(project["dataset_dir"]) / "splits")
        return record_training(scoped, project, job_id)

    from contextvars import Context
    training_job_manager.observe_training(job_id, lambda: Context().run(publish))


def _record_training_duration(request, project, job_id, current, times):
    """The worker that accepts a finished run owns its estimate sample, including a search candidate."""
    if (current.get("durationRecorded") or not current.get("durationBasis")
            or not times.get("elapsedSeconds") or not times.get("finishedAt")):
        return
    try:
        durations.record(request, project["id"], job_id, current["durationBasis"], times["elapsedSeconds"])
        current["durationRecorded"] = True
    except Exception:
        logging.getLogger(__name__).exception("Could not record training duration for %s", job_id)


def record_training_files(project, job_id, entry, finished):
    """The worker takes the digests outside the lock, before evaluation or comparison can use them."""
    if entry.get(model_binding.NOTED):
        return
    note = {}
    model_binding.note_training(project, job_id, note, finished)
    if model_binding.NOTED in note:
        with store.edit_job(project, job_id) as current:
            if current.get("last_state") not in training_history.TERMINAL and not current.get("deletedAt"):
                current.setdefault(model_binding.NOTED, note[model_binding.NOTED])


def record_training(request, project, job_id):
    """Worker handoff, cancellation, end or recovery. Only this transition owns completion work."""
    from backend.api.routes_training import get_training_status
    with store.project_lock(project):
        entry = store.job_entry(project, job_id)
        if entry.get("last_state") in training_history.TERMINAL or entry.get("deletedAt"):
            return True
        view = _training_view(request, project, job_id)
        view = search_jobs.hold(project, entry, view)
        state = view["state"]
        if entry.get("last_state") == "stopping" and state in ("running", "queued"):
            return False
        times = _job_times(job_id, state)
        if state in training_history.TERMINAL and times["createdAt"] and not times["finishedAt"]:
            return False  # reservation release and the final ledger event still follow
    if state == "done":
        record_training_files(project, job_id, entry, times.get("finishedAt"))
    if (state == "done" and entry.get("manifestDigest") and project["task"] in ("classification", "detection")
            and not stored_results.row(project, job_id, entry).get("evaluation") and not entry.get("validationOnly")
            and not (Path(project["models_dir"]) / job_id / "patch.onnx").is_file()):
        # Store the small evaluation or start the shared results job before publishing done.
        # A results page coming next joins that job, and never runs a second comparison.
        try:
            with evaluation_jobs.only_looking():
                _evaluate(request, project, job_id)
        except NotKnownYet:
            pass
        except Exception:
            logging.getLogger(__name__).exception("v2 evaluation of %s at completion failed", job_id)
    with store.project_lock(project):
        entry = store.job_entry(project, job_id)
        if entry.get("last_state") in training_history.TERMINAL or entry.get("deletedAt"):
            return True
        if entry.get("last_state") == "stopping" and state in ("running", "queued"):
            return False
        cancel = view.get("cancel") or {}
        changed = cancel.get("requested") and cancel != entry.get("cancel")
        if entry.get("last_state") != state or changed:
            with store.edit_job(project, job_id) as current:
                current["last_state"] = state
                if changed:
                    current["cancel"] = cancel
                if state == "failed":
                    current.update(error=view.get("error"), failureCause=view.get("failureCause"))
                if state == "done":
                    _record_training_duration(request, project, job_id, current, times)
        if state in training_history.TERMINAL:
            # Readers that see done must find the measurement already queued.
            try:
                model_timing.after_training(request, project, job_id, entry, state)
            except Exception:
                logging.getLogger(__name__).exception("Could not queue model timing for %s", job_id)
    if state not in training_history.TERMINAL:
        # A completed candidate is the search's to publish in the transaction that scores it.
        return bool(entry.get("comparison") and view["stage"] == "finishing" and view.get("engineStage") == "completed")
    try:
        training_curves.observe(project, job_id, _engine(get_training_status, job_id=job_id, request=request))
    except Exception:
        logging.getLogger(__name__).exception("Could not record final training curve for %s", job_id)
    return True


def recover_trainings(app, project):
    """The engine has already recovered the attempts it still owns before the project starts."""
    from . import inspection, training_preparation
    with photo_pages.connection(project) as db:
        jobs = photo_pages.records(db, "jobs", "WHERE active=1 AND json_extract(body,'$.kind')='training'")
    for jid in jobs:
        with store.project_lock(project):
            entry = store.job_entry(project, jid)
            if entry.get("last_state") not in TRAINING_ACTIVE:
                continue
            if entry.get("preparing"):
                if entry["preparing"] == training_preparation.INSTANCE:
                    continue
                training_preparation.path(project, entry["inputReference"]).unlink(missing_ok=True)
                if entry.get("stage") != "starting":
                    training_preparation.update(project, jid, last_state="failed", stage="failed",
                                                error="준비 중 서버가 다시 시작되었습니다.")
                    continue
                with store.edit_job(project, jid) as current:
                    current.pop("preparing", None)
            if entry.get("ocrTune") or entry.get("enhancementFit"):
                from . import enhancement, ocr_learning
                engine = ocr_learning if entry.get("ocrTune") else enhancement
                engine.recover(project, jid)
                continue
        follow_training(inspection.project_request(app, project), project, jid)


def _job_view(request: Request, project: dict, job_id: str, entry: dict) -> dict:
    view = _job_state_view(request, project, job_id, entry)
    # Only the frozen training receipt describes this job. The project remains
    # editable and its current counts may still describe an earlier split.
    if entry.get("kind") == "training" and entry.get("splitCounts") is not None:
        view["splitCounts"] = entry["splitCounts"]
        view["validationOnly"] = entry.get("validationOnly", False)
    if view.get("state") == "failed" and view.get("kind") in ("training", "search"):
        cause = view.pop("failureCause", None)
        if view.get("kind") == "search":
            child = next((c for c in view.get("candidates") or [] if c.get("state") == "failed"), {})
            view["failure"] = training_history.explain(view.get("error") or child.get("error"))
        else:
            view["failure"] = training_history.explain(view.get("error"), cause, view.get("code"))
    else:
        view.pop("failureCause", None)
    return training_history.visible_job(view, getattr(request.state, "team_actor", None))


def _job_state_view(request: Request, project: dict, job_id: str, entry: dict) -> dict:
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
    if entry["kind"] == "import" and entry.get("error"):
        view["error"] = entry["error"]  # The photos were added; the labels of photos already here were not stored.
    # An idle engine has no information about a saved outcome. A partial restore must
    # neither promote an unverifiable model nor rewrite its receipt as a failed fit.
    saved_outcome = (entry["kind"] == "training" and view.get("engineStage") == "idle"
                     and entry.get("last_state") in training_history.TERMINAL)
    if saved_outcome:
        if entry["last_state"] == "done":
            raise ApiV2Error(409, "training_history_unavailable",
                             "저장된 학습 완료 기록을 이 설치에서 확인할 수 없어 모델을 사용할 수 없습니다. "
                             "서버 관리자는 원본을 보존하고 같은 시점의 프로젝트와 사용자 데이터 폴더를 원래 경로에 복구한 뒤 서버를 다시 시작하십시오.")
        view.update(state=entry["last_state"], stage=entry["last_state"],
                    error=entry.get("error"), failureCause=entry.get("failureCause"),
                    code=entry.get("code"), cancel=entry.get("cancel"))
    if entry.get("learnedNothing"):
        # The engine finished, and the comparison found that the model tells nothing apart (search_jobs.drop_unlearned).
        view.update(state="failed", stage="failed", error=entry.get("error"))
        view.pop("modelId", None)
    held = search_jobs.hold(project, entry, view)
    if not search_jobs.works_on(job_id):
        view = held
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
    # Release evidence can arrive just before the ledger commits its terminal event.
    if (not saved_outcome and entry["kind"] == "training" and view["state"] == "stopped"
            and view["createdAt"] and not view["finishedAt"]):
        view.update(state="stopping", stage="stopping")
    if entry["kind"] == "training":
        from . import progress_estimate
        active = view["state"] in ("queued", "running")
        view["timeEstimate"] = progress_estimate.training(
            view, progress_estimate.history(request, project["id"], entry) if active else None,
            key=(project["project_dir"], job_id), single_pass=project["task"] == "anomaly")
        # The worker has saved its receipt but may still be releasing the device and
        # committing the catalogue. A done response must already be usable by a comparison.
        if (entry.get("inputReference") and entry.get("last_state") in TRAINING_ACTIVE
                and view["state"] in training_history.TERMINAL and not entry.get("comparison")):
            with store.project_lock(project):
                current = store.job_entry(project, job_id)
            if current.get("last_state") in TRAINING_ACTIVE:
                view.update(state="stopping" if current["last_state"] == "stopping" else "running", stage="finishing")
                view.pop("modelId", None)
    elif not approval_revision.previewing.get() and entry.get("last_state") != view["state"]:
        with store.edit_job(project, job_id) as current:
            current["last_state"] = view["state"]
    return view


@router.get("/projects/{project_id}/jobs/{job_id}", responses=output.json_response(output.JobResponse), openapi_extra=policy('read'))
def get_job(project_id: str, job_id: str, request: Request):
    project = _project(request)
    if job_id.startswith("eval_"):
        return evaluation_jobs.status(project,job_id)
    pending = receiving.view(project, job_id)
    if pending and pending["stage"] not in ("committing", "interrupted"):
        return pending
    with store.project_lock(project):
        try:
            entry = store.job_entry(project, job_id)
        except ApiV2Error as exc:
            if exc.status == 404 and (lost := receiving.interrupted(project, job_id)):
                return lost
            raise
        if not approval_revision.previewing.get() and entry["kind"] == "import" and not entry.get("finalized"):
            _finalize_imports(request, project)
            entry = store.job_entry(project, job_id)
    return _job_view(request, project, job_id, entry)


@router.post("/projects/{project_id}/jobs/{job_id}/cancel", status_code=202, responses=output.json_response(output.JobResponse, 202), openapi_extra=policy('destructive'))
def cancel_job(project_id: str, job_id: str, request: Request):
    """Requests the stop. The job answers "stopping" until the worker's exit is confirmed and its reservation
    released; only then "stopped". A finished job cannot be cancelled (409)."""
    project = _project(request)
    if request.headers.get("if-match"):
        with store.project_lock(project):
            _check_approval_revision(request, store.preview_state(project))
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
            from .training_history import visible_job
            response = search_jobs.cancel(request, project, job_id)
            return visible_job(response, getattr(request.state, "team_actor", None))
        view = _job_view(request, project, job_id, entry)
        # A candidate that waits for its comparison has nothing left to stop; its search has.
        waits = entry.get("comparison") and search_jobs.child_view(request, project, job_id, entry)["state"] == "done"
    if view["state"] in ("done", "failed") or waits:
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

def _model(request: Request, project: dict, model_id: str, *, kind=None, require_files=True) -> dict:
    entry = require_model_kind(project, model_id, kind=kind)
    if entry.get("deletedAt"):
        raise ApiV2Error(410, "model_deleted", "저장 파일이 삭제된 모델입니다.")
    view = _job_view(request, project, model_id, entry)
    if view["state"] != "done":
        raise ApiV2Error(409, "model_not_ready",
                         "후보 시험이 끝나지 않은 후보입니다. 비교가 끝난 뒤 사용하십시오."
                         if entry.get("comparison") == "waiting" and view["state"] == "running"
                         else "학습이 끝난 모델만 쓸 수 있습니다.")
    if require_files:
        model_description.require(project, model_id)
    return entry


def _confidence(value) -> Optional[float]:
    return round(float(value), 4) if isinstance(value, (int, float)) else None


def _evaluate(request: Request, project: dict, model_id: str, override=None) -> dict:
    """Run (or load) the engine's evaluation of the model and keep it with the model, its wrong photos by photo id.

    The engine evaluates a model only while the source still holds the data it was trained on: after a photo is
    moved, added or removed it refuses (404, "데이터가 바뀌었습니다"). The kept copy lets results keep showing what the
    model got wrong, by photo id, after such a change. Raises ApiV2Error from the engine."""
    from backend.engine.getitune_runtime import classifier
    if project["task"] == "detection":
        return stored_results.detector(project, model_id, override)
    model = classifier(model_id, Path(project["models_dir"]))
    entry = stored_results.row(project, model_id)
    if "evaluation" in (entry.damaged or ()):
        raise stored_results.Unread()  # It is not made again: nobody could say what was damaged.
    search = store.job_entry(project, entry["searchId"]) if model and entry.get("validationOnly") and entry.get("searchId") else {}
    held_out = bool(model and search.get("automatic") and (search.get("selectedModelId") == model_id
                                                           or search.get("last_state") in search_jobs.TERMINAL))

    def have():
        kept = _kept_evaluation(project, model_id)
        # A candidate opened while its search was still comparing kept a validation-only evaluation.
        return None if kept and held_out and not kept.get("heldOut") and kept.get("split") == "val" else kept

    if have() is None and not entry.get("frozenSource"):
        raise ApiV2Error(409, "model_stale", "학습 입력 기록과 저장된 평가가 없습니다.")
    def make():
        return _evaluate_classes(request, project, model_id, model, entry, search, held_out)

    def aside():
        key = (project["project_dir"], model_id, model_version.version(project, model_id), entry["frozenSource"], held_out)

        def measure():
            evaluation, files = _measure(request, project, model_id, model, entry, search, held_out)
            if files is not None:
                _require_measured_files(project, model_id, files)
            return evaluation

        read_form.would_record(model_id, "frozenResults", read_form.GONE)
        return read_form.would_record(model_id, "evaluation", read_form.once(key, measure))

    return evaluation_jobs.evaluated(project, model_id, "held out" if held_out else "own", have, make, aside=aside)


def _kept_evaluation(project, model_id):
    entry = stored_results.row(project, model_id)
    if "evaluation" in entry.damaged:
        raise stored_results.Unread()
    return entry.get("evaluation")


def _evaluate_classes(request, project, model_id, model, entry, search, held_out):
    """Make the evaluation of a classification model and keep it with the project record."""
    evaluation, files = _measure(request, project, model_id, model, entry, search, held_out)
    if files is None:
        return evaluation
    with store.edit_job(project,model_id) as current:
        _require_measured_files(project, model_id, files)
        if current.get("manifestDigest") != entry.get("manifestDigest"):
            raise model_files.changed_during_evaluation()
        current["evaluation"] = evaluation
        # A selected candidate can have a validation-only view. Build its test view
        # from the new predictions. The immutable photo answers stay in evaluation.
        current.pop("frozenResults", None)
    # The validation scores and the training photos of an older model may still have been read as stored.
    evaluation_orientation.schedule(project)
    return evaluation


def _require_measured_files(project, model_id, files):
    if not files or files != model_files.digests(model_binding.folder(project, model_id)):
        raise model_files.changed_during_evaluation()


def _measure(request, project, model_id, model, entry, search, held_out):
    """The evaluation of a classification model with the files it measured, which nothing keeps yet. An evaluation that is kept
    already comes without files."""
    from backend.api.routes_evaluation import _matches_source_dataset, run_or_load_evaluation

    source = entry["frozenSource"]
    files, folder = _files_to_measure(model), model_binding.folder(project, model_id)
    before = None if files else model_files.digests(folder)
    if held_out:
        # Candidate fits saw only train/val. Once the search has chosen, the winner and every other finished
        # candidate are evaluated on the same immutable held-out photos as a normally trained model.
        from .automatic_training import evaluation_rows
        result = model.evaluate(source, rows=evaluation_rows(project, entry))
    elif model:
        rows = None
        if not _matches_source_dataset(model.root, source, "classification"):
            if search.get("automatic"):
                raise ApiV2Error(409, "search_running",
                                 "자동 학습이 아직 후보를 비교하고 있습니다. 자동 학습이 끝나면 이 후보도 시험 사진으로 평가합니다.")
            if entry.get("validationOnly"):
                raise ApiV2Error(409, "validation_only_candidate",
                                 "후보 시험에서 학습·검증 사진만으로 만든 모델이라 시험 사진 평가가 없습니다.")
            from .automatic_training import rows_after_a_move
            rows = rows_after_a_move(project, model, entry)
            if rows is None:
                raise ApiV2Error(404, "dataset_changed", "학습 이후 데이터가 바뀌었습니다.")
        kept = _kept_evaluation(project, model_id)
        if kept:
            return kept, None
        with model_manifests.refusing():
            result = model.evaluate(source, rows=rows, project_dir=project["project_dir"])
    else:
        result = _engine(run_or_load_evaluation, job_id=model_id, source_dataset_path=source,
                         local_device=_server_device(request), keep=not read_form.active())
    # Which files gave these answers: asked again before anything about them is drawn (``explanations``).
    # The earlier engine opens its files by itself and may hand back a result that it kept. While the files are the ones
    # noted at the end of the training, any result since then is theirs, and that record goes on answering. Otherwise
    # None, not nothing: a record noted earlier says nothing about this evaluation.
    noted = (entry.get(model_binding.NOTED) or {}).get("files")
    if files is None and model_files.agree(noted, before):
        measured = {}
    else:
        measured = {model_binding.EVALUATED: files.digest if files is not None else None}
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
                  # A classifier was measured just now. The earlier engine may hand back a result it kept.
                  evaluation_orientation.READ: bool(model or result.get("read_upright")), **measured,
                  **({"heldOut": True} if held_out else {}),
                  "confusion": {"labels": labels, "cells": cells} if labels and isinstance(cells, list) else None}
    return evaluation, (files.digests if files is not None else before) or {}


def _files_to_measure(model):
    """Bind a classifier to one read of its files, so that the evaluation can say which files it measured."""
    if model is None:
        return None
    try:
        files = model_files.read(model.root)
    except (OSError, ValueError) as exc:
        raise ApiV2Error(502, "engine_error", f"평가하지 못했습니다: {exc}") from None
    model_files.bind(model, files)
    return files


# The stored evaluation does not measure what inspection judges: every rule that reads it holds, as without one.
MISSING_EVALUATION = dict(reason="stored_evaluation_required", reviewAllNormal=True)


def _field_policy(project, model_id, model, state):
    from . import field_evidence
    if model is not None:
        stored_results.require(project, model_id, "validation_scores.json")
    facts = _validation_policy(model, state)
    if facts and model_binding.other_files(project, model_id):
        facts = dict(facts, **MISSING_EVALUATION)
        stands = False
    else:
        stands = not facts or evaluation_orientation.stands(project, model_id)
    from .verdict import UNSCORED, OF_TRAINING
    # A comparison reads the model with its own validation: answers that are kept with an evaluation know no field evidence.
    if not facts or facts.get("reason") in UNSCORED or state.get(OF_TRAINING):
        return facts
    if facts.get("source") == "training_crossfit":
        if facts.get("reason") == "label_added_after_training" and model.metadata["passGate"].get("cutoff") is None:
            return facts
        normal = model.metadata.get("passGate", {}).get("normalClass")
        return field_evidence.apply(project, model_id, state, dict(facts, normalLabel=normal,
            **({} if stands else MISSING_EVALUATION)))
    if "effectiveThreshold" in facts:
        return field_evidence.apply(project, model_id, state, dict(facts, missRateUpper95=None,
            normalLabel=store.normal_label(state), **(dict(reason="miss_bound_exceeded") if stands else MISSING_EVALUATION)))
    return facts if stands else dict(facts, **MISSING_EVALUATION)


def _validation_policy(model, state, *, scores=None):
    from backend.api.v2 import verdict as rule
    if model is None:
        return None
    classes = model.metadata["classes"]
    normal = rule.project_normal_classes(classes, state)
    rows = model.validation_scores() if scores is None else scores
    if not normal:
        return None
    if "passGate" in model.metadata:
        rows = rows or []
        from .classification_gate import policy
        with model_files.using(getattr(model, "files", None)):
            groups = json.loads(model_files.stored(model.root / "validation-groups.json") or "[]")
        if len(groups) != len(rows) or state.get("jobs", {}).get(model.root.name, {}).get("searchId"):
            groups = [None] * len(rows)
        facts = policy(rows, normal, model.metadata, groups, state, model.root.name)
    elif rows is not None:
        facts = rule.validation_policy(rows, normal, state.get("review_threshold"), model.metadata.get("targetReviewShare"),
                                       own=rule.own_good_class(state, normal, model.metadata))
    else:
        return None
    # Preserve the underlying approval/hold decision. Count pass candidates at
    # the saved criterion separately so a hold can never hide a would-be miss.
    cutoff, reject = facts["effectiveThreshold"], facts["effectiveDefectThreshold"]
    opened = (rule.called_good_counts(rows or [], normal, facts["ordinaryThreshold"], reject) if facts.get("noPassLine") else
              rule.validation_counts(rows, normal, cutoff, reject) if facts["reviewAllNormal"] else facts["counts"])
    held = facts["counts"] if facts["reviewAllNormal"] else rule.validation_counts(rows, normal, cutoff, reject, True)
    return dict(facts, counts=opened, heldCounts=held)


@router.get("/projects/{project_id}/models/{model_id}/results", name="model_results",
            responses=output.json_response(OCRModelResults | output.ModelResultsResponse)
            | output.json_response(output.EvaluationPending, 202),
            openapi_extra=policy('read'))
def read_model_results(project_id: str, model_id: str, request: Request, includeCurrentLabels: bool = False):
    """202 with a job when many photos have to be compared or evaluated first. Ask again when that job is done."""
    return evaluation_jobs.answered(lambda: model_results(project_id, model_id, request, includeCurrentLabels))


def model_results(project_id: str, model_id: str, request: Request, includeCurrentLabels: bool = False):
    project = _project(request)
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    entry = stored_results.row(project, model_id, require_model_kind(project, model_id, kind="managed"))
    tell_waiting = getattr(request.state, "tell_waiting", True)
    from .display_names import display_zone, model_reference
    name = model_reference(project, model_id, entry=entry, zone=display_zone(request))
    if entry.get("deletedAt"):
        from .lifecycle import pending_model_cleanup
        summary = entry.get("resultSummary")
        if not summary:
            raise stored_results.Unread()
        if "evaluationFacts" not in summary:
            from .designation import summarize
            state = store.without_photos(*store.metadata(project))
            facts = summarize(project, state, summary)
            summary = dict(summary, evaluationFacts=missed_evidence.keep_misses(project, state, model_id, entry, facts))
        return {**summary, "modelId":model_id, "deletedAt":entry["deletedAt"], "modelDisplayName":name,
                "cleanupPending":bool(pending_model_cleanup(project, {model_id: entry})),
                "manifestDigest":entry.get("manifestDigest"), "legacyModel":not bool(entry.get("manifestDigest"))}
    _model(request, project, model_id, kind="managed")
    project = _project(request)
    entry = stored_results.row(project, model_id)
    if "frozenResults" in (entry.damaged or ()) and not entry["frozenResults"]:
        raise stored_results.Unread()  # Nothing of it can be shown.
    if entry.get("inputFormatBlocked"):
        # Never run a new evaluation or derive a current operating policy from a held checkpoint.
        if "frozenResults" not in entry:
            legacy_inputs.require_usable(entry)
        from .designation import summarize
        recorded = release_answers.public(entry["frozenResults"])
        trained = model_manifests.model_state(project, model_id)
        if unread := missed_evidence.unreadable(project, model_id, entry):
            return dict(recorded, modelId=model_id, modelDisplayName=name, inputFormatBlocked=True,
                        unreadResults=unread, evaluationFacts=None, operatingEvidence=None)
        return dict(recorded, modelId=model_id, modelDisplayName=name, inputFormatBlocked=True,
                    evaluationFacts=summarize(project, trained, recorded), operatingEvidence=None)
    if "frozenResults" in entry:
        result = {**entry["frozenResults"], "modelId": model_id, "modelDisplayName": name}
        if project["task"] in ("detection", "segmentation") and "pretrainedWeights" not in result:
            if meta := stored_results.described(project, model_id, "model_meta.json"):
                from backend.engine.training_recipes import recorded_pretrained_status
                result["pretrainedWeights"] = recorded_pretrained_status(meta)
    else:
        result = _record_results(request, project, model_id, name, entry)
    if result.get("family") == "patch" and entry.get("manifestDigest") and result.get("photos"):
        from .patch_family import evaluation_photos
        result = evaluation_photos(project, entry["manifestDigest"], result)
    unread = missed_evidence.unreadable(project, model_id, None)
    if unread:
        result = dict(result, unreadResults=unread)
    # Keep both cohorts for the refusal even after removing raw scores from the public answer.
    spatial = None
    if project["task"] in ("detection", "segmentation") and not result.get("family") == "patch" and "perClass" in result:
        from .localization_gate import detection_counts, located_at, policy, segmentation_counts, validation_recall
        state = store.metadata(project)[0]
        if project["task"] == "detection" and entry.get("manifestDigest") and "training" not in unread:
            spatial = _evaluate(request, project, model_id, state.get("review_threshold"))
            latest = _detection_results(project, model_id, state, spatial)
            result.update(latest)
        result = model_manifests.evaluation_labels(project, entry.get("manifestDigest"), result)
        if "training" in unread:
            measured, counts = result, {}
        elif project["task"] == "detection":
            measured, counts = result, detection_counts(result)
        else:
            # What the model located at the threshold in force, as the gate and the refusal below count it.
            measured = dict(result, photos=located_at(result.get("photos", []), store.review_threshold(state)))
            counts = segmentation_counts(measured["photos"])
        if project["task"] == "segmentation":
            from .localization_gate import recall_first_sorting
            result["recallFirstSorting"] = recall_first_sorting(
                (p["defective"], p["score"]) for p in result.get("photos", [])
                if p.get("split") == "val" and "score" in p)
        facts = policy(project, model_id, state, {} if "training" in unread else spatial or result)
        if "training" in unread:
            facts = dict(facts, reason="model_evidence_unavailable", reviewAllNormal=True)
        if state.get("activeModelId") == model_id:
            from . import designation
            criterion = designation.operating_criterion(project, state, model_id)
            facts = designation.describe_field_policy(facts, criterion)
        result = dict(result, validationRecall=(
                          None if "training" in unread else validation_recall(project["task"], measured, counts)),
                      operatingEvidence=_evidence_view(model_id, facts, store.miss_rate_target(state), tell_waiting=tell_waiting),
                      passEvidence=dict(result.get("passEvidence") or {}, allowAutomaticPass=not facts["reviewAllNormal"]))
        result.pop("fieldConfig", None)
    assessment = None
    if project["task"] in ("classification", "anomaly"):
        live = store.read_state(project)
        # The first results request may just have recorded the held-out predictions.
        recorded = stored_results.row(project, model_id, live["jobs"][model_id])
        if project["task"] == "classification":
            from . import classification_assessment
            assessment = missed_evidence.or_unknown(
                project, model_id, lambda: classification_assessment.read(project, live, model_id, recorded))
            if assessment:
                result = dict(result, validationPolicy=assessment.policy)
                if assessment.forecast:
                    result["settingsForecast"] = dict(assessment.forecast, settingsRevision=_policy_revision(live))
        result = dict(result, operatingEvidence=_operating_evidence(project, model_id, result, live, tell_waiting=tell_waiting))
        if includeCurrentLabels and project["task"] == "classification":
            # Keep frozenResults and every mistake's training answer unchanged. The correction UI
            # needs a separate, current revision even when the photo was relabelled or removed.
            labels = set(store.all_labels(live))
            targets = {}
            for mistake in result.get("mistakes") or []:
                pid = (mistake.get("photo") or {}).get("id")
                if pid:
                    photo = live["photos"].get(pid)
                    targets[pid] = None if photo is None else dict(
                        label=photo.get("label"), revision=photo.get("revision", 0),
                        predictionAvailable=mistake.get("prediction") in labels)
            result = dict(result, currentLabels=targets)
    from .designation import needs_pretrained_file, summarize
    state, counts = store.metadata(project)
    facts_state = store.without_photos(state, counts)
    if project["task"] == "classification" and result.get("mistakes"):
        result = dict(result, mistakes=missed_evidence.mistake_kinds(project, model_id, entry, facts_state, result["mistakes"]))
    if project["task"] in ("detection", "segmentation"):
        from .localization_gate import inspection_refusal
        result = dict(result, pretrainedRequired=needs_pretrained_file(project, model_id),
                      inspectionRefusal=None if model_binding.other_files(project, model_id, entry) else
                      inspection_refusal(project["task"], spatial or result, store.review_threshold(state)))
    if inspection_region.lost_in_search(project, entry):
        result = dict(result, regionLostInTraining=True)
    from . import field_learning
    if field_learning.designated_uncompared(project, state, model_id):
        result = dict(result, designatedUncompared=True)
    # A held-out result that cannot be replayed keeps its stored figures (never fewer misses).
    replayed = assessment and not (result.get("split") == "test" and assessment.unavailable(recorded))
    counted = result
    if project["task"] == "segmentation" and not unread:
        # The photos stay as the training left them, with the criterion of the training (``threshold``). What is counted of
        # them is what the pass counts, at the criterion in use: the facts, the recall and the sums of this answer.
        from .localization_gate import counted_at
        counted = counted_at(result, store.review_threshold(state))
        result = dict(result, **{key: counted[key] for key in ("perClass", "passEvidence") if key in result})
    evaluation = None if unread else (
        assessment.facts(result.get("split")) if replayed else summarize(project, facts_state, counted))
    if evaluation and project["task"] == "classification":
        evaluation = missed_evidence.keep_misses(project, facts_state, model_id, recorded, evaluation,
                                                 assessment if replayed else None)
    if evaluation:
        evaluation = evidence_units.counted(state, entry, evaluation)
    notice = evaluation_orientation.notice(project, model_id, entry)
    files = model_binding.evaluation_notice(project, model_id, entry) if evaluation or result.get("photos") else None
    required = evaluation_orientation.required(project, model_id, entry, state=state)
    latest = model_binding.current_evaluation(project, model_id, entry, state)
    if files and files["status"] != "noted" and not latest and not required and "training" not in unread:
        required = dict(status="files", photos=0, unread=0, canReevaluate=files["canReevaluate"],
                        evaluatedAt=files.get("evaluatedAt") or result.get("evaluatedAt"),
                        reevaluatedAt=files.get("reevaluatedAt"))
    return dict(release_answers.public(result), evaluationFacts=evaluation, **({"evaluationOrientation": notice} if notice else {}),
                **({"currentEvaluation": latest} if latest else {}),
                **({"evaluationRequired": required} if required else {}),
                **({"evaluationFiles": files} if files else {}))


def _operating_evidence(project, model_id, result, state=None, *, tell_waiting=True):
    if state is None:
        state = store.read_state(project)
    target = store.miss_rate_target(state)
    anomaly_task = project["task"] == "anomaly"
    recorded = result if anomaly_task else result.get("validationPolicy") or {}
    missing = dict(modelId=model_id, status="no_evidence", reason="no_recorded_policy", missRateTarget=target)
    if not anomaly_task and not recorded:
        return missing
    if anomaly_task and "missRateUpper95" not in recorded and not recorded.get("onlyGoodCalibration"):
        # Earlier anomaly releases stored the scored cohort instead of the gate.
        # Reconstruct only from an actual immutable score file and its recipe.
        root = Path(project["models_dir"]) / model_id
        if not (anomaly_task and result.get("photos") and (root / "anomaly-results.json").is_file()
                and (root / "patchcore-input.json").is_file()):
            return missing
    def read():
        if anomaly_task:
            return _anomaly_data(project, model_id, state)[2]
        from backend.engine.getitune_runtime import classifier
        return _field_policy(project, model_id, classifier(model_id, Path(project["models_dir"])), state) or {}

    facts = missed_evidence.or_unknown(project, model_id, read)
    if facts is None:
        return dict(missing, reason="model_evidence_unavailable")
    if "missRateUpper95" not in facts and not facts.get("onlyGoodCalibration"):
        return missing
    if state.get("activeModelId") == model_id:
        from . import designation
        criterion = designation.operating_criterion(project, state, model_id)
        facts = designation.describe_field_policy(facts, criterion)
    return _evidence_view(model_id, facts, target, tell_waiting=tell_waiting)


def _evidence_view(model_id, facts, target, *, tell_waiting=True):
    """``tell_waiting``: whether the account asking is told which photos wait for their second person
    (``access.enforce``). For the others such a photo is one more photo to decide."""
    if not tell_waiting and (field := facts.get("fieldEvidence")):
        field = {key: value for key, value in field.items() if key != "secondChecksPending"}
        if waiting := field.get("waitingForReview"):
            from .decision_reasons import SOURCE_WAITING

            waiting = {key: value for key, value in waiting.items() if key != "secondCheck"}
            if waiting.get("returnedFor") == SOURCE_WAITING:   # it says as much of the photo it repeats (``neutral_rows``)
                waiting["returnedFor"] = None
            field["waitingForReview"] = waiting
        facts = dict(facts, fieldEvidence=field)
    n = facts.get("independentDefects", 0)
    misses = facts.get("independentMisses", 0)
    held = bool(facts.get("reason") and not facts.get("autoOkOverride"))
    status = "held" if held else "open"
    if facts.get("autoOkOverride"):
        status = "manager_release"
    elif not held and facts.get("onlyGoodCalibration") and not facts.get("verified"):
        status = "unverified_pass"
    return release_answers.public(dict(
                modelId=model_id, status=status, passCriterion=facts.get("passCriterion"), registeredUnits=facts.get("registeredUnits"),
                verifiedOpenedUnits=facts.get("verifiedOpenedUnits"), missRateTarget=target,
                independentDefects=n, independentMisses=misses, caught=None if misses is None else n-misses,
                **{key: facts.get(key) for key in ("caughtParts", "missedRecords", "missedRecordsOfOtherRules",
                   "missUnknownRecords", "reason", "remedy", "missRateUpper95", "additionalZeroMissDefectsNeeded",
                   "autoOkOverride", "onlyGoodCalibration", "targetReviewShare", "validationReviewRanking",
                   "fieldEvidence", "reentryEvidence", "verified", "closedAgainReason", "passLine")},
                validationDefects=(facts.get("fieldConfig") or {}).get("validationDefects", n),
                validationMisses=(facts.get("fieldConfig") or {}).get("validationMisses", misses),
                threshold=facts.get("effectiveThreshold", facts.get("threshold"))))


def _record_results(request, project, model_id, name, entry, *, retry=True):
    basis = entry.get("manifestDigest"), entry.get("evaluation")
    folder = Path(project["models_dir"]) / model_id
    if entry.get("manifestDigest") or entry.get("enhancementFit") or project["task"] == "text_reading":
        result = _model_results(request, project, model_id)
    else:
        result = _legacy_results(project, model_id, folder, entry)
    meta = folder / ("patchcore-input.json" if project["task"] == "anomaly" else "model_meta.json")
    if meta.is_file():
        saved = stored_results.described(project, model_id, meta.name)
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
    if project["task"] == "text_reading":
        # A reader's recipe and metadata are written once when it is made, so there is nothing to freeze.
        # Reading it records nothing, and an approval card can read it without changing the project.
        return result
    if read_form.active():
        # A card or a tool states the results. Only the product's own first reading, or an approved designation, keeps them.
        return read_form.would_record(model_id, "frozenResults", result)
    with store.edit_job(project,model_id) as current:
        if basis == (current.get("manifestDigest"), current.get("evaluation")):
            return current.setdefault("frozenResults", result)
    if retry:
        return _record_results(request, project, model_id, name, current, retry=False)
    return result


def _legacy_results(project, model_id, folder, entry):
    """Never initiate engine evaluation or infer historic policy from today's catalogue."""
    result = dict(modelId=model_id, task=project["task"])
    if summary := stored_results.summary(entry):
        return {**result, **summary}
    if evaluation := stored_results.row(project, model_id, entry).get("evaluation"):
        return {**result, **{k: evaluation[k] for k in (
            "split", "usedForSelection", "correct", "total", "evaluatedAt", "confusion", "mistakes"
        ) if k in evaluation}}
    saved = folder / "detection_evaluation.json"
    if saved.is_file() and not saved.is_symlink():
        return {**result, **{k: v for k, v in stored_results.file(project, model_id, saved.name).items()
                             if k not in ("validationScores", "testScores", "validation", "measuredWith")}}
    for name in ("patch-results.json", "segmentation-results.json", "anomaly-results.json", "validation-only.json"):
        saved = folder / name
        if saved.is_file() and not saved.is_symlink():
            result["photos"] = stored_results.file(project, model_id, name)
            if name == "segmentation-results.json":
                from .localization_gate import segmentation_counts, validation_recall
                result["validationRecall"] = validation_recall("segmentation", result, segmentation_counts(result["photos"]))
            return result
    raise ApiV2Error(409, "model_stale", "학습 입력 기록과 저장된 평가가 없습니다.")


_detection_results = stored_results.detection_results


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
    state = model_manifests.model_state(project, model_id)
    stale = False
    try:
        evaluation = _evaluate(request, project, model_id, state.get("review_threshold"))
    except ApiV2Error as exc:
        kept = stored_results.row(project, model_id).get("evaluation")
        if exc.status != 404 or kept is None:
            if exc.status == 404:  # the engine's "data changed since training", with no kept evaluation
                raise ApiV2Error(409, "model_stale", exc.message) from None
            raise
        evaluation, stale = kept, True
    if project["task"] == "detection":
        return dict(_detection_results(project, model_id, state, evaluation),
                    stale=detection.signature(state) != state["jobs"][model_id]["signature"])
    duplicates = _duplicates(state)
    mistakes = [{"photo": (_photo_view(project, state, m["photoId"], duplicates)
                           if m.get("photoId") in state["photos"] else None),
                 **{k: m.get(k) for k in ("name", "truth", "prediction", "confidence", "summary")}}
                for m in evaluation.get("mistakes") or []]
    from backend.engine.getitune_runtime import classifier
    from .explanations import result_photos
    model = classifier(model_id, Path(project["models_dir"]))
    if model is not None:
        stored_results.require(project, model_id, "validation_scores.json")
    policy = _validation_policy(model, state)
    explanation_photos = result_photos(project, model, model_id, state, evaluation=evaluation)
    return {"modelId": model_id, "stale": stale, "validationPolicy": policy,
            **({"explanationPhotos": explanation_photos} if explanation_photos is not None else {}),
            **{k: evaluation.get(k) for k in ("split", "usedForSelection", "correct", "total", "evaluatedAt", "confusion")},
            "mistakes": mistakes}


@router.post("/projects/{project_id}/models/{model_id}/predict", responses=output.json_response(output.PredictionResponse), openapi_extra=policy('upload', upload='file'))
async def predict(project_id: str, model_id: str, request: Request, explain: bool = False):
    """Multipart with one image in ``file``."""
    from . import drift_watch
    project = _project(request)
    arrived = drift_watch.arrival((await run_in_threadpool(store.metadata, project))[0])
    if project["task"] not in ("detection","anomaly","segmentation","text_reading","image_enhancement"):
        _classification(project)
    try:
        form = await request.form(max_files=2, max_fields=5)
    except Exception as exc:
        logging.getLogger(__name__).exception("Could not read uploaded photos")
        raise ApiV2Error(422, "invalid_request", "사진을 읽지 못했습니다. 사진을 확인한 뒤 다시 시도하십시오.") from exc
    try:
        charge(request, (v for _, v in form.multi_items()))
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise ApiV2Error(422, "no_files", "판정할 사진을 file 필드에 넣으십시오.")
        data = await upload.read(MAX_FILE_BYTES + 1)
        name = upload.filename or "photo.png"
        inline = form.get("preview") == "inline"
    finally:
        await form.close()
    if len(data) > MAX_FILE_BYTES:
        raise ApiV2Error(413, "too_large", "사진이 너무 큽니다 (50 MiB 이하).")
    started = time.monotonic()
    with store.one_reading():
        # A photo that cannot be judged is refused with its own reason, whatever is known about the model.
        await run_in_threadpool(require_original_bytes, data)
        from . import inspection
        stamp = await run_in_threadpool(inspection.carry.runtime_stamp, Path(project["models_dir"]) / model_id)
        try:
            files = await run_in_threadpool(_files_for_answer, project, model_id)
        except model_binding.Changed as exc:
            # The same answer as in an inspection: a photo for a person, and nothing that this model says about it.
            return dict(modelId=model_id, name=name, prediction=None, confidence=None, verdict="REVIEW", reason=exc.code,
                        heldModelGood=False, processingMs=round((time.monotonic() - started) * 1000, 2))
        # One read of the model and one of the region: for the verdict and for the picture that explains it.
        region = await run_in_threadpool(inspection_region.for_prediction, project)
        with model_files.using(files), inspection_region.using(region):
            result = await run_in_threadpool(_predict, request, project, model_id, data, name)
        # Drawing and delivering a map is display: it is not part of the time that judging took.
        judged = round((time.monotonic() - started) * 1000, 2)
        if explain and project["task"] != "image_enhancement":
            from . import explanation_access
            from .explanations import REASONS, single
            from .inspection import actor
            try:
                with model_files.using(files), inspection_region.using(region):
                    preview = await run_in_threadpool(single, project, model_id, data, result.get("prediction"), inline=inline)
                if project["task"] == "classification" and preview.get("heatmapUrl"):
                    # Before the map is handed out: without the note there is no map.
                    try:
                        await run_in_threadpool(explanation_access.note_fresh_map, project, request, actor(request), model_id, data)
                    except Exception:
                        logging.getLogger(__name__).exception("A map of a photo waiting for its second person was not noted")
                        preview = {k: v for k, v in preview.items() if k not in ("heatmapUrl", "heatmapLabel")}
                        preview["explanationReason"] = REASONS["failed"]
                for key, value in preview.items():
                    result.setdefault(key, value)
            except (OSError, ValueError, SyntaxError):
                logging.getLogger(__name__).exception("Prediction preview unavailable")
        await run_in_threadpool(inspection_region.recheck, project, result)
        if project["task"] != "image_enhancement":
            with model_files.using(files), inspection_region.using(region):
                result = await run_in_threadpool(inspection.judge_single, project, model_id, result, arrived, files, stamp)
    from .field_evidence import ANSWER
    result.pop(ANSWER, None)   # for the records of an inspection and of a line
    return dict(result, processingMs=judged)


def _files_for_answer(project, model_id):
    """The one read a single answer rests on. A picture enhancement gives no verdict and reads its own files."""
    require_model_kind(project, model_id)
    if project["task"] == "image_enhancement":
        return None
    try:
        return model_binding.load(project, model_id)
    except (OSError, ValueError) as exc:
        # No photo was looked at yet: another photo does not help here.
        logging.getLogger(__name__).exception("The files of model %s could not be read for a photo", model_id)
        why = str(exc) if isinstance(exc, model_files.Linked) else "모델 파일을 읽을 수 없습니다."
        raise ApiV2Error(502, "model_files_unreadable",
                         f"{why} 사진은 판정하지 않았습니다. 서버 관리자에게 이 모델의 파일을 확인하도록 요청하십시오.") from exc


def _photo_state(project, model_id, entry):
    """The settings of now that judge one photo. No photo and no other model is read for it."""
    state, counts = store.metadata(project)
    return store.copied(store.without_photos(state, counts), jobs={model_id: entry})


def _predict(request: Request, project: dict, model_id: str, data: bytes, name: str, *, policy_state=None, runtime=None, audit=False) -> dict:
    # A bound runtime brings the files it was opened from: settings and stored scores come from the same read.
    with model_files.using(getattr(runtime, "files", None)):
        return _predict_photo(request, project, model_id, data, name, policy_state=policy_state, runtime=runtime, audit=audit)


def _predict_photo(request, project, model_id, data, name, *, policy_state, runtime, audit):
    from backend.engine.enhancement_runtime import LEARNED
    require_original_bytes(data)
    entry = require_model_kind(project, model_id)
    spec = entry.get("enhancement")
    if spec:
        sidecar = model_description.require(project, model_id)
        if sidecar.get("enhancement") != spec:
            raise ApiV2Error(409, "enhancement_mismatch", "학습에 기록된 화질 개선 레시피를 확인하십시오.")
    try:
        if policy_state is None:
            policy_state = _photo_state(project, model_id, entry)
        model_input, region = inspection_region.prepare(project, data, policy_state)
    except inspection_region.READ_ERRORS:
        logging.getLogger(__name__).exception("Inspection region unavailable")
        return inspection_region.unreadable(model_id, name)
    result = inspection_region.finish(_predict_model(request, project, model_id, model_input, name, policy_state=policy_state, runtime=runtime), region)
    if (project["task"] == "classification" and not result.get("processingError")
            and (policy_state or store.metadata(project)[0]).get("normalLabelRequired")):
        result.update(verdict="REVIEW", reason="normal_label_required", heldModelGood=False)
    if spec and not audit:
        result["enhancement"] = spec
        if spec["method"] in LEARNED and result.get("reason") != "normal_label_changed":
            from .field_evidence import keep_answer
            keep_answer(result)
            result.update(verdict="REVIEW", reason="learned_enhancement_requires_review")
    return result


def _predict_model(request: Request, project: dict, model_id: str, data: bytes, name: str, *, policy_state=None, runtime=None) -> dict:
    """The classifier's top label and confidence for every classification project; the verdict (OK / NG / REVIEW,
    or null without a normal label) comes from verdict.py."""
    with model_files.using(getattr(runtime, "files", None)):
        return _predict_from(request, project, model_id, data, name, policy_state=policy_state, runtime=runtime)


def _predict_from(request, project, model_id, data, name, *, policy_state, runtime):
    """``runtime`` decides what kind of model this is. Only without one is the folder looked at, and with the files of
    this answer in force (``model_files.bundle``) a runtime opened here is bound to them."""
    import numpy as np
    from PIL import Image, ImageOps, UnidentifiedImageError
    from backend.api.routes_evaluation import _evaluation_class_semantics
    from backend.engine.checkpoint_paths import trusted_checkpoint
    with inspection_writes.prediction_write():  # reading the model can update its training receipt
        _model(request, project, model_id)
    if project["task"] == "image_enhancement":
        from .enhancement import prediction
        return prediction(project, model_id, data, name)
    if project["task"] == "text_reading":
        from .ocr_family import prediction
        return prediction(project, model_id, data, name)
    from backend.engine.patch_runtime import Runtime, load
    held = model_files.bundle(Path(project["models_dir"]) / model_id)

    def opened_here(made):
        return model_files.bind(made, held) if made is not None and held is not None else made

    if runtime is not None:
        patch = runtime if isinstance(runtime, Runtime) else None
    elif held is None or "patch.onnx" in held:
        patch = opened_here(load(Path(project["models_dir"]) / model_id))
    else:
        patch = None
    if patch:
        from backend.engine.patch_runtime import save_overlay
        result = patch.predict(io.BytesIO(data))
        digest = save_overlay(Path(project["models_dir"]) / model_id, result)
        from .inspection import lacks_one_good_class
        if lacks_one_good_class(project, policy_state or store.without_photos(*store.metadata(project)), meta=patch.meta):
            result.update(verdict="REVIEW", reason="normal_label_changed", heldModelGood=False)
        return dict(modelId=model_id, name=name, **result,
                    heatmapUrl=_heatmap_url(project, model_id, digest) if digest else None)
    if project["task"] == "anomaly":
        if runtime is None and held is not None:
            from backend.engine.patchcore_runtime import Model
            runtime = opened_here(Model(held.root))
        return _anomaly_predict(project,model_id,data,name,policy_state, *([runtime] if runtime is not None else []))
    try:
        with Image.open(io.BytesIO(data)) as opened:
            opened.verify()
        with Image.open(io.BytesIO(data)) as opened:
            rgb = np.array(ImageOps.exif_transpose(opened).convert("RGB"))
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "이미지로 읽을 수 없는 파일입니다.") from None
    if project["task"] == "segmentation":
        if runtime is None and held is not None:
            from backend.engine.segmentation_runtime import Segmenter
            runtime = opened_here(Segmenter(held.root))
        return segmentation.predict(project,model_id,rgb,name,policy_state,runtime=runtime)
    from backend.engine.getitune_runtime import classifier
    try:
        if project["task"] == "detection":
            from backend.engine.getitune_detection import Detector
            from .verdict import detection_threshold, detection_verdict
            image = Image.fromarray(rgb)
            detector = runtime or opened_here(Detector(project, model_id))
            state = policy_state if policy_state is not None else store.read_state(project)
            threshold = detection_threshold(detector.meta, state.get("review_threshold"))
            floor = min(threshold, max(.3, threshold - .2))
            boxes = detector.predict(image, minimum_score=floor)
            truncated = detector.overflow_score is not None
            verdict = "REVIEW" if truncated else detection_verdict(boxes, threshold)
            reason = "box_limit" if truncated else None
            if verdict == "OK":
                from .localization_gate import measured_counts, policy
                with inspection_writes.prediction_write():  # a changed threshold can require a new evaluation
                    gate = missed_evidence.or_unknown(project, model_id, lambda: policy(
                        project, model_id, state, measured_counts(project, model_id, state.get("review_threshold"), detector)))
                if not gate or gate["reviewAllNormal"]:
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
        model = runtime
        if model is None and (held is None or "classifier.onnx" in held):
            model = opened_here(classifier(model_id, Path(project["models_dir"])))
        if model:
            prediction, confidence = model.predict(Image.fromarray(rgb))
            metadata = model.metadata
        else:
            checkpoint = trusted_checkpoint(model_id)
            if held is not None and checkpoint is not None:
                # The earlier format is judged from the checkpoint that was read and hashed, once per inspection.
                checkpoint = held.held(model_files.CHECKPOINT) if model_files.CHECKPOINT in held else None
            if checkpoint is None:
                raise ApiV2Error(409, "model_not_ready", "이 모델의 학습 결과 파일을 찾을 수 없습니다.")
            from backend.engine.trainer import infer
            result = infer("classification", checkpoint, rgb, device=_server_device(request))
            metadata = result.metadata
            prediction = result.predictions.get("predicted_class")
            confidence = result.predictions.get("confidence")
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        logging.getLogger(__name__).exception("Prediction failed for model %s", model_id)
        raise ApiV2Error(502, "engine_error", "모델이 이 사진을 판정하지 못했습니다. 다른 사진으로 다시 시도하십시오.") from exc
    classes = [str(name) for name in (metadata.get("classes") or [])]
    roles = (_evaluation_class_semantics({**metadata, "classes": classes}, "classification") or {}).get("roles")
    confidence = _confidence(confidence)
    from backend.api.v2 import verdict as rule
    state = policy_state or store.read_state(project)
    normal = rule.project_normal_classes(classes, state, roles)
    if not rule.one_good_class(state, normal):   # ``inspection.lacks_one_good_class``
        return {"modelId": model_id, "name": name, "prediction": prediction, "confidence": confidence,
                "verdict": "REVIEW", "reason": "normal_label_changed", "heldModelGood": False}
    own = rule.own_good_class(state, normal, metadata)
    policy = missed_evidence.or_unknown(project, model_id, lambda: _field_policy(project, model_id, model, state),
                                        _unread_policy(state))
    threshold = store.review_threshold(state)
    if policy:
        threshold = policy["effectiveThreshold" if prediction in normal else "effectiveDefectThreshold"]
    decision = rule.verdict(prediction, confidence, normal, threshold)
    held = decision == "OK" and (not own or not policy or policy["reviewAllNormal"])
    reason = "normal_label_changed" if prediction in normal and not own else None
    if held:
        decision = "REVIEW"
        from .field_evidence import DRIFT_REASONS
        if (policy or {}).get("reason") in ("label_added_after_training", *DRIFT_REASONS):
            reason = policy["reason"]
    return {"modelId": model_id, "name": name, "prediction": prediction, "confidence": confidence,
            "verdict": decision, "heldModelGood": held, **({"reason": reason} if reason else {})}


@router.put("/projects/{project_id}/photos/{photo_id}/annotation", responses=output.json_response(output.PhotoChanged), openapi_extra=policy('write', detection.Annotation))
async def put_annotation(project_id: str, photo_id: str, request: Request):
    project = _project(request)
    if project["task"] != "detection":
        raise not_available("박스 주석")
    body = await _body(request, detection.Annotation)
    return await run_in_threadpool(_put_annotation, request, project, photo_id, body)


def _put_annotation(request, project, photo_id, body):
    with store.transaction(project, few=True) as state:
        _refuse_while_busy(request, project, "박스를 수정", photo_edit=True)
        from .access import check_photo_claim
        check_photo_claim(request, state, photo_id)
        from .label_requests import identity, refuse_open
        refuse_open(state, [photo_id], identity(request))
        photo = _photo(project, state, photo_id)
        legacy_inputs.require_readable(photo)
        if not state.get("directionEnabled") and any(b.rotated and b.rotated.direction is not None for b in body.boxes):
            raise ApiV2Error(422,"direction_disabled","방향 있음 설정을 먼저 선택하십시오.")
        before = dict(photo)
        detection.update(photo, body, state.get("labels", []))
        if body.reviewed:
            from .label_requests import refuse_missed_to_good
            refuse_missed_to_good(project, state, {photo_id: before}, {photo_id: photo}, user=identity(request))
            from .prelabel import require_separate_confirmation
            require_separate_confirmation(project, state, photo_id)
            photo.pop("pendingLabel", None)
            photo["reviewedAt"] = time.time()
            photo["reviewedBy"] = getattr(request.state, "team_actor", {}).get("username", "process-token")
        else:
            from .label_requests import keep_found_misses
            keep_found_misses(project, dict(state, photos={photo_id: before}), [photo_id], into=state)
            photo.pop("reviewedBy", None)
            photo.pop("reviewedAt", None)
        return {"inputChanges": _input_changes(project, state), "photo": _photo_view(project, state, photo_id), "counts": detection.counts(state)}


@router.get("/projects/{project_id}/models/{model_id}/evidence/photos/{photo_id}/{rendition}", response_class=Response,
            responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}}, openapi_extra=policy("read"))
def model_photo(project_id: str, model_id: str, photo_id: str, rendition: Literal["original", "preview", "thumbnail", "mask"],
                request: Request, size: int | None = None):
    from PIL import Image, ImageOps
    project = _project(request)
    with store.project_lock(project):
        if rendition == "original":
            from .access import require_action, role
            require_action(role(store.metadata(project)[0], getattr(request.state, "team_actor", None)), "export")
        entry = require_model_kind(project, model_id, kind="managed")
        if entry.get("deletedAt") or not entry.get("manifestDigest"):
            raise not_found("모델의 원본 사진")
        photo = _photo(project, model_manifests.model_state(project, model_id), photo_id)
        if rendition == "mask":
            if project["task"] != "segmentation" or not photo.get("maskPng"):
                raise not_found("학습에 사용한 정답 마스크")
            return segmentation.mask_response(photo)
        path = model_manifests.object_path(project, photo["sha256"])
        if rendition != "original":
            if issue := legacy_inputs.source_issue(project, photo):
                raise ApiV2Error(422, issue, INPUT_GUIDANCE[issue])
            edge = max(32, min(size or (256 if rendition == "thumbnail" else 2048), 2560))
            return Response(_cached_jpeg(path, photo["sha256"], edge, rendition == "preview"), media_type="image/jpeg")
        with Image.open(path) as image:
            require_original(image)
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
        photo = json.loads(row[0])
        legacy_inputs.require_readable(photo)
        try:
            with Image.open(model_manifests.preserve(project, photo)) as image:
                out = io.BytesIO()
                ImageOps.exif_transpose(image).convert("RGB").save(out, format="PNG")
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.") from None
    return Response(out.getvalue(), media_type="image/png", headers={"Cache-Control": "private"})


def _anomaly_data(project, model_id, policy_state=None, *, operating=True):
    from backend.engine.checkpoint_paths import trusted_job_dir

    root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
    if root and model_files.bundle(root) is None:
        with model_manifests.refusing():
            training_options.finish_evidence(project, root, "anomaly")
    rows = stored_results.file(project, model_id, "anomaly-results.json") if root else None
    if rows is None:
        raise not_found("이상 탐지 모델")
    saved = stored_results.described(project, model_id, "patchcore-input.json")
    return root, rows, _anomaly_facts(project, model_id, rows, saved, policy_state, operating=operating)


def _anomaly_facts(project, model_id, rows, saved, policy_state, *, operating=True):
    state = policy_state if policy_state is not None else store.read_state(project)
    facts = anomaly.assessment(rows, state, model_id, saved.get("targetReviewShare"),
                               require_release=saved.get("anomalyPolicyVersion") == 3, field_gate=operating)
    from . import field_evidence
    if model_binding.other_files(project, model_id):
        facts = dict(facts, **MISSING_EVALUATION)
    if operating and (facts.get("onlyGoodCalibration") or "missRateUpper95" in facts):
        facts = field_evidence.apply(project, model_id, state, facts)
    return facts


def _heatmap_url(project, model_id, key):
    return f"/api/v2/projects/{project['id']}/models/{model_id}/heatmaps/{key}"


def _anomaly_results(project, model_id):
    state = model_manifests.model_state(project, model_id)
    _, rows, facts = _anomaly_data(project, model_id, state, operating=False)
    photos = state["photos"]
    for row in rows:
        row.pop("scoresDigest", None)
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
        for polygon in row.get("polygons") or []:
            polygon["overlaps"] = polygon["score"] >= facts["threshold"]
    return dict(modelId=model_id, photos=rows, **facts)


def _anomaly_predict(project, model_id, data, name, policy_state=None, runtime=None):
    """``runtime``: a bound ``patchcore_runtime.Model``. Scores and cutoff then come from its files as well."""
    output = dict(modelId=model_id, name=name, regions=[], score=None, verdict="REVIEW",
                  heatmapUrl=None, threshold=None, reason="model_evidence_unavailable", autoOkOverride=None)
    try:
        with model_files.using(getattr(runtime, "files", None)):
            root, _, facts = _anomaly_data(project, model_id, policy_state)
        output.update(facts)
        from backend.engine.patchcore_runtime import evaluate, render
        from .image_cache import save_encoded_mask
        scores, _ = evaluate(root, io.BytesIO(data), **({"model": runtime} if runtime is not None else {}))
        png, regions = render(scores, facts["threshold"])
        key = save_encoded_mask(store.v2_dir(project), model_id, png, (scores.shape[1], scores.shape[0]))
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
        fault = anomaly.capture_fault(score, facts, data)
        if fault:
            from .field_evidence import keep_answer
            keep_answer(output)
            # Not a defect measurement, and never a pass: a person looks at the capture.
            output.update(verdict="REVIEW", reason=anomaly.CAPTURE_FAULT, heldModelGood=False, captureFault=fault)
    except (inspection_writes.InspectionStopped, NotKnownYet):
        raise   # an evaluation that a job is making is no failure of this photo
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

    project = _project(request)
    _model(request, project, model_id, kind="inspection")
    from .image_cache import mask_path, read_intact, save_mask
    from PIL import Image

    if re.fullmatch("[0-9a-f]{64}", key):
        root = Path(project["models_dir"]) / model_id
        folder = root / "patch-heatmaps"
        image = folder / (key + ".jpg")
        if not any(p.is_symlink() for p in (root.parent, root, folder)) and (data := read_intact(image, key)):
            return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private"})
        if not (data := read_intact(mask_path(store.v2_dir(project), model_id, key), key)):
            raise not_found("히트맵")
        return Response(data, media_type="image/png", headers={"Cache-Control": "private"})
    root, rows, facts = _anomaly_data(project, model_id)
    row = next((r for r in rows if r["photoId"] == key and r["score"] is not None), None)
    if store.PHOTO_ID.fullmatch(key) and row:
        from . import anomaly_scores
        png, _ = render(anomaly_scores.read(project, model_id, root, row), facts["threshold"])
        with Image.open(io.BytesIO(png)) as overlay:
            digest = save_mask(store.v2_dir(project), model_id, overlay)
        return FileResponse(mask_path(store.v2_dir(project), model_id, digest),
                            media_type="image/png", headers={"Cache-Control": "private, no-store"})
    stored = read_intact(root / "heatmaps" / (key + ".png"), key) if re.fullmatch("[0-9a-f]{32}", key) else None
    if not stored:
        raise not_found("히트맵")
    return Response(stored, media_type="image/png", headers={"Cache-Control": "private, no-store"})


class AutoOkBody(BaseModel):
    expectedRegionRevision: int = Field(default=0, ge=0, strict=True)
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    writtenReason: str | None = Field(default=None, max_length=500)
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
    written_reason = (body.writtenReason or "").strip()
    with store.transaction(project) as state:
        from . import designation
        designation.require_designation_owner(request, state)
        expected = request.headers.get("if-match")
        check_evidence = expected and expected.startswith('"release-')
        if expected and not check_evidence and expected not in (approval_revision.revision(state), _policy_revision(state)):
            raise ApiV2Error(409, "limitation_changed", "현재 모델과 기준을 다시 확인하십시오.")
        _model(request, project, model_id, kind="inspection")
        if body.enabled:
            # No model type has a release: refused before anything else is checked (exception_policy).
            from . import exception_policy
            exception_policy.require_available(project, state, model_id)
        if not expected:
            raise ApiV2Error(409, "limitation_changed", "화면을 새로 고친 뒤 자동 합격의 기준과 근거를 다시 확인하십시오.")
        approval_model = active_model(project, state)
        if approval_model is None:
            latest = max((j["created_at"], key) for key, j in state["jobs"].items()
                         if j["kind"] == "training" and job_model_kind(j) == "inspection")[1]
            search_id = state["jobs"][latest].get("searchId")
            approval_model = state["jobs"].get(search_id, {}).get("selectedModelId") if search_id else latest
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
            raise ApiV2Error(409, "limitation_changed", "검출과 분할의 자동 합격은 담당자가 승인할 수 없습니다. 합격 후보는 사람이 확인합니다.")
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
        if (approval_model != model_id or (body.reason, body.threshold) != (facts["reason"], facts["threshold"])
                or (check_evidence and expected != _release_revision(state, facts))):
            raise ApiV2Error(
                409,
                "limitation_changed",
                "현재 모델과 기준의 제한 사항을 다시 확인하십시오.",
            )
        record = dict(
            modelId=model_id,
            enabled=body.enabled,
            reason=body.reason, writtenReason=written_reason or None,
            threshold=body.threshold,
            actor=getattr(request.state, "team_actor", {}).get(
                "username", "process-token"
            ),
            at=time.time(), ruleRevision=state.get("passRuleRevision", 0),
            regionDigest=inspection_region.digest_of(state.get(inspection_region.KEY)), **extra,
        )
        from .shown import by_assistant
        record.update(by_assistant(request))
        state.setdefault("autoOkHistory", []).append(record)
        state.pop("autoPassException", None)
        state.pop("legacyUnverifiedPass", None)
        # Only a withdrawal gets here: a release is refused above for every type.
        state["autoOkOverride"] = None
        decision = dict(
            at=_iso(round(record["at"] * 1_000_000_000)), actor=record["actor"], modelId=model_id,
            reason=written_reason or "자동 합격 예외를 해제했습니다.", allowException=False, **by_assistant(request),
        )
        state.setdefault("passCriterionHistory", []).append(decision)
    if project["task"] == "classification":
        return dict(modelId=model_id, validationPolicy=release_answers.public(
            _field_policy(project, model_id, classifier(model_id, Path(project["models_dir"])), state)))
    if project["task"] in ("detection", "segmentation"):
        from .localization_gate import current
        return dict(modelId=model_id, validationPolicy=release_answers.public(current(project, model_id, state)))
    if "missRateUpper95" in facts:
        return dict(modelId=model_id, **release_answers.public(_anomaly_data(project, model_id, state)[2]))
    return release_answers.public(_anomaly_results(project, model_id))


def verify_files(project, state):
    started = time.monotonic()
    from .original_verification import disk_photos, verify_storage
    expected = {store.photo_path(project, p): p.get("sha256") for p in state["photos"].values()}
    for path, digest in disk_photos(project):
        if expected.pop(path, None) != digest:
            break
    else:
        if not expected:
            verify_storage(project, state)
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
    training: output.TrainingDeviceState | None = None
    devices: list[GPUDevice]
    settings: GPUSettingsView


@router.get("/server/gpus", response_model=GPUInventory, openapi_extra=policy("read"))
def server_gpus(request: Request):
    from backend.engine import gpu_pool
    from backend.engine.shared_scheduler import shared_leases
    from .errors import storage_full
    from .queue_reservations import scope_device_holders
    pool = shared_leases()
    try:
        leases = pool.list()
        devices = gpu_pool.inventory(leases)
    except FileNotFoundError:
        devices = []
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if storage_full(exc, request.app.state.project_dir):
            raise
        raise ApiV2Error(503, "gpu_inventory_unavailable", "GPU 사용 상태를 읽을 수 없습니다.") from exc
    else:
        scope_device_holders(request, leases, devices)
    count = len(devices)
    with pool.reading() as db:
        settings = gpu_pool.settings(db, count)
    from backend.engine.training_recipes import DENSE_WEIGHTS, weight_state
    from . import training_device
    return dict(devices=devices, weightFiles={v[0]: weight_state(k) for k,v in DENSE_WEIGHTS.items()},
                training=training_device.status(request),
                settings=dict(settings, gpuCount=count, defaultConcurrency=count))


@router.get("/server/gpus/settings", response_model=GPUSettingsView, openapi_extra=policy("read"))
def get_gpu_settings(request: Request):
    return server_gpus(request)["settings"]


@router.put("/server/gpus/settings", response_model=GPUSettingsView, openapi_extra=policy("write", GPUSettings, role="admin"))
def set_gpu_settings(request: Request, body: GPUSettings):
    from backend.engine import gpu_pool
    from backend.engine.shared_scheduler import shared_leases
    indices = body.allowedGpuIndices or []
    if len(indices) != len(set(indices)) or any(i < 0 for i in indices):
        raise ApiV2Error(422, "invalid_gpu_indices", "GPU 번호를 확인하십시오.")
    current = get_gpu_settings(request)
    expected = request.headers.get("X-Modu-Gpu-Previous")
    with shared_leases().connect() as db:
        db.execute("begin immediate")
        if expected is not None:
            saved = gpu_pool.settings(db, current["gpuCount"])
            previous = [saved["allowedGpuIndices"], saved["maxConcurrentJobs"]]
            if expected != json.dumps(previous, separators=(",", ":")):
                raise ApiV2Error(409, "gpu_settings_changed", "다른 곳에서 GPU 설정을 바꿨습니다. 저장된 설정을 다시 확인하십시오.")
        gpu_pool.save_settings(db, body.model_dump_json())
    return dict(current, **body.model_dump())


@router.post("/projects/{project_id}/photos/verify", responses=output.json_response(output.PhotoVerification), openapi_extra=policy("read", role="admin"))
def verify_photos(project_id: str, request: Request):
    project = _project(request)
    with store.project_lock(project):
        return verify_files(project, store.read_state(project))


@router.post("/projects/{project_id}/photos/reindex-preview", responses=output.json_response(output.PhotoReindexPreview),
             openapi_extra=policy("read", role="admin"))
def preview_photo_reindex(project_id: str, request: Request):
    return _photo_reindex(request, preview=True)


@router.post("/projects/{project_id}/photos/reindex", responses=output.json_response(output.PhotoReindex), openapi_extra=policy("destructive", role="admin"))
def reindex_photos(project_id: str, request: Request):
    return _photo_reindex(request, preview=False)


def _photo_reindex(request, *, preview):
    from PIL import Image, ImageOps
    from .original_verification import disk_photos, reindex_changed, reindex_snapshot, verify_storage
    project = _project(request)
    with store.project_lock(project):
        _refuse_while_busy(request, project, "재색인", photo_edit=True)
        state = _approved_state(request, project)
        plan, old, files = reindex_snapshot(project, state, approval_revision.revision(state))
        reviewed = request.headers.get("X-Modu-Photo-Revision")
        if reviewed is not None and reviewed != plan["revision"]:
            reindex_changed()
        existing_labels = set(store.all_labels(state))
        by_folder = {store.class_folder(label): label for label in existing_labels}
        new_labels = {}
        rebuilt = {}
        for path, digest in files.items():
            if path in old and digest == old[path][1]["sha256"]:
                pid, photo = old[path]
            else:
                label = None
                if path.parent not in (store.unlabeled_dir(project), store.photos_dir(project)):
                    if path.parent.parent != store.photos_dir(project) or project["task"] in ("detection","segmentation"):
                        raise ApiV2Error(422, "invalid_layout", "사진 폴더 구조를 확인하십시오.")
                    label = by_folder.get(path.parent.name)
                    if label is None:
                        # A folder of a label that is there already, or of one from this run, whatever its spelling.
                        label = store.canonical_label(state, store.clean_label(path.parent.name))
                        label = new_labels.get(store.label_key(label), label)
                        by_folder[path.parent.name] = label
                    if project["task"] == "classification" and label not in existing_labels:
                        _refuse_while_busy(request, project, "이름표를 추가")
                        label_names.add(project, state, [label], source="stored")
                        existing_labels.add(label)
                        new_labels[store.label_key(label)] = label
                elif path.parent != (store.photos_dir(project) if project["task"] in ("detection","segmentation") else store.unlabeled_dir(project)):
                    raise ApiV2Error(422, "invalid_layout", "사진 폴더 구조를 확인하십시오.")
                try:
                    with Image.open(path) as image:
                        require_original(image)
                        width,height = ImageOps.exif_transpose(image).size
                        pixels = duplicate_labels.pixel_digest(image)
                except OSError:
                    raise ApiV2Error(422, "unreadable", "읽을 수 없는 사진을 복원한 뒤 다시 시도하십시오.") from None
                pid = store.new_photo_id()
                if path in old:
                    state.setdefault("replacedPhotos", {})[old[path][0]] = pid
                photo = dict(label=label, file=path.name, name=path.name, split=None, sha256=digest,
                             added_at=time.time(), width=width, height=height, pixelSha256=pixels)
                if label and path.parent.name != label:
                    photo["storageFolder"] = path.parent.name
                if project["task"] in ("detection","segmentation"):
                    photo.update(reviewed=False, boxes=[], revision=0)
            rebuilt[pid] = photo
        from . import missed_evidence
        from .label_requests import confirmation_required
        evidence = missed_evidence.load(project, state)
        turned = [pid for pid, photo in rebuilt.items() if pid not in state["photos"] and (record := evidence.of(pid, photo))
                  and missed_evidence.confirmed(project, photo)
                  and not missed_evidence.shows_defect(project, state, record, photo)]
        if turned:
            raise confirmation_required(turned)
        if preview:
            return plan
        state.setdefault("photoTombstones", {}).update(
            {pid: state["photos"][pid]["sha256"] for pid in state["photos"].keys() - rebuilt.keys()}
        )
        state["photos"] = rebuilt
        verify_storage(project, state, reindex=True)
        # Outside writers do not hold the project lock. Recovery of missing copies can take time.
        if files != dict(disk_photos(project)):
            reindex_changed()
        _commit_photos(project,state)
        model_manifests.collect(project, state)
        return {"indexed":len(rebuilt)}


@router.post("/projects/{project_id}/models/{model_id}/evaluations", status_code=201,
             response_model=output.ManifestEvaluation, responses=output.json_response(output.EvaluationPending,202), openapi_extra=policy("compute"))
def reevaluate(project_id: str, model_id: str, request: Request,
               expectedRegionRevision: int | None = Query(None, ge=0)):
    project = _project(request)
    number = one_press.number(request, "reevaluation")
    with one_press.admission(number):
        if number:
            # The labels and photos of now belong to what is asked: after a correction the press is another question.
            number = one_press.digest([number, evaluation_jobs.asked_now(project)])
            fingerprint = one_press.digest([model_id, expectedRegionRevision])
            request.state.evaluation_key = [number, fingerprint]
            pending = evaluation_jobs.previous(project, number, fingerprint, [model_id])
            if isinstance(pending, dict):
                return pending
            # A restart between publishing the evaluation and updating the polling receipt
            # can leave an old running job beside a complete, committed result.
            entry = stored_results.row(project, model_id)
            for report in entry.get("evaluations") or ():
                if report.get("requestDigest") == number:
                    one_press.check(report["inputDigest"], fingerprint)
                    evaluation_jobs.require_models(project, [model_id])
                    told = {k: v for k, v in report.items() if k not in ("requestDigest", "inputDigest")}
                    return dict(inspection_region.history_record(project, told), idempotentReplay=True)
            if pending is not None:
                return pending
        return evaluation_jobs.run(project, "reevaluation", _reevaluate, request, project, model_id,
                                   expectedRegionRevision, **({"receipt": request.state.evaluation_key} if number else {}))


def _check_evaluation_region(state, expected):
    if expected is not None and inspection_region.revision(state) != expected:
        raise ApiV2Error(409, "region_changed",
                         "검사 영역이 바뀌어 평가 결과를 저장하지 않았습니다. 최신 판을 확인한 뒤 다시 평가하십시오.")


def _reevaluate(request, project, model_id, expected_region_revision=None):
    from . import model_binding
    job = _model(request, project, model_id, kind="managed")
    legacy_inputs.require_usable(job)
    if job.get("enhancementFit"):
        training_options.invalid("복원 모델은 고정된 입력·목표 사진 쌍으로 평가합니다. 현재 기준으로 다시 평가할 수 없습니다.")
    if not job.get("manifestDigest"):
        raise ApiV2Error(409, "model_stale", "기존 모델에는 시험 사진 기록이 없습니다.")
    # Scoring needs the model's own evidence. A damaged historical copy can still contain
    # recorded misses: keep it intact and let missed_evidence include those photos below.
    damaged = stored_results.damaged(project, model_id, job)
    if "evaluation" in damaged or any(name in stored_results.OWN_FILES for name in damaged):
        raise stored_results.Unread()
    if not isinstance(job.get("evaluations", []), list):
        raise stored_results.Unread()  # There is no list to add the new one to, and the damaged one stays as it is.
    state = inspection_region.for_reevaluation(
        project, model_manifests.model_state(project, model_id), model_id)
    _check_evaluation_region(state, expected_region_revision)
    cohort = {pid: p for pid, p in state["photos"].items() if p.get("split") == "test"}
    if not cohort:
        raise ApiV2Error(409, "no_test_photos", "학습 때 분리한 시험 사진이 없습니다.")
    live = store.snapshot_state(project)
    _check_approval_revision(request, live)
    from . import missed_evidence
    from .label_requests import changes_between
    evidence = missed_evidence.load(project, live)
    included, excluded, counterpart = model_manifests.reevaluation_inputs(project, job, cohort, live, evidence)
    state.update(model_manifests.criterion(live, model_id))
    state["photos"] = included
    kept = [dict(id=pid, name=cohort[pid]["file"], reason=photo["recordedMiss"]["reason"],
                 unreadable=missed_evidence.flag(photo, "unreadable"))
            for pid, photo in sorted(included.items()) if "recordedMiss" in photo]
    if project["task"] == "classification":
        # The corrected labels and their meaning belong to the same snapshot. Keep the model's
        # evaluation intact and publish the test at today's thresholds as a separate record.
        state.update(labels=list(dict.fromkeys([*store.all_labels(live), *(p["label"] for p in included.values() if p.get("label"))])),
                     normal_label=store.normal_label(live),
                     normal_aliases=live.get("normal_aliases", []), explicit_roles=store.explicit_roles(live),
                     normalLabelRequired=bool(live.get("normalLabelRequired")),
                     labelRenames=live.get("labelRenames", []))
    options = {"evaluationOf": job["manifestDigest"]}
    if project["task"] == "classification":
        options["normalRevision"] = live.get("normalRevision", 0)
    digest = model_manifests.freeze(project, state, options)
    scores = measured = None
    limits = {}
    if included:
        if job.get("ocrTune"):
            from . import ocr_learning
            scores = ocr_learning.score_current(project, model_id, job["parent"], included)
        else:
            from backend.engine.getitune_runtime import classifier
            model = classifier(model_id, Path(project["models_dir"])) if project["task"] == "classification" else None
            files = _files_to_measure(model)
            before = files.digests if files else model_files.digests(model_binding.folder(project, model_id))
            scores = training_options._score(request, project, [model_id], "test", state, bound=model,
                                              limits=limits)["models"][0]
            measured = model_binding.after_measuring(project, model_id, before)
            if measured is None:
                raise model_files.changed_during_evaluation()
    # Coverage counts successfully scored inputs. Keep failures identifiable even on a large
    # cohort where the remaining photos would otherwise clear the 90% ranking threshold.
    failed = (scores or {}).get("failed", 0)
    if failed:
        for call in scores["photos"]:
            if call["modelVerdict"] is None and call["prediction"] is None:
                excluded[call["photoId"]] = "processing_failed"
    evaluated = len(included) - failed
    no_defects = (scores is not None and scores.get("missed") == 0 and project["task"] in inspection_region.SUPPORTED
                  and not inspection_region.evaluation_answers(project["task"], state).defective)
    if no_defects:
        scores["missed"] = None
    foreign = bool(scores and scores.pop("foreignGood", False))   # the passes of such a model are held at every door
    share = evaluated / len(cohort)
    report = dict(id=uuid.uuid4().hex, modelId=model_id, manifestDigest=digest, trainingManifestDigest=job["manifestDigest"],
                  label="현재 기준으로 다시 평가", evaluatedAt=time.time(), **limits,
                  evaluatedBy=getattr(request.state, "team_actor", {}).get("username", "process-token"),
                  originalTotal=len(cohort), evaluated=evaluated, excluded=len(excluded), exclusions=excluded,
                  excludedPhotos=[dict(id=pid, name=cohort[pid]["file"]) for pid in sorted(excluded)],
                  coverage=share, partial=share < 0.9 or bool(failed),
                  rankingAllowed=share >= 0.9 and not failed and not no_defects and not foreign, metrics=scores,
                  recordedMisses=dict(total=len(kept), unreadable=sum(row["unreadable"] for row in kept),
                                      photos=[row for row in kept if row["reason"] or row["unreadable"]],
                                      unreadModels=len(evidence.unread)),
                  **{evaluation_orientation.READ: True},
                  **({model_binding.EVALUATED: measured} if measured else {}))
    trained = model_manifests.read(project, job["manifestDigest"])["state"]
    # Commit the answer and the comparison with today's catalogue in one transaction.
    with store.transaction(project) as publishing:
        entry = publishing["jobs"][model_id]
        if entry.get("deletedAt"):
            raise ApiV2Error(410,"model_deleted","삭제된 모델입니다.")
        report["labelChanges"] = changes_between(project, entry, trained, state, live, counterpart)
        # Scoring runs outside the project lock. Verify the displayed revision again before publishing.
        if expected_region_revision is not None or "normalRevision" in options:
            fresh = store.metadata(project)[0]
            _check_evaluation_region(fresh, expected_region_revision)
            if "normalRevision" in options and options["normalRevision"] != fresh.get("normalRevision", 0):
                raise ApiV2Error(409, "normal_label_changed",
                                 "양품 이름표가 바뀌어 평가 결과를 저장하지 않았습니다. 이름표를 확인한 뒤 다시 평가하십시오.")
        if measured and not model_binding.matches(project, model_id, measured):
            raise model_files.changed_during_evaluation()
        saved = report
        if key := getattr(request.state, "evaluation_key", None):
            saved = dict(report, requestDigest=key[0], inputDigest=key[1])
        entry.setdefault("evaluations", []).append(saved)
    # The saved evaluation is a fact a stored release or gate was given for: bring the stored policy in line.
    from . import designation
    designation.reconcile_pass_policy(project)
    # The answer of its creation tells an evaluation as every later reading does. What is stored stays as measured (R820).
    return inspection_region.history_record(project, report)


@router.get("/projects/{project_id}/models/{model_id}/evaluations", response_model=list[output.ManifestEvaluation],
            openapi_extra=policy("read"))
def model_evaluations(project_id: str, model_id: str, request: Request):
    project = _project(request)
    # One that is damaged is left out, and ``unreadResults`` of the model's results says that one is missing.
    entry = stored_results.row(project, model_id)
    return [inspection_region.history_record(project, item) for item in entry.get("evaluations") or []]


@router.get("/projects/{project_id}/models/{model_id}/evaluations/{evaluation_id}/missed",
            response_model=output.MissedEvaluationPage, openapi_extra=policy("read"))
def missed_evaluation_photos(project_id: str, model_id: str, evaluation_id: str, request: Request,
                             offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=120),
                             metric: Literal["missed", "wrong"] = "missed"):
    """Read missed defects or category errors from one recorded reassessment."""
    from .access import allowed_actions, role

    project = _project(request)
    assigned = role(store.metadata(project)[0], getattr(request.state, "team_actor", None))
    return dict(_missed_evaluation_photos(project, model_id, evaluation_id, offset, limit, metric=metric),
                canExport="export" in allowed_actions(assigned))


def _missed_evaluation_photos(project, model_id, evaluation_id, offset, limit, *, metric="missed"):
    from . import missed_evidence
    entry = stored_results.row(project, model_id, require_model_kind(project, model_id, kind="managed"))
    records = [e for e in entry.get("evaluations") or [] if e["id"] == evaluation_id]
    if entry.get("deletedAt") or not records:
        raise not_found("다시 평가한 기록")
    unavailable = ApiV2Error(409, "evaluation_photos_unavailable",
                             "다시 평가한 기록과 사진을 대조할 수 없습니다. 시험 사진과 평가 기록을 확인하십시오.")
    record = records[0]
    source = entry.get("manifestDigest")
    scores = record.get("metrics") or {}
    calls = scores.get("photos")
    total = scores.get(metric)
    if (len(records) != 1 or record.get("modelId") != model_id or scores.get("modelId") != model_id
            or not source or record.get("trainingManifestDigest") != source or scores.get("failed")
            or not isinstance(calls, list) or type(total) is not int or total < 0):
        raise unavailable
    # Geometry and answers are from this reassessment. Pixels are served through the original
    # model evidence endpoint only after matching the test split, id and content digest.
    try:
        evaluated = model_manifests.read(project, record["manifestDigest"])
        frozen = model_manifests.read(project, source)["state"]["photos"]
        if evaluated["options"].get("evaluationOf") != source:
            raise unavailable
        state = evaluated["state"]
        photos = state["photos"]
        answers = inspection_region.evaluation_answers(project["task"], state)
        if (scores.get("total") != len(calls) or len(calls) != len(photos)
                or {row["photoId"] for row in calls} != photos.keys()):
            raise unavailable
        if metric == "wrong":
            if project["task"] != "classification":
                raise unavailable
            normal, misclassified = training_options.classification_comparison(state)
            selected = []
            for row in calls:
                label = photos[row["photoId"]].get("label")
                prediction = row.get("prediction")
                if missed_evidence.flag(photos[row["photoId"]], "unreadable"):
                    selected.append(row)
                    continue
                if not isinstance(label, str) or not label or not isinstance(prediction, str) or not prediction:
                    raise unavailable
                if misclassified(label, prediction) or row.get("missed") is True:
                    selected.append(row)
        else:
            normal = answers.good
            selected = [row for row in calls if row.get("missed") is True]
        if len(selected) != total:
            raise unavailable
        items = []
        for row in selected[offset:offset + limit]:
            pid = row["photoId"]
            photo, original = photos[pid], frozen.get(pid) or {}
            if ((metric == "missed" and pid not in answers.defective)
                    or photo.get("split") != "test" or original.get("split") != "test"
                    or not photo.get("sha256") or original.get("sha256") != photo["sha256"]):
                raise unavailable
            items.append(dict(training_options.compared_photo(project["task"], pid, photo, normal),
                              prediction=row.get("prediction"), modelVerdict=row.get("modelVerdict"),
                              verdict=row.get("verdict")))
        return dict(total=total, items=items)
    except OSError as exc:  # The input of the training or of the evaluation is gone.
        raise unavailable from exc
