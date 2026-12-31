"""Project-owned artifacts, disk admission and durable deletion receipts."""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.api.routes_project import _load_project_unfenced
from backend.assistant.catalogue import policy
from backend.disk_space import capacity
from backend.engine.job_state import ACTIVE
from . import image_cache, inspection, missed_evidence, pass_releases, routes, store, stored_values, training_options, unstarted
from .errors import ApiV2Error, not_found
from .paging import Limit, Offset, project_page

router = APIRouter()
PROJECT = "/projects/{project_id}"
ADMISSION_PATHS = {
    "POST": (
        r"training(?:/search)?|prelabel-jobs|imports(?:/reserve)?|label-imports(?:/folder|/apply)?|"
        r"models/[^/]+/(?:inspections/(?:upload|folder|watch)|reports|infer|ocr/transcripts/import)|"
        r"labels|photos/(?:move|[^/]+/prelabel/[^/]+/review)|review/(?:actions|flag)|"
        r"inspections/[^/]+/(?:reports|copy|photos/[^/]+/(?:decision|settlement))"
    ),
    "PUT": (
        r"photos/[^/]+/(?:annotation|mask)|line-decisions/[^/]+/(?:confirmation|settlement)|"
        r"inspections/[^/]+/photos/[^/]+/regions/[^/]+/decision"
    ),
    "PATCH": r"labels(?:/[^/]+)?|photos/[^/]+",
    "DELETE": r"inspections/[^/]+/photos/[^/]+/decision",
}
ADMISSION_PATHS = {
    method: re.compile(r"/api/v2/projects/[a-f0-9]{8}/(?:" + paths + ")")
    for method, paths in ADMISSION_PATHS.items()
}
DISK_MESSAGE = "데이터 디스크의 여유 공간이 부족합니다."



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
    cleanupPending: bool = False


class RejectHolds(BaseModel):
    unidentified: int
    fileNames: int
    pictures: int


class ProjectHolds(BaseModel):
    unidentified: int | None
    fileNames: int | None
    pictures: int | None
    correctionSet: str | None = None
    secondChecks: int | None = None
    undecided: int | None = None


class RemovalSummary(BaseModel):
    name: str
    excluded: int
    photos: int
    models: int
    holds: ProjectHolds | None
    # What still waits in the project, and whether a model is in operation. None: the records cannot be read.
    undecided: int | None = None
    secondChecks: int | None = None
    operating: bool | None = None
    undeliveredCorrections: int | None = None
    unverifiedDecisionIds: list[str] = []
    correctionIds: list[str] = []
    allCorrectionIds: list[str] = []
    correctionSet: str | None = None
    correctionMessage: str = ""


class ArtifactEvent(BaseModel):
    endedRejectHolds: RejectHolds | None = None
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
    linePhotos: int


class DiskReport(BaseModel):
    bytes: DiskCategories
    totalBytes: int
    freeBytes: int
    minimumFreeBytes: int
    # Projects of which a file or a folder could not be asked, so that its size is missing in the sums.
    unavailableProjects: int = 0


class BackupStatus(BaseModel):
    finishedAt: datetime | None = None
    schedule: Literal["active", "inactive", "unknown"]


class ServerDiskReport(DiskReport):
    afterUpgrade: str | None = None
    backup: BackupStatus


def backup_finished_at(root):
    """When the last backup succeeded, as that backup recorded it. The name of an archive proves nothing: a cut one has
    the same name. An installation without a record is told that its backup is overdue until the next one succeeds."""
    from backend.team_restore import BACKUP_STATUS, read_backup_metadata

    try:
        record = read_backup_metadata(root, BACKUP_STATUS)
        if record is not None:
            if not isinstance(record, dict) or record.get("result", "succeeded") != "succeeded":
                return None
            recorded = datetime.fromisoformat(record["finishedAt"])
            return recorded if recorded.tzinfo is not None else None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    return None


def backup_timer_enabled():
    import subprocess

    try:
        result = subprocess.run(
            ["systemctl", "--user", "is-enabled", "--", "modu-team-backup.timer"],
            capture_output=True, encoding="utf-8", errors="replace", timeout=1,
        )
        return result.returncode == 0 and result.stdout.strip() == "enabled"
    except (OSError, subprocess.TimeoutExpired):
        return False


def backup_status(root):
    import subprocess

    schedule = "unknown"
    try:
        result = subprocess.run(
            ["systemctl", "--user", "is-active", "modu-team-backup.timer"],
            capture_output=True, encoding="utf-8", errors="replace", timeout=1,
        )
        status = result.stdout.strip()
        if result.returncode == 0 and status == "active":
            schedule = "active"
        elif status in ("inactive", "failed", "unknown"):
            schedule = "inactive"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return BackupStatus(finishedAt=backup_finished_at(root), schedule=schedule)


def check_space(path, required=0):
    _, free, minimum = capacity(path)
    if free - required < minimum:
        raise ApiV2Error(507, "disk_nearly_full", DISK_MESSAGE,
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


def file_bytes(path, seen, unread=None):
    """``unread``: takes the paths that are there and cannot be asked, whose size is missing in the sum."""
    try:
        st = path.lstat()
        children = list(path.iterdir()) if stat.S_ISDIR(st.st_mode) else None
    except FileNotFoundError:
        return 0
    except PermissionError:
        if unread is not None:
            unread.append(path)
        return 0
    if children is not None:
        return sum(file_bytes(child, seen, unread) for child in children)
    identity = st.st_dev, st.st_ino
    if not stat.S_ISREG(st.st_mode) or identity in seen:
        return 0
    seen.add(identity)
    return st.st_size


def cache_owners(project, model_ids):
    """Both prediction masks and the submitted photo/overlay are specific to a model."""
    from .explanations import _display_scope
    root = store.v2_dir(project).resolve()
    return {hashlib.sha256(f"{root}:{scope}".encode()).hexdigest(): mid
            for mid in model_ids for scope in (mid, _display_scope(project, mid))}


def cache_entries(folder):
    try:
        with os.scandir(folder) as files:
            for file in files:
                if file.name.startswith("v2-") and file.name.endswith(".png") and file.name[67:68] == "-":
                    yield file.name[3:67], file.name
    except FileNotFoundError:
        return


@lru_cache(maxsize=1)
def cache_scope_index(folder, stamp):
    # Lookup only. Never use this index to choose files for deletion.
    return frozenset(scope for scope, _ in cache_entries(folder))


def model_cache_files(project, model_ids):
    """Walk the shared cache only once, including when reviewing an entire project."""
    owners = cache_owners(project, model_ids)
    if not owners:
        return
    folder = image_cache.THUMBNAIL_CACHE_DIR
    for scope, name in cache_entries(folder):
        if scope in owners:
            yield folder / name


def pending_model_cleanup(project, jobs):
    deleted = {mid: job["deletedAt"] for mid, job in jobs.items()
               if job.get("kind") == "training" and job.get("deletedAt") and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", mid)}
    if not deleted:
        return {}
    folder = Path(project["models_dir"])
    try:
        if folder.is_symlink() or not folder.resolve().is_relative_to(Path(project["project_dir"]).resolve()):
            return deleted
        try:
            with os.scandir(folder) as files:
                pending = {file.name for file in files if file.name in deleted}
        except FileNotFoundError:
            pending = set()
        cache = image_cache.THUMBNAIL_CACHE_DIR
        if len(pending) < len(deleted):
            try:
                stat = cache.stat()
            except FileNotFoundError:
                pass
            else:
                available = cache_scope_index(cache, (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns))
                if available:
                    owners = cache_owners(project, deleted.keys() - pending)
                    pending.update(owners[scope] for scope in owners.keys() & available)
    except OSError:
        # Lack of read permission is not evidence that cleanup succeeded.
        return deleted
    return {mid: at for mid, at in deleted.items() if mid in pending}


def project_bytes(project, seen, *, include_shared, unread=None):
    """Measured on the files themselves. Only the caches that projects share are found by the settings (``include_shared``): the
    page of the whole server asks no project for them, so it waits for nobody who holds the lock of one (OM10)."""
    root, caches = store.v2_dir(project), ()
    if include_shared:
        state = store.read_state(project)
        caches = model_cache_files(project, (mid for mid, job in state["jobs"].items() if job["kind"] == "training"))

    def total(*paths):
        return sum(file_bytes(path, seen, unread) for path in paths)

    return dict(
        photos=total(store.photos_dir(project), store.unlabeled_dir(project), root / "originals"),
        models=total(Path(project["models_dir"]), root / "manifests", root / "upright", root / "family-inputs",
                     *root.glob("model-input-segmentation-*")),
        runs=total(inspection.home(project), root / "reports"),
        linePhotos=total(root / "line-originals", root / "line-passes"),
        caches=total(root / "training", root / ".uploads", root / "label-staging", *caches),
    )


def disk_report(path, categories, unavailable=0):
    total, free, minimum = capacity(path)
    return DiskReport(bytes=DiskCategories(**categories), totalBytes=total, freeBytes=free, minimumFreeBytes=minimum,
                      unavailableProjects=unavailable)


@router.get(PROJECT + "/disk-usage", openapi_extra=policy("read"))
def project_disk_usage(project_id: str, request: Request) -> DiskReport:
    project = routes._project(request)
    unread = []
    sizes = project_bytes(project, set(), include_shared=True, unread=unread)
    return disk_report(project["project_dir"], sizes, int(bool(unread)))


@router.get("/server/disk-usage", openapi_extra=policy("read", role="admin"))
def server_disk_usage(request: Request) -> ServerDiskReport:
    root = Path(request.app.state.project_dir)
    totals = dict(photos=0,models=0,runs=0,caches=0,linePhotos=0)
    unavailable = 0
    seen = set()
    for path in root.iterdir():
        if path.is_symlink() or path.name.startswith(".") or not store.is_v2_project(path):
            continue
        try:
            project = _load_project_unfenced(path)
        except (OSError, ValueError, HTTPException):
            unavailable += 1
            continue
        unread = []
        for category, size in project_bytes(project, seen, include_shared=False, unread=unread).items():
            totals[category] += size
        unavailable += bool(unread)   # part of it is missing in the sums
    totals["caches"] += file_bytes(image_cache.THUMBNAIL_CACHE_DIR,seen)
    from . import upgrade_space
    report = disk_report(root, totals, unavailable)
    kept = upgrade_space.notice(root.parent) if report.freeBytes < report.minimumFreeBytes else None
    return ServerDiskReport(**report.model_dump(), backup=backup_status(root.parent), afterUpgrade=kept)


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
    """The inspections that keep this model from being deleted. One whose file cannot be read now keeps every model: nobody
    can say which ones it was judged with."""
    inspection.recover_staging(project)
    for root in inspection.home(project).glob("[!.]*"):
        if root.is_symlink() or root.name in state.get("archivedInspections", {}):
            continue
        try:
            if closed := unstarted.does_not_open(root):
                raise closed
            used = store.run_file(root) and inspection.uses_model(root, model_id)
        except unstarted.UNREADABLE as exc:
            if unstarted.passing(exc):
                raise
            unstarted.inspection_unreadable(project, root.name, exc)
            used = True
        if used:
            yield root.name


def remove_tree(path):
    if path.is_symlink():
        raise ApiV2Error(409, "artifact_integrity", "연결된 경로의 산출물을 지울 수 없습니다.")
    try:
        try:
            path.lstat()
        except FileNotFoundError:
            return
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
    path = model_path(project, model_id)
    if image_cache.THUMBNAIL_CACHE_DIR.is_symlink():
        raise ApiV2Error(409, "artifact_integrity", "모델 캐시 폴더를 확인하십시오.")
    try:
        for cached in list(model_cache_files(project, (model_id,))):
            cached.unlink(missing_ok=True)
    except OSError as exc:
        raise ApiV2Error(503, "artifact_cleanup_pending", "모델 파일 삭제를 마치지 못했습니다. 다시 시도하십시오.") from exc
    from . import evaluation_jobs
    evaluation_jobs.forget(project, model_id)
    remove_tree(path)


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
            raise ApiV2Error(409, "model_active", "운영 모델을 바꾼 뒤 삭제하십시오.")
        if entry.get("deletedAt"):
            purge_model(project, model_id, protected_source)
            return dict(id=model_id, deletedAt=entry["deletedAt"])
        if routes._active_jobs(request,project,exclude=exclude_job) or model_manifests.pinned(project):
            raise ApiV2Error(409, "model_job_active", "프로젝트 작업이 끝난 뒤 모델을 삭제하십시오.")
        if runs := list(references(project,state,model_id)):
            raise ApiV2Error(409, "model_inspection_reference", "이 모델을 사용한 검사를 먼저 보관하십시오.",
                             details={"inspectionIds":runs})
        routes._model(request,project,model_id,kind="managed",require_files=False)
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
                "metrics":missed_evidence.or_unknown(project, model_id, lambda: training_options.recorded_metrics(
                    project, model_path(project,model_id), entry), {"val": None, "test": None}),
                "splitCounts":entry.get("splitCounts")}


@router.delete(PROJECT + "/models/{model_id}", response_model=DeletedModel, openapi_extra=policy("destructive", role="admin"))
def delete_model(project_id: str, model_id: str, request: Request, cleanupOf: str | None = None,
                 expectedName: str | None = None, expectedNote: str | None = None):
    project = routes._project(request)
    with store.project_lock(project):
        state = routes._approved_state(request, project)
        if cleanupOf is not None:
            verify_cleanup(state["jobs"].get(model_id), cleanupOf)
        elif entry := state["jobs"].get(model_id):
            # A blank query value represents an unset name/note. An absent key is a legacy client.
            if (expectedName is not None and (expectedName or None) != entry.get("displayName")
                    or expectedNote is not None and (expectedNote or None) != entry.get("note")):
                raise ApiV2Error(409, "model_removal_changed", "모델 이름이나 메모가 바뀌었으니 다시 확인하십시오.",
                                 details={"name": entry.get("displayName"), "note": entry.get("note")})
        return remove_model(request,project,model_id)


def verify_cleanup(entry, deleted_at):
    # An old browser tab can survive a restore. Cleanup must never become a fresh deletion.
    if not deleted_at or not entry or entry.get("deletedAt") != deleted_at:
        raise ApiV2Error(409, "deletion_changed", "삭제 기록이 달라졌습니다. 새로 고침 후 다시 확인하십시오.")


@router.get(PROJECT + "/removal-holds", openapi_extra=policy("direct", role="admin"))
def removal_holds(project_id: str, request: Request, run: str | None = None, includeProject: bool = False) -> RejectHolds | RemovalSummary | None:
    from .project_removal import ending_holds, remember_names, summary
    project = routes._project(request, removing=includeProject and run is None)
    if includeProject and run is None:
        # Only a preview. Approval checks the complete set again under the lock.
        state = store.read_state(project)
        shown = summary(project, state)
        remember_names(project, shown)
        return dict(shown, operating=bool(state.get("activeModelId")))
    with store.project_lock(project):
        return ending_holds(project, store.metadata(project)[0], run)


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
        expected = request.headers.get("X-Modu-Retention-Previous")
        if expected is not None and expected != json.dumps(state.get("keepRecentModels")):
            raise ApiV2Error(409, "retention_changed", "다른 곳에서 모델 자동 정리 설정을 바꿨습니다. 저장된 설정을 다시 확인하십시오.")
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
    state, _ = store.metadata(project)
    archives = state.get("archivedInspections", {})
    archive = archives.get(jid)
    if not archive:
        inspection.receipt(project, jid, archives=archives)
    deleted_at = archive.get("deletedAt") if archive else None
    return dict(id=jid, archivedAt=archive["at"] if archive else None, deletedAt=deleted_at,
                cleanupPending=bool(deleted_at) and inspection.deleted_run_files_remain(project, jid))


@router.post(PROJECT + "/inspections/{jid}/archive", response_model=ArchivedInspection,
             openapi_extra=policy("write", role="admin"))
def archive_inspection(project_id: str, jid: str, request: Request):
    project = routes._project(request)
    with store.project_lock(project):
        root = inspection.receipt(project,jid)
        if inspection.registered_job(project, jid)["state"] in ACTIVE:
            raise ApiV2Error(409,"inspection_active","진행 중인 검사를 먼저 중지하십시오.")
        with store.transaction(project) as state:
            archives = state.setdefault("archivedInspections", {})
            if jid not in archives:
                with inspection.connection(root) as db:
                    model_id = stored_values.run_spec(db)["modelId"]
                row = event(request,"archive_inspection",inspectionId=jid, modelId=model_id)
                archives[jid] = row
                append_audit(state, row)
        return inspection_archive_status(project_id,jid,request)


def _keep_words(project, db, jid, state):
    from . import carried, record_recovery

    at, archives = record_recovery.now(), state["archivedInspections"]
    pass_releases.checked(project, db, lambda: carried.keep_words(db, jid, state, at), run=jid,
                          after=store.copied(state, archivedInspections={**archives, jid: dict(archives[jid], deletedAt=at)}))


def deletion_releases(project, jid, state):
    """What would count as passed if this archived inspection were deleted (``pass_releases.released``). A person's
    reject goes on stopping the same picture, unless that person passed it in another inspection later."""
    from . import decision_records

    if not (store.v2_dir(project) / decision_records.FILE).is_file():
        return None
    with pass_releases.asking() as question:
        pass_releases.require_countable(project)
        with pass_releases.trial(project) as db:
            _keep_words(project, db, jid, state)
    return question.found


@router.delete(PROJECT + "/inspections/{jid}", response_model=ArchivedInspection,
               openapi_extra=policy("destructive", role="admin"))
def delete_inspection(project_id: str, jid: str, request: Request, cleanupOf: str | None = None,
                      expectedReviewCount: int | None = None):
    project = routes._project(request)
    from . import carried, decision_records, field_evidence, held_now, inspection_counts, record_recovery
    if not re.fullmatch("[a-f0-9]{32}", jid):
        raise ApiV2Error(404, "not_found", "검사 작업을 찾을 수 없습니다.")
    if cleanupOf is None:   # that one only removes what a finished deletion left
        pass_releases.require_countable(project)
    with store.project_lock(project):
        state = routes._approved_state(request, project)
        archive = state.get("archivedInspections", {}).get(jid)
        if cleanupOf is not None:
            verify_cleanup(archive, cleanupOf)
        if not archive:
            inspection.receipt(project,jid)
            if inspection.registered_job(project, jid)["state"] in ACTIVE:
                raise ApiV2Error(409,"inspection_active","진행 중인 검사를 먼저 중지하십시오.")
            raise ApiV2Error(409,"inspection_not_archived","검사 기록을 먼저 보관하십시오.")
        if not archive.get("deletedAt"):
            frozen = sum(item["decisionId"].rpartition("-")[0] == jid for item in state.get("fieldHoldout", {}).values())
            if frozen:
                # A frozen photo is worth what its record reads, and only its inspection can decide it again
                # (``field_learning._present_truths``).
                raise ApiV2Error(409, "inspection_in_holdout",
                                 f"이 검사의 사진 {frozen}장이 고정 평가에 있어 검사를 삭제할 수 없습니다. "
                                 "삭제하면 이 사진의 판정을 다시 확정할 수 없어 모델을 비교할 수 없게 됩니다.",
                                 details={"count": frozen})
            root = inspection.receipt(project,jid)
            inspection.registered_job(project, jid)
            if expectedReviewCount is not None:
                current, _ = inspection._status_at_one_moment(request, project, root)
                if current["reviewCount"] > expectedReviewCount:
                    raise ApiV2Error(409, "open_reviews_increased", "남은 재검이 늘었으므로 장수를 다시 확인하십시오.",
                                     details=dict(reviewCount=current["reviewCount"]))
            inspection_counts.ensure(root)
            from .project_removal import ending_holds
            holds = dict(unidentified=0, fileNames=0, pictures=0)
            directory = store.v2_dir(project)
            owed = set()
            if (directory / decision_records.FILE).is_file():
                with decision_records.connection(directory) as db:
                    if field_evidence.pending_run_review(db, jid, state):
                        raise ApiV2Error(409, "inspection_evidence_pending",
                                         "현장 근거에 필요한 확인이 남아 있어 삭제하지 않았습니다. "
                                         "이 검사의 재검과 필요한 두 사람 확인을 먼저 마치십시오.")
                owed = carried.settle_before_removal(project, root, state)
                with decision_records.connection(directory) as db:
                    # Its rejects go on stopping a pass of the same picture. They count from the deletion on, below.
                    holds = ending_holds(project, state, jid, db)
                    _keep_words(project, db, jid, state)
            row = event(request, "delete_inspection", inspectionId=jid, modelId=archive["modelId"],
                        endedRejectHolds=holds)
            # Preserve accounting and actor history in the project catalogue before removing files.
            with store.transaction(project) as fresh:
                # A pass that still waits for its second person is kept as waiting, never as a pass: nobody can
                # confirm it any more once the photos are gone.
                held = held_now.read(project, fresh)
                held.persons.update((key, held_now.Hold(record_recovery.UNMATCHED)) for key in owed)
                summary = inspection.status(root, check_state=fresh, held_passes=held)
                for field in ("secondChecks", "unconfirmedPassCount", "othersRejectCount"):   # no check is left to do
                    summary.pop(field, None)
                fresh["archivedInspections"][jid].update(deletedAt=row["at"], summary=summary, passesHeld=held.release)
                append_audit(fresh, row)
        root = inspection.home(project) / jid
        if root.parent.is_symlink():
            raise ApiV2Error(409, "artifact_integrity", "검사 폴더를 확인하십시오.")
        remove_tree(root)
        return inspection_archive_status(project_id,jid,request)
