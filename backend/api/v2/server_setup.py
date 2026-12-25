"""Administrator setup: approved pretrained files, the administration summary and backup records."""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import time
from typing import Literal, NamedTuple

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator

from backend import pretrained_registry as registry
from backend.assistant.catalogue import policy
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
    error: str | None = None
    # Only attached to a known project's photo failure. Never infer a link from an error message.
    photoProjectId: str | None = Field(default=None, strict=True, pattern=r"^[A-Za-z0-9_.:-]{1,128}$")
    warnings: list[BackupWarning] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_attempt(self):
        if self.photoProjectId is not None and (self.result != "failed" or self.photoProjectId in (".", "..")):
            raise ValueError("사진 확인 대상이 올바르지 않습니다.")
        if self.result == "unconfirmed":
            _timestamp(self.startedAt)
            if any(value is not None for value in (
                self.finishedAt, self.durationSeconds, self.sizeBytes, self.projects,
                self.photos, self.models, self.decisions, self.archive, self.error,
            )):
                raise ValueError("완료 기록이 없는 백업입니다.")
        else:
            end = _timestamp(self.finishedAt)
            if self.startedAt is not None and _timestamp(self.startedAt) > end:
                raise ValueError("시작 시각이 종료 시각보다 늦습니다.")
        return self


class RestoreRecord(BaseModel):
    finishedAt: str
    verified: bool = Field(strict=True)
    # Missing on receipts made before photo inventories were collected.
    photosVerified: bool | None = Field(default=None, strict=True)
    # Restore-time facts. The backup history belongs to the new installation.
    archiveSha256: str | None = Field(default=None, strict=True, pattern=r"^[a-f0-9]{64}$")
    snapshotAt: str | None = None
    decisionFilesVerified: bool | None = Field(default=None, strict=True)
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


class BackupOverview(BaseModel):
    """Backups are made by the team server's commands; a single-user install has no schedule."""
    teamInstall: bool
    lastSuccessAt: datetime | None = None
    schedule: Literal["active", "inactive", "unknown"]
    nextRunAt: datetime | None = None
    scheduledFailureAt: datetime | None = None
    issues: list[Literal["backup_failed", "backup_overdue"]] = Field(default_factory=list)
    history: list[BackupRecord] = Field(default_factory=list)
    historyIncomplete: bool = False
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
    projectsWithIssues: int = 0
    projectsChecked: int = 0
    affectedProjects: list[AlertProject] = Field(default_factory=list)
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
    users: UsersOverview | None = None
    storage: StorageOverview
    backup: BackupOverview
    alerts: AlertsOverview
    pretrained: PretrainedOverview


def next_backup_run():
    """The timer's next elapse as reported by systemd; None when the timer is off or unknown."""
    try:
        result = subprocess.run(
            ["systemctl", "--user", "show", "modu-team-backup.timer", "-p", "NextElapseUSecRealtime",
             "--timestamp=unix", "--value"],
            capture_output=True, encoding="utf-8", errors="replace", timeout=1,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = result.stdout.strip()
    if result.returncode != 0 or not value.startswith("@"):
        return None
    try:
        return datetime.fromtimestamp(int(value[1:]), timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def backup_overview(root, team, now=None):
    from backend.team_restore import BACKUP_STATUS, RESTORE_STATUS, backup_history_info, read_backup_metadata
    from .lifecycle import backup_status
    from .operations_status import storage_issues

    now = time.time() if now is None else now
    current = backup_status(root)
    marker = root / "backups" / "last-scheduled-failure"
    try:
        failed = None
        if not marker.parent.is_symlink() and not marker.is_symlink():
            failed = datetime.fromtimestamp(marker.stat().st_mtime, timezone.utc)
    except (OSError, ValueError, OverflowError):
        failed = None
    issues = [i for i in storage_issues(root, now) if i in ("backup_failed", "backup_overdue")]
    history = []
    attempts, incomplete = backup_history_info(root)
    for row in attempts[:20]:
        try:
            history.append(BackupRecord.model_validate(row))
        except (ValueError, OverflowError):
            incomplete = True
    try:
        success = read_backup_metadata(root, BACKUP_STATUS)
        if success is not None:
            if not isinstance(success, dict) or success.get("result", "succeeded") != "succeeded":
                raise ValueError
            _timestamp(success.get("finishedAt"))
    except (OSError, ValueError, RecursionError):
        incomplete = True
    restored, unreadable = None, False
    try:
        receipt = read_backup_metadata(root, RESTORE_STATUS)
        if receipt is not None:
            restored = RestoreRecord.model_validate(receipt)
    except (OSError, ValueError, OverflowError, RecursionError):
        unreadable = True
    return BackupOverview(
        teamInstall=team, lastSuccessAt=current.finishedAt, schedule=current.schedule,
        nextRunAt=next_backup_run() if current.schedule == "active" else None,
        scheduledFailureAt=failed, issues=issues, history=history,
        historyIncomplete=incomplete, lastRestore=restored, restoreIncomplete=unreadable,
    )


@router.get("/server/backups", openapi_extra=policy("direct", role="admin"))
def server_backups(request: Request) -> BackupOverview:
    root = Path(request.app.state.project_dir).parent
    return backup_overview(root, hasattr(request.app.state, "team_accounts"))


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
        alerts.suspendedRejectProjects += int(issues.reject_stopped)
        alerts.failedAlerts += issues.failed
        alerts.retryingAlerts += issues.retrying
        alerts.heldAlerts += issues.held
        alerts.heldNotices += issues.held_notices
        alerts.blockedMailProjects += int(issues.blocked_mail)
        alerts.copyFolders = sorted({*alerts.copyFolders, *issues.copy_folders})
        alerts.copyNotices += issues.copy_notices
        alerts.stoppedProjects += int(issues.stopped)
        if stopped or any(issues) or {"designation_removed", "model_files_changed"} & set(current["storageIssues"]):
            alerts.affectedProjects.append(AlertProject(id=project["id"], name=project["name"]))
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
    return AdminSummary(
        users=users,
        storage=StorageOverview(totalBytes=total, freeBytes=free, minimumFreeBytes=minimum, lowSpace=free < minimum),
        backup=backup_overview(root, accounts is not None),
        alerts=alerts,
        pretrained=PretrainedOverview(
            enabled=files["enabled"], total=len(needed),
            approved=sum(item["state"] == "approved" for item in needed),
            states={item["task"]: item["state"] for item in needed},
        ),
    )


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
                                                   "foreign", "replaced", "unlisted"))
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
