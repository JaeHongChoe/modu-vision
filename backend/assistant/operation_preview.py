"""Local-only approval details for starting, controlling, copying and retiring inspections."""

import json
import math
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from pydantic import ValidationError

from . import own_page, records_preparing

FOLDERS = {"start_watch", "inspect_folder", "copy_inspection"}
RETIRE = {"archive_inspection", "delete_inspection"}
RUNS = {"watch_control", "cancel_inspection", "copy_inspection"} | RETIRE
OPERATIONS = FOLDERS | RUNS
FOLDER = "서버 폴더를 확인할 수 없습니다. 등록 이름과 읽기·쓰기 권한을 확인하십시오."
AMBIGUOUS_FOLDER = "서버 폴더를 이름으로 구별할 수 없습니다. 관리자에게 이름 변경을 요청하십시오."
UNAVAILABLE = "검사 대상이나 요청한 작업을 확인할 수 없습니다. 검사 목록에서 대상과 상태를 확인하십시오."
CHANGED = "폴더나 검사 상태가 바뀌어 실행하지 않았습니다. 최신 정보를 확인한 뒤 다시 요청하십시오."
NOT_ACTIVE = "현재 운영 모델로만 실시간 검사를 시작할 수 있습니다. 운영 현황에서 모델을 확인하십시오."
BUSY = "이 입력 폴더를 사용하는 실시간 검사가 이미 있습니다. 검사 목록에서 진행 상태를 확인하십시오."
REVIEW = "재검토가 필요한 사진을 확인한 뒤에 판정별로 복사할 수 있습니다."
INCOMPLETE = "처리한 사진 수와 복사한 사진 수가 다릅니다. 검사 원본과 판정별 복사 폴더를 대조하십시오."


ARCHIVE_FIRST = "검사 기록을 먼저 보관하십시오."
DELETED = "이미 삭제한 검사입니다. 작업을 실행하지 않았습니다."


ERRORS = {
    DELETED: "assistant_inspection_deleted",
    ARCHIVE_FIRST: "assistant_archive_first",
    FOLDER: "assistant_folder_unavailable",
    AMBIGUOUS_FOLDER: "assistant_folder_ambiguous",
    UNAVAILABLE: "assistant_operation_unavailable",
    CHANGED: "assistant_operation_changed",
    NOT_ACTIVE: "assistant_watch_model",
    BUSY: "assistant_watch_busy",
    REVIEW: "assistant_copy_review",
    INCOMPLETE: "assistant_copy_incomplete",
}


def _require(ok, detail=UNAVAILABLE):
    if not ok:
        raise HTTPException(412 if detail == CHANGED else 422, detail)


def _readable(value):
    return isinstance(value, str) and value.strip() and not re.search(
        r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", value
    )


def request_operation(name, target, body):
    from backend.api.v2.inspection import Folder
    from backend.api.v2.watch import Watch

    if name in RUNS:
        _require(isinstance(target["jid"], str) and re.fullmatch("[a-f0-9]{32}", target["jid"]))
    if name == "watch_control":
        _require(target["action"] in ("pause", "resume"))
    if name not in FOLDERS:
        _require(not body)
        return {}
    if name in ("inspect_folder", "start_watch"):
        _require(isinstance(target["model_id"], str) and re.fullmatch("[a-zA-Z0-9_-]{1,100}", target["model_id"]))
    schema = Watch if name == "start_watch" else Folder
    _require(body.keys() <= schema.model_fields.keys())
    try:
        fields = schema.model_validate(body, strict=True).model_dump(exclude_none=True)
    except (ValidationError, OverflowError):
        raise HTTPException(422, UNAVAILABLE) from None
    for key in ("folder", "copyTo", "temporaryPattern", "bundleId"):
        if key in fields:
            _require(_readable(fields[key]))
    if name == "start_watch":
        _require(math.isfinite(fields["quietSeconds"]))
    if name == "copy_inspection":
        _require("bundleId" not in fields)  # Only a new inspection can set a bundle.
    return fields


def _directories(request, name, target):
    """Read the two approved directories, then their registrations. Never emit paths."""
    from backend.api.v2 import inspection_folders as folders
    from backend.api.v2.folder_labels import FolderLabels
    from backend.api.v2.errors import ApiV2Error

    inputs = target["folder"] if name != "copy_inspection" else None
    outputs = target.get("copyTo") if inputs else target["folder"]
    info, paths = {}, {}
    try:
        with ExitStack() as stack:
            opened = []
            wanted = [(kind, folder) for kind, folder in (("input", inputs), ("output", outputs)) if folder]
            for at, (kind, folder) in enumerate(wanted):
                # Held from before the folder is opened: a release waits for this look, or was there first.
                paths[kind], fd = stack.enter_context(folders.registered(
                    request, kind, folder, reserve=wanted[at + 1:],
                    use=dict(project=None, watch=False, checking=True, limit=folders.LOOK_LIMIT)))
                opened.append((kind, folder, fd))
            # A registration that changed since then no longer matches the opened directory at the approval.
            db = stack.enter_context(folders.registry(request))
            labels = FolderLabels(db)
            for kind, folder, fd in opened:
                row = db.execute("select * from folders where name=?", (folder,)).fetchone()
                _require(row is not None, FOLDER)
                issues = labels.issues(row)
                _require("name" not in issues and (kind == "input" or "outputName" not in issues), AMBIGUOUS_FOLDER)
                info[kind + "Revision"] = folders.directory_revision(row, kind, fd)
                if kind == "output" and row["outputName"] is not None:
                    _require(_readable(row["outputName"]), FOLDER)
                    info["outputName"] = row["outputName"]
            if inputs and outputs:
                folders.overlap(paths["input"], paths["output"])
            if name == "start_watch":
                from backend.api.v2.operations_status import expected_interval
                from backend.engine.job_store import ledger

                if "expectedIntervalSeconds" not in target:
                    info["defaultIntervalSeconds"] = expected_interval()
                project_root = Path(request.app.state.project_dir).resolve()
                for job in ledger().active("inspection"):
                    if Path(job["project_key"]).resolve().parent != project_root:
                        continue
                    spec = json.loads(job["spec_json"])
                    _require(not spec.get("watch") or spec.get("folder") != inputs, BUSY)
    except (OSError, ApiV2Error):
        raise HTTPException(422, FOLDER) from None
    return info


def _holds_passes(project, jid):
    """Does the inspection hold a reject that cannot be linked to its picture? Every other pass of the project waits
    while it is there, and no longer once the inspection is deleted (``pass_stops``, ``unlinked_reject``)."""
    from backend.api.v2 import decision_records, store

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return False
    with decision_records.connection(directory) as db:
        return db.execute("select 1 from mes.unlinked_words where run=?", (jid,)).fetchone() is not None


def _run(project, user, name, target, state):
    from backend.api.v2 import access, held_now, inspection
    from backend.engine.job_store import ledger

    jid = target["jid"]
    archive = state.get("archivedInspections", {}).get(jid)
    _require(not (archive and archive.get("deletedAt")), DELETED)
    root = inspection.receipt(project, jid)
    # With what holds a pass from outside the inspection, so the card says the numbers of the page.
    status = inspection.status(root, check_state=state, held_passes=held_now.read(project, state))
    watch = status.get("watch")
    running = ledger().get(jid).state in ("accepted", "running")
    if name == "watch_control":
        _require(watch and running)
        if target["action"] == "pause":
            _require(status["state"] in ("accepted", "running"))
        else:
            _require(status["state"] in ("paused", "failed"))
    elif name == "cancel_inspection":
        if watch:
            access.require_action(access.role(state, user), "manage")
        _require(running)
    elif name == "copy_inspection":
        _require(status["needsReviewCount"] <= status.get("undecidableReviewCount", 0), REVIEW)
        _require(status["state"] in ("completed", "aborted"))
    else:
        _require(status["state"] in ("completed", "aborted", "failed", "needs_review") and not running)
        if name == "delete_inspection":
            _require(archive, ARCHIVE_FIRST)
            from backend.api.v2 import lifecycle, pass_releases
            from backend.api.v2.errors import ApiV2Error

            if _holds_passes(project, jid):
                raise own_page.unlinked_deletion()
            try:
                found = lifecycle.deletion_releases(project, jid, state)
            except ApiV2Error as exc:
                if exc.code in (pass_releases.UNSURE, pass_releases.MANY):
                    raise own_page.releases(name, target, many=exc.code == pass_releases.MANY) from None
                raise
            if found and found["total"]:
                raise own_page.releases(name, target, found)
        else:
            _require(not archive)
    _require(_readable(status["displayName"]) and _readable(status["modelId"]))
    _require(_readable(status["folder"]) or (not watch and status["folder"] is None))
    # The stored display name uses server time. Also send the original timestamp to match the inspection screen.
    info = {key: status[key] for key in ("displayName", "createdAt", "folder", "modelId", "policyRevision", "state")}
    info.update(watch=bool(watch), archived=bool(archive), trial=bool(status.get("trial")))
    if watch and status["state"] == "failed":
        info.update(stopReason=status.get("stopReason"))
    if name == "watch_control" and target["action"] == "resume":
        info.update(stopNumber=status["stopNumber"], stopReason=status.get("stopReason"))
    if watch and watch.get("copyTo"):
        _require(_readable(watch["copyTo"]))
        info["copyTo"] = watch["copyTo"]
    # The work count of a running input changes between frames. Never present it as a final total.
    if name not in ("cancel_inspection", "watch_control"):
        info.update({key: status[key] for key in ("total", "processed", "reviewCount", "needsReviewCount")})
        if status.get("undecidableReviewCount"):
            info["undecidableReviewCount"] = status["undecidableReviewCount"]
        with inspection.connection(root) as db:
            db.execute("begin")
            tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
            info["decisions"] = (db.execute("select count(*) from decisions").fetchone()[0]
                                 if "decisions" in tables else 0)
            info["regionDecisions"] = (db.execute("select count(*) from region_decisions").fetchone()[0]
                                       if "region_decisions" in tables else 0)
    return info


def operation_preview(core, user, name, target):
    from backend.api.v2 import access, store
    from backend.api.v2.errors import ApiV2Error

    request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(target["project_id"], request)
    try:
        from backend.api.v2 import carried
        carried.require_ready(project)  # as every route of the project: not during the check after an upgrade
        state = store.metadata(project)[0]
        access.require_action(access.role(state, user), access.ROUTES[name])
        if name == "revoke_inference_key":
            from backend.api.v2 import line_keys

            return line_keys.review(core.state.project_dir, target["project_id"], target["kid"])
        if name == "start_watch":
            _require("designationHistory" in state and target["model_id"] == state.get("activeModelId"), NOT_ACTIVE)
        info = {}
        if name in RUNS:
            info["inspection"] = _run(project, user, name, target, state)
        if name in FOLDERS:
            info.update(_directories(request, name, target))
        return info
    except ApiV2Error as exc:
        records_preparing.refused(exc.status, exc.code)
        if exc.status == 404:
            raise HTTPException(422, UNAVAILABLE) from None
        raise HTTPException(exc.status, exc.message) from None


@contextmanager
def guard_retirement(name, target, revision):
    """The photo and region decision journals advance independently of the project revision."""
    if name not in RETIRE:
        yield
        return
    from backend.api.v2 import approval_revision, store
    from backend.api.v2.errors import ApiV2Error

    def check(project, state):
        try:
            if (project.get("id") == target["project_id"] and approval_revision.revision(state) == revision
                    and _run(project, None, name, target, state) == target["inspection"]):
                return
        except HTTPException:
            pass
        raise ApiV2Error(412, "revision_changed", CHANGED)

    token = store.check_before_update.set(check)
    try:
        yield
    finally:
        store.check_before_update.reset(token)


@contextmanager
def guard_folders(name, target):
    if name not in FOLDERS and name != "import_labels_folder":
        yield
        return
    from backend.api.v2.inspection_folders import approved_folders

    if not target or (name == "import_labels_folder" and not target.get("inputRevision")):
        raise HTTPException(412, CHANGED)
    revisions = {kind: target[kind + "Revision"] for kind in ("input", "output") if kind + "Revision" in target}
    token = approved_folders.set(revisions)
    try:
        yield
    finally:
        approved_folders.reset(token)
