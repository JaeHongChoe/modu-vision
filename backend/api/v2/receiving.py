"""Short-lived upload controls. Completed receipts live in the project state."""

import asyncio
import threading
import time
import uuid

from backend.member_allowances import local_slot
from .errors import ApiV2Error, not_found

_lock = threading.RLock()
_slots = {}


def reserve(project):
    with _lock:
        now = time.monotonic()
        for key, slot in list(_slots.items()):
            if now - slot["created"] > 3600 and slot["stage"] in (
                "waiting",
                "stopped",
                "failed",
            ):
                _release(slot)
                del _slots[key]
        jid = uuid.uuid4().hex
        _slots[project["project_dir"], jid] = dict(created=now, stage="waiting", lease=local_slot(expires=time.time()+3600))
        return view(project, jid)


def _release(slot):
    lease = slot.pop("lease", None)
    if lease is not None:
        lease.release()


def view(project, jid):
    with _lock:
        slot = _slots.get((project["project_dir"], jid))
        if slot is None:
            return None
        stage = slot["stage"]
        state = {
            "waiting": "queued",
            "queued": "queued",
            "stopped": "stopped",
            "failed": "failed",
            "stopping": "stopping",
        }.get(stage, "running")
        return dict(
            id=jid,
            projectId=project["id"],
            kind="import",
            state=state,
            stage=stage,
            keptPhotoIds=[],
            **{"import": {"added": 0, "skipped": []}},
        )


def advance(project, jid, stage, expected):
    with _lock:
        slot = _slots.get((project["project_dir"], jid))
        if slot is None:
            raise not_found("가져오기 작업")
        if slot["stage"] in ("stopping", "stopped"):
            raise ApiV2Error(409, "import_cancelled", "사진 가져오기가 중지되었습니다.")
        if slot["stage"] != expected:
            raise ApiV2Error(
                409, "import_state", "이 작업은 이미 처리 중이거나 끝났습니다."
            )
        if expected == "waiting" and slot.get("lease"):
            slot["lease"].activate()
        slot["stage"] = stage
        if stage == "receiving":
            slot["loop"] = asyncio.get_running_loop()
            slot["signal"] = asyncio.Event()


def signal(project, jid):
    with _lock:
        return _slots[project["project_dir"], jid]["signal"]


def active(project):
    with _lock:
        return any(
            folder == project["project_dir"]
            and slot["stage"]
            in ("receiving", "queued", "indexing", "committing", "stopping")
            for (folder, _), slot in _slots.items()
        )


def cancel(project, jid):
    with _lock:
        slot = _slots.get((project["project_dir"], jid))
        if slot is None or slot["stage"] == "committing":
            return None
        if slot["stage"] == "failed":
            raise ApiV2Error(409, "job_finished", "이미 끝난 작업입니다.")
        if slot["stage"] not in ("stopped", "stopping"):
            if slot.get("signal") and slot["stage"] == "receiving":
                slot["loop"].call_soon_threadsafe(slot["signal"].set)
            if slot["stage"] == "waiting":
                _release(slot)
                slot["stage"] = "stopped"
            else:
                slot["stage"] = "stopping"
        return view(project, jid)


def finish(project, jid, success):
    with _lock:
        slot = _slots[project["project_dir"], jid]
        _release(slot)
        if success:
            del _slots[project["project_dir"], jid]
        else:
            if slot.get("signal") and slot["stage"] == "receiving":
                slot["loop"].call_soon_threadsafe(slot["signal"].set)
            slot["stage"] = (
                "stopped" if slot["stage"] in ("stopping", "stopped") else "failed"
            )
            slot.pop("loop", None)
            slot.pop("signal", None)
