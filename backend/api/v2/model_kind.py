"""Separate project-owned model records by the purpose for which they were trained."""
from typing import Literal

from . import store
from .errors import ApiV2Error, not_found

ModelKind = Literal["inspection", "restoration", "ocr"]


def project_model_kind(project) -> ModelKind:
    return {"image_enhancement": "restoration", "text_reading": "ocr"}.get(
        project["task"], "inspection"
    )


def job_model_kind(entry) -> ModelKind:
    if entry.get("enhancementFit"):
        return "restoration"
    if entry.get("ocr") or entry.get("ocrTune"):
        return "ocr"
    return "inspection"


def available_model_kinds(project) -> set[ModelKind]:
    allowed = {project_model_kind(project)}
    if project["task"] in ("classification", "detection", "segmentation"):
        allowed.add("restoration")
    return allowed


def require_model_kind(project, model_id, *, kind=None):
    entry = store.job_entry(project, model_id)
    if entry["kind"] != "training":
        raise not_found("모델")
    actual = job_model_kind(entry)
    if kind is None:
        kind = project_model_kind(project)
    if actual not in available_model_kinds(project) or kind not in (actual, "managed"):
        raise ApiV2Error(422, "unsupported_model", "이 기능에 맞는 종류의 모델을 선택하십시오.")
    if kind != "managed" and not entry.get("deletedAt"):
        from .legacy_inputs import require_usable
        require_usable(entry)
    return entry


def active_model(project, state):
    """The operating model. A project from before designations were recorded has none until its record is made
    (``designation.migrate``: at start, and when a project is brought in)."""
    return designated(project, state) if "designationHistory" in state else None


def designated(project, state):
    model_id = state.get("activeModelId")
    entry = state["jobs"].get(model_id, {})
    if (entry.get("kind") == "training" and not entry.get("deletedAt") and not entry.get("inputFormatBlocked")
            and entry.get("last_state") == "done" and job_model_kind(entry) == project_model_kind(project)):
        return model_id
    return None
