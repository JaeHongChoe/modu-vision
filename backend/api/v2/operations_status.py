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
from . import alert_mail, alert_retries, designation, decision_records, field_evidence, inspection, line_commissioning, line_flights, line_keys, model_binding, photo_pages, routes, store
from .model_kind import active_model
from . import watch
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
    duplicateFrames: watch.DuplicateFrames | None = None


StorageIssue = Literal["backup_failed", "backup_overdue", "low_disk_space", "designation_removed", "model_files_changed"]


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


class ExceptionWithdrawal(BaseModel):
    """An automatic-pass exception turned off on upgrade, and the held pass candidates waiting for a person since.

    ``modelId`` is the operating model of that moment, or None where none was designated. The notice stays until an
    administrator has acknowledged it, whichever model is designated later; the held count is only given while that
    model is still the operating one."""
    modelId: str | None = None
    at: str
    message: str
    heldOpenCount: int = 0
    releasesWithdrawn: int = 0


FIELD_RECOUNT = ("저장된 현장 확인 결과를 다시 세어 보니 근거가 맞지 않아 열려 있던 자동 합격 {closed}개를 닫았습니다. "
                 "닫힌 동안 합격 후보는 사람이 확인합니다.")


class MissTargetReset(BaseModel):
    """A miss-rate target looser than the shipped default, reset to the default on upgrade."""
    at: str
    previousTarget: float
    target: float
    message: str
    # Decisions that passed automatically before the reset (the settings screen lists their numbers).
    passedEarlier: int = 0


class MinimumReset(BaseModel):
    """A stored-evaluation minimum below the floor, raised to it on upgrade."""
    at: str
    previousMinimum: int
    minimum: int
    message: str
    passedEarlier: int = 0


class FieldEvidenceRecount(BaseModel):
    """Stored field evidence recounted on upgrade; ``gatesClosed`` automatic passes were open only on the stored figures."""
    at: str
    units: int
    gatesClosed: int
    message: str


class ReturnedInheritedDecisions(BaseModel):
    """Decisions repeated from an earlier inspection that an upgrade returned to review, and when."""
    count: int
    at: str | None


class PassCopyIssue(BaseModel):
    run: str
    photoId: int
    name: str | None
    folder: str
    state: Literal["missing", "waiting", "released"]
    at: str
    file: str | None = Field(None, description="the copy's file name in the pass folder")
    path: str | None = Field(None, description="where the released folder is on the server; managers and administrators")
    folderChanged: bool = Field(False, description="waiting: the connected folder is not the one the copy was put in")


class PassCopyIssues(BaseModel):
    """Live copies of a withdrawn pass that are not confirmed out of the pass folder.

    ``missing``: the copy was no longer there (something downstream took it). ``waiting``: the output
    folder could not be reached yet, or another folder is connected in its place (``folderChanged``); the server
    tries again, and nobody can record such a copy as dealt with. ``released``: the folder's registration was
    released, so only a person can take the copy out of its pass folder."""
    missing: int
    waiting: int
    released: int = 0
    folderChanged: int = Field(0, description="how many of the waiting ones have another folder in the place of theirs")
    moved: int = 0
    # Copies that were gone, or removed from a released folder by hand, as a manager or administrator recorded.
    acknowledged: int = 0
    items: list[PassCopyIssue]


class UpgradedPassCopies(BaseModel):
    """Pass copies made by an earlier version whose photo an upgrade returned to review, and what became
    of them: moved to the review folder, already gone from the pass folder, or still waiting to be moved."""
    moved: int
    missing: int
    waiting: int
    at: str | None


class PassCopyRef(BaseModel):
    run: str = Field(min_length=1, max_length=200)
    photoId: int = Field(ge=1, le=2**63 - 1)


class PassCopyAcknowledgement(BaseModel):
    items: list[PassCopyRef] = Field(min_length=1, max_length=100)
    note: str = Field(min_length=1, max_length=500)
    removed: bool = Field(False, description="The copies in released folders were taken out of the pass folder.")


class PassCopyAcknowledged(BaseModel):
    acknowledged: int
    at: str


class UpgradeNoticesAcknowledged(BaseModel):
    acknowledged: int


class WithdrawnLinePass(BaseModel):
    decisionId: str
    name: str | None = None
    partId: str | None = None
    reason: Literal["source_decision_changed", "conflicting_decisions", "unverified_source", "not_delivered",
                    "drift_recheck"] | None = None
    at: str | None = None
    # False for a record whose photo was not kept: it cannot be opened in the review queue.
    reviewable: bool = True


class WithdrawnLinePasses(BaseModel):
    """Line answers that passed a part and no longer do (a repeated decision changed, the device could not deliver a
    pass a person had decided, or the drift watch's manager sent the pass back), and that nobody has decided again yet.
    The line keeps the answer it received; the part has to be found."""
    count: int
    items: list[WithdrawnLinePass]


class SinglePersonLinePass(BaseModel):
    decisionId: str
    name: str | None = None
    partId: str | None = None
    reviewer: str | None = None
    at: str | None = None


class SinglePersonLinePasses(BaseModel):
    """Line passes that one person made, while the two-person confirmation selected them, before a
    different person had to confirm such a pass. Found once at the upgrade and left as they are.
    ``items`` holds the newest twenty."""
    count: int
    at: str | None
    items: list[SinglePersonLinePass]


class UpgradedLinePasses(BaseModel):
    """Line passes of an earlier version that repeated a person's decision, as the upgrade found them.

    ``tracked`` still stand and are followed from now on. ``withdrawn`` repeated a decision that has changed
    or is contradicted. ``unverified`` could not be matched to their original with certainty. The last two
    are no passes any more and wait for a person (``withdrawnLinePasses``)."""
    tracked: int
    withdrawn: int
    unverified: int
    at: str | None


class LegacyHistoryHeld(BaseModel):
    """Inspected photos and line records whose history an earlier version wrote in a form that does not say
    what an undo took back. What that version showed stands, never as a pass: the upgrade sent those that
    were passes to review, and these are their counts."""
    photos: int
    lines: int
    at: str | None


class OperationsStatus(BaseModel):
    activeModelId: str | None
    watches: list[InputSource]
    lineKeys: list[InputSource]
    storageIssues: list[StorageIssue] = Field(default_factory=list)
    backupScheduleRequired: bool = False
    passCriterion: OverviewPassCriterion | None = None
    passCriterionRevision: str | None = None
    designationRemoval: str | None = None
    # When the operating model's files were first found to differ from the ones it was designated with (model_binding).
    modelFilesChangedAt: str | None = None
    normalLabelRequired: bool = False
    failedAlerts: list[FailedAlert] = Field(default_factory=list)
    # A line PC's commissioning window that is open now: its requests are answered but kept out of production.
    lineCommissioning: line_commissioning.OpenWindow | None = None
    retryingAlerts: list[alert_retries.RetryingAlert] = Field(default_factory=list)
    heldAlerts: list[alert_retries.RetryingAlert] = Field(default_factory=list)
    webhookBlocked: bool = False
    activeRejectStop: RejectStop | None = None
    exceptionWithdrawal: ExceptionWithdrawal | None = None
    missTargetReset: MissTargetReset | None = None
    minimumReset: MinimumReset | None = None
    fieldEvidenceRecount: FieldEvidenceRecount | None = None
    # Inherited decisions stored by an earlier version whose original changed or was contradicted.
    returnedInheritedDecisions: ReturnedInheritedDecisions | None = None
    # A pass was taken back after a watch had copied the photo into the pass folder.
    passCopyIssues: PassCopyIssues | None = None
    upgradedPassCopies: UpgradedPassCopies | None = None
    # Repeats of a changed decision that an inspection was too busy to take back yet. The server retries;
    # until then that inspection is not shown.
    pendingInheritedReturns: int | None = None
    withdrawnLinePasses: WithdrawnLinePasses | None = None
    upgradedLinePasses: UpgradedLinePasses | None = None
    singlePersonLinePasses: SinglePersonLinePasses | None = None
    legacyHistoryHeld: LegacyHistoryHeld | None = None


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
            duplicates = watch.duplicate_frames(db)
            activity = (db.execute("select last_photo,resumed from input_activity").fetchone()
                        if db.execute("select 1 from sqlite_master where name='input_activity'").fetchone()
                        else None)
        last, resumed = activity or (None, None)
        created = datetime.fromisoformat(spec["createdAt"]).timestamp() if spec.get("createdAt") else None
        watch_state = "stopped" if error or state in ("failed", "interrupted") else "paused" if paused else "running"
        row = input_status(root.name, spec["modelId"], active, last, resumed or created,
                           options.get("expectedIntervalSeconds") or default, watch_state, now=now)
        items.append(dict(row, displayName=spec.get("folder"), stopReason=(error or "실시간 검사가 중지되었습니다.") if watch_state == "stopped" else None,
                              canResume=bool(error), duplicateFrames=duplicates))
    return items


def catalog_state(project):
    with photo_pages.connection(project) as db:
        db.execute("begin")
        state, _ = photo_pages.metadata(db)
        current = state.get("activeModelId")
        entry = db.execute("select body from jobs where id=?", (current,)).fetchone() if current else None
        state["jobs"] = {current: json.loads(entry[0])} if entry else {}
    return state


# An evaluation that does not end cannot be stopped from inside the process, and nothing here restarts it: every line of
# the server is answered re-check until a person has the service restarted.
STUCK_MESSAGE = ("라인 사진 한 장의 판정이 끝나지 않아 이 서버의 모든 라인이 재검으로 답합니다. "
                 "부품을 모두 재검으로 보내고 서버 관리자에게 서비스 재시작을 요청하십시오.")


def line_sources(project, active, default, needs_label, *, now):
    sources = line_keys.input_sources(Path(project["project_dir"]).parent, project["id"])
    names = {row[0]: row[5] if line_keys.readable_name(row[5]) else row[0][:8] for row in sources}
    stuck = line_flights.stuck()
    items = []
    for kid, revoked, armed, last, model, _, error in sources:
        # The line whose photo does not end, and every line that sent a photo since: it got a re-check for that reason.
        blocked = stuck is not None and (kid == stuck["keyId"] or (
            not revoked and last is not None and last >= stuck["since"]))
        row = input_status(kid, model, active, last, armed, default,
                           "stopped" if revoked or error or needs_label or blocked else "running", now=now)
        reason = None
        if blocked:
            # A line of another project is not named to people who may not see that project.
            whose = f"라인 ‘{names[stuck['keyId']]}’" if stuck["keyId"] in names else "다른 프로젝트의 라인"
            reason = f"{whose}에서 받은 사진의 판정이 끝나지 않습니다. {STUCK_MESSAGE}"
            row["standing"] = "evaluation:" + timestamp(stuck["since"])  # one alert for this evaluation, not one a photo
        elif needs_label and not revoked:
            reason = "양품 이름표를 지정할 때까지 라인 검사를 중지합니다."
        elif error and not revoked:
            reason = f"{error} 운영 모델을 확인한 뒤 라인 입력을 재개하십시오."
        items.append(dict(row, displayName=names[kid], stopReason=reason,
                          canResume=bool(error and not revoked and not needs_label and not blocked),
                          inputStopped=not revoked and not error and not needs_label and not blocked
                          and armed is not None and now - max(last or 0., armed) >= default))
    return items


def status(project, *, now=None, state=None):
    now = time.time() if now is None else now
    state = catalog_state(project) if state is None else state
    active = active_model(project, state)
    default = expected_interval()
    issues = storage_issues(Path(project["project_dir"]).parent.parent, now)
    if state.get("designationRemoval"):
        issues.append("designation_removed")
    if model_binding.changed_at(state):
        issues.append("model_files_changed")
    needs_label = bool(state.get("normalLabelRequired"))
    return dict(activeModelId=active, normalLabelRequired=needs_label,
                watches=watch_sources(project, active, state.get("archivedInspections", {}), default, now=now),
                storageIssues=issues,
                lineKeys=line_sources(project, active, default, needs_label, now=now))


class ReviewedCriterionChange(designation.PassCriterionChange):
    minimumDefects: int | None = Field(default=None, ge=1, le=MAX_SAFE_INTEGER, strict=True)


@router.put("/operations-status/pass-criterion", response_model=designation.PassCriterion,
            openapi_extra=policy("direct", ReviewedCriterionChange))
def save_reviewed_criterion(project_id: str, request: Request, body: ReviewedCriterionChange):
    return designation.save_pass_criterion(project_id, request, body)


def withdrawn_line_passes(directory, reader):
    """``carried.waiting`` for whoever must not learn a first verdict: a record another person passed again, and
    that waits for a second person, is still listed. Its absence would tell that it was passed."""
    from . import carried
    waits = """from mes.line_copies c left join mes.decisions d on d.id=c.id
               where c.state=? or (json_extract(d.body,'$.lineSecondCheck.state')='pending'
                                   and json_extract(d.body,'$.lineSecondCheck.first') is not ?
                                   and json_type(d.body,'$.sourceDecisionChanged')='object')"""
    with decision_records.connection(directory) as db:
        count = db.execute("select count(*) " + waits, (carried.WITHDRAWN, reader)).fetchone()[0]
        rows = db.execute("""select c.id,c.reason,c.at,json_extract(d.body,'$.name'),json_extract(d.body,'$.partId'),
                             coalesce(json_extract(d.body,'$.fieldImageAvailable'),0) """ + waits
                          + " order by c.at desc, c.id limit ?", (carried.WITHDRAWN, reader, carried.SHOWN)).fetchall()
    return dict(count=count, items=[
        dict(decisionId=identifier, reason=reason, at=at, name=name, reviewable=bool(kept),
             **({"partId": part} if part else {})) for identifier, reason, at, name, part, kept in rows]) if count else None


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
    result["modelFilesChangedAt"] = model_binding.changed_at(state)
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
    withdrawal = state.get("exceptionWithdrawal")
    if withdrawal and not result.get("exceptionWithdrawal"):
        result["exceptionWithdrawal"] = dict(modelId=withdrawal.get("modelId"), at=withdrawal["at"],
                                             message=withdrawal["reason"], heldOpenCount=0,
                                             releasesWithdrawn=withdrawal.get("releases", 0))
    if reset := state.get("missTargetReset"):
        result["missTargetReset"] = dict(at=reset["at"], previousTarget=reset["previous"], target=reset["value"],
                                         message=reset["reason"], passedEarlier=reset.get("passedEarlier", 0))
    if reset := state.get("minimumReset"):
        result["minimumReset"] = dict(at=reset["at"], previousMinimum=reset["previous"], minimum=reset["value"],
                                      message=reset["reason"], passedEarlier=reset.get("passedEarlier", 0))
    if hasattr(request.app.state, "team_accounts"):
        from .lifecycle import backup_timer_enabled
        result["backupScheduleRequired"] = not backup_timer_enabled()
    directory = store.v2_dir(project)
    if (directory / decision_records.FILE).is_file():
        from . import carried
        carried.ensure(project)
        result["returnedInheritedDecisions"] = carried.returned(project)
        result["pendingInheritedReturns"], result["withdrawnLinePasses"] = carried.waiting(project)
        if reader := getattr(request.state, "blind_reader", None):
            result["withdrawnLinePasses"] = withdrawn_line_passes(directory, reader)
        result["upgradedLinePasses"] = carried.adopted(project)
        result["singlePersonLinePasses"] = carried.single_passes(project)
        result["legacyHistoryHeld"] = carried.legacy_held(project)
        from . import access, live_copies
        # A server path is for those who can go and take the copy out.
        responsible = access.role(state, getattr(request.state, "team_actor", None)) in ("admin", "manager")
        result["passCopyIssues"] = live_copies.issues(project, paths=responsible)
        result["upgradedPassCopies"] = live_copies.upgraded(project)
        with decision_records.connection(directory) as db:
            db.execute("begin")
            if window := line_commissioning.current(db):
                result["lineCommissioning"] = dict(keyName=window["keyName"], openedAt=window["openedAt"],
                                                   expiresAt=window["expiresAt"])
            result["activeRejectStop"] = active_reject_stop(db, model)
            if recount := field_evidence.latest_recount(db):
                result["fieldEvidenceRecount"] = dict(
                    at=timestamp(recount["at"]), units=recount["units"], gatesClosed=recount["gatesClosed"],
                    message=FIELD_RECOUNT.format(closed=recount["gatesClosed"]))
            withdrawal = state.get("exceptionWithdrawal")
            if withdrawal and model and withdrawal.get("modelId") == model:
                from .operation_trends import quarter
                held_open = db.execute(
                    "select coalesce(sum(held_open),0) from mes.trend_totals where model=? and q>=?",
                    (model, quarter(withdrawal["at"]))).fetchone()[0]
                result["exceptionWithdrawal"] = dict(modelId=model, at=withdrawal["at"], message=withdrawal["reason"],
                                                     heldOpenCount=held_open,
                                                     releasesWithdrawn=withdrawal.get("releases", 0))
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


@router.post("/operations-status/pass-copies/acknowledge", openapi_extra=policy("direct", PassCopyAcknowledgement))
def acknowledge_pass_copies(project_id: str, request: Request, body: PassCopyAcknowledgement) -> PassCopyAcknowledged:
    """A manager or administrator records that the part behind a missing pass copy was dealt with, or that a copy
    the server cannot reach any more was taken out of the pass folder."""
    from . import access, live_copies

    project = routes._project(request)
    note = body.note.strip()
    if not note:
        raise ApiV2Error(422, "note_required", "확인한 내용을 입력하십시오.")
    items = list(dict.fromkeys((item.run, item.photoId) for item in body.items))
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        raise not_found("확인할 사본")
    with store.transaction(project) as state:
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", access.ACTION_DENIAL["manage"])
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            at, cleared = live_copies.acknowledge(db, items, note, inspection.actor(request), removed=body.removed)
            # The audit record is written with the same lock held; the ledger row keeps the same facts.
            access.audit(state, request, "pass_copy_acknowledged", note=note,
                         items=[dict(run=run, photoId=pid) for run, pid in items],
                         **(dict(removedCopies=cleared) if cleared else {}))
    return PassCopyAcknowledged(acknowledged=len(items), at=at)


UPGRADE_NOTICES = ("exceptionWithdrawal", "missTargetReset", "minimumReset")


@router.post("/operations-status/upgrade-notices/acknowledge", openapi_extra=policy("direct"))
def acknowledge_upgrade_notices(project_id: str, request: Request) -> UpgradeNoticesAcknowledged:
    """A manager or administrator has read what an upgrade turned off or reset (releases withdrawn, a looser miss-rate
    target or a lower stored-evaluation minimum put back). Until then the notices stay, whichever model is operating."""
    from . import access

    project = routes._project(request)
    with store.transaction(project) as state:
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", access.ACTION_DENIAL["manage"])
        seen = [key for key in UPGRADE_NOTICES if state.pop(key, None) is not None]
        if seen:
            access.audit(state, request, "upgrade_notices_acknowledged", notices=seen)
    return UpgradeNoticesAcknowledged(acknowledged=len(seen))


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
                message=STUCK_MESSAGE if row.get("standing") else "검사 입력이 중지되었습니다." if row.get("stopReason") else "예상한 시간 안에 새 사진이 들어오지 않았습니다.")


STORAGE_MESSAGES = {
    "designation_removed": designation.UPGRADE_REMOVAL,
    "model_files_changed": model_binding.NOTICE,
    "backup_failed": "예약 백업이 실패했습니다. 백업 로그를 확인하십시오.",
    "backup_overdue": "예정된 시간 안에 백업이 완료되지 않았습니다.",
    "low_disk_space": "데이터 디스크의 여유 공간이 부족합니다.",
}


def storage_issues(root, now):
    from backend import backup_schedule
    from .lifecycle import backup_finished_at, capacity

    issues = []
    _, free, minimum = capacity(root)
    if free < minimum:
        issues.append("low_disk_space")

    max_age = backup_schedule.alert_age(root) or 0
    failed_at, _ = backup_schedule.failure(root)
    cut = backup_schedule.cut_short(root)
    if max_age > 0 or failed_at is not None or cut:
        finished = backup_finished_at(root)
        success = finished.timestamp() if finished is not None else None
        if success is not None and success > now + backup_schedule.CLOCK_SLACK:
            # Stamped before the clock was set back. It would hide every missing backup until that time comes.
            success = None
        if cut or failed_at is not None and (success is None or failed_at > success):
            issues.append("backup_failed")
        if success is None:
            # A new installation has no backup yet: install-service recorded when its schedule began.
            try:
                started = (root / "backups" / "schedule-started").lstat().st_mtime
                success = started if started <= now else None
            except OSError:
                pass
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
    active = {(kind, row["id"]): (row.get("standing") or row["lastPhotoAt"], notice(project, kind, row, now))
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
