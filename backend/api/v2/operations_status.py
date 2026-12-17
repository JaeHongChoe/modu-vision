"""Read-level input activity and durable transitions into a stopped state."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from backend.engine.job_store import UnknownJob
from . import alert_mail, alert_retries, designation, decision_records, inspection, line_keys, photo_pages, routes, store
from .model_kind import active_model
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")
DEFAULT_EXPECTED_INTERVAL = 300
MAX_SAFE_INTEGER = 2**53 - 1


class InputSource(BaseModel):
    id: str
    displayName: str | None = None
    state: Literal["running", "paused", "stopped"]
    modelId: str | None
    modelMismatch: bool
    lastPhotoAt: str | None
    inputStopped: bool
    expectedIntervalSeconds: int
    stopReason: str | None = None
    canResume: bool = False


StorageIssue = Literal["backup_failed", "backup_overdue", "low_disk_space", "designation_removed"]


class FailedAlert(BaseModel):
    deliveryId: int
    type: alert_mail.MailAlertType
    failedAt: str
    attempts: int


class RejectStop(BaseModel):
    modelId: str
    suspendedAt: str | None
    samples: int | None
    overturned: int | None


def active_reject_stop(db, model: str | None) -> RejectStop | None:
    """Read the original trigger without recomputing or resetting the inspection policy."""
    if not model or not db.execute("select 1 from mes.sqlite_master where name='reject_safety'").fetchone():
        return None
    from . import calibration

    row = calibration.safety_row(db, model)
    if not isinstance(row, dict):
        raise ValueError("Unreadable reject safety record")
    if not row.get("suspended"):
        return None
    # Legacy installations can retain a stop without its original evidence.
    n, k = row.get("samples"), row.get("overturned")
    if type(n) is not int or type(k) is not int or not 0 < k <= n:
        n = k = None
    at = row.get("suspendedAt")
    try:
        if not isinstance(at, str) or datetime.fromisoformat(at).tzinfo is None:
            at = None
    except ValueError:
        at = None
    return RejectStop(modelId=model, suspendedAt=at, samples=n, overturned=k)


class OverviewPassCriterion(designation.PassCriterion):
    # Older installations allowed counts beyond an exact integer in a browser.
    # The original field remains a number for existing clients and policy checks.
    minimumDefectsExact: str | None = None


class OperationsStatus(BaseModel):
    activeModelId: str | None
    watches: list[InputSource]
    lineKeys: list[InputSource]
    storageIssues: list[StorageIssue] = Field(default_factory=list)
    backupScheduleRequired: bool = False
    passCriterion: OverviewPassCriterion | None = None
    passCriterionRevision: str | None = None
    designationRemoval: str | None = None
    normalLabelRequired: bool = False
    failedAlerts: list[FailedAlert] = Field(default_factory=list)
    retryingAlerts: list[alert_retries.RetryingAlert] = Field(default_factory=list)
    heldAlerts: list[alert_retries.RetryingAlert] = Field(default_factory=list)
    webhookBlocked: bool = False
    activeRejectStop: RejectStop | None = None


class InputStoppedNotice(BaseModel):
    type: Literal["input_stopped"]
    time: str
    project: str
    inputType: Literal["watch", "line"]
    inputId: str
    inputName: str | None = None
    modelId: str | None
    lastPhotoAt: str | None
    expectedIntervalSeconds: int
    message: str


def expected_interval():
    try:
        return max(1, min(86400, int(os.environ.get("MODU_INPUT_EXPECTED_INTERVAL_SECONDS", DEFAULT_EXPECTED_INTERVAL))))
    except ValueError:
        return DEFAULT_EXPECTED_INTERVAL


def timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value is not None else None


def input_status(identifier, model, active, last, since, interval, state, *, now):
    recent = max(last or 0., since or 0.) or None
    return dict(id=identifier, modelId=model, modelMismatch=model is not None and model != active,
                state=state, lastPhotoAt=timestamp(last), expectedIntervalSeconds=interval,
                inputStopped=state == "running" and recent is not None and now - recent >= interval)


def watch_sources(project, active, archives, default, *, now):
    items = []
    for root in sorted(inspection.home(project).glob("[!.]*")):
        if root.name in archives or root.is_symlink() or not (root / "run.sqlite").is_file():
            continue
        # Whether a run watches a folder never changes: a folder inspection is skipped before the job ledger is
        # asked about it.
        with inspection.connection(root) as db:
            if not json.loads(db.execute("select spec from run").fetchone()[0]).get("watch"):
                continue
        try:
            state = inspection.registered_job(project, root.name)["state"]
        except inspection.UnlinkedInspection:
            continue
        if state not in ("accepted", "running", "interrupted", "failed"):
            continue
        with inspection.connection(root) as db:  # read after the ledger state, as before
            spec = json.loads(db.execute("select spec from run").fetchone()[0])
            options = spec.get("watch")
            error = inspection.watch_error(db)
            paused = db.execute("select paused from watch_state").fetchone()[0]
            activity = (db.execute("select last_photo,resumed from input_activity").fetchone()
                        if db.execute("select 1 from sqlite_master where name='input_activity'").fetchone()
                        else None)
        last, resumed = activity or (None, None)
        created = datetime.fromisoformat(spec["createdAt"]).timestamp() if spec.get("createdAt") else None
        watch_state = "stopped" if error or state in ("failed", "interrupted") else "paused" if paused else "running"
        row = input_status(root.name, spec["modelId"], active, last, resumed or created,
                           options.get("expectedIntervalSeconds") or default, watch_state, now=now)
        items.append(dict(row, displayName=spec.get("folder"), stopReason=(error or "실시간 검사가 중지되었습니다.") if watch_state == "stopped" else None,
                              canResume=bool(error)))
    return items


def catalog_state(project):
    with photo_pages.connection(project) as db:
        db.execute("begin")
        state, _ = photo_pages.metadata(db)
        current = state.get("activeModelId")
        entry = db.execute("select body from jobs where id=?", (current,)).fetchone() if current else None
        state["jobs"] = {current: json.loads(entry[0])} if entry else {}
    return state


def status(project, *, now=None, state=None):
    now = time.time() if now is None else now
    state = catalog_state(project) if state is None else state
    active = active_model(project, state)
    default = expected_interval()
    issues = storage_issues(Path(project["project_dir"]).parent.parent, now)
    if state.get("designationRemoval"):
        issues.append("designation_removed")
    needs_label = bool(state.get("normalLabelRequired"))
    return dict(activeModelId=active, normalLabelRequired=needs_label,
                watches=watch_sources(project, active, state.get("archivedInspections", {}), default, now=now),
                storageIssues=issues,
                lineKeys=[dict(input_status(kid, model, active, last, armed, default,
                                            "stopped" if revoked or error or needs_label else "running", now=now),
                               displayName=name if line_keys.readable_name(name) else kid[:8],
                               canResume=bool(error and not revoked and not needs_label),
                               stopReason=("정상 이름표를 지정할 때까지 라인 검사를 중지합니다." if needs_label and not revoked else
                                           f"{error} 운영 모델을 확인한 뒤 라인 입력을 재개하십시오." if error and not revoked else None),
                               inputStopped=not revoked and not error and not needs_label and armed is not None
                               and now - max(last or 0., armed) >= default)
                          for kid, revoked, armed, last, model, name, error in
                          line_keys.input_sources(Path(project["project_dir"]).parent, project["id"])])


class ReviewedCriterionChange(designation.PassCriterionChange):
    minimumDefects: int | None = Field(default=None, ge=1, le=MAX_SAFE_INTEGER, strict=True)


@router.put("/operations-status/pass-criterion", response_model=designation.PassCriterion,
            openapi_extra=policy("direct", ReviewedCriterionChange))
def save_reviewed_criterion(project_id: str, request: Request, body: ReviewedCriterionChange):
    return designation.save_pass_criterion(project_id, request, body)


@router.get("/operations-status", openapi_extra=policy("read"))
def operations_status(project_id: str, request: Request) -> OperationsStatus:
    project = routes._project(request)
    state = catalog_state(project)
    result = status(project, state=state)
    model = result["activeModelId"]
    criterion, result["passCriterionRevision"] = designation.reviewed_criterion(project, state, model)
    minimum = criterion["minimumDefects"]
    if type(minimum) is int and minimum > MAX_SAFE_INTEGER:
        criterion["minimumDefectsExact"] = str(minimum)
    result["passCriterion"] = criterion
    if state.get("designationRemoval") and not model:
        removal = state["designationRemoval"]
        result["designationRemoval"] = removal.get("reason") or designation.UPGRADE_REMOVAL
        if removal.get("reason") == designation.INPUT_REMOVAL:
            with photo_pages.connection(project) as db:
                if db.execute("""SELECT 1 FROM repaired_preview_models JOIN jobs USING(id)
                                 WHERE id=? AND json_extract(body,'$.deletedAt') IS NULL
                                 AND json_extract(body,'$.inputFormatBlocked') IS NULL""",
                              (removal.get("modelId"),)).fetchone():
                    result["designationRemoval"] = (
                        "이전 버전에서 카메라 미리 보기를 별도 사진으로 판단해 운영 모델 지정을 해제했습니다. "
                        "원본을 다시 확인해 사진 형식 제한을 해제했습니다. 모델을 검토하고 다시 지정하십시오.")
    if hasattr(request.app.state, "team_accounts"):
        from .lifecycle import backup_timer_enabled
        result["backupScheduleRequired"] = not backup_timer_enabled()
    directory = store.v2_dir(project)
    if (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            db.execute("begin")
            result["activeRejectStop"] = active_reject_stop(db, model)
            result["failedAlerts"] = [
                FailedAlert(deliveryId=identifier, type=kind, failedAt=at, attempts=attempts)
                for identifier, kind, at, attempts in db.execute(
                    "select id,type,failed_at,attempts from mes.failed_alerts order by failed_at desc,id desc"
                )
            ]
            if alert_retries.webhook_enabled(db):
                result["retryingAlerts"] = alert_retries.pending(db, mail=False)
            else:
                result["heldAlerts"] = alert_retries.held(db)
                result["webhookBlocked"] = bool(result["failedAlerts"] or result["heldAlerts"])
    return result


@router.post("/operations-status/alerts/{delivery_id}/retry", status_code=202, openapi_extra=policy("direct"))
def retry_operational_alert(project_id: str, delivery_id: int, request: Request) -> decision_records.DeliveryQueued:
    directory = store.v2_dir(routes._project(request))
    if not (directory / decision_records.FILE).is_file():
        raise not_found("전송 실패 알림")
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        row = db.execute("select body,unixepoch(failed_at) from mes.failed_alerts where id=?", (delivery_id,)).fetchone()
        if not row:
            raise not_found("전송 실패 알림")
        if not alert_retries.webhook_enabled(db):
            raise ApiV2Error(409, "webhook_disabled", "통보 주소를 먼저 설정하십시오.")
        if row[1] is not None:
            db.execute("insert or ignore into mes.alert_first_failure values(?,?)", (delivery_id, row[1]))
        db.execute("insert or replace into mes.manual_alert_round values(?)", (delivery_id,))
        db.execute("insert or replace into mes.alert_round_start values(?,?)", (delivery_id, time.time()))
        db.execute("insert into mes.outbox(id,body) values(?,?)", (delivery_id, row[0]))
        db.execute("delete from mes.failed_alerts where id=?", (delivery_id,))
    return {"deliveryId": delivery_id}


def stopped_inputs(project_status):
    return [(kind, row) for kind, items in (("watch", project_status["watches"]), ("line", project_status["lineKeys"]))
            for row in items if row["inputStopped"] or row.get("stopReason")]


def notice(project, kind, row, now):
    return dict(type="input_stopped", time=timestamp(now), project=project["id"], inputType=kind,
                inputId=row["id"], modelId=row["modelId"], lastPhotoAt=row["lastPhotoAt"],
                expectedIntervalSeconds=row["expectedIntervalSeconds"],
                message="검사 입력이 중지되었습니다." if row.get("stopReason") else "예상한 시간 안에 새 사진이 들어오지 않았습니다.")


STORAGE_MESSAGES = {
    "designation_removed": designation.UPGRADE_REMOVAL,
    "backup_failed": "예약 백업이 실패했습니다. 백업 로그를 확인하십시오.",
    "backup_overdue": "예정된 시간 안에 백업이 완료되지 않았습니다.",
    "low_disk_space": "데이터 디스크의 여유 공간이 부족합니다.",
}


def storage_issues(root, now):
    from .lifecycle import backup_finished_at, capacity

    issues = []
    _, free, minimum = capacity(root)
    if free < minimum:
        issues.append("low_disk_space")

    try:
        max_age = int(os.environ.get("MODU_BACKUP_MAX_AGE_SECONDS", "0"))
    except ValueError:
        max_age = 0
    marker = root / "backups" / "last-scheduled-failure"
    try:
        failed_at = marker.stat().st_mtime if not marker.parent.is_symlink() and not marker.is_symlink() else None
    except (FileNotFoundError, NotADirectoryError):
        failed_at = None
    if max_age > 0 or failed_at is not None:
        finished = backup_finished_at(root)
        success = finished.timestamp() if finished is not None else None
        if failed_at is not None and (success is None or failed_at > success):
            issues.append("backup_failed")
        if max_age > 0 and (success is None or now - success >= max_age):
            issues.append("backup_overdue")
    return issues


def queue_alerts(project, *, now=None):
    now = time.time() if now is None else now
    directory = store.v2_dir(project)
    current = status(project, now=now)
    # A configured destination already has a delivery ledger. The status screen
    # can still show operational problems before a receiver has been configured.
    if not (directory / decision_records.FILE).is_file():
        return
    active = {(kind, row["id"]): (row["lastPhotoAt"], notice(project, kind, row, now))
              for kind, row in stopped_inputs(current)}
    active.update({("storage", issue): (None, dict(
        type=issue, project=project["id"], time=timestamp(now), message=STORAGE_MESSAGES[issue],
    )) for issue in current["storageIssues"]})
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        db.execute("""create table if not exists mes.input_stopped(
                      kind text, id text, last_photo text, primary key(kind,id))""")
        alert_mail.queue(db, active, {(kind, row["id"]): row.get("displayName") for kind, row in stopped_inputs(current)})
        if not alert_retries.webhook_enabled(db):
            return
        prior = {(kind, identifier): last for kind, identifier, last in
                 db.execute("select kind,id,last_photo from mes.input_stopped")}
        for key in prior.keys() - active.keys():
            db.execute("delete from mes.input_stopped where kind=? and id=?", key)
        for key, (last_photo, body) in active.items():
            if key in prior and prior[key] == last_photo:
                continue
            db.execute("insert or replace into mes.input_stopped values(?,?,?)", (*key, last_photo))
            db.execute("insert into mes.outbox(body) values(?)", (json.dumps(body, ensure_ascii=False),))
