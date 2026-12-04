"""OpenAPI output contracts shared by inspection list and decision handlers."""
from typing import Literal

from pydantic import BaseModel, ConfigDict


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
    reviewer: str | None = None
    reviewedAt: str | None = None


class InspectionPhoto(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int
    name: str
    verdict: str | None
    decision: str | None
    defectScore: float | None = None
    decisionRevision: int
    reviewer: str | None
    reviewedAt: str | None
    evidenceHash: str | None
    decisionSourceRun: str | None
    needsReview: bool
    regionDecisions: list[RegionReview]
    enhancement: dict | None = None
    candidates: list[PatchCandidate] | None = None
    heatmapUrl: str | None = None
    heatmapLabel: str | None = None
    previewUrl: str
    overlayPreviewUrl: str
    thumbnailUrl: str
    prediction: str | None = None
    confidence: float | None = None
    reason: str | None = None
    reasonCode: str | None = None
    reasonMessage: str | None = None
    processingError: str | None = None
    boxes: list[dict] | None = None
    regions: list[dict] | None = None
    readings: list[dict] | None = None


class InspectionPage(BaseModel):
    items: list[InspectionPhoto]
    nextCursor: int | None


class InspectionStatus(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    modelId: str
    displayName: str | None = None
    modelDisplayName: str | None = None
    mode: Literal["sorting", "inspection"]
    state: Literal["accepted", "running", "paused", "stopping", "aborted", "completed", "failed", "needs_review"]
    total: int
    processed: int
    counts: dict[str, int]
    automaticPassHeld: bool | None = None
    heldGoodReviewCount: int | None = None
    needsReviewCount: int
    reviewCount: int
    policyRevision: str
    createdAt: str | None
    folder: str | None
    uploadedCount: int | None
    classes: list[str]
    policy: dict | None = None
    watch: dict | None = None
    queueLength: int | None = None
    archivedAt: str | None = None
    deletedAt: str | None = None


class InspectionReceipt(BaseModel):
    id: str
    modelId: str
    displayName: str | None = None
    modelDisplayName: str | None = None
    mode: Literal["sorting", "inspection"]


class InspectionFolders(BaseModel):
    input: list[str]
    output: list[str]


class InspectionCopy(BaseModel):
    folder: str
    snapshot: str


class InspectionList(BaseModel):
    items: list[InspectionStatus]
