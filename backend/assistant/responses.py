"""OpenAPI responses for the assistant listener."""
from typing import Literal

from pydantic import BaseModel, ConfigDict


class SubscriptionSettingsResponse(BaseModel):
    enabled: bool
    experimental: bool


class SubscriptionStatusResponse(SubscriptionSettingsResponse):
    state: str
    account: str | None


class SubscriptionAdminResponse(SubscriptionSettingsResponse):
    users: list[str]


class SubscriptionLoginResponse(BaseModel):
    verificationUrl: str
    userCode: str


class SubscriptionDisconnected(BaseModel):
    disconnected: bool


class AssistantConfigured(BaseModel):
    configured: bool


class AssistantAvailability(AssistantConfigured):
    provider: str | None
    model: str | None
    # Only for the on-premises provider: result of the last connection test (None until tested).
    toolCalling: bool | None = None


class AssistantConnectionTest(BaseModel):
    provider: str
    model: str
    answer: str
    tokens: int
    tokensEstimated: bool = False
    toolCalling: bool | None = None
    models: list[str] | None = None
    modelsTotal: int | None = None


class AssistantLocalFailure(BaseModel):
    code: str
    message: str


class AssistantUsageTotal(BaseModel):
    runs: int
    tokens: int
    missingRuns: int = 0
    estimatedRuns: int = 0
    legacyRuns: int = 0


class AssistantUserUsage(AssistantUsageTotal):
    user: str


class AssistantProjectUsage(AssistantUsageTotal):
    project: str | None


class AssistantUsageItem(AssistantUserUsage, AssistantProjectUsage):
    pass


class AssistantUsageResponse(BaseModel):
    items: list[AssistantUsageItem]
    byUser: list[AssistantUserUsage]
    byProject: list[AssistantProjectUsage]


class AssistantSettingsResponse(BaseModel):
    model: str
    allow_filenames: bool
    steps: int
    tokens: int
    seconds: int
    provider: str
    local_url: str | None
    local_model: str | None
    local_ca: str | None
    local_tools: bool | None


KeyStatus = Literal["missing", "invalid", "present"]


class AssistantSettingsView(AssistantSettingsResponse, AssistantConfigured):
    models: list[str]
    stored_key_status: KeyStatus
    environment_key_status: KeyStatus
    local_key_status: KeyStatus
    local_key_set: bool
    local_networks: list[str]


class AssistantUpload(BaseModel):
    handle: str


class AssistantRunId(BaseModel):
    id: str


class AssistantRun(AssistantRunId):
    project: str | None
    state: str
    preview: str | None = None
    projectName: str | None = None
    startedAt: float | None = None


class AssistantEvent(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str
    text: str
    timestamp: float | None = None
    usage: int | None = None
    usageSource: Literal["reported", "estimated", "missing", "legacy"] | None = None
    replyKind: Literal["read_only", "requested", "unconfirmed"] | None = None
    toolless: bool | None = None
    requestId: str | None = None
    approved: bool | None = None
    tool: str | None = None


class PendingFiles(BaseModel):
    requestId: str
    tool: Literal["import_photos", "inspect_uploaded"]
    count: int
    names: list[str]


class PendingTranscript(BaseModel):
    requestId: str
    projectId: str
    modelId: str
    photoId: str
    revision: int
    texts: list[str]
    accepted: list[str] | None


class AssistantEvents(BaseModel):
    project: str | None
    state: str
    message: str
    events: list[AssistantEvent]
    labelChoices: dict
    cursor: int
    pendingFiles: PendingFiles | None = None
    pendingTranscript: PendingTranscript | None = None


class AssistantAccepted(BaseModel):
    accepted: bool


class AssistantRemoval(BaseModel):
    project: str
    complete: bool
    secondChecks: int | None
    undecided: int | None
    undeliveredCorrections: int | None
    unverifiedDecisionIds: list[str] = []
    correctionIds: list[str]
    correctionMessage: str


class AssistantApproval(AssistantAccepted):
    removal: AssistantRemoval | None = None
