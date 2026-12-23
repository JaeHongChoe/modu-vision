"""A queue entry can wait on an earlier training job, even after that job left the active list."""
from hashlib import sha256
import json
import math
import re
import stat
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend.engine.checkpoint_paths import is_job_id
from backend.engine.global_store_paths import resolve_store_path
from backend.engine.job_state import ACTIVE, TERMINAL
from backend.engine.job_store import UnknownJob, ledger
from backend.engine.shared_scheduler import shared_leases
from backend.team_upgrade_precheck import readable_review
from . import store
from .errors import ApiV2Error, not_found, storage_full


DeviceScope = Literal["indexed", "entire", "group", "identified", "unknown"]


class QueueReservation(BaseModel):
    jobId: str
    projectId: str
    projectName: str
    gpuIndex: int | None
    deviceScope: DeviceScope
    state: Literal["active", "remote", "unverified", "ready"]
    revision: str


class QueueReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    confirm: StrictBool
    reason: str = Field(min_length=3, max_length=500, pattern=r"^[^\p{Cc}\p{Cf}]+$")
    revision: str = Field(pattern="^[a-f0-9]{64}$")


class QueueReleaseResult(BaseModel):
    jobId: str
    released: bool
    outcomeRecorded: bool


def registered_owner(request, pid, workspace, key, mode, registry_root, project_dir, *, allow_path_key=False):
    """Scope by registered key. Inspection and report jobs use the local project's directory as that key."""
    registry = request.app.state.context_registry
    root = Path(request.app.state.project_dir).resolve()
    try:
        project = registry.local_project(pid, request)
        directory = Path(project["project_dir"])
        if directory.is_symlink() or directory.resolve().parent != root or not store.is_v2_project(directory):
            return None
        if registry_root and Path(registry_root).resolve() != root:
            return None
        if project_dir and Path(project_dir).resolve() != directory.resolve():
            return None
        context = registry.context(project, getattr(request.state, "team_actor", None))
        if workspace == context.workspace_id and key == registry.project_key(context):
            return project
        # Directory keys are read-only here and never authorize changes to reservations.
        if allow_path_key and workspace == mode == "local" and key == str(directory.resolve()):
            return project
    except (HTTPException, ValueError, KeyError, FileNotFoundError):
        return None
    except OSError as exc:
        if storage_full(exc, root):
            raise
    return None


def scope_device_holders(request, leases, devices):
    """Expose occupancy even when a reservation belongs to another project or workspace."""
    import sqlite3
    from .access import visible

    actor = getattr(request.state, "team_actor", None)
    held = {job for device in devices for job in device["heldBy"]}
    projects = {}
    for lease in leases:
        job = lease["job_id"]
        if job not in held or not isinstance(job, str) or lease["host"] != "local-compute" or lease.get("remote"):
            continue
        try:
            row = ledger().record(job)
            if lease.get("project_id") not in (None, "", row["project_id"]):
                continue
            project = registered_owner(request, row["project_id"], row["workspace_id"], row["project_key"],
                                       row["mode"], row["registry_root"], row["project_dir"], allow_path_key=True)
            if project and (not actor or actor["administrator"] or visible(project, actor)):
                projects[job] = project["id"]
        except (KeyError, TypeError, ValueError, HTTPException, ApiV2Error):
            continue
        except (OSError, sqlite3.DatabaseError) as exc:
            if storage_full(exc, request.app.state.project_dir):
                raise
    for device in devices:
        ids = device["heldBy"]
        device["heldByProjects"] = {job: projects[job] for job in ids if job in projects}
        device["heldBy"] = [job if job in projects else "" for job in ids]


def _owner(request, row):
    return registered_owner(request, row["project_id"], row["workspace_id"], row["project_key"], row["mode"],
                            row["registry_root"], row["project_dir"])


def _worker_journal(run, index, job_id):
    """A crash can split a journal update across the two locations. Never pick an owner in a conflict."""
    fields = ("job_id", "owner_pid", "owner_created_at", "owner_command_sha256", "owner_token",
              "owner_session", "owner_username", "owner_boot_id", "lease_owner", "lease_path",
              "output_dir", "spec_path", "spec_sha256", "protocol_version")
    journal, identity = None, None
    for path in (run / "local_job.json", index / (job_id + ".json")):
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                return None
            current = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        if not isinstance(current, dict):
            return None
        fingerprint = sha256(json.dumps({k: current[k] for k in fields if k in current},
                                        sort_keys=True, allow_nan=False).encode()).hexdigest()
        if identity and fingerprint != identity:
            return None
        journal, identity = current, fingerprint
    return (journal, identity) if journal else None


def gpu_index(selector):
    if isinstance(selector, str) and 0 < len(selector) <= 9 and selector.isascii() and selector.isdecimal():
        return int(selector)
    return None


def _device_scope(selector) -> DeviceScope:
    # Report the extent of the reservation without sending hardware identifiers to the client.
    if selector in (None, "", "all"):
        return "entire"
    if not isinstance(selector, str) or len(selector) > 16384:
        return "unknown"
    parts = selector.split(",")
    if not all(gpu_index(part) is not None or
               re.fullmatch(r"(?:GPU|MIG)-[A-Za-z0-9][A-Za-z0-9/-]{0,127}", part)
               for part in parts):
        return "unknown"
    if len(parts) > 1:
        return "group"
    return "indexed" if gpu_index(selector) is not None else "identified"


def _state(row, lease, project, scope):
    from backend.api import routes_training as training
    from backend.engine.local_training_worker import _index, _liveness

    manager = training.training_job_manager
    job_id = row["id"]
    if lease["remote"] or lease["host"] != "local-compute":
        return "remote", None
    if row["state"] in ACTIVE:
        return "active", None
    if row["state"] not in TERMINAL or scope == "unknown":
        return "unverified", None
    try:
        saved = training._ledger_job_record(row, row["state"], "")
        record = manager.get_job(job_id)
        if saved.remote_profile_id or (record and record.remote_profile_id):
            return "remote", None
        if record is None:
            if row["state"] not in training._LEDGER_READBACK_STATES:
                return "unverified", None
            record = saved
        if record.status in ACTIVE or record.status in {"cancelling", "started"}:
            return "active", None
        if record.status not in TERMINAL | {"cancelled", "canceled", "stopped"}:
            return "unverified", None
        models = Path(project["models_dir"])
        run = models / job_id
        if (models.is_symlink() or run.is_symlink() or (run / "local_job.json").is_symlink()
                or _index().is_symlink() or (_index() / f"{job_id}.json").is_symlink()
                or models.resolve() != Path(project["project_dir"]).resolve() / "models"
                or Path(saved.output_dir).resolve() != run.resolve()
                or Path(record.output_dir).resolve() != run.resolve()):
            return "unverified", None
        if lease["fence"] is not None:
            attempts = ledger().attempts(job_id)
            if not attempts or attempts[-1]["fencing_token"] != lease["fence"]:
                return "unverified", None
        verified = _worker_journal(run, _index(), job_id)
        if not verified:
            return "unverified", None
        journal, identity = verified
        pid = journal.get("owner_pid")
        created = journal.get("owner_created_at")
        if (journal.get("job_id") != job_id or type(pid) is not int or pid <= 0
                or type(created) not in (int, float) or not math.isfinite(created) or created <= 0
                or ("lease_owner" in journal and journal["lease_owner"] != lease["owner"])
                or ("lease_path" in journal and resolve_store_path(journal["lease_path"]).resolve()
                    != manager._leases.path.resolve())
                or ("output_dir" in journal and Path(journal["output_dir"]).resolve() != run.resolve())):
            return "unverified", None
        alive = _liveness(journal)
    except OSError as exc:
        if storage_full(exc, project["project_dir"]):
            raise
        return "unverified", None
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError, RecursionError):
        return "unverified", None
    state = "ready" if alive is False else "active" if alive is True else "unverified"
    return state, identity


def _view(request, lease, *, confirmation_recorded=False):
    if not is_job_id(lease["job_id"]):
        return None
    try:
        row = ledger().record(lease["job_id"])
    except UnknownJob:
        return None
    if (row["kind"] not in {"training", "specialist_training"}
            or lease["project_id"] not in (None, "", row["project_id"])):
        return None
    project = _owner(request, row)
    if project is None:
        return None
    scope = _device_scope(lease["selector"])
    state, evidence = _state(row, lease, project, scope)
    # Bind the confirmation to the exact lease and ledger state. Host, account and path stay on the server.
    # SQLite can contain a damaged binary selector in a text column. Such a lease stays held.
    fields = {k: {"binary": sha256(v).hexdigest()} if isinstance(v, bytes) else v for k, v in lease.items()}
    # The shared confirmation recorder advances the job revision by exactly one before release.
    revision_seen = row["revision"] - int(confirmation_recorded)
    identity = [row["project_key"], revision_seen, state, fields, evidence]
    revision = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return QueueReservation(jobId=row["id"], projectId=project["id"], projectName=project["name"],
                            gpuIndex=gpu_index(lease["selector"]), deviceScope=scope, state=state, revision=revision)


def reservations(request, leases):
    with leases.connect() as db:
        held = [dict(row) for row in db.execute("SELECT * FROM leases WHERE uncertain=1 ORDER BY job_id")]
    return [item for lease in held if (item := _view(request, lease)) is not None]


def _changed():
    return ApiV2Error(409, "reservation_changed", "확인한 예약이 바뀌었습니다. 대기열에서 다시 확인하십시오.")


def release(request: Request, project_id: str, job_id: str, body: QueueReleaseRequest):
    from backend.api import routes_training as training

    if not body.confirm:
        raise ApiV2Error(422, "invalid_request", "학습 종료와 장치 사용 여부를 확인하십시오.")
    if not readable_review(body.reason) or "\u2028" in body.reason or "\u2029" in body.reason:
        raise ApiV2Error(422, "invalid_request", "확인 근거를 읽을 수 있는 문자로 한 줄에 입력하십시오.")
    leases = shared_leases()
    if leases.path != training.training_job_manager._leases.path:
        raise ApiV2Error(409, "reservation_held", "장치 예약 저장소가 바뀌었습니다. 설치 관리자에게 알리십시오.")
    with leases.connect() as db:
        row = db.execute("SELECT * FROM leases WHERE job_id=? AND uncertain=1", (job_id,)).fetchone()
    if row is None:
        raise _changed()
    item = _view(request, dict(row))
    if item is None or item.projectId != project_id:
        raise not_found("장치 예약")
    if item.revision != body.revision:
        raise _changed()
    if item.state != "ready":
        raise ApiV2Error(409, "reservation_held", "이전 학습의 종료를 확인하지 못해 장치 예약을 유지합니다.")
    actor = getattr(request.state, "team_actor", None)
    if actor:
        # Team v2 uses team_actor, whereas the shared recorder reads project_context.actor_id.
        # Bind only the authenticated actor and keep the path's existing workspace and project scope.
        state = dict(request.scope["state"])
        state["project_context"] = request.state.project_context.model_copy(update={"actor_id": actor["id"]})
        state["account_user"] = actor
        request = Request({**request.scope, "state": state})
    confirmation = training.ReservationReleaseRequest(job_id=job_id, reason=body.reason, confirm=True, fence=row["fence"])

    def still_current():
        reviewed = _view(request, dict(row), confirmation_recorded=True)
        return reviewed == item

    try:
        # Retain the training manager's per-job lock, process recheck, confirmation and outcome events.
        # At the last step, also require the exact lease and exit evidence the administrator reviewed.
        with leases.reviewed_reservation(row, still_current):
            result = training.confirm_reservation_release(confirmation, request)
    except HTTPException as exc:
        if exc.__cause__ and storage_full(exc.__cause__, request.app.state.project_dir):
            # A failed confirmation write leaves the reservation held. Let the shared handler explain why.
            raise exc.__cause__ from None
        if exc.status_code == 404:
            raise not_found("장치 예약") from None
        if exc.status_code == 409:
            raise ApiV2Error(409, "reservation_held",
                             "종료 여부나 확인 기록을 검증하지 못했습니다. 대기열과 작업 기록을 확인하십시오.") from None
        raise ApiV2Error(503, "reservation_unavailable",
                         "예약 해제 결과를 확인하지 못했습니다. 대기열과 작업 기록을 확인하십시오.") from None
    return QueueReleaseResult(jobId=job_id, released=result["released"], outcomeRecorded=result["outcome_recorded"])
