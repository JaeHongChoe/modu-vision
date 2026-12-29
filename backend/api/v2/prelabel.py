"""Versioned detector proposals and human review, stored in the project catalogue."""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import io
import json
import logging
import sqlite3
import time
from pathlib import Path
from threading import Thread
from typing import Literal
import uuid

from fastapi import APIRouter, Request
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.assistant.catalogue import policy
from backend.engine import training_files
from backend.engine.getitune_detection import Detector
from . import detection, model_manifests, model_version as reviewed_version, photo_pages, prelabel_metrics as metrics, splits, store
from .errors import ApiV2Error, not_found
from .response_models import Extensible, JobResponse, PhotoResponse, PhotoBox, json_response

router = APIRouter(prefix="/projects/{project_id}")
LOG = logging.getLogger(__name__)
Budget = Literal[1, 3, 5, 10]
Certainty = Literal["certain", "ambiguous"]
COORDS = ("cls", "x", "y", "w", "h")


class PrelabelStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modelId: str = Field(min_length=1, max_length=128)
    budget: Budget | None = None
    photoIds: list[str] | None = Field(default=None, min_length=1, max_length=5000)

    @model_validator(mode="after")
    def check_selection(self):
        if self.photoIds is not None and (self.budget is None or len(set(self.photoIds)) != len(self.photoIds)):
            raise ValueError("예산과 서로 다른 사진을 선택하십시오.")
        return self


class PrelabelReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["shown", "certainty", "accept", "edit_accept", "reject", "add", "confirm"]
    operationId: str = Field(min_length=1, max_length=128)
    photoVersion: str = Field(min_length=64, max_length=64)
    revision: int = Field(ge=0)
    proposalId: str | None = Field(default=None, max_length=128)
    certainty: Certainty | None = None
    box: detection.Box | None = None
    activeMs: int = Field(default=0, ge=0, le=86400000)

    @model_validator(mode="after")
    def check_action(self):
        if ((self.proposalId is not None) != (self.action in ("certainty", "accept", "edit_accept", "reject"))
                or (self.box is not None) != (self.action in ("edit_accept", "add"))
                or (self.certainty is not None) != (self.action == "certainty")):
            raise ValueError("검수 동작에 필요한 박스와 상태를 확인하십시오.")
        return self


class PrelabelBudgetResult(Extensible):
    budget: Budget
    threshold: float | None
    falsePerPhoto: float
    pointingRecall: float
    iou50Recall: float | None = None
    medianProposals: float
    p90Proposals: float
    truncatedPhotos: int


class PrelabelCalibrationResponse(Extensible):
    modelId: str
    status: Literal["not_calibrated", "insufficient_validation", "ready"]
    budgets: list[PrelabelBudgetResult]
    validationPhotos: int | None = None
    defectivePhotos: int | None = None
    minimumPhotos: int | None = None
    minimumDefectivePhotos: int | None = None
    photosNeeded: int | None = None
    """Reviewed photos the project needs in all for ``minimumPhotos`` validation photos at the shares in use."""
    calibratedAt: str | None = None
    excludedTrainDuplicates: int | None = None


class PrelabelJobResponse(JobResponse):
    kind: Literal["prelabel"]
    modelId: str
    budget: Budget | None
    photoIds: list[str]
    calibration: PrelabelCalibrationResponse | None
    completedPhotos: int
    totalPhotos: int
    cancellation: dict[str, bool]


class Proposal(PhotoBox):
    score: float
    certainty: Certainty
    status: Literal["pending", "accepted", "edited", "rejected"]
    decidedAt: str | None = None
    decidedBy: str | None = None
    labelId: str | None = None


class PrelabelHistoryItem(BaseModel):
    jobId: str
    modelId: str
    createdAt: str
    confirmedAt: str | None


class PrelabelBatch(PrelabelHistoryItem):
    photoId: str
    photoVersion: str
    modelVersion: str
    calibrationId: str
    confirmedBy: str | None
    budget: Budget
    threshold: float | None
    certainThreshold: float | None
    proposals: list[Proposal]
    warnings: list[dict]
    counters: dict[str, int]
    truncated: bool


class PhotoPrelabelResponse(BaseModel):
    photo: PhotoResponse
    warnings: list[dict]
    batch: PrelabelBatch | None = None
    history: list[PrelabelHistoryItem] | None = None
    events: list[dict] | None = None


@contextmanager
def connection(project):
    with photo_pages.connection(project) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS prelabel_calibrations(
                   model TEXT PRIMARY KEY, body TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS prelabel_batches(
                   job TEXT, photo TEXT, body TEXT NOT NULL, PRIMARY KEY(job,photo))""")
        db.execute("CREATE INDEX IF NOT EXISTS prelabel_photo ON prelabel_batches(photo,job)")
        db.execute("""CREATE TABLE IF NOT EXISTS prelabel_events(
                   job TEXT, photo TEXT, operation TEXT, actor TEXT, body TEXT NOT NULL,
                   PRIMARY KEY(job,photo,operation))""")
        yield db


def now():
    return datetime.now(timezone.utc).isoformat()


def project_for(request):
    from . import routes
    project = routes._project(request)
    if project["task"] != "detection":
        raise ApiV2Error(422, "detection_required", "불량 위치 찾기 프로젝트에서 사전 박스를 사용하십시오.")
    return project


def load_detector(project, mid):
    try:
        return Detector(project, mid)
    except (OSError, ValueError):
        raise ApiV2Error(422, "unsupported_detector", "사전 박스를 만들 수 있는 YOLOX 모델을 선택하십시오.") from None


def model_version(detector):
    detector_hash = store.sha256_file(detector.root / "detector.onnx")
    if detector.meta.get("tileSize") and "tileOverlap" in detector.meta:
        geometry = [detector.meta["tileSize"], detector.meta["tileOverlap"], detector.meta["nms_iou"]]
        return hashlib.sha256((detector_hash + json.dumps(geometry)).encode()).hexdigest()
    if detector.meta.get("family") == "oriented" and (detector.meta.get("engine") != "rfdetr_obb" or detector.meta.get("directionHead")):
        angle_hash = store.sha256_file(detector.root/"orientation.onnx")
        return hashlib.sha256((detector_hash+angle_hash).encode()).hexdigest()
    return detector_hash


def read_calibration(db, mid):
    row = db.execute("SELECT body FROM prelabel_calibrations WHERE model=?", (mid,)).fetchone()
    return json.loads(row[0]) if row else dict(modelId=mid, status="not_calibrated", budgets=[])


@router.get("/models/{model_id}/prelabel-calibration", responses=json_response(PrelabelCalibrationResponse),
            openapi_extra=policy("read"))
def get_prelabel_calibration(project_id: str, model_id: str, request: Request):
    from . import routes
    project = project_for(request)
    routes._model(request, project, model_id)
    detector = load_detector(project, model_id)
    version = model_version(detector)
    with connection(project) as db:
        saved = read_calibration(db, model_id)
    if saved.get("modelVersion") != version:
        return dict(modelId=model_id, status="not_calibrated", budgets=[])
    if saved["status"] == "insufficient_validation":
        # The shares and the number of photos may have changed since the check.
        saved = dict(saved, photosNeeded=splits.photos_for(
            project["task"], store.read_state(project), "val", metrics.MIN_PHOTOS))
    return saved


def job_view(jid, entry):
    state = entry["last_state"]
    return dict(id=jid, kind="prelabel", state=state, stage=entry["stage"],
                modelId=entry["modelId"], budget=entry["budget"], photoIds=list(entry["targets"]),
                calibration=entry.get("calibration"), completedPhotos=entry["completedPhotos"],
                totalPhotos=entry["totalPhotos"], createdBy=entry["created_by"],
                createdAt=entry["createdAt"], finishedAt=entry.get("finishedAt"),
                error=entry.get("error"),
                cancellation=dict(requested=entry.get("cancelRequested", False),
                                  exitConfirmed=state == "stopped", reservationReleased=state == "stopped"))


def save_job(db, jid, entry):
    db.execute("UPDATE jobs SET active=?,body=? WHERE id=?",
               (entry["last_state"] not in ("done", "failed", "stopped"), json.dumps(entry), jid))


def cancel(project, jid, entry):
    if entry["last_state"] in ("done", "failed"):
        raise ApiV2Error(409, "job_finished", "이미 끝난 작업은 중지할 수 없습니다.")
    if entry["last_state"] != "stopped":
        entry.update(last_state="stopping", stage="stopping", cancelRequested=True)
        with connection(project) as db:
            save_job(db, jid, entry)
    return job_view(jid, entry)


# The photos that an approved job was counted for (``target_digest``). Set by the in-process caller only.
reviewed_targets = ContextVar("reviewed_prelabel_targets", default=None)
TARGETS_CHANGED = "사전 박스를 만들 사진이 바뀌어 작업을 시작하지 않았습니다. 대상 사진을 다시 확인하십시오."


def target_photos(project, state, photo_ids=None):
    """The photos that a job generates boxes for, with the digest of each: the ones asked for, or every photo that
    is unreviewed and has no box."""
    from . import routes
    from .legacy_inputs import require_readable
    selected = {}
    for pid in photo_ids if photo_ids is not None else [
        pid for pid in routes._ordered(state)
        if not state["photos"][pid]["reviewed"] and not state["photos"][pid]["boxes"]
    ]:
        photo = routes._photo(project, state, pid)
        require_readable(photo)
        selected[pid] = photo["sha256"]
    return selected


@contextmanager
def guard_targets(reviewed):
    """``reviewed``: the number and digest of the photos on the card, or None for a job that makes no boxes."""
    token = reviewed_targets.set(reviewed and reviewed[1])
    try:
        yield
    finally:
        reviewed_targets.reset(token)


def target_digest(selected):
    return hashlib.sha256(json.dumps(sorted(selected.items())).encode()).hexdigest()


@router.post("/prelabel-jobs", status_code=202, responses=json_response(PrelabelJobResponse, 202),
             openapi_extra=policy("compute"))
def start_prelabel(project_id: str, request: Request, body: PrelabelStart):
    project = project_for(request)
    from . import one_press
    return one_press.project_job(
        request, project, "prelabel", body.model_dump(mode="json"),
        lambda fields: _start_boxes(request, project, body, fields),
        lambda jid, entry: job_view(jid, entry))


def _start_boxes(request, project, body, fields):
    from . import routes
    from .inspection import actor
    jid = "prelabel_" + uuid.uuid4().hex
    from backend.member_allowances import thread_slot
    with thread_slot() as wrap:
        with store.project_lock(project), connection(project) as db:
            routes._model(request, project, body.modelId)
            detector = load_detector(project, body.modelId)
            version = model_version(detector)
            # After the file has been read: the detector in memory is the one the card was about, or nothing runs.
            reviewed_version.require(project, body.modelId)
            routes._refuse_while_busy(request, project, "사전 박스를 만들")
            selected = {}
            calibration = read_calibration(db, body.modelId)
            if body.budget is not None:
                if calibration["status"] != "ready" or calibration.get("modelVersion") != version:
                    code = calibration["status"] if calibration.get("modelVersion") == version else "calibration_required"
                    raise ApiV2Error(409, code, "이 모델의 검증 사진으로 사전 박스 기준을 먼저 계산하십시오.")
                selected = target_photos(project, store.preview_state(project), body.photoIds)
                if (reviewed := reviewed_targets.get()) is not None and reviewed != target_digest(selected):
                    raise ApiV2Error(412, "revision_changed", TARGETS_CHANGED)
                if not selected:
                    raise ApiV2Error(422, "no_prelabel_photos", "미확인이고 박스가 없는 사진이 없습니다. 새 사진을 추가한 뒤 다시 시도하십시오.")
            pending = {"jobs": {}}
            store.add_job(pending, jid, "prelabel", modelId=body.modelId, budget=body.budget,
                          modelVersion=version, targets=selected, last_state="queued", stage="queued",
                          completedPhotos=0, totalPhotos=len(selected), createdAt=now(), created_by=actor(request), **fields)
            entry = pending["jobs"][jid]
            if body.budget is not None:
                entry["calibration"] = calibration
            photo_pages.insert_jobs(db, pending["jobs"])
        thread = Thread(target=wrap(run), args=(project, jid, detector), name=f"Prelabel-{jid}", daemon=True)
        try:
            thread.start()
        except RuntimeError:
            with store.project_lock(project), connection(project) as db:
                finish(db, jid, entry, "failed", "사전 박스 작업을 시작할 수 없습니다.")
            raise ApiV2Error(503, "prelabel_unavailable", entry["error"]) from None
        return job_view(jid, entry)


def finish(db, jid, entry, state, error=None):
    entry.update(last_state=state, stage=state, finishedAt=now(), error=error)
    if state != "done":
        db.execute("DELETE FROM prelabel_batches WHERE job=?", (jid,))
    save_job(db, jid, entry)


class Interrupted(Exception):
    pass


def progress(project, jid, stage, completed=0, total=None, batch=None):
    with store.project_lock(project), connection(project) as db:
        entry = store.job_entry(project, jid)
        if entry["last_state"] in ("stopped", "failed") or entry.get("cancelRequested"):
            raise Interrupted
        entry.update(last_state="running", stage=stage, completedPhotos=completed)
        if total is not None:
            entry["totalPhotos"] = total
        if batch:
            pid, row = batch
            db.execute("INSERT INTO prelabel_batches VALUES(?,?,?)", (jid, pid, json.dumps(row)))
        save_job(db, jid, entry)


def calibration_rows(project, detector):
    root = (Path(project["project_dir"]) / "v2").resolve()
    manifest = (detector.root / "getitune-input.json").read_bytes()
    training = set()
    validation = []
    recipe = training_files.recipe(project["project_dir"], json.loads(manifest), ("train", "val"))
    snapshot_digests = recipe.get("snapshotDigests", {})
    model_manifests.prove(project, detector.root.name, [(row[0], row[3], row[4]) for row in recipe["rows"]],
                          snapshot_digests)
    for name, truth, split, pid, _ in recipe["rows"]:
        path = Path(name).resolve()
        if not path.is_relative_to(root):
            raise ValueError("검증 사진 경로를 확인하십시오.")
        # The digest of the photo, also where the file is its masked copy.
        digest = snapshot_digests.get(name) or store.sha256_file(path)
        if split == "train":
            training.add(digest)
        else:
            if "orientedLabels" in recipe:
                truth = recipe["orientedLabels"][name]
            validation.append((path, truth, pid, digest))
    held_out = [row for row in validation if row[3] not in training]
    return held_out, len(validation) - len(held_out), hashlib.sha256(manifest).hexdigest()


def calibrate_model(project, jid, entry, detector):
    validation, excluded, digest = calibration_rows(project, detector)
    progress(project, jid, "calibrating", total=len(validation))
    results = [(truth, [], None) for _, truth, _, _ in validation]
    if len(results) >= metrics.MIN_PHOTOS and sum(bool(truth) for truth, _, _ in results) >= metrics.MIN_DEFECT_PHOTOS:
        results = infer_validation(project, jid, detector, validation)
    else:
        progress(project, jid, "calibrating", completed=len(validation))
    dataset = [(pid, image_hash) for _, _, pid, image_hash in validation]
    oriented = detector.meta.get("family") == "oriented"
    if oriented and len(results)>=metrics.MIN_PHOTOS and sum(bool(truth) for truth,_,_ in results)>=metrics.MIN_DEFECT_PHOTOS:
        import numpy as np
        from backend.engine.oriented_metrics import summarize
        report = summarize([(truth, boxes) for truth,boxes,_ in results],detector.meta["classes"])
        report.update(status="ready",validationPhotos=len(results),defectivePhotos=sum(bool(t) for t,_,_ in results))
        for budget in report["budgets"]:
            threshold = budget["threshold"]
            counts = [sum(threshold is not None and b["confidence"]>=threshold for b in boxes) for _,boxes,_ in results]
            budget.update(medianProposals=float(np.median(counts)),p90Proposals=float(np.percentile(counts,90)),
                          truncatedPhotos=sum(threshold is not None and cap is not None and cap>=threshold for _,_,cap in results))
    else:
        report = metrics.calibrate(results)
    return dict(report, modelId=entry["modelId"], modelVersion=entry["modelVersion"],
                calibrationId=jid, calibratedAt=now(), split="val", validationManifestHash=digest,
                validationPhotosHash=hashlib.sha256(json.dumps(dataset).encode()).hexdigest(),
                excludedTrainDuplicates=excluded, policyVersion="rotated-pointing-v1" if oriented else "false-box-budget-v1")


def infer_validation(project, jid, detector, validation):
    results = []
    for index, (path, truth, _, _) in enumerate(validation):
        with Image.open(path) as image:
            candidates = detector.predict(image)
        results.append((truth, candidates, detector.overflow_score))
        progress(project, jid, "calibrating", index + 1)
    return results


def selected_policy(calibration, budget):
    return next(row for row in calibration["budgets"] if row["budget"] == budget)


def is_held_out(membership, pid, photo):
    return (pid not in membership and all(
        sha != photo["sha256"] and (not photo.get("groupKey") or group != photo["groupKey"])
        for sha, group in membership.values()))


def consensus_models(project, entry, state):
    result = []
    with connection(project) as db:
        for mid, row in state["jobs"].items():
            if row["kind"] != "training" or row.get("last_state") != "done" or "trainMembership" not in row:
                continue
            try:
                detector = load_detector(project, mid)
                version = model_version(detector)
            except (ApiV2Error, OSError):
                continue
            saved = entry["calibration"] if mid == entry["modelId"] else read_calibration(db, mid)
            threshold = detector.meta["confidence"]
            if saved.get("modelVersion") == version and saved["status"] == "ready":
                threshold = selected_policy(saved, 1)["threshold"]
            result.append((mid, row["trainMembership"], detector, version, threshold))
    return result


def missing_warnings(pid, photo, image, models, primary, candidates, threshold):
    eligible = [m for m in models if is_held_out(m[1], pid, photo) and m[4] is not None]
    if len({m[3] for m in eligible}) < 2:
        return []
    results = []
    warnings = []
    for mid, _, detector, version, floor in eligible:
        reuse = mid == primary and threshold is not None and threshold <= floor
        boxes = ([b for b in candidates if b["confidence"] >= floor]
                 if reuse else detector.predict(image, minimum_score=floor))
        boxes = [b for b in boxes if not any(
            metrics.overlap(metrics.xyxy(b), metrics.xyxy(label))[1] for label in photo["boxes"])]
        for box in boxes:
            area = metrics.xyxy(box)
            for other, other_version, other_floor, other_box in results:
                agreement, _ = metrics.overlap(area, metrics.xyxy(other_box))
                if mid != other and version != other_version and agreement >= .5:
                    warnings.append(dict(code="possible_missing_label", box=box, otherBox=other_box,
                                         iou=agreement, minimumIou=.5,
                                         models=[dict(id=other, version=other_version, threshold=other_floor),
                                                 dict(id=mid, version=version, threshold=floor)]))
                    break
        results.extend((mid, version, floor, b) for b in boxes)
    return warnings


def propose(project, jid, entry, detector):
    state = store.read_state(project)
    calibration = entry["calibration"]
    chosen = selected_policy(calibration, entry["budget"])
    threshold = chosen["threshold"]
    certain = selected_policy(calibration, 1)["threshold"]
    models = consensus_models(project, entry, state)
    for index, (pid, digest) in enumerate(entry["targets"].items()):
        photo = state["photos"][pid]
        data = store.photo_path(project, photo).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("사진 원본이 바뀌었습니다.")
        with Image.open(io.BytesIO(data)) as raw:
            image = ImageOps.exif_transpose(raw)
            boxes = [] if threshold is None else detector.predict(image, minimum_score=threshold)
            truncated = threshold is not None and detector.overflow_score is not None
            warnings = missing_warnings(pid, photo, image, models, entry["modelId"], boxes, threshold)
        proposals = [
            dict(id=f"{jid}-{n}", **{key: box[key] for key in (*COORDS,"rotated") if key in box}, score=box["confidence"],
                 certainty="certain" if certain is not None and box["confidence"] >= certain else "ambiguous",
                 status="pending")
            for n, box in enumerate(boxes)
        ]
        batch = dict(jobId=jid, photoId=pid, photoVersion=digest, modelId=entry["modelId"],
                     modelVersion=entry["modelVersion"], calibrationId=calibration["calibrationId"],
                     budget=entry["budget"], threshold=threshold, certainThreshold=certain,
                     createdAt=now(), confirmedAt=None, confirmedBy=None, proposals=proposals,
                     warnings=warnings, truncated=truncated,
                     counters=dict(shown=0, accepted=0, edited=0, rejected=0, added=0, activeMs=0))
        progress(project, jid, "proposing", index + 1, batch=(pid, batch))


def run(project, jid, detector):
    calibration = None
    try:
        entry = store.job_entry(project, jid)
        progress(project, jid, "calibrating" if entry["budget"] is None else "proposing")
        if entry["budget"] is None:
            calibration = calibrate_model(project, jid, entry, detector)
        else:
            propose(project, jid, entry, detector)
    except Interrupted:
        pass
    except Exception as exc:
        LOG.exception("Prelabel job %s failed", jid)
        reason = (str(exc) if isinstance(exc, training_files.MissingPicture) else
                  "검증 또는 사진 처리에 실패했습니다. 모델과 사진을 확인하십시오.")
        with store.project_lock(project), connection(project) as db:
            entry = store.job_entry(project, jid)
            if entry["last_state"] in ("failed", "stopped"):
                return
            if not entry.get("cancelRequested"):
                finish(db, jid, entry, "failed", reason)
                return
    with store.project_lock(project), connection(project) as db:
        entry = store.job_entry(project, jid)
        if entry["last_state"] in ("failed", "stopped"):
            return
        if entry.get("cancelRequested"):
            finish(db, jid, entry, "stopped")
            return
        if calibration is not None:
            db.execute("INSERT OR REPLACE INTO prelabel_calibrations VALUES(?,?)",
                       (entry["modelId"], json.dumps(calibration)))
            entry["calibration"] = calibration
        finish(db, jid, entry, "done")


def recover(app):
    root = getattr(app.state, "project_dir", None)
    if not root:
        return
    for directory in Path(root).glob("*"):
        if directory.is_symlink() or not (directory / "v2" / "catalog.sqlite").is_file():
            continue
        try:
            recover_project(dict(project_dir=str(directory)))
        except Exception:   # whatever one project holds, the others start
            LOG.exception("Could not recover prelabel jobs for %s", directory)


def recover_project(project):
    with store.project_lock(project), photo_pages.connection(project) as db:
        jobs = photo_pages.records(db, "jobs", "WHERE active=1 AND json_extract(body,'$.kind')='prelabel'")
    if jobs:
        with store.project_lock(project), connection(project) as db:
            for jid, entry in jobs.items():
                stopped = entry.get("cancelRequested")
                finish(db, jid, entry, "stopped" if stopped else "failed",
                       None if stopped else "서버 재시작으로 사전 박스 작업을 중단했습니다.")


def photo_warnings(db, pid, photo, missing=()):
    warnings = detection.large_box_warnings(photo, photo["boxes"])
    if detection.duplicate_split_warning(db, pid, photo):
        warnings.append(dict(code="duplicate_across_splits"))
    warnings.extend(w for w in missing if not any(
        metrics.overlap(metrics.xyxy(w["box"]), metrics.xyxy(box))[1] for box in photo["boxes"]))
    return warnings


def batches_for(db, pid):
    return [json.loads(body) for (body,) in db.execute(
        """SELECT b.body FROM prelabel_batches b JOIN jobs j ON j.id=b.job
           WHERE b.photo=? AND json_extract(j.body,'$.last_state')='done'
           ORDER BY json_extract(j.body,'$.created_at') DESC, b.job DESC""", (pid,))]


def require_separate_confirmation(project, state, pid):
    """A normal box autosave is not a review event, including for a zero-proposal photo."""
    if not any(j["kind"] == "prelabel" for j in state.get("jobs", {}).values()):
        return
    with connection(project) as db:
        if db.execute("""SELECT 1 FROM prelabel_batches b JOIN jobs j ON j.id=b.job
                         WHERE b.photo=? AND json_extract(j.body,'$.last_state')='done' LIMIT 1""",
                      (pid,)).fetchone():
            raise ApiV2Error(409, "prelabel_confirmation_required",
                             "박스를 미확인으로 저장한 뒤 사전 박스에서 사진 확인을 완료하십시오.")


def check_training_reviews(project, state):
    """Guard old catalogues in which moving an accepted box could mark the whole photo reviewed.

    Re-running proposals on an existing human annotation preserves it until a box is added.
    Only the latest completed batch for each photo can be acted upon.
    """
    if not any(j["kind"] == "prelabel" for j in state.get("jobs", {}).values()):
        return
    from .routes import _ordered

    # Sort only the jobs. Sorting the proposal payloads would duplicate an entire large
    # catalogue in SQLite's temporary storage.
    remaining = {pid for pid, p in state["photos"].items() if p.get("reviewed")}
    with connection(project) as db:
        jobs = db.execute("""SELECT id FROM jobs
                            WHERE json_extract(body,'$.kind')='prelabel'
                            AND json_extract(body,'$.last_state')='done'
                            ORDER BY json_extract(body,'$.created_at') DESC, id DESC""").fetchall()
        for (jid,) in jobs:
            if not remaining:
                break
            for pid, raw in db.execute("SELECT photo,body FROM prelabel_batches WHERE job=?", (jid,)):
                if pid not in remaining:
                    continue
                remaining.remove(pid)
                batch = json.loads(raw)
                counts = batch["counters"]
                if batch["confirmedAt"] is None:
                    if not (counts["accepted"] or counts["added"]):
                        continue
                elif not any(p["status"] == "pending" for p in batch["proposals"]):
                    continue
                number = _ordered(state).index(pid) + 1
                raise ApiV2Error(409, "incomplete_prelabel_review",
                                 f"사진과 이름표에서 {number}번 사진의 사전 박스를 검수하고 사진 확인을 완료한 뒤 학습하십시오.")


def review_view(db, project, state, pid, batch=None):
    from . import routes
    photo = routes._photo(project, state, pid)
    warnings = photo_warnings(db, pid, photo, batch["warnings"] if batch and
                              batch["photoVersion"] == photo["sha256"] else ())
    result = dict(photo=routes._photo_view(project, state, pid), warnings=warnings)
    if batch is not None:
        result["batch"] = {**batch, "warnings": warnings + detection.large_box_warnings(photo, batch["proposals"])}
    return result


@router.get("/photos/{photo_id}/prelabel", responses=json_response(PhotoPrelabelResponse), openapi_extra=policy("read"))
def get_prelabel_photo(project_id: str, photo_id: str, request: Request, jobId: str | None = None):
    from . import routes
    project = project_for(request)
    with store.project_lock(project), connection(project) as db:
        state = store.read_state(project)
        routes._photo(project, state, photo_id)
        history = batches_for(db, photo_id)
        batch = next((b for b in history if jobId is None or b["jobId"] == jobId), None)
        if jobId is not None and batch is None:
            raise not_found("사전 박스 결과")
        result = review_view(db, project, state, photo_id, batch)
        result.setdefault("batch", None)
        result["history"] = [{k: b[k] for k in ("jobId", "modelId", "createdAt", "confirmedAt")} for b in history]
        result["events"] = [] if batch is None else [
            json.loads(row[0]) for row in db.execute(
                "SELECT body FROM prelabel_events WHERE job=? AND photo=? ORDER BY rowid",
                (batch["jobId"], photo_id))]
    return result


def original_matches(project, photo, expected):
    try:
        return store.sha256_file(store.photo_path(project, photo)) == expected
    except OSError:
        return False


def apply_review(photo, batch, body, classes, username, at):
    action = body.action
    box_id = None
    counters = batch["counters"]
    if action == "shown":
        counters["shown"] = len(batch["proposals"])
    if body.proposalId:
        proposal = next((p for p in batch["proposals"] if p["id"] == body.proposalId), None)
        if proposal is None:
            raise not_found("사전 박스")
        if proposal["status"] != "pending":
            raise ApiV2Error(409, "proposal_decided", "이미 검수한 박스입니다.")
        if action == "certainty":
            proposal["certainty"] = body.certainty
        elif action == "reject":
            proposal.update(status="rejected", decidedBy=username, decidedAt=at)
            counters["rejected"] += 1
        else:
            box_id = proposal["id"]
            proposal.update(status="edited" if action == "edit_accept" else "accepted",
                            decidedBy=username, decidedAt=at, labelId=box_id)
            counters["accepted"] += 1
            counters["edited"] += action == "edit_accept"

    if action in ("accept", "edit_accept", "add"):
        if action == "add":
            box_id = body.box.id
            counters["added"] += 1
        box = (body.box.model_copy(update={"id": box_id}) if body.box else
               detection.Box(id=box_id, **{k: proposal[k] for k in (*COORDS,"rotated") if k in proposal}))
        if len(photo["boxes"]) >= 10000:
            raise ApiV2Error(422, "invalid_box", "한 사진의 박스는 최대 10,000개입니다.")
        detection.validate_boxes(photo, [box], classes)
        if any(previous["id"] == box_id for previous in photo["boxes"]):
            raise ApiV2Error(409, "label_exists", "같은 ID의 라벨이 이미 있습니다.")
        photo["boxes"].append(dict(box.model_dump(), createdBy=username, createdAt=at))
        photo.update(revision=photo["revision"] + 1, reviewed=False, split=None)
        batch.update(confirmedAt=None, confirmedBy=None)
    if action == "confirm":
        if any(p["status"] == "pending" for p in batch["proposals"]):
            raise ApiV2Error(409, "proposals_pending",
                             "확인 대기 중인 제안을 채택하거나 제외한 뒤 사진 확인을 완료하십시오.")
        if not photo["reviewed"]:
            photo.update(revision=photo["revision"] + 1, reviewed=True)
        photo.update(reviewedBy=username, reviewedAt=time.time())
        photo.pop("pendingLabel", None)
        batch.update(confirmedAt=at, confirmedBy=username)
    counters["activeMs"] += body.activeMs
    return box_id


@router.post("/photos/{photo_id}/prelabel/{job_id}/review", responses=json_response(PhotoPrelabelResponse),
             openapi_extra=policy("write"))
def review_prelabel(project_id: str, photo_id: str, job_id: str, request: Request, body: PrelabelReview):
    from . import routes
    from .inspection import actor
    project = project_for(request)
    username = actor(request)
    payload = body.model_dump(mode="json")
    with store.project_lock(project), connection(project) as db:
        state = store.read_state(project)
        photo = routes._photo(project, state, photo_id)
        history = batches_for(db, photo_id)
        batch = next((b for b in history if b["jobId"] == job_id), None)
        if batch is None:
            raise not_found("사전 박스 결과")
        prior = db.execute(
            "SELECT actor,body FROM prelabel_events WHERE job=? AND photo=? AND operation=?",
            (job_id, photo_id, body.operationId)).fetchone()
        if prior:
            if prior[0] != username or json.loads(prior[1])["request"] != payload:
                raise ApiV2Error(409, "operation_conflict", "이미 다른 검수 동작에 사용한 요청 ID입니다.")
            return review_view(db, project, state, photo_id, batch)

        routes._refuse_while_busy(request, project, "사전 박스를 검수", photo_edit=True)
        from .access import check_photo_claim
        check_photo_claim(request, state, photo_id)
        from .legacy_inputs import require_readable
        require_readable(photo)
        if (body.revision != photo["revision"] or body.photoVersion != photo["sha256"]
                or body.photoVersion != batch["photoVersion"]
                or not original_matches(project, photo, body.photoVersion)
                or batch is not history[0]):
            raise ApiV2Error(409, "prelabel_stale", "사진 또는 라벨이 바뀌었습니다. 사진을 다시 여십시오.")
        at = now()
        before = dict(photo)
        label_id = apply_review(photo, batch, body, state.get("labels", []), username, at)
        from .label_requests import refuse_missed_to_good, refuse_open
        if body.revision != photo["revision"] or body.action == "confirm":
            refuse_open(dict(state, photos={photo_id: before}), [photo_id], username)
        refuse_missed_to_good(project, state, {photo_id: before}, {photo_id: photo}, db, user=username)
        db.execute("UPDATE prelabel_batches SET body=? WHERE job=? AND photo=?",
                   (json.dumps(batch), job_id, photo_id))
        event = dict(actor=username, at=at, request=payload, labelId=label_id)
        db.execute("INSERT INTO prelabel_events VALUES(?,?,?,?,?)",
                   (job_id, photo_id, body.operationId, username, json.dumps(event)))
        if body.revision != photo["revision"] or body.action == "confirm":
            photo_pages.replace(db, project, state)
        return review_view(db, project, state, photo_id, batch)
