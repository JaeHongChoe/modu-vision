"""Accept a training job against a durable SQLite snapshot before opening any photos."""
import contextlib
import contextvars
import json
import logging
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from . import model_manifests, original_transfer, photo_pages, store
from .errors import ApiV2Error
from starlette.requests import Request

from .model_kind import job_model_kind, require_model_kind

INSTANCE = uuid.uuid4().hex


def path(project, ref):
    return store.v2_dir(project) / "training-requests" / (ref + ".sqlite")


def recorded(project, ref):
    # Never recreate an empty receipt on a late read. Pending partitions still need a writable connection.
    with contextlib.closing(sqlite3.connect(path(project, ref).as_uri() + "?mode=rw", uri=True)) as db:
        state, _ = photo_pages.metadata(db)
        photo_pages.finish_partitions(db, project, state)
        from .missed_evidence import overlay
        state = dict(state, photos=photo_pages.records(db,"photos"), jobs=photo_pages.records(db,"jobs"))
        return overlay(project, state, db)


def update(project, jid, **fields):
    with store.edit_job(project,jid) as entry:
        entry.update(fields)
        return entry


def status(project, jid, entry):
    if entry["preparing"] != INSTANCE and entry["last_state"] not in ("failed","stopped"):
        entry = update(project,jid,last_state="failed",stage="failed",error="준비 중 서버가 다시 시작되었습니다.")
        path(project,entry["inputReference"]).unlink(missing_ok=True)
    return dict(id=jid, projectId=project["id"], kind="training", modelKind=job_model_kind(entry),
                **({"modelId":jid} if entry.get("ocrTune") else {}),
                state=entry["last_state"], stage=entry.get("stage","preparing"), error=entry.get("error"),
                code=entry.get("code"), photoIds=entry.get("photoIds"), failedPhotos=entry.get("failedPhotos"),
                progress=entry.get("progress"), inputReference=entry["inputReference"],
                **({"cancel":entry["cancel"]} if "cancel" in entry else {}))


def check(project, jid, stage, progress=None):
    with store.project_lock(project):
        if store.job_entry(project,jid)["last_state"] == "stopping":
            raise InterruptedError
        update(project,jid,stage=stage,progress=progress)


def forward_cancel(project, jid, ledger):
    entry = store.job_entry(project, jid)
    if entry["last_state"] == "stopping":
        ledger.request_cancel(jid, entry.get("cancelActor", "local"), "stop requested")


def stop_request():
    return dict(last_state="stopping", cancelOwner=INSTANCE,
                cancel=dict(requested=True, exitConfirmed=False, reservationReleased=False))


def stopped_after_cleanup(project, jid):
    from backend.api.routes_training import job_ledger, training_job_manager
    from backend.engine.job_store import UnknownJob

    with store.edit_job(project, jid) as entry:
        if entry.get("stage") == "starting":
            try:
                job_ledger().record(jid)
            except UnknownJob:
                pass
            else:
                # A native attempt owns the exit and reservation evidence after handoff.
                job_ledger().request_cancel(jid, entry.get("cancelActor", "local"), "stop requested")
                entry.pop("preparing", None)
                return
        leases = training_job_manager._leases
        leases.release(jid, terminal=True)
        released = not any(row["job_id"] == jid for row in leases.list())
        state = "stopped" if released else "stopping"
        entry.update(last_state=state, stage=state, finished_ns=time.time_ns(),
                     cancel=dict(requested=True, exitConfirmed=True, reservationReleased=released))


def cancel(request, project, jid):
    from backend.api.routes_training import job_ledger
    from backend.engine.job_store import UnknownJob

    actor = getattr(getattr(request.state, "project_context", None), "actor_id", "local")
    entry = update(project, jid, cancelActor=actor, **stop_request())
    if entry.get("stage") == "starting":
        try:
            forward_cancel(project, jid, job_ledger())
        except UnknownJob:
            # Reservation will forward the same durable intent before launching an attempt.
            pass
    return status(project, jid, entry)


def worker(project, jid, ref, prepare):
    bad = []
    try:
        transfer = original_transfer.start(project)
        if transfer:
            while transfer.is_alive():
                check(project,jid,"transferring",original_transfer.progress(project))
                transfer.join(1)
        state = recorded(project,ref)
        verified = {}
        job = store.job_entry(project,jid)
        parent = state["jobs"].get(job.get("searchId"),{})
        photos = (model_manifests.read(project,parent["manifestDigest"])["state"]["photos"]
                  if parent.get("manifestDigest") else state["photos"])
        total = len(photos)
        for index, (pid,p) in enumerate(photos.items()):
            if index % 128 == 0:
                check(project,jid,"verifying",dict(checked=index,total=total))
            digest = p.get("sha256") or ""
            if digest not in verified:
                try:
                    original = model_manifests.object_path(project,digest)
                    retired = store.v2_dir(project) / ".retired-originals" / digest
                    if not original.is_file() and retired.is_file():
                        model_manifests.preserve(project,p,source=retired)
                        retired.unlink(missing_ok=True)
                    verified[digest] = not original.is_symlink() and store.sha256_file(original) == digest
                except (ApiV2Error,OSError):
                    verified[digest] = False
            if not verified[digest]:
                bad.append(pid)
        if bad:
            raise ApiV2Error(409,"photo_integrity","보존 원본이 없거나 해시가 다릅니다.",details=bad)
        check(project,jid,"preparing")
        prepare(jid,state)
    except InterruptedError:
        return True
    except Exception as exc:
        if store.job_entry(project, jid).get("last_state") == "stopping":
            return True
        logging.getLogger(__name__).exception("Could not prepare training %s", jid)
        update(project,jid,last_state="failed",stage="failed",finished_ns=time.time_ns(),
               error=exc.message if isinstance(exc,ApiV2Error) else "학습 준비에 실패했습니다.",
               code=getattr(exc,"code","training_failed"),
               photoIds=exc.details if isinstance(exc,ApiV2Error) and exc.code=="photo_integrity" else None,
               failedPhotos=[dict(id=pid, name=photos[pid]["file"]) for pid in bad] if bad else None)


def submit(request, project, speed, advanced):
    from . import lifecycle, routes
    if project["task"] == "text_reading":
        from .ocr_learning import fine_tune, options
        parent,tune = options(project,advanced)
        return fine_tune(project["id"],parent,request,tune)
    lifecycle.check_space(project["project_dir"])
    with store.project_lock(project), photo_pages.connection(project) as db:
        key = request.headers.get("Idempotency-Key")
        actor = getattr(request.state,"team_actor",{}).get("username","process-token")
        plan = json.dumps([speed,advanced.model_dump(mode="json") if advanced else None],sort_keys=True)
        if key is not None:
            if not routes.IDEMPOTENCY_KEY.fullmatch(key):
                raise ApiV2Error(422,"invalid_key","학습 요청 키 형식을 확인하십시오.")
            db.execute("""CREATE TABLE IF NOT EXISTS training_keys(
                actor TEXT,key TEXT,plan TEXT,jid TEXT,PRIMARY KEY(actor,key))""")
            prior = db.execute("SELECT plan,jid FROM training_keys WHERE actor=? AND key=?", (actor,key)).fetchone()
            if prior:
                if prior[0] != plan:
                    raise ApiV2Error(409,"idempotency_conflict","같은 요청 키에 다른 학습 설정이 있습니다.")
                entry = store.job_entry(project,prior[1])
                return routes._job_view(request,project,prior[1],entry)
        routes._finalize_imports(request,project)
        routes._refuse_while_busy(request, project, "새로 학습")
        if advanced and advanced.warmStart:
            require_model_kind(project,advanced.warmStart,kind="inspection")
            contract_path = Path(project["models_dir"]) / advanced.warmStart / "model_meta.json"
            if contract_path.is_file():
                contract = json.loads(contract_path.read_text(encoding="utf-8")).get("trainingContract",{})
                if advanced.inputSize and contract.get("inputSize") and advanced.inputSize != contract["inputSize"]:
                    raise ApiV2Error(422,"invalid_options","이전 모델의 입력 크기를 유지하십시오.")
        from .legacy_inputs import require_catalogue
        require_catalogue(db)
        meta, counts = photo_pages.metadata(db)
        if advanced and advanced.synthesis:
            from .training_options import require_synthesis_catalogue
            require_synthesis_catalogue(db, advanced)
        if advanced and advanced.classWeights is not None:
            from .training_options import require_class_weights
            require_class_weights(project["task"], counts, advanced)
        from .training_options import require_weights
        require_weights(project["task"], advanced)
        if project["task"] == "segmentation":
            from . import segmentation
            segmentation.require_training_classes(segmentation.active_classes(counts["photosPerClass"]), advanced)
        if project["task"] == "classification":
            labels = counts["labels"]
            store.distinct_labels(labels)
            if len(labels) < 2 and not (advanced and advanced.synthesis and len(labels)==1):
                raise ApiV2Error(422,"not_enough_labels","이름표가 두 개 이상 있어야 학습할 수 있습니다.")
            if any(n < 2 for n in labels.values()):
                raise ApiV2Error(422,"not_enough_photos","이름표마다 사진이 두 장 이상 있어야 합니다.")
        elif counts.get("ready") is False and not meta.get("partitionsPending") and not (advanced and advanced.synthesis):
            raise ApiV2Error(422,counts["code"],counts["reason"])
        from .task_availability import require_engine
        require_engine(project)
        scope = dict(request.scope,state=dict(request.scope.get("state",{})))
        scope["headers"] = [(k,v) for k,v in scope["headers"] if k.lower() != b"idempotency-key"]
        worker_request = Request(scope)
        def prepare(jid,state):
            routes._start_training(worker_request,project,speed,advanced,child_id=jid,recorded_state=state)
        jid = "job_"+uuid.uuid4().hex
        def receipt(db):
            if project["task"] == "anomaly":
                db.execute("UPDATE meta SET body=json_remove(body,'$.autoOkOverride') WHERE id=1")
            if key is not None:
                db.execute("INSERT INTO training_keys VALUES(?,?,?,?)", (actor,key,plan,jid))
        return dispatch(request,project,db,jid,prepare,receipt=receipt,speed=speed,
                        advancedRequested=advanced is not None,
                        **({"requestedSettings": advanced.model_dump(exclude_none=True)} if advanced else {}))


def dispatch(request,project,db,jid,prepare,wrap=None,receipt=None,**fields):
    """Caller holds the project lock through receipt commit and thread hand-off."""
    from .legacy_inputs import require_catalogue
    require_catalogue(db)
    ref = uuid.uuid4().hex
    target = path(project,ref)
    target.parent.mkdir(exist_ok=True)
    try:
        with contextlib.closing(sqlite3.connect(target)) as frozen:
            db.backup(frozen)
            # The catalog and its referenced files are still under the project lock.
            # Seal legacy rows before the worker can observe later edits.
            for pid, raw in frozen.execute("""select id,body from photos
                    where coalesce(json_extract(body,'$.sha256'),'')=''""").fetchall():
                photo = model_manifests.seal_legacy_photo(project, json.loads(raw))
                frozen.execute("update photos set body=? where id=?", (json.dumps(photo), pid))
            frozen.commit()
        state = {"jobs":{}}
        store.add_job(state,jid,"training",**fields,preparing=INSTANCE,last_state="queued",
                      stage="preparing",inputReference=ref,
                      created_by=getattr(request.state,"team_actor",{}).get("username","process-token"))
        photo_pages.insert_jobs(db,state["jobs"])
        if receipt:
            receipt(db)
        db.commit()
        entry = state["jobs"][jid]
        task = wrap(worker) if wrap else worker
        def run():
            cancelled = False
            try:
                cancelled = task(project, jid, ref, prepare)
            finally:
                # Project readers compare the current photos with this snapshot while the job is stopping.
                # Wait for the member slot to be returned, then retire the snapshot and publish the state
                # under the same lock used by the readers.
                with store.project_lock(project):
                    if cancelled:
                        stopped_after_cleanup(project, jid)
                    target.unlink(missing_ok=True)
        threading.Thread(target=contextvars.copy_context().run, args=(run,), daemon=True).start()
    except BaseException:
        target.unlink(missing_ok=True)
        if receipt and db.execute("SELECT 1 FROM sqlite_master WHERE name='training_keys'").fetchone():
            db.execute("DELETE FROM training_keys WHERE jid=?", (jid,))
        db.execute("DELETE FROM jobs WHERE id=?", (jid,))
        db.commit()
        raise
    return status(project,jid,entry)
