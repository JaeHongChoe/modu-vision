"""Read-level input activity and durable transitions into a stopped state."""
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, model_serializer

from backend import inspection_device, release_gate
from backend.assistant.catalogue import policy
from backend.engine.job_store import UnknownJob
from . import (
    alert_mail, alert_retries, copy_records, designation, decision_records, field_evidence, inspection, line_commissioning, line_flights,
    ledger_mark, line_keys, model_binding, notice_follow, photo_pages, restored_passes, review_claims, routes, store, unread_notices, unstarted,
)
from .model_kind import active_model
from . import release_answers, server_certificate, stored_values, watch, watch_journal, watch_progress
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")
DEFAULT_EXPECTED_INTERVAL = 300
MAX_SAFE_INTEGER = 2**53 - 1


class CopiesWaiting(BaseModel):
    """Copies a watch has not written yet, because the volume of its output folder is full or the folder cannot be opened
    or written. It ends when they are written."""
    name: str
    output: str | None
    cause: Literal["full", "unavailable"]
    since: str
    count: int = Field(ge=1)


class InputSource(BaseModel):
    id: str
    displayName: str | None = None
    state: Literal["running", "paused", "stopped"]
    modelId: str | None
    modelMismatch: bool
    lastPhotoAt: str | None
    inputStopped: bool
    expectedIntervalSeconds: int
    stopNumber: int | None = None
    stopReason: str | None = None
    # 라인은 판정에 답하지만 사진 도착을 기록하지 못했을 때의 안내 (line_keys.unrecorded).
    activityIssue: str | None = None
    canResume: bool = False
    duplicateFrames: watch.DuplicateFrames | None = None
    copiesWaiting: CopiesWaiting | None = None
    # 폴더 감시가 얼마나 뒤처졌는지 (watch_progress). 라인에는 없다.
    watchProgress: watch_progress.WatchProgress | None = None


# copies_confirm: a clean-up waits for an administrator (copyQuestions). copies_not_written: the volume of an output
# folder is full or away (InputSource.copiesWaiting). backups_unreadable: the newest backup cannot be read to its end.
StorageIssue = Literal["backup_failed", "backup_overdue", "low_disk_space", "designation_removed", "model_files_changed",
                       "copies_confirm", "copies_not_written", "backups_unreadable"]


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


class ReturnedPhoto(BaseModel):
    run: str
    photoId: int
    name: str | None
    at: str


class ReturnedInheritedDecisions(BaseModel):
    """Decisions repeated from an earlier inspection that an upgrade returned to review, and when."""
    count: int
    at: str | None
    items: list[ReturnedPhoto] = []
    """The latest of these photos, whatever was decided on them since. Those of a deleted inspection are left out, and so are the ones
    returned by a version that only counted them."""


class PassCopyIssue(BaseModel):
    run: str
    photoId: int
    publication: str = Field("", description="which copy of the photo: one can be published and withdrawn again, "
                             "and a per-verdict copy has its own")
    name: str | None
    folder: str
    state: Literal["missing", "waiting", "released", "unconfirmed", "unclear", "found", "elsewhere", "foreign", "replaced",
                   "unlisted", "noted"]
    reason: Literal["stage_left", "copy_name_taken", "copy_not_on_record", "folder_changed",
                    "folder_changed_name_taken", "replaced", "copy_replaced_moved"] | None = None
    at: str
    file: str | None = Field(None, description="the copy's file name in the pass folder; for a per-verdict copy, "
                             "its place below the output folder")
    path: str | None = Field(None, description="where the folder a person has to look into is on the server; "
                             "managers and administrators")
    folderChanged: bool = Field(False, description="waiting: the connected folder is not the one the copy was put in")
    passFolderMissing: bool = Field(False, description="Only for missing copies. The pass folder itself was absent.")
    warnsPhoto: bool = Field(description="This copy is a reason for a warning on the photo and its inspection.")
    inPassFolder: bool = Field(False, description="This copy is included in the inPassFolder count.")
    # Of a copy that waits: the verdict folder it lies in now (absent: not known) and the one it belongs in. Of one that was
    # ``found``: the folder it was moved to (the pass folder: not yet; absent: it was gone). Of one that was
    # ``replaced``: the folder the file was moved to. Of one that lies ``elsewhere``:
    # the folder it lies in, and the pass folder.
    place: str | None = None
    target: str | None = None
    cause: Literal["name_taken", "other_file", "not_comparable"] | None = Field(
        None, description="waiting for the pass folder: a different file has the name there, the file is not the photo that was "
                          "judged, or nothing on record says what that photo held")
    finding: int | None = Field(None, description="found, elsewhere, foreign, replaced, unlisted: the number of the finding, to "
                                "acknowledge it with")
    other: str | None = Field(None, description="found, elsewhere: a second, different file that had the same name and was "
                              "kept. replaced: the name the file had in the pass folder")

    @model_serializer(mode="wrap")
    def _missing_only(self, serialize):
        data = serialize(self)
        if self.state != "missing":
            data.pop("passFolderMissing", None)
        return data


class FolderNotCompared(BaseModel):
    folder: str
    reason: Literal["no_answer", "unconfirmed", "missing", "other"] = Field(
        description="it did not answer; an administrator has still to confirm it; its mark is gone; it is another folder")


class CopiesNotCompared(BaseModel):
    """What the server could not read, look into or compare yet. It asks again in every round, and puts nothing new into a
    folder that is not confirmed."""
    since: str
    folders: list[FolderNotCompared]
    inspections: int = Field(description="inspections whose copies could not be read")


class PassCopyIssues(BaseModel):
    """Copies that are not confirmed in the folder of their verdict. Those that may still be in the pass folder
    come first, followed by other copies that warn a photo, then all other copies. Within each group, those that
    need a person precede the waiting copies.

    ``missing``: the server could not find the copy in the pass folder, or the folder itself was missing.
    ``waiting``: it lies in another folder than its verdict says, because the output folder could not be written
    yet, or another folder is connected in its place (``folderChanged``). The server tries again, and nobody can record
    such a copy as dealt with. ``released``: the folder's registration was released, so only a person can take the copy out
    of its pass folder. ``unconfirmed``: an earlier version recorded too little to say whether the connected folder is the
    one the copy was put in, so a person has to look. ``unclear``: the photo is a pass, and a disturbance left neither its
    staged file nor its copy: it may have reached the pass folder and been taken from there. The server does not copy it
    again. A start asks the folders themselves. ``found``: a file was in the pass folder without a pass on record and
    may still be there (see ``place``). The next process may have taken the part already.
    ``elsewhere``: the photo is a pass and its file lies in another folder. The server only moves it after a person
    confirmed the photo again.
    ``foreign``: another folder is connected in the place of the output folder, and in its pass folder lies a file that has
    the name of a copy and is not the photo; it was left there. ``replaced``: the photo is no pass, and the file that had the
    name of its copy in the pass folder does not hold the photo that was judged. It was moved out (``place``) and never goes
    back by itself; the copy itself was not there. ``unlisted``: a per-verdict copy that is on no record (made
    after the backup that was restored) has files in its pass folder; ``run`` is empty and ``photoId`` 0."""
    missing: int
    waiting: int
    released: int = 0
    unconfirmed: int = 0
    unclear: int = 0
    found: int = 0
    elsewhere: int = 0
    foreign: int = 0
    replaced: int = 0
    unlisted: int = 0
    noted: int = 0
    folderChanged: int = Field(0, description="how many of the waiting ones have another folder in the place of theirs")
    passFolderMissing: int = Field(0, description="Missing copies whose pass folder was absent, across all pages.")
    warnsPhoto: int = Field(description="Number of copies that warn on their photo, across all pages.")
    inPassFolder: int = Field(0, description="Number of copies of withdrawn passes that may still be in the pass folder, "
                              "including those requiring manual removal.")
    moved: int = 0
    # Copies that were gone, or removed from a released folder by hand, as a manager or administrator recorded.
    acknowledged: int = 0
    # The project's settings cannot be read since then: the files of every pass were moved to the review folder.
    settingsUnreadSince: str | None = None
    notCompared: CopiesNotCompared | None = None
    items: list[PassCopyIssue]
    next: int | None = Field(None, description="the offset of the next page of items")


class UpgradedPassCopies(BaseModel):
    """Pass copies made by an earlier version whose photo an upgrade returned to review, and what became
    of them: moved to the review folder, already gone from the pass folder, or still waiting to be moved."""
    moved: int
    missing: int
    waiting: int
    at: str | None


class PassCopyRef(BaseModel):
    run: str = Field(max_length=200)
    photoId: int = Field(ge=0, le=2**63 - 1)
    publication: str | None = Field(None, max_length=300, description="which copy; omitted: the photo's only open one")
    finding: int | None = Field(None, ge=1, le=2**63 - 1, description="the item's own number, when it has one")


class PassCopyAcknowledgement(BaseModel):
    items: list[PassCopyRef] = Field(min_length=1, max_length=100)
    note: str = Field(min_length=1, max_length=500)
    removed: bool = Field(False, description="The copies the server cannot take out were taken out of the pass folder.")


class PassCopyAcknowledged(BaseModel):
    acknowledged: int
    at: str


class UpgradeNoticesAcknowledged(BaseModel):
    acknowledged: int


class WithdrawnLinePass(BaseModel):
    decisionId: str
    name: str | None = None
    partId: str | None = None
    # The same reasons as the record's ``sourceDecisionChanged`` (decision_records.SourceDecisionChanged).
    reason: Literal["source_decision_changed", "conflicting_decisions", "unverified_source", "same_photo_other_part",
                    "carried_pass_ended", "not_delivered", "record_damaged", "drift_recheck"] | None = None
    at: str | None = None
    # False for a record whose photo was not kept: it cannot be opened in the review queue.
    reviewable: bool = True


class WithdrawnLinePasses(BaseModel):
    """Line answers that passed a part and no longer do (a repeated decision changed, the person's decision could not be
    delivered by the device, or the drift watch's manager sent the pass back), and that nobody has decided again yet. The
    line keeps the answer it received; the part has to be found."""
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


RECEIVER_REENTRY = "판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오."


class ReceiverReentry(BaseModel):
    """A restored project notified a receiver, and nobody has registered it again or ended the notices yet."""
    message: str
    heldCount: int


class UnlinkedReject(BaseModel):
    decisionId: str
    run: str | None
    """검사 번호. 라인 기록이면 없다."""
    photoId: int | None
    name: str | None
    why: Literal["picture", "record", "line", "moved"]
    """picture: 사진을 확인할 수 없음, record: 사진의 결정 기록을 읽을 수 없음, line: 라인 기록을 읽을 수 없음,
    moved: 이 번호에 다른 사진이 있고 불합격으로 판정한 사진은 파일 내용으로만 알 수 있음 (carried.displace)."""
    at: str
    openable: bool
    """검사 결과를 열어 사진을 다시 판정할 수 있다."""


class UnlinkedRejects(BaseModel):
    """어느 사진의 것인지 확인할 수 없는 불합격 기록. 하나라도 있으면 합격을 내보내지 않는다 (pass_stops)."""
    count: int
    items: list[UnlinkedReject]


class DisplacedReject(BaseModel):
    run: str
    photoId: int
    name: str | None
    """지금 이 번호에 있는 사진이 아니라 불합격으로 판정한 사진의 이름. 기록에서 읽을 수 없으면 없다."""
    at: str


class DisplacedRejects(BaseModel):
    """불합격으로 판정한 사진의 번호에 이제 다른 사진이 있는 기록 (carried.displace). 그 불합격은 같은 사진의 합격을 계속 막는다."""
    count: int
    items: list[DisplacedReject]


class UnmatchedPass(BaseModel):
    decisionId: str
    run: str | None
    """검사 번호. 라인 기록이면 없다."""
    photoId: int | None
    name: str | None
    at: str


class UnmatchedPasses(BaseModel):
    """판정 기록을 대조할 수 없어 재검으로 두는 합격 판정 (decision_records.unmatched_passes)."""
    count: int
    items: list[UnmatchedPass]


class ChangedRecord(BaseModel):
    decisionId: str
    verdict: Literal["합격", "재검"]
    name: str | None = None
    partId: str | None = None


class PassesChanged(BaseModel):
    """Many records that ended being a pass (``ended``) or began to be one (``standing``) at once, by what an upgrade
    or a change of a setting made of them (``notice_follow``). ``lines`` of them are line records, and ``notices`` of them
    were told to the receiver of notices; None: an upgrade is told as one notice, and of another setting than the two-person
    check only the records are known that the receiver had been told of. ``items`` holds the newest twenty;
    ``/decision-search?change=`` gives the whole list."""
    change: str
    kind: Literal["upgrade", "setting"]
    at: str
    ended: int
    standing: int
    lines: int
    notices: int | None = None
    items: list[ChangedRecord]


class HeldNotices(BaseModel):
    """Decision notices that are held back because the project cannot be read (``decision_records.CannotTell``)."""
    count: int
    reason: Literal["project_unreadable"]
    message: str


class LedgerLoss(BaseModel):
    foundAt: str
    hadAddress: bool
    missingSince: str | None = None


class InspectionFallback(BaseModel):
    since: str
    message: str


class OperationsStatus(BaseModel):
    backgroundFailures: list[unstarted.BackgroundFailure] = Field(default_factory=list)
    trainingHold: Literal["normal_label_changed", "no_field_gate"] | None = None
    inspectionFallback: InspectionFallback | None = None
    dailyRejections: str | None = None
    ledgerLoss: LedgerLoss | None = None
    activeModelId: str | None
    watches: list[InputSource]
    lineKeys: list[InputSource]
    afterUpgrade: str | None = None
    storageIssues: list[StorageIssue] = Field(default_factory=list)
    # The clean-ups of the output folders of this server that wait for an administrator.
    copyQuestions: list[copy_records.OpenQuestion] = Field(default_factory=list)
    backupScheduleRequired: bool = False
    # The schedule is known to be off or not installed, as the administrator's page says it (``backup_schedule.read``).
    backupScheduleOff: bool = False
    # Of the defects that people found in parts the operating model saw as good: the photos on which their opinions differ
    # and nobody has settled it. For managers only: whoever judges the photo again must not know.
    disputedMissCount: int | None = None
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
    receiverReentry: ReceiverReentry | None = None
    heldNotices: HeldNotices | None = None
    unreadNotices: unread_notices.UnreadNotices | None = None
    # Passes that are held back after a restore until a person has decided the record.
    restoredPasses: restored_passes.RestoredPasses | None = None
    activeRejectStop: RejectStop | None = None
    exceptionWithdrawal: ExceptionWithdrawal | None = None
    missTargetReset: MissTargetReset | None = None
    minimumReset: MinimumReset | None = None
    fieldEvidenceRecount: FieldEvidenceRecount | None = None
    # Inherited decisions stored by an earlier version whose original changed or was contradicted.
    returnedInheritedDecisions: ReturnedInheritedDecisions | None = None
    # A pass was taken back after a watch had copied the photo into the pass folder.
    passCopyIssues: PassCopyIssues | None = None
    passCopyWarning: str | None = None
    correctionWarning: str | None = None
    upgradedPassCopies: UpgradedPassCopies | None = None
    # Repeats of a changed decision that an inspection was too busy to take back yet. The server retries;
    # until then that inspection is not shown.
    pendingInheritedReturns: int | None = None
    withdrawnLinePasses: WithdrawnLinePasses | None = None
    upgradedLinePasses: UpgradedLinePasses | None = None
    singlePersonLinePasses: SinglePersonLinePasses | None = None
    legacyHistoryHeld: LegacyHistoryHeld | None = None
    unlinkedRejects: UnlinkedRejects | None = None
    displacedRejects: DisplacedRejects | None = None
    unmatchedPasses: UnmatchedPasses | None = None
    # The newest changes that concerned many records at once.
    passesChanged: list[PassesChanged] = Field(default_factory=list)
    # The project cannot be started or read (nothing else is known then but ``passCopyIssues``), or an inspection cannot.
    stopped: unstarted.StoppedProject | None = None
    omittedInspectionCount: int = 0
    # Inspections that cannot store their results for now and go on by themselves.
    waitingInspections: list[unstarted.WaitingInspections] = Field(default_factory=list)
    # The two-person check is on where nobody signs in: no pass of a person ever ends its wait there.
    secondCheckWithoutAccounts: bool = False
    # From which age of its oldest waiting photo a watch is told to be behind (``PUT …/operations-status/watch-limit``).
    watchBehindLimitSeconds: int = watch_progress.DEFAULT_LIMIT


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


def watch_sources(project, active, archives, default, *, now, unavailable=None, settings=None):
    items = []
    for root in sorted(inspection.home(project).glob("[!.]*")):
        if root.name in archives or root.is_symlink() or not store.run_file(root):
            continue
        try:
            item = _watch_source(project, root, active, default, now, settings)
        except (*unstarted.UNREADABLE, OSError) as exc:
            if unavailable is not None:
                unavailable.add(("watch", root.name))
            if unstarted.passing(exc):
                if unavailable is None:  # the page uses the shared busy-file response
                    raise
            elif not unstarted.inspection_unreadable(project, root.name, exc) or not unstarted.unreadable(project, root.name):
                unstarted.omitted(project, root.name)
            continue
        if item:
            items.append(item)
    return items


def _watch_source(project, root, active, default, now, settings=None):
    """The state of the watch of one inspection, None when it has none or it ended. One that ended with a wait above the limit
    that no check has told of comes as ``ended`` until then: only the checks for notices see it (``status``)."""
    # Whether a run watches a folder never changes: a folder inspection is skipped before the job ledger is
    # asked about it.
    with inspection.connection(root) as db:
        if not stored_values.run_spec(db).get("watch"):
            return None
        overrun = watch_progress.longest(db, root)[1] > watch_progress.limit(settings)
    try:
        state = inspection.registered_job(project, root.name)["state"]
    except inspection.UnlinkedInspection:
        return None
    ended = state in ("aborted", "completed")
    if state not in ("accepted", "running", "interrupted", "failed") and not (ended and overrun):
        return None
    intake = watch_journal.snapshot(root)
    with inspection.connection(root) as db:  # read after the ledger state, as before
        db.execute("begin")
        spec = stored_values.run_spec(db)   # first read retries between commits, then the snapshot is pinned
        number = watch.stop_number(db)
        options = spec.get("watch")
        error = inspection.watch_error(db)
        paused = db.execute("select paused from watch_state").fetchone()[0]
        duplicates = watch.duplicate_frames(db)
        copies = inspection.waiting_copies(db)
        progress = watch_progress.view(db, root, settings, intake, now=now,
                                       running=state == "running" and not error and not paused)
        activity = (db.execute("select last_photo,resumed from input_activity").fetchone()
                    if db.execute("select 1 from sqlite_master where name='input_activity'").fetchone()
                    else None)
    last, resumed = activity or (None, None)
    created = datetime.fromisoformat(spec["createdAt"]).timestamp() if spec.get("createdAt") else None
    if ended:   # nothing is asked of it any more, and no photo is expected
        row = input_status(root.name, spec["modelId"], active, last, None, default, "ended", now=now)
        return dict(row, displayName=spec.get("folder"), stopNumber=number, stopReason=None, canResume=False,
                    duplicateFrames=duplicates, copiesWaiting=None, watchProgress=progress)
    watch_state = "stopped" if error or state in ("failed", "interrupted") else "paused" if paused else "running"
    row = input_status(root.name, spec["modelId"], active, last, resumed or created,
                       options.get("expectedIntervalSeconds") or default, watch_state, now=now)
    reason = inspection.RESTORED_WATCH if state == "interrupted" else error or "실시간 검사가 중지되었습니다."
    return dict(row, displayName=spec.get("folder"), stopNumber=number, stopReason=reason if watch_state == "stopped" else None,
                canResume=bool(error) or state == "interrupted", duplicateFrames=duplicates, copiesWaiting=copies,
                watchProgress=progress)


def training_hold(project, state, model):
    """Describe the operating classifier only when the stored classes and roles establish the cause."""
    if not model or project.get("task") != "classification" or not state.get("normal_label") or state.get("normalLabelRequired"):
        return None
    from . import model_description

    try:
        meta = model_description.require(project, model)
        if not meta.get("classes") or meta.get("engine") == "patch":
            return None
        _, normal = inspection._classification_roles(project, model, state, meta=meta)
        if len(normal) != 1:
            return "normal_label_changed"
        gate = meta.get("passGate") or {}
        if not gate.get("normalClass"):
            return "no_field_gate"
        if gate["normalClass"] not in normal:
            return "normal_label_changed"
    except (model_description.Unread, OSError, ValueError):
        return None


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


UNRECORDED_MESSAGE = ("이 라인의 최근 사진 도착 시각을 기록하지 못했습니다. 라인에는 판정대로 답했으나 마지막 사진 시각이 실제와 다를 수 있습니다. "
                      "서버 관리자에게 저장 공간과 데이터 폴더의 쓰기 권한 확인을 요청하십시오.")


def line_sources(project, active, default, needs_label, *, now):
    if not release_gate.line():   # a key of an earlier version waits for no photo
        return []
    sources = line_keys.input_sources(Path(project["project_dir"]).parent, project["id"])
    names = {row[0]: row[5] if line_keys.readable_name(row[5]) else row[0][:8] for row in sources}
    stuck = line_flights.stuck()
    items = []
    for kid, revoked, armed, last, model, _, error, number in sources:
        # One evaluation serves every line of the server: while it does not end, none of them works, also a line that has
        # sent nothing since. Its next part would be answered re-check, whatever the line last noted.
        blocked = stuck is not None and (kid == stuck["keyId"] or not revoked)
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
        missed = None if revoked else line_keys.unrecorded.get(kid)
        items.append(dict(row, displayName=names[kid], stopNumber=number, stopReason=reason,
                          activityIssue=UNRECORDED_MESSAGE if missed is not None and missed >= (last or 0.) else None,
                          canResume=bool(error and not revoked and not needs_label and not blocked),
                          inputStopped=not revoked and not error and not needs_label and not blocked
                          and armed is not None and now - max(last or 0., armed) >= default))
    return items


def _installation_storage(project, data, now):
    """Home asks once about the whole installation, including all output-folder reports.
    Keep project-specific issues in the caller's own list. Never remember a failed reading."""
    from . import upgrade_space
    page = project.storage if isinstance(project, store.ListedProject) else None
    if page is not None and data in page:
        issues, kept, questions = page[data]
        return list(issues), kept, questions
    questions = copy_records.open_questions(data) if page is not None else None
    issues = storage_issues(data, now) if page is None else storage_issues(data, now, questions=questions)
    kept = upgrade_space.notice(data) if "low_disk_space" in issues else None
    if page is not None:
        page[data] = tuple(issues), kept, questions
    return issues, kept, questions


def status(project, *, now=None, state=None, unavailable=None, ended=False):
    """``ended``: also the watches that ended with a wait nobody was told of (``_watch_source``)."""
    now = time.time() if now is None else now
    state = catalog_state(project) if state is None else state
    active = active_model(project, state)
    default = expected_interval()
    data = Path(project["project_dir"]).parent.parent
    issues, kept, questions = _installation_storage(project, data, now)
    if state.get("designationRemoval"):
        issues.append("designation_removed")
    if model_binding.changed_at(state):
        issues.append("model_files_changed")
    needs_label = bool(state.get("normalLabelRequired"))
    watches = watch_sources(project, active, state.get("archivedInspections", {}), default, now=now, unavailable=unavailable,
                            settings=state)
    if not ended:
        watches = [row for row in watches if row["state"] != "ended"]
    if any(row.get("copiesWaiting") for row in watches):
        issues.append("copies_not_written")
    if questions is None:
        questions = copy_records.open_questions(data) if "copies_confirm" in issues else []
    return dict(activeModelId=active, normalLabelRequired=needs_label, watchBehindLimitSeconds=watch_progress.limit(state), watches=watches, storageIssues=issues, afterUpgrade=kept,
                copyQuestions=questions,
                lineKeys=line_sources(project, active, default, needs_label, now=now))


class ReviewedCriterionChange(designation.PassCriterionChange):
    minimumDefects: int | None = Field(default=None, ge=1, le=MAX_SAFE_INTEGER, strict=True)


@router.put("/operations-status/pass-criterion", response_model=designation.PassCriterion,
            openapi_extra=policy("direct", ReviewedCriterionChange))
def save_reviewed_criterion(project_id: str, request: Request, body: ReviewedCriterionChange):
    return designation.save_pass_criterion(project_id, request, body)


@router.put("/operations-status/watch-limit", openapi_extra=policy("direct", watch_progress.WatchLimitChange))
def save_watch_limit(project_id: str, request: Request, body: watch_progress.WatchLimitChange) -> watch_progress.WatchLimit:
    """From which age of the oldest waiting photo a watch of this project is told to be behind."""
    from . import access

    project = routes._project(request)
    with store.transaction(project) as state:
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", access.ACTION_DENIAL["manage"])
        current = watch_progress.limit(state)
        if body.expected is not None and body.expected != current:
            raise ApiV2Error(409, "watch_limit_changed",
                             "다른 담당자가 감시 지연 알림 기준을 변경했습니다. 화면을 새로 고친 뒤 다시 입력하십시오.")
        if body.seconds != current:
            access.audit(state, request, "watch_limit_changed", previous=current, current=body.seconds)
            state[watch_progress.LIMIT_KEY] = body.seconds
    return watch_progress.WatchLimit(seconds=body.seconds)


def _copies_of_stopped(project, *, offset=0, summary=None):
    from . import live_copies

    if unstarted.ledger_lost(project):
        issues = live_copies.left_by_receipts(project, offset=offset)
        if issues and summary is not None:
            summary["passCopyWarning"] = live_copies.WITHDRAW_WARNING
        return issues
    try:
        return live_copies.issues(project, offset=offset, summary=summary)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, ApiV2Error):
        return None   # the ledger is damaged as well: the reason of the project says what to do


@router.get("/operations-status", openapi_extra=policy("read"))
def operations_status(project_id: str, request: Request) -> OperationsStatus:
    from . import live_copies

    if stopped := getattr(request.state, "project_stopped", None):
        warnings = {}
        issues = _copies_of_stopped(request.state.scoped_project, summary=warnings) if stopped.projectId else None
        return OperationsStatus(activeModelId=None, watches=[], lineKeys=[], stopped=stopped,
                                backgroundFailures=unstarted.background_failures(request.state.scoped_project) if stopped.projectId else [],
                                passCopyIssues=issues, **warnings)
    project = routes._project(request)
    state = catalog_state(project)
    result = status(project, state=state)
    if getattr(request.state, "review_reader", None):
        result["afterUpgrade"] = None   # what an update left on the disk of the whole server is a matter of its managers
    actor = getattr(request.state, "team_actor", None)
    if not actor or actor["administrator"]:
        result["inspectionFallback"] = inspection_device.fallback()
    result["ledgerLoss"] = ledger_mark.read(store.v2_dir(project)).get("loss")
    model = result["activeModelId"]
    result["trainingHold"] = training_hold(project, state, model)
    criterion, result["passCriterionRevision"] = designation.reviewed_criterion(project, state, model)
    minimum = criterion["minimumDefects"]
    if type(minimum) is int and minimum > MAX_SAFE_INTEGER:
        criterion["minimumDefectsExact"] = str(minimum)
    result["passCriterion"] = release_answers.public(criterion)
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
    result["omittedInspectionCount"] = unstarted.omitted_count(project)
    result["waitingInspections"] = unstarted.waiting(project)
    result["backgroundFailures"] = unstarted.background_failures(project)
    from . import access
    if access.has_accounts(request):
        from .lifecycle import backup_timer_enabled
        result["backupScheduleRequired"] = not backup_timer_enabled()
        if result["backupScheduleRequired"]:
            from backend import backup_schedule
            result["backupScheduleOff"] = backup_schedule.recent(Path(project["project_dir"]).parent.parent).state in ("inactive", "missing")
    else:
        result["secondCheckWithoutAccounts"] = review_claims.checking(state)
    directory, unread = store.v2_dir(project), {}
    if (directory / decision_records.FILE).is_file():
        from . import carried
        carried.ensure(project)
        with decision_records.reading(directory) as db:
            unread = decision_records.record_recovery.unread(db, inspection.deleted_run_ids(state))
        result["returnedInheritedDecisions"] = carried.returned(project)
        result["pendingInheritedReturns"], result["withdrawnLinePasses"] = carried.waiting(project)
        result["upgradedLinePasses"] = carried.adopted(project)
        result["singlePersonLinePasses"] = carried.single_passes(project)
        result["legacyHistoryHeld"] = carried.legacy_held(project)
        result["unlinkedRejects"] = carried.unlinked_rejects(project)
        result["displacedRejects"] = carried.displaced_rejects(project)
        result["unmatchedPasses"] = decision_records.unmatched_passes(project, state)
        # A server path is for those who can go and take the copy out.
        responsible = access.role(state, getattr(request.state, "team_actor", None)) in ("admin", "manager")
        result["passCopyIssues"] = live_copies.issues(project, paths=responsible, summary=result)
        result["upgradedPassCopies"] = live_copies.upgraded(project)
        with decision_records.connection(directory) as db:
            db.execute("begin")
            if responsible and model:
                result["disputedMissCount"] = disputed_misses(db, model, state)
            result["dailyRejections"] = daily_rejections(db, time.time())[1]
            result["passesChanged"] = notice_follow.changes(db)
            if decision_records.correction_warnings(db):
                result["correctionWarning"] = decision_records.CORRECTION_WARNING
            if release_gate.line() and (window := line_commissioning.current(db)):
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
            if held := decision_records.held_notices(db):
                result["heldNotices"] = dict(count=held, reason=decision_records.NOTICE_UNREADABLE,
                                             message=decision_records.NOTICES_HELD)
            result["unreadNotices"] = unread_notices.listed(db)
            targets = {}
            result["restoredPasses"] = restored_passes.listed(db, targets)
            if alert_retries.webhook_enabled(db):
                result["retryingAlerts"] = alert_retries.pending(db, mail=False)
            elif decision_records.held_after_restore(db):
                result["receiverReentry"] = dict(message=RECEIVER_REENTRY, heldCount=decision_records.queue_state(db)[0])
            else:
                result["heldAlerts"] = alert_retries.held(db)
                result["webhookBlocked"] = bool(result["failedAlerts"] or result["heldAlerts"])
        restored_passes.link_photos(project, state.get("archivedInspections", {}), targets)
    if unread or unstarted.unreadable_inspections(project):
        result["stopped"] = unstarted.notice(project, unstarted.INSPECTIONS, getattr(request.state, "team_actor", None), unread)
    return result


@router.get("/operations-status/pass-copies", openapi_extra=policy("read"))
def list_pass_copies(project_id: str, request: Request, offset: Annotated[int, Query(ge=0, le=2**31)] = 0) -> PassCopyIssues | None:
    """The next page of the operation status's ``passCopyIssues``."""
    from . import access, live_copies

    if stopped := getattr(request.state, "project_stopped", None):
        return _copies_of_stopped(request.state.scoped_project, offset=offset) if stopped.projectId else None
    project = routes._project(request)
    role = access.role(store.metadata(project)[0], getattr(request.state, "team_actor", None))
    return live_copies.issues(project, paths=role in ("admin", "manager"), offset=offset)


@router.post("/operations-status/pass-copies/acknowledge", openapi_extra=policy("direct", PassCopyAcknowledgement))
def acknowledge_pass_copies(project_id: str, request: Request, body: PassCopyAcknowledgement) -> PassCopyAcknowledged:
    """A manager or administrator records that the part behind a missing pass copy was dealt with, or that a copy
    the server cannot reach any more was taken out of the pass folder."""
    from . import access, live_copies

    project = routes._project(request)
    note = body.note.strip()
    if not note:
        raise ApiV2Error(422, "note_required", "확인한 내용을 입력하십시오.")
    items = list(dict.fromkeys((item.run, item.photoId, item.publication, item.finding) for item in body.items))
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        raise not_found("확인할 사본")
    with store.project_lock(project):
        state = store.read_state(project)
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", access.ACTION_DENIAL["manage"])
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            at, cleared = live_copies.acknowledge(db, items, note, inspection.actor(request), removed=body.removed)
        # The ledger committed first. A lost reply or failed project write repeats only the missing audit.
        if not any(row.get("event") == "pass_copy_acknowledged" and row.get("acknowledgedAt") == at
                   for row in state.get("accessHistory", [])):
            access.audit(state, request, "pass_copy_acknowledged", note=note, acknowledgedAt=at,
                         items=[dict(run=run, photoId=pid, **(dict(publication=copy) if copy else {}),
                                     **(dict(finding=finding) if finding else {})) for run, pid, copy, finding in items],
                         **(dict(removedCopies=cleared) if cleared else {}))
            store.write_state(project, state)
    return PassCopyAcknowledged(acknowledged=len(items), at=at)


@router.post("/operations-status/ledger-loss/acknowledge", openapi_extra=policy("direct", LedgerLoss))
def acknowledge_ledger_loss(project_id: str, request: Request, body: LedgerLoss) -> UpgradeNoticesAcknowledged:
    """Acknowledge only the incident the manager saw. Commit the audit before removing the warning."""
    from . import access

    project = routes._project(request)
    directory = store.v2_dir(project)
    with store.project_lock(project), ledger_mark.lock(directory):
        try:
            mark = ledger_mark.read(directory, require_open=True)
        except OSError as exc:
            from .errors import record_in_use
            raise record_in_use() from exc
        loss = mark.get("loss")
        if not loss or loss != body.model_dump(exclude_none=True):
            raise ApiV2Error(409, "ledger_loss_changed", "판정 기록 유실 알림이 바뀌었습니다. 운영 현황을 다시 확인하십시오.")
        with store.transaction(project) as state:
            if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
                raise ApiV2Error(403, "forbidden", access.ACTION_DENIAL["manage"])
            access.audit(state, request, "ledger_loss_acknowledged", **loss)
        del mark["loss"]
        ledger_mark.save(directory, mark)
    return UpgradeNoticesAcknowledged(acknowledged=1)


UPGRADE_NOTICES = ("exceptionWithdrawal", "missTargetReset", "minimumReset")


@router.post("/operations-status/upgrade-notices/acknowledge", openapi_extra=policy("direct"))
def acknowledge_upgrade_notices(project_id: str, request: Request,
                                body: unread_notices.ShownNotices | None = None) -> UpgradeNoticesAcknowledged:
    """A manager or administrator has read what an upgrade turned off or reset (releases withdrawn, a looser miss-rate
    target or a lower stored-evaluation minimum put back) and which notices could not be read (``unread_notices``). Until then the notices stay, whichever model is operating."""
    from . import access

    project = routes._project(request)
    with store.transaction(project) as state:
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", access.ACTION_DENIAL["manage"])
        seen = [key for key in UPGRADE_NOTICES if state.pop(key, None) is not None]
        directory = store.v2_dir(project)
        if (directory / decision_records.FILE).is_file():
            with decision_records.connection(directory) as db:
                db.execute("begin immediate")
                seen += ["unreadNotices"] if body and unread_notices.confirm(db, body) else []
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
        alert_retries.refuse_line_input(db, row[0])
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


BEHIND_MESSAGE = "폴더 감시의 판정이 밀렸습니다. 들어온 사진이 정한 시간 안에 판정되지 않고 있습니다."
LATE_MESSAGE = "폴더 감시에서 정한 시간보다 오래 기다린 사진이 있었습니다. 그 사진의 처리는 끝났습니다."


def behind_notices(project, current, now):
    """({(kind, id): (since, notice)}, the watches about which nothing new is said). One notice for as long as a watch is
    behind. It ends once the oldest photo waits for less than half of the limit: around the limit it neither begins nor ends."""
    found, between = {}, set()
    for row in current["watches"]:
        told = row.get("watchProgress")
        if not told:
            continue
        key = "watch_behind", row["id"]
        if told["behind"] or told["lateSince"]:
            found[key] = None, dict(
                type="watch_behind", time=timestamp(now), project=project["id"], inputType="watch", inputId=row["id"],
                modelId=row["modelId"], oldestWaitingAt=told["oldestWaitingAt"] if told["behind"] else told["lateSince"],
                waiting=told["unsecured"] + told["unjudged"], lost=told["lost"], limitSeconds=told["behindLimitSeconds"],
                message=BEHIND_MESSAGE if told["behind"] else LATE_MESSAGE)
        elif (row["state"] == "running" and told["oldestWaitingAt"]
              and now - datetime.fromisoformat(told["oldestWaitingAt"]).timestamp() >= told["behindLimitSeconds"] / 2):
            between.add(key)
    return found, between


STORAGE_MESSAGES = {
    "designation_removed": designation.UPGRADE_REMOVAL,
    "model_files_changed": model_binding.NOTICE,
    "backup_failed": "예약 백업이 실패했습니다. 백업 로그를 확인하십시오.",
    "backup_overdue": "예정된 시간 안에 백업이 완료되지 않았습니다.",
    "low_disk_space": "데이터 디스크의 여유 공간이 부족합니다.",
    "backups_unreadable": "가장 최근 백업을 끝까지 읽을 수 없습니다. 읽을 수 있는 백업을 확인할 때까지 이전 백업을 지우지 않습니다.",
}
COPIES_WAIT = {
    "full": "출력 폴더가 있는 디스크의 여유 공간이 부족합니다.",
    "unavailable": inspection.COPY_UNAVAILABLE,
}


def _storage_notices(current):
    """{(kind, id): (type, message)} of what is wrong with the storage. Each output folder is told of on its own."""
    found = {("storage", issue): (issue, STORAGE_MESSAGES[issue])
             for issue in current["storageIssues"] if issue in STORAGE_MESSAGES}
    if current.get("afterUpgrade") and "low_disk_space" in current["storageIssues"]:
        key = "low_disk_space"
        found["storage", key] = key, STORAGE_MESSAGES[key] + " " + current["afterUpgrade"]
    for row in current.get("copyQuestions", ()):
        found["copies_confirm", row["name"]] = "copies_confirm", (
            f"출력 폴더 ‘{row['name']}’의 사본 정리가 확인을 기다립니다. 지울 사본 {row['count']:,}장 · "
            f"폴더에 있는 사본 {row['total']:,}장. 관리 → 저장 공간의 검사 사본 정리에서 답하십시오.")
    for source in current.get("watches", ()):
        if row := source.get("copiesWaiting"):
            message = f"출력 폴더 ‘{row['name']}’에 검사 사본을 쓰지 못했습니다. {COPIES_WAIT[row['cause']]}"
            # Only a known copy failure belongs here, never an unrelated stop or a raw system error.
            if row["cause"] == "unavailable" and source.get("stopReason") in (
                    inspection.copy_failure(row["name"], cause) for cause in inspection.COPY_FAILURES):
                message = source["stopReason"]
            found["copies_not_written", source["id"]] = "copies_not_written", (
                f"{message} 기다리는 사본 {row['count']:,}장.")
    return found


def storage_issues(root, now, *, questions=None):
    from backend import backup_schedule
    from .lifecycle import backup_finished_at, capacity

    issues = []
    _, free, minimum = capacity(root)
    if free < minimum:
        issues.append("low_disk_space")
    if questions is None:
        questions = copy_records.open_questions(root)
    if questions:
        issues.append("copies_confirm")
    if backup_schedule.unread_backups(root):
        issues.append("backups_unreadable")

    max_age = backup_schedule.alert_age(root) or 0
    failed_at, _ = backup_schedule.failure(root)
    schedule = backup_schedule.recent(root) if backup_schedule.team_data(root) else backup_schedule.Schedule("unknown")
    cut = backup_schedule.cut_short(root, schedule)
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


def _stopped(db):
    """The conditions the receiver was told of."""
    return {(kind, identifier): last for kind, identifier, last in
            db.execute("select kind,id,last_photo from mes.input_stopped")}


# A day of nothing but rejects: from how many photos, and from which share of them (percent). The first line of the
# overview, its two messages a day and the change watch all read ``daily_rejections``.
REJECT_DAY_PHOTOS, REJECT_DAY_PERCENT = 20, 90


def disputed_misses(db, model, state):
    from . import opinions
    found = 0
    for body, in db.execute("""select d.body from mes.trend_facts f join mes.decisions d on d.id=f.id
                               where f.model=? and f.miss=1 and f.trial=0""", (model,)):
        item = decision_records.record_recovery.readable(body)
        try:
            found += item is not None and opinions.reading(item, state).to_settle
        except decision_records.ODD:
            continue   # its row says that the record cannot be read
    return found


def daily_rejections(db, now):
    """Use the same production days and all-model totals as operation trends."""
    from datetime import timedelta
    from .operation_trends import server_zone, utc_bound, FILL_REVISION
    zone = server_zone()
    day = datetime.fromtimestamp(now, zone).date()
    ready = db.execute("select done from mes.trend_ready where id=?", (FILL_REVISION,)).fetchone()
    if ready and not ready[0]:
        return day, None
    total, failed = db.execute(
        "select sum(total), sum(fail) from mes.trend_totals where q>=? and q<?",
        (utc_bound(day, zone), utc_bound(day + timedelta(days=1), zone))).fetchone()
    if total and total >= REJECT_DAY_PHOTOS and failed * 100 >= total * REJECT_DAY_PERCENT:
        return day, f"오늘 검사한 {total:,}장 중 {failed:,}장이 불합격입니다. 촬영 조건과 모델을 확인하십시오."
    return day, None


def _queue_rejections(db, project_id, now):
    day, message = daily_rejections(db, now)
    if not message:
        return
    # An intervening correction or a restart must not cause another delivery on the same day.
    body = dict(type="daily_rejections", project=project_id, time=timestamp(now), message=message)
    for channel, table in (("mail", "mail_route"), ("hook", "hook")):
        key = (day.isoformat(), channel)
        if (db.execute("select 1 from mes.reject_alerts where day=? and channel=?", key).fetchone()
                or not db.execute(f"select 1 from mes.{table}").fetchone()):
            continue
        if not db.in_transaction:
            db.execute("begin immediate")
        if db.execute("insert or ignore into mes.reject_alerts values(?,?)", key).rowcount:
            if channel == "mail":
                alert_mail.enqueue(db, body)
            else:
                db.execute("insert into mes.outbox(body) values(?)", (json.dumps(body, ensure_ascii=False),))


def of_the_installation(projects):
    """``(what queue_alerts tells every project of the server itself, the states of all jobs by project)``: the storage, the
    device, the certificate and the day, without the time at which it was asked. The same as before: it makes no project
    due. ``(None, {})``: it cannot be said now, and every project is asked."""
    from . import at_rest
    from .operation_trends import server_zone

    now = time.time()
    try:
        jobs = at_rest.jobs()
        issues, kept, questions = _installation_storage({}, Path(projects).parent, now)
        return (tuple(issues), repr(kept), repr(questions), repr(inspection_device.fallback()),
                tuple((key, step) for key, (step, _) in server_certificate.alerts("", now).items()),
                datetime.fromtimestamp(now, server_zone()).date()), jobs
    except Exception:
        logging.getLogger(__name__).warning("The state of the installation cannot be read: every project is asked", exc_info=True)
        return None, {}


def queue_alerts(project, *, now=None):
    """Returns whether time alone can change what is told here: the project has an input that is waited for, or something
    that could not be read."""
    now = time.time() if now is None else now
    directory = store.v2_dir(project)
    # A configured destination already has a delivery ledger. The status screen
    # can still show operational problems before a receiver has been configured.
    if not (directory / decision_records.FILE).is_file():
        return False
    unavailable = set()
    # ``ended``: a watch that stopped with a wait nobody was told of keeps its project from resting until it is told.
    current = status(project, now=now, unavailable=unavailable, ended=True)
    waits = bool(unavailable or current["watches"] or current.get("lineKeys", True) or unstarted.omitted_count(project))
    # An unreadable watch says nothing about the end of its pending copies either.
    unavailable.update({(kind, run) for watched, run in unavailable if watched == "watch"
                        for kind in ("copies_not_written", "watch_behind")})
    active = {(kind, row["id"]): (row.get("standing") or row["lastPhotoAt"], notice(project, kind, row, now))
              for kind, row in stopped_inputs(current)}
    behind, between = behind_notices(project, current, now)
    active.update(behind)
    unavailable |= between
    active.update({key: (None, dict(type=kind, project=project["id"], time=timestamp(now), message=message))
                   for key, (kind, message) in _storage_notices(current).items()})
    if fallback := inspection_device.fallback():
        active["inspection", "cpu"] = (fallback["since"], dict(
            type="inspection_on_cpu", project=project["id"], time=fallback["since"], message=fallback["message"]))
    active.update(server_certificate.alerts(project["id"], now))
    _queue(project, directory, now, current, active, unavailable)
    for row in current["watches"]:   # told, or nobody to tell
        if (row.get("watchProgress") or {}).get("lateSince"):
            root = inspection.home(project) / row["id"]
            with unstarted.logged(root, "The longest wait stays for the next check"), inspection.connection(root) as db:
                watch_progress.reported(db, root, row["watchProgress"]["lateSeconds"] + 1)
    return waits


def _queue(project, directory, now, current, active, unavailable):
    with decision_records.connection(directory) as db:
        _queue_rejections(db, project["id"], now)
        listens = alert_retries.webhook_enabled(db) or decision_records.held_after_restore(db)
        if not alert_mail.changed(db, active, unavailable) and not (listens and _stopped(db) != {
                key: last for key, (last, _) in active.items()}):
            return   # connection commits any daily alert and its delivery marker together
        if not db.in_transaction:
            db.execute("begin immediate")
        alert_mail.queue(db, active, {**{(kind, row["id"]): row.get("displayName") for kind, row in stopped_inputs(current)},
                                     **{("watch_behind", row["id"]): row.get("displayName") for row in current["watches"]}}, unavailable)
        if not listens:
            return
        prior = _stopped(db)
        for key in prior.keys() - active.keys() - unavailable:
            db.execute("delete from mes.input_stopped where kind=? and id=?", key)
        for key, (last_photo, body) in active.items():
            if key in prior and prior[key] == last_photo:
                continue
            db.execute("insert or replace into mes.input_stopped values(?,?,?)", (*key, last_photo))
            db.execute("insert into mes.outbox(body) values(?)", (json.dumps(body, ensure_ascii=False),))
