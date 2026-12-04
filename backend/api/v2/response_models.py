"""Public JSON shapes for the project, photo and model routes."""
from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.engine.oriented_geometry import RotatedBox
from .access import EffectiveAccess
from .inspection_contract import PatchCandidate
from .enhancement_options import ResolvedEnhancementRecipe
from .model_kind import ModelKind
from .synthesis_options import Synthesis

ProjectTask = Literal["classification", "detection", "segmentation", "anomaly", "text_reading", "image_enhancement"]
WorkflowJobKind = Literal["training", "import", "search", "prelabel", "comparison", "reevaluation"]
WorkflowJobState = Literal["queued", "running", "stopping", "done", "failed", "stopped"]


class Extensible(BaseModel):
    """Stored and engine-specific fields may accompany the declared fields."""
    model_config = ConfigDict(extra="allow")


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
    count: int


class ProjectResponse(Extensible):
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
    latestModelId: str | None
    coverUrl: str | None
    normalLabel: str | None = None
    reviewThreshold: float | None = None
    missRateTarget: float | None = None
    targetReviewShare: float | None = None
    validationPolicy: dict | None = None
    modelCount: int | None = None


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]


class ProjectDeleted(BaseModel):
    deleted: str
    name: str
    removed: dict[str, int]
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


class PhotoResponse(Extensible):
    id: str
    name: str
    thumbnailUrl: str
    label: str | None
    split: str | None
    duplicateOf: str | None = None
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
    importedImageLabels: list[str] | None = None


class PhotoCounts(Extensible):
    total: int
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


class PhotoCountResponse(BaseModel):
    counts: PhotoCounts
    duplicateCount: int


class PhotoChanged(BaseModel):
    inputChanges: list[InputChanges] | None = None
    photo: PhotoResponse
    counts: PhotoCounts


class MaskPhotoResponse(BaseModel):
    originalUrl: str
    maskUrl: str
    labelMeUrl: str
    maskClasses: list[str]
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


class EvaluationPending(BaseModel):
    id: str
    projectId: str
    kind: Literal["comparison","reevaluation"]
    state: Literal["running"]
    stage: Literal["waiting", "evaluating"]


class NamedPhoto(BaseModel):
    id: str
    name: str


class JobResponse(Extensible):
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
    createdBy: str | None = None
    createdAt: str | None = None
    startedAt: str | None = None
    finishedAt: str | None = None
    elapsedSeconds: float | None = None
    engineStage: str | None = None
    epoch: int | None = None
    epochs: int | None = None
    step: int | None = None
    steps: int | None = None
    device: str | None = None
    cancel: dict[str, bool] | None = None
    keptPhotoIds: list[str] | None = None
    skipped: list[dict] | None = None
    error: str | None = None
    idempotentReplay: bool | None = None


class MemoryEstimate(BaseModel):
    estimatedBytes: int
    availableBytes: int
    limitBytes: int
    fits: bool


class TrainingPreflightResponse(BaseModel):
    initializationWarning: str | None = None
    device: str
    memory: MemoryEstimate | None
    status: Literal["fits", "insufficient", "cpu", "not_estimated"]
    warmStart: str | None = None
    epochs: int | None = None


class TrainingEstimateResponse(Extensible):
    initializationWarning: str | None = None
    estimatedSeconds: float | None
    basis: dict | None


class PhotoVerification(BaseModel):
    verified: int
    elapsedSeconds: float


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
    val: RestorationSummary
    test: RestorationSummary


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
    heatmapUrl: str
    heatmapLabel: str


class FieldEvidence(BaseModel):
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


class OperatingEvidence(BaseModel):
    fieldEvidence: FieldEvidence | None = None
    verified: bool | None = None
    validationDefects: int | None = None
    validationMisses: int | None = None
    closedAgainReason: str | None = None
    modelId: str
    status: Literal["no_evidence", "held", "open"]
    reason: str | None
    missRateTarget: float
    independentDefects: int | None = None
    independentMisses: int | None = None
    caught: int | None = None
    missRateUpper95: float | None = None
    additionalZeroMissDefectsNeeded: int | None = None
    threshold: float | None = None
    onlyGoodCalibration: bool | None = None
    targetReviewShare: float | None = None
    autoOkOverride: dict | None = None
    validationReviewRanking: list[dict] | None = None


class PretrainedWeights(BaseModel):
    used: bool
    reason: Literal["file_missing", "hash_mismatch", "disabled"] | None


class RecallCount(BaseModel):
    hit: int
    total: int
    rate: float | None


class ValidationRecall(BaseModel):
    photo: RecallCount | None
    object: RecallCount


class ModelResultsResponse(Extensible):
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
    validationPolicy: dict | None = None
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


class CatalogueModel(Extensible):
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


class CatalogueResponse(BaseModel):
    task: str
    default: str
    models: list[CatalogueModel]


class ActivatedModel(BaseModel):
    activeModelId: str


class ModelMetric(Extensible):
    total: int | None = None
    correct: int | None = None
    failed: int | None = None
    wrong: int | None = None
    missed: int | None = None
    falseRejects: int | None = None
    review: int | None = None


class ModelResponse(BaseModel):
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
    metrics: dict[str, ModelMetric | None]
    speed: str | None
    createdAt: float
    splitDigest: str | None
    warmStart: bool
    automatic: bool | None = None
    parent: str | None = None
    recognizer: Literal["mobile", "server"] | None = None


class ModelsResponse(BaseModel):
    activeModelId: str | None
    items: list[ModelResponse]


class ComparedModel(ModelMetric):
    modelId: str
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


class ComparisonResponse(BaseModel):
    comparability: str | None = None
    manifestDigests: list[str] | None = None
    differentLabelPhotos: int | None = None
    differentLabels: int | None = None
    rankingAllowed: bool | None = None
    canReevaluate: bool | None = None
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




class ManifestEvaluation(BaseModel):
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
