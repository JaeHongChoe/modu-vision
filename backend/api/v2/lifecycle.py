"""Project-owned artifacts, disk admission and durable deletion receipts."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.api.routes_project import _load_project_unfenced
from backend.assistant.catalogue import policy
from backend.engine.job_state import ACTIVE
from backend.engine.job_store import ledger
from . import image_cache, inspection, routes, store, training_options
from .errors import ApiV2Error, not_found
from .paging import Limit, Offset, project_page

router = APIRouter()
PROJECT = "/projects/{project_id}"
ADMISSION_PATH = re.compile(
    r"/api/v2/projects/[a-f0-9]{8}/"
    r"(?:training|training/search|prelabel-jobs|imports|label-imports(?:/folder|/apply)?|"
    r"models/[^/]+/inspections/(?:upload|folder|watch)|"
    r"inspections/[^/]+/reports|models/[^/]+/reports)"
)


class RetentionSettings(BaseModel):
    keepRecentModels: int | None = Field(default=None, ge=0, le=1000)


class TransferProgress(BaseModel):
    estimatedSeconds: int | None
    state: str
    checked: int
    total: int
    failures: dict[str, str]


class OriginalTransferRow(BaseModel):
    projectId: str
    projectName: str
    originalTransfer: TransferProgress


class OriginalTransfers(BaseModel):
    items: list[OriginalTransferRow]


class AllowanceAmount(BaseModel):
    limit: int
    used: int


class UploadAllowance(BaseModel):
    windowSeconds: int
    files: AllowanceAmount
    bytes: AllowanceAmount


class MemberAllowances(BaseModel):
    uploads: UploadAllowance | None
    jobs: AllowanceAmount | None


class RetentionStatus(RetentionSettings):
    originalTransfer: TransferProgress


class DeletedModel(BaseModel):
    id: str
    deletedAt: str


class ArchivedInspection(BaseModel):
    id: str
    archivedAt: str | None
    deletedAt: str | None


class ArtifactEvent(BaseModel):
    action: str
    actor: str
    at: str
    modelId: str | None = None
    inspectionId: str | None = None
    automatic: bool | None = None


class ArtifactAudit(BaseModel):
    items: list[ArtifactEvent]
    cursor: int


class DiskCategories(BaseModel):
    photos: int
    models: int
    runs: int
    caches: int


class DiskReport(BaseModel):
    bytes: DiskCategories
    totalBytes: int
    freeBytes: int
    minimumFreeBytes: int


def capacity(path):
    total, _, free = shutil.disk_usage(path)
    # Leave space for SQLite and logs even on small volumes; cap the proportional reserve.
    minimum = min(5 * 1024**3, max(256 * 1024**2, total // 50))
    return total, free, minimum


def check_space(path):
    _, free, minimum = capacity(path)
    if free < minimum:
        raise ApiV2Error(507, "disk_nearly_full", "데이터 디스크의 여유 공간이 부족합니다.",
                         details={"freeBytes": free, "minimumFreeBytes": minimum})


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def append_audit(state, row):
    history = state.setdefault("artifactAudit", [])
    history.append(row)
    removed = max(0, len(history) - 10000)
    if removed:
        del history[:removed]
        state["artifactAuditOffset"] = state.get("artifactAuditOffset", 0) + removed


def event(request, action, **details):
    return dict(action=action, actor=inspection.actor(request), at=timestamp(), **details)


def file_bytes(path, seen):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return 0
    if stat.S_ISDIR(st.st_mode):
        return sum(file_bytes(child, seen) for child in path.iterdir())
    identity = st.st_dev, st.st_ino
    if not stat.S_ISREG(st.st_mode) or identity in seen:
        return 0
    seen.add(identity)
    return st.st_size


def model_scope(project, model_id):
    return hashlib.sha256(f"{store.v2_dir(project).resolve()}:{model_id}".encode()).hexdigest()


def model_cache_files(project, model_id):
    return image_cache.THUMBNAIL_CACHE_DIR.glob(f"v2-{model_scope(project, model_id)}-*.png")


def project_bytes(project, seen, *, include_shared):
    root = store.v2_dir(project)
    state = store.read_state(project)
    caches = [path for mid, job in state["jobs"].items() if job["kind"] == "training"
              for path in model_cache_files(project, mid)] if include_shared else []
    return dict(
        photos=sum(file_bytes(path, seen) for path in (store.photos_dir(project),store.unlabeled_dir(project),root / "originals")),
        models=sum(file_bytes(path, seen) for path in (Path(project["models_dir"]), root / "manifests", root / "family-inputs",
                                                       *root.glob("model-input-segmentation-*"))),
        runs=sum(file_bytes(path, seen) for path in (inspection.home(project),root / "reports")),
        caches=sum(file_bytes(path, seen) for path in (root / "training", root / ".uploads", root / "label-staging", *caches)),
    )


def disk_report(path, categories):
    total, free, minimum = capacity(path)
    return DiskReport(bytes=DiskCategories(**categories), totalBytes=total, freeBytes=free, minimumFreeBytes=minimum)


@router.get(PROJECT + "/disk-usage", openapi_extra=policy("read"))
def project_disk_usage(project_id: str, request: Request) -> DiskReport:
    project = routes._project(request)
    return disk_report(project["project_dir"], project_bytes(project,set(),include_shared=True))


@router.get("/server/disk-usage", openapi_extra=policy("read", role="admin"))
def server_disk_usage(request: Request) -> DiskReport:
    root = Path(request.app.state.project_dir)
    totals = dict(photos=0,models=0,runs=0,caches=0)
    seen = set()
    for path in root.iterdir():
        if path.is_symlink() or path.name.startswith(".") or not store.is_v2_project(path):
            continue
        try:
            project = _load_project_unfenced(path)
        except (OSError, ValueError, HTTPException):
            continue
        for category, size in project_bytes(project, seen, include_shared=False).items():
            totals[category] += size
    totals["caches"] += file_bytes(image_cache.THUMBNAIL_CACHE_DIR,seen)
    return disk_report(root, totals)


@router.get("/server/original-transfers", openapi_extra=policy("direct", role="admin"))
def server_original_transfers(request: Request, limit: Limit = 100, offset: Offset = 0) -> OriginalTransfers:
    from . import original_transfer

    return {"items": [
        dict(projectId=project["id"], projectName=project["name"],
             originalTransfer=original_transfer.progress(project))
        for project in project_page(request, offset, limit)
    ]}


@router.get("/server/member-allowances", openapi_extra=policy("direct"))
def member_allowances(request: Request) -> MemberAllowances:
    from backend.member_allowances import allowances

    return allowances(request)


def references(project, state, model_id):
    inspection.recover_staging(project)
    for root in inspection.home(project).glob("[!.]*"):
        if root.is_symlink() or not (root / "run.sqlite").is_file():
            continue
        with inspection.connection(root) as db:
            spec = json.loads(db.execute("select spec from run").fetchone()[0])
        if spec["modelId"] == model_id and root.name not in state.get("archivedInspections", {}):
            yield root.name


def remove_tree(path):
    if path.is_symlink():
        raise ApiV2Error(409, "artifact_integrity", "연결된 경로의 산출물을 지울 수 없습니다.")
    if path.exists():
        try:
            shutil.rmtree(path)
        except OSError as exc:
            raise ApiV2Error(503, "artifact_cleanup_pending", "저장 파일 삭제를 마치지 못했습니다. 다시 시도하십시오.") from exc


def model_path(project, model_id):
    folder = Path(project["models_dir"])
    if folder.is_symlink() or not folder.resolve().is_relative_to(Path(project["project_dir"]).resolve()):
        raise ApiV2Error(409, "artifact_integrity", "프로젝트의 모델 폴더를 확인하십시오.")
    path = folder / model_id
    if path.is_symlink():
        raise ApiV2Error(409, "artifact_integrity", "모델 폴더를 확인하십시오.")
    return path


def purge_model(project, model_id, protected_source=None):
    from . import model_manifests
    model_manifests.collect(project, store.read_state(project), protected_source)
    purge_files(project, model_id)


def purge_files(project, model_id):
    remove_tree(model_path(project, model_id))
    for path in model_cache_files(project,model_id):
        path.unlink(missing_ok=True)


def remove_model(request, project, model_id, *, automatic=False, protected_source=None, exclude_job=None):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", model_id):
        raise not_found("모델")
    from . import model_manifests, photo_pages
    if automatic:
        # The new training receipt protects its originals while the worker calculates
        # the old model's deletion summary. Recheck all deletion guards before commit.
        with model_manifests.pin(project):
            summary = deletion_summary(request, project, model_id)
    with store.project_lock(project):
        state, _ = store.metadata(project)
        entry = routes.require_model_kind(project, model_id, kind="managed")
        state["jobs"] = {model_id:entry}
        if model_id == routes.active_model(project, state):
            raise ApiV2Error(409, "model_active", "사용 중인 모델을 바꾼 뒤 삭제하십시오.")
        if entry.get("deletedAt"):
            purge_model(project, model_id, protected_source)
            return dict(id=model_id, deletedAt=entry["deletedAt"])
        if routes._active_jobs(request,project,exclude=exclude_job) or model_manifests.pinned(project):
            raise ApiV2Error(409, "model_job_active", "프로젝트 작업이 끝난 뒤 모델을 삭제하십시오.")
        if runs := list(references(project,state,model_id)):
            raise ApiV2Error(409, "model_inspection_reference", "이 모델을 사용한 검사를 먼저 보관하십시오.",
                             details={"inspectionIds":runs})
        routes._model(request,project,model_id,kind="managed")
        if not automatic:
            summary = deletion_summary(request, project, model_id)
        row = event(request,"delete_model",modelId=model_id,automatic=automatic)
        with photo_pages.connection(project) as db:
            meta, _ = photo_pages.metadata(db)
            append_audit(meta, row)
            db.execute("UPDATE meta SET body=?", (json.dumps(meta),))
            db.execute("UPDATE jobs SET body=json_set(body,'$.deletedAt',?,'$.resultSummary',json(?)) WHERE id=?",
                       (row["at"],json.dumps(summary),model_id))
        if not automatic:
            purge_model(project, model_id, protected_source)
    if automatic:
        # The preparing job pins manifests and shared originals until its inputs are published.
        purge_files(project, model_id)
    return dict(id=model_id, deletedAt=row["at"])


def deletion_summary(request, project, model_id):
    try:
        return routes.model_results(project["id"],model_id,request)
    except ApiV2Error as exc:
        entry = store.job_entry(project,model_id)
        return {"modelId":model_id,"resultUnavailable":exc.code,
                "metrics":training_options.recorded_metrics(project,model_path(project,model_id),entry),
                "splitCounts":entry.get("splitCounts")}


@router.delete(PROJECT + "/models/{model_id}", response_model=DeletedModel, openapi_extra=policy("destructive", role="admin"))
def delete_model(project_id: str, model_id: str, request: Request):
    project = routes._project(request)
    with store.project_lock(project):
        routes._check_approval_revision(request,store.read_state(project))
        return remove_model(request,project,model_id)


@router.get(PROJECT + "/artifact-audit", responses={200: {"model": ArtifactAudit}},
            openapi_extra=policy("read", role="admin"))
def artifact_audit(project_id: str, request: Request, after: int = 0):
    state = store.read_state(routes._project(request))
    rows = state.get("artifactAudit", [])
    base = state.get("artifactAuditOffset", 0)
    offset = min(len(rows), max(0, after-base))
    return dict(items=rows[offset:offset+100], cursor=base+min(len(rows),offset+100))


@router.get(PROJECT + "/retention", openapi_extra=policy("read", role="admin"))
def retention_settings(project_id: str, request: Request) -> RetentionStatus:
    from . import original_transfer, photo_pages
    project = routes._project(request)
    with photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
    return RetentionStatus(keepRecentModels=state.get("keepRecentModels"),
                           originalTransfer=original_transfer.progress(project))


@router.put(PROJECT + "/retention", openapi_extra=policy("write", RetentionSettings, role="admin"))
def set_retention(project_id: str, request: Request, body: RetentionSettings) -> RetentionSettings:
    with store.transaction(routes._project(request)) as state:
        state["keepRecentModels"] = body.keepRecentModels
        append_audit(state, event(request,"set_retention",**body.model_dump()))
    return body


def enforce_retention(request, project, warm_start=None, protected_source=None,exclude_job=None):
    from . import photo_pages
    state, _ = store.metadata(project)
    keep = state.get("keepRecentModels")
    if keep is None:
        return
    with photo_pages.connection(project) as db:
        jobs = photo_pages.records(db,"jobs","WHERE active=0")
    done = [(entry["created_at"], mid) for mid,entry in jobs.items()
            if entry["kind"] == "training" and entry.get("last_state") == "done"
            and not entry.get("deletedAt") and mid != state.get("activeModelId")]
    for _, mid in sorted(done, reverse=True)[keep:]:
        if mid == warm_start:
            continue
        try:
            remove_model(request, project, mid, automatic=True, protected_source=protected_source,exclude_job=exclude_job)
        except ApiV2Error as exc:
            if exc.code not in ("model_job_active","model_inspection_reference"):
                raise


@router.get(PROJECT + "/inspections/{jid}/archive", response_model=ArchivedInspection, openapi_extra=policy("read"))
def inspection_archive_status(project_id: str, jid: str, request: Request):
    project = routes._project(request)
    state = store.read_state(project)
    archive = state.get("archivedInspections", {}).get(jid)
    if not archive:
        inspection.receipt(project,jid)
    return dict(id=jid, archivedAt=archive["at"] if archive else None,
                deletedAt=archive.get("deletedAt") if archive else None)


@router.post(PROJECT + "/inspections/{jid}/archive", response_model=ArchivedInspection,
             openapi_extra=policy("write", role="admin"))
def archive_inspection(project_id: str, jid: str, request: Request):
    project = routes._project(request)
    with store.project_lock(project):
        root = inspection.receipt(project,jid)
        if ledger().get(jid).state in ACTIVE:
            raise ApiV2Error(409,"inspection_active","진행 중인 검사를 먼저 중지하십시오.")
        with store.transaction(project) as state:
            archives = state.setdefault("archivedInspections", {})
            if jid not in archives:
                with inspection.connection(root) as db:
                    model_id = json.loads(db.execute("SELECT spec FROM run").fetchone()[0])["modelId"]
                row = event(request,"archive_inspection",inspectionId=jid, modelId=model_id)
                archives[jid] = row
                append_audit(state, row)
        return inspection_archive_status(project_id,jid,request)


@router.delete(PROJECT + "/inspections/{jid}", response_model=ArchivedInspection,
               openapi_extra=policy("destructive", role="admin"))
def delete_inspection(project_id: str, jid: str, request: Request):
    project = routes._project(request)
    from . import inspection_counts
    root = inspection.home(project) / jid
    if re.fullmatch("[a-f0-9]{32}", jid) and not root.is_symlink() and (root / "run.sqlite").is_file():
        inspection_counts.ensure(root)
    with store.project_lock(project):
        state = store.read_state(project)
        routes._check_approval_revision(request,state)
        archive = state.get("archivedInspections", {}).get(jid)
        if not archive:
            inspection.receipt(project,jid)
            if ledger().get(jid).state in ACTIVE:
                raise ApiV2Error(409,"inspection_active","진행 중인 검사를 먼저 중지하십시오.")
            raise ApiV2Error(409,"inspection_not_archived","검사 기록을 먼저 보관하십시오.")
        if not archive.get("deletedAt"):
            root = inspection.receipt(project,jid)
            row = event(request,"delete_inspection",inspectionId=jid,modelId=archive["modelId"])
            # Preserve accounting and actor history in the project catalogue before removing files.
            with store.transaction(project) as fresh:
                fresh["archivedInspections"][jid].update(deletedAt=row["at"], summary=inspection.status(root))
                append_audit(fresh, row)
        root = inspection.home(project) / jid
        if root.parent.is_symlink():
            raise ApiV2Error(409, "artifact_integrity", "검사 폴더를 확인하십시오.")
        remove_tree(root)
        return inspection_archive_status(project_id,jid,request)
