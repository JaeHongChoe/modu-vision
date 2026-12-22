"""One statement for a whole project: photos taken without a part number are one photo per part.

Nothing in a record says whether two photos without a part number show the same part, so they are no evidence of
two parts by themselves. Someone who manages the project may state once that the item is photographed one photo per
part. ``standing(project, state)`` is the one place that answers whether that statement holds now. The evaluation sheet
reads it (evaluation_sheets.py); any other count of defective parts, automatic pass included, is meant to read it here
instead of asking again.

A statement does not outlive a restore from a backup: the archive cannot say whether it was withdrawn after the backup
(restored_state.py). It must be given again.

The project keeps the last word (stated or withdrawn) with the account and the time. Every change is in the audit
log. This module imports nothing of the API at load time, so that every module can read it.
"""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict

KEY = "unnumberedParts"


class UnnumberedParts(BaseModel):
    onePhotoPerPart: bool = False
    by: str | None = None
    """Who stated it, or who withdrew it. None: nobody has said anything yet."""
    at: str | None = None
    beforeRestore: bool = False
    """It was stated before the last restore, so it does not stand (``onePhotoPerPart`` is False)."""


class UnnumberedPartsChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    onePhotoPerPart: bool
    expectedAt: str | None
    """``at`` of the setting the person was looking at."""


class Statement(BaseModel):
    by: str
    at: str


def setting(project, state) -> UnnumberedParts:
    """The last word as it stands now."""
    from . import restored_state
    kept = dict(state.get(KEY) or {})
    said = UnnumberedParts(**{name: kept[name] for name in ("onePhotoPerPart", "by", "at") if name in kept})
    if said.onePhotoPerPart and not restored_state.standing(kept, restored_state.last(project, state)):
        return said.model_copy(update=dict(onePhotoPerPart=False, beforeRestore=True))
    return said


def standing(project, state) -> Statement | None:
    """Who stated it and when, while the statement holds. None: a photo without a part number proves no part."""
    said = setting(project, state)
    return Statement(by=said.by, at=said.at) if said.onePhotoPerPart is True and said.by and said.at else None


def change(project, state, request, body: UnnumberedPartsChange, actor) -> UnnumberedParts:
    """State or withdraw it. The caller holds the project's transaction and has checked the ``manage`` permission."""
    from . import access, restored_state
    from .errors import ApiV2Error
    current = setting(project, state)
    if body.expectedAt != current.at:
        raise ApiV2Error(409, "unnumbered_parts_changed",
                         "다른 담당자가 번호 없이 찍은 사진의 확인을 바꿨습니다. 새 내용을 확인한 뒤 다시 정하십시오.")
    if body.onePhotoPerPart == current.onePhotoPerPart:
        return current
    value = UnnumberedParts(onePhotoPerPart=body.onePhotoPerPart, by=actor, at=datetime.now(timezone.utc).isoformat())
    access.audit(state, request, "unnumbered_parts_stated" if value.onePhotoPerPart else "unnumbered_parts_withdrawn",
                 previous=current.model_dump(), current=value.model_dump())
    state[KEY] = dict(onePhotoPerPart=value.onePhotoPerPart, by=value.by, at=value.at,
                      restore=restored_state.marker(project))
    return value
