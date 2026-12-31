"""Public JSON shapes for the project, photo and model routes."""
from typing import Literal

from .one_press import Receipt
from pydantic import BaseModel, ConfigDict

from backend.engine.oriented_geometry import RotatedBox
from .access import EffectiveAccess
from .designation import InspectionRefusal, PassCriterion, ValidationFacts
from .evaluation_orientation import EvaluationOrientation, EvaluationRequired
from .model_binding import CurrentEvaluation, EvaluationFilesNotice
from .unstarted import StoppedProject
from .evaluation_jobs import EvaluationPending  # noqa: F401  (output.EvaluationPending)
from .inspection_contract import PatchCandidate, ReturnedFor
from .enhancement_options import ResolvedEnhancementRecipe
from .model_kind import ModelKind
from .model_use import EvaluationSample, ModelUse
from .model_timing import ModelTiming
from .progress_estimate import TimeEstimate
from .release_answers import NotShown
from .splits import HeldOutOutlook
from .synthesis_options import Synthesis
from .duplicate_labels import DuplicateConflicts
from .training_cost import LargePhotoEstimate
from .training_settings import Advanced

ProjectTask = Literal["classification", "detection", "segmentation", "anomaly", "text_reading", "image_enhancement"]
WorkflowJobKind = Literal["training", "import", "search", "prelabel", "comparison", "reevaluation", "sheet"]
WorkflowJobState = Literal["queued", "running", "stopping", "done", "failed", "stopped"]


class Extensible(BaseModel):
    """Stored and engine-specific fields may accompany the declared fields."""
    model_config = ConfigDict(extra="allow")


FailureCode = Literal["gpu_unavailable", "out_of_memory", "disk_full", "worker_stopped", "server_restarted",
                      "pretrained_missing", "data_changed", "setup_missing", "synthesis_empty", "synthesis_no_donor",
                      "nothing_learned", "training_package_missing", "unknown"]
RunKind = Literal["quick", "advanced", "automatic", "search", "unrecorded"]


class TrainingFailure(BaseModel):
    code: FailureCode
    detail: str | None = None


class TrainingRun(BaseModel):
    id: str
    kind: RunKind
    state: WorkflowJobState | None
    createdAt: str | None
    finishedAt: str | None
    durationSeconds: float | None
    createdBy: str | None
    modelId: str | None = None
    deletedModelId: str | None = None
    """Reference for the saved evaluation only. A deleted model cannot be selected."""
    failure: TrainingFailure | None = None
    candidates: int | None = None
    failedCandidates: int | None = None
    speed: str | None = None
    """Chosen strength (fast, normal, precise), equal to the one in the list of models. None: not chosen or not recorded."""


class LastTraining(TrainingRun):
    requestedSettings: Advanced | None = None
    """Original input on the last interrupted advanced run, only for users allowed to train."""


class TrainingHistory(BaseModel):
    items: list[TrainingRun]


class ProjectJob(BaseModel):
    id: str
    kind: Literal["training"]
    createdBy: str | None
    state: WorkflowJobState | None
    searchId: str | None
    validationOnly: bool


class InputChanges(BaseModel):
    modelId: str
    manifestDigest: str
    running: bool
    active: bool
    added: list[str]
    removed: list[str]
    edited: list[str]
    splitOnlyCount: int | None = None
    count: int


class ProjectResponse(Extensible):
    idempotentReplay: bool | None = None
    inspectionRefusal: InspectionRefusal | None = None
    unlinkedInspections: int | None = None
    blockedModelIds: list[str] | None = None
    classificationMode: Literal["sorting", "inspection"] | None = None
    lastTraining: LastTraining | None = None
    passesBeforeTightening: list[str] | None = None
    supportsEvaluationPolling: bool = True
    sample: bool = False
    inputChanges: list[InputChanges] | None = None
    access: EffectiveAccess
    id: str
    name: str
    task: ProjectTask
    directionEnabled: bool | None
    variant: str | None
    createdBy: str | None
    createdAt: str | None
    resume: Literal["results", "train", "photos"]
    photoCount: int
    labels: list[str]
    latestJob: ProjectJob | None
    latestSearchId: str | None
    latestPrelabelJobId: str | None
    activeModelId: str | None
    modelFilesChangedAt: str | None = None
    latestModelId: str | None
    coverUrl: str | None
    normalLabel: str | None = None
    normalLabelCleared: bool | None = None
    normalLabelRequired: bool | None = None
    legacyNormalLabels: list[str] | None = None
    reviewThreshold: float | None = None
    # What a reset of ``reviewThreshold`` leaves in force. Only the single project carries it.
    defaultReviewThreshold: float | None = None
    missRateTarget: float | None = None
    targetReviewShare: float | None = None
    validationPolicy: dict | None = None
    automaticPassState: Literal["unknown", "held"] | None = None
    modelCount: int | None = None
    # In the list: when all of this was read, if that is not now, because the files of the project are busy (``shared_cards``).
    readAt: str | None = None


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    stoppedProjects: list[StoppedProject] = []


class ProjectDeleted(BaseModel):
    deleted: str
    name: str
    removed: dict[str, int | list[str] | str | None]
    recoverable: bool
    complete: bool
    kept: list[str]


class PhotoBox(Extensible):
    id: str
    cls: str
    x: float
    y: float
    w: float
    h: float
    rotated: RotatedBox | None = None


class RestorationSource(BaseModel):
    folder: str
    name: str


class DuplicateOriginal(BaseModel):
    name: str
    label: str | None
    stamp: str
    protected: bool


class PhotoResponse(Extensible):
    inputIssue: Literal["unsupported_depth", "multiple_frames"] | None = None
    id: str
    name: str
    thumbnailUrl: str
    label: str | None
    split: str | None
    canDelete: bool | None = None
    duplicateOf: str | None = None
    duplicateOriginal: DuplicateOriginal | None = None
    groupKey: str | None = None
    width: int | None = None
    height: int | None = None
    revision: int | None = None
    photoVersion: str | None = None
    reviewed: bool | None = None
    reviewedBy: str | None = None
    originalUrl: str | None = None
    boxes: list[PhotoBox] | None = None
    maskUrl: str | None = None
    maskClasses: list[str] | None = None
    defectPixels: dict[str, int] | None = None
    labelSource: str | None = None
    pendingLabel: str | None = None
    pendingTrial: bool | None = None
    pendingSorting: bool | None = None
    importedImageLabels: list[str] | None = None
    restorationSource: RestorationSource | None = None


class PhotoCounts(Extensible):
    total: int
    reviewedBoxesPerClass: dict[str, int] | None = None
    labels: dict[str, int] | None = None
    roleCounts: dict[str, int] | None = None
    train: int | None = None
    val: int | None = None
    test: int | None = None
    unlabeled: int | None = None
    reviewed: int | None = None
    ready: bool | None = None
    code: str | None = None
    reason: str | None = None


class PhotoPageResponse(Extensible):
    items: list[PhotoResponse]
    counts: PhotoCounts
    nextCursor: str | None
    duplicateCount: int


class InputIssueSample(BaseModel):
    id: str
    name: str
    reason: Literal["unsupported_depth", "multiple_frames"]


class InputIssues(BaseModel):
    total: int
    samples: list[InputIssueSample]
    excludableCount: int
    excludableIds: list[str]
    revisions: dict[str, int] | None = None


class PhotoCountResponse(BaseModel):
    counts: PhotoCounts
    duplicateCount: int
    inputIssues: InputIssues | None = None


class PhotoChanged(BaseModel):
    inputChanges: list[InputChanges] | None = None
    photo: PhotoResponse
    counts: PhotoCounts


class MaskPhotoResponse(BaseModel):
    originalUrl: str
    maskUrl: str
    labelMeUrl: str
    maskClasses: list[str]
    defectPixels: dict[str, int] | None = None
    width: int
    height: int
    revision: int
    reviewed: bool


class MaskChanged(BaseModel):
    inputChanges: list[InputChanges] | None = None
    photo: MaskPhotoResponse
    counts: PhotoCounts


class LabelMeDocument(BaseModel):
    version: str
    flags: dict
    shapes: list[dict]
    imagePath: str
    imageData: str | None
    imageHeight: int
    imageWidth: int


class PhotosMoved(BaseModel):
    inputChanges: list[InputChanges] | None = None
    items: list[PhotoResponse]
    counts: PhotoCounts


class LabelsChanged(Extensible):
    labels: list[str]
    counts: PhotoCounts
    normalLabel: str | None = None
    reviewThreshold: float | None = None


class PhotosDeleted(LabelsChanged):
    inputChanges: list[InputChanges] | None = None
    deleted: list[str]


class NamedPhoto(BaseModel):
    id: str
    name: str


class JobResponse(Extensible):
    splitCounts: dict[str, int] | None = None
    validationOnly: bool | None = None
    failure: TrainingFailure | None = None
    result: dict | None = None
    inputReference: str | None = None
    progress: dict | None = None
    code: str | None = None
    photoIds: list[str] | None = None
    failedPhotos: list[NamedPhoto] | None = None
    inputChanges: list[InputChanges] | None = None
    manifestDigest: str | None = None
    id: str
    kind: WorkflowJobKind
    state: WorkflowJobState
    modelKind: ModelKind | None = None
    stage: str
    projectId: str | None = None
    modelId: str | None = None
    waitReason: str | None = None
    # A training that waits: the trainings of all projects before it, and their measured time left (waiting_trainings.py)
    trainingsAhead: int | None = None
    trainingsAheadSeconds: float | None = None
    createdBy: str | None = None
    createdAt: str | None = None
    startedAt: str | None = None
    finishedAt: str | None = None
    elapsedSeconds: float | None = None
    # Training and searches: elapsed and remaining time measured on the server (progress_estimate.py)
    timeEstimate: TimeEstimate | None = None
    engineStage: str | None = None
    epoch: int | None = None
    epochs: int | None = None
    step: int | None = None
    steps: int | None = None
    device: str | None = None
    cancel: dict[str, bool] | None = None
    keptPhotoIds: list[str] | None = None
    receivedPaths: list[str] | None = None
    resendPaths: list[str] | None = None
    skipped: list[dict] | None = None
    error: str | None = None
    idempotentReplay: bool | None = None


class MemoryEstimate(BaseModel):
    estimatedBytes: int
    availableBytes: int
    limitBytes: int
    fits: bool


class TrainingDeviceState(BaseModel):
    """The training device the server was started for (see training_device.py)."""
    state: Literal["ok", "cpu", "unavailable", "unchecked", "engine_missing"]
    preference: str
    visibleDevices: int | None = None
    message: str | None = None
    action: str | None = None


class DesignationBlocker(BaseModel):
    """A model trained this way cannot be designated for operation. Starting the training needs the person's confirmation."""
    code: Literal["pretrained_required"]
    message: str
    howToRegister: str


class TrainingFromNothing(BaseModel):
    """A classification training that starts without a pretrained file and without an earlier model."""
    reason: Literal["file_missing", "environment_missing", "disabled", "server_disabled"]
    model: str
    """The model whose pretrained file would change this for the project."""
    photos: int
    batchSize: int
    rounds: int
    steps: int
    minimumSteps: int


class TrainingPreflightResponse(BaseModel):
    fromNothing: TrainingFromNothing | None = None
    designationBlocker: DesignationBlocker | None = None
    largePhotos: LargePhotoEstimate | None = None
    heldOutOutlook: HeldOutOutlook | None = None
    passLineNotice: str | None = None
    """One sentence when the model of this request cannot get a pass line, so that automatic pass never opens for it."""
    initializationWarning: str | None = None
    initializationReason: Literal["file_missing", "hash_mismatch", "disabled", "server_disabled"] | None = None
    device: str
    memory: MemoryEstimate | None
    serverMemory: MemoryEstimate | None = None
    status: Literal["fits", "insufficient", "cpu", "not_estimated"]
    warmStart: str | None = None
    epochs: int | None = None


class TrainingLabelChecks(BaseModel):
    pending: int
    below: int


class TrainingEstimateResponse(Extensible):
    evaluationSample: EvaluationSample | None = None
    conflictingDuplicates: DuplicateConflicts | None = None
    designationBlocker: DesignationBlocker | None = None
    largePhotos: LargePhotoEstimate | None = None
    heldOutOutlook: HeldOutOutlook | None = None
    passLineNotice: str | None = None
    """One sentence when a start without options trains a model that cannot get a pass line."""
    comparisonPassLineNotice: str | None = None
    """The same for the automatic comparison, when only its further candidates are such models."""
    labelChecks: TrainingLabelChecks | None = None
    initializationWarning: str | None = None
    initializationReason: Literal["file_missing", "hash_mismatch", "disabled", "server_disabled"] | None = None
    trainingDevice: TrainingDeviceState | None = None
    fromNothing: TrainingFromNothing | None = None
    singleReason: Literal["from_nothing", "others_from_nothing"] | None = None
    """Why an automatic training of this classification trains one model at every strength."""
    estimatedSeconds: float | None
    basis: dict | None
    measuredTimes: dict[str, ModelTiming] | None = None


class PhotoVerification(BaseModel):
    verified: int
    elapsedSeconds: float


class PhotoReindexPreview(BaseModel):
    projectName: str
    revision: str
    registered: int
    unchanged: int
    changed: int
    missing: int
    added: int
    indexed: int


class PhotoReindex(BaseModel):
    indexed: int


class ResultPhoto(Extensible):
    name: str
    photoId: str | None = None
    split: str | None = None
    score: float | None = None
    defective: bool | None = None
    truth: str | None = None
    prediction: str | None = None
    verdict: str | None = None
    thumbnailUrl: str | None = None
    previewUrl: str | None = None
    predictionUrl: str | None = None
    heatmapUrl: str | None = None
    candidates: list[PatchCandidate] | None = None
    foundRegions: list[dict] | None = None
    polygons: list[dict] | None = None
    originalUrl: str | None = None
    width: int | None = None
    height: int | None = None
    maskClasses: list[str] | None = None
    truthMaskClasses: list[str] | None = None
    verdictAtThreshold: str | None = None


class RestorationScores(BaseModel):
    psnrDb: float
    ssim: float
    laplacianVariance: float


class RestorationSummary(BaseModel):
    total: int
    before: RestorationScores
    after: RestorationScores


class RestorationMetrics(BaseModel):
    val: RestorationSummary | None = None
    test: RestorationSummary | None = None


class RestorationPhoto(BaseModel):
    split: Literal["val", "test"]
    highPhotoId: str
    lowPhotoId: str | None
    highName: str | None = None
    lowName: str | None = None
    before: RestorationScores
    after: RestorationScores


class OrientedBudget(BaseModel):
    budget: int
    strictIou50Recall: float | None
    strictFalsePerPhoto: float
    strictThreshold: float | None
    threshold: float | None
    falsePerPhoto: float
    pointingRecall: float | None
    iou50Recall: float | None
    matched: int
    meanRotatedIoU: float | None
    angleCount: int
    angleMedian: float | None
    angleP90: float | None


class OrientedMetrics(BaseModel):
    candidateFloor: Literal["inspection_policy"] | None = None
    photos: int
    truthBoxes: int
    budgets: list[OrientedBudget]


class SynthesisCounts(BaseModel):
    goodPhotos: int | None = None
    realDefectPhotos: int
    realDefectRegions: int | None = None
    realDefectPhotosWithoutRegions: int | None = None
    syntheticDefects: int
    pastedDefects: int


class ExplanationPhoto(BaseModel):
    photoId: str
    name: str
    split: Literal["val", "test"]
    originalUrl: str
    explanationUrl: str
    heatmapLabel: str
    # The model's own answer is the good class. None when no good class is known.
    answeredGood: bool | None = None


class ExplanationResponse(BaseModel):
    """Where a classification model looked for its call on one photo. Display only: never a verdict or a score."""
    available: bool
    mapUrl: str | None = None
    method: Literal["class_activation", "patch_similarity", "reciprocam"] | None = None
    # The stored answer the map argues for. Evidence for any other answer is not drawn.
    target: str | None = None
    label: str
    reasonCode: Literal["unsupported_model", "model_missing", "no_prediction", "not_evaluated", "unreadable", "no_evidence",
                        "time_limit", "busy", "failed", "second_check", "undecided", "blind_sample", "model_files_changed", "photo_changed",
                        "unrecorded", "answer_changed"] | None = None
    reason: str | None = None
    photoContent: str | None = None
    """SHA-256 of the photo the map was computed from. A map is shown over that photo only."""
    milliseconds: int | None = None


class WaitingForFieldReview(BaseModel):
    # Whether the photo waits for its second person. Absent for an account that is not told so (``access.enforce``, ``tell_waiting``).
    secondCheck: bool | None = None
    runId: str | None = None
    rowId: int | str | None = None
    decisionId: str | None = None
    # Why the photo waits, in the words of an inspected photo. None: nobody has judged it, or its second person is asked.
    returnedFor: ReturnedFor | None = None
    # The caught defective parts that are missing from ``caught`` only because this photo waits before them (or shows them).
    heldCaught: int | None = None


class FieldEvidence(BaseModel):
    deletedReview: bool = False
    deletedSecondChecks: int = 0
    # Absent when there is none, and for an account that is not told which photos wait for their second person.
    secondChecksPending: int | None = None
    missUnknown: int = 0
    pendingDeadline: float | None = None
    waitingForReview: WaitingForFieldReview | None = None
    caught: int
    missed: int
    confirmedGood: int
    approximateUnits: bool
    auditBundles: int
    auditCaught: int
    auditEligibleCaught: int
    auditPending: int
    auditMissed: int
    auditGood: int
    auditUpper95: float | None
    unsampledConfirmations: int
    unsampledGood: int
    unsampledDefects: int
    observedPassMiss: bool
    lastChange: str | None


class ReentryEvidence(BaseModel):
    since: float
    caught: int
    missed: int
    confirmedGood: int
    missRateUpper95: float | None
    additionalZeroMissDefectsNeeded: int | None
    notShown: NotShown | None = None
    """Why the number of defects still needed is None here: this release opens no automatic pass."""


class PassLineAdvice(BaseModel):
    """Why the model has no pass line and what the person can do (``pass_line.after_training``)."""
    cause: Literal["model_kind", "training_photos"]
    retrain: bool
    """Whether a further training can open the automatic pass."""
    advice: str


class OperatingEvidence(BaseModel):
    passLine: PassLineAdvice | None = None
    passCriterion: PassCriterion | None = None
    registeredUnits: int | None = None
    verifiedOpenedUnits: int | None = None
    fieldEvidence: FieldEvidence | None = None
    reentryEvidence: ReentryEvidence | None = None
    verified: bool | None = None
    validationDefects: int | None = None
    validationMisses: int | None = None
    closedAgainReason: str | None = None
    modelId: str
    status: Literal["no_evidence", "held", "open", "manager_release", "unverified_pass"]
    reason: str | None
    remedy: Literal["fast_classifier"] | None = None
    """What would open the pass of a model that never derives a cutoff; null where no other training would."""
    missRateTarget: float
    # Of field evidence the two numbers of the bound below: ``caughtParts`` + every missed record, and every missed
    # record. Of a stored evaluation both are independent parts. The four counts after them name their unit.
    independentDefects: int | None = None
    independentMisses: int | None = None
    caughtParts: int | None = None
    missedRecords: int | None = None
    missedRecordsOfOtherRules: int | None = None
    missUnknownRecords: int | None = None
    caught: int | None = None
    missRateUpper95: float | None = None
    additionalZeroMissDefectsNeeded: int | None = None
    notShown: NotShown | None = None
    threshold: float | None = None
    onlyGoodCalibration: bool | None = None
    targetReviewShare: float | None = None
    autoOkOverride: dict | None = None
    validationReviewRanking: list[dict] | None = None


class PretrainedWeights(BaseModel):
    used: bool
    reason: Literal["file_missing", "hash_mismatch", "disabled", "server_disabled"] | None


class RecallCount(BaseModel):
    hit: int
    total: int
    rate: float | None


class ValidationRecall(BaseModel):
    photo: RecallCount | None
    object: RecallCount


class RecallFirstSorting(BaseModel):
    threshold: float
    defects: int
    good: int
    goodSaved: int


class CorrectionTarget(BaseModel):
    """Live label for editing, independent of the immutable training answer."""
    label: str | None
    revision: int
    predictionAvailable: bool


class SettingsForecast(BaseModel):
    """What a model without a pass line would do with the settings in force when this was asked. It is no part of what was
    measured of the model: another ordinary threshold gives other counts."""
    settingsRevision: str
    """The same value as in the routing forecast and in the ETag of the project."""
    ordinaryThreshold: float
    counts: dict[str, int]
    testCounts: dict[str, int] | None = None


class ModelResultsResponse(Extensible):
    evaluationOrientation: EvaluationOrientation | None = None
    evaluationFiles: EvaluationFilesNotice | None = None
    currentEvaluation: CurrentEvaluation | None = None
    evaluationRequired: EvaluationRequired | None = None
    """The stored figures in this answer do not describe inspection, whether or not a later re-evaluation has others."""
    pretrainedRequired: bool = False
    """The operating weight approval check failed, even if training used pretrained weights."""
    inspectionRefusal: InspectionRefusal | None = None
    """Detection and segmentation: set when this model may not inspect and cannot be designated."""
    inputFormatBlocked: bool = False
    regionLostInTraining: bool = False
    """Its search hid a part of the photos, but this candidate was trained with the photos as they are."""
    designatedUncompared: bool = False
    """The operating model was trained with photos from the field and designated without the comparison on the fixed
    photos."""
    currentLabels: dict[str, CorrectionTarget | None] | None = None
    evaluationFacts: ValidationFacts | None = None
    unreadResults: list[Literal["training", "reevaluation", "comparison"]] | None = None
    """Stored results of this model with a part that cannot be read. How many defects it missed is unknown then."""
    recallFirstSorting: RecallFirstSorting | None = None
    validationRecall: ValidationRecall | None = None
    pretrainedWeights: PretrainedWeights | None = None
    operatingEvidence: OperatingEvidence | None = None
    manifestDigest: str | None = None
    legacyModel: bool = False
    enhancement: ResolvedEnhancementRecipe | None = None
    restorationMetrics: RestorationMetrics | None = None
    restorationPhotos: list[RestorationPhoto] | None = None
    orientedMetrics: OrientedMetrics | None = None
    synthesis: Synthesis | None = None
    synthesisCounts: SynthesisCounts | None = None
    modelId: str
    modelDisplayName: str | None = None
    task: str | None = None
    family: str | None = None
    total: int | None = None
    correct: int | None = None
    missed: int | None = None
    falseRejects: int | None = None
    review: int | None = None
    threshold: float | None = None
    split: str | None = None
    usedForSelection: bool | None = None
    evaluatedAt: str | None = None
    stale: bool | None = None
    splitCounts: dict[str, int] | None = None
    splitDigest: str | None = None
    trainingOptions: dict | None = None
    deletedAt: str | None = None
    cleanupPending: bool = False
    validationPolicy: dict | None = None
    settingsForecast: SettingsForecast | None = None
    photos: list[ResultPhoto] | None = None
    explanationPhotos: list[ExplanationPhoto] | None = None
    mistakes: list[dict] | None = None
    confusion: dict | list | None = None
    passEvidence: dict | None = None
    suspendOK: bool | None = None
    calibration: dict | None = None
    warningCodes: list[str] | None = None
    qualityWarnings: list[dict] | None = None
    falsePerPhoto: float | None = None


class OCRReading(BaseModel):
    text: str
    characterConfidence: list[float]
    confidence: float
    box: tuple[int, int, int, int]
    verdict: Literal["OK", "NG", "REVIEW"]


class PredictionResponse(Extensible):
    enhancement: ResolvedEnhancementRecipe | None = None
    derived: bool | None = None
    derivedLabel: str | None = None
    originalUrl: str | None = None
    enhancedUrl: str | None = None
    modelId: str
    name: str
    processingMs: float
    prediction: str | None = None
    confidence: float | None = None
    verdict: str | None = None
    reason: str | None = None
    processingError: str | None = None
    width: int | None = None
    height: int | None = None
    boxes: list[dict] | None = None
    readings: list[OCRReading] | None = None
    regions: list[dict] | None = None
    candidates: list[PatchCandidate] | None = None
    heatmapUrl: str | None = None
    heatmapLabel: str | None = None
    overlayUrl: str | None = None
    score: float | None = None
    threshold: float | None = None
    alignment: dict | None = None
    upright: dict | None = None


class LicenceResponse(BaseModel):
    status: str
    name: str | None
    source: str | None


class ScratchChoice(BaseModel):
    """The length a classification training gets when it starts from nothing, and what a shorter one is measured by."""
    photos: int
    labels: int
    rounds: int
    batchSize: int
    minimumSteps: int


class CatalogueModel(Extensible):
    fromNothing: ScratchChoice | None = None
    patienceWithWeights: int | None = None
    """Detection: the default patience of a start from a pretrained file or an earlier model. From nothing it is the rounds."""
    parameterScope: Literal["training", "recipe"] | None = None
    exclusiveMinimums: list[str] | None = None
    parameterLengths: dict[str, int] | None = None
    model: str
    typicalUse: str
    engineAvailable: bool
    trainable: bool
    ranges: dict[str, list[float] | list[str]]
    defaults: dict[str, float | str | bool | list[float] | None]
    codeLicence: LicenceResponse
    weightLicence: LicenceResponse
    pretrainedAvailable: bool
    pretrainedChoices: list[bool]
    warmStart: bool
    id: str | None = None
    detectors: dict[str, bool] | None = None
    displayName: str | None = None
    measurement: dict | None = None
    augmentationLevels: dict[str, str] | None = None
    passLineNotice: str | None = None
    """One sentence when this classification model cannot get a pass line."""


class CatalogueResponse(BaseModel):
    task: str
    default: str
    models: list[CatalogueModel]
    # Why 후보 시험 with the server's own choice of candidates is refused here, and what to do.
    searchRefusal: str | None = None


class ActivatedModel(BaseModel):
    activeModelId: str
    entry: dict | None = None


class ModelMetric(Extensible):
    earlierMissed: int | None = None
    earlierMissedLocations: int | None = None
    """Known losses in an earlier evaluation, never usable to certify a pass."""
    total: int | None = None
    correct: int | None = None
    failed: int | None = None
    wrong: int | None = None
    misclassifiedDefects: int | None = None
    """Defects classified as good before the pass criterion, including those sent to review."""
    missed: int | None = None
    """Defective photos the model would pass (verdict at the threshold before the automatic-pass hold)."""
    missedLocations: int | None = None
    """Detection and segmentation: defective photos whose marked location was not found."""
    falseRejects: int | None = None
    review: int | None = None
    notRecomputed: int | None = None
    """Held-out rows that could not be matched to the recorded scores. The figures are the stored record."""


class ComparedBox(BaseModel):
    x: float
    y: float
    w: float
    h: float
    cls: str | None = None
    confidence: float | None = None


class ComparedPhotoResult(BaseModel):
    """One model's call on one compared photo."""
    photoId: str
    verdict: Literal["OK", "NG", "REVIEW"] | None = None
    """The verdict the model gives in operation (the automatic-pass hold applied)."""
    modelVerdict: Literal["OK", "NG", "REVIEW"] | None = None
    """The verdict at the threshold before the automatic-pass hold."""
    score: float | None = None
    """0..1: the classifier's confidence in its label, or the highest box or region score."""
    anomalyScore: float | None = None
    """Unscaled anomaly distance. This is not a probability."""
    patchScore: float | None = None
    """Patch model's photo score. A candidate's peak is a separate local measurement."""
    patchThreshold: float | None = None
    """Photo score at or above which this patch model rejects the photo."""
    missed: bool | None = None
    """Whether the saved criterion passes a defect before the automatic-pass hold."""
    misclassifiedDefect: bool | None = None
    """Classification comparison only. A defect predicted as good, including a low-confidence review."""
    prediction: str | None = None
    boxes: list[ComparedBox] | None = None
    regions: int | None = None


class ModelResponse(BaseModel):
    modelUse: ModelUse | None = None
    filesUnreadable: bool | None = None
    pretrainedRequired: bool = False
    """The operating weight approval check failed, even if training used pretrained weights."""
    inspectionRefusal: InspectionRefusal | None = None
    """Detection and segmentation: set when this model may not inspect and cannot be designated."""
    inputFormatBlocked: bool = False
    currentClassificationMode: Literal["sorting", "inspection"] | None = None
    """How this model would inspect now, without scoring its held-out photos."""
    testPhotoUses: list[Literal["comparison", "enhancement"]] | None = None
    """Known additional uses of the test cohort. Missing records do not prove the photos have never been seen."""
    currentEvaluation: CurrentEvaluation | None = None
    evaluationRequired: EvaluationRequired | None = None
    """The stored evaluation did not measure what inspection judges. ``metrics`` then holds photo totals only."""
    recordedClassificationMode: Literal["sorting", "inspection"] | None = None
    """The role used for this model's recorded metrics, unknown without a readable training manifest."""
    pretrainedWeights: PretrainedWeights | None = None
    canReevaluate: bool = False
    manifestDigest: str | None = None
    legacyModel: bool = True
    kind: ModelKind
    enhancement: ResolvedEnhancementRecipe | None = None
    synthesisCounts: SynthesisCounts | None = None
    family: str | None = None
    id: str
    model: str | None
    name: str | None
    displayName: str | None = None
    note: str | None
    trainingOptions: dict | None
    splitCounts: dict[str, int] | None
    searchId: str | None
    validationOnly: bool
    # Recorded misses that had left the project when this model was trained. Its first result does not contain them;
    # comparisons and re-evaluations do. None: not counted at that time.
    learningCheckFailed: bool = False
    recordedMissesLeftOut: int | None = None
    # The kinds of stored result with a part that cannot be read, as in the results of the model.
    unreadResults: list[Literal["training", "reevaluation", "comparison"]] | None = None
    metrics: dict[str, ModelMetric | None]
    speed: str | None
    createdAt: float
    splitDigest: str | None
    warmStart: bool
    automatic: bool | None = None
    parent: str | None = None
    recognizer: Literal["mobile", "server"] | None = None
    timing: ModelTiming | None = None


class ModelsResponse(BaseModel):
    activeModelId: str | None
    pendingCleanup: dict[str, str] = {}
    items: list[ModelResponse]


class ComparedPhoto(BaseModel):
    id: str
    name: str
    defective: bool | None = None
    """True when the photo's answer marks a defect (the first compared model's labels)."""
    truth: list[str] = []
    width: int | None = None
    height: int | None = None
    thumbnailUrl: str | None = None
    previewUrl: str | None = None


class MissedEvaluationPhoto(ComparedPhoto):
    """Recorded answer and call for a missed defect, even when routed to review."""
    prediction: str | None = None
    modelVerdict: Literal["OK", "NG", "REVIEW"] | None = None
    verdict: Literal["OK", "NG", "REVIEW"] | None = None


class MissedEvaluationPage(BaseModel):
    total: int
    items: list[MissedEvaluationPhoto]
    canExport: bool


class ComparedModel(ModelMetric):
    modelId: str
    defects: int | None = None
    """Defect photos according to this classifier's frozen labels, which may differ across models."""
    goods: int | None = None
    rejectedGoods: int | None = None
    """Good photos the model answered at least as strictly as its strictest answer to a defect, before any hold."""
    modelReview: int | None = None
    heldPasses: int | None = None
    """The two parts of ``review``: the model was not sure, or it called the photo good and the pass is held. Candidates are
    ranked by ``modelReview``, without the hold."""
    recordedReview: int | None = None
    """``review`` as it was counted without the hold of this release, where that is another number. It ranks a model
    without ``modelReview``."""
    locationHits: int | None = None
    photos: list[ComparedPhotoResult] | None = None
    timing: ModelTiming | None = None
    orientedMetrics: OrientedMetrics | None = None
    photoIdsHash: str | None = None
    msPerPhoto: float | None = None
    sizeBytes: int | None = None
    wholeStringAccuracy: float | None = None
    characterAccuracy: float | None = None
    crops: int | None = None
    characters: int | None = None
    edits: int | None = None
    exact: int | None = None


class ComparisonResponse(Receipt):
    photos: list[ComparedPhoto] | None = None
    """The compared photos in order, for the per-photo view; each model's calls are in models[].photos."""
    comparability: str | None = None
    manifestDigests: list[str] | None = None
    differentLabelPhotos: int | None = None
    differentLabels: int | None = None
    rankingAllowed: bool | None = None
    canReevaluate: bool | None = None
    regionRevision: int | None = None
    """The inspection region every model was scored under. Absent when the project never had one."""
    split: str
    splitDigest: str
    models: list[ComparedModel]
    task: str | None = None
    photoIdsHash: str | None = None
    usedForSelection: bool | None = None
    usedForPassPolicy: bool | None = None
    total: int | None = None


class ModelDescriptionResponse(BaseModel):
    id: str
    name: str | None
    note: str | None


def json_response(model, status=200):
    """Describe a payload in OpenAPI without rewriting existing JSON at runtime."""
    return {status: {"model": model}}




class LabelChangePerson(BaseModel):
    # Who asked for a confirmed change, otherwise who last saved the photo's label.
    changedBy: str | None
    # None: nobody else confirmed the change.
    confirmedBy: str | None
    count: int


class LabelChanges(BaseModel):
    """Labels that differ between this evaluation and the one before it, over the photos both used."""
    since: Literal["training", "evaluation"]
    sinceEvaluationId: str | None = None
    compared: int
    # Of these, photos the previous evaluation did not use: compared with the training record instead.
    returned: int = 0
    changed: int
    # None: this inspection has no good label, so there is no direction to count.
    toGood: int | None
    toDefect: int | None
    # Only the name of the label was changed for the whole project.
    renamed: int
    people: list[LabelChangePerson]
    # Requests on these photos still waiting for another person: evaluated with the original label.
    openRequests: int


class RecordedMissPhoto(BaseModel):
    id: str
    name: str
    # Why the record was used instead of the photo's label: it left the project, has no finished label, or says good
    # or marks another place without the agreement of two people. None: only the picture itself could not be read.
    reason: Literal["removed", "unlabelled", "good", "moved"] | None = None
    unreadable: bool = False


class RecordedMisses(BaseModel):
    """Photos counted as defects because an evaluation recorded that a model would have passed them."""
    total: int
    # The picture is gone, or nobody can read what was recorded of it: counted as a miss, not left out.
    unreadable: int
    photos: list[RecordedMissPhoto]
    # Models with a stored result that cannot be interpreted: their misses may be more. Absent on older records.
    unreadModels: int | None = None


class ManifestEvaluation(Receipt):
    passThreshold: float | None = None
    failThreshold: float | None = None
    id: str
    modelId: str
    manifestDigest: str
    trainingManifestDigest: str
    label: str
    evaluatedAt: float
    evaluatedBy: str
    originalTotal: int
    evaluated: int
    excluded: int
    exclusions: dict[str, str]
    excludedPhotos: list[NamedPhoto] | None = None
    coverage: float
    partial: bool
    rankingAllowed: bool
    metrics: ComparedModel | None
    # Absent on records made before the comparison was stored: not recorded, not zero.
    labelChanges: LabelChanges | None = None
    recordedMisses: RecordedMisses | None = None
    # Every photo was read upright, as inspection reads it. Absent on records of an earlier version.
    readUpright: bool = False
