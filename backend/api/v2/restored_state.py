"""What a restore from a backup leaves open for one project (evaluation_sheets.py, unnumbered_parts.py).

An archive cannot contain what happened after its backup. So nothing that a person stated or concluded before a restore
is carried over silently: each statement and each sheet keeps the restore it was made after, and stops standing once
another restore follows. The receipt that ``backend/team_restore.py`` writes (``backups/last-restore.json``) names the
last restore of the installation; it is only read here.

Someone who manages the project confirms the restored state once per restore. The project keeps every confirmation, so
that a sheet can name each gap it reaches over.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

KEY = "restoreConfirmations"
UNREADABLE = "unreadable"


class Restore(BaseModel):
    """One restore and who confirmed the state it left."""
    id: str
    """The restore time of the receipt, or ``unreadable``: a receipt exists and cannot be read."""
    backupAt: str | None = None
    """None: the archive did not record when it was made."""
    restoredAt: str | None = None
    confirmedBy: str | None = None
    confirmedAt: str | None = None


class RestoreConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    restoreId: str = Field(min_length=1, max_length=64)
    """``id`` of the restore the person was looking at."""


def _receipt(project) -> Restore | None:
    from backend.team_restore import RESTORE_STATUS, read_backup_metadata
    from .server_setup import RestoreRecord
    root = Path(project["project_dir"]).resolve().parents[1]
    try:
        value = read_backup_metadata(root, RESTORE_STATUS)
        if value is None:
            return None
        found = RestoreRecord.model_validate(value)
    except (OSError, ValueError, OverflowError, RecursionError):
        return Restore(id=UNREADABLE)
    return Restore(id=found.finishedAt[:64], backupAt=found.snapshotAt, restoredAt=found.finishedAt)


def last(project, state) -> Restore | None:
    """The last restore of this installation, with its confirmation in this project. None: it was never restored."""
    found = _receipt(project)
    if found is None:
        return None
    said = next((entry for entry in reversed(state.get(KEY) or []) if entry.get("id") == found.id), None)
    return found.model_copy(update=dict(confirmedBy=said["confirmedBy"], confirmedAt=said["confirmedAt"])) if said else found


def marker(project) -> str | None:
    """What a statement or a sheet made now keeps: the restore it was made after."""
    found = _receipt(project)
    return found.id if found else None


def standing(entry, restore) -> bool:
    """Whether something recorded earlier still stands. An entry without a mark, on an installation that was restored,
    does not: nothing proves that it was made after the restore."""
    return entry.get("restore") == (restore.id if restore else None)


def gaps(state, restore, start) -> list[Restore]:
    """Every restore that a period beginning at ``start`` reaches back over, oldest first. An unreadable time counts."""
    found = {entry["id"]: Restore(**entry) for entry in state.get(KEY) or []}
    if restore:
        found[restore.id] = restore

    def reaches(item):
        try:
            return start < datetime.fromisoformat(item.restoredAt)
        except (TypeError, ValueError):
            return True
    return [item for item in found.values() if reaches(item)]


def confirm(project, state, request, body: RestoreConfirmation, actor) -> Restore:
    """The caller holds the project's transaction and has checked the ``manage`` permission."""
    from . import access
    from .errors import ApiV2Error
    current = last(project, state)
    if current is None or current.id != body.restoreId:
        raise ApiV2Error(409, "restore_changed", "복원 기록이 바뀌었습니다. 새 복원 시각을 확인한 뒤 다시 확인하십시오.")
    if current.confirmedAt:
        return current
    value = current.model_copy(update=dict(confirmedBy=actor, confirmedAt=datetime.now(timezone.utc).isoformat()))
    state[KEY] = [*(state.get(KEY) or []), value.model_dump()]
    access.audit(state, request, "restore_confirmed", restoreId=value.id, backupAt=value.backupAt,
                 restoredAt=value.restoredAt)
    return value
