"""OpenAPI responses for the assistant listener."""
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


class AssistantConnectionTest(BaseModel):
    provider: str
    model: str
    answer: str
    tokens: int


class AssistantUsageTotal(BaseModel):
    runs: int
    tokens: int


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


class AssistantSettingsView(AssistantSettingsResponse, AssistantConfigured):
    models: list[str]


class AssistantUpload(BaseModel):
    handle: str


class AssistantRunId(BaseModel):
    id: str


class AssistantRun(AssistantRunId):
    project: str | None
    state: str


class AssistantEvent(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str
    text: str
    timestamp: float | None = None
    usage: int | None = None
    requestId: str | None = None
    approved: bool | None = None
    tool: str | None = None


class AssistantEvents(BaseModel):
    project: str | None
    state: str
    message: str
    events: list[AssistantEvent]
    labelChoices: dict
    cursor: int


class AssistantAccepted(BaseModel):
    accepted: bool
