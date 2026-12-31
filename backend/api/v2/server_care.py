"""Routine server care for the administrator: one extra backup, how many are kept, the restore drill, the retention
period of output copies, and what to know before an upgrade.

The web process keeps the operating-system rights it had. It asks the user service manager to start the backup unit
the installer registered, writes inside the data folder, and reads. Restoring over live data, upgrading and rolling
back stay in the shell; this module only shows their commands. docs/rebuild/admin-server-care-2026-12-22.md
"""
from datetime import datetime, timezone
import logging
import math
import os
from pathlib import Path
import re
import time
from typing import Literal

from fastapi import APIRouter, Request
from .one_press import Receipt
from pydantic import BaseModel, Field

from backend import backup_drill, backup_schedule, server_settings, upgrade_readiness
from backend.assistant.catalogue import policy
from . import copy_records, inspection_folders, inspection_retention
from .access import person_formatter
from .errors import ApiV2Error

router = APIRouter()
Password = Field(max_length=1024)
COUNT_VALID_SECONDS = 3600


class RunningWork(BaseModel):
    """What a stop of the service meets. Training ends and has to be started again; inspections resume."""
    training: int = 0
    inspections: int = 0
    other: int = 0


StartBlock = Literal["no_team", "schedule_unknown", "no_schedule", "other_installation", "not_the_service",
                     "backup_running", "maintenance_running", "drill_running", "disk_nearly_full"]


class BackupStart(BaseModel):
    blockedBy: StartBlock | None = None
    # From the last backup. The service is stopped for about this long.
    expectedBytes: int | None = None
    expectedSeconds: float | None = None
    runningWork: RunningWork


class KeepSetting(BaseModel):
    """count is None when the value in force cannot be read; the backup then stops instead of deleting."""
    count: int | None = None
    source: Literal["saved", "environment"]
    environmentCount: int | None = None
    savedAt: str | None = None
    savedBy: str | None = None
    error: str | None = None
    changeable: bool


class DrillStatus(BaseModel):
    state: Literal["running", "succeeded", "unverified", "failed", "interrupted", "cancelled"]
    startedAt: str
    finishedAt: str | None = None
    durationSeconds: float | None = None
    by: str | None = None
    archive: str
    archiveBytes: int | None = None
    # False: the newest backup of the record is not in the server's backup folder, so an older one was restored.
    latest: bool = True
    backupAt: str | None = None
    projects: int | None = None
    photos: int | None = None
    models: int | None = None
    decisions: int | None = None
    modelFiles: int | None = None
    photosVerified: bool | None = None
    decisionFilesVerified: bool | None = None
    storesVerified: bool | None = None
    recordCompared: bool | None = None
    error: str | None = None
    leftover: str | None = None


class BackupControls(BaseModel):
    start: BackupStart
    keep: KeepSetting
    drill: DrillStatus | None = None
    # Exact commands when the schedule needs work in the shell; empty when it runs.
    scheduleCommands: list[str] = Field(default_factory=list)


class StartBackup(BaseModel):
    password: str = Password
    # The administrator saw that running training ends.
    acceptInterruption: bool = Field(default=False, strict=True)


class KeepChange(BaseModel):
    expectedCount: int | None = Field(default=None, strict=True)
    expectedCountSource: Literal["saved", "environment"] | None = None
    password: str = Password
    # None returns to the value of the service environment.
    count: int | None = Field(ge=1, le=9999, strict=True)


class PasswordOnly(BaseModel):
    password: str = Password


class CopyRetention(BaseModel):
    """0 days: copies stay until someone deletes them."""
    days: int | None = None
    source: Literal["saved", "environment"]
    environmentDays: int | None = None
    savedAt: str | None = None
    savedBy: str | None = None
    error: str | None = None
    # The period covers the copies written after this. None: there is no period, it covers every recorded copy
    # (``includedCopies``), or nobody can tell since when; nothing is deleted then.
    appliesAfter: datetime | None = None
    # How many copies were already there when an administrator included them. None: they were not included.
    includedCopies: int | None = None
    # Copies written before ``countedAt`` that the server has on record (copy_records) in the registered output folders,
    # and how many of them the period in force leaves out. None: could not all be counted, for the reason in
    # ``countError``. Copies without a record are never deleted; GET /server/copy-reports counts them.
    countedAt: datetime
    existingCopies: int | None = None
    uncoveredCopies: int | None = None
    countError: str | None = None


class CopyRetentionChange(BaseModel):
    expectedDays: int | None = Field(default=None, strict=True)
    expectedDaysSource: Literal["saved", "environment"] | None = None
    password: str = Password
    days: int | None = Field(ge=0, le=36500, strict=True)
    # Copies that are already there. It has to be answered whenever there are some; an answer of yes names how many
    # there were, and when they were counted.
    includeEarlier: bool | None = Field(default=None, strict=True)
    earlierCopies: int | None = Field(default=None, ge=0, strict=True)
    countedAt: datetime | None = None


class CopyRemoval(BaseModel):
    """The answer to the CopyReport.question the person saw: the registration, its name, and the check that asked
    (``until``, ``count``). When one of them is another by now, nothing is confirmed and the page asks again. An installation without a team has no accounts:
    whoever sits at it answers, and no password is asked for."""
    password: str = Field(default="", max_length=1024)
    folderId: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    count: int = Field(ge=1, strict=True)
    until: float


class UpgradeCheck(BaseModel):
    state: Literal["running", "succeeded", "failed"]
    startedAt: str
    finishedAt: str | None = None
    by: str | None = None
    # Another installed revision than now: the result belongs to the release before.
    revision: str | None = None
    needsAcknowledgement: bool = False
    lines: list[str] = Field(default_factory=list)
    omitted: int = 0
    error: str | None = None


class UpgradeCommands(BaseModel):
    pauseSchedule: str
    resumeSchedule: str
    upgrade: str | None = None
    rollback: str | None = None
    restore: str
    bundleCheck: str


class UpgradeReadiness(Receipt):
    # False: installed from an offline bundle. deploy/upgrade needs a git checkout.
    checkout: bool
    folder: str
    dataFolder: str
    runningRevision: str | None = None
    installedRevision: str | None = None
    localChanges: int | None = None
    freeBytes: int
    minimumFreeBytes: int
    lastBackupAt: datetime | None = None
    lastBackupBytes: int | None = None
    runningWork: RunningWork
    maintenanceRunning: bool
    rollbackPrevious: str | None = None
    rollbackArchive: str | None = None
    check: UpgradeCheck | None = None
    commands: UpgradeCommands


# ---------- shared parts ----------

def data_root(request):
    return Path(request.app.state.project_dir).resolve().parent


def _capacity(path):
    from .lifecycle import capacity

    return capacity(path)


def _stop(app):
    return getattr(app.state, "inspection_shutdown", None)


def _drill(app):
    if not hasattr(app.state, "backup_drill"):
        app.state.backup_drill = backup_drill.Drill(Path(app.state.project_dir).resolve().parent, _capacity, _stop(app))
    return app.state.backup_drill


def _check(app):
    if not hasattr(app.state, "upgrade_check"):
        app.state.upgrade_check = upgrade_readiness.Check(Path(app.state.project_dir).resolve().parent, _stop(app))
    return app.state.upgrade_check


def recover(app):
    """At server start, before anything can ask for a drill."""
    if hasattr(app.state, "team_accounts"):
        for name in ("backup_drill", "upgrade_check"):
            if hasattr(app.state, name):
                delattr(app.state, name)  # an application started twice has a new stop event
        for step in (lambda: _drill(app).recover(),
                     lambda: backup_schedule.begin_count(Path(app.state.project_dir).resolve().parent)):
            try:
                step()
            except OSError:
                pass  # a full disk or an unreadable backup folder must not keep the server from starting


def _background(app, thread):
    from . import decision_records

    decision_records.background(app, thread)


def _accounts(request):
    accounts = getattr(request.app.state, "team_accounts", None)
    if accounts is None:
        raise ApiV2Error(409, "no_team", "팀 서버에서만 사용할 수 있습니다.")
    return accounts


class _Action:
    """One audited action: the administrator's name, the password, and a record of the answer either way."""

    def __init__(self, request, name, password=None):
        self.accounts, self.name = _accounts(request), name
        self.actor = request.state.team_actor
        if password is not None:
            try:
                inspection_folders.reauthenticate(request, password)
            except ApiV2Error as exc:
                self.record("denied", reason=exc.code)
                raise

    @property
    def username(self):
        return self.actor["username"]

    def record(self, decision="allowed", **details):
        self.accounts.record_action(self.actor["id"], self.name, decision, **details)

    def refuse(self, status, code, message, **details):
        self.record("denied", reason=code)
        raise ApiV2Error(status, code, message, details=details or None)


class _LocalAction:
    """The same in an installation without a team: there is one person and no account. The server's log keeps the record."""
    username = "process-token"

    def __init__(self, name):
        self.name = name

    def record(self, decision="allowed", **details):
        logging.getLogger(__name__).warning("%s · %s · %s", self.name, decision, details)

    def refuse(self, status, code, message, **details):
        self.record("denied", reason=code)
        raise ApiV2Error(status, code, message, details=details or None)


def _action_here(request, name, password):
    if getattr(request.app.state, "team_accounts", None) is None:
        return _LocalAction(name)
    return _Action(request, name, password)


def running_work():
    from backend.engine.job_store import ledger

    work = RunningWork()
    for job in ledger().active():
        if job["state"] == "queued":
            continue
        if job["kind"] in ("training", "specialist_training"):
            work.training += 1
        elif job["kind"] == "inspection":
            work.inspections += 1
        else:
            work.other += 1
    return work


BLOCKS = {
    "no_team": "팀 서버에서만 백업을 시작할 수 있습니다.",
    "schedule_unknown": "서버의 서비스 관리자가 응답하지 않아 백업을 시작할 수 없습니다.",
    "no_schedule": "예약 백업이 설치되지 않아 화면에서 백업을 시작할 수 없습니다. 화면에 표시된 명령을 서버에서 실행하십시오.",
    "other_installation": "이 계정의 예약 백업은 다른 데이터 폴더를 백업합니다. 서버 담당자가 설정을 확인해야 합니다.",
    "not_the_service": "이 서버가 설치된 서비스로 실행되고 있지 않아 백업이 서버를 멈추고 다시 시작할 수 없습니다.",
    "backup_running": "백업이 이미 진행 중입니다.",
    "maintenance_running": "서버에서 백업 또는 업그레이드가 진행 중입니다. 끝난 뒤 다시 시도하십시오.",
    "drill_running": "복원 점검이 진행 중입니다. 끝나거나 취소한 뒤 다시 시도하십시오.",
    "disk_nearly_full": "여유 공간이 부족합니다. 이전 백업을 다른 곳으로 옮긴 뒤 다시 시도하십시오.",
}


def start_block(request, root, schedule):
    from .server_setup import backup_files

    if not hasattr(request.app.state, "team_accounts"):
        return "no_team"
    if schedule.state in ("unknown", "missing", "other"):
        return {"unknown": "schedule_unknown", "missing": "no_schedule", "other": "other_installation"}[schedule.state]
    if schedule.running:
        return "backup_running"
    if backup_schedule.lock_held(root / "backups" / "upgrade.lock"):
        return "maintenance_running"
    if schedule.server_pid != os.getpid():
        return "not_the_service"
    if _drill(request.app).running():
        return "drill_running"
    files = backup_files(root)
    if files is not None and files.nextFits is False:
        return "disk_nearly_full"
    return None


def _last_backup(root):
    from backend.team_restore import backup_history

    return next((row for row in backup_history(root) if row.get("result") == "succeeded"), {})


def _number(value):
    return value if type(value) in (int, float) and value >= 0 else None


# ---------- backups ----------

def keep_setting(root, schedule, person=str):
    text = schedule.keep if schedule.ours else os.environ.get(backup_schedule.KEEP_ENV)
    result = KeepSetting(source="environment", changeable=schedule.ours)
    try:
        result.environmentCount = backup_schedule.environment_keep(text)
    except ValueError as exc:
        result.error = str(exc)
    try:
        saved = server_settings.load(root, backup_schedule.KEEP)
    except server_settings.SettingUnreadable as exc:
        result.source, result.error = "saved", str(exc)
        return result
    if saved:
        return KeepSetting(count=saved["value"], source="saved", environmentCount=result.environmentCount,
                           savedAt=saved["at"], savedBy=person(saved["by"]), changeable=schedule.ours)
    result.count = result.environmentCount
    return result


def drill_status(app, person=str):
    row = _drill(app).record()
    if row is None:
        return None
    try:
        status = DrillStatus.model_validate(row)
    except ValueError:
        return None
    status.by = status.by and person(status.by)
    return status


@router.get("/server/backups/controls", openapi_extra=policy("direct", role="admin"))
def backup_controls(request: Request) -> BackupControls:
    root, person = data_root(request), person_formatter(request)
    team = hasattr(request.app.state, "team_accounts")
    schedule = backup_schedule.read(root) if team else backup_schedule.Schedule("unknown")
    last = _last_backup(root)
    return BackupControls(
        start=BackupStart(blockedBy=start_block(request, root, schedule), expectedBytes=_number(last.get("sizeBytes")),
                          expectedSeconds=_number(last.get("durationSeconds")), runningWork=running_work()),
        keep=keep_setting(root, schedule, person), drill=drill_status(request.app, person),
        scheduleCommands=upgrade_readiness.schedule_commands(root, schedule.state) if team else [],
    )


@router.post("/server/backups/start", status_code=202, openapi_extra=policy("direct", StartBackup, role="admin"))
def start_backup(request: Request, body: StartBackup) -> BackupControls:
    """The unit of the timer, started now. The service stops within seconds, so this answer comes before the backup."""
    action, root = _Action(request, "server.backup.start", body.password), data_root(request)
    schedule = backup_schedule.read(root)
    if block := start_block(request, root, schedule):
        action.refuse(409, block, BLOCKS[block])
    work = running_work()
    if (work.training or work.other) and not body.acceptInterruption:
        action.refuse(409, "work_running", "실행 중인 학습이나 작업이 있습니다. 백업하면 중단되며 자동으로 다시 시작하지 "
                      "않습니다. 확인한 뒤 다시 요청하십시오.", **work.model_dump())
    backup_schedule.request(root, action.username)
    # Before the start: the service that writes this record is about to stop.
    action.record(**work.model_dump())
    if refused := backup_schedule.start():
        backup_schedule.withdraw_request(root)
        action.record("failed", reason=refused)
        raise ApiV2Error(502, "backup_not_started", f"서비스 관리자가 백업을 시작하지 못했습니다. {refused}")
    return backup_controls(request)


@router.put("/server/backups/keep", openapi_extra=policy("direct", KeepChange, role="admin"))
def set_backup_keep(request: Request, body: KeepChange) -> BackupControls:
    action, root = _Action(request, "server.backup.keep", body.password), data_root(request)
    with server_settings.backup_lock:
        schedule = backup_schedule.read(root)
        if not schedule.ours:
            block = {"unknown": "schedule_unknown", "missing": "no_schedule", "other": "other_installation"}[schedule.state]
            action.refuse(409, block, "이 서버의 예약 백업을 확인할 수 없어 보관 개수를 바꾸지 않았습니다.")
        before = keep_setting(root, schedule)
        if (("expectedCount" in body.model_fields_set and body.expectedCount != before.count)
                or ("expectedCountSource" in body.model_fields_set and body.expectedCountSource != before.source)):
            raise ApiV2Error(409, "backup_keep_changed", "백업 보관 설정이 바뀌었으므로 현재 개수를 다시 확인하십시오.",
                             details=dict(count=before.count, source=before.source))
        server_settings.save(root, backup_schedule.KEEP, body.count, action.username)
        action.record(previous=before.count, count=keep_setting(root, schedule).count, saved=body.count is not None)
    return backup_controls(request)


@router.post("/server/backups/drill", status_code=202, openapi_extra=policy("direct", PasswordOnly, role="admin"))
def start_backup_drill(request: Request, body: PasswordOnly) -> BackupControls:
    action, root = _Action(request, "server.backup.drill", body.password), data_root(request)
    if backup_schedule.lock_held(root / "backups" / "upgrade.lock"):
        action.refuse(409, "maintenance_running", BLOCKS["maintenance_running"])
    try:
        row, thread = _drill(request.app).start(action.username)
    except backup_drill.DrillRefused as exc:
        action.refuse(507 if exc.code == "disk_nearly_full" else 409, exc.code, str(exc))
    _background(request.app, thread)
    action.record(archive=row["archive"], id=row["id"])
    return backup_controls(request)


@router.delete("/server/backups/drill", openapi_extra=policy("direct", role="admin"))
def cancel_backup_drill(request: Request) -> BackupControls:
    action = _Action(request, "server.backup.drill.cancel")
    try:
        _drill(request.app).cancel()
    except backup_drill.DrillRefused as exc:
        action.refuse(409, exc.code, str(exc))
    action.record()
    return backup_controls(request)


# ---------- retention of output copies ----------

def _count_copies(request, rule, before):
    """(existing, left out by the period in force, why they could not be counted)"""
    try:
        return *inspection_retention.existing_copies(request, before.timestamp(), rule.covers), None
    except inspection_retention.CopiesUnknown as exc:
        return None, None, str(exc)


def _this_second():
    """The screen sends this time back with the number: up to a second that is over, a count gives the same answer twice."""
    return datetime.now(timezone.utc).replace(microsecond=0)


def copy_retention_view(request, root):
    result, rule = _retention_setting(root, person_formatter(request)), inspection_retention.rule(root)
    if result.days:
        result.includedCopies = rule.included
        if math.isfinite(rule.since):
            result.appliesAfter = datetime.fromtimestamp(rule.after, timezone.utc)
    result.existingCopies, result.uncoveredCopies, result.countError = _count_copies(request, rule, result.countedAt)
    return result


def _retention_setting(root, person=str):
    result = CopyRetention(source="environment", countedAt=_this_second())
    try:
        result.environmentDays = inspection_retention.environment_days()
    except ValueError as exc:
        result.error = str(exc)
    try:
        saved = server_settings.load(root, inspection_retention.SETTING)
    except server_settings.SettingUnreadable as exc:
        result.source, result.error = "saved", str(exc)
        return result
    if saved:
        return CopyRetention(days=saved["value"], source="saved", environmentDays=result.environmentDays,
                             savedAt=saved["at"], savedBy=person(saved["by"]), countedAt=result.countedAt)
    result.days = result.environmentDays
    return result


@router.get("/server/copy-retention", openapi_extra=policy("direct", role="admin"))
def copy_retention(request: Request) -> CopyRetention:
    return copy_retention_view(request, data_root(request))


@router.put("/server/copy-retention", openapi_extra=policy("direct", CopyRetentionChange, role="admin"))
def set_copy_retention(request: Request, body: CopyRetentionChange) -> CopyRetention:
    action, root = _Action(request, "server.copy_retention", body.password), data_root(request)
    with server_settings.retention_lock:
        before = _retention_setting(root)
        if (("expectedDays" in body.model_fields_set and body.expectedDays != before.days)
                or ("expectedDaysSource" in body.model_fields_set and body.expectedDaysSource != before.source)):
            raise ApiV2Error(409, "copy_retention_changed", "사본 보관 설정이 바뀌었으므로 현재 기한을 다시 확인하십시오.",
                             details=dict(days=before.days, source=before.source))
        rule = inspection_retention.rule(root)
        days = body.days
        if days is None:
            if before.environmentDays is None:
                action.refuse(409, "environment_invalid", before.error or "서비스 환경의 보관 기한을 확인하십시오.")
            days = before.environmentDays
        if days and os.name != "posix":
            action.refuse(409, "copy_retention_unavailable", "검사 사본 자동 삭제는 Linux 서버에서만 지원합니다.")
        # A period that stays as it is keeps the copies it covers. Any other one covers what is written from now on.
        same = days == before.days and rule.after != math.inf
        scope = dict(after=rule.after, included=rule.included, answeredAt=rule.answered) if same else dict(after=time.time())
        if days:
            scope = _earlier_copies(request, action, body, rule, same) or scope
        if body.days is None and days:
            # Before the saved period goes: a stop in between leaves that one in force.
            server_settings.save(root, inspection_retention.ENVIRONMENT, days, action.username, **scope)
        server_settings.save(root, inspection_retention.SETTING, body.days, action.username, **(scope if body.days else {}))
        server_settings.save(root, inspection_retention.CONFIRM, None, action.username)  # last: until here nothing is deleted
        action.record(previous=before.days, days=days, saved=body.days is not None,
                      **(dict(includedCopies=scope.get("included")) if days else {}))
    inspection_retention.check_now(request.app)
    return copy_retention_view(request, root)


def _earlier_copies(request, action, body, rule, same):
    """What the administrator decided about the copies that are already there: the scope that includes them, or None."""
    if same and rule.after is None:
        return None  # they are included already
    counted_at = body.countedAt or _this_second()
    if counted_at.tzinfo is None or not 0 <= time.time() - counted_at.timestamp() <= COUNT_VALID_SECONDS:
        action.refuse(409, "earlier_copies_changed", "사본 수를 확인한 지 오래되었습니다. 현재 수를 다시 확인하십시오.")
    existing, left_out, error = _count_copies(request, rule, counted_at)
    count = left_out if same else existing
    if body.includeEarlier:
        if count is None:
            action.refuse(409, "earlier_copies_unknown", f"{error} 이미 있는 사본은 모두 셀 수 있을 때만 포함할 수 있습니다.")
        if body.earlierCopies != count:
            action.refuse(409, "earlier_copies_changed", f"이미 있는 사본이 {count:,}장입니다. 현재 수를 다시 확인하십시오.")
        return dict(after=None, included=count, answeredAt=time.time())
    if body.includeEarlier is None and not same and count != 0:
        found = "이미 있는 사본의 수를 확인하지 못했습니다." if count is None else f"이미 있는 사본이 {count:,}장입니다."
        action.refuse(409, "earlier_copies_undecided", f"{found} 새 보관 기한을 적용할지 선택하십시오.")
    return None


@router.post("/server/copy-reports/confirm", openapi_extra=policy("direct", CopyRemoval, role="admin"))
def confirm_copy_removal(request: Request, body: CopyRemoval) -> copy_records.CopyReports:
    """Let the clean-up go on that waits because it would remove most copies of an output folder at once."""
    action, root = _action_here(request, "server.copy_removal", body.password), data_root(request)
    with inspection_folders.registry(request) as db:
        folder = db.execute("select id,name,output from folders where id=? and output is not null", (body.folderId,)).fetchone()
    if folder is None:
        action.refuse(404, "output_folder_not_found", "등록한 출력 폴더를 찾을 수 없습니다.")
    if folder["name"] != body.name:
        action.refuse(409, "copy_removal_changed", "출력 폴더의 이름이 바뀌었습니다. 폴더와 경로를 다시 확인하십시오.")
    question, rule = None, inspection_retention.rule(root)
    if (root / copy_records.FILE).is_file():
        with copy_records.connection(root) as db:
            question = copy_records.report_of(db, folder["id"], folder["output"]).get("question")
            if question and rule.days and not rule.unknown and (question["count"], question["until"]) == (body.count, body.until):
                copy_records.answer(db, folder["id"], folder["output"], question, action.username)
                action.record(folder=body.name, count=body.count)
                inspection_retention.check_now(request.app)
                return copy_records.copy_reports(request)
    if question is None or not rule.days or rule.unknown:
        action.refuse(409, "copy_removal_not_waiting", "확인을 기다리는 사본 정리가 없습니다. 현재 상태를 다시 확인하십시오.")
    action.refuse(409, "copy_removal_changed", f"그사이 새로 점검했습니다. 한 번에 지울 사본이 {question['count']:,}장입니다. 다시 확인하십시오.")


# ---------- before an upgrade ----------

@router.get("/server/upgrade-readiness", openapi_extra=policy("direct", role="admin"))
def server_upgrade_readiness(request: Request) -> UpgradeReadiness:
    from .lifecycle import backup_finished_at

    root, person = data_root(request), person_formatter(request)
    checkout, installed, changes = upgrade_readiness.source()
    returns = upgrade_readiness.way_back(root)
    last = _last_backup(root)
    row = _check(request.app).record()
    try:
        check = UpgradeCheck.model_validate(row) if row else None
    except ValueError:
        check = None
    if check:
        check.by = check.by and person(check.by)
    try:
        newest, claimed, _ = backup_drill.newest_archive(root)
        sha256 = (claimed or {}).get("archiveSha256")
        sha256 = sha256 if isinstance(sha256, str) and re.fullmatch(r"[0-9a-f]{64}", sha256) else None
        # The restore command reads from the backup folder itself or its scheduled part.
        latest = str(newest.relative_to(root / "backups"))
    except (OSError, ValueError):
        latest = sha256 = None
    _, free, minimum = _capacity(root)
    return UpgradeReadiness(
        checkout=checkout, folder=str(upgrade_readiness.REPOSITORY), dataFolder=str(root),
        runningRevision=os.environ.get("MV_RUNNING_REVISION") or None, installedRevision=installed, localChanges=changes,
        freeBytes=free, minimumFreeBytes=minimum,
        lastBackupAt=backup_finished_at(root), lastBackupBytes=_number(last.get("sizeBytes")), runningWork=running_work(),
        maintenanceRunning=backup_schedule.lock_held(root / "backups" / "upgrade.lock"),
        rollbackPrevious=returns and returns[0], rollbackArchive=returns and returns[1], check=check,
        commands=upgrade_readiness.commands(root, checkout, bool(returns), latest, bool(check and check.needsAcknowledgement), sha256),
    )


@router.post("/server/upgrade-readiness/check", status_code=202, openapi_extra=policy("direct", role="admin"))
def check_upgrade_readiness(request: Request) -> UpgradeReadiness:
    action = _Action(request, "server.upgrade.check")
    revision = os.environ.get("MV_RUNNING_REVISION") or upgrade_readiness.source()[1]
    from . import one_press
    number = one_press.number(request, "upgrade-check")
    with one_press.admission(number):
        check = _check(request.app)
        if number and (check.record() or {}).get("requestDigest") == number:
            return server_upgrade_readiness(request).model_copy(update={"idempotentReplay": True})
        thread = check.start(action.username, revision, **({"request_digest": number} if number else {}))
        if thread is None:
            action.refuse(409, "check_running", "업그레이드 사전 점검이 이미 진행 중입니다.")
        _background(request.app, thread)
        action.record(revision=revision)
    return server_upgrade_readiness(request)
