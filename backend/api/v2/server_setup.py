"""Administrator setup: approved pretrained files, the administration summary and backup records."""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
from typing import Literal, NamedTuple

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator

from backend import pretrained_registry as registry
from backend.assistant.catalogue import policy
from . import copy_records
from .access import person_formatter
from .errors import ApiV2Error

router = APIRouter()
FileState = Literal["missing", "invalid", "unapproved", "approved"]


class PendingUpload(BaseModel):
    uploadId: str
    recipe: str
    fileName: str
    sizeBytes: int
    receivedBytes: int
    chunkBytes: int
    startedAt: str


class PretrainedFile(BaseModel):
    recipe: str
    task: Literal["detection", "segmentation"]
    model: str
    fileName: str
    sha256: str
    state: FileState
    sizeBytes: int | None = None
    source: str | None = None
    publisher: str
    notice: str
    licence: str
    licenceUrl: str
    sourcePage: str
    licenceNote: str | None = None
    approvedAt: str | None = None
    approvedBy: str | None = None
    approvedVia: Literal["upload", "server_path", "command"] | None = None
    pendingUpload: PendingUpload | None = None


class PretrainedFiles(BaseModel):
    enabled: bool
    installDir: str | None = None
    items: list[PretrainedFile]


class UploadStart(BaseModel):
    fileName: str = Field(max_length=500)
    sizeBytes: int = Field(ge=1)


class LicenceReview(BaseModel):
    licenceNote: str = Field(max_length=4000)
    # Browser submissions only register files that still need approval. Existing tools can renew a review.
    ifUnapproved: bool = Field(default=False, strict=True)


def _actor(request):
    actor = getattr(request.state, "team_actor", None)
    return actor["username"] if actor else "process-token"


def _is_admin(request):
    actor = getattr(request.state, "team_actor", None)
    return not actor or bool(actor.get("administrator"))


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except registry.RegistryError as exc:
        raise ApiV2Error(exc.status, exc.code, exc.message, details=exc.details or None) from None


def _files(request):
    from .access import person_formatter

    view = registry.status()
    person = person_formatter(request)
    for item in view["items"]:
        if item["approvedBy"]:
            item["approvedBy"] = person(item["approvedBy"])
    if not _is_admin(request):
        # Members see only whether the file is ready; paths, uploads and the review text stay with administrators.
        view["installDir"] = None
        for item in view["items"]:
            item.update(licenceNote=None, approvedBy=None, pendingUpload=None)
    return view


@router.get("/server/pretrained", openapi_extra=policy("direct"))
def pretrained_files(request: Request) -> PretrainedFiles:
    return _files(request)


@router.post("/server/pretrained/{recipe}/uploads", openapi_extra=policy("direct", UploadStart, role="admin"))
def start_pretrained_upload(recipe: str, body: UploadStart, request: Request) -> PendingUpload:
    return _call(registry.start_upload, recipe, body.fileName, body.sizeBytes, _actor(request))


@router.get("/server/pretrained/uploads/{upload_id}", openapi_extra=policy("direct", role="admin"))
def pretrained_upload_status(upload_id: str) -> PendingUpload:
    return _call(registry.upload_status, upload_id)


_CHUNK_BODY = {"requestBody": {"required": True, "content": {
    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}}


@router.put("/server/pretrained/uploads/{upload_id}",
            openapi_extra={**policy("direct", role="admin"), **_CHUNK_BODY})
async def append_pretrained_upload(upload_id: str, request: Request, offset: int = Query(ge=0)) -> PendingUpload:
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/octet-stream":
        raise ApiV2Error(415, "unsupported_media_type", "파일 조각은 application/octet-stream으로 보내십시오.")
    data = bytearray()
    async for block in request.stream():
        data.extend(block)
        if len(data) > registry.CHUNK_BYTES:
            raise ApiV2Error(413, "too_large", "한 번에 보내는 조각은 8 MiB 이하여야 합니다.")
    return await run_in_threadpool(_call, registry.append, upload_id, offset, bytes(data))


@router.post("/server/pretrained/uploads/{upload_id}/complete",
             openapi_extra=policy("direct", LicenceReview, role="admin"))
def complete_pretrained_upload(upload_id: str, body: LicenceReview, request: Request) -> PretrainedFiles:
    _call(registry.complete, upload_id, body.licenceNote, _actor(request), if_unapproved=body.ifUnapproved)
    return _files(request)


@router.delete("/server/pretrained/uploads/{upload_id}", status_code=204, openapi_extra=policy("direct", role="admin"))
def cancel_pretrained_upload(upload_id: str) -> None:
    _call(registry.cancel, upload_id)


@router.post("/server/pretrained/{recipe}/approval", openapi_extra=policy("direct", LicenceReview, role="admin"))
def approve_pretrained_file(recipe: str, body: LicenceReview, request: Request) -> PretrainedFiles:
    _call(registry.approve_installed, recipe, body.licenceNote, _actor(request), if_unapproved=body.ifUnapproved)
    return _files(request)


# ---------- administration summary ----------

def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError("기록 시각이 없습니다.")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("기록 시각에 시간대가 없습니다.")
    return stamp


class BackupWarning(BaseModel):
    """Line records that wait for a person, were rejected or were decided, and whose kept photo is gone."""
    kind: Literal["line_photos_missing"]
    project: str
    # None: what was kept could not be read, so this is not known.
    count: int | None = Field(ge=0, strict=True)
    # The first hundred.
    decisions: list[str] = Field(max_length=100)


class BackupRecord(BaseModel):
    result: Literal["succeeded", "failed", "unconfirmed"]
    kind: Literal["manual", "scheduled", "upgrade"]
    startedAt: str | None = None
    finishedAt: str | None = None
    durationSeconds: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    sizeBytes: int | None = Field(default=None, ge=0, strict=True)
    archive: str | None = None
    projects: int | None = Field(default=None, ge=0, strict=True)
    photos: int | None = Field(default=None, ge=0, strict=True)
    models: int | None = Field(default=None, ge=0, strict=True)
    decisions: int | None = Field(default=None, ge=0, strict=True)
    archiveSha256: str | None = Field(default=None, strict=True, pattern=r"^[a-f0-9]{64}$")
    # Files in the data folder that the product did not write: they are not in this backup.
    skippedFiles: int | None = Field(default=None, ge=0, strict=True)
    error: str | None = None
    # Only attached to a known project's photo failure. Never infer a link from an error message.
    photoProjectId: str | None = Field(default=None, strict=True, pattern=r"^[A-Za-z0-9_.:-]{1,128}$")
    warnings: list[BackupWarning] = Field(default_factory=list)
    # The administrator who started a scheduled backup from the screen. Absent when the timer started it.
    requestedBy: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def validate_attempt(self):
        if self.photoProjectId is not None and (self.result != "failed" or self.photoProjectId in (".", "..")):
            raise ValueError("사진 확인 대상이 올바르지 않습니다.")
        if self.result == "unconfirmed":
            _timestamp(self.startedAt)
            if any(value is not None for value in (
                self.finishedAt, self.durationSeconds, self.sizeBytes, self.projects,
                self.photos, self.models, self.decisions, self.archive, self.archiveSha256, self.error,
            )):
                raise ValueError("완료 기록이 없는 백업입니다.")
        else:
            end = _timestamp(self.finishedAt)
            if self.startedAt is not None and _timestamp(self.startedAt) > end:
                raise ValueError("시작 시각이 종료 시각보다 늦습니다.")
        return self


class RestoredKey(BaseModel):
    """A line key that worked when the backup was made. The key itself is stored nowhere."""
    id: str
    name: str | None
    project: str
    issuedAt: datetime | None


class RestoredRole(BaseModel):
    project: str
    role: str


class RestoredAccount(BaseModel):
    username: str
    administrator: bool = Field(strict=True)
    disabled: bool = Field(strict=True)
    # Beyond the role a project gives to everyone. None: could not be read.
    roles: list[RestoredRole] | None


class RestoredAccess(BaseModel):
    """What the backup lets in again, as it was when the backup was made. A count without its list: too long for the
    receipt. Neither: could not be read."""
    backedUpAt: datetime | None
    listed: bool = Field(strict=True)
    lineKeysCount: int | None = Field(ge=0, strict=True)
    accountsCount: int | None = Field(ge=0, strict=True)
    openProjectsCount: int | None = Field(ge=0, strict=True)
    lineKeys: list[RestoredKey] | None
    accounts: list[RestoredAccount] | None
    openProjects: list[RestoredRole] | None


class RestoreRecord(BaseModel):
    finishedAt: str
    verified: bool = Field(strict=True)
    # Missing on receipts made before photo inventories were collected.
    photosVerified: bool | None = Field(default=None, strict=True)
    # Restore-time facts. The backup history belongs to the new installation.
    archiveSha256: str | None = Field(default=None, strict=True, pattern=r"^[a-f0-9]{64}$")
    snapshotAt: str | None = None
    decisionFilesVerified: bool | None = Field(default=None, strict=True)
    # Inspection receipts, audit records and every other store. False: the backup listed none. Missing: an older receipt.
    storesVerified: bool | None = Field(default=None, strict=True)
    # False: not made by a newer version. None: could not be told, or an older receipt.
    newerThanServer: bool | None = Field(default=None, strict=True)
    # Missing on receipts made before the restore looked: what came back is then not known.
    access: RestoredAccess | None = None
    latestDecisionAt: str | None = None
    undatedDecisions: int | None = Field(default=None, ge=0, strict=True)
    clockMismatch: bool = Field(default=False, strict=True)
    projects: int = Field(ge=0, strict=True)
    photos: int = Field(ge=0, strict=True)
    models: int = Field(ge=0, strict=True)
    decisions: int = Field(ge=0, strict=True)
    modelFiles: int | None = Field(default=None, ge=0, strict=True)
    # Missing on old archives. These are categories excluded at backup time, never live setup status or paths.
    resetItems: list[Literal["assistant", "service", "subscription", "tls", "webhook"]] | None = None
    warnings: list[BackupWarning] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_verification(self):
        finished = _timestamp(self.finishedAt)
        if self.decisionFilesVerified:
            if not self.verified or self.undatedDecisions is None or self.undatedDecisions > self.decisions:
                raise ValueError("복원한 결정 기록의 검증 여부와 판정 수가 일치하지 않습니다.")
            from .operation_trends import decision_time_utc

            snapshot = decision_time_utc(self.snapshotAt)
            latest = None
            if self.decisions and not self.undatedDecisions:
                latest = decision_time_utc(self.latestDecisionAt)
            elif self.latestDecisionAt is not None:
                raise ValueError("모든 판정 시각을 확인할 수 없습니다.")
            self.clockMismatch = snapshot > finished or (latest is not None and latest > snapshot)
        elif any(field is not None for field in (self.snapshotAt, self.latestDecisionAt, self.undatedDecisions)):
            raise ValueError("결정 기록을 대조할 기준이 없습니다.")
        if self.resetItems is not None and len(set(self.resetItems)) != len(self.resetItems):
            raise ValueError("복원에서 제외된 항목이 중복됩니다.")
        if self.photosVerified and not self.verified:
            raise ValueError("사진 목록을 대조한 복원 기록이 아닙니다.")
        if self.verified != (self.modelFiles is not None):
            raise ValueError("복원 검증 여부와 파일 수가 일치하지 않습니다.")
        # Each completed model counted during restore has at least one file in its own folder.
        if self.modelFiles is not None and self.modelFiles < self.models:
            raise ValueError("복원한 모델 수보다 대조한 모델 파일 수가 적습니다.")
        return self


class BackupFile(BaseModel):
    """An archive a person has to look at. ``folder``: below the data folder."""
    name: str
    folder: Literal["backups", "backups/scheduled"]
    bytes: int = Field(ge=0)


class BackupFiles(BaseModel):
    """What fills the installation's own backup folder. ``kept``: made by hand, so nothing deletes them but the
    administrator. Archives written elsewhere are not counted."""
    count: int = Field(ge=0)
    bytes: int = Field(ge=0)
    keptCount: int = Field(ge=0)
    keptBytes: int = Field(ge=0)
    # Another backup the size of the last one would leave less than the free space the server needs. None: no backup
    # yet to go by; the first one measures the data before it starts.
    nextFits: bool | None
    # The backups made before upgrades that go with the next successful scheduled backup.
    upgradesToRemove: list[str] = Field(default_factory=list)
    # Named like a backup of the schedule or of an upgrade, but no success is on record: nothing deletes them.
    withoutRecord: list[BackupFile] = Field(default_factory=list)
    # On record as a success, but the rotation could not read them to their end.
    damaged: list[BackupFile] = Field(default_factory=list)


class BackupOverview(BaseModel):
    """Backups are made by the team server's commands; a single-user install has no schedule."""
    teamInstall: bool
    lastSuccessAt: datetime | None = None
    # The recorded success lies ahead of the server clock: the clock was set back after it.
    lastSuccessAhead: bool = False
    # Of the last success, to compare with a copy kept elsewhere and to give to deploy/restore.
    lastWarnings: list[BackupWarning] = Field(default_factory=list)
    lastArchive: str | None = None
    lastArchiveSha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    # Do the backups lie on the data's own file system? None: could not be told.
    sameFileSystem: bool | None = None
    # How many backups made before upgrades stay.
    upgradeKeep: int = Field(default=3, ge=1)
    # missing: no timer is installed. other: the installed timer backs up another data folder.
    schedule: Literal["active", "inactive", "missing", "other", "unknown"]
    nextRunAt: datetime | None = None
    lastTriggerAt: datetime | None = None
    intervalSeconds: int | None = None
    # Time without a success before the overdue alert. 0: the alert is off. None: its setting cannot be read.
    alertAfterSeconds: int | None = None
    running: bool = False
    scheduledFailureAt: datetime | None = None
    scheduledFailureReason: str | None = None
    # The last scheduled backup ended without a result: the server lost power or the run was stopped by force. Its
    # start, or its end when only systemd saw it.
    scheduledCutAt: datetime | None = None
    issues: list[Literal["backup_failed", "backup_overdue", "backups_unreadable"]] = Field(default_factory=list)
    history: list[BackupRecord] = Field(default_factory=list)
    historyIncomplete: bool = False
    files: BackupFiles | None = None
    lastRestore: RestoreRecord | None = None
    restoreIncomplete: bool = False


class UsersOverview(BaseModel):
    total: int
    active: int
    administrators: int
    disabled: int
    passwordChangeRequired: int
    approvalPending: int = 0
    enabledApprovalPending: int = 0
    withoutLogin: int = 0
    # Behind a reverse proxy: a request arrived without X-Forwarded-For in the last day, so sign-in limits could not
    # tell people apart (security review RV-3).
    proxyClientAddressMissing: bool = False


class StorageOverview(BaseModel):
    totalBytes: int
    freeBytes: int
    minimumFreeBytes: int
    lowSpace: bool
    # Clean-ups that wait for an administrator's answer (copy_records.CopyQuestion).
    copyQuestions: list[copy_records.OpenQuestion] = Field(default_factory=list)


class WaitingCopies(BaseModel):
    """Copies the live inspections could not write to one output folder (operations_status.CopiesWaiting)."""
    name: str
    output: str | None
    cause: Literal["full", "unavailable"]
    count: int = Field(ge=1)


class AlertProject(BaseModel):
    id: str
    name: str


class AlertsOverview(BaseModel):
    storageIssues: list[str] = Field(default_factory=list)
    failedAlerts: int = 0
    retryingAlerts: int = 0
    heldAlerts: int = 0
    # Decision notices held back because their project cannot be read, those of folders that cannot be listed included.
    heldNotices: int = 0
    suspendedRejectProjects: int = 0
    blockedMailProjects: int = 0
    stoppedInputs: int = 0
    # The notices of the operation page about copies, and about a project or an inspection that cannot be read.
    copyFolders: list[str] = Field(default_factory=list, description="output folders into which nothing new is put until an "
                                   "administrator has confirmed them or registered them again")
    copyNotices: int = Field(0, description="copies that wait for a person or are not where they belong, and places that "
                             "could not be compared")
    stoppedProjects: int = Field(0, description="projects that could not be started, or with an inspection that cannot be read")
    # Of the projects checked on this page.
    copiesWaiting: list[WaitingCopies] = Field(default_factory=list)
    projectsWithIssues: int = 0
    projectsChecked: int = 0
    affectedProjects: list[AlertProject] = Field(default_factory=list)
    projectIdsByAlert: dict[str, list[str]] = Field(default_factory=dict)
    unavailableProjects: list[AlertProject] = Field(default_factory=list)
    nextOffset: int | None = None
    beforeDigest: str | None = None
    nextDigest: str | None = None
    unreadableFolders: int = 0
    incomplete: bool = False


class PretrainedOverview(BaseModel):
    enabled: bool
    approved: int
    total: int
    states: dict[str, FileState]


class AdminSummary(BaseModel):
    writeRestriction: Literal["applied", "unrestricted", "disabled", "unknown"] = "unknown"
    users: UsersOverview | None = None
    storage: StorageOverview
    backup: BackupOverview
    alerts: AlertsOverview
    pretrained: PretrainedOverview


BACKUP_MARKERS = ("last-scheduled-failure", "schedule-started", "upgrade.lock")


def _walk(folder):
    def refuse(error):
        raise error

    for directory, _, names in os.walk(folder, onerror=refuse):
        yield from (Path(directory) / name for name in names)


def backup_files(root):
    """None when the backup folder cannot be read as a whole: a total that misses files must not look complete."""
    from backend import backup_rotation, backup_schedule

    folder = root / "backups"
    rotated, kept, without_record, damaged = [], [], [], []
    try:
        if folder.is_symlink():
            return None
        known = backup_rotation.successes(root)
        bad = {place: backup_rotation.damaged(root, place) for place in (folder, folder / "scheduled")}
        # Path.rglob passes over a folder that cannot be read.
        for path in _walk(folder) if folder.exists() else ():
            if path.suffix == ".json" or path.name in BACKUP_MARKERS:
                continue
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue  # the scheduled backup removed an old one meanwhile
            if not stat.S_ISREG(info.st_mode):
                continue
            name = {folder: backup_schedule.UPGRADE_NAME, folder / "scheduled": backup_schedule.SCHEDULED_NAME}.get(path.parent)
            if not name or not name.fullmatch(path.name):
                kept.append(info.st_size)
                continue
            rotated.append(info.st_size)
            if path.name not in known or path.name in bad[path.parent]:
                (damaged if path.name in known else without_record).append(BackupFile(
                    name=path.name, folder=path.parent.relative_to(root).as_posix(), bytes=info.st_size))
        needed = backup_schedule.expected_size(root) or max(rotated + kept, default=0)
        fits = backup_schedule.room(root, needed)[0] if needed else None
        leaving = backup_schedule.upgrades_to_remove(root) if folder.exists() else []
    except OSError:
        return None
    sizes = rotated + kept
    return BackupFiles(count=len(sizes), bytes=sum(sizes), keptCount=len(kept), keptBytes=sum(kept), nextFits=fits,
                       upgradesToRemove=leaving, withoutRecord=sorted(without_record, key=lambda file: file.name),
                       damaged=sorted(damaged, key=lambda file: file.name))


def backup_overview(root, team, now=None, person=str):
    from backend import backup_schedule
    from backend.team_restore import BACKUP_STATUS, RESTORE_STATUS, backup_history_info, read_backup_metadata
    from .lifecycle import backup_finished_at
    from .operations_status import storage_issues

    now = time.time() if now is None else now
    finished = backup_finished_at(root)
    schedule = backup_schedule.read(root) if team else backup_schedule.Schedule("unknown")
    failed_at, reason = backup_schedule.failure(root)
    try:
        failed = datetime.fromtimestamp(failed_at, timezone.utc) if failed_at is not None else None
    except (OSError, ValueError, OverflowError):
        failed = None
    try:
        cut = _timestamp(backup_schedule.cut_short(root, schedule))
    except ValueError:
        cut = None
    issues = [i for i in storage_issues(root, now) if i in ("backup_failed", "backup_overdue", "backups_unreadable")]
    history, last, warnings = [], {}, []
    attempts, incomplete = backup_history_info(root)
    for row in attempts[:20]:
        try:
            record = BackupRecord.model_validate(row)
            record.requestedBy = record.requestedBy and person(record.requestedBy)
            history.append(record)
        except (ValueError, OverflowError):
            incomplete = True
    try:
        success = read_backup_metadata(root, BACKUP_STATUS)
        if success is not None:
            if not isinstance(success, dict) or success.get("result", "succeeded") != "succeeded":
                raise ValueError
            _timestamp(success.get("finishedAt"))
            last = success
            if not isinstance(last.get("warnings", []), list):
                raise ValueError
            warnings = [BackupWarning.model_validate(item) for item in last.get("warnings", [])]
    except (OSError, ValueError, RecursionError):
        incomplete = True
    digest = last.get("archiveSha256")
    if not (isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest) and isinstance(last.get("archive"), str)):
        digest = None
    restored, unreadable = None, False
    try:
        receipt = read_backup_metadata(root, RESTORE_STATUS)
        if receipt is not None:
            restored = RestoreRecord.model_validate(receipt)
    except (OSError, ValueError, OverflowError, RecursionError):
        unreadable = True
    return BackupOverview(
        teamInstall=team, lastSuccessAt=finished, schedule=schedule.state, lastWarnings=warnings,
        lastSuccessAhead=finished is not None and finished.timestamp() > now + backup_schedule.CLOCK_SLACK,
        lastArchive=last.get("archive") if digest else None, lastArchiveSha256=digest,
        sameFileSystem=backup_schedule.same_file_system(root), upgradeKeep=backup_schedule.UPGRADE_KEEP,
        nextRunAt=schedule.next_run, lastTriggerAt=schedule.last_trigger, intervalSeconds=schedule.interval,
        alertAfterSeconds=backup_schedule.alert_age(root) if team else 0, running=schedule.running,
        scheduledFailureAt=failed, scheduledFailureReason=reason, scheduledCutAt=cut, issues=issues, history=history,
        historyIncomplete=incomplete, files=backup_files(root) if team else None, lastRestore=restored, restoreIncomplete=unreadable,
    )


@router.get("/server/backups", openapi_extra=policy("direct", role="admin"))
def server_backups(request: Request) -> BackupOverview:
    root = Path(request.app.state.project_dir).parent
    return backup_overview(root, hasattr(request.app.state, "team_accounts"), person=person_formatter(request))


class HeldProject(BaseModel):
    id: str
    name: str
    count: int


class HeldWork(BaseModel):
    """What a person holds now, over all projects: the items of the review lists that nobody else can take. It frees
    itself ``review_claims.CLAIM_TTL`` after it was taken. ``unread``: projects that could not be asked."""
    count: int
    freeAt: datetime | None = None   # when the last of them is free
    projects: list[HeldProject] = Field(default_factory=list)
    unread: int = 0


@router.get("/server/held-work", openapi_extra=policy("direct", role="admin"))
def held_work(request: Request, person: str = Query(min_length=1, max_length=200)) -> HeldWork:
    """Asked before a person is stopped (S192): how much they hold."""
    from . import review_claims, store
    from .paging import visible_projects

    projects, unread, last = [], 0, None
    for project in visible_projects(request):
        try:
            state = store.metadata(project)[0]
            claims = [claim for item in list(state.get("reviewClaims") or {})
                      if (claim := review_claims.active_claim(state, item)).get("owner") == person]
        except Exception:  # one project that cannot be read hides no other
            logging.getLogger(__name__).exception("Could not read who holds what in a project")
            unread += 1
            continue
        if claims:
            projects.append(HeldProject(id=project["id"], name=project["name"], count=len(claims)))
            last = max([*(review_claims.expires_at(claim) for claim in claims), *([last] if last else [])])
    unread += len(getattr(request.state, "left_out", ()))
    return HeldWork(count=sum(project.count for project in projects), freeAt=last, projects=projects, unread=unread)


@router.get("/server/admin-summary", openapi_extra=policy("direct", role="admin"))
def admin_summary(request: Request, alertOffset: int = Query(default=0, ge=0, le=2**31 - 1)) -> AdminSummary:
    from backend.credential_admission import proxy_warning

    from . import operations_status
    from .lifecycle import capacity
    from .paging import project_page

    project_dir = Path(request.app.state.project_dir)
    root = project_dir.parent
    accounts = getattr(request.app.state, "team_accounts", None)
    users = None
    if accounts is not None:
        rows = accounts.users()
        methods = getattr(request.app.state, "team_account_sign_in", None)
        if methods is not None:
            rows = methods(*rows)
        users = UsersOverview(
            total=len(rows), active=sum(not u["disabled"] for u in rows),
            administrators=sum(bool(u["administrator"]) and not u["disabled"] for u in rows),
            disabled=sum(bool(u["disabled"]) for u in rows),
            passwordChangeRequired=sum(bool(u["password_change_required"]) and not u["disabled"] for u in rows),
            approvalPending=sum(bool(u.get("sso_pending")) and bool(u["disabled"]) for u in rows),
            enabledApprovalPending=sum(bool(u.get("sso_pending")) and not u["disabled"] for u in rows),
            withoutLogin=sum(not u["disabled"] and not u.get("sso_linked") and u.get("password_login") is False
                             for u in rows),
            proxyClientAddressMissing=bool(getattr(request.app.state, "team_behind_proxy", False)
                                           and proxy_warning(root) is not None),
        )
    total, free, minimum = capacity(project_dir)
    alerts = AlertsOverview(storageIssues=operations_status.storage_issues(root, time.time()))
    # The catalogue is newest first. A new or removed project shifts every later
    # offset. Fingerprint the prefix already walked by project_page, including
    # unreadable alert stores, without reading their status a second time.
    digest = hashlib.sha256()
    end = alertOffset + 200
    for index, project in enumerate(project_page(request, 0, end + 1)):
        if index == end:
            alerts.incomplete = True
            alerts.nextOffset = end
            alerts.nextDigest = digest.hexdigest()
            break
        if index == alertOffset and alertOffset:
            alerts.beforeDigest = digest.hexdigest()
        digest.update(project["id"].encode() + b"\0")
        if index < alertOffset:
            continue
        try:
            current = operations_status.status(project)
            issues = _project_alerts(project, current.get("activeModelId"))
            stopped = len(operations_status.stopped_inputs(current))
        except (OSError, ValueError, KeyError, sqlite3.Error, ApiV2Error):
            alerts.incomplete = True
            alerts.unavailableProjects.append(AlertProject(id=project["id"], name=project["name"]))
            continue
        alerts.projectsChecked += 1
        alerts.stoppedInputs += stopped
        waiting = [row["copiesWaiting"] for row in current.get("watches", ()) if row.get("copiesWaiting")]
        for row in waiting:
            _add_waiting(alerts.copiesWaiting, row)
        alerts.suspendedRejectProjects += int(issues.reject_stopped)
        alerts.failedAlerts += issues.failed
        alerts.retryingAlerts += issues.retrying
        alerts.heldAlerts += issues.held
        alerts.heldNotices += issues.held_notices
        alerts.blockedMailProjects += int(issues.blocked_mail)
        alerts.copyFolders = sorted({*alerts.copyFolders, *issues.copy_folders})
        alerts.copyNotices += issues.copy_notices
        alerts.stoppedProjects += int(issues.stopped)
        if stopped or waiting or any(issues) or {"designation_removed", "model_files_changed"} & set(current["storageIssues"]):
            alerts.affectedProjects.append(AlertProject(id=project["id"], name=project["name"]))
            for field, count in (
                ("stoppedInputs", stopped), ("stoppedProjects", issues.stopped),
                ("suspendedRejectProjects", issues.reject_stopped), ("failedAlerts", issues.failed),
                ("retryingAlerts", issues.retrying), ("heldAlerts", issues.held),
                ("heldNotices", issues.held_notices), ("blockedMailProjects", issues.blocked_mail),
                ("copyFolders", issues.copy_folders), ("copyNotices", issues.copy_notices),
            ):
                if count:
                    alerts.projectIdsByAlert.setdefault(field, []).append(project["id"])
    if alerts.nextOffset is None:
        # Admin-only. A broken manifest can be skipped before it has an ID or
        # a display name. Count managed folders, never return filesystem paths.
        discoverable = 0
        for folder in project_dir.iterdir():
            if folder.name.startswith(".") or folder.is_symlink() or not folder.is_dir():
                continue
            try:
                # A missing state file also makes a managed folder disappear
                # from project_page. Old desktop projects have no v2 folder.
                (folder / "v2").stat()
            except FileNotFoundError:
                continue
            except PermissionError:
                pass
            discoverable += 1
            alerts.heldNotices += _unlisted_notices(folder)
        listed = alertOffset + alerts.projectsChecked + len(alerts.unavailableProjects)
        alerts.unreadableFolders = max(0, discoverable - listed)
        if alerts.unreadableFolders:
            alerts.incomplete = True
    alerts.projectsWithIssues = len(alerts.affectedProjects)
    files = registry.status()
    needed = [item for item in files["items"] if item["required"]]  # an optional file asks nothing of anybody
    restriction = os.getenv("MODU_SERVICE_WRITE_RESTRICTION")
    return AdminSummary(
        writeRestriction=restriction if restriction in ("applied", "unrestricted", "disabled") else "unknown",
        users=users,
        storage=StorageOverview(totalBytes=total, freeBytes=free, minimumFreeBytes=minimum, lowSpace=free < minimum,
                                copyQuestions=copy_records.open_questions(root)),
        backup=backup_overview(root, accounts is not None, person=person_formatter(request)),
        alerts=alerts,
        pretrained=PretrainedOverview(
            enabled=files["enabled"], total=len(needed),
            approved=sum(item["state"] == "approved" for item in needed),
            states={item["task"]: item["state"] for item in needed},
        ),
    )


def _add_waiting(found, row):
    """Several inspections can write to one output folder: one line for each folder and cause."""
    for one in found:
        if (one.name, one.output, one.cause) == (row["name"], row["output"], row["cause"]):
            one.count += row["count"]
            return
    found.append(WaitingCopies(**{key: row[key] for key in WaitingCopies.model_fields}))


class _ProjectAlerts(NamedTuple):
    failed: int = 0
    retrying: int = 0
    blocked_mail: bool = False
    held: int = 0
    reject_stopped: bool = False
    held_notices: int = 0
    copy_folders: tuple[str, ...] = ()
    copy_notices: int = 0
    stopped: bool = False


def _copy_notices(found):
    """What the notice about copies on the operation page (``PassCopyIssues``) asks for: the folders that only an
    administrator can confirm or register again, and how much else is open there."""
    if not found:
        return (), 0
    asked = found.get("notCompared") or dict(folders=[], inspections=0)
    folders = tuple(item["folder"] for item in asked["folders"] if item["reason"] != "no_answer")
    copies = sum(found.get(state, 0) for state in ("missing", "waiting", "released", "unconfirmed", "unclear", "found", "elsewhere",
                                                   "foreign", "replaced", "unlisted", "noted"))
    return folders, (copies + len(asked["folders"]) - len(folders) + asked["inspections"]
                     + bool(found.get("settingsUnreadSince")))


def _unlisted_notices(folder):
    """The held notices of a folder whose project file or settings are gone or broken: no list of projects has it."""
    from . import decision_records, store

    try:
        if store.is_v2_project(folder) and json.loads((folder / "project.json").read_text(encoding="utf-8")).get("id"):
            return 0
    except (OSError, ValueError, AttributeError):
        pass
    ledger = folder / "v2" / decision_records.FILE
    try:
        if ledger.is_symlink() or not ledger.is_file():
            return 0
        with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute("select count(*) from outbox where held>0").fetchone()[0]
    except (OSError, sqlite3.Error):
        return 0   # the folder itself is reported as unreadable


def _project_alerts(project, active_model: str | None) -> _ProjectAlerts:
    from . import alert_mail, alert_retries, decision_records, live_copies, operations_status, store, unstarted

    directory = store.v2_dir(project)
    stopped = bool(unstarted.held(directory.parent) or unstarted.unreadable_inspections(project))
    lost = unstarted.ledger_lost(project)
    folders, copies = _copy_notices(live_copies.left_by_receipts(project) if lost else live_copies.issues(project))
    if lost or not (directory / decision_records.FILE).is_file():
        return _ProjectAlerts(copy_folders=folders, copy_notices=copies, stopped=stopped)
    with decision_records.connection(directory) as db:
        # An hourly or manual retry moves an alert between tables in one transaction.
        # Read both channels in one snapshot to avoid missing it or counting it twice.
        db.execute("begin")
        failed = db.execute(
            "select (select count(*) from mes.failed_alerts) + (select count(*) from mes.mail_failed)"
        ).fetchone()[0]
        enabled = alert_retries.webhook_enabled(db)
        return _ProjectAlerts(
            failed=failed,
            retrying=alert_retries.count(db, mail=True) + (alert_retries.count(db, mail=False) if enabled else 0),
            blocked_mail=alert_mail.relay_blocked(db),
            held=0 if enabled else alert_retries.held_count(db),
            held_notices=decision_records.held_notices(db),
            reject_stopped=operations_status.active_reject_stop(db, active_model) is not None,
            copy_folders=folders, copy_notices=copies, stopped=stopped,
        )
