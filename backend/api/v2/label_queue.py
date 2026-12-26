"""Compute an ordered queue for photos still requiring labels or review."""

from functools import cached_property
import json
from math import isfinite
import logging
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Query, Request
from PIL import Image, ImageOps
from pydantic import BaseModel

from backend.api.routes_evaluation import _evaluation_class_semantics
from backend.assistant.catalogue import policy
from backend.engine import training_files
from backend.engine.getitune_detection import Detector
from backend.engine.getitune_runtime import classifier
from backend.engine.label_priority import Candidate, disagree, embedding, rank, uncertainty

from . import model_manifests, response_models as output, routes, store, stored_results, verdict
from .errors import ApiV2Error
from .model_kind import job_model_kind

router = APIRouter(prefix="/projects/{project_id}/models/{model_id}")
_slot = Lock()
MAX_PHOTOS = 2000


class QueueItem(BaseModel):
    photoId: str
    name: str
    thumbnailUrl: str
    reasons: list[str]
    uncertainty: float
    disagreement: bool
    novelty: float | None
    diversity: float | None


class LabelQueue(BaseModel):
    modelId: str
    comparisonModelId: str | None
    totalCandidates: int
    referencePhotos: int
    items: list[QueueItem]


class Model:
    def __init__(self, project, model_id, entry, state):
        self.project, self.state = project, state
        self.task = project["task"]
        self.entry = entry
        root = Path(project["models_dir"]) / model_id
        if self.task == "classification":
            self.runtime = classifier(model_id, root.parent)
            supported = self.runtime is not None
        else:
            supported = not (root / "detector.onnx").is_symlink() and (root / "detector.onnx").is_file()
            self.runtime = Detector(project, model_id) if supported else None
            supported = supported and not self.runtime.meta.get("family")
        if not supported:
            raise ApiV2Error(422, "unsupported_model", "전체 사진 분류 또는 수평 검출 모델을 선택하십시오.")
        self.root = self.runtime.root

    @cached_property
    def decision_settings(self):
        threshold = store.review_threshold(self.state)
        if self.task == "detection":
            return verdict.detection_threshold(self.runtime.meta, self.state.get("review_threshold")), None, None
        stored_results.require(self.project, self.root.name, "validation_scores.json")
        calibration = routes._validation_policy(self.runtime, self.state)
        roles = (_evaluation_class_semantics(self.runtime.metadata, "classification") or {}).get("roles")
        normal = verdict.project_normal_classes(self.runtime.metadata["classes"], self.state, roles)
        return threshold, calibration, normal

    def assess(self, image):
        threshold, calibration, normal = self.decision_settings
        if self.task == "classification":
            label, confidence = self.runtime.predict(image)
            if calibration:
                threshold = calibration["effectiveThreshold" if label in normal else "effectiveDefectThreshold"]
            decision = verdict.verdict(label, confidence, normal, threshold)
            if calibration and calibration["reviewAllNormal"] and decision == "OK":
                decision = "REVIEW"
            return uncertainty(confidence, threshold), ((label, decision), [])
        boxes = self.runtime.predict(image)
        score = max((box["confidence"] for box in boxes), default=0.)
        retained = [box for box in boxes if box["confidence"] >= threshold]
        decision = "REVIEW" if self.runtime.overflow_score is not None else verdict.detection_verdict(boxes, threshold)
        return uncertainty(score, threshold), (decision, retained)

    def reference_paths(self):
        if digest := self.entry.get("manifestDigest"):
            photos = model_manifests.read(self.project, digest)["state"]["photos"]
            return [model_manifests.object_path(self.project, p["sha256"])
                    for _, p in sorted(photos.items()) if p.get("split") == "train"]
        ids = self.reference_ids() & self.state["photos"].keys()
        return [store.photo_path(self.project, self.state["photos"][pid]) for pid in sorted(ids)]

    def reference_ids(self):
        path = self.root / "getitune-input.json"
        if path.is_symlink() or not path.is_file():
            return set()
        rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
        if self.task == "detection":
            return {row[3] for row in rows if row[2] == "train"}
        mapping = self.entry.get("photos", {})
        root = store.photos_dir(self.project)
        paths = (training_files.present(root.parent.parent, row[0]) for row in rows if row[2] == "train")
        return {mapping.get(path.relative_to(root).as_posix()) for path in paths if path and path.is_relative_to(root)}


def _read(project, path):
    from .original_input import require_original

    if path.is_symlink() or not path.resolve().is_relative_to(Path(project["project_dir"]).resolve()):
        raise ApiV2Error(409, "photo_changed", "서버 사진 경로를 확인하십시오.")
    with Image.open(path) as source:
        require_original(source)
        return ImageOps.exif_transpose(source).convert("RGB")


def _queue(project, state, primary, secondary, limit):
    photos = state["photos"]
    candidates = {}
    for pid, photo in sorted(photos.items()):
        unseen = not photo.get("reviewed", bool(photo.get("label")))
        if unseen or (primary.task == "classification" and not photo.get("label")):
            candidates.setdefault(photo["sha256"], pid)
    refs = primary.reference_paths()
    if len(refs) + len(candidates) > MAX_PHOTOS:
        raise ApiV2Error(422, "queue_too_large", "학습·검수 후보 사진이 합계 2,000장을 넘습니다.")
    training = [embedding(_read(project, path)) for path in refs] if candidates else []
    scored = []
    for pid in candidates.values():
        image = _read(project, store.photo_path(project, photos[pid]))
        margin, decision = primary.assess(image)
        if not isfinite(margin):
            raise ValueError("Non-finite uncertainty")
        disagreement = secondary is not None and disagree(decision, secondary.assess(image)[1])
        scored.append(Candidate(pid, embedding(image), margin, disagreement))
    items = rank(scored, training, limit)
    for item in items:
        pid = item["photoId"]
        item.update(name=photos[pid]["name"], thumbnailUrl=routes._thumbnail_url(project, pid))
    return dict(totalCandidates=len(candidates), referencePhotos=len(refs), items=items)


@router.get("/label-queue", responses=output.json_response(LabelQueue), openapi_extra=policy("read"))
def label_queue(project_id: str, model_id: str, request: Request,
                compareModelId: str | None = None, limit: int = Query(50, ge=1, le=100),
                offset: int = Query(0, ge=0, le=MAX_PHOTOS)):
    project = routes._project(request)
    if project["task"] not in ("classification", "detection"):
        raise ApiV2Error(422, "unsupported_task", "분류 또는 검출 프로젝트에서 라벨 순서를 사용할 수 있습니다.")
    entry = routes._model(request, project, model_id, kind="inspection")
    state = store.read_state(project)
    if compareModelId == model_id:
        raise ApiV2Error(422, "same_model", "비교할 다른 모델을 선택하십시오.")
    compare = None
    if compareModelId:
        compare = routes._model(request, project, compareModelId, kind="inspection")
    if not _slot.acquire(blocking=False):
        raise ApiV2Error(409, "queue_busy", "다른 라벨 순서를 계산하고 있습니다. 잠시 후 다시 요청하십시오.")
    try:
        primary = Model(project, model_id, entry, state)
        secondary = Model(project, compareModelId, compare, state) if compare is not None else None
        if compareModelId is None:
            recent = sorted(state["jobs"].items(), key=lambda row: (row[1].get("created_at", 0), row[0]), reverse=True)
            for mid, candidate in recent:
                if (mid == model_id or candidate["kind"] != "training" or candidate.get("deletedAt")
                        or candidate.get("last_state") != "done" or job_model_kind(candidate) != "inspection"):
                    continue
                try:
                    checked = routes._model(request, project, mid, kind="inspection")
                    secondary = Model(project, mid, checked, state)
                except (ApiV2Error, OSError, ValueError):
                    continue
                compareModelId = mid
                break
        result = _queue(project, state, primary, secondary, offset+limit)
        result["items"] = result["items"][offset:]
    except ApiV2Error:
        raise
    except Exception:
        logging.getLogger(__name__).exception("Label queue failed")
        raise ApiV2Error(502, "label_queue_failed", "라벨 순서를 계산하지 못했습니다.") from None
    finally:
        _slot.release()
    return dict(modelId=model_id, comparisonModelId=compareModelId, **result)
