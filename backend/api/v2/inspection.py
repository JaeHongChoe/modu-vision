"""Project-owned inspection receipts. Inputs and per-photo commits survive a restart."""

from collections import Counter
from concurrent.futures import Future
import contextvars
import csv
from contextlib import ExitStack, closing, contextmanager, nullcontext, suppress
from dataclasses import replace
from datetime import datetime, timezone
from functools import partial
import errno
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
from tempfile import SpooledTemporaryFile, TemporaryDirectory
import threading
import time
import uuid
from typing import Annotated, Literal

from backend import release_gate
from backend.member_allowances import charge
from . import record_wait, one_press
from .paging import Limit, Offset
from fastapi import APIRouter, Request, UploadFile, File, Query
from fastapi.responses import Response, StreamingResponse
from fastapi.concurrency import run_in_threadpool
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException
from starlette.requests import ClientDisconnect
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field, StringConstraints
from pydantic.json_schema import SkipJsonSchema
from backend.assistant.catalogue import policy
from backend.engine.job_store import UnknownJob, ledger
from . import carried, copy_verdict, doubted_values, inspection_counts, inspection_evidence as carry, live_copies, localization_gate, opinions, pass_releases, pass_stops, photo_history, read_form, review_claims, review_counts, shown, verdicts
from .original_input import INPUT_GUIDANCE, require_original
from .watch_intake import FileChanged, signature
from . import anomaly, calibration, designation, field_evidence, label_names, missed_evidence, model_kind, model_version, pass_invariant, routes, store, watch, decision_records, inspection_folders as registry, unstarted
from . import copy_records, evaluation_jobs, inspection_writes, watch_journal, watch_progress, watch_timing
from .inspection_writes import InspectionStopped
from .errors import ApiV2Error, NotKnownYet, not_found
from .inspection_contract import (
    InspectionCopy, InspectionFolders, InspectionList, InspectionPage, InspectionPhoto,
    InspectionReceipt, InspectionStatus, UnjudgedPhotos,
)
from backend.engine.getitune_runtime import classifier
from backend.engine.getitune_detection import Detector
from backend.engine.checkpoint_paths import trusted_job_dir
from backend.api.routes_evaluation import _evaluation_class_semantics
from . import first_figures, folder_facts, model_description, release_answers
from .verdict import one_good_class, own_good_class, project_normal_classes
from . import display_names, restored_passes
from . import inspection_region, leaving, line_stops, seen_values, smallest_defect, stored_values
from .decision_reasons import SOURCE_WAITING, before_the_source, never_opens, reason_message

router = APIRouter(prefix="/projects/{project_id}")
router.include_router(smallest_defect.router)
_guard = threading.RLock()
_workers = set()
_later = set()  # inspections whose worker is started again after a while (launch_later)
_unread = set()  # inspections whose worker could not own them or read their settings
UNREAD_MESSAGE = "검사 기록을 열 수 없어 10초마다 다시 시도합니다. 서버 디스크의 상태와 쓰기 권한을 확인하십시오."
LABEL = {"OK": "합격", "NG": "불합격", "REVIEW": "재검"}
SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


@router.get("/inspection-folders", response_model_exclude_unset=True, openapi_extra=policy("read"))
def inspection_folders(project_id: str, request: Request, limit: Limit = 100, offset: Offset = 0) -> InspectionFolders:
    project = routes._project(request)
    with registry.registry(request) as db:
        rows = db.execute("select * from folders order by name limit ? offset ?", (limit,offset)).fetchall()
    holds = folder_facts.output_holds(request, rows)   # asked now, together with the input folders
    answer = dict(
        inputMarks={row["name"]: registry.folder_mark(row, "input") for row in rows if row["input"] is not None},
        outputMarks={row["name"]: registry.folder_mark(row, "output") for row in rows if row["output"] is not None},
        input=[row["name"] for row in rows if row["input"] is not None],
        output=[row["name"] for row in rows if row["output"] is not None],
        outputNames={row["name"]: row["outputName"] for row in rows if row["output"] and row["outputName"]},
        inputs=folder_facts.inputs(request, project, rows),
    )
    return dict(answer, outputHolds=held) if (held := holds()) else answer


@router.get("/inspection-folders/photos", openapi_extra=policy("read"))
def inspection_folder_photos(project_id: str, request: Request, folder: str,
                             folderMark: str | None = None) -> folder_facts.InspectionInputPhotos:
    routes._project(request)
    return folder_facts.count_photos(request, folder, SUFFIXES, folderMark)


def home(project):
    return store.v2_dir(project) / "inspections"


class UnlinkedInspection(ApiV2Error):
    def __init__(self):
        super().__init__(409, "inspection_history_unavailable",
                         "이 설치의 작업 기록과 맞지 않는 검사입니다. 서버 관리자가 같은 시점의 프로젝트와 사용자 데이터 폴더를 확인해야 합니다.")


_listed_job = contextvars.ContextVar("listed_job", default=None)


@contextmanager
def listed_jobs():
    """One reader for the list, without an open cursor or a snapshot between inspections."""
    with ExitStack() as stack:
        book = db = None
        owner = threading.get_ident()

        def read(jid):
            nonlocal book, db
            if owner != threading.get_ident():
                return ledger().record(jid)
            if db is None:
                book = ledger()
                db = stack.enter_context(book._connect())
            return dict(book._job(db, jid))

        token = _listed_job.set(read)
        try:
            yield
        finally:
            owner = None  # a copied context must not use a closed connection
            _listed_job.reset(token)


def registered_job(project, jid):
    """A copied receipt must never launch, stop or change a job in another workspace."""
    try:
        read = _listed_job.get()
        job = read(jid) if read else ledger().record(jid)
    except UnknownJob:
        raise UnlinkedInspection() from None
    if job["kind"] != "inspection" or job["project_key"] != str(project["project_dir"]):
        raise UnlinkedInspection()
    return job


def protect_deletion(project):
    recover_staging(project)
    for p in home(project).glob("[!.]*"):
        if (store.run_file(p) or unstarted.does_not_open(p)) and registered_job(project, p.name)["state"] in (
            "accepted",
            "running",
            "stopping",
        ):
            raise ApiV2Error(
                409, "inspection_active", "진행 중인 검사를 먼저 중지하십시오."
            )


def recover_staging(project):
    if read_form.active():
        return   # an intake that was cut off is settled when the project is opened, not by someone who only looks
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


def deleted_run_ids(state):
    return {run for run, entry in state.get("archivedInspections", {}).items() if entry.get("deletedAt")}


def deleted_run_files_remain(project, jid):
    """A deletion receipt is durable before file cleanup. A missing folder is the only complete state."""
    root = home(project) / jid
    if root.parent.is_symlink() or not re.fullmatch("[a-f0-9]{32}", jid):
        return True
    try:
        root.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def ensure_run_available(project, jid, archives=None):
    if archives is None:
        if not (store.v2_dir(project) / "catalog.sqlite").is_file():
            return
        archives = store.metadata(project)[0].get("archivedInspections", {})
    if archives.get(jid, {}).get("deletedAt"):
        raise not_found("검사 작업")


def receipt(project, jid, *, archives=None, read_only=False):
    read_only = read_only or read_form.active()
    if not re.fullmatch("[a-f0-9]{32}", jid):
        raise not_found("검사 작업")
    ensure_run_available(project, jid, archives)
    root = home(project) / jid
    # Published runs are read directly. A reviewer's next tile must not queue behind
    # an unrelated, durable decision commit just to check for unpublished runs.
    # Missing receipts and project-wide lists still recover staging under the lock.
    if not read_only and not root.exists():
        recover_staging(project)
    if root.is_symlink() or not store.run_file(root):
        unstarted.require_opening(root)
        raise not_found("검사 작업")
    # A repeated decision in this inspection whose basis has changed is returned before anything reads it.
    if read_only:
        if carried.pending_in(root):
            raise ApiV2Error(503, "decision_change_pending", "바뀐 판정을 반영한 뒤 다시 시도하십시오.")
    else:
        carried.require_returned(project, jid)
    return root


@contextmanager
def connection(root, *, timeout=None):
    if read_form.active():
        # An older file is read from a private copy after the same check that a write would make first.
        with read_form.shaped(root / "run.sqlite", inspection_counts.shaped,
                              lambda db: inspection_counts.shape(db, root),
                              timeout=record_wait.seconds(root.parent.parent, timeout or 30)) as db:
            db.row_factory = sqlite3.Row
            yield db.seal()
        return
    db = sqlite3.connect(root / "run.sqlite", timeout=record_wait.seconds(root.parent.parent, timeout or 30),
                         factory=record_wait.Ledger)
    db.row_factory = sqlite3.Row
    try:
        with decision_records.run_connection(db):
            yield db
    finally:
        db.close()


@contextmanager
def preview_connection(root):
    """The run's file as it is; nothing in it can change through this connection."""
    with closing(read_form.open_file(root / "run.sqlite")) as db:
        db.row_factory = sqlite3.Row
        yield db.seal()


def after_decision(project):
    """The decision is durable. Repeats of it in other inspections now return to review, and a live copy of
    a withdrawn pass leaves the pass folder.

    Called without the project lock: neither an inspection that is busy nor an output folder that does not
    answer may hold up the next decision. The repeats are already marked as review in the decision's own
    transaction and none is read before it is returned, so the request does not wait for their inspection
    files: those are corrected in the background. Whatever cannot be done at once is on record and is tried
    again (carried.follow_up), so nothing here fails the request whose decision is already saved."""
    try:
        carried.flush(project, wait=False)
        live_copies.settle(project)
    except Exception:
        logging.getLogger(__name__).exception("Follow-up of a saved decision is left to the retry")


@contextmanager
def store_busy():
    """A decision that cannot get the stores in time is refused as a whole, with a reason the screen can show."""
    try:
        yield
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc) and "busy" not in str(exc):
            raise
        raise ApiV2Error(503, "decision_store_busy",
                         "판정 기록이 사용 중이라 저장하지 못했습니다. 잠시 뒤 다시 시도하십시오.") from exc


@contextmanager
def review_write(project, root):
    if pass_releases.only_asked():   # nothing is stored, and nothing follows it
        with pass_releases.trial(project, root) as db:
            yield db
        return
    try:
        with store_busy(), store.project_lock(project):
            ensure_run_available(project, root.name)
            with connection(root) as db:
                decision_records.begin_run_write(db, root)
                carried.require_compared(project)
                yield db
    finally:
        after_decision(project)


def actor(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


def transition(jid, event):
    book = ledger()
    book.transition(jid, book.get(jid).revision, event)


def launch(request, project, root):
    if read_form.active():
        return
    with _guard:
        if root in _workers or (state := registered_job(project, root.name)["state"]) not in (
            "accepted",
            "running",
            "stopping",
        ):
            return
        if state != "stopping" and (exc := unstarted.does_not_open(root)):   # a stop stays open by itself (``unread``)
            unstarted.inspection_unreadable(project, root.name, exc)   # the follow-up loop resumes it when the file is back
            return
        _workers.add(root)
        try:
            threading.Thread(
                target=evaluation_jobs.behind_the_page().run,
                args=(work, request, project, root),
                daemon=True,
            ).start()
        except RuntimeError:
            _workers.discard(root)
            raise


def watch_schema(db):
    db.execute("""create table if not exists watch_models(
               seq integer primary key, last_photo integer, at text, previous_spec text, model text)""")
    db.execute("create table if not exists watch_error(message text)")


def watch_error(db):
    if db.execute("select 1 from sqlite_master where name='watch_error'").fetchone():
        row = db.execute("select message from watch_error").fetchone()
        return row[0] if row else None
    return None


def photo_recipe(db, spec, pid):
    if spec.get("watch") and db.execute("select 1 from sqlite_master where name='watch_models'").fetchone():
        row = db.execute("select previous_spec from watch_models where last_photo>=? order by seq limit 1",
                         (pid,)).fetchone()
        if row:
            return stored_values.recipe(json.loads(row[0]))
    return stored_values.recipe(spec)


def photo_recipes(db, spec):
    """``photo_recipe`` for many photos: the superseded recipes are read once, for the whole file or page."""
    changes = []
    if spec.get("watch") and db.execute("select 1 from sqlite_master where name='watch_models'").fetchone():
        changes = [(last, stored_values.recipe(json.loads(raw))) for last, raw in
                   db.execute("select last_photo, previous_spec from watch_models order by seq")]
    return lambda pid: next((previous for last, previous in changes if last >= pid), spec)


def _bad_intervals(db, spec):
    """Only settings are read again. Results were checked by inspection_counts.ensure."""
    start = 1
    if spec.get("watch") and db.execute("SELECT 1 FROM sqlite_master WHERE name='watch_models'").fetchone():
        for last, raw in db.execute("SELECT last_photo, previous_spec FROM watch_models ORDER BY seq"):
            if stored_values.recipe(json.loads(raw)).bad:
                yield start, last
            start = last + 1
    if stored_values.marks(spec):
        yield start, 2**63 - 1


def uses_model(root, model_id):
    """Check the live policy and every superseded one in the same receipt snapshot."""
    with connection(root) as db:
        db.execute("begin")
        spec = stored_values.run_spec(db)
        if spec["modelId"] == model_id:
            return True
        if not spec.get("watch") or not db.execute("select 1 from sqlite_master where name='watch_models'").fetchone():
            return False
        return any(stored_values.recipe(json.loads(raw))["modelId"] == model_id for raw, in
                   db.execute("select previous_spec from watch_models"))


def watch_designation(state):
    history = designation.history(state)
    return state.get("activeModelId"), len(history)


def crossed_designation(state, recipe):
    model, revision = watch_designation(state)
    history = designation.history(state)
    admitted = recipe.get("designationRevision")
    if admitted is None:
        admitted = sum(row["at"] <= (recipe.get("createdAt") or "") for row in history)
    return (model, revision) != (recipe["modelId"], admitted)


def crossed_normal_role(state, recipe):
    """Check the revision too, so switching the good role back cannot clear an in-flight hold."""
    return (recipe.get("task") == "classification" and
            (recipe.get("policyState") or {}).get("normalRevision", 0) != state.get("normalRevision", 0))


def crossed_good_classes(state, recipe):
    """A rename changes no number: does another class of the model count as good now than when the policy was frozen? Not
    asked of a pass that was given (``pass_stops``): the model gave it by the class that it learned as good."""
    frozen = recipe.get("policyState") or {}
    if recipe.get("task") != "classification" or not frozen.get("normal_label") or not state.get("normal_label"):
        return False   # a role that was set or ended has a number of its own
    classes = recipe.get("classes") or ()
    then = project_normal_classes(classes, dict(frozen, photos={}))
    return then != project_normal_classes(classes, state)


def crossed_pass_rule(state, recipe):
    return (recipe.get("mode") != "sorting" and
            (recipe.get("policyState") or {}).get("passRuleRevision", 0) != state.get("passRuleRevision", 0))


def crossed_learned_labels(state, recipe):
    """Did a defect label that the model never learned come to a photo, or go from the last one, since the policy was frozen
    (``label_added_after_training``)? A label that only got another name is the same label by the log: it costs nothing."""
    from .classification_gate import unlearned_defect
    spatial = recipe.get("task") in ("detection", "segmentation")
    if not spatial and (recipe.get("task") != "classification" or recipe.get("mode") == "sorting"):
        return False
    classes = recipe.get("classes") or ()
    return unlearned_defect(recipe.get("policyState") or {}, classes, spatial=spatial) != unlearned_defect(
        state, classes, spatial=spatial)


def watch_policy_changed(state, recipe):
    return (crossed_learned_labels(state, recipe) or crossed_designation(state, recipe) or crossed_normal_role(state, recipe)
            or crossed_good_classes(state, recipe) or crossed_pass_rule(state, recipe) or inspection_region.moved(recipe, state))


def open_runtime(project, model):
    """The engine of a model, before its files are bound to it (``model_files.bind``)."""
    from backend.engine.patch_runtime import load
    root = Path(project["models_dir"]) / model
    model_description.require(project, model)
    runtime = load(root)
    if runtime is None and project["task"] == "classification":
        runtime = classifier(model, Path(project["models_dir"]))
    elif runtime is None and project["task"] == "detection":
        runtime = Detector(project, model)
    elif runtime is None and project["task"] == "segmentation":
        from backend.engine.segmentation_runtime import Segmenter
        runtime = Segmenter(root)
    elif runtime is None and project["task"] == "anomaly":
        from backend.engine.patchcore_runtime import Model
        runtime = Model(root)
    return runtime


def load_watch_model(request, project, recipe):
    routes._model(request, project, recipe["modelId"], kind="inspection")
    runtime = open_runtime(project, recipe["modelId"])
    if runtime is None and project["task"] == "classification":
        raise ApiV2Error(409, "model_unavailable", "운영 모델의 저장 파일을 확인하십시오.")
    return runtime


def pending_rows(request, project, root, recipe, db, load_model, writes):
    if not recipe.get("watch"):
        for row in db.execute("select id,name,null as receivedAt,null as driftSeen,null as digest from photos where result is null order by id").fetchall():
            if request.app.state.inspection_shutdown.is_set():
                break
            yield row
        return
    from . import watch_looks
    with writes.store(root.name, db):
        watch.ensure_activity(db)
        watch.ensure_seen(db)
        watch._ensure_frames(db)   # both before the first look counts anything
        watch._ensure_publications(db)
        watch_schema(db)
        db.execute("create index if not exists pending_photos on photos(id) where result is null")
        db.commit()
        looks = watch_looks.Looks(request, project, root, recipe, db, writes, SUFFIXES)
    try:
        with writes.store(root.name, db):
            watch.clean_spool(root, db, looks.journal)
        yield from _watched_rows(request, project, root, recipe, db, load_model, writes, looks)
    finally:
        looks.close()


def _watched_rows(request, project, root, recipe, db, load_model, writes, looks):
    """The photos of a watch, in portions, oldest first. The folder is looked into meanwhile (``watch_looks``)."""
    stopping, options = request.app.state.inspection_shutdown, recipe["watch"]
    loaded = behind = False
    pending = ("select photos.id,photos.name,snapshots.receivedAt,snapshots.driftSeen,snapshots.digest from photos "
               "left join snapshots on snapshots.pid=photos.id where result is null order by photos.id")
    while True:
        if stopping.is_set() or ledger().get(root.name).state == "stopping":
            return
        if looks.sync(db):   # paused, or stopped by a fault
            stopping.wait(.25)
            continue
        looks.check()
        # A persisted portion belongs to the model that admitted it, including after a restart.
        if not db.execute(pending + " limit 1").fetchone():
            if not loaded:
                looks.look_first(db)
            state = store.without_photos(*store.metadata(project))
            if watch_policy_changed(state, recipe):
                model, revision = watch_designation(state)
                if not model:
                    raise ApiV2Error(409, "model_not_designated", "운영 모델을 지정하십시오.")
                next_recipe = freeze_policy(project, model, recipe["folder"], defer=True)
                if next_recipe["mode"] != recipe["mode"]:
                    raise ApiV2Error(409, "watch_model_mode", "검사 방식이 기존 실시간 검사와 다릅니다. 같은 방식의 운영 모델을 지정하십시오.")
                if recipe["mode"] == "sorting" and set(next_recipe["classes"]) != set(recipe["classes"]):
                    raise ApiV2Error(409, "watch_model_classes", "분류 이름표가 달라 실시간 검사를 멈췄습니다. 같은 이름표를 쓰는 운영 모델을 지정한 뒤 다시 시작하십시오.")
                next_recipe.update(createdAt=recipe["createdAt"], designationRevision=revision, watch=options,
                                   driftSeen=recipe.get("driftSeen"),
                                   watchFolderIdentity=recipe.get("watchFolderIdentity"),
                                   watchCopyIdentity=recipe.get("watchCopyIdentity"),
                                   watchCopyInode=recipe.get("watchCopyInode"),
                                   folderId=recipe.get("folderId"),
                                   projectId=project["id"], displayName=recipe.get("displayName"),
                                   modelDisplayName=display_names.model_reference(project, model, entry=_model_entry(project, model)))
                try:
                    load_model(next_recipe)
                except Exception:
                    if watch_designation(store.metadata(project)[0]) != (model, revision):
                        loaded = False
                        continue
                    raise
                # Loading may take longer than another designation. Recheck before admitting.
                with store.project_lock(project), writes.store(root.name, db):
                    if watch_policy_changed(store.without_photos(*store.metadata(project)), next_recipe):
                        loaded = False
                        continue
                    loaded = True
                    db.execute("insert into watch_models(last_photo,at,previous_spec,model) "
                               "values((select coalesce(max(id),0) from photos),?,?,?)",
                               (datetime.now(timezone.utc).isoformat(), json.dumps(recipe), model))
                    db.execute("update run set spec=?", (json.dumps(next_recipe),))
                    db.commit()
                    recipe.pop("policyPending", None)   # of the model before
                    recipe.update(next_recipe)
            if not loaded:
                load_model(recipe)
                loaded = True
            from .lifecycle import check_space
            check_space(root)
            behind = looks.round(
                db, behind=behind, recipe=recipe,
                may_admit=lambda: not watch_policy_changed(store.without_photos(*store.metadata(project)), recipe),
                record_skip=lambda *args: _repeated_frame(looks, db, root, recipe, *args))
        elif not loaded:
            load_model(recipe)
            loaded = True
        for row in db.execute("""select id from photos where result is not null and not exists
                              (select 1 from mes.decisions where id=? || '-' || photos.id)""",
                              (root.name,)).fetchall():
            with writes.store(root.name, db):
                decision_records.begin_run_write(db, root)
                decision_records.run_record(db, root, recipe["projectId"], photo_recipe(db, recipe, row["id"]), row["id"])
                db.commit()
        for row in db.execute(pending).fetchall():
            if stopping.is_set() or db.execute("select paused from watch_state").fetchone()[0]:
                break
            yield row
            looks.pace.done()
        if stopping.is_set():
            return
        if options.get("copyTo"):
            done = write_watch_copies(request, project, root, db, recipe)
            if not done:
                stopping.wait(1 if done is None else 10)
                continue
        if not behind:
            stopping.wait(.25)


def _repeated_frame(looks, db, root, recipe, *args):
    decision_records.skipped_frame(db, root, recipe, *args)
    looks.pace.done()


COPY_FAILURES = {
    errno.EROFS: "출력 폴더가 읽기 전용입니다. 쓰기 제한을 적용한 서비스가 시작된 뒤 폴더를 만들거나 연결했다면 서비스를 다시 시작해야 쓸 수 있습니다.",
    errno.EACCES: "출력 폴더에 쓸 권한이 없습니다. 서비스 계정의 폴더 접근 권한과 쓰기 권한을 확인하십시오.",
    errno.ENOTDIR: "출력 폴더 경로에 폴더가 아닌 파일이 있습니다. 등록한 경로와 해당 파일의 위치를 확인하십시오.",
    errno.ESTALE: "공유 폴더와의 연결이 끊겼습니다. 공유 서버와 출력 폴더의 연결 상태를 확인하십시오.",
    errno.ENOENT: "출력 폴더를 찾을 수 없습니다. 등록한 경로와 폴더의 연결 상태를 확인하십시오.",
}
COPY_UNAVAILABLE = "출력 폴더를 열거나 쓸 수 없습니다. 폴더 경로와 공유 연결, 서비스 계정의 쓰기 권한을 확인하십시오."


def copy_failure(name, cause):
    if cause == errno.EPERM:
        cause = errno.EACCES
    elif cause in (errno.ENOTCONN, errno.ENETDOWN, errno.EHOSTUNREACH):
        cause = errno.ESTALE
    return f"출력 폴더 ‘{name}’에 검사 사본을 쓰지 못했습니다. {COPY_FAILURES.get(cause, COPY_UNAVAILABLE)}"


def write_watch_copies(request, project, root, db, recipe):
    """Copy what is judged into the output folder of the watch. A full volume is waited for (False). A folder that cannot
    be opened or written stops the watch, as any other fault of it. Both are written down until the copies are there."""
    options, writes = recipe["watch"], request.app.state.inspection_writes
    name, path = options["copyTo"], None
    try:
        with ExitStack() as opened:
            with writes.store(root.name):
                output = opened.enter_context(registry.registered(request, "output", options["copyTo"]))
            path = output[0]
            fd, st = output[1], os.fstat(output[1])
            # A share that went away leaves an empty folder at the same path, and another file system can be
            # connected there. A copy written there is on record as sorted, and nobody downstream ever sees it.
            # An earlier version recorded only the inode, which two file systems can share.
            # The mark in the folder tells it (``registry.MARK``); a share has another device number after a reconnect.
            identity = recipe.get("watchCopyIdentity")
            if output.mark != registry.CONFIRMED and (identity not in (None, [st.st_dev, st.st_ino]) or (
                    identity is None and recipe.get("watchCopyInode") not in (None, st.st_ino))):
                raise ApiV2Error(409, "folder_changed", "판정별 복사 폴더가 바뀌었습니다. 공유 폴더 연결을 확인한 뒤 실시간 검사를 다시 시작하십시오.")
            live_copies.closed(project, options["copyTo"], None if output.mark == registry.CONFIRMED else output.mark)
            if output.mark != registry.CONFIRMED:   # the photos are judged; their copies stay due and are shown
                return None
            try:
                with writes.store(root.name, db):
                    copy_watch_results(root, db, fd, recipe=recipe, project=project,
                                       registration=getattr(output, "registration", None), opened=output,
                                       records=copy_records.Output(request, options["copyTo"], output[0], fd, output.registration))
                    live_copies.settle(project, wait=0)   # a copy found again after a stop can belong elsewhere now
            except registry.FolderNotConfirmed as exc:   # since it was opened: as above
                live_copies.closed(project, options["copyTo"], exc.mark)
                return None
    except (ApiV2Error, OSError) as exc:
        refused = isinstance(exc, ApiV2Error)
        cause = getattr(exc.__cause__ if refused else exc, "errno", None)
        full = (refused and exc.code == "disk_nearly_full") or cause in (errno.ENOSPC, errno.EDQUOT)
        if full or path is None or not refused or exc.code in ("copy_folder_no_answer", "folder_changed"):
            with writes.store(root.name, db):
                _copies_wait(request, db, name, path, "full" if full else "unavailable")
        if full or refused and exc.code == "copy_folder_no_answer":
            logging.warning("%s", exc.message if refused else exc)
            return False
        if refused:
            if exc.code not in ("folder_missing", "not_a_folder", "folder_permission", "folder_unavailable"):
                raise
            cause = cause or {"folder_permission": errno.EACCES, "not_a_folder": errno.ENOTDIR,
                              "folder_missing": errno.ENOENT}.get(exc.code)
            raise ApiV2Error(exc.status, exc.code, copy_failure(name, cause)) from exc
        raise ApiV2Error(503, "output_unavailable", copy_failure(name, cause)) from exc
    if db.execute("select 1 from sqlite_master where name='copy_wait'").fetchone() and db.execute(
            "select 1 from copy_wait").fetchone():
        with writes.store(root.name, db):
            db.execute("delete from copy_wait")
            db.commit()
    return True


def _copies_wait(request, db, name, path, cause):
    if db.in_transaction:
        db.rollback()
    if path is None:
        with registry.registry(request) as folders:
            row = folders.execute("select output from folders where name=?", (name,)).fetchone()
        path = row["output"] if row else None
    db.execute("create table if not exists copy_wait(name text, output text, cause text, at text)")
    if (before := db.execute("select name,output,cause from copy_wait").fetchone()) is None or tuple(before) != (
            name, path and str(path), cause):
        db.execute("delete from copy_wait")
        db.execute("insert into copy_wait values(?,?,?,?)", (name, path and str(path), cause,
                                                             datetime.now(timezone.utc).isoformat()))
    db.commit()


def waiting_copies(db):
    """The copies a watch could not write yet: {name, output, cause, since, count}, or None."""
    if not db.execute("select 1 from sqlite_master where name='copy_wait'").fetchone():
        return None
    row = db.execute("select name,output,cause,at from copy_wait").fetchone()
    count = db.execute("""select count(*) from photos join snapshots on photos.id=snapshots.pid
                          where result is not null and copied=0""").fetchone()[0]
    return dict(name=row[0], output=row[1], cause=row[2], since=row[3], count=count) if row and count else None


def copy_photo_name(dest, prefix, original):
    """Keep the unique photo number and extension, trimming only the variable stem at a UTF-8 boundary."""
    limit = os.fpathconf(dest, "PC_NAME_MAX")
    original = Path(original)
    if limit < 0 or len(os.fsencode(prefix + original.name)) <= limit:
        return prefix + original.name
    available = limit - len(os.fsencode(prefix + original.suffix))
    if available < 1:
        raise ApiV2Error(422, "invalid_photo_filename", "사진 번호와 확장자가 복사 폴더의 파일명 길이 제한을 초과합니다.")
    stem = os.fsencode(original.stem)[:available].decode("utf-8", errors="ignore")
    return prefix + stem + original.suffix


def live_copy_label(item, facts, recipe, limit):
    """A live output root can also receive pass/fail inspections. Never use class text as a verdict or path."""
    closed = failed(item) and recipe.get("mode") != "sorting" and item.get("decision") == "NG"   # a reject like any other
    if failed(item) and not closed or facts.get("needsReview"):
        return LABEL["REVIEW"]
    if recipe.get("mode") != "sorting":
        return LABEL.get(item["decision"] or item["verdict"], LABEL["REVIEW"])
    name = item.get("decision")
    if name is None and item["verdict"] is None:
        name = item.get("prediction")
    if not name or name not in (recipe.get("classes") or []) or "\x00" in name:
        return LABEL["REVIEW"]
    # Escape the escape character too, so e.g. A/B and A%2FB remain distinct. Reserve ~ for shortened names.
    component = name.replace("%", "%25").replace("/", "%2F").replace("\\", "%5C").replace("~", "%7E")
    label = "분류 · " + component
    encoded = os.fsencode(label)
    if 0 <= limit < len(encoded):
        suffix = "~" + hashlib.sha256(encoded).hexdigest()[:20]
        if limit < len(os.fsencode("분류 · " + suffix)):
            raise ApiV2Error(422, "invalid_class_folder", "종류별 복사 폴더의 이름 길이 제한을 확인하십시오.")
        return encoded[:limit - len(suffix)].decode("utf-8", errors="ignore") + suffix
    return label


def watch_copy_label(root, db, pid, limit, *, recipe, project, asker=None, gate=None, snapshot=None):
    """The folder a live copy of a photo belongs in, from its verdict as it stands now. ``asker``: gets what the answer rests
    on, as ``asker.rests`` (``pass_stops.Stops.rests``), and what holds the pass, as ``asker.why`` (``copy_verdict``).
    ``gate``: the open store of the drift watch at the last check. ``snapshot``: ``copy_verdict.Moment``."""
    item = values(db.execute("select * from photos where id=?", (pid,)).fetchone())
    facts = carry.read(db, pid) or {}
    item = stored_values.apply_photo(checked_result(item, facts), recipe)
    carried.unreadable_results(db, [item])
    now = copy_verdict.moment(db, project, root.name, recipe, ledger=db, photo_ids=[pid], gate=gate, snapshot=snapshot)
    label, reason = copy_verdict.copy_verdict(live_copy_label(item, facts, recipe, limit), item, facts, now)
    if asker is not None:
        asker.why = reason
        if now.stops is not None:
            asker.rests = now.stops.rests()
    return label


def copy_watch_results(root, db, output_fd, *, opened, records=None, recipe=None, project=None, registration=None):
    """Sort each judged photo of a watch once. Which folder is ``watch_copy_label``; how a copy gets there and what is
    on record about it belongs to ``live_copies`` (``finish_earlier_attempt``, ``StagedCopy``, ``record_copy``).
    ``opened``: the registered folder of ``output_fd``. It raises ``FolderNotConfirmed`` when its mark is gone meanwhile.
    A photo whose judged bytes nobody has any more, or whose file is gone, gets no copy, and is done; the others are copied, and
    then it is told. One that never had a file here is told where it was lost (``watch_replaced``) and not here.
    One whose record cannot be read gets none either where nobody knows which bytes were judged: the results show it as
    unreadable, and the watch goes on."""
    from . import photo_tiles
    from .image_cache import judged_bytes
    from .lifecycle import check_space

    live_copies.line_outputs_allowed(required=True)
    recipe = recipe or {}
    limit = os.fpathconf(output_fd, "PC_NAME_MAX")
    live_copies.run_columns(db)
    # Only copies that follow a verdict are listed; those sorted by class stay where they were put.
    folder = recipe["watch"]["copyTo"] if project is not None and recipe.get("mode") != "sorting" else None

    changed = []
    for pid, photo in db.execute("""select photos.id,photos.name from photos join snapshots on photos.id=snapshots.pid
                                    where result is not null and copied=0""").fetchall():
        def handed_out(staged, pid=pid, gate=None):
            """The folder this photo may go to now: its verdict, and everything that stops a pass."""
            label = watch_copy_label(root, db, pid, limit, recipe=photo_recipe(db, recipe, pid), project=project,
                                     asker=staged, gate=gate)
            # Before the records are compared with their inspections (a ledger that was exchanged, a start that is under
            # way) no pass leaves; the comparison moves the file.
            return LABEL["REVIEW"] if folder and label == LABEL["OK"] and (
                not carried.ready(project) or pass_stops.starting(project)) else label

        if live_copies.finish_earlier_attempt(project, db, root, pid, output_fd):
            continue
        src = root / str(pid)
        if not src.is_file():
            if photo_tiles.recorded_digest(root, pid, db):   # else it was lost before the server had it: ``watch_replaced``
                changed.append(dict(id=pid, name=photo, message=COPY_MISSING))
            live_copies.record_copy(project, db, root, pid, "", None)
            continue
        try:
            data = judged_bytes(root, pid, db)
        except ApiV2Error as exc:
            if _unreadable(db, pid):
                logging.warning("The record of photo %s of inspection %s cannot be read, so it was not copied", pid, root.name)
            else:
                changed.append(dict(id=pid, name=photo, message=_why_not_copied(exc)))
            live_copies.record_copy(project, db, root, pid, "", None)
            continue
        check_space(output_fd, required=len(data))
        with copy_records.Publication(records, output_fd) as publication:
            with live_copies.StagedCopy(project, db, root, pid, output_fd, folder=folder, opened=opened) as staged:
                staged.written = copy_file(data, output_fd, staged.stage)
                staged.publication = publication
                label = handed_out(staged)
                with child_directory(output_fd, label) as dest:
                    name = copy_photo_name(dest, f"{root.name}-{pid}-", photo)
                passed = label == LABEL["OK"]
                if passed:
                    staged.flush()
                # A decision or a hold can arrive until here. The verdict is asked again where nobody can change it until
                # the file has appeared: one step under the project lock.
                with store.project_lock(project) if project is not None else nullcontext():
                    published = staged.publish(label, name, photo, registration, partial(handed_out, staged))
                if published and passed:
                    staged.confirm()
            if published:  # otherwise the verdict changed first: sorted again next time
                live_copies.record_copy(project, db, root, pid, staged.label, staged.name, compared=staged.label != label)
                if records is not None and registration is None:
                    # A standalone sorter has no move ledger. Keep the place it committed.
                    actual = _copy_folder(output_fd, staged.label, staged.name, staged.written)
                    publication.copies = [(f"{actual}/{staged.name}", staged.written)]
    if changed:
        logging.warning("Not copied from inspection %s: %s", root.name, ", ".join(f"{row['id']} ({row['message']})" for row in changed))
        raise ApiV2Error(409, "photo_changed", _not_copied(changed) + " " + COPY_WHOLE_LIST)


# Why a photo is not in a copy. Each is told only where it is true.
COPY_MISSING = "서버에 보관한 파일이 없어 복사하지 않았습니다."
COPY_CHANGED = "판정한 뒤 파일이 바뀌어 복사하지 않았습니다."
COPY_UNPROVEN = "판정한 사진인지 확인할 수 없어 복사하지 않았습니다."
COPY_WHOLE_LIST = "전체 목록은 감시를 멈춘 뒤 이 검사의 결과를 폴더로 복사하면 그 결과에 나옵니다."


def _why_not_copied(exc):
    from .image_cache import Unproven
    if isinstance(exc, FileNotFoundError):
        return COPY_MISSING
    return COPY_UNPROVEN if isinstance(exc, Unproven) else COPY_CHANGED




_waits = {}   # inspection folder: the state of its file (``photo_tiles.at_rest``) and what ``_waiting`` found in it


def _waiting(db, root, state=None):
    """The photos that wait for a person (``needsReview``) in three lists: those nobody can decide whatever the page shows,
    those whose stored result cannot be read, and the others. ``state``: an unchanged file is not read a second time."""
    known = _waits.get(root)
    if state is not None and known and known[0] == state:
        return known[1]
    closed, unread, sound = found = [], [], []
    spec = stored_values.run_spec(db)
    for row in db.execute("""select p.* from evidence e join photos p on p.id=e.pid
                             where json_extract(e.details,'$.needsReview')=1 and json_valid(p.result)"""):
        item = stored_values.apply_photo(values(row), spec)
        if item.get("reason") != stored_values.UNREADABLE:
            sound.append(row["id"])
        elif spec.get("mode") == "sorting" and not failed(item):
            closed.append(row["id"])   # it takes no class, and there is no reject in a sorting inspection
        else:
            unread.append(row["id"])
    if state is not None:
        if len(_waits) >= 1024:
            _waits.clear()
        _waits[root] = state, found
    return found


def undecidable(db, root, state=None, *, read=True):
    """{photo that waits for a person and that no person can decide: what ``judged_bytes`` refuses it with, or None where the
    picture is there and its result takes no answer}. The page takes a verdict only on a picture that it can show. Such a photo
    stays a re-check, but it keeps no copy of the others back: the copy names it in ``notCopied`` (R830).
    ``state``: ``photo_tiles.at_rest``, asked before ``db`` was opened. ``read``: also open the files of sound results. The
    status does not: it knows a file that is gone, and one that somebody opened and was refused."""
    from .image_cache import refusals
    closed, unread, sound = _waiting(db, root, state)
    refused = {**refusals(root, unread, db), **refusals(root, sound, db, read=read)}
    return {**dict.fromkeys(closed), **{pid: refusal for pid, refusal in refused.items() if refusal}}


def _unreadable(db, pid):
    """Is there something in this result that cannot be read? A photo without a digest is told as what it is (``COPY_UNPROVEN``)."""
    item = values(db.execute("select * from photos where id=?", (pid,)).fetchone())
    return item.get("reason") == stored_values.UNREADABLE or stored_values.no_verdict(item, stored_values.run_spec(db))


def _not_copied(rows):
    """The first names of each reason and how many more there are. The whole list goes with the answer (``notCopied``)."""
    told = []
    for message, what_next in ((COPY_MISSING, "서버의 검사 보관 폴더에서 사진 파일을 지운 작업이 있었는지 확인하십시오."),
                               (COPY_CHANGED, "서버에 보관한 검사 사진을 바꾼 작업이 있었는지 확인하십시오."),
                               (COPY_UNPROVEN, "사진을 다시 검사하십시오."),
                               (stored_values.MESSAGE, None)):
        names = [f"‘{row['name']}’" for row in rows if row["message"] == message]
        if names:
            more = f" 외 {len(names) - 3:,}장" if len(names) > 3 else ""
            told.append(f"{message} {', '.join(names[:3])}{more}." + (f" {what_next}" if what_next else ""))
    return " ".join(told)


def _copy_folder(output_fd, label, name, written):
    for folder in dict.fromkeys((label, *live_copies.FOLDERS)):
        try:
            if written is not None and written.looks_like(os.stat(f"{folder}/{name}", dir_fd=output_fd, follow_symlinks=False)):
                return folder
        except OSError:
            pass
    return label


def recover_watches(app):
    from . import evidence_check
    evidence_check.service(app)
    if not hasattr(app.state, "inspection_writes") or app.state.inspection_shutdown.is_set():
        inspection_writes.start(app)
    app.state.unlinked_inspections = {}
    unstarted.forget(app)
    app.state.opening_projects = set()
    app.state.opened_projects = 0
    waiting, figures = [], first_figures.begin(app)
    for directory in Path(app.state.project_dir).glob("*"):
        if directory.is_symlink() or not store.is_v2_project(directory) or (directory / "v2" / "inspections").is_symlink():
            continue
        app.state.opening_projects.add(directory)
        start_project(app, directory, waiting)
        figures.add(directory)
    figures.end()
    if waiting:
        resume_after(app, waiting)


def project_request(app, project):
    return Request(dict(type="http", app=app, headers=[], state={"scoped_project":project},
                        path_params={"project_id":project["id"]}))


def start_project(app, directory, waiting=None):
    """The steps of a start for one project. What one of them raises stops this project only: it is in the log with the
    project, no pass of it stands, and the follow-up loop starts it again (``unstarted``). Returns whether nothing
    raised. ``waiting`` gets the project whose comparison takes longer than a start waits; without it, a thread resumes
    its inspections. No pass enters a pass folder and none is told before the last step was made (``pass_stops.starting``,
    ``unstarted.started``)."""
    from backend.api.routes_project import _load_project_unfenced

    project = None
    pass_stops.beginning(str(directory / "v2"))
    try:
        project = _load_project_unfenced(directory)
        routes.recover_trainings(app, project)
        runs = (directory / "v2" / "inspections").is_dir()
        if runs:
            recover_staging(project)
        # Decisions stored by an earlier version: find the ones repeated on a basis that no longer stands.
        # An ordinary start waits for it. The first start after an upgrade or a restore reads every
        # inspection again: the service then starts without waiting, the project answers "not ready"
        # with its progress (carried.require_ready), and its inspections resume when the check is done.
        # A project that only answers the line has no inspections to resume, but its line records are
        # compared with their whole history at the start all the same.
        check = carried.start_check(project, stop=app.state.inspection_shutdown.is_set)
        if not runs:
            unstarted.settings(project)
            if check is not None:
                # Report a late exception even when there are no inspections to resume.
                resume_after(app, [(check, directory, project)])
        elif check is None:
            resume_inspections(app, project_request(app, project), project)
        elif waiting is None:
            resume_after(app, [(check, directory, project)])
        else:
            waiting.append((check, directory, project))
        if check is None:
            unstarted.started(project)
    except Exception as exc:
        unstarted.failed(directory, project, exc)
        return False
    return True


def resume_after(app, waiting):
    def follow():
        for check, directory, project in waiting:
            check.join()
            if app.state.inspection_shutdown.is_set():
                return
            try:
                if check.failure is not None:
                    raise check.failure
                if (directory / "v2" / "inspections").is_dir():
                    resume_inspections(app, project_request(app, project), project)
                unstarted.started(project)
            except Exception as exc:
                unstarted.failed(directory, project, exc)

    thread = threading.Thread(target=follow, name="StartCheckFollowUp", daemon=True)
    try:
        thread.start()
    except RuntimeError as exc:
        for _, directory, project in waiting:
            unstarted.failed(directory, project, exc)
        return
    decision_records.background(app, thread)  # waited for when the service stops


def resume_inspections(app, request, project, *, only=None):
    """At service start, after the project's carried decisions were checked: its watches resume, and so do
    the inspections the last stop left unfinished. One whose file cannot be read stops no other
    (``unstarted.inspection_unreadable``)."""
    # Look up all ids for this project once. The installation ledger is outside the
    # project folder and may be missing from a partial restore.
    with ledger()._connect() as jobs:
        registered = dict(jobs.execute(
            "SELECT id,state FROM jobs WHERE kind='inspection' AND project_key=?", (project["project_dir"],)))
    deleted = deleted_run_ids(unstarted.settings(project))
    for root in home(project).glob("[!.]*"):
        if only is not None and root.name not in only:
            continue
        if root.name in deleted or root.is_symlink() or os.path.islink(root / "run.sqlite") or not store.run_file(root):
            continue
        if root.name not in registered:
            app.state.unlinked_inspections.setdefault(project["project_dir"], set()).add(root.name)
            continue
        try:
            with connection(root) as db:
                # Make the decision log and assignments safe even before anyone opens a run.
                # Old, unnumbered receipts have no per-photo decision ID to reconcile.
                if not inspection_counts.ready(db) and db.execute(
                        "select 1 from pragma_table_info('photos') where name='id'").fetchone():
                    inspection_counts.ensure(root)
                # A watch resumes. So does an inspection that the last stop left unfinished: the photos it
                # had not judged are processed now.
                if (db.execute("select 1 from sqlite_master where name='watch_state'").fetchone()
                        or registered[root.name] in ("accepted", "running", "stopping")):
                    launch(request, project, root)
        except Exception as exc:
            if not unstarted.inspection_unreadable(project, root.name, exc):
                unstarted.retry_resume(project, root.name)


STOP_RETRY_SECONDS = 10
POLICY_RETRY_SECONDS = 5


def unread(project, root):
    """Did the worker of an open stop or of a live inspection end before it knew what the inspection had received? Then
    nothing can be said about it yet.

    Only an inspection that is gone has nothing left: the look at its own folder answers "not found", and the folder
    that holds the project's inspections can be read and does not name it. Every other answer of that look (no
    permission, an input or output error, a name that cannot be resolved) says nothing about the inspection, and neither
    does an error of the folder above it: a stop stays open and a live inspection goes on, as for a folder that
    is there."""
    if ledger().get(root.name).state != "stopping" and not json.loads(
            registered_job(project, root.name)["spec_json"]).get("watch"):
        return False
    try:
        root.lstat()
    except FileNotFoundError:
        try:
            return root.name in os.listdir(root.parent)
        except OSError:
            return True
    except OSError:
        pass
    return True


def launch_later(request, project, root, writes):
    """Start the worker again after a while, until the service stops; the next start of the service does it as well.
    At most one try is waiting per inspection."""
    with _guard:
        if root in _later:
            return
        _later.add(root)

    def again():
        try:
            with watch_timing.measure(writes.watches.get(root), "retry"):
                if writes.shutdown.wait(STOP_RETRY_SECONDS):
                    return
        finally:
            with _guard:
                _later.discard(root)
        with suppress(InspectionStopped), writes.store(root.name):
            launch(request, project, root)

    try:
        threading.Thread(target=contextvars.copy_context().run, args=(again,), name="InspectionRetry", daemon=True).start()
    except RuntimeError:
        with _guard:
            _later.discard(root)
        raise


def finish_stop(request, project, root, recipe, writes=None):
    """Record what was waiting at the stop, as often as it takes: the numbers of a finished stop agree with what was
    received. False when the service stops first; the inspection then stays in its stop and the next start goes on."""
    stopping = request.app.state.inspection_shutdown
    if stopping.is_set():
        return False
    writes = writes or request.app.state.inspection_writes
    first = True
    while True:
        try:
            with writes.store(root.name):
                record_stopped(project, root, recipe, writes, without_copy=not first)
            return True
        except InspectionStopped:
            return False
        except Exception as exc:
            if unstarted.passing(exc):
                unstarted.wait(project, root.name, exc)
            else:
                logging.exception("The photos waiting at the stop were not recorded")
        if not first and stopping.wait(STOP_RETRY_SECONDS):
            return False
        first = False


def record_stopped(project, root, recipe, writes, *, without_copy=False):
    """A live inspection ends: each photo it had received and not judged stays in it, for a person to judge.

    Nothing that was received disappears with the stop: the copy is kept as the photo of the record. An inspection that
    was stopped is not started again, so no later run could judge these photos. ``without_copy``: where the copy cannot
    be written, the record stays without a photo. A photo whose record raises keeps no other from being recorded: it is
    named at the end, and the stop stays open."""
    left, cause = [], None

    def leave(db, pid, exc):
        nonlocal cause
        db.rollback()
        if isinstance(exc, (InspectionStopped, OSError, ApiV2Error)) or unstarted.passing(exc) or unstarted.closed(exc):
            raise exc   # the disk, or a file that is busy or does not open, not this photo: the whole round is tried again
        left.append(pid)
        cause = cause or exc

    with connection(root) as db, ExitStack() as stack:
        db.execute("create table if not exists evidence(pid integer primary key, details text not null)")
        decision_records.attach(db, root.parent.parent)
        recipe.setdefault("projectId", project["id"])
        intake = stack.enter_context(closing(watch_journal.open_for(root, db)))
        watch.admit_stopped(root, db, recipe["watch"], routes.MAX_FILE_BYTES,
                            lambda *args: decision_records.skipped_frame(db, root, recipe, *args),
                            without_copy=without_copy, journal=intake)
        for row in db.execute("""select photos.id,name,receivedAt,digest from photos left join snapshots on pid=photos.id
                                 where result is null order by photos.id""").fetchall():
            try:
                spec = photo_recipe(db, recipe, row["id"])
                result = dict(verdict="REVIEW", reason=watch.STOPPED, heldModelGood=False, defectScore=None)
                received_at = stored_values.moment(row["receivedAt"])
                if received_at is not None:
                    result["receivedAt"] = received_at
                data = details = None
                try:
                    data = watch.secured_bytes(root, row["id"], row["digest"])
                    carry.record_digest(result, data)
                    details = carry.evidence(data, spec, result, None)
                except (watch.CopyChanged, watch.Unconfirmed) as exc:
                    result.update(reason=exc.code, processingError=exc.code, **({"keptFile": exc.kept} if exc.kept else {}))
                except (ValueError, OSError, Image.DecompressionBombError) as exc:
                    logging.warning("A photo waiting at the stop could not be opened: %s", type(exc).__name__)
                    result.update(reason="unreadable", processingError="unreadable")
                # Each photo is a separate commit, even in one stop attempt.
                with store.project_lock(project), writes.store(root.name, db):
                    decision_records.begin_run_write(db, root)
                    if details:
                        carry.write(db, row["id"], details)
                    db.execute("update photos set result=? where id=?", (json.dumps(result), row["id"]))
                    if result.get("processingError") == watch.CHANGED:
                        watch.give_up(db, row["id"], row["name"], received_at, time.time())
                    if received_at is not None:   # its wait ends with the stop
                        ended_at = watch.clock(root).now()
                        watch_progress.finished(db, received_at - watch.clock(root).owed["run"], ended_at)
                    carried.first_record(project, db, root, spec, row["id"], data)
                    db.commit()
            except Exception as exc:
                leave(db, row["id"], exc)
        # A record of an earlier publication may still be missing in the ledger (interrupted between the two).
        for row in db.execute("""select id from photos where not exists
                                 (select 1 from mes.decisions where id=? || '-' || photos.id)""", (root.name,)).fetchall():
            if row["id"] in left:
                continue
            try:
                with writes.store(root.name, db):
                    decision_records.begin_run_write(db, root)
                    decision_records.run_record(db, root, project["id"], photo_recipe(db, recipe, row["id"]), row["id"])
                    db.commit()
            except Exception as exc:
                leave(db, row["id"], exc)
        # The stop is confirmed on this answer: the intake, the photos and the decision records say the same.
        waiting = watch.unrecorded(intake, recipe["watch"])
        unjudged = db.execute("select count(*) from photos where result is null").fetchone()[0]
        missing, = db.execute(
            """select count(*) from photos where not exists
               (select 1 from mes.decisions where id=? || '-' || photos.id)""", (root.name,)).fetchone()
        if waiting or unjudged or missing:
            raise RuntimeError(f"The stop does not agree yet: {waiting} waiting, {unjudged} not judged, "
                               f"{missing} without a decision record"
                               + (f"; photos whose record raised: {left[:20]}" if left else "")) from cause
        with writes.store(root.name):
            watch.clean_spool(root, db, intake, ended=True)


def hold_pass(result, project, recipe, state, field_config, files):
    """Hold a photo that the model finds good where ``state`` allows this model no automatic pass, and say why.

    Every inspected photo and the single photo (``judge_single``) are asked here, so that they give one answer."""
    from . import field_evidence
    if not passes_without_the_lock(result):
        if (result.get("heldModelGood") and result.get("reason") == "pass_candidate_held" and not result.get("fieldAssignment")
                and not result.get("passCriterion") and not release_gate.automatic_pass() and watch.without_signal(recipe)):
            result["reason"] = watch.NO_SIGNAL   # nothing but the lock is known to hold it, and the lock is asked last (Z63)
        return
    model_id = recipe["modelId"]
    reentry = designation.reentry_at(state, model_id)
    if (field_config or reentry is not None) and not result.get("fieldAssignment"):
        result.update(verdict="REVIEW", reason=field_evidence.REENTRY_REASON if reentry is not None else "pass_candidate_held")
    elif recipe.get("trial"):
        result.update(verdict="REVIEW", reason="trial_run")
    elif files is not None and not files.digest:
        from . import model_binding
        result.update(verdict="REVIEW", reason=model_binding.UNCONFIRMED, heldModelGood=False)
    elif state.get("activeModelId") and state["activeModelId"] != model_id:
        result.update(verdict="REVIEW", reason="model_not_designated")
    else:
        criterion = designation.model_criterion(project, state, model_id, designation.stored_pass_facts(project, state, model_id))
        result["passCriterion"] = criterion
        if reason := designation.held_reason(criterion):
            field_evidence.hold_new_label(result.get("fieldAssignment"), reason)
            result.update(verdict="REVIEW", reason=reason, heldModelGood=True)
        elif inspection_region.run_held(project, recipe, state):
            result.update(verdict="REVIEW", reason=inspection_region.CHANGED_REASON, heldModelGood=True)
        elif recipe.get("policy") is None:
            # What opens the passes of this model could not be read (``run_policy``): nobody would draw a sample of them,
            # and a miss that is found later would not reach them. Held as on the line.
            result.update(verdict="REVIEW", reason=pass_hold(None), heldModelGood=True)
        elif watch.without_signal(recipe):
            result.update(verdict="REVIEW", reason=watch.NO_SIGNAL, heldModelGood=True)


def hold_for_drift(result, inherited_pass=False, region_hidden=False, reason=None):
    """No pass while a part of the photo is hidden from the model (named first), or while the drift watch closes the input
    for ``reason``. A pass candidate that something else holds keeps that reason unless a hold stood since it arrived."""
    from . import drift_watch, field_evidence
    waits = result.get("reason") in ("pass_candidate_held", inspection_region.CHANGED_REASON, watch.NO_SIGNAL) and (
        region_hidden or reason == field_evidence.DRIFT_HOLD or drift_watch.held_by_watch(result.get("passCriterion")))
    if not failed(result) and (inherited_pass or result.get("verdict") == "OK" or waits
                               or result.get("reason") in field_evidence.DRIFT_REASONS):
        result.update(verdict="REVIEW", reason=inspection_region.HIDDEN_REASON if region_hidden else reason,
                      heldModelGood=bool(result.get("heldModelGood") or result.get("verdict") == "OK"))


def explain_hold(result, recipe):
    # Some engines return only the raw and held verdicts. Resolve the hold before
    # choosing the review reason so the row and the run's held count agree.
    result["heldModelGood"] = held_model_good(result, recipe)
    if result.get("verdict") == "REVIEW" and not result.get("reason") and not failed(result):
        # Every photo sent to a person carries its own reason.
        result["reason"] = "pass_candidate_held" if result.get("heldModelGood") else "low_confidence"
    if "failThreshold" in result:
        result["reason"] = anomaly.review_reason(result)


def judge_single(project, model_id, result, arrived, files, stamp):
    """``arrived``: what the drift holds were when the photo came (``drift_watch.arrival``). The model's files, a stop set during this reading and the change watch are asked last, as in work()."""
    from . import drift_watch, model_binding
    try:
        result = _single_policy(project, model_id, result, arrived, files)
    except NotKnownYet:
        result.update(verdict="REVIEW", reason="model_evidence_unavailable", heldModelGood=False)
    if not failed(result) and result.get("verdict") != "NG":
        if stamp is None or carry.runtime_stamp(files.root) != stamp:
            same = model_binding.still(project, model_id, files.digest)
            result.update(verdict="REVIEW", reason="changed_evidence" if same else model_binding.REASON,
                          heldModelGood=False)
        if model_binding.stopped(project, model_id):
            result.update(verdict="REVIEW", reason=model_binding.REASON, heldModelGood=False)
        if result["verdict"] == "OK" and (closed := drift_watch.closed(
                store.metadata(project)[0], model_id, drift_watch.RUN, arrived)):
            hold_for_drift(result, reason=closed)   # the watch found it while the files were read
    return result


def _single_policy(project, model_id, result, arrived, files):
    """Answer a photo that nobody keeps as an inspection started now would: never a pass where that one holds it, and with
    its reason. It draws no sample, records nothing and asks for no person's word on the same photo."""
    from . import drift_watch, field_evidence
    if failed(result) or result.get("verdict") not in ("OK", "REVIEW"):
        return pass_invariant.enforce(result, project["task"])
    if designation.HISTORY not in store.metadata(project)[0]:
        designation.migrate(project)
    recipe = freeze_policy(project, model_id)
    state = store.without_photos(*store.metadata(project))  # after the evaluation was read: a hold placed meanwhile counts
    recipe["trial"] = model_id != model_kind.active_model(project, dict(state, jobs={model_id: store.job_entry(project, model_id)}))
    drift_held = drift_watch.hold_since_arrival(state, model_id, arrived)
    # A photo judged here is an uploaded photo, whoever asks.
    drift_reason = field_evidence.DRIFT_HOLD if drift_held else (
        None if recipe["trial"] else drift_watch.unwatched(state, model_id, drift_watch.RUN))
    policy = recipe["policy"] or {}
    config = None if recipe["trial"] else policy.get("fieldConfig")
    if config and field_evidence.score_valid(result, recipe):
        assignment = field_evidence.undrawn(project, config, state, field_evidence.model_answer(result, recipe), drift_held,
                                             stream=drift_watch.RUN)
        routed = field_evidence.route(result["verdict"], assignment) or {}
        if result["verdict"] == "REVIEW" and result.get("reason") and field_evidence.held_by_release_only(assignment):
            routed = {}   # Something else stopped this photo already (the region changed meanwhile): its reason stays.
        result.update(routed, fieldAssignment=assignment)
    good = result["verdict"] == "OK"
    hold_pass(result, project, recipe, state, config, files)
    if result["verdict"] == "REVIEW" and result.get("reason") == "pass_candidate_held" and not recipe["trial"] and (
            field_evidence.held_by_release_only(result.get("fieldAssignment") or {"reason": field_evidence.RELEASE_HOLD})):
        # The region can have changed while the model ran: where nothing else holds the photo, that is its reason.
        result["reason"] = pass_hold(policy) or result["reason"]
    if good:
        result["heldModelGood"] = True  # The row of a trial leaves this out. Here the page explains the hold with it.
    if state.get("normalLabelRequired"):
        result.update(verdict="REVIEW", reason="normal_label_required", heldModelGood=False)
    hidden = recipe.get("mode") != "sorting" and (inspection_region.hidden(state) or inspection_region.hidden(recipe["policyState"]))
    if drift_reason or hidden:
        hold_for_drift(result, region_hidden=hidden, reason=drift_reason)
    pass_invariant.enforce(result, project["task"])
    if result["verdict"] == "OK" and policy.get("automaticPassSuspended") is not False:
        result.update(verdict="REVIEW", reason="pass_candidate_held", heldModelGood=True)  # as the line does
    explain_hold(result, recipe)
    for name in ("fieldAssignment", "passCriterion"):
        result.pop(name, None)
    return result


def _watch_failure(root, exc):
    if isinstance(exc, ApiV2Error):
        return exc.message
    if unstarted.passing(exc):
        return unstarted.STOPPED
    # The ledger is attached to the inspection connection. SQLite does not always say
    # which of the two failed (e.g. SQLITE_READONLY_DBMOVED).
    if isinstance(exc, sqlite3.Error) or isinstance(exc, OSError) and any(
            path and Path(os.fsdecode(path)).is_relative_to(root.parent.parent)
            for path in (exc.filename, exc.filename2)):
        return ("검사 기록이나 프로젝트의 판정 기록을 읽거나 저장하지 못했습니다. "
                "관리자가 서버의 저장 공간과 기록 파일의 권한을 확인한 뒤 실시간 검사를 다시 시작하십시오.")
    return "운영 모델을 불러오거나 검사 입력을 읽을 수 없습니다."


@contextmanager
def _commit_state(project, jid, stopping, times=None):
    """Keep the prediction while a catalogue upgrade finishes. Wait without holding either write lock."""
    while not stopping.is_set():
        with ExitStack() as stack:
            with watch_timing.measure(times, "projectWait"):
                stack.enter_context(store.project_lock(project))
            try:
                state = store.without_photos(*store.metadata(project))
            except sqlite3.OperationalError as exc:
                if not record_wait.busy(exc):
                    raise
                unstarted.wait(project, jid, exc)
            else:
                yield state
                return
        with watch_timing.measure(times, "retry"):
            stopping.wait(STOP_RETRY_SECONDS)
    raise InspectionStopped()


@contextmanager
def _verdict_write(times, db, root):
    # BEGIN IMMEDIATE reserves the inspection and the attached ledger together.
    with watch_timing.measure(times, "ledgerWait"):
        decision_records.begin_run_write(db, root)
    with watch_timing.measure(times, "writing"):
        yield


def work(request, project, root):
    jid = root.name
    writes = request.app.state.inspection_writes
    stopping = request.app.state.inspection_shutdown
    owner = times = None
    recipe = {}
    released = again = False
    try:
        if os.name == "posix":
            import fcntl
            with writes.store(jid):
                owner = (root / ".worker.lock").open("ab")
            while not stopping.is_set():
                try:
                    fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    stopping.wait(.25)
            else:
                return
        with _guard, writes.store(jid):
            if ledger().get(jid).state == "aborted":
                return
            if ledger().get(jid).state == "accepted":
                transition(jid, "start")
        with ExitStack() as stack:
            with writes.store(jid):
                inspection_counts.ensure(root)
                db = stack.enter_context(connection(root))
            recipe = stored_values.run_spec(db)
            if stored_values.marks(recipe):
                raise ApiV2Error(409, stored_values.UNREADABLE, stored_values.MESSAGE)
            _unread.discard(root)
            if recipe.get("watch"):
                times = writes.watches.start(root)
            with writes.store(jid, db):
                if unstarted.waits(project, jid):   # no photo is judged for nothing: first the file has to take something
                    unstarted.require_room(root)
                    decision_records.begin_run_write(db, root)
                    db.commit()
                    if recipe.get("watch"):
                        unstarted.stored(project, jid)
                if identity := recipe.pop("folderIdentity", None):
                    _receive_folder(request, db, root, recipe, identity)
                if recipe.get("folder") and not recipe.get("folderId"):
                    # Started by an earlier version. A folder in use keeps its registration and its name.
                    with registry.registry(request) as names:
                        recipe["folderId"] = registry.folder_id(names, recipe["folder"])
                kind = "ocr" if project["task"] == "text_reading" and not recipe.get("watch") else "inspection"
                from backend.engine import model_files
                from . import drift_gate, drift_watch, field_evidence, model_binding, session_reuse
                model_binding.pin_schema(db)
            localization = localization_gate.InspectionGate()
            runtime = identity = stamp = field_config = files = None
            refused = None  # why the loaded model judges no photo
            reuse = used = False  # one session for many photos only with a proof (session_reuse)
            scoring_state = recipe["policyState"]
            hashes, groups, known = (), (), False
            policy_due = 0.   # from when on a criterion that could not be read is asked for again

            def read_policy(spec):
                """The thresholds and what the passes rest on, from the read that gave the identity. None when they cannot be
                read now (``run_policy``): no photo passes then (``hold_pass``), and the photos that follow ask again."""
                with writes.store(jid), model_files.using(files):
                    spec["policy"] = run_policy(project, spec["modelId"], spec["policyState"])
                if spec["policy"] is not None:
                    spec.pop("policyPending", None)
                    if spec is recipe:
                        with writes.store(jid, db):
                            db.execute("UPDATE run SET spec=?", (json.dumps(spec),))
                            db.commit()

            def use_policy(spec):
                nonlocal field_config, scoring_state, hashes, groups, known
                field_config = None if spec.get("trial") else (spec.get("policy") or {}).get("fieldConfig")
                learned = getattr(runtime, "metadata", None)
                if field_config and learned and project["task"] == "classification" and not own_good_class(
                        spec["policyState"], _classification_roles(project, spec["modelId"], dict(spec["policyState"], photos={}), meta=learned)[1], learned):
                    field_config = None   # nothing opens the passes of such a model: no evidence for it
                if field_config:
                    hashes, groups, known = field_evidence.excluded_inputs(project, spec["modelId"])
                scoring_state = spec["policyState"]
                if project["task"] == "detection" and spec.get("policy"):
                    scoring_state = dict(scoring_state, review_threshold=spec["policy"]["reviewThreshold"])

            def load_model(spec, *, live=True):
                nonlocal runtime, identity, stamp, files, refused, reuse, used
                model_id = spec["modelId"]
                path = Path(project["models_dir"]) / model_id
                before = None
                if not live:
                    with writes.store(jid):
                        routes._model(request, project, model_id, kind=kind)
                runtime = identity = files = refused = None
                complete, used = True, False
                try:
                    with writes.store(jid):
                        model_binding.finish_evaluation(project, model_id)
                    before = carry.runtime_stamp(path)
                    # One read serves the comparison with the designated model, the identity and every session.
                    with writes.store(jid):
                        files = model_binding.load(project, model_id)
                    with writes.store(jid, db):
                        try:
                            model_binding.pin(db, model_id, spec.get("designationRevision"), files.digest)
                        finally:
                            db.commit()  # nothing else is open here: a model is loaded between two photos
                    if live:
                        with writes.store(jid):
                            runtime = load_watch_model(request, project, spec)
                    elif kind == "inspection":
                        runtime = open_runtime(project, model_id)
                    model_files.bind(runtime, files)
                    if live and project["task"] in ("segmentation", "anomaly"):
                        model_files.require_open(runtime)  # the live inspection stops with an error instead
                    identity = carry.runtime_identity(path, files)
                    if spec.get("policyPending") or live and spec.get("policy") is None:
                        read_policy(spec)
                    with writes.store(jid):
                        reuse = project["task"] == "anomaly" or session_reuse.proven(project, model_id, files.digest)
                        if not reuse and (live or db.execute("select count(*) from photos where result is null").fetchone()[0]
                                          > session_reuse.LIMIT):
                            session_reuse.schedule(project, model_id)
                except model_binding.Changed as exc:
                    runtime, refused = None, exc
                    complete = not isinstance(exc, model_binding.Unconfirmed)
                except (ApiV2Error, OSError, ValueError, KeyError) as exc:
                    if live:
                        raise
                    # A folder inspection goes on: its photos say why they were not judged.
                    runtime, refused, complete = None, exc, False
                use_policy(spec)
                stamp = before if complete else None  # a failed load is tried again with the next photo

            if not recipe.get("watch"):
                load_model(recipe, live=False)
            with writes.store(jid, db):
                carried.ensure(project)
                drift_watch.number(root.parent.parent)
                previous = (carry.history(root, recipe["createdAt"], trial=bool(recipe.get("trial")),
                                          deleted=deleted_run_ids(store.metadata(project)[0]))
                            if recipe.get("createdAt") else {})
                db.execute("create table if not exists evidence(pid integer primary key, details text not null)")
                decision_records.attach(db, root.parent.parent)
                use = dict(trial=bool(recipe.get("trial")), sorting=recipe.get("mode") == "sorting")
                # Unusable inputs already have a processing error recorded during staging.
                # They can still correspond by filename to a previously rejected photo.
                # Not one without a picture (replaced or removed before it was read): its name is known to belong to another part as well.
                unusable = db.execute(f"""select id,name from photos
                                         where json_extract(result,'$.processingError') is not null
                                         and json_extract(result,'$.processingError')
                                             not in ({",".join("?" * len(watch.WITHOUT_PHOTO))})
                                         and not exists(select 1 from evidence where pid=photos.id)""",
                                      watch.WITHOUT_PHOTO).fetchall()
                if unusable:
                    decision_records.begin_run_write(db, root)
                for item in unusable:
                    prior = previous.get(("name", item["name"]))
                    facts = dict(pixels=None, fingerprint=None, regions=[], sourceRun=None, needsReview=False, blockOnUndo=False)
                    if prior:
                        # Holds and regions come from the earlier inspection; decisions only from the people's current word.
                        carry.inherit(facts, (prior[2], None), prior[1])
                    word = carried.standing(db, None, item["name"], exclude=(root.name, item["id"]),
                                            deleted=deleted_run_ids(store.metadata(project)[0]), **use)
                    carried.apply(project, facts, word, db)
                    if prior or facts["needsReview"]:
                        carry.write(db, item["id"], facts)
                if unusable:
                    carried.sync(db, root)
                db.commit()
            # Materialize only the IDs. A live SELECT cursor would hold a read
            # transaction across inference and concurrent operator decisions.
            recipe.setdefault("projectId", project["id"])
            closed_since = []  # photos whose input closed between the judgement and its commit: judged once more
            for row in drift_watch.repeated(pending_rows(request, project, root, recipe, db, load_model, writes), closed_since):
                if stopping.is_set() or ledger().get(jid).state == "stopping":
                    break
                if times:
                    times.photo(db, row["id"])
                data, candidate = None, False
                model_root = Path(project["models_dir"]) / recipe["modelId"]
                try:
                    data = watch.secured_bytes(root, row["id"], row["digest"], watched=bool(recipe.get("watch")))
                    if stamp is None or carry.runtime_stamp(model_root) != stamp:
                        # The model files changed since the last photo. Read them again:
                        # the same model goes on, another one judges nothing (model_binding).
                        load_model(recipe, live=bool(recipe.get("watch")))
                    if refused:
                        raise refused
                    if recipe.get("policy") is None and time.monotonic() >= policy_due:
                        policy_due = time.monotonic() + POLICY_RETRY_SECONDS
                        with suppress(NotKnownYet):
                            read_policy(recipe)
                        use_policy(recipe)
                    if model_binding.stopped(project, recipe["modelId"]):
                        raise model_binding.Changed()  # noted by a line, a card or another inspection meanwhile
                    if used:
                        with writes.store(jid):  # querying the proof can also upgrade its schema
                            if not reuse or session_reuse.withdrawn(project, recipe["modelId"], files.digest):
                                reuse = session_reuse.proven(project, recipe["modelId"], files.digest)
                        if not reuse:
                            model_files.bind(runtime, files)
                    used = True
                    with writes.predicting(jid), model_files.using(files), watch_timing.measure(times, "model"):
                        result = routes._predict(
                            request,
                            project,
                            recipe["modelId"],
                            data,
                            row["name"],
                            policy_state=scoring_state,
                            runtime=runtime,
                        )
                    # What the model said, once and before any hold: the count asks for this, not for what stands later.
                    candidate = bool(result.get(field_evidence.ANSWER)) or pass_candidate(result, recipe)
                    result[field_evidence.ANSWER] = field_evidence.model_answer(result, recipe)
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
                except InspectionStopped:
                    return
                except model_binding.Changed as exc:
                    # The photo itself is sound: a person can pass or reject it.
                    result = dict(verdict="REVIEW", reason=exc.code, heldModelGood=False)
                except Exception as exc:
                    if record_wait.busy(exc):
                        raise
                    result = dict(
                        verdict="REVIEW",
                        reason=getattr(exc, "code", "processing_failed"),
                        processingError=getattr(exc, "code", "processing_failed"),
                        **({"keptFile": exc.kept} if getattr(exc, "kept", None) else {}),
                    )
                judged_by, unproven = identity, False
                if stamp is None or carry.runtime_stamp(model_root) != stamp:
                    # Changed while this photo was judged: no identity is recorded, and only a reject stands. The
                    # reject is the answer of the files that were compared, whatever the folder holds by now.
                    judged_by = None
                    # The same bytes before and after prove which files judged it. Without that it is evidence for nobody.
                    with writes.store(jid):  # a changed model can be noted in the project
                        same = files is not None and not failed(result) and model_binding.still(
                            project, recipe["modelId"], files.digest)
                    unproven = not same
                    if not failed(result) and result.get("verdict") != "NG":
                        # Not a held pass candidate either: an open pass rule would turn that into a pass below.
                        result.update(verdict="REVIEW", reason="changed_evidence" if same else model_binding.REASON,
                                      heldModelGood=False)
                details = None
                if data:
                    try:
                        details = carry.evidence(data, recipe, result, None if failed(result) else judged_by)
                        if files is not None and project["task"] == "classification":
                            # The bytes this photo was judged from, whatever the folder holds by now.
                            details["mapModel"] = files.digest
                        if project["task"] == "classification":
                            details["photoContent"] = hashlib.sha256(data).hexdigest()
                    except (ValueError, OSError, Image.DecompressionBombError):
                        pass
                prior = previous.get(("pixels", details["pixels"])) if details else None
                by_name = previous.get(("name", row["name"]))
                if by_name and (not prior or by_name[0] > prior[0]):
                    prior = by_name
                # Order decision commits against an operating-model change, and against the drift watch.
                # Admission and shutdown share a lock. A refused photo stays pending for the next start.
                with (_commit_state(project, jid, stopping, times) as current_state, drift_gate.commit(store.v2_dir(project)) as gate,
                      writes.store(jid, db), _verdict_write(times, db, root)):
                    if recipe.get("watch"):
                        carried.require_compared(project)
                    override = recipe["policyState"].get("autoOkOverride")
                    if override and result.get("verdict") == "OK" and current_state.get("autoOkOverride") != override:
                        result.update(verdict="REVIEW", reason="automatic_pass_override_revoked")
                    if model_binding.stopped(project, recipe["modelId"], current_state):
                        # The stop was recorded after this photo was judged and before its result is stored.
                        unproven = True
                        if not failed(result) and result.get("verdict") != "NG":
                            result.update(verdict="REVIEW", reason=model_binding.REASON, heldModelGood=False)
                    # What the people who decided this photo say now, read with the commit it leads to. A pass that
                    # still waits for its second person is no decision to repeat yet (``state``, as on the line).
                    carried.linked(db, data, (details or {}).get("pixels"))
                    word = carried.standing(db, (details or {}).get("pixels"), row["name"],
                                            fingerprint=(details or {}).get("fingerprint"), exclude=(root.name, row["id"]),
                                            deleted=deleted_run_ids(current_state), state=current_state,
                                            trial=bool(recipe.get("trial")), sorting=recipe.get("mode") == "sorting")
                    decided = bool(prior) or word["kind"] is not None
                    if decided and not details:
                        details = dict(pixels=None, fingerprint=None, regions=[], sourceRun=None,
                                       needsReview=False, blockOnUndo=False)
                    received_at = stored_values.moment(row["receivedAt"]) or recipe.get("receivedAt") or (
                        datetime.fromisoformat(recipe["createdAt"]).timestamp() if recipe.get("createdAt") else 0.)
                    result["receivedAt"] = received_at
                    # The files that judged this photo, for every later question about its pass (pass_stops.basis).
                    result["modelFingerprint"] = files.digest if files else None
                    if data is not None:
                        carry.record_digest(result, data)
                    # What this photo's arrival read of the holds; kept with the result for its copy.
                    result["driftSeen"] = (json.loads(row["driftSeen"] or "null") if recipe.get("watch")
                                           else recipe.get("driftSeen"))
                    drift_held = drift_watch.hold_since_arrival(current_state, recipe["modelId"], result["driftSeen"])
                    stream = drift_watch.input_of(recipe)
                    drift_reason = field_evidence.DRIFT_HOLD if drift_held else (
                        None if recipe.get("trial") else drift_watch.unwatched(
                            current_state, recipe["modelId"], stream, ledger=db))
                    crossed = not recipe.get("trial") and crossed_designation(current_state, recipe)
                    role_changed = crossed_normal_role(current_state, recipe) or crossed_good_classes(current_state, recipe)
                    missing_label = current_state.get("normalLabelRequired") or recipe["policyState"].get("normalLabelRequired")
                    rule_changed = crossed_pass_rule(current_state, recipe)
                    # A target change still needs the current target on a held candidate's
                    # record. Never credit a score admitted under the old rule or resample
                    # an existing rejection. The publication check below still forces review.
                    target_changed = (store.miss_rate_target(recipe["policyState"])
                                      != store.miss_rate_target(current_state))
                    if (not crossed and not role_changed and not missing_label and field_config and data and details
                            and (not rule_changed or (target_changed and result.get("verdict") != "NG"))
                            and not failed(result) and field_evidence.score_valid(result, recipe)):
                        digest = hashlib.sha256(data).hexdigest()
                        parent = str(Path(row["name"]).parent)
                        group = recipe.get("bundleId")
                        if not group and recipe.get("folder") and parent != ".":
                            group = next((part for part in reversed(Path(parent).parts) if part in groups), Path(parent).name)
                        config = field_evidence.current_controls(field_config, current_state, stream=stream,
                                                                 enforce_designation=True)
                        if project["task"] in ("detection", "segmentation"):
                            config = localization.check(project, config, carry.runtime_stamp(model_root))
                        config["inputsKnown"] = known
                        config["driftHeld"] = drift_held or config.get("driftHeld", False)
                        field_evidence.sync_reviews(db, current_state)
                        assignment = field_evidence.assign(db, config, digest, group, root.name,
                            field_evidence.fingerprint(data), rule_changed or not known or digest in hashes or group in groups,
                            result[field_evidence.ANSWER],
                            photo_score=field_evidence.photo_score(result, recipe),
                            rejected=result.get("verdict") == "NG",
                            received_at=received_at, unproven=unproven)
                        result["fieldAssignment"] = assignment
                        routed = field_evidence.route(result.get("verdict"), assignment,
                                                      held_good=held_model_good(result, recipe) and not decided)
                        if routed and candidate and not pass_candidate(result, recipe):
                            # A good that was taken back before (its files changed, the capture looks faulty) is no pass
                            # candidate that waits for the pass rule. The photo keeps the reason it was taken back for.
                            routed["heldModelGood"] = False
                            if routed.get("reason") == "pass_candidate_held":
                                routed["reason"] = result["reason"]
                        if routed:
                            result.update(routed)
                        # A random audit draw is always looked at again by a person.
                        if field_evidence.requires_new_review(assignment):
                            prior = decided = None
                    if not recipe.get("trial"):
                        # Automatic rejection held for this model (calibration.py): the reject goes to a person.
                        calibration.hold_reject(result, db, current_state, recipe["modelId"])
                    hold_pass(result, project, recipe, current_state, field_config, files)
                    if missing_label:
                        if not failed(result):
                            result.update(verdict="REVIEW", reason="normal_label_required", heldModelGood=False)
                        prior = decided = None
                    elif role_changed:
                        # A stale class is neither a good nor a bad judgement. Do not inherit one either.
                        if not failed(result):
                            result.update(verdict="REVIEW", reason="normal_label_changed", heldModelGood=False)
                        prior = decided = None
                    elif crossed or rule_changed:
                        # A -> B -> A invalidates the original admission too. A reject stands: only a
                        # result that could still pass is held for a person.
                        if not failed(result) and result.get("verdict") != "NG":
                            reason = "model_not_designated" if crossed else "pass_rule_changed"
                            result.update(verdict="REVIEW", reason=reason, heldModelGood=False)
                        prior = decided = None
                    # Nothing passes while something is hidden from the model, not even a repeated decision.
                    region_hidden = recipe.get("mode") != "sorting" and (
                        inspection_region.hidden(current_state) or inspection_region.hidden(recipe["policyState"]))
                    if drift_reason or region_hidden:
                        inherited_pass = decided and word["kind"] == "carry" and word["decision"] == "OK"
                        if inherited_pass:
                            prior = decided = None
                        hold_for_drift(result, inherited_pass, region_hidden, drift_reason)
                    if prior:
                        # Holds and reviewed regions follow the earlier inspection. A deletion after the
                        # initial history read still invalidates what it would have passed on.
                        carry.inherit(details, (prior[2], None), prior[1],
                                      archives=current_state.get("archivedInspections"))
                    repeated = None
                    if decided:
                        # The decision itself is repeated only while every person's current decision agrees.
                        repeated = carried.apply(project, details, word, db)
                        if repeated:
                            db.execute("update photos set decision=?,reviewer=?,reviewedAt=? where id=? and decision is null",
                                       (*repeated, row["id"]))
                            carried.record_copy(db, root.name, row["id"], details, repeated[0],
                                                trial=bool(recipe.get("trial")), sorting=recipe.get("mode") == "sorting")
                    if (not recipe.get("trial") and not field_config and not crossed and not role_changed
                            and not missing_label and not rule_changed and data and details and not failed(result)
                            and not (repeated and repeated[0] == "NG")):
                        from . import reject_samples
                        reject_samples.inspection(result, recipe, current_state, data, received_at)
                    # Both rules must allow an automatic pass: a carried decision that stands (above) and the pass
                    # invariant of the task type (here). Either one withdrawing leaves the photo with a person.
                    pass_invariant.enforce(result, project["task"])
                    if result.get("fieldAssignment"):
                        field_evidence.withheld(result["fieldAssignment"], result["verdict"] == "OK" and not (
                            details.get("needsReview") or details.get("sourceRun")))
                    if details:
                        carry.write(db, row["id"], details)
                    explain_hold(result, recipe)
                    result["defectScore"] = defect_score(result, recipe)
                    if details and details.get("sourceRun"):
                        # A carried decision adds no review work to the hold.
                        result["heldModelGood"] = False
                    db.execute(
                        "update photos set result=? where id=?",
                        (json.dumps(result), row["id"]),
                    )
                    if result.get("processingError") == watch.CHANGED:
                        watch.give_up(db, row["id"], row["name"], received_at, watch.clock(root).now())
                    if recipe.get("watch"):
                        ended_at = watch.clock(root).now()   # before ``owed``, which this can change
                        watch_progress.finished(db, received_at - watch.clock(root).owed["run"], ended_at)
                    drift_watch.note(db, root.parent.parent, f"{root.name}-{row['id']}", stream=stream,
                                     aside=drift_held and not drift_watch.held(current_state, recipe["modelId"]))
                    carried.first_record(project, db, root, recipe, row["id"], data)
                    if (not drift_reason and (result.get("verdict") == "OK" or repeated and repeated[0] == "OK")
                            and gate.shut(lambda held: drift_watch.closed(
                                current_state, recipe["modelId"], stream, result["driftSeen"], ledger=db, gate=held))):
                        db.rollback()
                        closed_since.append(row)
                        continue
                    db.commit()
                if times:
                    times.end("photos")
                unstarted.stored(project, jid)
                if data:
                    from . import evaluation_newness
                    with writes.store(jid):
                        evaluation_newness.keep(project, data)  # what a later evaluation sheet compares
        if stopping.is_set():
            # Left as it is, running: the photos not judged yet are processed after the next start.
            return
        if recipe.get("watch") and not finish_stop(request, project, root, recipe, writes):
            return
        with _guard, writes.store(jid):
            transition(
                jid, "abort" if ledger().get(jid).state == "stopping" else "complete"
            )
    except InspectionStopped:
        return
    except Exception as exc:
        if stopping.is_set():
            return
        comparing = isinstance(exc, ApiV2Error) and exc.code == carried.CHECK_RUNNING
        moment = comparing or unstarted.passing(exc)   # it is met in every round while it lasts: where the inspection waits, ``wait`` says it
        if not moment:
            logging.exception("Inspection worker failed")
        if not recipe and unread(project, root):
            if moment:
                unstarted.wait(project, jid, exc)
            _unread.add(root)  # a stop stays open, a live inspection goes on
            again = True
            return
        if (moment and recipe.get("watch") and (record_wait.busy(exc) or comparing or not carried.ready(project))
                and ledger().get(jid).state == "running"):
            unstarted.wait(project, jid, exc)
            again = True
            return
        if moment and (recipe.get("watch") and not unstarted.waits(project, jid) or ledger().get(jid).state == "stopping"):
            logging.error("Inspection worker failed", exc_info=exc)
        if recipe.get("watch") and ledger().get(jid).state == "stopping":
            if not finish_stop(request, project, root, recipe, writes):
                return
        with suppress(InspectionStopped), _guard, writes.store(jid):
            if ledger().get(jid).state == "stopping":
                transition(jid, "abort")
            elif recipe.get("watch") and moment and unstarted.waits(project, jid) and ledger().get(jid).state == "running":
                unstarted.wait(project, jid, exc)
                again = True
            elif recipe.get("watch") and ledger().get(jid).state == "running":
                try:
                    with connection(root) as db:
                        watch_schema(db)
                        db.execute("delete from watch_error")
                        watch.record_stop(db)
                        db.execute("insert into watch_error values(?)", (_watch_failure(root, exc),))
                except sqlite3.OperationalError as also:
                    if not (moment and unstarted.passing(also)):
                        raise
                    unstarted.wait(project, jid, also)   # not even that it stops can be stored: it goes on when it can
                    again = True
                    return
                if owner:
                    owner.close()
                    owner = None
                _workers.discard(root)
                released = True
                return
            elif shut := unstarted.shut(root, exc):
                # The file stopped opening or taking writes: no fault of the inspection, which goes on when it is well.
                if unstarted.passing(shut):
                    unstarted.wait(project, jid, shut)
                else:
                    unstarted.inspection_unreadable(project, jid, shut)
                again = True
            else:
                transition(jid, "fail")
    finally:
        if owner:
            owner.close()
        if not released:
            with _guard:
                _workers.discard(root)
        if not again:
            writes.watches.finish(root)
            unstarted.waited(project, jid)
        if again and not stopping.is_set():
            launch_later(request, project, root, writes)


def start(request, project, model_id, sources, folder=None, options=None, bundle_id=None, folder_identity=None,
          *, copy_identity=None, folder_id=None, last_look=nullcontext):
    from . import model_manifests
    with model_manifests.pin(project):
        return stage_run(request, project, model_id, sources, folder, options, bundle_id, folder_identity,
                         copy_identity=copy_identity, folder_id=folder_id, last_look=last_look)


def _classification_roles(project, model_id, state, *, meta=None, labels=()):
    if meta is None:
        root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
        meta = model_description.require(project, model_id) if root else {}
        meta = meta or {"classes": list(labels)}
    classes = meta.get("classes", labels)
    roles = _evaluation_class_semantics(meta, "classification")["roles"]
    source = state if "photos" in state else store.without_photos(state, store.metadata(project)[1])
    return classes, project_normal_classes(classes, source, roles)


def lacks_one_good_class(project, state, *, meta=None, model_id=None, learned=()):
    """The project has a good label, and the model knows neither it nor a standing earlier name of it, or more than one of
    them, or the project is asked for its good label (``normalLabelRequired``). Such a model is no sorter and no judge: at every
    door its photos go to a person (``normal_label_changed``, and ``normal_label_required`` for the project). A model of
    an earlier format has no record of its classes: those of its evaluation (``learned``) stand for them, or the labels of the
    project, as for its mode."""
    return project["task"] == "classification" and not one_good_class(
        state, _classification_roles(project, model_id, state, meta=meta, labels=learned or state.get("labels", []))[1])


def _classification_plan(project, model_id, state, *, meta=None, labels=()):
    classes, normal = _classification_roles(project, model_id, state, meta=meta, labels=labels)
    return classes, "inspection" if normal or state.get("normal_label") or state.get("normalLabelRequired") else "sorting"


def classification_mode(project, model_id, state, *, meta=None):
    """Show the same mode as a new inspection. A project label alone cannot resolve old names or saved roles."""
    if project.get("task") != "classification" or not model_id:
        return None
    try:
        classes, mode = _classification_plan(project, model_id, state, meta=meta)
    except (model_description.Unread, OSError, ValueError, TypeError, AttributeError, StarletteHTTPException):
        # A damaged or unavailable record must not turn the project page into a sorting claim.
        # Starting an inspection still calls the strict reader and its existing model checks.
        return None
    return mode if classes else None


def freeze_policy(project, model_id, folder=None, *, defer=False):
    from . import field_evidence
    state, counts = store.metadata(project)
    frozen = {
        key: state.get(key)
        for key in ("review_threshold", "normal_label", "autoOkOverride","directionEnabled", "calibrations")
    }
    frozen.update(
        missRateTarget=store.miss_rate_target(state),
        fieldPendingHours=state.get("fieldPendingHours", 24),
        fieldAuditPercent=state.get("fieldAuditPercent", field_evidence.DEFAULT_AUDIT_PERCENT),
        goodOnlyStartingMode=state.get("goodOnlyStartingMode", field_evidence.DEFAULT_GOOD_ONLY_MODE),
        secondCheckPercent=review_claims.percent(state),
        photos={},
        labels=sorted(set(model_description.catalogue_labels(state)) | set(counts.get("labels", {})),key=str.casefold),
        normal_aliases=label_names.good_aliases(store.without_photos(state, counts)),
        normalRevision=state.get("normalRevision", 0),
        passRuleRevision=state.get("passRuleRevision", 0),
        explicit_roles=store.explicit_roles(state),
    )
    if project["task"] in ("classification", "detection", "segmentation"):
        frozen.update(photoLabels=state["photoLabels"], labelRenames=state.get("labelRenames", []))
    if state.get("normalLabelRequired"):
        frozen["normalLabelRequired"] = True
    if others := label_names.of_others(store.without_photos(state, counts)):  # Only there if there are any: evidence is bound to this policy.
        frozen["namesOfOthers"] = sorted(others)
    frozen[inspection_region.KEY] = state.get(inspection_region.KEY)
    classes = frozen["labels"]
    mode = "inspection"
    if project["task"] == "classification":
        classes, mode = _classification_plan(project, model_id, frozen, labels=classes)
    elif project["task"] in ("detection", "segmentation"):
        classes = model_description.require(project, model_id).get("classes") or []
    return dict(
        modelId=model_id,
        holdCountRecorded=True,
        task=project["task"],
        mode=mode,
        classes=classes,
        policyState=frozen,
        policy=None if defer else run_policy(project, model_id, frozen),
        createdAt=datetime.now(timezone.utc).isoformat(),
        folder=folder,
    )


MAX_INSPECTION_FILES = 5_000
MAX_INSPECTION_BYTES = 4 * 1024**3
# Bound multipart framing while accepting a full batch of photo bytes.
MAX_MULTIPART_OVERHEAD = MAX_INSPECTION_FILES * 8 * 1024
UPLOAD_LIMIT_NOTE = "한 번에 사진 5,000장, 합계 4 GiB 이하로 나누어 선택하십시오."


def _stage_photos(db, stage, sources):
    total = count = 0
    for i, (name, stream) in enumerate(sources, 1):
        if i > MAX_INSPECTION_FILES:
            raise ApiV2Error(413, "too_large", UPLOAD_LIMIT_NOTE)
        size = 0
        with (stage / str(i)).open("wb") as dest:
            while chunk := stream.read(1024 * 1024):
                total += len(chunk)
                size += len(chunk)
                if total > MAX_INSPECTION_BYTES:
                    raise ApiV2Error(413, "too_large", UPLOAD_LIMIT_NOTE)
                dest.write(chunk)
        reason = "too_large" if size > routes.MAX_FILE_BYTES else "unreadable" if size == 0 else None
        try:
            with Image.open(stage / str(i)) as image:
                require_original(image)
        except ApiV2Error as exc:
            if exc.code not in INPUT_GUIDANCE:
                raise
            reason = reason or exc.code
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass  # Retain the existing unreadable-file review path.
        result = json.dumps(dict(verdict="REVIEW", reason=reason, processingError=reason)) if reason else None
        db.execute(
            "insert into photos(id,name,result) values(?,?,?)",
            (i, name, result),
        )
        count = i
    return count


def is_trial(project, model_id):
    """A one-off inspection with any model but the operating one is a trial (비운영 검사)."""
    return model_id != model_kind.active_model(project, store.read_state(project))


def pass_hold(facts):
    """Why a photo that the model would pass goes to a person by the policy of its model (``policy_view``), or None.

    A held pass criterion names the photo a held pass candidate. The region is the reason only when it alone holds."""
    if facts and facts.get("automaticPassSuspended") is False:
        return None
    criterion = (facts or {}).get("passCriterion") or {}
    region_only = facts and facts.get("regionHeld") and (
        criterion.get("rule") != "held" or designation.held_reason(criterion) == inspection_region.CHANGED_REASON)
    return inspection_region.CHANGED_REASON if region_only else "pass_candidate_held"


def stage_run(request, project, model_id, sources, folder=None, options=None, bundle_id=None, folder_identity=None,
              *, copy_identity=None, folder_id=None, last_look=nullcontext):
    """``last_look()`` is entered for the moment in which the job is written; what it raises refuses the start."""
    received = getattr(getattr(request, "state", None), "inspection_received_at", time.time())
    # Text-reading projects support explicit batch reading through the folder/upload adapter.
    kind = "ocr" if project["task"] == "text_reading" and not options else "inspection"
    routes._model(request, project, model_id, kind=kind)
    from . import drift_watch
    arrived = getattr(getattr(request, "state", None), "inspection_drift_seen", None)
    with localization_gate.start_lock(project, model_id) as refusal:
        # An upload can finish long after the operator confirmed the displayed model.
        # Check that snapshot under the same lock as the trial/operating decision.
        if expected := request.headers.get("if-match"):
            if request.headers.get("x-mv-approval-preview") == "1":
                # The assistant confirmed the full project, including its photos and jobs.
                from .approval_revision import revision
                current = revision(store.read_state(project))
            else:
                from . import photo_pages
                with photo_pages.connection(project) as db:
                    state, _ = photo_pages.metadata(db)
                    state["jobs"] = photo_pages.records(db, "jobs")
                current = routes._policy_revision(state)
            if expected != current:
                raise ApiV2Error(409, "inspection_policy_changed",
                                 "검사 모델이나 판정 기준이 바뀌었습니다. 현재 설정을 확인한 뒤 검사를 시작하십시오.")
        model_version.require(project, model_id)
        if options:
            designation.require_designated(project, model_id, "watch")
        spec = freeze_policy(project, model_id, folder, defer=True)
        spec[carry.RECORDS] = True
        spec["receivedAt"] = received
        spec["driftSeen"] = arrived or drift_watch.arrival(store.metadata(project)[0])
        spec["designationRevision"] = watch_designation(store.metadata(project)[0])[1]
        if not options:
            spec["trial"] = is_trial(project, model_id)
        if refusal and not spec.get("trial"):
            raise ApiV2Error(409, "model_may_not_inspect", refusal["message"], details={"reason": refusal["reason"]})
    if bundle_id:
        spec["bundleId"] = bundle_id
    if folder_id:
        spec["folderId"] = folder_id
    spec["policyPending"] = True
    if sources is None:
        spec["folderIdentity"] = folder_identity
    if options:
        spec["watch"] = options
        spec["watchFolderIdentity"] = folder_identity
        spec["watchCopyIdentity"] = copy_identity
    entry = _model_entry(project, model_id)
    spec.update(displayName=display_names.run_name(spec),
                modelDisplayName=display_names.model_reference(project, model_id, entry=entry))
    key = getattr(getattr(request, "state", None), "inspection_key", None)
    if key:
        spec["requestDigest"], spec["inputDigest"] = key
        spec["receiptModelName"] = display_names.inspection_model_name(spec, display_names.display_zone(request), entry)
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
            inspection_counts.initialize(db)
            count = _stage_photos(db,stage,sources or ())
            carried.mark_schema(db)  # after the photos are stored: nothing before this needs following
            if options:
                watch.initialize(db)
            elif sources is not None and not count:
                raise ApiV2Error(422, "no_files", "사진을 선택하십시오.")
        # The order of locks: project, then folder registry, then job ledger. An import holds its project for minutes
        # and opens the registry inside, so whoever holds the registry never waits for a project.
        with store.project_lock(project), last_look():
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
                **({"idempotency_key": key[0]} if key else {}),
            )
            published.rename(root)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    launch(request, project, root)
    return dict(id=jid, mode=spec["mode"], modelId=model_id, displayName=spec["displayName"],
                modelDisplayName=display_names.inspection_model_name(spec, display_names.display_zone(request), entry),
                trial=bool(spec.get("trial")))


def _read_arrival(request):
    """What the drift holds are when the request arrives, before its photos are received (drift_watch.arrival)."""
    from . import drift_watch
    state = store.metadata(routes._project(request))[0]
    request.state.inspection_drift_seen = drift_watch.arrival(state)


class InspectionUploadRoute(APIRoute):
    """Set inspection limits before FastAPI reads and validates the files field."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def receive_photos(request: Request):
            request.state.inspection_received_at = time.time()
            await run_in_threadpool(_read_arrival, request)
            received = 0
            limit = MAX_INSPECTION_BYTES + MAX_MULTIPART_OVERHEAD

            async def bounded_receive():
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > limit:
                    # A multipart failure closes any temporary files already opened.
                    raise MultiPartException("upload too large")
                return message

            incoming = Request(request.scope, bounded_receive)
            try:
                # Starlette caches the parsed form on this request. The regular
                # FastAPI handler still validates, charges and closes the files.
                await incoming.form(max_files=MAX_INSPECTION_FILES, max_fields=0)
            except ClientDisconnect:
                raise ApiV2Error(409, "upload_interrupted", "사진 전송이 중단되었습니다. 다시 시도하십시오.") from None
            except (MultiPartException, StarletteHTTPException) as exc:
                if received > limit or "Too many files" in str(exc):
                    raise ApiV2Error(413, "too_large", UPLOAD_LIMIT_NOTE) from None
                raise ApiV2Error(422, "invalid_request", "전송한 사진을 읽지 못했습니다. 사진을 다시 선택하십시오.") from None
            return await handle(incoming)

        return receive_photos


def _received(request, project, number, fingerprint=None):
    context = dict(workspace_id="local", project_id=project["id"], actor_id=actor(request), mode="local")
    row = ledger().reserved(context, project["project_dir"], "inspection", number)
    if row is None:
        return None
    if row["id"] in deleted_run_ids(store.metadata(project)[0]):
        raise one_press.deleted("검사")
    spec = json.loads(row["spec_json"])
    if fingerprint is not None:
        one_press.check(spec.get("inputDigest"), fingerprint)
    return dict(id=row["id"], modelId=spec["modelId"], mode=spec["mode"], trial=bool(spec.get("trial")),
                displayName=spec.get("displayName"), modelDisplayName=spec.get("receiptModelName", spec.get("modelDisplayName")),
                idempotentReplay=True)


def _once(request, project, kind, model_id, inputs, begin):
    number = one_press.number(request, kind)
    if not number:
        return begin()
    with one_press.admission(number):
        fingerprint = one_press.digest([model_id, inputs(), request.headers.get("if-match")])
        if previous := _received(request, project, number, fingerprint):
            return previous
        request.state.inspection_key = (number, fingerprint)
        return begin()


def _uploaded_inputs(files, bundle):
    # Compare the submitted bytes, never read a saved inspection's photos.
    values = []
    for upload in files:
        digest = hashlib.sha256()
        while chunk := upload.file.read(1024 * 1024):
            digest.update(chunk)
        upload.file.seek(0)
        values.append([upload.filename, digest.hexdigest()])
    return [bundle, values]


def inspect_uploaded(
    project_id: str,
    model_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    bundleId: str | None = Query(default=None, min_length=1, max_length=128),
):
    project = routes._project(request)

    def begin():
        charge(request, files)
        return start(request, project, model_id,
                     ((Path(f.filename or "photo").name, f.file) for f in files), bundle_id=bundleId)

    return _once(request, project, "upload", model_id, lambda: _uploaded_inputs(files, bundleId), begin)


router.add_api_route(
    "/models/{model_id}/inspections/upload",
    inspect_uploaded,
    methods=["POST"],
    route_class_override=InspectionUploadRoute,
    status_code=202,
    response_model=InspectionReceipt,
    openapi_extra=policy("upload", upload="files"),
)


class Folder(BaseModel):
    folder: str
    folderMark: str | None = None
    bundleId: str | None = Field(default=None, min_length=1, max_length=128)


def _directory_error(error):
    # fwalk silently skips an inaccessible subtree by default.
    raise error


def folder_sources(root_fd, check=None):
    for directory, _, names, fd in os.fwalk(".", follow_symlinks=False, dir_fd=root_fd, onerror=_directory_error):
        if check is not None:
            check(fd)  # something can be mounted below the registered folder
        for name in sorted(names):
            if Path(name).suffix.lower() not in SUFFIXES:
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                continue
            expected = signature(info)
            handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(handle, "rb") as stream:
                if signature(os.fstat(handle)) != expected:
                    raise FileChanged
                yield str(Path(directory) / name), stream
                if (stream.tell() != info.st_size or signature(os.fstat(handle)) != expected
                        or signature(os.stat(name, dir_fd=fd, follow_symlinks=False)) != expected):
                    raise FileChanged


def _folder_failure(exc):
    # Store no paths, filenames or raw system messages in a project's public receipt.
    if isinstance(exc, ApiV2Error):
        if exc.code == "too_large":
            return "하위 폴더까지 합해 한 번에 사진 5,000장, 4 GiB 이하로 폴더를 나누어 검사하십시오."
        if exc.code == "no_files":
            return "검사할 사진이 없습니다. 입력 폴더와 사진 형식을 확인하십시오."
        if exc.code == "folder_holds_product_data":
            return exc.message
        if exc.code in {"folder_changed", "folder_missing", "not_found", "folder_outside_roots", "folder_symlink"}:
            return "등록된 입력 폴더를 확인할 수 없습니다. 관리자에게 폴더 등록 확인을 요청하십시오."
    if isinstance(exc, (FileChanged, FileNotFoundError)):
        return "접수 중에 입력이 바뀌었습니다. 사진을 모두 저장한 뒤 다시 검사하십시오."
    return "사진과 하위 폴더의 읽기 권한, 연결 상태와 서버 저장 공간을 확인하십시오."


def _receive_folder(request, db, root, recipe, identity):
    """Publish one complete batch. No inference or visible photo rows before the final commit."""
    if db.execute("select 1 from photos limit 1").fetchone():
        raise RuntimeError("Folder intake already has committed photos")
    published, waiting = 0, []
    recipe.pop("stopReason", None)
    decision_records.attach(db, root.parent.parent)

    def sources(fd):
        lying = restored_passes.lying(db, recipe["folder"], fd)
        for number, (name, stream) in enumerate(folder_sources(fd, registry.own_folders(request).refuse), 1):
            if lying is None or os.fstat(stream.fileno()).st_ctime_ns <= lying:
                waiting.append(number)
            yield name, stream

    try:
        with TemporaryDirectory(prefix=".receiving-", dir=root) as temporary:
            stage = Path(temporary)
            with registry.registered(request, "input", recipe["folder"]) as (_, fd):
                st = os.fstat(fd)
                if [st.st_dev, st.st_ino] != identity:
                    raise ApiV2Error(409, "folder_changed", "등록한 검사 폴더가 변경되었습니다.")
                count = _stage_photos(db, stage, sources(fd))
                if not count:
                    raise ApiV2Error(422, "no_files", "검사할 사진이 없습니다.")
            for number in range(1, count + 1):
                (stage / str(number)).replace(root / str(number))
                published = number
        db.execute("UPDATE run SET spec=?", (json.dumps(recipe),))
        restored_passes.wait_for_a_person(db, root.name, waiting)
        db.commit()
    except Exception as exc:
        db.rollback()
        if not db.execute("select 1 from photos limit 1").fetchone():
            for number in range(1, published + 1):
                (root / str(number)).unlink(missing_ok=True)
            db.execute("UPDATE run SET spec=json_set(spec,'$.stopReason',?)", (_folder_failure(exc),))
            db.commit()
        raise


@router.post(
    "/models/{model_id}/inspections/folder",
    status_code=202,
    response_model=InspectionReceipt,
    openapi_extra=policy("write", Folder),
)
def inspect_folder(project_id: str, model_id: str, request: Request, body: Folder):
    request.state.inspection_received_at = time.time()
    _read_arrival(request)
    project = routes._project(request)
    return _once(request, project, "folder", model_id, body.model_dump,
                 lambda: _begin_folder(request, project, model_id, body))


def _begin_folder(request, project, model_id, body):
    # The folder counts as in use until the job is in the ledger. The registry itself stays free: admission waits
    # for the project, which a long label import can hold for minutes.
    with registry.registered(request, "input", body.folder, mark=body.folderMark,
                             use=dict(project=project["project_dir"], watch=False)) as opened:
        st = os.fstat(opened[1])
        return start(request, project, model_id, None, folder=body.folder, bundle_id=body.bundleId,
                     folder_identity=[st.st_dev, st.st_ino], folder_id=opened.registration)


# One watch per input folder. ``_watch_input`` refuses the second start at once, also while the first still waits for its
# project and nothing of it is written, but only this process sees it. ``_only_watch`` looks again while the job is
# written and holds the registry, which one process at a time can: another server program can use the same data.
_watch_starts = set()  # input folders of the watches being admitted, by path and by the folder itself
_watch_starts_guard = threading.Lock()


def _watch_in_use():
    return ApiV2Error(409, "watch_input_in_use", "이 입력 폴더를 사용하는 실시간 검사가 이미 있습니다.")


def _refuse_second_watch(request, source, identity, db=None):
    """Compare with the watches in the job ledger, by the folder itself and by its registered path."""
    project_root = Path(request.app.state.project_dir).resolve()
    watches = [spec for job in ledger().active("inspection")
               if Path(job["project_key"]).resolve().parent == project_root
               and (spec := stored_values.recipe(json.loads(job["spec_json"]))).get("watch")]
    if any(spec.get("watchFolderIdentity") == identity for spec in watches):
        raise _watch_in_use()
    if watches:
        with registry.registry(request) if db is None else nullcontext(db) as catalog:
            inputs = dict(tuple(row) for row in catalog.execute("select name,input from folders where input is not null"))
        if any(path and registry.absolute(path) == source
               for path in (inputs.get(spec.get("folder")) for spec in watches)):
            raise _watch_in_use()


@contextmanager
def _watch_input(request, source, fd):
    """One watch per input folder, counting those that are not in the job ledger yet."""
    opened = os.fstat(fd)
    identity = [opened.st_dev, opened.st_ino]
    project_root = Path(request.app.state.project_dir).resolve()
    # The path as well: the folder at it can be replaced while the first of two watches is being admitted.
    keys = {(project_root, *identity), (project_root, source)}
    with _watch_starts_guard:
        if keys & _watch_starts:
            raise _watch_in_use()
        _watch_starts.update(keys)
    try:
        _refuse_second_watch(request, source, identity)
        yield identity
    finally:
        with _watch_starts_guard:
            _watch_starts.difference_update(keys)


@contextmanager
def _only_watch(request, source, identity):
    """No other watch of this folder is in the job ledger, and none gets there before this one is."""
    with registry.registry(request) as db:
        _refuse_second_watch(request, source, identity, db)
        yield


RESTORED_WATCH = "복원 또는 데이터 폴더 이동 뒤 중지되었습니다. 폴더 승인을 다시 받은 뒤 시작하십시오."


@router.post("/models/{model_id}/inspections/watch", status_code=202, response_model=InspectionReceipt,
             openapi_extra=policy("destructive", watch.Watch))
def start_watch(project_id: str, model_id: str, request: Request, body: watch.Watch):
    project = routes._project(request)
    return _once(request, project, "watch", model_id, body.model_dump,
                 lambda: _begin_watch(request, project, model_id, body))


def _begin_watch(request, project, model_id, body):
    use = dict(project=project["project_dir"], watch=True)
    with ExitStack() as folders:
        # Both names are looked up and held before either folder is opened.
        reserve = [("output", body.copyTo)] if body.copyTo else []
        source, fd = opened = folders.enter_context(
            registry.registered(request, "input", body.folder, use=use, reserve=reserve,
                                mark=body.folderMark, output_mark=body.copyToMark))
        identity = folders.enter_context(_watch_input(request, source, fd))
        copy_identity = None
        if body.copyTo:
            dest, output = copies = folders.enter_context(registry.registered(request, "output", body.copyTo, use=use,
                                                                 mark=body.copyToMark))
            registry.overlap(source, dest)
            registry.confirmed(copies)
            st = os.fstat(output)
            copy_identity = [st.st_dev, st.st_ino]
        return start(request, project, model_id, (), body.folder,
                     body.model_dump(exclude={"folderMark", "copyToMark"}), folder_identity=identity,
                     copy_identity=copy_identity, folder_id=opened.registration,
                     last_look=lambda: _only_watch(request, source, identity))


@contextmanager
def _restored_input(request, root):
    """A person starts a watch again that a restore or a move of the data folder stopped (team_restore.settle)."""
    with connection(root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
    if not spec.get("watch"):
        raise ApiV2Error(409, "not_watching", "실시간 검사를 선택하십시오.")
    with ExitStack() as folders:
        try:
            use = dict(project=routes._project(request)["project_dir"], watch=True)
            output = spec["watch"].get("copyTo")
            reserve = [("output", output)] if output else []
            source, fd = opened = folders.enter_context(
                registry.registered(request, "input", spec["folder"], use=use, reserve=reserve))
            identity = folders.enter_context(_watch_input(request, source, fd))
            copy_identity = None
            if output:
                dest, out = copies = folders.enter_context(registry.registered(request, "output", output, use=use))
                registry.overlap(source, dest)
                registry.confirmed(copies)
                st = os.fstat(out)
                copy_identity = [st.st_dev, st.st_ino]
            folders.enter_context(_only_watch(request, source, identity))
        except ApiV2Error as exc:
            if exc.code == "folder_outside_roots":
                raise ApiV2Error(409, "watch_folder_unapproved", RESTORED_WATCH) from exc
            raise
        yield identity, copy_identity, opened.registration


@router.post("/inspections/{jid}/watch/{action}", responses={200: {"model": InspectionStatus}},
             openapi_extra=policy("destructive"))
@folder_facts.with_own_output
def watch_control(project_id: str, jid: str, action: Literal["pause", "resume"], request: Request,
                  expectedStop: int | None = None):
    root = context(request, jid)
    project = routes._project(request)
    with ExitStack() as stack:
        identity = None
        if action == "resume" and ledger().get(jid).state == "interrupted":
            identity = stack.enter_context(_restored_input(request, root))
        stack.enter_context(_guard)
        db = stack.enter_context(connection(root))
        if not db.execute("select 1 from sqlite_master where name='watch_state'").fetchone():
            raise ApiV2Error(409, "not_watching", "실시간 검사를 선택하십시오.")
        if identity is None and ledger().get(jid).state not in ("accepted", "running"):
            raise ApiV2Error(409, "job_finished", "종료되는 실시간 검사는 변경할 수 없습니다.")
        db.execute("begin immediate")
        if action == "resume" and expectedStop is not None and expectedStop != (number := watch.stop_number(db)):
            paused = bool(db.execute("select paused from watch_state").fetchone()[0])
            stop_message = watch_error(db) or ("일시 정지" if paused else None)
            raise ApiV2Error(409, "stop_changed", "검사 중지 상태가 바뀌었으므로 중지 사유를 다시 확인하십시오.",
                             details=dict(stopNumber=number, stopReason=stop_message, paused=paused))
        watch.ensure_activity(db)
        if action == "resume":
            watch_schema(db)
            db.execute("delete from watch_error")
            db.execute("update input_activity set resumed=?", (time.time(),))
        if identity is not None:
            # The same folder can have another device and file number on this server or after the move.
            source, copy, registration = identity
            db.execute("""update run set spec=json_set(spec,'$.watchFolderIdentity',json(?),
                          '$.watchCopyIdentity',json(?),'$.folderId',?)""", (json.dumps(source), json.dumps(copy), registration))
        if action == "pause":
            watch.record_stop(db)
        db.execute("update watch_state set paused=?", (action == "pause",))
        db.commit()
        watch_journal.set_paused(root, action == "pause")   # the looks beside the judging ask there
        if identity is not None:
            # The registry still excludes a competing start. Publish the new folders and resume atomically.
            book = ledger()
            book.transition(jid, book.get(jid).revision, "resume", watch_folders=identity)
        if action == "resume":
            launch(request, project, root)
    summary = status(root, project=project, check_state=getattr(request.state, "inspection_check_state", None),
                     tell_waiting=getattr(request.state, "tell_waiting", True), reader=actor(request))
    live_copies.inspection_warnings(project, [summary])
    return _status_for_reader(summary, display_names.display_zone(request))


def context(request, jid):
    project = routes._project(request)
    root = receipt(project, jid, archives=getattr(request.state, "inspection_archives", None))
    launch(request, project, root)
    return root


def failed(item):
    return bool(item.get("processingError") or item.get("reason") in {
        "processing_failed", "unreadable", "too_large", "engine_error", "model_evidence_unavailable", "model_not_ready"
    })


def without_photo(item):
    """A published photo whose bytes were gone before it was inspected (``watch``): there is nothing to judge."""
    return item.get("processingError") in watch.WITHOUT_PHOTO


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


def pass_candidate(item, spec):
    """Does the result pass the photo, or would it if automatic pass were open?"""
    return item.get("verdict") == "OK" or bool(held_model_good(item, spec))


def passes_without_the_lock(result):
    """A pass, or a candidate that only the release lock holds: the later questions of its own (the stored evaluation,
    the region, a trial) are asked of it all the same, so that their reason is the one a person reads."""
    from . import field_evidence

    return result.get("verdict") == "OK" or (
        result.get("verdict") == "REVIEW" and result.get("reason") == "pass_candidate_held"
        and field_evidence.held_by_release_only(result.get("fieldAssignment") or {}))


def held_model_good(item, spec):
    if item.get("verdict") != "REVIEW" or failed(item):
        return False
    if "heldModelGood" in item:
        return item["heldModelGood"]
    if item.get("reason") in {"automatic_pass_suspended", "automatic_pass_override_revoked", "trial_run", "pass_candidate_held",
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
    result = stored_values.photo_text(item.pop("result"))
    item.update(result)
    if stored_values.marks(result):
        return stored_values.apply_photo(item)
    if "failThreshold" in item:
        item["reason"] = anomaly.review_reason(item)
    elif (item.get("verdict") == "REVIEW" and item.get("reason") == "low_confidence"
          and item.get("verdictAtThreshold") == "OK" and item.get("heldModelGood") is True
          and not item.get("sampleOf") and not failed(item)):
        # Earlier runs assigned the generic reason before recording the hold. Keep the
        # stored event intact and describe the recorded pair of verdicts on read.
        item["reason"] = "pass_candidate_held"
    if failed(item):
        item["verdict"] = "REVIEW"
        # Historical accepts of failed photos remain in the stored projection
        # and audit history, but are never emitted as accepted results.
        if item["decision"] != "NG":
            item.update(decision=None, reviewer=None, reviewedAt=None)
    return item


def checked_result(item, details):
    """Do not issue a new decision, score or release using an invalidated legacy prediction."""
    issue = details.get("inputIssue")
    model_issue = details.get("modelInputIssue")
    if not issue and not model_issue:
        return item
    keep = {"id", "name", "decision", "reviewer", "reviewedAt", "photoDigest"}
    current = {k: v for k, v in item.items() if k in keep}
    if (issue and current.get("decision") != "NG") or details.get("needsReview"):
        current.update(decision=None, reviewer=None, reviewedAt=None)
    if not issue:
        # The picture itself is readable. A person can judge it independently.
        return dict(current, verdict="REVIEW", reason="legacy_model_inputs", defectScore=None)
    return dict(current, verdict="REVIEW", processingError=issue, reason=issue)


def category(item, mode):
    return item["decision"] or (
        item["prediction"]
        if mode == "sorting" and item["verdict"] is None
        else item["verdict"]
    )


def run_policy(project, model_id, state):
    try:
        return policy_view(project, model_id, state)
    except NotKnownYet:
        raise   # an unavailable policy holds every pass, but the page would show it as an answer
    except (ApiV2Error, OSError, ValueError, KeyError, RuntimeError):
        logging.getLogger(__name__).warning("Inspection model policy is unavailable", exc_info=True)
        return None


def policy_view(project, model_id, state):
    from .localization_gate import current as spatial_policy
    model_description.require(project, model_id)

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
        # Legacy models have one boundary. A recorded null means there is no reject edge.
        defect_threshold = facts.get("failThreshold", threshold)
        normal = "good"
        suspended = bool(facts["reason"] and not facts["autoOkOverride"])
    elif task in ("segmentation", "detection"):
        facts = spatial_policy(project, model_id, state)
        threshold = facts["threshold"]
        suspended = facts["reviewAllNormal"]
    elif task == "classification":
        model = classifier(model_id, Path(project["models_dir"]))
        # Also resolve a legacy checkpoint's implicit good class for its inspection receipt.
        # A missing or ambiguous role cannot be replayed as a single good class in a report.
        _, normal_names = _classification_roles(
            project, model_id, state, meta=model.metadata if model else None,
            labels=store.all_labels(state) if not model else ())
        normal = next(iter(normal_names)) if len(normal_names) == 1 else None
        if normal_names:
            suspended, defect_threshold = True, threshold
        facts = routes._field_policy(project, model_id, model, state)
        if facts:
            threshold = facts["effectiveThreshold"]
            defect_threshold = facts["effectiveDefectThreshold"]
            suspended = facts["reviewAllNormal"]
        if not one_good_class(state, normal_names):
            suspended = True   # ``lacks_one_good_class``

    spec = entry.get("enhancement")
    if spec:
        from backend.engine.enhancement_runtime import LEARNED
        if spec["method"] in LEARNED:
            suspended = True
    from .field_evidence import REENTRY_REASON
    field_policy = {}
    current_state = store.metadata(project)[0]
    if facts and facts.get("fieldConfig") and not spec:
        field_policy = dict(fieldConfig=dict(facts["fieldConfig"]), fieldReason=facts.get("reason"),
                            verified=facts.get("verified"), reentryEvidence=facts.get("reentryEvidence"))
    elif (facts or {}).get("reason") == "label_added_after_training":
        field_policy["fieldReason"] = facts["reason"]
    elif designation.reentry_at(current_state, model_id) is not None:
        suspended = True
        field_policy["fieldReason"] = REENTRY_REASON
    criterion = designation.model_criterion(project, current_state, model_id, designation.stored_pass_facts(project, state, model_id))
    if "fieldConfig" in field_policy:
        field_policy["fieldConfig"]["storedPassFacts"] = criterion["facts"]
        if criterion.get("regionHold"):
            field_policy["fieldConfig"]["storedPassRegion"] = True   # without counts because of the region alone
    from .verdict import NO_CUTOFF_FAMILY
    if (facts or {}).get("reason") in NO_CUTOFF_FAMILY | {"no_training_pass_cutoff"}:
        # What a held pass candidate of this run is told (decision_reasons), and the first page of its report.
        field_policy.update(noCutoffReason=facts["reason"], cutoffRemedy=facts.get("remedy"))
    if state.get("normalLabelRequired"):
        suspended = True
        field_policy.pop("fieldConfig", None)
    if criterion["rule"] == "held" and suspended is not None:
        suspended = True
    region_held = inspection_region.held(project, model_id, current_state)
    if region_held and suspended is not None:
        suspended = True
    # A receipt describes the policy at intake. A later safety stop also applies mid-run,
    # so report the actual number rerouted separately, from each photo's recorded reason.
    if task == "classification" and normal:
        field_policy["automaticRejectHeld"] = bool(calibration.project_reject_hold(project, current_state, model_id))
    return dict(**field_policy, passCriterion=criterion, regionHeld=region_held,
                **({"inspectionRegion": inspection_region.receipt(state)} if state.get(inspection_region.KEY) else {}),
                **({"enhancement": spec} if spec else {}),
                reviewThreshold=threshold, defectThreshold=defect_threshold,
                normalLabel=normal, automaticPassSuspended=suspended,
                modelCreatedAt=routes._iso(round(entry["created_at"] * 1_000_000_000)),
                autoOkOverride=(facts or {}).get("autoOkOverride"))


def policy_revision(jid, spec, db=None):
    key = [jid, stored_values.recipe(spec)]   # the same number for whoever read the recipe
    if db is not None and inspection_counts.has_model_hold(db):
        key.append("legacy_model_inputs")
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()


def _model_entry(project, model_id):
    try:
        return store.job_entry(project, model_id)
    except ApiV2Error as exc:
        if exc.code != "not_found":
            raise
        return {}


def watch_changes(db, latest_policy):
    """Describe each boundary using the two policies that met there, never today's project settings."""
    changes = []
    current = latest_policy
    for last, at, old, model in db.execute(
        "select last_photo,at,previous_spec,model from watch_models order by seq desc"
    ):
        previous = stored_values.recipe(json.loads(old))
        earlier = previous.get("policyState") or {}
        changed = crossed_normal_role(current, previous) or crossed_good_classes(current, previous)
        item = dict(at=at, previousModelId=previous["modelId"], modelId=model, lastPhotoNumber=last,
                    regionChanged=inspection_region.moved(previous, current), normalChanged=changed)
        if changed:
            item.update(previousNormalLabel=earlier.get("normal_label"), normalLabel=current.get("normal_label"))
        changes.append(item)
        current = earlier
    return changes[::-1]


def _waiting_passes(buckets, number):
    """The counts of an inspection (``inspection_counts.read``) with so many of its passes counted as waiting."""
    for entry in buckets:
        if (entry["bucket"], entry["pending"]) == ("OK", 0):
            entry["n"] -= number
    return [entry for entry in [*buckets, dict(bucket="REVIEW", pending=1, n=number)] if entry["n"] > 0]


def _held_together(db, run, recipe, passes, passed, pending_copies):
    """``(number, named)``: how many of the model's passes of this inspection are held together (``held_now``), and the held ones that are
    asked by their number. ``passed``: the photos that this file shows as a pass. The number comes from the ledger without its records
    only while both files have the same number of passes by the model alone; in every other case each photo is asked."""
    if not pending_copies and next(iter(_bad_intervals(db, recipe)), None) is None and (counted := passes.counted(run)):
        own, held, named = counted
        # By the index of the decided photos: SQLite would begin with every photo of the inspection.
        people = db.execute("""select count(*) from photos p cross join status_items s on s.id=p.id
                               where p.decision is not null and s.processed=1 and s.pending=0 and s.bucket=json_quote('OK')""").fetchone()[0]
        if own == passed - people:
            return held, named
    return 0, passes.inside(run, db, recipe)


def status(root, *, project=None, model_entries=None, model_names=None, check_state=None, tell_waiting=True, reader=None, held_passes=None, detail=False):
    """``reader``: who asks (``actor``). ``held_passes``: ``held_now.read`` of the project, where many inspections are asked."""
    # The worker commits per-photo results and evidence before publishing its
    # terminal ledger state. Observe that state before opening the snapshot.
    state = registered_job(project, root.name)["state"] if project else ledger().get(root.name).state
    restored = state == "interrupted"
    if restored:
        # A restore or a move of the data folder stopped it. A watch can be started again (below);
        # any other inspection stays as a stopped one that operators can open.
        state = "aborted"
    inspection_counts.ensure(root)
    directory = root.parent.parent
    intake = watch_journal.snapshot(root)   # before the file of the inspection (``watch.waiting_counts``)
    ended = state in ("completed", "aborted")
    from . import photo_tiles
    at_rest = photo_tiles.at_rest(root) if ended else None   # before it is opened
    has_ledger = (detail and project is not None or check_state is not None) and (directory / decision_records.FILE).is_file()
    with (decision_records.beside_inspection(directory) if has_ledger else nullcontext() as ledger_db,
          connection(root) as db):
        quick = None
        warnings = {}
        if detail and project and ledger_db is not None:
            from . import review_pace
            quick = review_pace.quick(ledger_db, check_state or {}, run=root.name)
            live_copies.withdrawal_warnings(ledger_db, root.name, summary=warnings)
        db.execute("begin")
        recipe = stored_values.run_spec(db)
        recipe["policyRevision"] = policy_revision(root.name, recipe, db)
        frozen = recipe.pop("policyState", None) or {}
        recipe.pop("copies", None)   # the receipts of the copies that were asked for: the server's own
        if frozen.get(inspection_region.KEY):
            recipe["appliedRegion"] = inspection_region.receipt(frozen)
        recipe.setdefault("createdAt", None)
        recipe.setdefault("folder", None)
        recipe.setdefault("policy", None)
        recipe.setdefault("classes", [])
        held = (recipe["policy"] or {}).get("automaticPassSuspended")
        recipe["automaticPassHeld"] = True if stored_values.marks(recipe) else held
        recipe["policy"] = release_answers.public(recipe["policy"])
        recipe["heldRejectReviewCount"] = inspection_counts.held_reject_count(db)
        recorded = recipe.pop("holdCountRecorded", False)
        if recorded:
            recipe["heldGoodReviewCount"] = db.execute("""SELECT count(*) FROM photos
                WHERE json_extract(result,'$.heldModelGood')=1
                AND id NOT IN (""" + inspection_counts.INVALIDATED + ")").fetchone()[0]
        elif held:
            recipe["heldGoodReviewCount"] = sum(held_model_good(stored_values.photo(json.loads(raw)), recipe) for (raw,) in
                                                db.execute("""SELECT result FROM photos WHERE result IS NOT NULL
                                                    AND id NOT IN (""" + inspection_counts.INVALIDATED + ")"))
        else:
            recipe["heldGoodReviewCount"] = 0 if held is False else None
        recipe["uploadedCount"] = None
        total, blocked, buckets = inspection_counts.read(db)
        # A repeat whose basis changed and that this file still shows as decided (the inspection was busy
        # when the decision changed) is counted as what it is about to become: a photo waiting for a person.
        waiting = Counter()
        pending_copies = carried.pending_in(root)
        for pid in pending_copies:
            item = db.execute("select bucket,pending from status_items where id=? and processed=1 and blocked=0",
                              (pid,)).fetchone()
            if item:
                waiting[json.loads(item["bucket"]), item["pending"]] += 1
        for (bucket, pending), n in waiting.items():
            for entry in buckets:
                if (entry["bucket"], entry["pending"]) == (bucket, pending):
                    entry["n"] -= n
            buckets.append(dict(bucket="REVIEW", pending=1, n=n))
            blocked += n
        buckets = [entry for entry in buckets if entry["n"] > 0]
        if blocked and project is not None:   # without it the question is whether the photos can be copied
            blocked -= min(blocked, inspection_counts.source_waiting_count(db))
        if ended and blocked:
            left = undecidable(db, root, at_rest, read=False)
            if left and project is not None:   # counted apart above
                left = left.keys() - inspection_counts.source_waiting(db)
            if left:
                recipe["undecidableReviewCount"] = min(blocked, len(left))
        if blocked:   # (its two numbers are there only then: they too would say that an earlier decision waits)
            recipe["invalidatedReviewCount"] = inspection_counts.invalidated_review_count(db)
            recipe["modelInputReviewCount"] = inspection_counts.model_review_count(db)
        # The decisions log is append-only. Its last row can be found without scanning the photos
        # and changes even when a person confirms the automatic verdict and the totals stay equal.
        # A record that was closed as handled moves the same number without being a decision.
        decision_version = inspection_counts.change_number(db)
        recipe["handledCount"] = inspection_counts.handled_count(db)
        waiting = set()   # the passes that wait for their second person, already counted as waiting below
        models_own = sum(entry["n"] for entry in buckets if (entry["bucket"], entry["pending"]) == ("OK", 0))   # and those people gave
        # The records are read; the setting is read now, never before them (R6-26).
        check_state = review_claims.read_after(project, check_state)
        # A run without its decision history (an earlier version's) is still counted: its persons' passes are
        # unmatched, as the ledger says of them (R6-12).
        if check_state is not None:
            if checks := (tell_waiting or recipe["mode"] == "sorting") and review_claims.inspection_check_progress(
                    db, check_state, root.name):
                recipe["secondChecks"] = checks
            if recipe["mode"] != "sorting" and (waiting := review_claims.unconfirmed_passes(db, check_state, root.name)):
                # A pass that waits for its second person is counted as waiting, never as a pass.
                buckets = _waiting_passes(buckets, len(waiting))
        stopped = {}
        if recipe["mode"] != "sorting" and (project or held_passes):
            # So is one that something outside the inspection holds, the model's passes too (``held_now``).
            from . import held_now
            passes = held_now.read(project, check_state or store.metadata(project)[0]) if held_passes is None else held_passes
            together, stopped = _held_together(db, root.name, recipe, passes, models_own, pending_copies)
            stopped = {pid: stopped[pid] for pid, in db.execute(
                """select id from status_items where processed=1 and pending=0 and bucket=json_quote('OK')
                   and id in (select value from json_each(?))""", (json.dumps(list(stopped)),)) if pid not in waiting}
            if stopped or together:
                buckets = _waiting_passes(buckets, len(stopped) + together)
                if others := sum(hold.people is not None and reader not in hold.people for hold in stopped.values()):
                    recipe["othersRejectCount"] = others
        if recipe["mode"] != "sorting":
            for first, last in _bad_intervals(db, recipe):
                already = set(pending_copies) | set(waiting) | set(stopped)
                number = db.execute("""SELECT count(*) FROM status_items WHERE id BETWEEN ? AND ?
                    AND processed=1 AND pending=0 AND bucket=json_quote('OK')
                    AND id NOT IN (SELECT value FROM json_each(?))""",
                    (first, last, json.dumps(list(already)))).fetchone()[0]
                if number:
                    buckets = _waiting_passes(buckets, number)
        if recipe["createdAt"] and recipe["folder"] is None:
            recipe["uploadedCount"] = total
        paused = False
        if recipe.get("watch"):
            paused = db.execute("select paused from watch_state").fetchone()[0]
            recipe["stopNumber"] = watch.stop_number(db)
            error = watch_error(db)
            if root in _unread:
                error = UNREAD_MESSAGE

            if restored:
                state, recipe["stopReason"] = "failed", RESTORED_WATCH
            if state == "running" and error:
                state = "failed"
                recipe["stopReason"] = error
            if db.execute("select 1 from sqlite_master where name='watch_models'").fetchone():
                recipe["modelSwitches"] = watch_changes(db, frozen)
            arrivals = watch.queue_length(db, intake) if intake else (
                db.execute("SELECT count(*) FROM arrivals WHERE done=0").fetchone()[0] + watch.superseded(db))
            recipe["queueLength"] = arrivals + total - sum(r["n"] for r in buckets)
            known = check_state or (store.metadata(project)[0] if project else None)
            recipe["watchProgress"] = watch_progress.view(db, root, known, intake, running=state == "running" and not paused)
            recipe["duplicateFrames"] = watch.duplicate_frames(db)
            recipe["replacedPhotos"] = watch.replaced_photos(db)
            if recipe["watch"].get("publication") == "marker":
                recipe["waitingForMarker"] = intake["marker"] if intake else watch.waiting_for_marker(db)
        counts = {}
        review_count = 0
        for row in buckets:
            bucket, pending, n = row["bucket"], row["pending"], row["n"]
            if pending:
                review_count += n
            if recipe["mode"] != "sorting" or not pending:
                counts[bucket] = counts.get(bucket, 0) + n
        if detail and not review_count and recipe["mode"] != "sorting" and counts.get("NG"):
            # Only on a finished review. No list scan, no inference from a partially loaded page.
            n, first = db.execute("""
                select count(*), min(p.id) from status_items s join photos p on p.id=s.id
                where s.processed=1 and s.bucket=json_quote('NG') and p.decision is null
            """).fetchone()
            if n:
                recipe["uncheckedRejects"] = dict(count=n, first=first)
        if quick is not None:
            if quick:
                quick &= {f"{root.name}-{pid}" for pid, in db.execute(
                    "select id from photos where decision is not null and id in (select value from json_each(?))",
                    (json.dumps([int(i.rpartition("-")[2]) for i in quick if i.rpartition("-")[2].isdecimal()]),))}
            if not tell_waiting:
                quick -= {f"{root.name}-{pid}" for pid in waiting}
            recipe["quickDecisionCount"] = len(quick)
            recipe.update(warnings)
        if waiting and tell_waiting:
            # The part of reviewCount that nobody has to decide first. A person who decides photos is not told: the
            # number would say how many of them had been passed.
            recipe["unconfirmedPassCount"] = len(waiting)
        if recipe["mode"] == "sorting":
            # Keep the historical counts wire format. A customer's own "NG" class and
            # a failure closed with a reason otherwise share the same bucket. Start
            # with the sparse notes, never scan the photos or the entire review log.
            recipe["closedFailureCount"] = 0
            if counts.get("NG") and decision_records.has_decision_notes(db):
                recipe["closedFailureCount"] = db.execute("""
                    SELECT count(*) FROM decision_notes n CROSS JOIN status_items s
                    WHERE s.id=n.pid AND s.processed=1 AND s.pending=0 AND s.bucket=json_quote('NG')
                    AND n.revision=(SELECT max(d.revision) FROM decisions d WHERE d.pid=n.pid)
                """).fetchone()[0]
    if not recipe.get("displayName"):
        recipe["displayName"] = display_names.run_name(recipe)
    if project and (not recipe.get("modelDisplayName") or model_entries is not None):
        model_id = recipe["modelId"]
        entry = model_entries.get(model_id) if model_entries is not None else _model_entry(project, model_id)
        if entry:
            # ``model_names``: names already read in this request (a list of runs of the same few models).
            name = (model_names or {}).get(model_id) or display_names.model_reference(project, model_id, entry=entry)
            recipe["modelDisplayName"] = name
            if model_names is not None:
                model_names[model_id] = name
    recipe.setdefault("modelDisplayName", "학습 모델")
    if project and state in ("running", "stopping") and (held := unstarted.waits(project, root.name)):
        recipe["waitsForFile"] = held
    view = dict(
        id=root.name,
        needsReviewCount=blocked,
        decisionVersion=decision_version,
        state="paused" if paused and state == "running" else "needs_review" if blocked > recipe.get("undecidableReviewCount", 0) and state == "completed" else state,
        total=total,
        processed=sum(r["n"] for r in buckets),
        reviewCount=review_count,
        counts=counts,
        **recipe,
    )
    from . import progress_estimate
    view["pace"] = progress_estimate.inspection(root.name, view)
    return view


def _status_at_one_moment(request, project, root):
    """The status of a run under the two-person settings that were in force while its decisions were read.

    The settings and the decisions are kept in two files. Settings read before the decisions can describe an earlier
    moment, so they are read again afterwards and a change starts the reading again. Returns (status, settings)."""
    state = getattr(request.state, "inspection_check_state", None) or {}
    for _ in range(3):
        summary = status(root, project=project, check_state=state, detail=True,
                         tell_waiting=getattr(request.state, "tell_waiting", True), reader=actor(request))
        latest, _ = store.metadata(project)
        if review_counts.check_settings(latest, root.name) == review_counts.check_settings(state, root.name):
            return summary, state
        state = latest
    raise ApiV2Error(503, "settings_changing", "설정이 바뀌는 중입니다. 잠시 후 다시 시도하십시오.")


def _status_for_reader(summary, zone, state=None):
    """Translate the response, never the policy snapshot, revision, or deleted-run summary."""
    entries = (state or {}).get("jobs") or {}
    entry = entries.get(summary.get("modelId"))
    return dict(summary, modelDisplayName=display_names.inspection_model_name(summary, zone, entry))


@router.get("/inspections", responses={200: {"model": InspectionList | dict[str, list[InspectionReceipt]]}}, openapi_extra=policy("read"))
def list_inspections(project_id: str, request: Request,
                     archive: Literal["available", "active", "archived", "deleted", "all"] = "available",
                     modelId: str | None = None, limit: Limit = 100, offset: Offset = 0,
                     idempotencyKey: str | None = None):
    project = routes._project(request)
    if idempotencyKey is not None:
        number = one_press.number(request, "upload", idempotencyKey)
        with one_press.admission(number):
            receipt = _received(request, project, number)
            return {"items": [receipt] if receipt else []}
    from . import held_now
    recover_staging(project)
    state, _ = store.metadata(project)
    for _ in range(3):
        page = held_now.at_one_moment(project, state, lambda moment, state=state: _inspection_page(
            project, request, state, archive, modelId, limit, offset, moment))
        latest, _ = store.metadata(project)
        if review_counts.check_settings(latest) == review_counts.check_settings(state):
            return page
        state = latest   # every run of one list is counted under the same two-person settings
    raise ApiV2Error(503, "settings_changing", "설정이 바뀌는 중입니다. 잠시 후 다시 시도하십시오.")


@listed_jobs()
def _inspection_page(project, request, state, archive, modelId, limit, offset, moment):
    archives = state.get("archivedInspections", {})
    zone = display_names.display_zone(request)
    items, unreadable = [], []
    remaining = offset
    with ledger()._connect() as jobs:
        for jid, initial in jobs.execute(
            """select id, case when :model is not null then json_extract(spec_json,'$.modelId') end
               from jobs where kind='inspection' and project_key=:project
               and (:model is null or json_extract(spec_json,'$.modelId')=:model
                    or json_type(spec_json,'$.watch')='object')
               order by created_ns desc,id desc""", dict(project=project["project_dir"], model=modelId)
        ):
            info = archives.get(jid, {})
            category = "deleted" if info.get("deletedAt") else "archived" if info else "active"
            if archive != "all" and archive != category and not (archive == "available" and category != "deleted"):
                continue
            if len(items) + len(unreadable) == limit:
                break
            root = home(project) / jid
            if category == "deleted" and "summary" not in info:
                continue
            # Only a watch whose initial model differs needs its switch history to decide membership.
            if modelId is not None and initial != modelId:
                if category == "deleted":
                    saved = info["summary"]
                    if saved.get("modelId") != modelId and not any(
                        item.get("previousModelId") == modelId for item in saved.get("modelSwitches") or []
                    ):
                        continue
                elif root.is_symlink() or not store.run_file(root):
                    continue
                else:
                    try:
                        if not uses_model(root, modelId):
                            continue
                    except ApiV2Error:
                        raise
                    except Exception as exc:
                        if unstarted.passing(exc):
                            raise
                        if not unstarted.inspection_unreadable(project, jid, exc):
                            unstarted.omitted(project, jid)
                        continue
            if remaining:
                remaining -= 1
                continue
            if category != "deleted" and (root.is_symlink() or not store.run_file(root)):
                unreadable.append(jid)
                continue
            try:
                if category == "deleted":
                    summary = release_answers.record(moment.held.deleted_run(jid, info))
                    if not getattr(request.state, "tell_waiting", True) and summary.get("mode") != "sorting":
                        summary = {key: value for key, value in summary.items()
                                   if key not in ("secondChecks", "unconfirmedPassCount")}
                else:
                    # What ``context`` does, without loading the project and recovering staging again for every
                    # run: this request did both above, and the run folder was checked just now.
                    if not re.fullmatch("[a-f0-9]{32}", jid):
                        raise not_found("검사 작업")
                    launch(request, project, root)
                    summary = status(root, project=project, check_state=state, reader=actor(request), held_passes=moment.held,
                                     tell_waiting=getattr(request.state, "tell_waiting", True))
                    unstarted.summary_read(project, jid)
            except ApiV2Error:
                if store.run_file(root):
                    raise
                unreadable.append(jid)
                continue
            except Exception as exc:
                if store.run_file(root):
                    if unstarted.passing(exc):
                        raise
                    if not unstarted.inspection_unreadable(project, jid, exc):
                        unstarted.omitted(project, jid)
                unreadable.append(jid)
                continue
            summary = _status_for_reader(summary, zone, state)
            items.append(dict(summary, archivedAt=info.get("at"), deletedAt=info.get("deletedAt"),
                              cleanupPending=category == "deleted" and deleted_run_files_remain(project, jid)))
    live_copies.inspection_warnings(project, items)
    candidates = {row["id"] for row in items if row["archivedAt"] and not row["deletedAt"] and row["reviewCount"]}
    if candidates:
        from . import field_evidence
        required = field_evidence.pending_archives(project, candidates)
        for row in items:
            if row["id"] in required:
                row["pendingFieldReview"] = True
    return {"items": items, **({"unreadable": unreadable} if unreadable else {})}


@router.get("/inspections/{jid}", responses={200: {"model": InspectionStatus}}, openapi_extra=policy("read"))
@folder_facts.with_own_output
def inspection_status(project_id: str, jid: str, request: Request):
    project = routes._project(request)
    root = context(request, jid)
    summary, state = _status_at_one_moment(request, project, root)
    actor = getattr(request.state, "team_actor", None)
    if summary.get("watch") and (actor is None or actor["administrator"]):
        if times := request.app.state.inspection_writes.watches.get(root):
            summary["watchTimings"] = times.snapshot()
    summary["secondCheckVersion"] = review_claims.inspection_check_version(
        state, jid, getattr(request.state, "blind_reader", None))
    if displaced := carried.displaced_rejects(project, jid):
        summary["displacedRejectCount"] = displaced["count"]
        summary["displacedRejects"] = [{key: item[key] for key in ("photoId", "name", "at")} for item in displaced["items"]]
    claims = getattr(request.state, "inspection_claims", None)
    if claims is not None:
        summary["reviewClaims"] = claims
    return _status_for_reader(summary, display_names.display_zone(request), state)


@router.post("/inspections/{jid}/cancel", responses={200: {"model": InspectionStatus}}, openapi_extra=policy("destructive"))
@folder_facts.with_own_output
def cancel_inspection(project_id: str, jid: str, request: Request):
    project = routes._project(request)
    root = receipt(project, jid)
    if stored_values.recipe(json.loads(registered_job(project, jid)["spec_json"])).get("watch"):
        from .access import require_action, role
        state, _ = store.metadata(project)
        require_action(role(state, getattr(request.state, "team_actor", None)), "manage")
    launch(request, project, root)
    with _guard:
        state = ledger().get(jid).state
        if state == "accepted":
            transition(jid, "abort")
        elif state == "running":
            transition(jid, "stop")
        elif state == "interrupted" and json.loads(registered_job(project, jid)["spec_json"]).get("watch"):
            transition(jid, "resume")  # the ledger ends an interrupted job only from its accepted state
            transition(jid, "abort")
    return _status_for_reader(_status_at_one_moment(request, project, root)[0], display_names.display_zone(request))


def attach_undo_records(db, request, jid, items):
    """What an undo by the person asking would record on each decided photo (``undo_target``): ``undo``
    for their own decision, ``disagreement`` for anyone else's (or a repeat, or what an earlier version
    left). Screens say so before the person confirms. A second person's agreement is their own action too
    (``review_queue.own_agreement``)."""
    from . import review_queue

    user = actor(request)
    state = getattr(request.state, "inspection_check_state", None) or {}
    own, unread = [], photo_history.unreadable(db, [item["id"] for item in items])
    carried.unreadable_results(db, items)
    if unread and stored_values.run_spec(db).get("mode") != "sorting":
        for item in items:
            if item["id"] in unread:
                item["rejectOnly"] = True
    for item in items:
        if item.get("decision") is None or item["id"] in unread:   # an undo there is refused (``change_decision``)
            item["undoRecords"] = None
            # Said here, where a first opinion that is hidden from this reader still stands (``current_verdicts`` takes it
            # out afterwards): from the row alone it could not be told from a decision that was taken back.
            if (item["id"] not in unread and item.get("verdict") == "REVIEW" and (item.get("decisionRevision") or 0) >= 2
                    and not (item.get("needsReview") or item.get("returnedForDisagreement") or item.get("handled"))):
                item["undoneToRecheck"] = True
        elif item.get("secondCheck") == "agreed" and review_queue.own_agreement(
                db, state, jid, item["id"], user, agreed=True):
            item["undoRecords"] = "undo"
        elif item.get("reviewer") != user or item.get("decisionSourceRun"):
            item["undoRecords"] = "disagreement"
        else:
            item["undoRecords"] = "undo"
            own.append(item)
    tables = photo_history._tables(db) if own else ()
    if "decisions" not in tables:
        return
    # A decision under the person's own name is their own standing action, unless the photo's history holds
    # rows an earlier version wrote (then what stands may be what that version left): only those photos are
    # derived in full, by the rule of the undo itself.
    ids = [item["id"] for item in own]
    marks = ",".join("?" for _ in ids)
    sql = (f"""select distinct d.pid from main.decisions d left join main.decision_actions a
               on a.pid=d.pid and a.revision=d.revision
               where d.pid in ({marks}) and (a.pid is null or json_extract(a.body, '$.kind')='{verdicts.LEGACY}')"""
           if "decision_actions" in tables else f"select distinct pid from main.decisions where pid in ({marks})")
    unsure = {row[0] for row in db.execute(sql, ids)}
    spec = stored_values.run_spec(db) if unsure else None
    for item in own:
        pid = item["id"]
        if pid not in unsure:
            continue
        history = photo_history.History(db, pid, photo_history.row_of(db, pid), carry.read(db, pid),
                                        photo_recipe(db, spec, pid), tables=tables)
        found = undo_target(history.standing(), history.base, user, item["decision"])
        item["undoRecords"] = None if found is None else ("undo" if found[0] == verdicts.UNDO else "disagreement")


def settlement_of(db, state, jid, spec, pid, tables=None):
    """The history of an inspected photo, what people said on it, and what a manager is told about a disagreement there
    (``opinions.settlement_state``). ``db``: the run with the ledger attached."""
    history = photo_history.History(db, pid, photo_history.row_of(db, pid), carry.read(db, pid), photo_recipe(db, spec, pid),
                                    tables=photo_history._tables(db) if tables is None else tables)
    events = opinions.with_agreements(history.actions(), jid, pid, state, spec.get("trial"), spec.get("mode") == "sorting")
    return history, events, opinions.settlement_state(opinions.read(opinions.from_fold(events)))


def attach_settlements(db, project, request, jid, items):
    """For a manager: whether people disagree on each photo, the last settlement, and whether one is asked for now. None
    is asked for on a photo with an action nobody can read: it is a re-check that only a reject ends (``change_decision``)."""
    from .access import role

    pids = [item["id"] for item in items]
    for item in items:
        item["settlement"] = None
    tables = photo_history._tables(db)
    if not pids or "decisions" not in tables:
        return
    # Something was said after a first answer: nobody disagrees on any other photo.
    marks = ",".join("?" for _ in pids)
    regions = (f"union all select pid from main.region_decisions where pid in ({marks})"
               if "region_decisions" in tables else "")
    found = {row[0] for row in db.execute(
        f"""select pid from (select pid from main.decisions where pid in ({marks}) {regions})
            group by pid having count(*)>1""", pids * (2 if regions else 1))}
    state = store.metadata(project)[0] if found else None
    if not found or role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
        return
    found -= photo_history.unreadable(db, found, tables)
    spec = stored_values.run_spec(db)
    for item in items:
        pid = item["id"]
        if pid not in found:
            continue
        history, events, item["settlement"] = settlement_of(db, state, jid, spec, pid, tables)
        said = item["settlement"]
        if said and said["last"]:
            # Whoever settled can take that back while nobody has said anything since, whatever stands on the photo now
            # (``undoRecords`` speaks only of a photo with a decision).
            top = undo_target(history.standing(), history.base, actor(request), item.get("decision"))
            said["last"]["canUndo"] = bool(top and top[0] == verdicts.UNDO and events[-1]["kind"] == verdicts.SETTLE
                                           and events[-1]["rev"] == top[1])


# A row that decided a reject is one whatever its action says, also an action of a kind that no version wrote
# (``opinions``) or one that is no JSON (``photo_history.kept``: such a row must not end the list of photos).
# A row of an earlier version (without ``kind``) that decided and left no decision was a second person's disagreement.
ACTION = partial(photo_history.kept, "a")
REJECTED_BEFORE = f"""d.event='decision' and d.decision='NG'
    or {ACTION("kind")} in ('{verdicts.DISAGREE}','{verdicts.SETTLE}')
    or {ACTION("kind")}='{verdicts.DECIDE}' and {ACTION("verdict")}='NG'
    or {ACTION("kind")} is null and (d.event='disagreement' or d.event='decision' and d.decision is null)
    or {ACTION("kind")}='{verdicts.LEGACY}' and {ACTION("state.decision")}='NG'"""


def _attach_differences(db, request, spec, items, user, tables):
    """On a photo that waits again: would a pass of the person asking be an opinion beside somebody else's reject
    (``passRecords``), and is the difference it waits for their own (``differenceOwn``)? Both are read from the photo's
    history by the rule of the decision itself, so that a button says what its press does."""
    deleted = lambda: deleted_run_ids(store.metadata(routes._project(request))[0])  # noqa: E731 (read only when needed)
    ledger = any(row[1] == "mes" for row in db.execute("pragma database_list"))
    for item in items:
        if not item.get("needsReview") or item.get("rejectOnly") or not item.get("decisionRevision"):
            continue
        pid = item["id"]
        details = carry.read(db, pid)
        try:
            history = photo_history.History(db, pid, photo_history.row_of(db, pid), details, photo_recipe(db, spec, pid),
                                            tables=tables)
            standing = history.standing()
            if not ledger or carried.repeat_withdrawn(db, history, deleted):
                # A list is read without the ledger, which alone knows the original. A photo that waits again although it
                # repeats a reject waits because that original changed.
                standing = verdicts.without_repeat(standing)
            if verdicts.decide_action(standing, user, "OK")[0] == verdicts.DISAGREE:
                item["passRecords"] = "disagreement"
            made = (details or {}).get("disagreedRevision")
            if made is not None and any(event["rev"] == made and event.get("actor") == user for event in history.events):
                item["differenceOwn"] = True
        except decision_records.ODD:
            continue   # an action nobody can read: the photo is ``rejectOnly`` or says nothing more


def attach_earlier(db, project, request, jid, items):
    """What a person who is asked about a photo is told of its history. ``rejectedBefore``: somebody rejected it, or
    people disagreed or a manager settled that, at any time; a reject its author took back counts, and a region somebody
    confirmed as a defect. Never whose word it was nor how many: the same for every reader, also for a second person who
    is not told that a first opinion waits. ``ownEarlierVerdict``: what the person asking said themselves and did not take
    back, on a photo that waits for a person. After ``attach_second_checks``."""
    for item in items:
        item.update(rejectedBefore=False, ownEarlierVerdict=None)
    tables = photo_history._tables(db)
    spec = stored_values.run_spec(db) if items else {}
    if spec.get("mode") == "sorting":
        return   # a class is neither a pass nor a reject
    ids = json.dumps([item["id"] for item in items])
    rejected, spoke, user = set(), set(), actor(request)
    if "decisions" in tables:
        actions = ("main.decision_actions" if "decision_actions" in tables
                   else "(select null as pid, null as revision, null as body)")
        rejected = {row[0] for row in db.execute(
            f"""select distinct d.pid from main.decisions d left join {actions} a on a.pid=d.pid and a.revision=d.revision
                where d.pid in (select value from json_each(?)) and ({REJECTED_BEFORE})""", (ids,))}
        spoke = {row[0] for row in db.execute(
            "select distinct pid from main.decisions where actor=? and pid in (select value from json_each(?))", (user, ids))}
    if "region_decisions" in tables:
        rejected |= {row[0] for row in db.execute("""select distinct pid from main.region_decisions
            where decision='confirm' and pid in (select value from json_each(?))""", (ids,))}
    state = None
    if user and "decisions" in tables:
        _attach_differences(db, request, spec, items, user, tables)
    for item in items:
        pid = item["id"]
        item["rejectedBefore"] = pid in rejected or item.get("decision") == "NG"
        waits = (item.get("needsReview") or item.get("decision") is None and item.get("verdict") == "REVIEW"
                 or item.get("secondCheck") in review_claims.UNCONFIRMED and item.get("reviewer") != user)
        if pid not in spoke or not waits:
            continue
        state = store.metadata(project)[0] if state is None else state
        try:
            history = photo_history.History(db, pid, photo_history.row_of(db, pid), carry.read(db, pid),
                                            photo_recipe(db, spec, pid), tables=tables)
            said = opinions.read(opinions.from_fold(opinions.with_agreements(
                history.actions(), jid, pid, state, spec.get("trial"), spec.get("mode") == "sorting")))
        except decision_records.ODD:
            continue   # an action nobody can read: nothing is told as the person's own word
        own = next((word for word in said.opinions if word.person == user), None)
        if own is not None and own.stated and own.act != verdicts.REGION:
            item["ownEarlierVerdict"] = own.opinion


def attach_region_answers(db, request, items):
    """Whose confirmation of a region as a defect still stands: the last answer (``decision``) does not say it."""
    if "region_decisions" not in photo_history._tables(db):
        return
    user = actor(request)
    for item in items:
        if not item.get("regionDecisions"):
            continue
        holders = {}
        for answer in carry.region_answers(db, item["id"], ("region_decisions",)):
            people = holders.setdefault(answer["evidenceHash"], set())
            (people.add if answer["decision"] == "confirm" else people.discard)(answer["actor"])
        item["regionDecisions"] = [dict(region, defectStands=bool(holders.get(region["evidenceHash"])),
                                        ownDefect=user in holders.get(region["evidenceHash"], ()))
                                   for region in item["regionDecisions"]]


def checks_now(request, project):
    """J1: the two-person check an answer to a change shows is the setting read inside that change, after its records
    were written, not the one read when the request was let in: the response says what was stored. Later reads of the
    same request use it too."""
    state = getattr(request.state, "inspection_check_state", None)
    request.state.inspection_check_state = review_claims.read_after(project, state if state is not None else {})


def attach_second_checks(db, request, jid, items):
    """Expose only the state of this revision, never the other person's notes or identity."""
    checked = decision_records.photo_part_checks(db, {row["id"]: row for row in items if row.get("decision")})
    through = decision_records.decided_through_assistant(db, [row["id"] for row in items])
    for row in items:
        if row["id"] in checked:
            row["partCheck"] = checked[row["id"]]
        if row["id"] in through:
            row["viaAssistant"] = True
    state = getattr(request.state, "inspection_check_state", {})
    if not review_claims.checking(state):
        return
    confirmed = {row["id"]: row for row in items if row.get("decision") and not row.get("needsReview")}
    from .access import role
    names = role(state, getattr(request.state, "team_actor", None)) in ("manager", "admin")
    for pid, outcome in review_claims.inspection_check_outcomes(db, state, jid, list(confirmed)):
        confirmed[pid]["secondCheck"] = outcome
        if outcome in ("agreed", "disagreed"):
            confirmed[pid]["secondOpinionBasis"] = review_claims.photo_basis(
                state, jid, pid, confirmed[pid]["decisionRevision"])
            if review_claims.agreed_by(db, state, jid, pid, confirmed[pid]["decisionRevision"], actor(request)):
                confirmed[pid]["secondOpinionOwn"] = True   # said to nobody else, so it names nobody
            if names and outcome == "agreed":
                confirmed[pid]["secondReviewer"] = review_claims.agreeing(
                    state, jid, pid, confirmed[pid]["decisionRevision"], confirmed[pid].get("reviewer"))
    waiting = [pid for pid, row in confirmed.items() if row.get("secondCheck") in review_claims.UNCONFIRMED]
    for pid in review_claims.settled_waiting_for(db, state, jid, waiting, actor(request)):
        confirmed[pid]["settledPassAsks"] = True
    reader = getattr(request.state, "blind_reader", None)
    if reader and confirmed and stored_values.run_spec(db)["mode"] != "sorting":
        for pid in review_claims.hidden_checks(db, state, jid, reader, list(confirmed)):
            # What was said is left out, the sign that somebody said something too; the verdict of now is the same for
            # every reader (``current_verdicts``). An answer on a marked area is something said as well.
            row = confirmed[pid]
            row.update(previousDecision=None, reviewer=None, reviewedAt=None, settlement=None, opinionHidden=True,
                       regionDecisions=decision_records.unanswered_regions(row.get("regionDecisions"), reader))
            row.pop("partCheck", None)    # there only when somebody stated it: an empty one would tell so
            row.pop("viaAssistant", None)
    plain = getattr(request.state, "plain_reader", None)
    if plain and stored_values.run_spec(db)["mode"] != "sorting":
        # Nor does the number of the photo's last action tell that there is one more (R195).
        shown_rows = {row["id"]: row for row in items}
        reviews = state.get("reviewResults") if isinstance(state.get("reviewResults"), dict) else {}
        for pid, number in review_claims.told_numbers(db, state, jid, plain, {pid: row.get("decision") for pid, row in shown_rows.items()}).items():
            row = shown_rows[pid]
            row["decisionRevision"] = number
            if row.get("opinionHidden") and number >= 2 and not row.get("rejectOnly"):
                # As on the undecided photo with this number (``photo_view``, ``attach_undo_records``).
                returned = reviews.get(f"second/inspection/{jid}-{pid}/{number - 1}")
                differs = isinstance(returned, dict) and returned.get("action") == "disagree" or db.execute(
                    "select 1 from decisions where pid=? and revision=? and event='disagreement' and decision is null",
                    (pid, number)).fetchone()
                row["returnedForDisagreement" if differs else "undoneToRecheck"] = True
    ended = {row["id"]: row for row in items if row.get("saidPass")}
    for pid in decision_records.ended_unmatched(db, state, reader, {pid: row.get("returnedFor") for pid, row in ended.items()}):
        del ended[pid]["saidPass"]   # so it is after a comparison ended the pass; the model's own stays (``pass_stops.put``)


PASS_FACTS = """json_extract(e.details, '$.needsReview') as blocked, json_extract(e.details, '$.inputIssue') as issue,
             json_extract(e.details, '$.modelInputIssue') as model_issue,
             json_extract(e.details, '$.sourceRun') as source_run, json_extract(e.details, '$.pixels') as pixels"""


NO_FACTS = ("0 as blocked, null as issue, null as model_issue, null as source_run, null as pixels from photos p")


def _has_evidence(db):
    return db.execute("select 1 from sqlite_master where type='table' and name='evidence'").fetchone() is not None


def handout_stops(db, stops, spec, jid, rows, waiting):
    """``{photo: stop}`` (``pass_stops.shown``) of the rows whose current verdict is a pass that would not be handed
    out now. ``rows``: photos with ``PASS_FACTS``; ``waiting``: the photos whose pass waits for its second person."""
    found, unread = {}, photo_history.unreadable(db, [row["id"] for row in rows] if isinstance(rows, list) else None)
    recipe_of = photo_recipes(db, spec)
    for row in rows:
        if row["blocked"] or row["id"] in waiting:
            continue
        item = checked_result(values(row), dict(inputIssue=row["issue"], modelInputIssue=row["model_issue"]))
        if (item.get("decision") or item.get("verdict")) != "OK":
            continue
        code = pass_stops.UNMATCHED if row["id"] in unread else stops.photo(
            recipe_of(row["id"]), item, dict(sourceRun=row["source_run"], pixels=row["pixels"]), jid, waiting=False, unread=False)
        if code:
            found[row["id"]] = pass_stops.shown(code, item.get("fieldAssignment"))
    return found


SAID = ("decision", "verdict")   # the words of a photo: a person's counts before the model's


def current_verdicts(db, project, jid, items, *, ledger=None, asked_for=False, reader=None, request=None):
    """Give each photo that is shown the verdict of now (``pass_stops``). A pass that was returned to a person, waits
    for its second person or is held by something since is re-check with the reason; what was said at the time goes to
    ``recordedVerdict``.
    The last step of an answer: whatever else is attached reads the decision as it is recorded.
    A photo that waits for its second person is a re-check like any other for whoever may be that person (``opinionHidden``,
    ``attach_second_checks``): only a pass waits, so the sign that a first opinion waits says what it was. Everything else
    is the same for every reader: the verdict of now, and that a photo nobody is asked about had been a pass (one that a
    comparison ended because it cannot be matched is still asked about, ``decision_records.ended_unmatched``).
    ``asked_for``: the list of what waits for a second person was asked for; its photos keep that sign.
    ``ledger``: a connection with the decision ledger attached (``db`` itself inside a change). ``reader``: who asks, with
    their ``request``."""
    hidden = {item["id"] for item in items if item.pop("opinionHidden", False)}
    # The policy each photo was judged under: a live inspection can have changed its model since.
    recipe_of = photo_recipes(db, stored_values.run_spec(db)) if hidden else None
    for item in items:
        if item["id"] not in hidden:
            continue
        if item["decision"] == "OK":
            # The model's reason, as ``inspection_reason`` gives it. That the record cannot be matched names nobody, and says
            # why only a reject is taken (``rejectOnly``).
            code = (pass_stops.UNMATCHED if item.get("secondCheck") == "unmatched"
                    else item.get("reason") or item.get("processingError"))
            item.update(decision=None, verdict="REVIEW", undoRecords=None, reasonCode=code,
                        reasonMessage=reason_message(code, item.get("fieldAssignment"),
                                                     dict(item, policy=recipe_of(item["id"]).get("policy"))) if code else None)
            item.pop("settledPassAsks", None)   # an ordinary re-check, whose buttons they have
        if not asked_for:
            item.pop("secondCheck")
    ended = {item["id"] for item in items if item.pop("saidPass", False) and item["id"] not in hidden}
    passes = [item for item in items if item["id"] in ended or (item.get("decision") or item.get("verdict")) == "OK"]
    spec = stored_values.run_spec(db) if passes else {}
    if not passes or spec.get("mode") == "sorting":
        return
    asked = []
    for item in passes:
        if item.get("needsReview"):
            pass_stops.put(item, True, SAID, ended=item["id"] in ended)   # it names its own reason
        elif item.get("secondCheck") in review_claims.UNCONFIRMED:
            code = pass_stops.UNMATCHED if item["secondCheck"] == "unmatched" else pass_stops.SECOND_PERSON
            item.update(reasonCode=code, reasonMessage=reason_message(code))
            pass_stops.put(item, code, SAID)
        else:
            asked.append(item)
    # A pass whose record cannot be matched waits for a decision of its own, by anybody who may decide the photo.
    for item in passes:
        if item.get("reasonCode") == pass_stops.UNMATCHED and not item.get("needsReview"):
            item["settledPassAsks"] = True
    if not asked:
        return
    found = stopped_passes(db, project, jid, spec, [item["id"] for item in asked], ledger)
    held = (verdicts.CONFLICT, pass_stops.SECOND_PERSON)
    answered = [item["id"] for item in asked if item.get("decision") and found.get(item["id"], {}).get("code") in held]
    answered = review_claims.held_by_answers(db, store.metadata(project)[0], jid, answered) if answered else ()
    for item in asked:
        if stop := found.get(item["id"]):
            pass_stops.put(item, stop, SAID).update(
                {pass_stops.FIELD: stop}, reasonCode=stop["code"], reasonMessage=stop["message"],
                **({"settledPassAsks": True} if item.get("decision") and (
                    stop["code"] in (pass_stops.UNMATCHED, stored_values.UNREADABLE) or item["id"] in answered) else {}))
    held = {}
    if any(stop["code"] == verdicts.DELETED_REJECT for stop in found.values()):
        # Only the author of the reject ends it: they are asked again, and everybody else is told so (``handoutStop``).
        held = carried.held_passes(project, store.metadata(project)[0], jid, ledger=ledger).get(jid, {})
        for item in asked:
            if reader in held.get(item["id"], ()):
                item["rejectIsOwn"] = True
    # A manager is told when nobody is left who could end what holds it, and what ends it then.
    if request is not None and (held or answered):
        from .who_can_end import Ending

        told = Ending(project, store.metadata(project)[0], request).on_page(ledger, jid, {
            pid: (found[pid]["code"], found[pid]["message"], held.get(pid)) for pid in {*held, *answered} if pid in found})
        for item in asked:
            if text := told.get(item["id"]):
                item.update({pass_stops.FIELD: dict(item[pass_stops.FIELD], message=text)}, reasonMessage=text)


def stopped_passes(db, project, jid, spec, pids, ledger=None):
    """``handout_stops`` of these photos, whose passes wait for nobody."""
    joined = f"{PASS_FACTS} from photos p left join evidence e on e.pid=p.id" if _has_evidence(db) else NO_FACTS
    rows = db.execute(f"select p.*, {joined} where p.id in (select value from json_each(?))", (json.dumps(pids),)).fetchall()
    with nullcontext(ledger) if ledger else decision_records.connection(store.v2_dir(project)) as book:
        stops = pass_stops.Stops(project, store.metadata(project)[0], book)
        if book is not db:
            stops.ask_inspection(jid, db)
        return handout_stops(db, stops, spec, jid, rows, ())


@router.get("/inspections/{jid}/rows", responses={200: {"model": InspectionPage}}, openapi_extra=policy("read"), name="inspection_rows")
@router.get("/inspections/{jid}/photos", responses={200: {"model": InspectionPage}}, openapi_extra=policy("read"))
def inspection_results(
    project_id: str,
    jid: str,
    request: Request,
    verdict: str | None = None,
    current: bool = False,
    order: Literal["id", "defect"] = "id",
    changedAfter: int | None = Query(None, ge=0, le=2**63 - 1),
    awaitingSecond: bool = False,
    before: int | None = Query(None, ge=1, le=2**63 - 1),
    after: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    root = context(request, jid)
    from . import explanation_access, held_now, photo_tiles
    # Asked once, before the inspection is opened: asked again while it is open, it can wait for a comparison that waits for this file.
    project = routes._project(request)
    inspection_counts.ensure(root)

    def page(rows):
        # Tile readers only need the immutable predictions, not the human-verdict ledger.
        visible = rows[:limit]
        reviews = getattr(request.state, "inspection_review_results", None)
        items = [photo_view(db, root, project_id, values(row), spec, reviews=reviews) for row in visible]
        photo_tiles.remember_predictions(root, db, visible, items)
        attach_settlements(db, project, request, jid, items)
        attach_region_answers(db, request, items)
        attach_second_checks(db, request, jid, items)
        attach_undo_records(db, request, jid, items)
        attach_earlier(db, project, request, jid, items)
        current_verdicts(db, project, jid, items, ledger=book, asked_for=awaitingSecond, reader=actor(request), request=request)
        held_now.name_words(db, project, jid, items, getattr(request.state, "blind_reader", None))
        lying = live_copies.away(project, jid, [
            item["id"] for item in items
            if not item.get("needsReview") and (item.get("decision") or item.get("verdict")) == "OK"])
        for item in items:
            if item["id"] in lying:
                item["copyFolder"] = lying[item["id"]]
        live_copies.withdrawal_warnings(book, jid, items=items)
        explanation_access.withhold(db, request, jid, items)
        hide_samples(db, project, request, jid, items)
        return items

    with decision_records.beside_inspection(root.parent.parent) as book, connection(root) as db:
        if order == "defect":
            inspection_counts.ensure_review_order(db)
        db.execute("BEGIN")
        spec = stored_values.run_spec(db)
        if hasattr(request.state, "inspection_check_state"):
            # Read after the run's records: a setting read before them never counts their pass (R6-26).
            request.state.inspection_check_state = review_claims.read_after(
                project, request.state.inspection_check_state)
        if before is not None and (not awaitingSecond or after):
            raise ApiV2Error(422, "invalid_filter", "두 사람 확인 대기의 이전 쪽은 첫 사진 번호로만 조회하십시오.")
        if awaitingSecond:
            if verdict is not None or current or order != "id" or changedAfter is not None:
                raise ApiV2Error(422, "invalid_filter", "두 사람 확인 대기는 전체 판정에서 사진 번호 순으로 읽으십시오.")
            if not getattr(request.state, "tell_waiting", True) and spec["mode"] != "sorting":
                raise ApiV2Error(403, "forbidden", "두 사람 확인 대기 목록은 담당자가 조회합니다.")
            # Only fetch image results for this page. A colleague can agree while
            # the list is open, so the cursor must survive removal of the last row.
            state = getattr(request.state, "inspection_check_state", {})
            ids, preceding, total = review_claims.pending_check_page(
                db, state, jid, after=after, before=before, limit=limit)
            rows = db.execute("select * from photos where id in (" + ",".join("?" for _ in ids) +
                              ") order by id", ids).fetchall() if ids else []
            more = ids and preceding + len(ids) < total
            return dict(items=page(rows), nextCursor=ids[-1] if more else None,
                        total=total, pendingBefore=preceding)
        if changedAfter is not None:
            if verdict is not None or current or order != "id":
                raise ApiV2Error(422, "invalid_filter", "변경된 판정은 전체 사진에서 사진 번호 순으로 읽으십시오.")
            changes = inspection_counts.changed_since(db, changedAfter)
            if changes is None:
                return dict(items=[], nextCursor=None, total=None)
            # A decision and its undo may arrive between successive reads of the status.
            # Return the current row once per affected photo, regardless of its previous verdict.
            rows = db.execute(f"""SELECT * FROM photos
                WHERE id IN ({changes[0]}) AND id>? AND result IS NOT NULL
                ORDER BY id LIMIT ?""", (*changes[1], after, limit + 1)).fetchall()
            listed, plain = rows[:limit], getattr(request.state, "plain_reader", None)
            if plain and spec["mode"] != "sorting":
                # That somebody passed a photo is not told, so the photo is no news because of it.
                state = getattr(request.state, "inspection_check_state", {})
                if numbers := review_claims.told_numbers(db, state, jid, plain, {row["id"]: row["decision"] for row in listed}):
                    changes = inspection_counts.changed_since(db, changedAfter, numbers)
                    known = {pid for pid, in db.execute(f"SELECT id FROM photos WHERE id IN ({changes[0]})", changes[1])}
                    listed = [row for row in listed if row["id"] not in numbers or row["id"] in known]
            return dict(items=page(listed), nextCursor=rows[limit-1]["id"] if len(rows)>limit else None, total=None)
        # A withdrawn prediction must not leak through the machine filter or the order of the
        # photos. Keep the normal indexed query unchanged for unaffected runs.
        retired = inspection_counts.has_model_hold(db)
        if retired and not spec.get("watch"):
            order = "id"
        invalid = retired or db.execute("""SELECT 1 FROM evidence
                    WHERE json_extract(details,'$.inputIssue') IS NOT NULL LIMIT 1""").fetchone()
        machine = "json_extract(result,'$.verdict')"
        if invalid:
            machine = f"CASE WHEN id IN ({inspection_counts.INVALIDATED}) THEN 'REVIEW' ELSE {machine} END"
        if order == "defect":
            # The cursor names the final photo, including when several photos share a score.
            ranked = inspection_counts.review_order()
            if not spec.get("holdCountRecorded"):
                db.create_function("suspicion", 1, lambda raw: defect_score(stored_values.photo(json.loads(raw)), spec), deterministic=True)
                ranked = inspection_counts.review_order("suspicion(result)")
            if invalid:
                ranked = f"CASE WHEN id IN ({inspection_counts.INVALIDATED}) THEN -2 ELSE {ranked} END"
            anchor = (-3, 0)
            if after:
                anchor = db.execute(f"SELECT {ranked}, id FROM photos WHERE id=? AND result IS NOT NULL",
                                    (after,)).fetchone()
                if anchor is None:
                    raise ApiV2Error(422, "invalid_cursor", "검사 사진 번호를 확인하십시오.")
        if current and verdict == inspection_counts.HANDLED:
            # A state of its own: closed by a person, with no verdict of anybody. It is in no other current list.
            rows = db.execute(f"""SELECT * FROM photos INDEXED BY handled_ids WHERE {inspection_counts.IS_HANDLED}
                                  AND id>? ORDER BY id LIMIT ?""", (after, limit + 1)).fetchall()
            return dict(items=page(rows), nextCursor=rows[limit-1]["id"] if len(rows) > limit else None,
                        total=inspection_counts.handled_count(db) if not after else None)
        if current and verdict is not None:
            # Use exactly the same decisions, blocked evidence and processing failures as the summary.
            # Preserve the original verdict query for clients that need the machine's initial assessment.
            condition, params = ("pending=1", ()) if verdict == "REVIEW" else (
                "pending=0 AND bucket=json_quote(?)", (verdict,))
            total = None
            if not after:
                total = db.execute(f"SELECT coalesce(sum(n),0) FROM status_counts WHERE processed=1 AND {condition}",
                                   params).fetchone()[0]
            if spec["mode"] != "sorting":
                # A pass that waits for its second person, or that is held from outside, is listed as waiting, never as
                # a pass, for every reader: the ones the summary counts so.
                check_state = getattr(request.state, "inspection_check_state", None) or {}
                hidden = review_claims.unconfirmed_passes(db, check_state, jid) | {
                    pid for pid, in db.execute("""select id from status_items where processed=1 and pending=0 and bucket=json_quote('OK')
                        and id in (select value from json_each(?))""",
                                               (json.dumps(list(held_now.read(project, check_state).inside(jid, db, spec))),))}
                intervals = list(_bad_intervals(db, spec))
                if hidden or intervals:
                    clause = "id IN (SELECT value FROM json_each(?))"
                    params = (*params, json.dumps(list(hidden)))
                    for first, last in intervals:
                        clause += " OR (bucket=json_quote('OK') AND id BETWEEN ? AND ?)"
                        params = (*params, first, last)
                    condition = f"({condition} OR {clause})" if verdict == "REVIEW" else f"({condition}) AND NOT ({clause})"
                    if not after:
                        total = db.execute(f"SELECT count(*) FROM status_items WHERE processed=1 AND {condition}",
                                           params).fetchone()[0]
            if order == "defect":
                position, sequence = f"({ranked}, id) > (?,?)", f"{ranked}, id"
            else:
                position, sequence, anchor = "id > ?", "id", (after,)
            rows = db.execute(f"""SELECT * FROM photos WHERE result IS NOT NULL AND {position}
                AND EXISTS (SELECT 1 FROM status_items WHERE id=photos.id AND {condition})
                ORDER BY {sequence} LIMIT ?""", (*anchor, *params, limit+1)).fetchall()
            return dict(items=page(rows),
                        nextCursor=rows[limit-1]["id"] if len(rows)>limit else None, total=total)
        if order == "defect":
            rows = db.execute(f"""SELECT * FROM photos WHERE result IS NOT NULL AND ({ranked}, id) > (?,?)
                AND (? IS NULL OR {machine}=? OR (?='REVIEW' AND id IN
                (SELECT pid FROM evidence WHERE json_extract(details,'$.needsReview')=1)))
                ORDER BY {ranked}, id LIMIT ?""", (*anchor, verdict, verdict, verdict, limit+1)).fetchall()
            return dict(items=page(rows),
                        nextCursor=rows[limit-1]["id"] if len(rows)>limit else None,
                        total=page_total(db, verdict, machine) if not after else None)
        if verdict is None:
            ids = [r[0] for r in db.execute("SELECT id FROM photos WHERE result IS NOT NULL AND id>? ORDER BY id LIMIT ?",
                                             (after,limit+1))]
        else:
            ids = [r[0] for r in db.execute(f"""SELECT id FROM photos WHERE result IS NOT NULL
                       AND {machine}=? AND id>? ORDER BY id LIMIT ?""", (verdict,after,limit+1))]
            if verdict == "REVIEW":
                blocked = db.execute("""SELECT e.pid FROM evidence e JOIN photos p ON p.id=e.pid
                        WHERE json_extract(e.details,'$.needsReview')=1 AND e.pid>? AND p.result IS NOT NULL
                        ORDER BY e.pid LIMIT ?""", (after,limit+1))
                ids = sorted(set(ids).union(r[0] for r in blocked))[:limit+1]
        rows = db.execute("SELECT * FROM photos WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
                          (json.dumps(ids),)).fetchall()
        return dict(
            items=page(rows),
            nextCursor=rows[limit - 1]["id"] if len(rows) > limit else None,
            total=page_total(db, verdict, machine) if not after else None,
        )


@router.get("/inspections/{jid}/unjudged", responses={200: {"model": UnjudgedPhotos}}, openapi_extra=policy("read"))
def inspection_unjudged(project_id: str, jid: str, request: Request, after: int = Query(0, ge=0),
                        limit: int = Query(100, ge=1, le=500)):
    """The photos that this inspection took in and did not judge, by the name they came with. A stopped inspection
    counts them; no verdict list and no file holds them."""
    with connection(context(request, jid)) as db:
        db.execute("BEGIN")
        rows = db.execute("SELECT id, name FROM photos WHERE result IS NULL AND id>? ORDER BY id LIMIT ?",
                          (after, limit + 1)).fetchall()
        total = None if after else db.execute("SELECT count(*) FROM photos WHERE result IS NULL").fetchone()[0]
    return dict(items=[dict(id=row["id"], name=row["name"]) for row in rows[:limit]],
                nextCursor=rows[limit - 1]["id"] if len(rows) > limit else None, total=total)


def page_total(db, verdict, machine):
    """How many photos the whole list holds (the first page only): screens say "12 / 450", not "12 / 100+".
    A machine verdict does not change after a decision, so the number holds while people review."""
    return db.execute(f"""SELECT count(*) FROM photos WHERE result IS NOT NULL
        AND (? IS NULL OR {machine}=? OR (?='REVIEW' AND id IN
        (SELECT pid FROM evidence WHERE json_extract(details,'$.needsReview')=1)))""",
        (verdict, verdict, verdict)).fetchone()[0]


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


def answer_place(request, jid, pid):
    """After which actions an agreement with the photo's decision is given (``opinions.with_agreements``): the latest
    revision and the latest region answer. The caller holds the project lock, so no action comes in between."""
    with connection(context(request, jid)) as db:
        answers = carry.region_answers(db, pid)
        return dict(afterRevision=decision_revision(db, dict(id=pid)), afterRegion=answers[-1]["id"] if answers else 0)


def scored_region(spec, item):
    """Only show the input that can be reconstructed from the immutable, per-photo recipe."""
    frozen = spec.get("policyState") or {}
    region = frozen.get(inspection_region.KEY)
    recorded = item.get("inspectionRegion")
    if (region and recorded and not failed(item)
            and inspection_region.digest_of(region) == recorded.get("digest")):
        return region
    return None


def came_back(item, details, revision, jid, reviews):
    """Is this photo a re-check because two people's opinions differ? Only that exact decision's undo is a handoff. It
    discloses neither the other person's identity nor their note nor the original verdict. ``reviews``: the second
    people's answers (``reviewResults``)."""
    if not (item.get("decision") is None and revision >= 2
            and (details.get("needsReview") or item.get("verdict") == "REVIEW")):
        return False
    key = f"second/inspection/{jid}-{item['id']}/{revision - 1}"
    return (details.get("disagreedRevision") == revision and details.get("returnedFor") not in (
        verdicts.SETTLEMENT_OPEN, verdicts.REGION_DEFECT)) or reviews.get(key, {}).get("action") == "disagree"


def undecided_sample(item, second=None):
    """``decision_records.undecided_sample`` of a photo as its inspection holds it. ``second``: the state of its second
    check. A photo sorted into a class is decided by any class."""
    decision = item.get("decision")
    return decision_records.undecided_sample(dict(
        fieldAssignment=item.get("fieldAssignment"), humanVerdict="OK" if decision and decision != "NG" else decision,
        verdict="REVIEW" if item.get("needsReview") else decision, secondCheck=second,
        decisionSourceRun=item.get("decisionSourceRun")))


def undecided_samples(db, state, jid, pids):
    """Which of these photos were drawn for the blind check and are not decided yet, read from the inspection as it is now.
    ``state``: the project's catalogue state, read before ``db``: an opinion saved in between leaves the photo undecided."""
    joined = f"{PASS_FACTS} from photos p left join evidence e on e.pid=p.id" if _has_evidence(db) else NO_FACTS
    drawn = {}
    for row in db.execute(f"select p.*, {joined} where p.result is not null and p.id in (select value from json_each(?))",
                          (json.dumps(list(pids)),)):
        item = checked_result(values(row), dict(inputIssue=row["issue"], modelInputIssue=row["model_issue"],
                                                needsReview=row["blocked"]))
        if field_evidence.audited(item):
            drawn[row["id"]] = dict(item, needsReview=bool(row["blocked"]), decisionSourceRun=row["source_run"])
    if not drawn:
        return set()
    second = dict(review_claims.inspection_check_outcomes(db, state, jid, [pid for pid in drawn if drawn[pid]["decision"]]))
    return {pid for pid, item in drawn.items() if undecided_sample(item, second.get(pid))}


# What a photo of the blind sample keeps until it is decided. A list of what stays: a value that a later version adds to the
# result is hidden until somebody enters it here.
SAMPLE_KEEPS = frozenset(InspectionPhoto.model_fields) - {
    "defectScore", "prediction", "confidence", "boxes", "regions", "readings", "candidates", "heatmapUrl", "heatmapLabel",
    "explanationUrl", "passHoldReason"} | {
    "modelId", "policyVersion", "threshold", "reviewThreshold", "passThreshold", "failThreshold", "onlyGoodCalibration",
    "fieldAssignment", "inspectionRegion", "receivedAt", "replacedAt", "width", "height"}


def hide_samples(db, project, request, jid, items):
    """Leave out what the model said of the photos of the blind sample that nobody decided yet (``undecided_samples``), for
    every reader, as the ledger does. The last step of an answer that shows photos, after ``current_verdicts``."""
    drawn = [item["id"] for item in items if field_evidence.audited(item)]
    if not drawn:
        return
    state = getattr(request.state, "inspection_check_state", None) or store.metadata(project)[0]
    hidden = undecided_samples(db, state, jid, drawn)
    for item in items:
        if item["id"] in hidden:
            for key in item.keys() - SAMPLE_KEEPS:
                del item[key]
            item.update(regionDecisions=[], overlayPreviewUrl=item["previewUrl"], fieldAssignment={
                key: value for key, value in item["fieldAssignment"].items() if key not in decision_records.SAMPLE_ANSWER})


def photo_view(db, root, project_id, item, spec=None, *, reviews=None):
    if spec is None:
        spec = stored_values.run_spec(db)
    spec = photo_recipe(db, spec, item["id"])
    stored_values.apply_photo(item, spec)
    details, whole = carry.stored(db, item["id"])
    details = details or {}
    if not whole and item.get("decision") == "NG" and spec.get("mode") != "sorting":
        # As in carried._scan, a standing reject survives damaged evidence.
        # Never recover a pass here, even if a history once contained one.
        out = photo_history.History(db, item["id"], item, details, spec).derive()
        if out["decision"] == "NG" and not out["needsReview"]:
            photo_history.apply(details, out)
    item = checked_result(item, details)
    if details.get("inputIssue") or details.get("modelInputIssue"):
        details = dict(details, fingerprint=None, regions=[], sourceRun=None, previousDecision=None)
    item["defectScore"] = defect_score(item, spec)
    if spec.get("task") == "classification" and spec.get("mode") != "sorting":
        # Use the same resolved role as the score. A watch can change labels without changing models.
        item["appliedNormalLabel"] = (spec.get("policy") or {}).get("normalLabel")
    url = f"/api/v2/projects/{project_id}/inspections/{root.name}/photos/{item['id']}/image"
    if scored_region(spec, item):
        applied = inspection_region.receipt(spec["policyState"])
        item = dict(item, appliedRegion=applied)
        if applied["masked"]:
            item["modelInputUrl"] = url + "?size=2560&modelInput=true"
    if (spec.get("task") == "classification" and item.get("prediction") and not failed(item)
            and not {"candidates", "scoreMap", "denseScoreMap"} & item.keys()):
        # Computed only when someone opens it, never during the inspection itself.
        item["explanationUrl"] = url.removesuffix("/image") + "/explanation"
    item = {k: v for k, v in item.items() if k not in {"denseScoreMap", "scoreMap", "heatmapOverlay", "classificationCAM",
                                                       "modelFingerprint", "modelWouldPass", carry.DIGEST}
            and not (k == "overlayUrl" and str(v).startswith("data:"))}
    if "candidates" in item:
        item["heatmapUrl"] = url + "?size=2048&overlay=true"
    code = stored_values.UNREADABLE if item.get("reason") == stored_values.UNREADABLE else (
        details.get("inputIssue") or decision_records.inspection_reason(item, details))
    revision = decision_revision(db, item)
    if reviews is not None and came_back(item, details, revision, root.name, reviews):
        item["returnedForDisagreement"] = True
    if failed(item) and item.get("decision") == "NG" and decision_records.has_decision_notes(db):
        note = db.execute("select reason from decision_notes where pid=? and revision=?",
                          (item["id"], revision)).fetchone()
        if note:
            item["closureReason"] = note[0]
    returned = verdicts.waits_for(details) if code == "changed_evidence" else None
    if returned and details.get("saidPass"):
        item["saidPass"] = True   # for ``current_verdicts``, which takes it out again
    judged = dict(item, policy=spec.get("policy"))
    return dict(release_answers.record(item), reasonCode=code, returnedFor=returned, passHoldReason=never_opens(item.get("reason"), judged),
                reasonMessage=reason_message(returned or code, item.get("fieldAssignment"), judged) if code else None, needsReview=details.get("needsReview", False), decisionSourceRun=details.get("sourceRun"),
                decisionSourcePhotoId=details.get("sourcePhotoId") if details.get("sourceRun") else None,
                previousDecision=details.get("previousDecision") if details.get("needsReview") else None,
                disputedDecision=details.get("disputedDecision") if details.get("needsReview") else None,
                disputedOpinion=details.get("disputedOpinion") if details.get("needsReview") else None,
                evidenceHash=details.get("fingerprint"), regionDecisions=details.get("regions", []),
                decisionRevision=revision,
                thumbnailUrl=url + "?size=256", previewUrl=url + "?size=2048",
                overlayPreviewUrl=url + ("?size=2048" if details.get("modelInputIssue") else "?size=2048&overlay=true"))


@router.get(
    "/inspections/{jid}/photos/{pid}/image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    openapi_extra=policy("read"),
)
def inspection_image(
    project_id: str, jid: str, pid: int, request: Request, overlay: bool = False,
    size: int = Query(2048, ge=32, le=2560), modelInput: bool = False, paint: bool = True,
    content: str | None = Query(None, pattern="^[0-9a-f]{64}$"),
):
    root = context(request, jid)
    from .photo_tiles import display_item
    item = display_item(root, pid)
    overlay = overlay and paints(request, root, item)
    region = None
    if modelInput:
        with connection(root) as db:
            spec = stored_values.run_spec(db)
            region = scored_region(photo_recipe(db, spec, pid), item)
            if overlay or not region or not inspection_region.geometry.has_mask(region):
                raise ApiV2Error(422, "region_preview_unavailable", "검사 당시 가린 곳을 확인할 수 없습니다.")
    if item.get("reason") == "too_large":
        raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.")
    from .image_cache import cached, judged, shown_bytes
    now = judged(root, item, content)
    # ``paint=false`` leaves the outlines alone: for a page that was not told the size of the photo and cannot draw them.
    variant = inspection_region.digest_of(region) if region else "lines" if overlay and not paint else int(overlay)
    key = f"inspection-v3/{project_id}/{jid}/{pid}-{now}-{size}-{variant}.jpg"
    return shown.photo_response(request, routes._project(request), shown.inspected(jid, pid),
                                cached(key, lambda: render_image(root, item, size, overlay, region=region, paint=paint, data=shown_bytes(root, item["id"], now))),
                                content=now,
                                counts=size >= shown.MIN_SIDE and not region)


def review_mask(mask, item, width, height):
    """Filter only the inspection copy. The saved PNG also serves the model results."""
    from PIL import ImageChops

    alpha = mask.getchannel("A")
    if not item.get("overlayUrl"):
        # patchcore_runtime.render encodes high scores as (255, green, 0) and the rest as (0, green, 255).
        alpha = ImageChops.multiply(alpha, mask.getchannel("R"))
    elif item.get("threshold") is not None:
        # The segmentation PNG has class colours but no scores. A reduced mask can no longer
        # separate touching components. Omit ambiguous overlap with a low-scoring region.
        for box in item.get("regions") or []:
            if box.get("confidence", 0) >= item["threshold"]:
                continue
            x, y = box["x"], box["y"]
            alpha.paste(0, (round(x * mask.width / width), round(y * mask.height / height),
                            round((x + box["w"]) * mask.width / width),
                            round((y + box["h"]) * mask.height / height)))
    mask.putalpha(alpha)
    return mask


def paints(request, root, item):
    """May what the model marked be painted on this photo? Not where its answer was withdrawn, and not on a photo of the
    blind sample before it is decided. That is asked each time: ``photo_tiles`` keeps the results and no decision."""
    if item.get("reason") == "legacy_model_inputs":
        return False
    if not field_evidence.audited(item):
        return True
    state = store.metadata(routes._project(request))[0]
    with connection(root) as db:
        return not undecided_samples(db, state, root.name, [item["id"]])


def render_image(root, item, size, overlay, *, data, region=None, outlines=True, paint=True):
    try:
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
    except (ValueError, OSError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.")
    if region:
        image = inspection_region.geometry.mask_image(image, region)
    width, height = image.size
    image.thumbnail((size, size))
    sx, sy = image.width / width, image.height / height
    if overlay and paint:
        overlay_url = item.get("overlayUrl") or item.get("heatmapUrl") or ""
        if "candidates" not in item and overlay_url.startswith("/api/v2/") and re.fullmatch("[a-f0-9]{64}", overlay_url.rsplit("/", 1)[-1]):
            from .image_cache import mask_path, read_intact
            model = item["modelId"]
            key = overlay_url.rsplit("/", 1)[-1]
            path = mask_path(root.parents[1], model, key)
            if path.is_file() and not path.is_symlink():
                stored = read_intact(path, key)
                if stored is None:
                    raise ApiV2Error(409, "map_changed", "저장한 표시 그림이 바뀌어 보여 줄 수 없습니다. 원본 사진으로 확인하십시오.")
                with Image.open(io.BytesIO(stored)) as mask:
                    layer = review_mask(mask, item, width, height).resize(image.size, Image.Resampling.NEAREST)
                    image.paste(layer, mask=layer)
        threshold = item.get("threshold")
        if threshold is not None and (dense := item.get("denseScoreMap")):
            import base64
            from backend.engine.dense_patch import tint
            with Image.open(io.BytesIO(base64.b64decode(dense["png"]))) as grid:
                # Stored grid values are rounded to bytes. Do not tint a bin straddling the cutoff.
                above = grid.point(lambda v: v if (v - 0.5) / 255 >= threshold else 0)
                tint(image, above, width, height, dense["cellSize"])
        elif threshold is not None and item.get("scoreMap"):
            from backend.engine.patch_inspection import tint_heatmap
            tint_heatmap(image, [tile for tile in item["scoreMap"] if tile[4] >= threshold], width, height)
    if overlay and outlines:
        draw = ImageDraw.Draw(image)
        candidates = [dict(c, w=c["width"], h=c["height"]) for c in item.get("candidates") or []]
        for box in item.get("boxes", []) + item.get("regions", []) + candidates:
            if box.get("rotated"):
                from backend.engine.oriented_geometry import RotatedBox
                points = RotatedBox(**box["rotated"]).corners()
                draw.polygon([(x*sx,y*sy) for x,y in points],outline="red",width=3)
                continue
            x, y = box["x"], box["y"]
            draw.rectangle((x*sx, y*sy, (x + box["w"])*sx, (y + box["h"])*sy), outline="red", width=3)
    output = io.BytesIO()
    image.save(output, "JPEG", quality=92, subsampling=0 if overlay or size >= shown.MIN_SIDE else 2)
    return output.getvalue()


class Review(BaseModel):
    override: bool = False
    decision: str
    revision: int | None = Field(default=None, ge=0)
    policyRevision: str | None = None
    closureReason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = None
    # A pass needs the server's record of the photo (``shown``). The statement of the line review that the part itself
    # was checked is no basis here: read only to refuse it (``shown.refuse_part``), and in no description of the API.
    partChecked: SkipJsonSchema[bool] = False
    note: SkipJsonSchema[Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]] = ""
    # How long the photo had been fully drawn on the reviewer's screen when the decision was made (ms).
    # Recorded with the action; a pass reported under MIN_VISIBLE_MS is refused. Absent means unmeasured.
    visibleMs: int | None = Field(default=None, ge=0, le=86_400_000)
    seen: seen_values.Hidden = None   # what was on the screen; stored with the action, decides nothing


# A confirmation counts only after the photo has been visible this long (the screens' own guard).
MIN_VISIBLE_MS = 400
TOO_FAST = "사진이 화면에 나온 지 0.4초가 지나기 전의 합격은 받지 않습니다. 사진을 확인한 뒤 다시 확정하십시오."


def refuse_hasty_pass(visible_ms, passing):
    """A pass reported as seen for less than the minimum is refused; a reject is the safe side and is kept."""
    if passing and visible_ms is not None and visible_ms < MIN_VISIBLE_MS:
        raise ApiV2Error(422, "pass_too_fast", TOO_FAST)


_review_guard = threading.Lock()
_waiting_reviews = {}
REVIEW_WAIT_SECONDS = 30   # the inspection connection limit includes the wait to take a turn
_REJOIN = object()   # no callback ran, so the caller may join again with its original deadline


def _review_busy():
    return ApiV2Error(503, "decision_store_busy", "판정 기록이 사용 중이라 저장하지 못했습니다. 잠시 뒤 다시 시도하십시오.")


def _commit_review(project, root, reviewer, apply):
    """Share disk syncs only among requests already waiting for the same project lock.

    No timer or background writer. Every caller waits for a durable commit of the run
    and decision ledger. Checks and writes run in submission order. A business-rule
    rejection rolls back that photo alone; a failed commit fails every caller.
    """
    until = time.monotonic() + REVIEW_WAIT_SECONDS
    while time.monotonic() < until:
        answer = _review_turn(project, root, reviewer, apply, until)
        if answer is not _REJOIN:
            return answer
    raise _review_busy()


def _review_turn(project, root, reviewer, apply, until):
    lock = store.project_lock(project)
    key = (root, reviewer)
    result = Future()
    result.deadline = until
    # Whoever gets the lock first writes for the others. Each write keeps its own caller's context, with the
    # check of the approval it was given for (decision_records.check_before_save).
    own = contextvars.copy_context()
    entry = (result, lambda db: own.run(apply, db))
    with _review_guard:
        _waiting_reviews.setdefault(key, []).append(entry)
    # The same lock also keeps the revision stable during a second person's check.
    # A peer may already have committed our write. Don't queue its answer behind
    # a new writer (which may have a whole inspection to store).
    while not lock.acquire(timeout=.02):
        if result.done():
            return result.result()
        if time.monotonic() >= until:
            with _review_guard:
                queue = _waiting_reviews.get(key)
                if queue and entry in queue:
                    queue.remove(entry)
                    if not queue:
                        del _waiting_reviews[key]
                    raise _review_busy()
            # Another request took this entry. Only its commit can say whether it was stored.
            return result.result()
    try:
        if result.done():
            return result.result()
        with _review_guard:
            waiting = _waiting_reviews.pop(key)
        reserved = False
        try:
            answers = []
            # Nobody spends another caller's budget. On a failed reservation the other requests
            # can take their own turns. After the first write the whole commit must stand or fail.
            until = min(getattr(pending, "deadline", until) for pending, _ in waiting)
            ensure_run_available(project, root.name)
            # Join the group before reading the schema. A separate SQLite reader
            # per photo can wait behind the previous sync and miss its turn.
            inspection_counts.ensure(root)
            remaining = until - time.monotonic()
            if remaining <= 0:
                for pending, _ in waiting:
                    pending.set_result(_REJOIN)
                return _REJOIN
            with connection(root, timeout=max(.001, remaining)) as db:
                decision_records.begin_run_write(db, root)
                reserved = True
                carried.require_compared(project)
                for pending, write in waiting:
                    if time.monotonic() >= getattr(pending, "deadline", float("inf")):
                        answers.append(_review_busy())
                        continue
                    db.correction_warning = db.withdraw_warning = None  # only this person receives the result of their own withdrawal
                    db.execute("savepoint review_photo")
                    try:
                        answers.append(write(db))
                    except ApiV2Error as exc:
                        db.execute("rollback to review_photo")
                        answers.append(exc)
                    db.execute("release review_photo")
        except BaseException as exc:
            if isinstance(exc, sqlite3.OperationalError) and record_wait.busy(exc):
                if not reserved:
                    for pending, _ in waiting:
                        pending.set_result(_REJOIN)
                    return _REJOIN
                busy = _review_busy()
                busy.__cause__ = exc
                exc = busy
            for pending, _ in waiting:
                pending.set_exception(exc)
            raise exc
        for (pending, _), answer in zip(waiting, answers, strict=True):
            if isinstance(answer, ApiV2Error):
                pending.set_exception(answer)
            else:
                pending.set_result(answer)
        return result.result()
    finally:
        lock.release()


def return_unsupported(db, project, jid, pid, history, out, details, trial, revision, at):
    """An undo (or a region answer taken back) brings back a repeat whose original no longer stands: the server takes
    it back in the same transaction (``verdicts`` rule 5), as it would have when the original changed. Returns what
    stands then."""
    reason = carried.copy_reason(db, jid, pid, out, details, trial, lambda: deleted_run_ids(store.metadata(project)[0]),
                                 state=lambda: store.metadata(project)[0])   # read only for a repeat
    if not reason:
        return out
    # A person's confirmation of the repeat follows the same original (``confirms``).
    source = out if out["sourceRun"] else out["confirms"]
    history.append(revision, "undo", out["decision"], None, "server", at,
                   dict(kind=verdicts.RETURN, reason=reason, seq=carried.next_seq(db),
                        previous=dict(sourceRun=source["sourceRun"], decision=out["decision"],
                                      **({"sourcePhotoId": source["sourcePhotoId"]} if source.get("sourcePhotoId") else {}))))
    return history.derive()


NOTHING_TO_UNDO = "되돌릴 확정 판정이 없습니다."


def undo_target(standing, base, user, previous):
    """What pressing undo on a photo is about: ``(kind, target, verdict, sorting)`` or None (nothing a person
    can take back stands). ``standing`` is ``verdicts.fold`` of the photo's history and ``base`` the photo
    before anyone acted. A person takes back only their own action (``verdicts.UNDO``). Pressed on someone
    else's decision, on the repeated decision of the automatic result, or on what an earlier version left,
    it is a disagreement with that decision (``verdicts.DISAGREE``): the photo waits for a person and a
    disputed reject keeps its weight."""
    found = verdicts.undo_action(standing, user)
    if found is not None and (previous is not None or found[0] == verdicts.UNDO):
        # With no decision on the photo, only a person's own disagreement (or their own disputed reject)
        # can be taken back.
        top = standing["top"] or {}
        return found[0], found[1], top.get("verdict"), bool(top.get("sorting"))
    if previous is None:
        return None
    if standing["kind"] == "legacy":
        state = standing["by"].get("state") or {}
        if state.get("decision") is not None:
            return verdicts.DISAGREE, standing["by"]["rev"], state["decision"], bool(state.get("sorting"))
    if standing["kind"] is None and base.get("source"):
        own = standing["objections"].get(user)
        if own is not None and own["kind"] == verdicts.CARRIED:
            return verdicts.UNDO, own["rev"], previous, False   # their own reject, repeated here
        return verdicts.DISAGREE, None, previous, bool(base.get("sorting"))
    return None


def photo_action(db, project, jid, pid, spec, trial, user, *, decision=None, closure_reason=None,
                 disagreement=False, settlement=None, opinion=None, revision=None, previous=None, at=None,
                 seq=None):
    """The action a request appends to the photo's history, and what then stands (``verdicts.photo``).

    Returns ``(history, event, meta, out)``; nothing is written. ``revision`` is the action's own revision.
    ``opinion``: what a second person who disagrees said in so many words (None: only that they disagree).
    For an undo, rule 6 of ``verdicts`` is applied here: a pass that the undo brings back is held when
    someone else's reject or a dispute stands on the same picture now (recorded with the undo)."""
    raw = photo(db, pid)
    details = carry.read(db, pid)
    history = photo_history.History(db, pid, raw, details, spec)
    ended = {}
    if decision is not None and carried.repeat_withdrawn(db, history, lambda: deleted_run_ids(store.metadata(project)[0])):
        # The author of the repeated reject no longer holds it on the original: it is no word against passing here.
        ended = dict(repeatEnded=True)
    if settlement is not None:
        # A second person's agreement is an opinion too: the catalogue keeps it, not the photo's own history.
        said = opinions.with_agreements(history.actions(), jid, pid, store.metadata(project)[0], spec.get("trial"),
                                        spec.get("mode") == "sorting")
        if not verdicts.unsettled(dict(history.standing(), events=said)):
            raise ApiV2Error(409, "nothing_to_settle", "정리할 이견이 없습니다. 최신 판정을 다시 확인하십시오.")
        sorting = carried.is_category(spec["mode"], decision, failed(raw), False)
        meta = dict(kind=verdicts.SETTLE, verdict=decision, sorting=sorting, reason=settlement)
    elif decision is not None:
        sorting = carried.is_category(spec["mode"], decision, failed(raw), bool(closure_reason))
        standing = history.standing()
        if ended:
            standing = verdicts.without_repeat(standing)
        kind, target, disputed = verdicts.decide_action(standing, user, decision, sorting)
        if kind == verdicts.DISAGREE:
            # Rule 2: someone else's reject stands. This pass is recorded as a disagreement with it.
            meta = dict(kind=kind, target=target, verdict=disputed, sorting=False, via="decide", opinion=decision)
        else:
            meta = dict(kind=verdicts.DECIDE, verdict=decision, sorting=sorting)
            source = history.base.get("source")
            if (source and decision == history.base.get("decision") and verdicts.passes(meta)
                    and standing["returned"] is None
                    and not carried.original_changed(db, source, decision, lambda: deleted_run_ids(store.metadata(project)[0]))):
                # The person confirms the pass this photo repeated, while the repeat stands: it stays a repeat
                # of that original as well, and follows it when it changes (``verdicts`` rule 5). Once the
                # repeat was taken back, or the original waits for a person itself (a reject given on this photo
                # sent it back), a person's pass is their own decision.
                meta["confirms"] = {key: source[key] for key in ("sourceRun", "sourcePhotoId") if key in source}
    else:
        found = undo_target(history.standing(), history.base, user, previous)
        if found is None:
            raise ApiV2Error(409, "no_decision", NOTHING_TO_UNDO)
        kind, target, verdict, sorting = found
        if disagreement:
            kind = verdicts.DISAGREE
        meta = dict(kind=kind, target=target)
        if kind == verdicts.DISAGREE:
            meta.update(verdict=verdict, sorting=sorting, via="second" if disagreement else "undo")
            if opinion is not None:
                meta["opinion"] = opinion   # the verdict the second person chose themselves
    meta.update(ended)
    if seq is not None:
        meta["seq"] = seq
    event = dict(rev=revision, actor=user, at=at, **meta)
    facts = dict(hold=False) if decision is not None else None
    # Rule 6 of ``verdicts``: an undo never brings a pass back (the derivation holds it), so nothing about
    # the same picture elsewhere is looked up or recorded with it.
    out = history.derive([event], facts)
    return history, event, meta, out


def said_before(request, jid, pid, revision):
    """``(decision, actions)`` of a photo: who decided it at ``revision`` and when, and who else acted on it when
    (``access.unaware``)."""
    with connection(context(request, jid)) as db:
        said = {rev: dict(actor=who, at=at) for rev, who, at in db.execute(
            "select revision, actor, at from decisions where pid=? order by revision", (pid,))}
        return said.get(revision, {}), [*said.values(), *(
            dict(actor=answer["actor"], at=answer["at"]) for answer in carry.region_answers(db, pid))]


def shown_photo(db, project, request, root, project_id, pid):
    """One photo as the answer to a decision on it. ``db``: the run with the ledger attached."""
    result = photo_view(db, root, project_id, photo(db, pid))
    checks_now(request, project)
    attach_settlements(db, project, request, root.name, [result])
    attach_region_answers(db, request, [result])
    attach_second_checks(db, request, root.name, [result])
    attach_undo_records(db, request, root.name, [result])
    attach_earlier(db, project, request, root.name, [result])
    from . import held_now
    current_verdicts(db, project, root.name, [result], ledger=db, reader=actor(request), request=request)
    held_now.name_words(db, project, root.name, [result], getattr(request.state, "blind_reader", None), ledger=db)
    hide_samples(db, project, request, root.name, [result])
    also = getattr(db, "withdraw_warning", None) or getattr(request.state, "withdraw_warning", None)
    if warning := live_copies.copy_warning(db, root.name, pid, also=also):
        result["passCopyWarning"] = warning
    if warning := getattr(db, "correction_warning", None) or getattr(request.state, "correction_warning", None):
        result["correctionWarning"] = warning
    return result


def unmatched_pass(db, project, jid, spec, pid):
    """Is the person's pass on this photo a re-check because its record cannot be matched (``decision_records.unmatched``) or
    read (``stored_values``), or because a second person's answer holds it (``held_by_answer``)? ``db``: the run with the
    ledger attached."""
    row = db.execute("select body from mes.decisions where id=?", (f"{jid}-{pid}",)).fetchone()
    record = decision_records.record_recovery.readable(row[0]) if row and spec.get("mode") != "sorting" else None
    state = store.metadata(project)[0]
    return record is not None and bool(
        decision_records.unmatched(record, state) or stored_values.marks(stored_values.record(record))
        or decision_records.held_by_answer(record, state))


def require_readable(db, root, pid):
    """Before anything but a reject is stored on a photo (``photo_history.unreadable``, ``doubted_values``)."""
    if doubted_values.against_record(db, root.name, pid):
        # What is refused leaves no mark in the inspection: the comparison that is owed now writes it.
        carried.ask_again(root.parent.parent, root.name, read=True)
    elif not photo_history.unreadable(db, [pid]):
        return
    raise ApiV2Error(409, "record_unmatched", "이 사진의 검사 이력에 해석할 수 없거나 판정 기록과 내용이 다른 항목이 있어 합격 판정과 "
                                              "되돌리기, 이견 정리를 저장할 수 없습니다. 불합격 판정만 저장할 수 있습니다.")


class AnsweredMeanwhile(ApiV2Error):
    """Somebody passed the photo between the question whether it waits for this person and their decision: it is their
    second opinion now, which another place records. They are not told of it."""

    def __init__(self):
        super().__init__(409, "revision_conflict", "최신 검사 결과를 다시 확인하십시오.")


@line_stops.announces(lambda given: given["decision"] != "OK")
def change_decision(request, project_id, jid, pid, decision, revision, expected_policy, override=False, *,
                    closure_reason=None, disagreement=False, settlement=None, opinion=None, visible_ms=None, records=None,
                    seen=None, asked_at=None):
    """``asked_at``: the photo's own number when the caller asked whether the photo waits for this person."""
    root = context(request, jid)
    project = routes._project(request)
    user = actor(request)
    carried.ensure(project)
    pass_releases.require_countable(project)

    def apply(db):
        row = photo(db, pid)
        spec = stored_values.run_spec(db)
        if expected_policy is not None and expected_policy != policy_revision(jid, spec, db):
            raise ApiV2Error(409, "policy_changed", "검사 기준이 변경되었습니다. 다시 확인하십시오.")
        trial = bool(spec.get("trial"))
        spec = photo_recipe(db, spec, pid)
        current = decision_revision(db, row)
        stood = previous = db.execute("select decision from photos where id=?", (pid,)).fetchone()[0]
        details = carry.read(db, pid)
        # A pass that waits for its second person is an ordinary re-check for somebody who is not told of it: every check
        # below is made on the photo as they are shown it (``current_verdicts``). A reject counts at once for everybody.
        plain = None if disagreement else getattr(request.state, "plain_reader", None)
        numbers = review_claims.told_numbers(db, store.metadata(project)[0], jid, plain, {pid: stood}) if (
            plain and spec.get("mode") != "sorting") else {}
        expected, unseen = numbers.get(pid, current), stood == "OK" and pid in numbers
        if unseen:
            previous = None
        stale = (revision is None and current > 1) or (revision is not None and revision != expected)
        # An action nobody can read, on any row: only a reject can be stored (in a sorting inspection, which has none, a
        # new class). The unreadable action stays where it is, so no later press ever makes the photo a pass.
        differ = doubted_values.against_record(db, jid, pid)
        unread = bool(differ) or pid in photo_history.unreadable(db, [pid])
        if unread and not stale and (decision is None or settlement is not None
                                     or decision != "NG" and spec.get("mode") != "sorting"):
            require_readable(db, root, pid)
        if stale and not unread and disagreement and revision is not None and revision < current:
            # A second person disagrees with the decision they were shown, by its revision. An undo may have
            # brought that decision back after later rows (RV4-7): it is still the one to check while it stands.
            standing = photo_history.History(db, pid, photo_history.row_of(db, pid), carry.read(db, pid),
                                             spec).standing()
            stale = standing["kind"] != "decided" or standing["decision"]["rev"] != revision
        if stale:
            raise ApiV2Error(409, "revision_conflict", "최신 검사 결과를 다시 확인하십시오.")
        if unseen and asked_at not in (None, current):
            raise AnsweredMeanwhile
        if details and details.get("modelInputIssue") and expected_policy is None:
            raise ApiV2Error(409, "revision_required", "모델 사용이 중지되었습니다. 사진을 다시 확인하십시오.")
        # A repeat whose original changed is taken back first; a decision on what it showed is stale.
        carried.require_not_queued(db, jid, pid)
        unreadable_result = row.get("reason") == stored_values.UNREADABLE or stored_values.unread(row, spec)
        if unreadable_result and (decision != "NG" or spec.get("mode") == "sorting" and not closure_reason):
            raise ApiV2Error(409, stored_values.UNREADABLE, stored_values.MESSAGE)
        row = checked_result(row, details or {})
        if unseen:
            row.update(verdict="REVIEW", decision=None, reviewer=None, reviewedAt=None)
        editable = details and (details["needsReview"] or details["sourceRun"])
        if without_photo(row):
            raise ApiV2Error(422, "no_picture", "사진이 없는 기록은 판정할 수 없습니다. 부품을 어떻게 처리했는지 적어 처리 완료로 닫으십시오.")
        if decision is not None:
            if decision != "NG" and stored_values.marks(spec):
                raise ApiV2Error(409, stored_values.UNREADABLE, stored_values.MESSAGE)
            # A pass of the model that is re-check now is a photo a person has to confirm, like any other.
            # So is a settled pass that waits for one more person's good, for everybody whose good is not in it (J5), and,
            # for everybody, a person's pass whose record cannot be matched.
            if not editable and not override and (previous is not None or row["verdict"] != "REVIEW" and not (
                    row["verdict"] == "OK" and stopped_passes(db, project, jid, spec, [pid], db))) and not (
                    unread or previous == "OK" and (unreadable_result or review_claims.settled_waiting_for(
                        db, store.metadata(project)[0], jid, [pid], user) or unmatched_pass(db, project, jid, spec, pid))):
                raise ApiV2Error(409, "already_decided", "확인 대기 중인 사진만 확정할 수 있습니다. 최신 판정을 확인하십시오.")
            if closure_reason and (not failed(row) or decision != "NG" or override):
                raise ApiV2Error(422, "invalid_closure", "처리하지 못한 사진만 사유를 남겨 불합격으로 마감할 수 있습니다.")
            allowed = spec["classes"] if spec["mode"] == "sorting" and not closure_reason else ["OK", "NG"]
            if decision not in allowed:
                raise ApiV2Error(422, "invalid_decision", "판정 값을 확인하십시오.")
            legacy_error = row.get("reason") and set(row) <= {
                "id", "name", "decision", "reviewer", "reviewedAt", "verdict", "reason"
            }
            if (failed(row) or legacy_error) and (decision == "OK" or (spec["mode"] == "sorting" and not closure_reason)):
                raise ApiV2Error(422, "processing_failed", "처리하지 못한 사진은 합격으로 확정할 수 없습니다.")
            # A sorting class lets the part go on like a pass (verdicts.passes); a closure is a reject.
            # It asks both: what the screen measured, and the server's own record that the photo was sent (``shown``).
            passing = not disagreement and (decision == "OK" or (spec["mode"] == "sorting" and not closure_reason))
            refuse_hasty_pass(visible_ms, passing)
            if passing:
                shown.require(project, user, shown.inspected(jid, pid))
        elif unseen:
            raise ApiV2Error(409, "no_decision", NOTHING_TO_UNDO)   # as on a photo nobody decided
        at = datetime.now(timezone.utc).isoformat()
        # Every action is appended to the photo's history and what stands is derived from the whole history
        # (verdicts.photo). Nothing is restored from a saved earlier state.
        seq = carried.next_seq(db)
        doubted_values.note(db, pid, differ)
        history, event, meta, out = photo_action(
            db, project, jid, pid, spec, trial, user, decision=decision, closure_reason=closure_reason,
            disagreement=disagreement, settlement=settlement, opinion=opinion, revision=current + 1,
            previous=previous, at=at, seq=seq)
        review_claims.require_records(records, meta["kind"])
        history.keep_frozen()
        history.carried_row()
        history.keep_base()
        # The record says what the action was: an undo pressed on someone else's decision is recorded as a
        # disagreement with it, not as an undo (verdicts rule 1).
        name = ("settlement" if meta["kind"] == verdicts.SETTLE
                else "disagreement" if meta["kind"] == verdicts.DISAGREE and not disagreement
                else "decision" if decision is not None or disagreement else "undo")
        if visible_ms is not None and (decision is not None or disagreement):
            meta["visibleMs"] = visible_ms   # appended with the action, never changed afterwards
        meta.update(shown.by_assistant(request))
        if name != "undo" and decision_records.unusable(row):
            meta["sampleUnreadable"] = True   # decided knowing of it: the photo no longer waits for that (``derive``)
        if seen is not None and (decision is not None or disagreement):
            meta["seen"] = seen.model_dump()
        history.append(current + 1, name, stood, out["decision"], user, at, meta)
        deleted = lambda: deleted_run_ids(store.metadata(project)[0])  # noqa: E731 (read only when needed)
        out = return_unsupported(db, project, jid, pid, history, out, details, trial, current + 2, at)
        if closure_reason:
            db.execute("""create table if not exists decision_notes(
                pid integer, revision integer, reason text not null, primary key(pid, revision))""")
            db.execute("insert into decision_notes values(?,?,?)", (pid, current + 1, closure_reason))
        if decision is not None and details and (details.get("inputIssue") or details.get("modelInputIssue")):
            details["inputHold"] = False   # a person has looked at the photo since its result was withdrawn
        details = photo_history.write(db, pid, out, details)
        # The same transaction tells the project which decisions stand, in the order they were made,
        # and queues every inspection that repeated the previous one for another look.
        carried.reindex(project, db, jid, pid, row["name"], out, details, trial=trial, actor=user, deleted=deleted,
                        agreed=lambda: carried.agreed_left(history, jid, pid, lambda: store.metadata(project)[0], trial))
        if details:
            db.execute("create table if not exists decision_evidence(pid integer, revision integer, fingerprint text, primary key(pid,revision))")
            db.execute("insert into decision_evidence values(?,?,?)", (pid, current + 1, details["fingerprint"]))
        field_state = store.metadata(project)[0] if row.get("fieldAssignment") or (details or {}).get("inputIssue") else None
        decision_records.run_record(db, root, project_id, spec, pid, field_state=field_state)
        # A watch may have copied this photo as a pass. If it is no pass any more, that copy leaves the pass folder.
        live_copies.take_back(project, db, root, pid,
                              "second_check_disagreement" if disagreement else "decision_changed", user, judged=True)
        return shown_photo(db, project, request, root, project_id, pid)

    def write(db):
        return pass_releases.checked(project, db, lambda: apply(db), own=[f"{jid}-{pid}"])

    # Undo and overrides (including a second-person disagreement) take their own turn.
    if decision is None or override or pass_releases.only_asked():
        inspection_counts.ensure(root)
        with review_write(project, root) as db:
            return write(db)
    try:
        return _commit_review(project, root, user, write)
    finally:
        # Every decision of the batch is durable once the lock is released. Each caller does its own
        # follow-up (a no-op for all but the one that queued something).
        after_decision(project)


class RegionDecision(BaseModel):
    decision: Literal["confirm", "dismiss"]
    evidenceHash: str = Field(pattern="^[0-9a-f]{64}$")
    # The answer the page showed for this region; null is an answer too (nobody answered yet). Absent: not compared.
    expectedDecision: Literal["confirm", "dismiss"] | None = None


def _answered_region(db, request, project, root, project_id, jid, pid):
    """The photo as the answer to a region answer, read with the ledger inside the same change."""
    result = photo_view(db, root, project_id, photo(db, pid))
    from . import held_now
    checks_now(request, project)
    attach_settlements(db, project, request, jid, [result])
    attach_region_answers(db, request, [result])
    attach_second_checks(db, request, jid, [result])
    attach_undo_records(db, request, jid, [result])
    attach_earlier(db, project, request, jid, [result])
    current_verdicts(db, project, jid, [result], ledger=db, reader=actor(request), request=request)
    held_now.name_words(db, project, jid, [result], getattr(request.state, "blind_reader", None), ledger=db)
    hide_samples(db, project, request, jid, [result])
    also = getattr(db, "withdraw_warning", None) or getattr(request.state, "withdraw_warning", None)
    if warning := live_copies.copy_warning(db, root.name, pid, also=also):
        result["passCopyWarning"] = warning
    if warning := getattr(db, "correction_warning", None) or getattr(request.state, "correction_warning", None):
        result["correctionWarning"] = warning
    return result


def reads_region_answers(db, request, root, project_id, jid, pid):
    """Does the person asking read what others answered on the regions of this photo (``attach_second_checks``)? One who
    still owes the second opinion does not, and a refusal that names or implies an answer would tell them."""
    row = photo_view(db, root, project_id, photo(db, pid))
    attach_second_checks(db, request, jid, [row])
    return not row.get("opinionHidden")


@router.put("/inspections/{jid}/photos/{pid}/regions/{index}/decision", responses={200: {"model": InspectionPhoto}},
            openapi_extra=policy("write", RegionDecision))
@line_stops.announces(lambda given: given["body"].decision == "confirm")
def review_region(project_id: str, jid: str, pid: int, index: int, request: Request, body: RegionDecision):
    """One person's answer to one region. A defect is their defect opinion on the photo (``verdicts`` rule 13): what
    stands on the photo is derived again, and everything that follows a decision follows this answer too."""
    root = context(request, jid)
    project, user = routes._project(request), actor(request)
    inspection_counts.ensure(root)
    carried.ensure(project)
    pass_releases.require_countable(project)

    def apply(db):
        item = photo(db, pid)
        details = carry.read(db, pid)
        if (not details or details.get("inputIssue") or details.get("modelInputIssue")
                or not details["fingerprint"] or not 0 <= index < len(details["regions"])):
            raise not_found("검사 영역")
        region = details["regions"][index]
        if region["evidenceHash"] != body.evidenceHash:
            raise ApiV2Error(409, "evidence_changed", "검사 영역이 변경되었습니다.")
        require_readable(db, root, pid)
        if "expectedDecision" in body.model_fields_set and reads_region_answers(db, request, root, project_id, jid, pid):
            if region["decision"] == body.decision and region.get("reviewer") == user and not region.get("sourceRun"):
                return _answered_region(db, request, project, root, project_id, jid, pid)   # sent again: nothing more is written
            if region["decision"] != body.expectedDecision:
                raise ApiV2Error(409, "region_answer_changed",
                                 "이 영역의 답이 바뀌어 기록하지 않았습니다. 지금 표시된 답을 확인한 뒤 다시 답하십시오.",
                                 details=dict(decision=region["decision"]))
        # A repeat whose original changed is taken back first, as before a decision.
        carried.require_not_queued(db, jid, pid)
        spec = stored_values.run_spec(db)
        trial, recipe, at = bool(spec.get("trial")), photo_recipe(db, spec, pid), datetime.now(timezone.utc).isoformat()
        read = lambda: photo_history.History(db, pid, photo_history.row_of(db, pid), details, recipe)  # noqa: E731
        history = read()
        history.keep_frozen()
        history.carried_row()
        history.keep_base()
        for key in ("sourcePhotoId", "viaAssistant"):   # of the answer before this one
            region.pop(key, None)
        region.update(decision=body.decision, sourceRun=None, reviewer=user, reviewedAt=at, **shown.by_assistant(request))
        carry.write(db, pid, details, seq=carried.next_seq(db))
        history = read()
        # Taking the last confirmed defect back brings no pass back either (``verdicts`` rule 6).
        out = history.derive()
        out = return_unsupported(db, project, jid, pid, history, out, details, trial, decision_revision(db, item) + 1, at)
        details = photo_history.write(db, pid, out, details)
        carried.reindex(project, db, jid, pid, item["name"], out, details, trial=trial, actor=user,
                        deleted=lambda: deleted_run_ids(store.metadata(project)[0]),
                        agreed=lambda: carried.agreed_left(history, jid, pid, lambda: store.metadata(project)[0], trial))
        decision_records.run_record(db, root, project_id, recipe, pid,
                                    field_state=store.metadata(project)[0] if item.get("fieldAssignment") else None)
        # A region a person confirms as a defect ends the photo's pass like any other change.
        live_copies.take_back(project, db, root, pid, "region_decision_changed", user, judged=True)
        return _answered_region(db, request, project, root, project_id, jid, pid)

    with review_write(project, root) as db:
        return pass_releases.checked(project, db, lambda: apply(db), own=[f"{jid}-{pid}"])


@router.post(
    "/inspections/{jid}/photos/{pid}/decision", responses={200: {"model": InspectionPhoto}}, openapi_extra=policy("write", Review)
)
def review_inspection(project_id: str, jid: str, pid: int, request: Request, body: Review):
    shown.refuse_part(body.partChecked, body.note)
    if (body.revision is None) != (body.policyRevision is None):
        raise ApiV2Error(422, "invalid_request", "행과 검사 기준의 리비전을 함께 보내십시오.")
    if body.override and body.revision is None:
        raise ApiV2Error(422, "invalid_request", "번복 시 현재 리비전이 필요합니다.")
    plain = getattr(request.state, "plain_reader", None)
    # Somebody who is not told that a first opinion waits may send a change of the verdict they read: it answers the
    # first opinion all the same.
    # Their number of a photo that somebody passed can be 0 (``review_claims.shown_number``).
    asks = (body.revision or plain and body.revision == 0) and not body.closureReason and (not body.override or plain)
    for again in (True, False):
        asked_at = None
        if asks:
            from . import review_queue

            carried.ensure(routes._project(request))
            if plain:   # only then the check is on
                with connection(context(request, jid)) as db:
                    asked_at = decision_revision(db, photo(db, pid))
            if review_queue.second_in_review(request, project_id, jid, pid, body):
                return stored_photo(request, project_id, jid, pid)
        try:
            return _claim_ends(request, jid, pid, change_decision(
                request, project_id, jid, pid, body.decision, body.revision, body.policyRevision,
                body.override, closure_reason=body.closureReason, visible_ms=body.visibleMs, seen=body.seen,
                asked_at=asked_at))
        except AnsweredMeanwhile:
            if not again:
                raise


def stored_photo(request, project_id, jid, pid):
    """The photo as the answer to a second opinion, which the catalogue keeps and not the inspection."""
    project, root = routes._project(request), context(request, jid)
    with connection(root) as db:
        decision_records.attach(db, store.v2_dir(project))
        return shown_photo(db, project, request, root, project_id, pid)


def _claim_ends(request, jid, pid, stored):
    """``stored``, the answer to a decision that is stored now. The claim taken for it ends with it."""
    # The project was authorized before the write. A new comparison or numbering
    # may have begun since then. Do not submit the durable answer for admission again.
    project = request.state.scoped_project
    try:
        state = getattr(request.state, "inspection_check_state", None) or store.metadata(project)[0]
        review_claims.end_claim(project, state, jid, pid, actor(request))
    except (ApiV2Error, sqlite3.Error, OSError):
        # The decision is stored and its answer has to say so. The claim ends by itself later.
        logging.getLogger(__name__).warning("A claim could not be ended after its decision", exc_info=True)
    return stored


class Handled(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    """What happened to the part."""


@router.post("/inspections/{jid}/photos/{pid}/handled", responses={200: {"model": InspectionPhoto}},
             openapi_extra=policy("direct", Handled))
def close_handled(project_id: str, jid: str, pid: int, request: Request, body: Handled):
    """Close a record without a picture. Nobody can judge it, so this is no verdict: it is neither a pass nor a reject,
    enters no rate of people's decisions, and says nothing about a later photo of the same file name. The record stays
    in the totals as a photo that was not inspected."""
    root = context(request, jid)
    inspection_counts.ensure(root)
    with review_write(routes._project(request), root) as db:
        item = photo(db, pid)
        if not without_photo(item):
            raise ApiV2Error(422, "picture_exists", "사진이 있는 기록은 사진을 보고 판정하십시오.")
        if item.get("handled"):
            raise ApiV2Error(409, "already_handled", "이미 처리 완료로 닫은 기록입니다.")
        inspection_counts.count_handled(db)
        handled = dict(note=body.note, by=actor(request), at=datetime.now(timezone.utc).isoformat())
        db.execute("update photos set result=json_set(result,'$.handled',json(?)) where id=?", (json.dumps(handled), pid))
        inspection_counts.note_handled(db, pid)
        spec = stored_values.run_spec(db)
        decision_records.run_record(db, root, project_id, photo_recipe(db, spec, pid), pid)
        return photo_view(db, root, project_id, photo(db, pid), spec)


@router.delete("/inspections/{jid}/photos/{pid}/decision", responses={200: {"model": InspectionPhoto}}, openapi_extra=policy("write"))
def undo_inspection(project_id: str, jid: str, pid: int, request: Request,
                    revision: int = Query(ge=1), policyRevision: str = Query(min_length=64, max_length=64),
                    records: Literal["undo", "disagreement"] | None = None):
    """A person takes back their own latest action on the photo; on anybody else's decision this records a disagreement
    with it (``undo_target``). An agreement given as the second person is an action of its own
    (``review_queue.undo_agreement``): only that is taken back, and the first decision waits again.
    ``records``: what the caller expects this to record (``undoRecords`` of the photo); 409 when it would be the other."""
    from . import review_queue

    carried.ensure(routes._project(request))
    if review_queue.undo_agreement(request, project_id, jid, pid, revision, policyRevision, records):
        return stored_photo(request, project_id, jid, pid)
    return change_decision(request, project_id, jid, pid, None, revision, policyRevision,
                           records=records or review_queue.expected_records(request, jid, pid, revision))


class Settlement(BaseModel):
    """A manager's settlement of a disagreement on a photo (``verdicts`` rule 2): the decision that stands
    from now on and why, both kept in the photo's history."""
    decision: str
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    revision: int = Field(ge=1)
    policyRevision: str = Field(min_length=64, max_length=64)
    # How long the photo had been on the manager's screen (ms), as for a decision (``Review``). It decides nothing.
    visibleMs: int | None = Field(default=None, ge=0, le=86_400_000)
    seen: seen_values.Hidden = None
    partChecked: SkipJsonSchema[bool] = False   # read only to refuse it (``shown.refuse_part``)


@router.post("/inspections/{jid}/photos/{pid}/settlement", responses={200: {"model": InspectionPhoto}},
             openapi_extra=policy("write", Settlement))
def settle_inspection(project_id: str, jid: str, pid: int, request: Request, body: Settlement):
    """A manager settles a disagreement (이견 정리): a reject that someone else's pass disputes, or a pass
    that someone disputes. Only a manager may; the written reason is kept with the decision."""
    shown.refuse_part(body.partChecked)
    # Whoever took the photo, for its decision or as its second person, answers first (``access.enforce`` asks this of a
    # decision and of its undo). A manager can take a claim over in the project settings.
    if review_claims.inspection_claims(store.metadata(routes._project(request))[0], jid, actor(request),
                                       second=True).get(str(pid)) == "other":
        raise ApiV2Error(409, "claimed", "다른 사람이 확인하고 있는 사진은 정리할 수 없습니다.")
    return _claim_ends(request, jid, pid, change_decision(
        request, project_id, jid, pid, body.decision, body.revision, body.policyRevision, True, settlement=body.reason,
        visible_ms=body.visibleMs, seen=body.seen))


@router.get("/inspections/{jid}/results.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
            openapi_extra=policy("read"))
@leaving.complete
def inspection_csv(project_id: str, jid: str, request: Request, timeZone: str | None = Query(None, max_length=64)):
    root = context(request, jid)
    from urllib.parse import quote
    from .access import person_formatter
    # The number of unfinished photos is stable only once processing has stopped.
    live = ledger().get(jid).state in ("accepted", "running", "stopping")
    inspection_counts.ensure(root)
    # Retain the legacy query parameter for old links.
    zone = display_names.display_zone(request, fallback=timeZone)
    with connection(root) as db:
        spec = stored_values.run_spec(db)
        scope = "검사 중_"
        if not live:
            total, _, buckets = inspection_counts.read(db)
            unprocessed = total - sum(row["n"] for row in buckets)
            scope = display_names.export_scope(unprocessed) if total else "접수 없음_"
    # 사람이 여는 파일: 프로젝트·검사 시각·검사 이름 (식별자는 ASCII 대체 이름에만 남긴다)
    project = routes._project(request)
    name = display_names.run_export_name(project["name"], spec, zone, scope=scope) + "_검사 결과.csv"
    disposition = f"attachment; filename=\"{jid}.csv\"; filename*=UTF-8''{quote(name)}"
    checks = getattr(request.state, "inspection_check_state", {})
    blocks, size = leaving.spooled(project, csv_chunks(
        root, person_formatter(request), zone, checks, project=project, live=live,
        reader=getattr(request.state, "blind_reader", None)))
    return StreamingResponse(blocks, media_type="text/csv",
                             headers={"Content-Disposition": disposition, "Content-Length": str(size)})


def csv_chunks(root, person=lambda value: value, zone=None, check_state=None, *, project=None, task=None, reader=None,
               live=False):
    """The rows of one inspection, written from one copy of it. Its passes are asked about while they are written, and
    once more all together at the end: ``leaving.Changed`` when that is not the same any more. ``live``: it goes on."""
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
    from .decision_reasons import reason_message
    from . import report_cover, report_sorting
    from .report_tables import (InspectionPeriods, PASS_RULE_LABELS, SPATIAL_COLUMNS, blind_sample,
                                inspection_prediction, label, local_timestamp, table_exists)

    writer = csv.writer(out)
    header = ["번호", "사진", "모델 분류", "확신도", "점수", "자동 판정", "사유", "수정 판정", "검토자",
              "검토 시각", "현재 판정", "재검토 사유"]
    # One SQLite snapshot for all rows, read in bounded chunks.
    with closing(sqlite3.connect((root/"run.sqlite").resolve().as_uri()+"?mode=ro",
                                 uri=True, check_same_thread=False, timeout=record_wait.seconds(root.parent.parent, 30))) as db, ExitStack() as opened:
        db.row_factory = sqlite3.Row
        moment, mode = None, stored_values.run_spec(db).get("mode")
        if project is not None and mode != "sorting":
            # Before the first row is read: what changes from here on is seen at the end.
            moment = opened.enter_context(leaving.moment(project, run=root.name, read=db, live=live))
        db.execute("begin")
        spec = stored_values.run_spec(db)
        recipe_of = photo_recipes(db, spec)
        check_state = review_claims.read_after(project, check_state)   # after the records (R6-26)
        if moment and check_state is not None:
            moment.checks = check_state
        trial = spec.get("trial")
        sorting = spec.get("mode") == "sorting"
        if trial:
            header.append("검사 구분")
        has_criterion = not sorting and db.execute("select 1 from photos where json_type(result, '$.passCriterion')='object' limit 1").fetchone()
        if has_criterion:
            header += ["자동 합격 기준", "자동 합격 예외 사유"]
        show_checks = review_claims.checking(check_state)

        def beside():
            # Do not leave a borrowed ledger in the caller's thread across a yield.
            return decision_records.beside_inspection(root.parent.parent, moment.ledger) if moment else nullcontext()

        if show_checks:
            header.append("두 사람 확인")
        has_actions = table_exists(db, "decision_actions")
        part_checked = has_actions and {row[0] for row in db.execute(
            "select distinct pid from decision_actions where case when json_valid(body) then json_extract(body,'$.partChecked') end")}
        if part_checked and reader and show_checks and not sorting:
            # The column itself would tell that somebody passed the part.
            with beside():
                part_checked -= review_claims.hidden_checks(db, check_state, root.name, reader, list(part_checked))
        through = decision_records.decided_through_assistant(db)
        stops = None
        if moment:
            # Every verdict of a row is the one of now; why a pass is none any more is named beside it.
            stops = moment.stops
        periods = InspectionPeriods(db, spec, zone)
        if periods.ends:
            header.extend(["구간", "모델 번호", "모델 이름"])
        task = task or (project or {}).get("task") or spec.get("task")
        if task in SPATIAL_COLUMNS:
            header.append(SPATIAL_COLUMNS[task])
        if not sorting:
            header.append(pass_stops.RECORDED_HEADING)
        if show_checks:
            header.append("첫 확인자의 이름과 의견 표시 여부")
        if part_checked:
            header.append("부품 직접 확인")
        if moment:
            header.append(stops.heading)
        has_region = stops is not None and (stops.state.get(inspection_region.KEY) or db.execute(
            "select 1 from photos where json_type(result, '$.inspectionRegion')='object' limit 1").fetchone())
        if has_region:
            now = "확인 불가" if stops.unread else report_cover.region_label(stops.state.get(inspection_region.KEY))
            header.append(f"판정 당시 검사 영역(현재: {now})")
        header.append(f"검토 시각({display_names.zone_label(zone)})")
        writer.writerow(header)
        yield out.getvalue().encode("utf-8-sig")
        if table_exists(db, "evidence"):
            cursor = db.execute(f"""select p.*, {PASS_FACTS}, coalesce(json_extract(e.details, '$.returnedFor'),
                                               iif(json_extract(e.details, '$.disagreedRevision') is not null, '{verdicts.DISPUTED}', null)) as returned,
                                           json_extract(e.details, '$.saidPass') as said_pass
                                    from photos p left join evidence e on e.pid=p.id
                                    where p.result is not null order by p.id""")
        else:
            cursor = db.execute("select *, 0 as blocked, null as issue, null as model_issue, null as returned, null as said_pass, null as source_run, null as pixels from photos where result is not null order by id")
        while batch := cursor.fetchmany(256):
            if show_checks:
                ids = [row["id"] for row in batch if row["decision"]]
                with beside():
                    checks = dict(review_claims.inspection_check_outcomes(db, check_state, root.name, ids))
                given = [pid for pid, outcome in checks.items() if outcome in ("agreed", "disagreed")]
                bases = {pid: review_claims.photo_basis(check_state, root.name, pid, revision) for pid, revision in db.execute(
                    "select pid,max(revision) from decisions where pid in (" + ",".join("?" * len(given)) + ") group by pid", given)} if given else {}
            statements = decision_records.photo_part_checks(db, {
                row["id"]: dict(row) for row in batch if row["id"] in part_checked}) if part_checked else {}
            stopped = {}
            untold = decision_records.ended_unmatched(db, check_state, reader, {
                row["id"]: row["returned"] for row in batch if row["said_pass"]}) if show_checks else ()
            if stops is not None:
                waiting = ({pid for pid, outcome in checks.items() if outcome in review_claims.UNCONFIRMED}
                           if show_checks else ())
                stopped = handout_stops(db, stops, spec, root.name, batch, waiting)
            out.seek(0)
            out.truncate()
            for row in batch:
                item = checked_result(values(row), dict(inputIssue=row["issue"], modelInputIssue=row["model_issue"],
                                                        needsReview=row["blocked"]))
                stored_values.apply_photo(item, recipe_of(row["id"]))
                item["reviewer"] = decision_records.with_assistant(person(item.get("reviewer")), row["id"] in through)
                if blind_sample(item):
                    item.update(prediction="표본 확인" if task == "classification" else None, confidence=None, score=None)
                count = inspection_prediction(item, task) if task in SPATIAL_COLUMNS else None
                blocked = bool(row["blocked"])
                masked = (not sorting and reader and show_checks and row["reviewer"] != reader
                          and review_claims.withheld(checks.get(row["id"]), row["decision"]))
                if masked:   # what the first person said, and that they did; the verdict of now is the same for all
                    item.update(reviewer=None, reviewedAt=None)
                    if item["decision"] == "OK":
                        # The model's own reject stays one in its column, as every other reader finds it.
                        item.update(decision=None, verdict="NG" if item["verdict"] == "NG" else "REVIEW")
                unseen = masked and row["decision"] == "OK"
                neutral = blocked and not sorting and reader and row["returned"] == SOURCE_WAITING
                if sorting:
                    # Keep the raw class in 모델 분류. Every verdict column disambiguates it from a system state.
                    outcome = report_sorting.inspection_outcome(item, blocked, failed(item))
                    current = outcome["final"]
                    item["verdict"] = outcome["automatic"]
                    item["decision"] = (label(item["decision"]) if failed(item)
                                        else report_sorting.category(item["decision"]))
                else:
                    # A pass that waits for its second person is no pass yet (review_claims.unconfirmed_passes).
                    unconfirmed = (show_checks and item.get("decision") == "OK"
                                   and checks.get(row["id"]) in review_claims.UNCONFIRMED)
                    stop = stopped.get(row["id"])
                    before = before_the_source(item.get("verdict"), item.get("reason")) if neutral else None
                    pass_stops.put(item, blocked or unconfirmed or stop, SAID, ended=(
                        blocked and row["said_pass"] and not masked and row["id"] not in untold))
                    current = label("REVIEW" if blocked or unseen else (item.get("decision") or item.get("verdict")))
                    for key in ("verdict", "decision"):
                        if item.get(key) is not None:
                            item[key] = label(item[key])
                    if unconfirmed and not blocked:
                        item["decision"] = review_claims.first_said(checks.get(row["id"]))
                    if neutral:   # as the photo of which nobody decided the earlier one
                        item.pop(pass_stops.RECORDED, None)
                        item.update(verdict=label("REVIEW"), reason=before)
                reason = row["issue"] or ("legacy_model_inputs" if row["model_issue"] else row["returned"] or "changed_evidence")
                hold_reason = (reason_message(reason) if blocked and not neutral else
                               None if sorting else reason_message(
                                   pass_stops.UNMATCHED if checks.get(row["id"]) == "unmatched" else pass_stops.SECOND_PERSON
                                   ) if unconfirmed or unseen and checks.get(row["id"]) == "unmatched" else
                               stop["message"] if stop else None)
                if row["model_issue"] and not blocked and item.get("decision"):
                    item["reason"] = reason_message("legacy_model_reviewed")
                elif item.get("reason"):
                    item["reason"] = reason_message(item["reason"], item.get("fieldAssignment"),
                                                    dict(item, policy=recipe_of(row["id"]).get("policy")))
                item["reviewedAt"] = local_timestamp(item.get("reviewedAt"), zone)
                cells = [item.get(k) for k in columns] + [current, hold_reason]
                if trial:
                    cells.append(display_names.TRIAL_NOTICE)
                if has_criterion:
                    criterion = item.get("passCriterion") or {}
                    cells.extend([PASS_RULE_LABELS.get(criterion.get("rule")), criterion.get("reason")])
                if show_checks:
                    cells.append(None if masked else review_claims.CHECK_LABELS.get(checks.get(row["id"])))
                if periods.ends:
                    cells.extend(periods.photo(row["id"]))
                if task in SPATIAL_COLUMNS:
                    cells.append(count)
                if not sorting:
                    cells.append(label(item[pass_stops.RECORDED]) if item.get(pass_stops.RECORDED) else None)
                if show_checks:
                    cells.append(review_claims.BASIS_LABELS.get(bases.get(row["id"])))
                if part_checked:
                    cells.append((statements.get(row["id"]) or {}).get("note"))
                if stops is not None:
                    cells.append((stopped.get(row["id"]) or {}).get("message"))
                if has_region:
                    cells.append(report_cover.scored_region_label(item.get("inspectionRegion")))
                cells.append(item["reviewedAt"])
                from .report_files import spreadsheet_text
                writer.writerow([spreadsheet_text(v) for v in cells])
            yield out.getvalue().encode("utf-8")
        if stops is not None and not moment.holds():
            raise leaving.Changed


@router.post("/inspections/{jid}/copy", response_model=InspectionCopy, openapi_extra=policy("destructive", Folder))
def copy_inspection(project_id: str, jid: str, request: Request, body: Folder):
    root = context(request, jid)
    key = one_press.number(request, "copy")
    with one_press.admission(key):
        if key:
            fingerprint = one_press.digest(body.model_dump(mode="json"))
            with connection(root) as db:
                saved = db.execute("SELECT json_extract(spec, ?) FROM run", ("$.copies." + key,)).fetchone()[0]
            if saved:
                record = json.loads(saved)
                one_press.check(record["inputDigest"], fingerprint)
                return dict(record["result"], idempotentReplay=True)
            return _copy_once(request, jid, body, root, (key, fingerprint))
        return _copy_once(request, jid, body, root, None)


def _left_out(root):
    with connection(root) as db:
        return len(undecidable(db, root))


def _copy_once(request, jid, body, root, receipt_key):
    if ledger().get(jid).state not in ("completed", "aborted", "interrupted"):
        raise ApiV2Error(409, "run_active", "검사가 끝난 뒤 복사하십시오.")
    facts = status(root)
    if not facts["processed"]:
        raise ApiV2Error(409, "no_results_to_copy", "처리한 사진이 없어 복사할 수 없습니다.")
    if facts["needsReviewCount"] > facts.get("undecidableReviewCount", 0) and facts["needsReviewCount"] > _left_out(root):
        raise ApiV2Error(409, "needs_review", "재검토가 필요한 사진을 확인하십시오.")
    zone = display_names.display_zone(request)
    project = routes._project(request)
    use = dict(project=project["project_dir"], watch=False, copying=True)
    with registry.registered(request, "output", body.folder, use=use, mark=body.folderMark) as output:
        registry.confirmed(output)
        return sorted_copy(root, body.folder, output[1], project_name=project["name"],
                           unprocessed=facts["total"] - facts["processed"], zone=zone, project=project,
                           registration=getattr(output, "registration", None), opened=output,
                           records=copy_records.Output(request, body.folder, output[0], output[1], output.registration),
                           **({"receipt_key": receipt_key} if receipt_key else {}))


class OpenFolder(int):
    """An open folder: its descriptor, and whether ``child_directory`` made the folder."""
    made = False


@contextmanager
def child_directory(parent_fd, name):
    """The folder, made when it is not there. ``made`` of the descriptor: this call made it, and nobody else."""
    try:
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
        made = True
    except FileExistsError:
        made = False
    child = OpenFolder(os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd))
    child.made = made
    try:
        yield child
    finally:
        os.close(child)


def copy_file(source, dest_fd, name):
    """``source``: the bytes, or the file that holds them. Returns what was written (copy_records.Written), as the file on disk says once it is closed."""
    from .lifecycle import DISK_MESSAGE, check_space

    content, at = hashlib.sha256(), time.time()
    with io.BytesIO(source) if isinstance(source, bytes) else source.open("rb") as stream:
        check_space(dest_fd, required=len(source) if isinstance(source, bytes) else os.fstat(stream.fileno()).st_size)
        try:
            handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dest_fd)
            made = os.dup(handle)   # held until the end, so that no other file can get its number
            try:
                with os.fdopen(handle, "wb") as output:
                    while chunk := stream.read(1 << 20):
                        content.update(chunk)
                        output.write(chunk)
            except BaseException:
                if not live_copies.take_away(made, name, dest_fd):   # half a photo, and nobody else's
                    logging.warning("A copy could not be written, and somebody saved a file under its name: %s stays", name)
                raise
            finally:
                os.close(made)
            info = os.stat(name, dir_fd=dest_fd, follow_symlinks=False)
            return copy_records.Written(info.st_size, info.st_mtime_ns, info.st_ino, content.hexdigest(), at)
        except OSError as exc:
            if exc.errno in (errno.ENOSPC, errno.EDQUOT):
                raise ApiV2Error(507, "disk_nearly_full", DISK_MESSAGE) from exc
            raise


def copy_folder_name(parent_fd, base, zone=None):
    """``<project>_<run time>_<run name>_복사 <copy time>``; a second copy in the same second gets ``-2``…"""
    name = f"{base}_복사 {datetime.now(timezone.utc).astimezone(zone).strftime('%Y-%m-%d_%H%M%S')}"
    taken = set(os.listdir(parent_fd))
    candidate, n = name, 1
    while candidate in taken:
        n += 1
        candidate = f"{name}-{n}"
    return candidate


def _copy_label(item, mode, label_limit):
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
    if mode == "sorting" and (item["decision"] or item["verdict"] is None):
        if failed(item) and item["decision"] == "NG":
            label = "불합격 마감"
        elif label.startswith("재검"):
            label = "재검-" + label
        elif label in {"불합격 마감", "합격", "불합격", "OK", "NG", "REVIEW"} or label.startswith("분류 · "):
            label = "분류 · " + label
    if 0 <= label_limit < len(os.fsencode(label)):
        raise ApiV2Error(422, "invalid_class_folder",
                         f"종류 이름이 폴더 이름 제한({label_limit}바이트)을 넘습니다. 결과 파일을 내려받으십시오.")
    return label


_COPY_ROWS = """select p.*, json_extract(e.details, '$.inputIssue') as issue,
            json_extract(e.details, '$.modelInputIssue') as model_issue,
            json_extract(e.details, '$.sourceRun') as source_run, json_extract(e.details, '$.pixels') as pixels
            from photos p left join evidence e on p.id=e.pid where p.result is not null"""


def _copy_label_now(db, row, spec, label_limit, now):
    """``(item, label, reason)`` of one row of ``_COPY_ROWS`` (``copy_verdict.copy_verdict``)."""
    if spec.get("watch"):
        now = replace(now, recipe=photo_recipe(db, spec, row["id"]))   # a watch can have changed its model since
    facts = dict(inputIssue=row["issue"], modelInputIssue=row["model_issue"], sourceRun=row["source_run"],
                 pixels=row["pixels"])
    item = stored_values.apply_photo(checked_result(values(row), facts), now.recipe)
    carried.unreadable_results(db, [item])
    return item, *copy_verdict.copy_verdict(_copy_label(item, spec["mode"], label_limit), item, facts, now)


def _copy_plan(db, plan, label_limit, project=None, run_id=None, ledger=None):
    """Write ``[id, name, folder, reason]`` for every photo and return the moment they were decided at. ``reason``
    says why a pass is copied to the re-check folder, where the summary counts it (None: nothing was changed)."""
    # Read the hold and every effective verdict from one snapshot. Keep only the names
    # needed for copying, spilling large runs locally instead of locking out reviewers.
    db.execute("begin")
    version = db.execute("pragma data_version").fetchone()[0]
    spec = stored_values.run_spec(db)
    waits, = db.execute("select count(*) from evidence where json_extract(details,'$.needsReview')=1").fetchone()
    root = Path(next(row[2] for row in db.execute("pragma database_list") if row[1] == "main")).parent
    left = undecidable(db, root) if waits else {}
    if waits > len(left):
        raise ApiV2Error(409, "needs_review", "재검토가 필요한 사진을 확인하십시오.")
    now = copy_verdict.moment(db, project, run_id, spec, ledger=ledger)
    for row in db.execute(_COPY_ROWS):
        item, label, reason = _copy_label_now(db, row, spec, label_limit, now)
        if left.get(item["id"], label) is None:
            label = None   # nobody can answer it, although its picture is there
        plan.write(json.dumps([item["id"], item["name"], label, reason], ensure_ascii=False) + "\n")
    db.commit()
    plan.seek(0)
    return version, spec, now


def _passes_rest_on(db, project, spec, before, passes, ledger):
    """Inside the locks of the publication: is every photo that the plan copies as a pass still one? It is asked always:
    not everything that stops a pass has a version (``pass_stops.not_started``, a file that cannot be read now). They are
    asked one after the other, so the answer is what all of them rest on (``pass_stops.Stops.rests``), to be asked once more
    for the whole copy when it becomes visible (``live_copies.may_appear``)."""
    now = copy_verdict.moment(db, project, before.run, spec, ledger=ledger, photo_ids=passes)
    if any(_copy_label_now(db, db.execute(_COPY_ROWS + " and p.id=?", (pid,)).fetchone(), spec, -1, now)[2]
           for pid in passes):
        raise live_copies.PassesChanged()
    return now.stops and now.stops.rests()


def _publication_stopped(project, db, root, parent_fd, snapshot):
    """The publication raised. Its files stay in the stored list when the folder is visible all the same."""
    live_copies.abandon(project, root.name, snapshot, parent_fd)


def sorted_copy(root, folder, parent_fd, *, project_name, unprocessed, opened, records=None, zone=None, project=None, registration=None, receipt_key=None):
    """``project``: ask what the project says of each pass (``copy_verdict``), and again at publication (its
    settings are not in this inspection, so the inspection's own version does not tell of their change).
    ``registration``: the one ``parent_fd`` was opened for. ``opened``: that registered folder, whose mark is read once more
    before anything is visible (``live_copies.may_appear``)."""
    from . import drift_gate
    live_copies.line_outputs_allowed(required=True)
    inspection_counts.ensure(root)
    region_held = 0   # copies that the inspection region alone keeps out of the pass folder
    restored_held = 0   # ... and those that wait for a person after a restore
    stage = "." + uuid.uuid4().hex
    copied = {}
    written, folders = [], {}
    missing = 0
    changed = []   # every photo that is not in the copy, and why (``missing``, ``unreadable``: how many of them)
    unreadable = 0
    passes = []
    files = []   # (photo, file name, photo name, folder), stored before the copy becomes visible
    inside = {}  # verdict folder -> the folder itself (``live_copies.identity``)
    late, snapshot = False, None
    try:
        from .image_cache import judged_bytes
        from .lifecycle import check_space

        check_space(parent_fd)
        with (child_directory(parent_fd, stage) as stage_fd, connection(root) as db,
              decision_records.connection(root.parent.parent) if project is not None else nullcontext() as ledger,
              SpooledTemporaryFile(max_size=1 << 20, mode="w+", encoding="utf-8", dir=root) as plan):
            version, spec, planned = _copy_plan(db, plan, os.fpathconf(stage_fd, "PC_NAME_MAX"), project, root.name,
                                                ledger)
            prefix = display_names.TRIAL_PREFIX if spec.get("trial") else ""
            for line in plan:
                pid, name, label, reason = json.loads(line)
                src = root / str(pid)
                if src.is_symlink() or not src.is_file():
                    # A watch may have a review record even when no bytes could be saved.
                    missing += 1
                    changed.append(dict(id=pid, name=name, message=COPY_MISSING))
                    continue
                try:
                    data = judged_bytes(root, pid, db)
                except ApiV2Error as exc:
                    unread = _unreadable(db, pid)
                    unreadable += unread
                    changed.append(dict(id=pid, name=name, message=stored_values.MESSAGE if unread else _why_not_copied(exc)))
                    continue
                if label is None:
                    unreadable += 1
                    changed.append(dict(id=pid, name=name, message=stored_values.MESSAGE))
                    continue
                if label == LABEL["OK"]:
                    passes.append(pid)
                with child_directory(stage_fd, label) as dest:
                    file_name = copy_photo_name(dest, f"{prefix}{pid}-", name)
                    written.append((label, file_name, copy_file(data, dest, file_name)))
                    folders[f"/{label}"] = os.fstat(dest).st_ino
                    inside[label] = live_copies.identity(dest)
                files.append((pid, file_name, name, label))
                copied[label] = copied.get(label, 0) + 1
                region_held += reason in inspection_region.STOPS
                restored_held += reason == restored_passes.HELD
            if not copied and len(changed) > missing:
                raise ApiV2Error(409, "photo_changed", _not_copied(changed), details=dict(notCopied=changed))
            if not copied:
                raise ApiV2Error(409, "copy_originals_missing",
                                 "검사에 저장된 원본 사진이 없어 복사하지 못했습니다. "
                                 + (_not_copied(changed) or "입력 폴더와 검사 기록을 확인하십시오."), details=dict(notCopied=changed))
            # Keep the scope in the published name even when the project or input folder needs shortening.
            scope = display_names.export_scope(unprocessed, missing, sum(row["message"] == COPY_CHANGED for row in changed),
                                               unreadable, sum(row["message"] == COPY_UNPROVEN for row in changed))
            limit = os.fpathconf(parent_fd, "PC_NAME_MAX")
            minimum = 64 + len(os.fsencode(prefix + scope))
            if 0 <= limit < minimum:
                raise ApiV2Error(422, "invalid_copy_folder", f"폴더 이름을 {minimum}바이트 이상 쓸 수 있는 복사 폴더를 고르십시오.")
            base = display_names.run_export_name(project_name, spec, zone, scope=scope,
                                                 byte_limit=limit - 36 if limit > 0 else 219)
            snapshot, output = copy_folder_name(parent_fd, base, zone), live_copies.identity(parent_fd)
            # data_version is meaningful only on the same connection. Prevent any other
            # writer from committing between the final comparison and publication. The project lock keeps its
            # settings as they are compared here until the folder is published, and the lock of the drift watch's store
            # keeps what the watch says (``drift_gate.commit``).
            folders[""] = os.fstat(stage_fd).st_ino
            with (copy_records.Publication(records, parent_fd) as publication,
                  store.project_lock(project) if project is not None else nullcontext(),
                  drift_gate.commit(store.v2_dir(project)) if project is not None else nullcontext() as gate):
                if listed := project is not None and spec["mode"] != "sorting":
                    # What is about to be published is stored first, and compared with what is there if this stops.
                    place = dict(registration=registration, output=output, inside=inside)
                    live_copies.plan(ledger, root.name, folder, files, snapshot=snapshot, stage=stage, **place)
                    ledger.commit()
                try:
                    db.execute("begin immediate")
                    if listed:
                        ledger.execute("begin immediate")   # rule C5: the check below and the rename are one step
                    if version != db.execute("pragma data_version").fetchone()[0]:
                        raise live_copies.PassesChanged()
                    # A pass drawn for the two-person check since the plan was made is no pass now: the pass folder would
                    # hold it.
                    rests = (_passes_rest_on(db, project, spec, planned, passes, ledger)
                             if project is not None and passes else None)
                    if rests is not None and planned.stops.watched:
                        state = store.metadata(project)[0]
                        if gate.shut(lambda held: planned.stops.watch_closed(state, held)):
                            raise live_copies.PassesChanged()
                    if listed:
                        # The inspection says by itself where its files were put, also when the ledger is lost.
                        live_copies.exported(db, snapshot, folder, [(pid, name, label) for pid, name, _, label in files],
                                             **place)
                    if receipt_key:
                        answer = dict(folder=folder, snapshot=snapshot, copied=copied,
                                      regionHeld=region_held, restoredHeld=restored_held, notCopied=changed)
                        saved = json.dumps(dict(inputDigest=receipt_key[1], result=answer))
                        db.execute("UPDATE run SET spec=json_set(spec, ?, json(?))",
                                   ("$.copies." + receipt_key[0], saved))
                    live_copies.show(parent_fd, folder, stage, snapshot,
                                     listed and (lambda: live_copies.settle(project, retry=True, wait=0)), opened, rests,
                                     publication.rename([(f"{snapshot}/{label}/{name}", item)
                                                         for label, name, item in written],
                                                        [(snapshot + path, ino) for path, ino in folders.items()]))
                    # The inspection first: a stop between the two leaves a plan, which is compared with what is there.
                    db.commit()
                    if listed:
                        live_copies.published(ledger, root.name, snapshot)
                        ledger.commit()
                except live_copies.NoAnswer:   # it can still become visible: the plan stays, and is compared later
                    db.rollback()
                    if listed:
                        ledger.rollback()
                    late = True
                    raise
                except BaseException:
                    db.rollback()
                    if listed:
                        ledger.rollback()
                        _publication_stopped(project, db, root, parent_fd, snapshot)
                    raise
            if listed:
                # From here on every file follows its record (``live_copies.take_back``). What became a pass while the
                # files were written was not listed yet when it did.
                live_copies.compare(project, "c.run=? and c.snapshot=?", (root.name, snapshot))
    except BaseException:
        if not late:
            live_copies.not_published(project, root.name, folder, snapshot or stage, stage, parent_fd,
                                      [(label, file, root / str(pid)) for pid, file, _, label in files],
                                      [(pid, name) for pid, _, name, _ in files])
        raise
    if listed:
        live_copies.settle(project)
    return dict(folder=folder, snapshot=snapshot, copied=copied, regionHeld=region_held, restoredHeld=restored_held,
                notCopied=changed)
