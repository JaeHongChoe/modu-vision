"""Shared checks for field settings, applied inside the caller's project transaction."""
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field

from . import access
from .errors import ApiV2Error


class FieldSettings(BaseModel):
    fieldPendingHours: int = Field(default=24, ge=1, le=168)
    fieldAuditPercent: int = Field(ge=1, le=100)
    goodOnlyStartingMode: Literal["pass_while_unverified", "hold_until_verified"]


class FieldSettingsChange(FieldSettings):
    expected: FieldSettings | None = None
    # Why the values change, as the page asks it of whoever lowers the share of samples. Kept with the change.
    reason: str | None = Field(default=None, max_length=500)


CHANGED = "다른 담당자가 기준을 변경했습니다. 화면을 새로 고친 뒤 변경할 값을 다시 입력하십시오."


def eases(current: FieldSettings, changes) -> bool:
    """Does the change take fewer rejects to a person, or let a model pass photos before a defect was seen?"""
    return (changes.get("fieldAuditPercent", current.fieldAuditPercent) < current.fieldAuditPercent
            or changes.get("goodOnlyStartingMode", current.goodOnlyStartingMode) == "pass_while_unverified" != current.goodOnlyStartingMode)


def snapshot(state) -> FieldSettings:
    from . import field_evidence
    return FieldSettings(fieldPendingHours=state.get("fieldPendingHours", 24),
                         fieldAuditPercent=state.get("fieldAuditPercent", field_evidence.DEFAULT_AUDIT_PERCENT),
                         goodOnlyStartingMode=state.get("goodOnlyStartingMode", field_evidence.DEFAULT_GOOD_ONLY_MODE))


def apply(state, request: Request, body: FieldSettingsChange, project=None) -> FieldSettings:
    if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
        raise ApiV2Error(403, "forbidden", "관리 담당자만 자동 합격 기준을 변경할 수 있습니다.")
    current = snapshot(state)
    if body.expected is not None and body.expected != current:
        raise ApiV2Error(409, "field_settings_changed", CHANGED)
    changes = body.model_dump(exclude_unset=True, exclude={"expected", "reason"})
    if project is not None and changes.get("goodOnlyStartingMode") == "pass_while_unverified":
        from . import exception_policy
        if refused := exception_policy.refusal(project):
            raise ApiV2Error(409, refused[0], refused[1], details={"task": project["task"]})
    if body.expected is None and eases(current, changes):
        # The share and the mode always come together, so nothing tells which of them this client meant to change. One that
        # does not name the state it read could carry the old value of the other back over a stricter one.
        raise ApiV2Error(409, "field_settings_changed", CHANGED)
    access.audit(state, request, "field_settings", previous={k: getattr(current, k) for k in changes},
                 current=changes, **({"reason": reason} if (reason := (body.reason or "").strip()) else {}))
    if "goodOnlyStartingMode" in changes and changes["goodOnlyStartingMode"] != current.goodOnlyStartingMode:
        from . import store
        from .designation import _actor
        store.invalidate_pass_exceptions(
            state, _actor(request), "양품만으로 학습한 모델의 시작 조건이 바뀌어 자동 합격 예외를 해제했습니다.")
    state.update(changes)
    return snapshot(state)
