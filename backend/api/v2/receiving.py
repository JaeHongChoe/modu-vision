"""Short-lived upload controls. Completed imports live in the project catalogue."""

import asyncio
from contextlib import closing, contextmanager
import json
import logging
import sqlite3
from pathlib import Path
import threading
import time
import uuid

from backend.member_allowances import local_slot
from . import read_form
from .errors import ApiV2Error, not_found

_lock = threading.RLock()
_slots = {}


INTERRUPTED = "서비스 연결이 끊겨 사진 가져오기를 완료하지 못했습니다. 저장되지 않은 파일을 다시 보내십시오."


@contextmanager
def receipts(project):
    path = Path(project["project_dir"]) / "v2" / "upload-receipts.sqlite"
    with closing(read_form.connect(path, timeout=10)) as db, db:
        db.execute("create table if not exists uploads(id text primary key, at real, paths text)")
        yield db


def remember(project, jid, paths):
    with receipts(project) as db:
        db.execute("delete from uploads where at<?", (time.time() - 7 * 86400,))
        db.execute("insert into uploads values(?,?,?)", (jid, time.time(), json.dumps(paths)))


def interrupted(project, jid):
    if not (Path(project["project_dir"]) / "v2" / "upload-receipts.sqlite").is_file():
        return None
    with receipts(project) as db:
        row = db.execute("select paths from uploads where id=?", (jid,)).fetchone()
    if not row:
        return None
    return dict(id=jid, projectId=project["id"], kind="import", state="failed", stage="interrupted",
                code="upload_interrupted", error=INTERRUPTED, keptPhotoIds=[], receivedPaths=[],
                resendPaths=json.loads(row[0]), **{"import": {"added": 0, "skipped": []}})


def reserve(project, paths=(), *, durable=False):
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
        lease = local_slot(expires=time.time()+3600)
        try:
            if durable:
                remember(project, jid, paths)
        except BaseException:
            _release({"lease": lease})  # no lease when the caller has no allowance to count against
            raise
        _slots[project["project_dir"], jid] = dict(created=now, stage="waiting", lease=lease, durable=durable)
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
        if slot.get("interrupted"):
            return interrupted(project, jid)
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


def folder_imports():
    with _lock:
        return [(project, slot["folder"]) for (project, _), slot in _slots.items()
                if slot.get("folder") and slot["stage"] not in ("stopped", "failed")]


def advance(project, jid, stage, expected, *, folder=None):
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
        if folder is not None:
            slot["folder"] = folder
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


def finish(project, jid, success, *, lost=False):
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
            if lost:
                slot["interrupted"] = True
            slot.pop("loop", None)
            slot.pop("signal", None)
    if success and slot["durable"]:
        try:
            with receipts(project) as db:
                db.execute("delete from uploads where id=?", (jid,))
        except sqlite3.Error:
            # The import is already committed. Keep the successful response if
            # the disposable recovery receipt cannot be removed immediately.
            logging.getLogger(__name__).warning("Completed upload receipt cleanup failed", exc_info=True)
