"""OpenAPI output contracts shared by inspection list and decision handlers."""
from typing import Literal

from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field

from . import unstarted
from .decision_reasons import DecisionReason
from .folder_facts import InspectionInput
from .progress_estimate import InspectionPace
from .watch import DuplicateFrames, ReplacedPhotos
from .watch_progress import WatchProgress
from .watch_timing import WatchTimings


class PatchCandidate(BaseModel):
    x: int
    y: int
    width: int
    height: int
    area: int
    peakScore: float
    geometryScoreHash: str | None = None


class RegionReview(BaseModel):
    evidenceHash: str
    decision: Literal["confirm", "dismiss"] | None
    sourceRun: str | None
    sourcePhotoId: int | None = None
    reviewer: str | None = None
    reviewedAt: str | None = None
    # 이 사진에서 이 영역을 불량으로 확인한 사람이 아직 해제하지 않았는지. decision은 마지막 답이라 다른 사람이
    # 해제한 뒤에는 이 값과 다를 수 있다. ownDefect는 요청한 사람이 그 사람인지다.
    defectStands: bool = False
    ownDefect: bool = False


class LastSettlement(BaseModel):
    """The last settlement of a manager that nobody took back."""
    decision: str
    reason: str | None
    by: str | None
    at: str | None
    # Somebody gave another opinion than the settled one, or disputed again, after it.
    disputedSince: bool
    # Of an inspected photo: the person asking settled it, and nobody has said anything since. They can take it back.
    canUndo: bool = False


class SettlementState(BaseModel):
    """People disagree on this item, or did when a manager settled it (``opinions.Reading``). A settlement takes
    nobody's opinion away: ``canSettle`` stays true after it while both opinions stand, and ``toSettle`` says whether
    a manager is asked now (never again for what ``last`` answered)."""
    canSettle: bool
    toSettle: bool
    rejects: int = 0   # how many people's opinion on the item is a reject now
    last: LastSettlement | None = None


class PreviousDecision(BaseModel):
    """The earlier human verdict a photo needing review could not inherit (decision is null for region checks)."""
    sourceRun: str
    sourcePhotoId: int | None = None
    sourceSorting: bool | None = None
    decision: str | None


class PartStatement(BaseModel):
    by: str | None = None
    at: str | None = None
    note: str


class AppliedInspectionRegion(BaseModel):
    revision: int
    digest: str
    masked: bool
    whole: bool


class HandledRecord(BaseModel):
    """How a person closed a record without a picture. It is not a verdict and enters no rate."""
    note: str
    by: str
    at: str


class RejectElsewhere(BaseModel):
    """The photo of the same picture whose reject, or whose difference of opinion, keeps this one from being a pass."""
    run: str | None = None
    runDisplayName: str | None = None
    photoId: int | None = None
    lineDecisionId: str | None = None
    photoName: str | None = None
    disputed: bool = False   # people differ there; no reject stands alone


ReturnedFor = Literal["source_decision_changed", "conflicting_decisions", "source_decision_waiting", "carried_pass_ended",
                      "decision_undone", "legacy_history", "record_behind", "settlement_open",
                      "region_defect", "deleted_inspection_reject", "record_unmatched", "opinions_differ"]


class InspectionPhoto(BaseModel):
    appliedNormalLabel: str | None = None
    """Normal label in the policy that admitted this photo. It can change within a watch."""
    appliedRegion: AppliedInspectionRegion | None = None
    modelInputUrl: str | None = None
    model_config = ConfigDict(extra="allow")
    id: int
    name: str
    verdict: str | None
    decision: str | None
    defectScore: float | None = None
    decisionRevision: int
    returnedForDisagreement: bool = False
    # Why an inherited decision was taken back: its original changed, or people decided the photo differently.
    returnedFor: ReturnedFor | None = None
    secondCheck: Literal["pending", "agreed", "disagreed", "unmatched"] | None = None
    # Whether the first person's name and opinion were displayed to the account until its second opinion was stored:
    # hidden (not displayed), readable (displayed, or not known), unknown (not recorded).
    secondOpinionBasis: Literal["hidden", "readable", "unknown"] | None = None
    # The asking person's own agreement, as the second person, is one the decision rests on. Nobody else is told whose it is.
    secondOpinionOwn: bool = False
    # A manager settled the photo as a pass, and it waits for one more person's good, which the person asking may give. Or
    # the record of a person's pass cannot be matched (``record_unmatched``), and anybody who may decide photos decides anew.
    settledPassAsks: bool = False
    # A person passed the photo, and a reject of the same picture that the person asking gave holds it (``carried.held_passes``):
    # their own verdict ends it, and nobody else's does.
    rejectIsOwn: bool = False
    # Where the word stands that holds this photo (``held_now.name_words``). Absent: nothing elsewhere holds it, its inspection was
    # deleted, or the asking person has still to give an independent second opinion on one of the two photos.
    rejectElsewhere: RejectElsewhere | None = None
    # 답한 뒤의 변화로 합격이 재검이 된 까닭 (pass_stops). reasonCode와 같은 사유다.
    handoutStop: DecisionReason | None = None
    # 지금은 재검인 합격이 판정 당시에 받은 판정(OK). verdict와 decision은 지금의 판정(REVIEW)이다.
    recordedVerdict: str | None = None
    # What an undo by the person asking would record: ``undo`` takes back their own decision;
    # ``disagreement`` is recorded for someone else's decision (it is not taken back, and the photo waits
    # for a person). None when no decision a person can act on stands.
    undoRecords: Literal["undo", "disagreement"] | None = None
    # What a pass by the person asking would record on a photo that waits again: ``disagreement`` where somebody else's word
    # against passing stands (``verdicts.decide_action``). Absent: their verdict decides the photo.
    passRecords: Literal["disagreement"] | None = None
    # The person asking made the difference this photo waits for (``opinions_differ``). Nobody else is told whose it is.
    differenceOwn: bool = False
    # Who agreed with the pass that stands, for managers and administrators only.
    secondReviewer: str | None = None
    # The file of this pass lies in this folder of the per-verdict copies and not in the pass folder. The server does not
    # move it back; a person who confirms the pass again does (``live_copies.ELSEWHERE``). Absent: nothing to do.
    copyFolder: str | None = None
    # The decision is stored, but a copy could not be withdrawn before the commit.
    passCopyWarning: str | None = None
    correctionWarning: str | None = None
    # Nobody can read an action in the history of this photo: only a reject is stored on it, and that one stays. A pass, an
    # undo, a settlement, an answer to a region and an agreement with a pass are refused (``record_unmatched``).
    rejectOnly: bool = False
    # Somebody rejected this photo before, or people disagreed on it or a manager settled that, also when it was taken
    # back since. Never who nor how many. Whoever would pass it is asked once more.
    rejectedBefore: bool = False
    # What the person asking said about this photo themselves, while it waits for a person. Never anybody else's word.
    ownEarlierVerdict: Literal["OK", "NG"] | None = None
    # A decision on a photo the model itself sent to a person was taken back: it is the model's re-check again, with the
    # model's reason. Absent for every other re-check, also for one whose first opinion this reader is not told.
    undoneToRecheck: bool | None = None
    # A disagreement the photo waits on (``verdicts`` rule 2): the decision that keeps its weight and the
    # other person's opinion (None when that was an undo or a second person's check). A manager settles it.
    disputedDecision: str | None = None
    disputedOpinion: str | None = None
    # 이견과 담당자의 마지막 정리. 담당자와 관리자의 요청에만 있다 (이견도 정리도 없으면 null).
    settlement: SettlementState | None = None
    reviewer: str | None
    reviewedAt: str | None
    evidenceHash: str | None
    decisionSourceRun: str | None
    decisionSourcePhotoId: int | None = None
    needsReview: bool
    previousDecision: PreviousDecision | None = None
    regionDecisions: list[RegionReview]
    enhancement: dict | None = None
    candidates: list[PatchCandidate] | None = None
    heatmapUrl: str | None = None
    heatmapLabel: str | None = None
    explanationUrl: str | None = None
    previewUrl: str
    overlayPreviewUrl: str
    thumbnailUrl: str
    prediction: str | None = None
    confidence: float | None = None
    reason: str | None = None
    reasonCode: str | None = None
    reasonMessage: str | None = None
    rejectSample: dict | None = None
    passHoldReason: Literal["trained_from_nothing", "model_without_pass_cutoff", "more_than_two_labels",
                            "no_training_pass_cutoff"] | None = None
    """The model called this photo good and has no pass cutoff: why."""
    processingError: str | None = None
    closureReason: str | None = None
    # A pass given without the photo: who stated that the part itself was checked, and how.
    partCheck: PartStatement | None = None
    # The decision that stands was given on a card of the assistant. Absent: nothing is known of the way.
    viaAssistant: bool | None = None
    # A record without a picture that a person closed: what happened to the part. Never a verdict.
    handled: HandledRecord | None = None
    boxes: list[dict] | None = None
    regions: list[dict] | None = None
    readings: list[dict] | None = None


class InspectionPage(BaseModel):
    items: list[InspectionPhoto]
    nextCursor: int | None
    # 두 사람 확인 대기는 앞선 사진이 빠질 수 있어 매 쪽, 판정별 목록은 첫 쪽에만 제공한다.
    total: int | None = None
    pendingBefore: int | None = None


class UnjudgedPhoto(BaseModel):
    id: int
    name: str


class UnjudgedPhotos(BaseModel):
    items: list[UnjudgedPhoto]
    nextCursor: int | None
    total: int | None = None   # the first page only


class InspectionModelSwitch(BaseModel):
    at: str
    previousModelId: str
    modelId: str
    lastPhotoNumber: int | None = None
    """The last photo admitted under the previous rules. Zero means before the first photo."""
    regionChanged: bool = False
    normalChanged: bool = False
    previousNormalLabel: str | None = None
    normalLabel: str | None = None


class InspectionSecondChecks(BaseModel):
    """Current sample only. A superseded review still appears in the audit history."""
    pending: int
    agreed: int
    disagreed: int
    unmatched: int


class DisplacedPhoto(BaseModel):
    photoId: int
    name: str | None = None
    at: str


class UncheckedRejects(BaseModel):
    count: int
    first: int


class InspectionStatus(BaseModel):
    uncheckedRejects: UncheckedRejects | None = None
    appliedRegion: AppliedInspectionRegion | None = None
    model_config = ConfigDict(extra="allow")
    id: str
    modelId: str
    displayName: str | None = None
    modelDisplayName: str | None = None
    # 비운영 검사: started with a model that was not the operating model; never field evidence.
    trial: bool = False
    mode: Literal["sorting", "inspection"]
    state: Literal["accepted", "running", "paused", "stopping", "aborted", "completed", "failed", "needs_review"]
    total: int
    processed: int
    counts: dict[str, int]
    # Sorting only. This subset of counts['NG'] is a failed photo closed with a reason, not a category.
    closedFailureCount: int | None = None
    automaticPassHeld: bool | None = None
    heldGoodReviewCount: int | None = None
    heldRejectReviewCount: int | None = None
    needsReviewCount: int
    # Subset of needsReviewCount that no person can decide: the stored record cannot be read and the picture cannot be shown.
    # They do not keep the results from being copied; the copy names them in ``notCopied``. Absent when there is none.
    undecidableReviewCount: int | None = None
    # Subset of needsReviewCount whose prediction could not represent the entire source.
    invalidatedReviewCount: int = 0
    # Readable photos whose model used an unsupported training or evaluation image.
    modelInputReviewCount: int = 0
    # Photos that wait for a person: no decision yet, or a pass whose second person has not agreed yet.
    reviewCount: int
    # The second part of reviewCount alone. Absent when there is none, and for a reader who must not know it.
    unconfirmedPassCount: int | None = None
    # The part of reviewCount that a person passed and that waits for the author of a reject of the same picture, where that
    # is not the person asking. Absent when there is none.
    othersRejectCount: int | None = None
    # On the page of one inspection: photos decided within one second of being on screen, the second check included
    # (``review_pace.quick``). A reader who must not know who passed a waiting photo gets the number without those.
    quickDecisionCount: int | None = None
    # Changes on every photo decision or undo, including confirmation of the machine verdict, and when a record
    # without a picture is closed as handled (which is no decision).
    decisionVersion: int = 0
    # Records without a picture that a person closed: ``verdict=HANDLED&current=true`` lists them. They stay in
    # ``counts.REVIEW``, ``processed`` and ``total`` and are not in ``reviewCount``.
    handledCount: int = 0
    # Status reads include the size of this run's second-opinion history, independent of photo updates.
    secondCheckVersion: int | None = None
    secondChecks: InspectionSecondChecks | None = None
    # Only present on a team member's status read when they may decide photos.
    reviewClaims: dict[str, Literal["mine", "other"]] | None = None
    policyRevision: str
    createdAt: str | None
    folder: str | None
    # The registration this run was started with, if it still has a copy folder. Null when the server cannot tell.
    ownOutput: str | None = None
    ownOutputMark: str | None = None
    uploadedCount: int | None
    classes: list[str]
    policy: dict | None = None
    watch: dict | None = None
    modelSwitches: list[InspectionModelSwitch] | None = None
    stopNumber: int | None = None
    stopReason: str | None = None
    queueLength: int | None = None
    # How far behind a watch is. Absent for an inspection that watches no folder.
    watchProgress: WatchProgress | None = None
    # Files without a current completion marker are not yet in the inspection queue.
    waitingForMarker: int | None = None
    watchTimings: WatchTimings | None = None
    passCopyWarning: str | None = None
    correctionWarning: str | None = None
    duplicateFrames: DuplicateFrames | None = None
    # Counted in total, processed and REVIEW too, but never inspected.
    replacedPhotos: ReplacedPhotos | None = None
    # It cannot store its results for now and goes on by itself (``unstarted.wait``).
    waitsForFile: unstarted.InspectionWaits | None = None
    # Photos a person rejected here whose number has another picture now (``carried.displace``). On the page of one inspection:
    # how many there are, and the newest of them (``carried.SHOWN``).
    displacedRejectCount: int | None = None
    displacedRejects: list[DisplacedPhoto] | None = None
    # Active runs: photos per minute and the time for the photos still waiting (progress_estimate.py)
    pace: InspectionPace | None = None
    archivedAt: str | None = None
    pendingFieldReview: bool = False
    deletedAt: str | None = None
    cleanupPending: bool = False


class InspectionReceipt(Receipt):
    id: str
    modelId: str
    displayName: str | None = None
    modelDisplayName: str | None = None
    mode: Literal["sorting", "inspection"]
    trial: bool = False


class InspectionFolders(BaseModel):
    inputMarks: dict[str, str]
    outputMarks: dict[str, str]
    input: list[str]
    inputs: list[InspectionInput] = Field(default_factory=list)
    output: list[str]
    outputNames: dict[str, str] = Field(default_factory=dict)
    outputHolds: dict[str, Literal["no_answer", "unconfirmed", "missing", "other"]] = Field(
        default_factory=dict, description="Output folders into which nothing new is put now, and why. Left out while every "
                                          "one takes copies.")


class NotCopied(BaseModel):
    id: int
    name: str
    message: str


class InspectionCopy(Receipt):
    folder: str
    # 판정별 복사 폴더 안에 만든 하위 폴더 (프로젝트·검사 시각·검사 이름·복사 시각)
    snapshot: str
    # 하위 폴더마다(합격·불합격·재검 또는 종류) 복사한 사진 수
    copied: dict[str, int] = {}
    # 판정한 뒤 검사 영역이 바뀌었거나 가린 곳이 있어 합격 대신 재검 폴더에 넣은 사진 수
    regionHeld: int = 0
    # 복원한 뒤 사람이 다시 판정하지 않아 합격이나 종류 대신 재검 폴더에 넣은 사진 수 (restored_passes)
    restoredHeld: int = 0
    # 복사하지 않은 사진과 까닭: 파일 없음, 판정 뒤 바뀜, 판정한 사진인지 확인할 수 없음, 기록을 읽을 수 없음
    notCopied: list[NotCopied] = []


class InspectionList(BaseModel):
    unreadable: list[str] = []
    items: list[InspectionStatus]
