"""Project-owned inspection receipts. Inputs and per-photo commits survive a restart."""

import contextvars
import csv
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import threading
import uuid
from typing import Literal

from backend.member_allowances import charge
from .paging import Limit, Offset
from fastapi import APIRouter, Request, UploadFile, File, Query
from fastapi.responses import Response, StreamingResponse
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field
from backend.assistant.catalogue import policy
from backend.engine.job_store import UnknownJob, ledger
from . import inspection_evidence as carry
from .original_input import require_original
from . import routes, store, watch, decision_records, inspection_folders as registry
from .errors import ApiV2Error, not_found
from .inspection_contract import (
    InspectionCopy, InspectionFolders, InspectionList, InspectionPage, InspectionPhoto,
    InspectionReceipt, InspectionStatus,
)
from backend.engine.getitune_runtime import classifier
from backend.engine.getitune_detection import Detector
from backend.engine.checkpoint_paths import trusted_job_dir
from backend.api.routes_evaluation import _evaluation_class_semantics
from .verdict import normal_classes
from . import display_names
from .decision_reasons import reason_message

router = APIRouter(prefix="/projects/{project_id}")
_guard = threading.RLock()
_workers = set()
LABEL = {"OK": "합격", "NG": "불합격", "REVIEW": "재검"}
SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


@router.get("/inspection-folders", openapi_extra=policy("read"))
def inspection_folders(project_id: str, request: Request, limit: Limit = 100, offset: Offset = 0) -> InspectionFolders:
    routes._project(request)
    with registry.registry(request) as db:
        rows = db.execute("select * from folders order by name limit ? offset ?", (limit,offset)).fetchall()
    return {kind: [row["name"] for row in rows if row[kind] is not None] for kind in ("input", "output")}


def home(project):
    return store.v2_dir(project) / "inspections"


def protect_deletion(project):
    recover_staging(project)
    for p in home(project).glob("[!.]*"):
        if (p / "run.sqlite").is_file() and ledger().get(p.name).state in (
            "accepted",
            "running",
            "stopping",
        ):
            raise ApiV2Error(
                409, "inspection_active", "진행 중인 검사를 먼저 중지하십시오."
            )


def recover_staging(project):
    folder = home(project)
    if not folder.exists():
        return
    with store.project_lock(project):
        for stage in folder.glob(".*"):
            jid = stage.name[1:]
            if not re.fullmatch("[a-f0-9]{32}", jid):
                continue
            try:
                ledger().get(jid)
            except UnknownJob:
                shutil.rmtree(stage)
            else:
                stage.rename(folder / jid)


def receipt(project, jid):
    recover_staging(project)
    root = home(project) / jid
    if not re.fullmatch("[a-f0-9]{32}", jid) or root.is_symlink() or not (root / "run.sqlite").is_file():
        raise not_found("검사 작업")
    return root


@contextmanager
def connection(root):
    db = sqlite3.connect(root / "run.sqlite", timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def actor(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


def transition(jid, event):
    book = ledger()
    book.transition(jid, book.get(jid).revision, event)


def launch(request, project, root):
    with _guard:
        if root in _workers or ledger().get(root.name).state not in (
            "accepted",
            "running",
            "stopping",
        ):
            return
        _workers.add(root)
        threading.Thread(
            target=contextvars.copy_context().run,
            args=(work, request, project, root),
            daemon=True,
        ).start()


def pending_rows(request, root, recipe, db):
    options = recipe.get("watch")
    if options:
        # Created on worker entry so resumed runs receive the same additive upgrade.
        db.execute("create index if not exists pending_arrivals on arrivals(name) where done=0")
        db.execute("create index if not exists pending_photos on photos(id) where result is null")
    while True:
        if options:
            if request.app.state.inspection_shutdown.is_set() or ledger().get(root.name).state == "stopping":
                return
            if db.execute("select paused from watch_state").fetchone()[0]:
                request.app.state.inspection_shutdown.wait(.25)
                continue
            with registry.registered(request, "input", recipe["folder"]) as (_, fd):
                watch.scan(root, db, ".", options, SUFFIXES, routes.MAX_FILE_BYTES, dir_fd=fd)
        for row in db.execute("""select id from photos where result is not null and not exists
                              (select 1 from mes.decisions where id=? || '-' || photos.id)""",
                              (root.name,)).fetchall():
            decision_records.begin_run_write(db, root)
            decision_records.run_record(db, root, recipe["projectId"], recipe, row["id"])
            db.commit()
        for row in db.execute("select id,name from photos where result is null order by id").fetchall():
            if options and (request.app.state.inspection_shutdown.is_set() or
                            db.execute("select paused from watch_state").fetchone()[0]):
                break
            yield row
        if not options:
            return
        if options.get("copyTo"):
            with registry.registered(request, "output", options["copyTo"]) as (_, fd):
                copy_watch_results(root, db, fd)
        request.app.state.inspection_shutdown.wait(.25)


def copy_watch_results(root, db, output_fd):
    for row in db.execute("""select photos.* from photos join snapshots on photos.id=snapshots.pid
                             where result is not null and copied=0""").fetchall():
        item = values(row)
        facts = carry.read(db, item["id"]) or {}
        verdict = item["decision"] or item["verdict"]
        if failed(item) or facts.get("needsReview"):
            verdict = "REVIEW"
        src = root / str(item["id"])
        if src.is_file():
            label = LABEL.get(verdict, "재검")
            name = root.name + "-" + str(item["id"]) + Path(item["name"]).suffix
            with child_directory(output_fd, label) as dest:
                temporary = "." + uuid.uuid4().hex
                try:
                    copy_file(src, dest, temporary)
                    os.replace(temporary, name, src_dir_fd=dest, dst_dir_fd=dest)
                finally:
                    try:
                        os.unlink(temporary, dir_fd=dest)
                    except FileNotFoundError:
                        pass
        db.execute("update snapshots set copied=1 where pid=?", (item["id"],))
        db.commit()


def recover_watches(app):
    from backend.api.routes_project import _load_project_unfenced
    app.state.inspection_shutdown = threading.Event()
    for directory in Path(app.state.project_dir).glob("*"):
        if directory.is_symlink() or not store.is_v2_project(directory):
            continue
        if not (directory / "v2" / "inspections").is_dir():
            continue
        project = _load_project_unfenced(directory)
        request = Request(dict(type="http", app=app, headers=[], state={"scoped_project":project},
                               path_params={"project_id":project["id"]}))
        recover_staging(project)
        for root in home(project).glob("[!.]*"):
            if not (root / "run.sqlite").is_file():
                continue
            with connection(root) as db:
                if db.execute("select 1 from sqlite_master where name='watch_state'").fetchone():
                    launch(request, project, root)


def work(request, project, root):
    jid = root.name
    owner = None
    try:
        if os.name == "posix":
            import fcntl
            owner = (root / ".worker.lock").open("ab")
            try:
                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
        with _guard:
            if ledger().get(jid).state == "aborted":
                return
            if ledger().get(jid).state == "accepted":
                transition(jid, "start")
        with connection(root) as db:
            recipe = json.loads(db.execute("select spec from run").fetchone()[0])
            if recipe.pop("policyPending", False):
                recipe["policy"] = run_policy(project,recipe["modelId"],recipe["policyState"])
                if identity := recipe.pop("folderIdentity",None):
                    with registry.registered(request,"input",recipe["folder"]) as (_,fd):
                        st = os.fstat(fd)
                        if [st.st_dev,st.st_ino] != identity:
                            raise ApiV2Error(409,"folder_changed","등록한 검사 폴더가 변경되었습니다.")
                        if not _stage_photos(db, root, folder_sources(fd)):
                            raise ApiV2Error(422,"no_files","검사할 사진이 없습니다.")
                db.execute("UPDATE run SET spec=?", (json.dumps(recipe),))
                db.commit()
            kind = "ocr" if project["task"] == "text_reading" and not recipe.get("watch") else "inspection"
            routes._model(request, project, recipe["modelId"], kind=kind)
            from backend.engine.patch_runtime import load
            runtime = load(Path(project["models_dir"])/recipe["modelId"])
            identity = carry.runtime_identity(Path(project["models_dir"])/recipe["modelId"])
            from . import field_evidence
            field_config = (recipe.get("policy") or {}).get("fieldConfig")
            if field_config:
                hashes, groups, known = field_evidence.excluded_inputs(project, recipe["modelId"])
            previous = carry.history(root, recipe["createdAt"]) if recipe.get("createdAt") else {}
            db.execute("create table if not exists evidence(pid integer primary key, details text not null)")
            # Oversize inputs already have a processing error recorded during staging.
            # They can still correspond by filename to a previously rejected photo.
            for item in db.execute("""select id,name from photos where json_extract(result,'$.reason')='too_large'
                                      and not exists(select 1 from evidence where pid=photos.id)""").fetchall():
                prior = previous.get(("name", item["name"]))
                if prior:
                    facts = dict(pixels=None, fingerprint=None, regions=[], sourceRun=None, needsReview=False, blockOnUndo=False)
                    carry.inherit(facts, (prior[2], prior[3]), prior[1])
                    carry.write(db, item["id"], facts)
            db.commit()
            # Materialize only the IDs. A live SELECT cursor would hold a read
            # transaction across inference and concurrent operator decisions.
            decision_records.attach(db, root.parent.parent)
            recipe.setdefault("projectId", project["id"])
            for row in pending_rows(request, root, recipe, db):
                if ledger().get(jid).state == "stopping":
                    break
                data = None
                try:
                    if runtime is None and project["task"] == "classification":
                        runtime = classifier(
                            recipe["modelId"], Path(project["models_dir"])
                        )
                    if runtime is None and project["task"] == "detection":
                        runtime = Detector(project, recipe["modelId"])
                    data = (root / str(row["id"])).read_bytes()
                    result = routes._predict(
                        request,
                        project,
                        recipe["modelId"],
                        data,
                        row["name"],
                        policy_state=recipe["policyState"],
                        runtime=runtime,
                    )
                    if project["task"] == "classification" and result.get("prediction"):
                        from .explanations import inspection_grid
                        try:
                            grid = inspection_grid(project, recipe["modelId"], data, result["prediction"], runtime)
                            if grid is not None:
                                result["classificationCAM"] = grid
                        except Exception:
                            logging.getLogger(__name__).exception("Classification explanation unavailable")
                    override = recipe["policyState"].get("autoOkOverride")
                    if override and result.get("verdict") == "OK":
                        current = store.metadata(project)[0].get("autoOkOverride")
                        if current != override:
                            result.update(verdict="REVIEW", reason="automatic_pass_override_revoked")
                    if result.get("processingError"):
                        result.update(verdict="REVIEW", reason=result["processingError"])
                    if result.get("boxes"):
                        result["confidence"] = max(
                            b["confidence"] for b in result["boxes"]
                        )
                    if result["verdict"] is None and result[
                        "confidence"
                    ] < store.review_threshold(recipe["policyState"]):
                        result.update(verdict="REVIEW", reason="low_confidence")
                except Exception as exc:
                    result = dict(
                        verdict="REVIEW",
                        reason=getattr(exc, "code", "processing_failed"),
                        processingError=getattr(exc, "code", "processing_failed"),
                    )
                details = None
                if data:
                    try:
                        details = carry.evidence(data, recipe, result, None if failed(result) else identity)
                    except (ValueError, OSError, Image.DecompressionBombError):
                        pass
                prior = previous.get(("pixels", details["pixels"])) if details else None
                by_name = previous.get(("name", row["name"]))
                if by_name and (not prior or by_name[0] > prior[0]):
                    prior = by_name
                if prior and not details:
                    details = dict(pixels=None, fingerprint=None, regions=[], sourceRun=None,
                                   needsReview=False, blockOnUndo=False)
                decision_records.begin_run_write(db, root)
                if field_config and data and details and not failed(result) and field_evidence.score_valid(result, recipe):
                    digest = hashlib.sha256(data).hexdigest()
                    parent = str(Path(row["name"]).parent)
                    group = recipe.get("bundleId")
                    if not group and recipe.get("folder") and parent != ".":
                        group = next((part for part in reversed(Path(parent).parts) if part in groups), Path(parent).name)
                    config = field_evidence.current_controls(field_config, store.metadata(project)[0])
                    assignment = field_evidence.assign(db, config, digest, group, root.name,
                        field_evidence.fingerprint(data), not known or digest in hashes or group in groups,
                        result.get("verdict") == "OK" or held_model_good(result, recipe))
                    result["fieldAssignment"] = assignment
                    if (not assignment["suspended"] and assignment["stream"] != "audit"
                            and held_model_good(result, recipe) and not prior):
                        result.update(verdict="OK", heldModelGood=False, reason=None)
                    if assignment["stream"] == "audit" or assignment["suspended"]:
                        result.update(verdict="REVIEW", heldModelGood=bool(assignment["wouldPass"] and assignment["suspended"]), reason="field_confirmation")
                    # A random audit draw is always looked at again by a person. A held
                    # model still carries the person's earlier decision on identical
                    # evidence: that decision is not an automatic pass by the model.
                    if assignment["stream"] == "audit":
                        prior = None
                if prior:
                    _, source, old, decision, reviewer, at = prior
                    decision = carry.inherit(details, (old, decision), source)
                    if decision:
                        db.execute("update photos set decision=?,reviewer=?,reviewedAt=? where id=? and decision is null",
                                   (decision, reviewer, at, row["id"]))
                if result.get("fieldAssignment"):
                    result["fieldAssignment"]["automaticPass"] = result["verdict"] == "OK" and not (
                        details.get("needsReview") or details.get("sourceRun"))
                if details:
                    carry.write(db, row["id"], details)
                result["defectScore"] = defect_score(result, recipe)
                result["heldModelGood"] = held_model_good(result, recipe)
                if details and details.get("sourceRun"):
                    # A carried decision adds no review work to the hold.
                    result["heldModelGood"] = False
                db.execute(
                    "update photos set result=? where id=?",
                    (json.dumps(result), row["id"]),
                )
                decision_records.run_record(db, root, project["id"], recipe, row["id"], data)
                db.commit()
        if recipe.get("watch") and request.app.state.inspection_shutdown.is_set():
            return
        with _guard:
            transition(
                jid, "abort" if ledger().get(jid).state == "stopping" else "complete"
            )
    except Exception:
        logging.exception("Inspection worker failed")
        with _guard:
            transition(jid, "fail")
    finally:
        if owner:
            owner.close()
        with _guard:
            _workers.discard(root)


def start(request, project, model_id, sources, folder=None, options=None, bundle_id=None):
    from . import model_manifests
    with model_manifests.pin(project):
        return stage_run(request, project, model_id, sources, folder, options, bundle_id)


def freeze_policy(project, model_id, folder=None, *, defer=False):
    from . import field_evidence
    state, counts = store.metadata(project)
    frozen = {
        key: state.get(key)
        for key in ("review_threshold", "normal_label", "autoOkOverride","directionEnabled")
    }
    frozen.update(
        missRateTarget=state.get("missRateTarget", .05),
        fieldAuditPercent=state.get("fieldAuditPercent", field_evidence.DEFAULT_AUDIT_PERCENT),
        goodOnlyStartingMode=state.get("goodOnlyStartingMode", field_evidence.DEFAULT_GOOD_ONLY_MODE),
        secondCheckPercent=state.get("secondCheckPercent", 0),
        photos={},
        labels=sorted(set(state.get("labels", [])) | set(counts.get("labels", {})),key=str.casefold),
        normal_aliases=state.get("normal_aliases", []),
    )
    classes = frozen["labels"]
    sorting = False
    if project["task"] == "classification":
        model_root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
        sidecar = model_root / "model_meta.json" if model_root else None
        meta = (
            json.loads(sidecar.read_text(encoding="utf-8"))
            if sidecar and sidecar.is_file() and not sidecar.is_symlink()
            else {"classes": classes}
        )
        classes = meta.get("classes", classes)
        roles = _evaluation_class_semantics(meta, "classification")["roles"]
        sorting = not normal_classes(classes, store.normal_names(frozen), roles)
    return dict(
        modelId=model_id,
        holdCountRecorded=True,
        task=project["task"],
        mode="sorting" if sorting else "inspection",
        classes=classes,
        policyState=frozen,
        policy=None if defer else run_policy(project, model_id, frozen),
        createdAt=datetime.now(timezone.utc).isoformat(),
        folder=folder,
    )


def _stage_photos(db, stage, sources):
    total = 0
    for i, (name, stream) in enumerate(sources, 1):
        if i > 5000:
            raise ApiV2Error(413, "too_large", "검사 묶음이 너무 큽니다.")
        size = 0
        with (stage / str(i)).open("wb") as dest:
            while chunk := stream.read(1024 * 1024):
                total += len(chunk)
                size += len(chunk)
                if total > 4 * 1024**3:
                    raise ApiV2Error(
                        413, "too_large", "검사 묶음이 너무 큽니다."
                    )
                dest.write(chunk)
        try:
            with Image.open(stage / str(i)) as image:
                require_original(image)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass  # Retain the existing unreadable-file review path.
        result = (
            json.dumps(dict(verdict="REVIEW", reason="too_large", processingError="too_large"))
            if size > routes.MAX_FILE_BYTES
            else None
        )
        db.execute(
            "insert into photos(id,name,result) values(?,?,?)",
            (i, name, result),
        )
    return total


def stage_run(request, project, model_id, sources, folder=None, options=None, bundle_id=None):
    # Text-reading projects support explicit batch reading through the folder/upload adapter.
    kind = "ocr" if project["task"] == "text_reading" and not options else "inspection"
    routes._model(request, project, model_id, kind=kind)
    spec = freeze_policy(project, model_id, folder, defer=True)
    if bundle_id:
        spec["bundleId"] = bundle_id
    spec["policyPending"] = True
    if sources is None:
        with registry.registered(request, "input",folder) as (_,fd):
            st = os.fstat(fd)
            spec["folderIdentity"] = [st.st_dev,st.st_ino]
    if options:
        spec["watch"] = options
    spec.update(displayName=display_names.run_name(spec),
                modelDisplayName=display_names.model_reference(project, model_id, entry=_model_entry(project, model_id)))
    jid = uuid.uuid4().hex
    root = home(project) / jid
    stage = root.with_name(".receiving-" + jid)
    stage.mkdir(parents=True)
    try:
        with connection(stage) as db:
            db.execute("create table run(spec text)")
            db.execute("insert into run values (?)", (json.dumps(spec),))
            db.execute(
                "create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)"
            )
            from . import inspection_counts
            inspection_counts.initialize(db)
            total = _stage_photos(db,stage,sources or ())
            if options:
                watch.initialize(db)
            elif sources is not None and not total and not db.execute("select 1 from photos").fetchone():
                raise ApiV2Error(422, "no_files", "사진을 선택하십시오.")
        with store.project_lock(project):
            published = root.with_name("." + jid)
            stage.rename(published)
            ledger().submit(
                dict(
                    workspace_id="local",
                    project_id=project["id"],
                    actor_id=actor(request),
                    mode="local",
                ),
                project["project_dir"],
                "inspection",
                spec,
                job_id=jid,
            )
            published.rename(root)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    launch(request, project, root)
    return dict(id=jid, mode=spec["mode"], modelId=model_id, displayName=spec["displayName"],
                modelDisplayName=spec["modelDisplayName"])


@router.post(
    "/models/{model_id}/inspections/upload",
    status_code=202,
    response_model=InspectionReceipt,
    openapi_extra=policy("upload", upload="files"),
)
def inspect_uploaded(
    project_id: str,
    model_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    bundleId: str | None = Query(default=None, min_length=1, max_length=128),
):
    charge(request, files)
    return start(
        request,
        routes._project(request),
        model_id,
        ((Path(f.filename or "photo").name, f.file) for f in files), bundle_id=bundleId,
    )


class Folder(BaseModel):
    folder: str
    bundleId: str | None = Field(default=None, min_length=1, max_length=128)


def folder_sources(root_fd):
    for directory, _, names, fd in os.fwalk(".", follow_symlinks=False, dir_fd=root_fd):
        for name in sorted(names):
            if Path(name).suffix.lower() not in SUFFIXES:
                continue
            try:
                handle = os.open(
                    name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
                )
            except OSError:
                continue
            with os.fdopen(handle, "rb") as stream:
                if stat.S_ISREG(os.fstat(handle).st_mode):
                    yield str(Path(directory) / name), stream


@router.post(
    "/models/{model_id}/inspections/folder",
    status_code=202,
    response_model=InspectionReceipt,
    openapi_extra=policy("write", Folder),
)
def inspect_folder(project_id: str, model_id: str, request: Request, body: Folder):
    project = routes._project(request)
    return start(request, project, model_id, None, folder=body.folder, bundle_id=body.bundleId)


@router.post("/models/{model_id}/inspections/watch", status_code=202, response_model=InspectionReceipt,
             openapi_extra=policy("destructive", watch.Watch))
def start_watch(project_id: str, model_id: str, request: Request, body: watch.Watch):
    project = routes._project(request)
    # Hold the registry transaction until the watch is present in the job ledger.
    with registry.registry(request) as db:
        with registry.registered(request, "input", body.folder, db=db) as (source, _):
            if body.copyTo:
                with registry.registered(request, "output", body.copyTo, db=db) as (dest, _):
                    registry.overlap(source, dest)
        return start(request, project, model_id, (), body.folder, body.model_dump())


@router.post("/inspections/{jid}/watch/{action}", responses={200: {"model": InspectionStatus}},
             openapi_extra=policy("destructive"))
def watch_control(project_id: str, jid: str, action: Literal["pause", "resume"], request: Request):
    root = context(request, jid)
    with connection(root) as db:
        if not db.execute("select 1 from sqlite_master where name='watch_state'").fetchone():
            raise ApiV2Error(409, "not_watching", "폴더 감시 작업을 선택하십시오.")
        if ledger().get(jid).state not in ("accepted", "running"):
            raise ApiV2Error(409, "job_finished", "종료되는 감시 작업은 변경할 수 없습니다.")
        db.execute("update watch_state set paused=?", (action == "pause",))
    return status(root, project=routes._project(request))


def context(request, jid):
    project = routes._project(request)
    root = receipt(project, jid)
    launch(request, project, root)
    return root


def failed(item):
    return bool(item.get("processingError") or item.get("reason") in {
        "processing_failed", "unreadable", "too_large", "engine_error", "model_evidence_unavailable"
    })


def defect_score(item, spec):
    if failed(item) or spec.get("mode") == "sorting":
        return None
    task = spec.get("task")
    score = item.get("score")
    if task == "anomaly" or task is None and "score" in item and "regions" in item:
        return score if type(score) in (float, int) and 0 <= score <= 1 else None
    normal = (spec.get("policy") or {}).get("normalLabel")
    prediction, confidence = item.get("prediction"), item.get("confidence")
    if task in (None, "classification") and normal and prediction and type(confidence) in (float, int) and 0 <= confidence <= 1:
        return 1-confidence if prediction == normal else confidence
    return None


def held_model_good(item, spec):
    if item.get("verdict") != "REVIEW" or failed(item):
        return False
    if "heldModelGood" in item:
        return item["heldModelGood"]
    if item.get("reason") in {"automatic_pass_suspended", "automatic_pass_override_revoked",
                              "unverified_empty_detection", "learned_enhancement_requires_review"}:
        return True
    policy = spec.get("policy") or {}
    if not policy.get("automaticPassSuspended"):
        return False
    if item.get("verdictAtThreshold") == "OK":
        return True
    threshold = policy.get("reviewThreshold")
    if threshold is None or defect_score(item, spec) is None:
        return False
    if item.get("prediction"):
        return item["prediction"] == policy.get("normalLabel") and item["confidence"] >= threshold
    return "score" in item and item["score"] < threshold


def values(row):
    item = dict(row)
    result = json.loads(item.pop("result"))
    item.update(result)
    if failed(item):
        item["verdict"] = "REVIEW"
        # Historical accepts of failed photos remain in the stored projection
        # and audit history, but are never emitted as accepted results.
        if item["decision"] != "NG":
            item.update(decision=None, reviewer=None, reviewedAt=None)
    return item


def category(item, mode):
    return item["decision"] or (
        item["prediction"]
        if mode == "sorting" and item["verdict"] is None
        else item["verdict"]
    )


def run_policy(project, model_id, state):
    try:
        return policy_view(project, model_id, state)
    except (ApiV2Error, OSError, ValueError, KeyError, RuntimeError):
        logging.getLogger(__name__).warning("Inspection model policy is unavailable", exc_info=True)
        return None


def policy_view(project, model_id, state):
    from . import segmentation

    entry = store.job_entry(project, model_id)
    if entry.get("searchId") and "jobs" not in state:
        state["jobs"] = {model_id: {"searchId": entry["searchId"]}}
    task = project["task"]
    if entry.get("enhancementFit"):
        raise ApiV2Error(422, "derived_image", "복원 모델은 사진 판정에 사용할 수 없습니다.")
    threshold = store.review_threshold(state)
    defect_threshold = None
    suspended = None
    normal = store.normal_label(state)
    model_root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
    facts = {}
    if model_root and (model_root / "patch.onnx").is_file():
        from .patch_family import read
        meta = read(model_root, "model_meta.json")
        threshold = meta["threshold"]
        normal = next(iter(meta.get("normalClasses") or []), normal)
        suspended = True
    elif task == "text_reading":
        from .ocr_family import read
        threshold = read(project, model_id)["threshold"]
        suspended = threshold is None
    elif task == "anomaly":
        _, _, facts = routes._anomaly_data(project, model_id, state)
        threshold = facts["threshold"]
        normal = "good"
        suspended = bool(facts["reason"] and not facts["autoOkOverride"])
        state["autoOkOverride"] = facts["autoOkOverride"]
    elif task == "segmentation":
        facts = segmentation.results(project, model_id, policy_state=state)
        suspended = not facts["passEvidence"]["allowAutomaticPass"]
    elif task == "detection":
        from .localization_gate import policy
        evaluation = Detector(project, model_id).saved_evaluation()
        facts = policy(project, model_id, state, evaluation.get("perClass", {}))
        suspended = facts["reviewAllNormal"]
    elif task == "classification":
        model = classifier(model_id, Path(project["models_dir"]))
        if model:
            roles = _evaluation_class_semantics(model.metadata, "classification")["roles"]
            normal_names = normal_classes(model.metadata["classes"], store.normal_names(state), roles)
            if len(normal_names) == 1:
                normal = next(iter(normal_names))
            if normal_names:
                suspended, defect_threshold = False, threshold
        facts = routes._field_policy(project, model_id, model, state)
        if facts:
            threshold = facts["effectiveThreshold"]
            defect_threshold = facts["effectiveDefectThreshold"]
            suspended = facts["reviewAllNormal"]

    spec = entry.get("enhancement")
    if spec:
        from backend.engine.enhancement_runtime import LEARNED
        if spec["method"] in LEARNED:
            suspended = True
    return dict(**({"fieldConfig":facts["fieldConfig"]} if facts and facts.get("fieldConfig") and not spec else {}),
                **({"enhancement": spec} if spec else {}),
                reviewThreshold=threshold, defectThreshold=defect_threshold,
                normalLabel=normal, automaticPassSuspended=suspended,
                modelCreatedAt=routes._iso(round(entry["created_at"] * 1_000_000_000)),
                autoOkOverride=state.get("autoOkOverride") if task in ("classification", "anomaly") else None)


def policy_revision(jid, spec):
    return hashlib.sha256(json.dumps([jid, spec], sort_keys=True).encode()).hexdigest()


def _model_entry(project, model_id):
    try:
        return store.job_entry(project, model_id)
    except ApiV2Error as exc:
        if exc.code != "not_found":
            raise
        return {}


def status(root, *, project=None, model_entries=None):
    # The worker commits per-photo results and evidence before publishing its
    # terminal ledger state. Observe that state before opening the snapshot.
    state = ledger().get(root.name).state
    from . import inspection_counts
    inspection_counts.ensure(root)
    with connection(root) as db:
        db.execute("begin")
        recipe = json.loads(db.execute("select spec from run").fetchone()[0])
        recipe["policyRevision"] = policy_revision(root.name, recipe)
        recipe.pop("policyState", None)
        recipe.setdefault("createdAt", None)
        recipe.setdefault("folder", None)
        recipe.setdefault("policy", None)
        recipe.setdefault("classes", [])
        held = (recipe["policy"] or {}).get("automaticPassSuspended")
        recipe["automaticPassHeld"] = held
        recorded = recipe.pop("holdCountRecorded", False)
        if recorded:
            recipe["heldGoodReviewCount"] = db.execute("""SELECT count(*) FROM photos
                WHERE json_extract(result,'$.heldModelGood')=1""").fetchone()[0]
        elif held:
            recipe["heldGoodReviewCount"] = sum(held_model_good(json.loads(raw), recipe) for (raw,) in
                                                db.execute("SELECT result FROM photos WHERE result IS NOT NULL"))
        else:
            recipe["heldGoodReviewCount"] = 0 if held is False else None
        recipe["uploadedCount"] = None
        total, blocked, buckets = inspection_counts.read(db)
        if recipe["createdAt"] and recipe["folder"] is None:
            recipe["uploadedCount"] = total
        paused = False
        if recipe.get("watch"):
            paused = db.execute("select paused from watch_state").fetchone()[0]
            arrivals = db.execute("SELECT count(*) FROM arrivals WHERE done=0").fetchone()[0]
            recipe["queueLength"] = arrivals + total - sum(r["n"] for r in buckets)
        counts = {}
        review_count = 0
        for row in buckets:
            bucket, pending, n = row["bucket"], row["pending"], row["n"]
            if pending:
                review_count += n
            if recipe["mode"] != "sorting" or not pending:
                counts[bucket] = counts.get(bucket, 0) + n
    if not recipe.get("displayName"):
        recipe["displayName"] = display_names.run_name(recipe)
    if project and (not recipe.get("modelDisplayName") or model_entries is not None):
        model_id = recipe["modelId"]
        entry = model_entries.get(model_id) if model_entries is not None else _model_entry(project, model_id)
        if entry:
            recipe["modelDisplayName"] = display_names.model_reference(project, model_id, entry=entry)
    recipe.setdefault("modelDisplayName", "학습 모델")
    return dict(
        id=root.name,
        needsReviewCount=blocked,
        state="paused" if paused and state == "running" else "needs_review" if blocked and state == "completed" else state,
        total=total,
        processed=sum(r["n"] for r in buckets),
        reviewCount=review_count,
        counts=counts,
        **recipe,
    )


@router.get("/inspections", responses={200: {"model": InspectionList}}, openapi_extra=policy("read"))
def list_inspections(project_id: str, request: Request,
                     archive: Literal["available", "active", "archived", "deleted", "all"] = "available",
                     modelId: str | None = None, limit: Limit = 100, offset: Offset = 0):
    project = routes._project(request)
    recover_staging(project)
    from . import photo_pages

    with photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
    archives = state.get("archivedInspections", {})
    items = []
    remaining = offset
    with ledger()._connect() as jobs:
        for jid, in jobs.execute(
            """select id from jobs where kind='inspection' and project_key=?
               and (? is null or json_extract(spec_json,'$.modelId')=?)
               order by created_ns desc,id desc""", (project["project_dir"],modelId,modelId)
        ):
            info = archives.get(jid, {})
            category = "deleted" if info.get("deletedAt") else "archived" if info else "active"
            if archive != "all" and archive != category and not (archive == "available" and category != "deleted"):
                continue
            root = home(project) / jid
            if category == "deleted":
                if "summary" not in info:
                    continue
            elif root.is_symlink() or not (root / "run.sqlite").is_file():
                continue
            if remaining:
                remaining -= 1
                continue
            try:
                summary = info["summary"] if category == "deleted" else status(context(request, jid), project=project)
            except (ApiV2Error, sqlite3.OperationalError):
                if (root / "run.sqlite").is_file():
                    raise
                continue
            items.append(dict(summary, archivedAt=info.get("at"), deletedAt=info.get("deletedAt")))
            if len(items) == limit:
                break
    return {"items": items}


@router.get("/inspections/{jid}", responses={200: {"model": InspectionStatus}}, openapi_extra=policy("read"))
def inspection_status(project_id: str, jid: str, request: Request):
    return status(context(request, jid), project=routes._project(request))


@router.post("/inspections/{jid}/cancel", responses={200: {"model": InspectionStatus}}, openapi_extra=policy("destructive"))
def cancel_inspection(project_id: str, jid: str, request: Request):
    root = context(request, jid)
    with _guard:
        state = ledger().get(jid).state
        if state == "accepted":
            transition(jid, "abort")
        elif state == "running":
            transition(jid, "stop")
    return status(root, project=routes._project(request))


@router.get("/inspections/{jid}/rows", responses={200: {"model": InspectionPage}}, openapi_extra=policy("read"), name="inspection_rows")
@router.get("/inspections/{jid}/photos", responses={200: {"model": InspectionPage}}, openapi_extra=policy("read"))
def inspection_results(
    project_id: str,
    jid: str,
    request: Request,
    verdict: str | None = None,
    order: Literal["id", "defect"] = "id",
    after: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    root = context(request, jid)
    from . import inspection_counts
    inspection_counts.ensure(root)
    with connection(root) as db:
        db.execute("BEGIN")
        spec = json.loads(db.execute("SELECT spec FROM run").fetchone()[0])
        if order == "defect":
            # The cursor names the final photo, including when several photos share a score.
            ranked = "coalesce(-json_extract(result,'$.defectScore'), -2)"
            if not spec.get("holdCountRecorded"):
                db.create_function("suspicion", 1, lambda raw: defect_score(json.loads(raw), spec), deterministic=True)
                ranked = "coalesce(-suspicion(result), -2)"
            anchor = (-3, 0)
            if after:
                anchor = db.execute(f"SELECT {ranked}, id FROM photos WHERE id=? AND result IS NOT NULL",
                                    (after,)).fetchone()
                if anchor is None:
                    raise ApiV2Error(422, "invalid_cursor", "검사 사진 번호를 확인하십시오.")
            rows = db.execute(f"""SELECT * FROM photos WHERE result IS NOT NULL AND ({ranked}, id) > (?,?)
                AND (? IS NULL OR json_extract(result,'$.verdict')=? OR (?='REVIEW' AND id IN
                (SELECT pid FROM evidence WHERE json_extract(details,'$.needsReview')=1)))
                ORDER BY {ranked}, id LIMIT ?""", (*anchor, verdict, verdict, verdict, limit+1)).fetchall()
            return dict(items=[photo_view(db, root, project_id, values(row), spec) for row in rows[:limit]],
                        nextCursor=rows[limit-1]["id"] if len(rows)>limit else None)
        if verdict is None:
            ids = [r[0] for r in db.execute("SELECT id FROM photos WHERE result IS NOT NULL AND id>? ORDER BY id LIMIT ?",
                                             (after,limit+1))]
        else:
            ids = [r[0] for r in db.execute("""SELECT id FROM photos WHERE result IS NOT NULL
                       AND json_extract(result,'$.verdict')=? AND id>? ORDER BY id LIMIT ?""", (verdict,after,limit+1))]
            if verdict == "REVIEW":
                blocked = db.execute("""SELECT e.pid FROM evidence e JOIN photos p ON p.id=e.pid
                        WHERE json_extract(e.details,'$.needsReview')=1 AND e.pid>? AND p.result IS NOT NULL
                        ORDER BY e.pid LIMIT ?""", (after,limit+1))
                ids = sorted(set(ids).union(r[0] for r in blocked))[:limit+1]
        rows = db.execute("SELECT * FROM photos WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
                          (json.dumps(ids),)).fetchall()
        return dict(
            items=[photo_view(db, root, project_id, values(r), spec) for r in rows[:limit]],
            nextCursor=rows[limit - 1]["id"] if len(rows) > limit else None,
        )


def photo(db, pid):
    row = db.execute(
        "select * from photos where id=? and result is not null", (pid,)
    ).fetchone()
    if not row:
        raise not_found("검사 사진")
    return values(row)


def decision_revision(db, item):
    exists = db.execute("select 1 from sqlite_master where name='decisions'").fetchone()
    n = db.execute("select max(revision) from decisions where pid=?", (item["id"],)).fetchone()[0] if exists else None
    return n if n is not None else int(db.execute("select decision from photos where id=?", (item["id"],)).fetchone()[0] is not None)


def photo_view(db, root, project_id, item, spec=None):
    if spec is None:
        spec = json.loads(db.execute("SELECT spec FROM run").fetchone()[0])
    item["defectScore"] = defect_score(item, spec)
    url = f"/api/v2/projects/{project_id}/inspections/{root.name}/photos/{item['id']}/image"
    if item.get("classificationCAM"):
        from .explanations import LABEL
        item = {**item, "heatmapLabel": LABEL, "heatmapUrl": url + "?size=2048&overlay=true"}
    item = {k: v for k, v in item.items() if k not in {"denseScoreMap", "scoreMap", "heatmapOverlay", "classificationCAM"}
            and not (k == "overlayUrl" and str(v).startswith("data:"))}
    if "candidates" in item:
        item["heatmapUrl"] = url + "?size=2048&overlay=true"
    details = carry.read(db, item["id"]) or {}
    code = decision_records.inspection_reason(item, details)
    return dict(item, reasonCode=code, reasonMessage=reason_message(code) if code else None, needsReview=details.get("needsReview", False), decisionSourceRun=details.get("sourceRun"),
                evidenceHash=details.get("fingerprint"), regionDecisions=details.get("regions", []),
                decisionRevision=decision_revision(db, item),
                thumbnailUrl=url + "?size=256", previewUrl=url + "?size=2048",
                overlayPreviewUrl=url + "?size=2048&overlay=true")


@router.get(
    "/inspections/{jid}/photos/{pid}/image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    openapi_extra=policy("read"),
)
def inspection_image(
    project_id: str, jid: str, pid: int, request: Request, overlay: bool = False, size: int = Query(2048, ge=32, le=2560)
):
    root = context(request, jid)
    with connection(root) as db:
        item = photo(db, pid)
    if item.get("reason") == "too_large":
        raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.")
    from .image_cache import cached
    key = f"inspection-v2/{project_id}/{jid}/{pid}-{size}-{int(overlay)}.jpg"
    return Response(cached(key, lambda: render_image(root, item, size, overlay)),
                    media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


def render_image(root, item, size, overlay):
    try:
        with Image.open(root / str(item["id"])) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
    except (ValueError, OSError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.")
    width, height = image.size
    image.thumbnail((size, size))
    sx, sy = image.width / width, image.height / height
    if overlay:
        overlay_url = item.get("overlayUrl") or item.get("heatmapUrl") or ""
        if "candidates" not in item and overlay_url.startswith("/api/v2/") and re.fullmatch("[a-f0-9]{64}", overlay_url.rsplit("/", 1)[-1]):
            from .image_cache import mask_path
            model = item["modelId"]
            path = mask_path(root.parents[1], model, overlay_url.rsplit("/", 1)[-1])
            if path.is_file() and not path.is_symlink():
                with Image.open(path) as mask:
                    layer = mask.resize(image.size, Image.Resampling.NEAREST)
                    image.paste(layer, mask=layer)
        if dense:=item.get("denseScoreMap"):
            import base64
            from backend.engine.dense_patch import tint
            with Image.open(io.BytesIO(base64.b64decode(dense["png"]))) as grid:
                tint(image, grid, width, height, dense["cellSize"])
        elif item.get("scoreMap"):
            from backend.engine.patch_inspection import tint_heatmap
            tint_heatmap(image, item["scoreMap"], width, height)
        if grid := item.get("classificationCAM"):
            from backend.engine.class_activation import tint
            image = tint(image, grid)
        draw = ImageDraw.Draw(image)
        for box in item.get("boxes", []) + item.get("regions", []):
            if box.get("rotated"):
                from backend.engine.oriented_geometry import RotatedBox
                points = RotatedBox(**box["rotated"]).corners()
                draw.polygon([(x*sx,y*sy) for x,y in points],outline="red",width=3)
                continue
            x, y = box["x"], box["y"]
            draw.rectangle((x*sx, y*sy, (x + box["w"])*sx, (y + box["h"])*sy), outline="red", width=3)
    output = io.BytesIO()
    image.save(output, "JPEG", quality=92)
    return output.getvalue()


class Review(BaseModel):
    override: bool = False
    decision: str
    revision: int | None = Field(default=None, ge=0)
    policyRevision: str | None = None


def change_decision(request, project_id, jid, pid, decision, revision, expected_policy, override=False):
    root = context(request, jid)
    with connection(root) as db:
        decision_records.begin_run_write(db, root)
        row = photo(db, pid)
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        if expected_policy is not None and expected_policy != policy_revision(jid, spec):
            raise ApiV2Error(409, "policy_changed", "검사 기준이 변경되었습니다. 다시 확인하십시오.")
        current = decision_revision(db, row)
        if (revision is None and current > 1) or (revision is not None and revision != current):
            raise ApiV2Error(409, "revision_conflict", "최신 검사 결과를 다시 확인하십시오.")
        previous = db.execute("select decision from photos where id=?", (pid,)).fetchone()[0]
        if decision is None and previous is None:
            raise ApiV2Error(409, "no_decision", "되돌릴 확정 판정이 없습니다.")
        details = carry.read(db, pid)
        editable = details and (details["needsReview"] or details["sourceRun"])
        if decision is not None:
            if not editable and not override and (row["verdict"] != "REVIEW" or previous is not None):
                raise ApiV2Error(409, "already_decided", "재검 대기 중인 사진만 확정할 수 있습니다.")
            allowed = spec["classes"] if spec["mode"] == "sorting" else ["OK", "NG"]
            if decision not in allowed:
                raise ApiV2Error(422, "invalid_decision", "판정 값을 확인하십시오.")
            legacy_error = row.get("reason") and set(row) <= {
                "id", "name", "decision", "reviewer", "reviewedAt", "verdict", "reason"
            }
            if (failed(row) or legacy_error) and (decision == "OK" or spec["mode"] == "sorting"):
                raise ApiV2Error(422, "processing_failed", "처리하지 못한 사진은 합격으로 확정할 수 없습니다.")
        db.execute("""create table if not exists decisions(
            pid integer, revision integer, event text, previous text, decision text,
            actor text, at text, primary key(pid, revision))""")
        if current == 1 and previous is not None:
            reviewer, reviewed_at = db.execute("select reviewer,reviewedAt from photos where id=?", (pid,)).fetchone()
            db.execute("insert or ignore into decisions values(?,?,?,?,?,?,?)",
                       (pid, 1, "decision", None, previous, reviewer, reviewed_at))
        user, at = actor(request), datetime.now(timezone.utc).isoformat()
        db.execute("insert into decisions values(?,?,?,?,?,?,?)",
                   (pid, current + 1, "undo" if decision is None else "decision",
                    previous, decision, user, at))
        db.execute("update photos set decision=?,reviewer=?,reviewedAt=? where id=?",
                   (decision, user if decision is not None else None,
                    at if decision is not None else None, pid))
        if details:
            db.execute("create table if not exists decision_evidence(pid integer, revision integer, fingerprint text, primary key(pid,revision))")
            db.execute("insert into decision_evidence values(?,?,?)", (pid, current + 1, details["fingerprint"]))
            details.update(sourceRun=None, needsReview=details["blockOnUndo"] if decision is None else False)
            carry.write(db, pid, details)
        field_state = store.metadata(routes._project(request))[0] if row.get("fieldAssignment") else None
        decision_records.run_record(db, root, project_id, spec, pid, field_state=field_state)
        return photo_view(db, root, project_id, photo(db, pid))


class RegionDecision(BaseModel):
    decision: Literal["confirm", "dismiss"]
    evidenceHash: str = Field(pattern="^[0-9a-f]{64}$")


@router.put("/inspections/{jid}/photos/{pid}/regions/{index}/decision", responses={200: {"model": InspectionPhoto}},
            openapi_extra=policy("write", RegionDecision))
def review_region(project_id: str, jid: str, pid: int, index: int, request: Request, body: RegionDecision):
    root = context(request, jid)
    with connection(root) as db:
        decision_records.begin_run_write(db, root)
        item = photo(db, pid)
        details = carry.read(db, pid)
        if not details or not details["fingerprint"] or not 0 <= index < len(details["regions"]):
            raise not_found("검사 영역")
        region = details["regions"][index]
        if region["evidenceHash"] != body.evidenceHash:
            raise ApiV2Error(409, "evidence_changed", "검사 영역이 변경되었습니다.")
        region.update(decision=body.decision, sourceRun=None, reviewer=actor(request),
                      reviewedAt=datetime.now(timezone.utc).isoformat())
        carry.write(db, pid, details)
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        decision_records.run_record(db, root, project_id, spec, pid)
        return photo_view(db, root, project_id, item)


@router.post(
    "/inspections/{jid}/photos/{pid}/decision", responses={200: {"model": InspectionPhoto}}, openapi_extra=policy("write", Review)
)
def review_inspection(project_id: str, jid: str, pid: int, request: Request, body: Review):
    if (body.revision is None) != (body.policyRevision is None):
        raise ApiV2Error(422, "invalid_request", "행과 검사 기준의 리비전을 함께 보내십시오.")
    if body.override and body.revision is None:
        raise ApiV2Error(422, "invalid_request", "번복 시 현재 리비전이 필요합니다.")
    return change_decision(request, project_id, jid, pid, body.decision, body.revision, body.policyRevision, body.override)


@router.delete("/inspections/{jid}/photos/{pid}/decision", responses={200: {"model": InspectionPhoto}}, openapi_extra=policy("write"))
def undo_inspection(project_id: str, jid: str, pid: int, request: Request,
                    revision: int = Query(ge=1), policyRevision: str = Query(min_length=64, max_length=64)):
    return change_decision(request, project_id, jid, pid, None, revision, policyRevision)


@router.get("/inspections/{jid}/results.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
            openapi_extra=policy("read"))
def inspection_csv(project_id: str, jid: str, request: Request):
    root = context(request, jid)
    from .access import person_formatter
    return StreamingResponse(csv_chunks(root, person_formatter(request)), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{jid}.csv"'})


def csv_chunks(root, person=lambda value: value):
    out = io.StringIO(newline="")
    columns = [
        "id",
        "name",
        "prediction",
        "confidence",
        "score",
        "verdict",
        "reason",
        "decision",
        "reviewer",
        "reviewedAt",
    ]
    writer = csv.writer(out)
    writer.writerow(columns)
    yield out.getvalue().encode("utf-8-sig")
    # StreamingResponse advances the iterator serially in its thread pool. Keep one
    # SQLite snapshot while sending bounded chunks even if consecutive threads differ.
    with closing(sqlite3.connect((root/"run.sqlite").resolve().as_uri()+"?mode=ro",
                                 uri=True, check_same_thread=False, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        cursor = db.execute("SELECT * FROM photos WHERE result IS NOT NULL ORDER BY id")
        while batch := cursor.fetchmany(256):
            out.seek(0)
            out.truncate()
            for row in batch:
                item = values(row)
                item["reviewer"] = person(item.get("reviewer"))
                cells = [item.get(k) for k in columns]
                writer.writerow(["'" + v if isinstance(v,str) and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                                 else v for v in cells])
            yield out.getvalue().encode("utf-8")


@router.post("/inspections/{jid}/copy", response_model=InspectionCopy, openapi_extra=policy("destructive", Folder))
def copy_inspection(project_id: str, jid: str, request: Request, body: Folder):
    root = context(request, jid)
    if ledger().get(jid).state not in ("completed", "aborted"):
        raise ApiV2Error(409, "run_active", "검사가 끝난 뒤 복사하십시오.")
    if status(root)["needsReviewCount"]:
        raise ApiV2Error(409, "needs_review", "재검토가 필요한 사진을 확인하십시오.")
    with registry.registered(request, "output", body.folder) as (_, fd):
        return sorted_copy(root, jid, body.folder, fd)


@contextmanager
def child_directory(parent_fd, name):
    try:
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
    except FileExistsError:
        pass
    child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
    try:
        yield child
    finally:
        os.close(child)


def copy_file(source, dest_fd, name):
    with source.open("rb") as stream:
        handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dest_fd)
        with os.fdopen(handle, "wb") as output:
            shutil.copyfileobj(stream, output)


def sorted_copy(root, jid, folder, parent_fd):
    snapshot = jid + "-" + uuid.uuid4().hex
    stage = "." + snapshot
    try:
        with child_directory(parent_fd, stage) as stage_fd, connection(root) as db:
            mode = json.loads(db.execute("select spec from run").fetchone()[0])["mode"]
            for row in db.execute("select * from photos where result is not null"):
                item = values(row)
                key = category(item, mode)
                label = (
                    LABEL[key]
                    if mode == "inspection"
                    or (item["verdict"] == "REVIEW" and item["decision"] is None)
                    else key
                )
                if (
                    label in ("", ".", "..")
                    or Path(label).name != label
                    or "\\" in label
                ):
                    raise ApiV2Error(
                        422,
                        "invalid_class_folder",
                        "폴더 이름으로 사용할 수 없는 클래스입니다.",
                    )
                if (
                    mode == "sorting"
                    and label.startswith("재검")
                    and (item["decision"] or item["verdict"] is None)
                ):
                    label = "재검-" + label
                src = root / str(item["id"])
                if src.exists():
                    with child_directory(stage_fd, label) as dest:
                        copy_file(src, dest, str(item["id"]) + "-" + Path(item["name"]).name)
        os.rename(stage, snapshot, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
    finally:
        shutil.rmtree(stage, dir_fd=parent_fd, ignore_errors=True)
    return dict(folder=folder, snapshot=snapshot)
