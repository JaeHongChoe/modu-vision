"""Checked descriptions for the model list, its pages and its engines.

A graph identifies the file it needs even if that file has disappeared. Older scores and
checkpoints can stand without a graph. Only a format which wrote a field requires it.
A held model always uses its own bytes, including for its first read of the policy.
"""
from copy import deepcopy
from functools import cache, lru_cache
import math
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field, TypeAdapter

from backend.engine import model_files
from backend.engine.class_semantics import recorded_roles
from . import stored_results as results
from .errors import ApiV2Error
from .stored_results import COUNT, FLAG, NAME, NUMBER, OBJECT, SHARE, TEXT, Record, Value

META = "model_meta.json"
ANOMALY = "patchcore-input.json"
GRAPHS = {"classification": "classifier.onnx", "detection": "detector.onnx",
          "segmentation": "segmenter.onnx", "anomaly": "patchcore.onnx", "image_enhancement": "enhancement.onnx"}
NOTICE = "모델 파일을 읽을 수 없습니다. 이 모델로는 검사할 수 없습니다. 모델을 다시 학습하거나 백업에서 복원하십시오."


class Unread(results.Unread):
    """For a list this is also missing evaluation evidence. For this model it prevents any use."""

    def __init__(self):
        ApiV2Error.__init__(self, 409, "model_not_ready", NOTICE, details={"filesUnreadable": True})


POSITIVE = Annotated[int, Field(gt=0)]
SIZE = Value(Annotated[list[POSITIVE], Field(min_length=2, max_length=2)])
NAMES = Value(list[NAME.form])
CHANNELS = Value(Annotated[list[float], Field(min_length=3, max_length=3)])
GATE = Record({}, dict(cutoff=SHARE, normalClass=NAME), dict(
    trainingDefectGroups=COUNT, allowedTrainingMisses=COUNT, trainingMissTarget=SHARE, cutoffMethod=TEXT,
    shortLabels=NAMES))
CONTRACT = Record(dict(classes=NAMES, model=NAME, inputSize=Value(POSITIVE)), dict(tileSize=COUNT, tileOverlap=COUNT))
FORM = Record({}, dict(tileSize=COUNT, tileOverlap=COUNT, pretrained_source=TEXT,
                       synthesisCounts=OBJECT, enhancement=OBJECT, training_provenance=OBJECT,
                       dataset_provenance=OBJECT, provenance=OBJECT, source_dataset_path=TEXT), dict(
    engine=NAME, task=NAME, family=NAME, recipe=NAME, backbone=NAME, model=NAME,
    dataset_path=TEXT, optimal_threshold=NUMBER, anomaly_threshold=NUMBER, training_config=OBJECT,
    classes=NAMES, labels=NAMES, normalClasses=NAMES, passGate=GATE, targetReviewShare=SHARE,
    input_size=SIZE, image_size=SIZE, inputSize=Value(POSITIVE), threshold=NUMBER, confidence=SHARE,
    mean=CHANNELS, std=CHANNELS, pad=COUNT, nms_iou=SHARE, numSelect=Value(POSITIVE), directionHead=FLAG,
    patchSize=Value(POSITIVE), stride=Value(POSITIVE), cellSize=Value(POSITIVE), score_floor=SHARE,
    trainingOptions=OBJECT, advanced=OBJECT, trainingContract=CONTRACT, pretrained=FLAG,
    pretrainedWeights=OBJECT, initialWeightsSha256=TEXT, class_semantics=OBJECT,
    anomalyPolicyVersion=COUNT, paths=Value(list[str]), overlap=COUNT, inputMode=TEXT,
    anomalyMethod=TEXT, grayscale=FLAG, weightSource=TEXT))


@cache
def _shown():
    from .response_models import ModelResponse
    return {key: TypeAdapter(ModelResponse.model_fields[key].annotation).validator.isinstance_python
            for key in ("synthesisCounts", "pretrainedWeights", "enhancement")}


def _safe(value, depth=0):
    """Also check numbers and text in extension fields that a page can forward unchanged."""
    if depth > 64:
        return False
    if isinstance(value, dict):
        return all(_safe(k, depth + 1) and _safe(v, depth + 1) for k, v in value.items())
    if isinstance(value, list):
        return all(_safe(v, depth + 1) for v in value)
    if isinstance(value, str):
        return value.isascii() or not any(0xD800 <= ord(c) <= 0xDFFF for c in value)
    if isinstance(value, int):
        return value.bit_length() <= 64
    return not isinstance(value, float) or math.isfinite(value)


def _known(value, depth=0):
    if isinstance(value, dict) and depth < 64:
        return {key: _known(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list) and depth < 64:
        return [_known(item, depth + 1) for item in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value


def _earlier(data):
    """The same description with what is not known left empty.

    Earlier trainings wrote NaN for a measurement that could not be made (no defect among the validation photos), and
    checkpoints null for class names nobody recorded. The engine reads neither. The fields of ``FORM`` stay as strict."""
    if not isinstance(data, dict):
        return {}
    return {key: value if key in FORM.fields else _known(value) for key, value in data.items()
            if key != "classes" or value is not None}


def _fits(data, name, graph):
    if not data or not _safe(data) or not FORM.fits(data):
        return False
    if any(key in data and not fits(data[key]) for key, fits in _shown().items()):
        return False
    if name == ANOMALY:
        if data.get("inputMode", "tile") not in ("tile", "whole", "combined"):
            return False
        if data.get("anomalyPolicyVersion") == 3 and "targetReviewShare" not in data:
            return False
        if {"paths", "tileSize", "overlap"} & data.keys():
            return bool(data.get("paths") and data.get("tileSize") and "overlap" in data
                        and data["overlap"] < data["tileSize"])
        return "targetReviewShare" in data or "anomalyPolicyVersion" in data
    try:
        recorded_roles(data, data.get("task"))
    except ValueError:  # A recorded version, role or class order the engine does not understand.
        return False
    if graph == "enhancement.onnx" and not data.get("enhancement"):
        return False
    engine = data.get("engine")
    if graph in ("classifier.onnx", "detector.onnx", "segmenter.onnx", "patch.onnx") and not data.get("classes"):
        return False
    if engine in ("getitune", "rfdetr_obb", "frozen_classifier", "patch") and not {"task", "input_size", "classes"} <= data.keys():
        return False
    if engine in ("getitune", "frozen_classifier") and not {"mean", "std"} <= data.keys():
        return False
    if "std" in data and min(data["std"]) <= 0:
        return False
    if engine == "frozen_classifier" and not (
            {"cutoff", "normalClass"} <= data.get("passGate", {}).keys() and "targetReviewShare" in data):
        return False
    if "passGate" in data and not ({"cutoff", "normalClass"} & data["passGate"].keys()):
        return False
    if graph == "detector.onnx" and engine in ("getitune", "rfdetr_obb") and "confidence" not in data:
        return False
    if engine == "rfdetr_obb" and not {"numSelect", "score_floor"} <= data.keys():
        return False
    if graph == "detector.onnx" and engine == "getitune":
        if not {"pad", "nms_iou", "score_floor"} <= data.keys():
            return False
    if graph in ("detector.onnx", "segmenter.onnx") and engine == "getitune" and data.get("tileSize"):
        overlap = data.get("tileOverlap")
        # Older manual segmentation tiles have a separate, non-overlapping window iterator.
        if overlap is None:
            if graph == "detector.onnx" or data.get("autoTile"):
                return False
        elif overlap >= data["tileSize"]:
            return False
    if graph == "patch.onnx":
        if engine != "patch" or not {"threshold", "patchSize", "stride"} <= data.keys():
            return False
        if data.get("task") == "classification":
            normal = data.get("normalClasses", [])
            return len(normal) == 1 and normal[0] in data["classes"] and len(set(data["classes"])) == 2
    return True


def _checked(path, graph, *, include_inputs=False):
    try:
        data = results._content(path)
    except results.Damaged:
        raise Unread() from None
    if not _fits(data, path.name, graph) and not _fits(data := _earlier(data), path.name, graph):
        raise Unread()
    if not include_inputs:
        data.pop("paths", None)
        data.pop("rows", None)
    return data


@lru_cache(maxsize=1024)
def _on_disk(path, graph, mark):
    # A page may ask about the same model for its name, its counts and its policy.
    return _checked(path, graph)


def _present(root, name):
    held = model_files.bundle(root)
    return name in held if held is not None else (root / name).is_file()


def file(path, *, required=False):
    """Return a caller-owned copy. Only a genuinely optional, absent file gives an empty description."""
    root = path.parent
    held = model_files.bundle(root)
    choices = ("patchcore.onnx",) if path.name == ANOMALY else (
        "patch.onnx", "classifier.onnx", "detector.onnx", "segmenter.onnx", "enhancement.onnx")
    try:
        graph = next((name for name in choices if _present(root, name)), None)
        if not _present(root, path.name):
            if required or graph or (held is None and path.exists()):
                raise Unread()
            return {}
        if held is None:
            mark = results._mark(path)
    except OSError:
        raise Unread() from None
    if held is not None:
        return _checked(path, graph)
    return deepcopy(_on_disk(path, graph, mark))


def checkpoint(path):
    """The older HTTP routes use HTTPException and have their own optional checkpoint convention."""
    try:
        return file(path, required=True)
    except Unread:
        raise HTTPException(409, NOTICE) from None


def bound(files, name=META):
    with model_files.using(files):
        return file(files.root / name, required=True)


def _has_graph(root, name):
    """Look only at the presence and length here. Binding owns the contents and their digest."""
    if (held := model_files.bundle(root)) is not None:
        return name in held and all(held.graphs())
    try:
        path = root / name
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def graph_marks(project, root):
    """The stored evidence depends on which kind of graph needs its description, even when it is missing."""
    expected = GRAPHS.get(project.get("task"))
    names = (expected, "patch.onnx", "enhancement.onnx") if expected else ()
    return tuple((name, _has_graph(root, name)) for name in names if _present(root, name))


def require(project, model_id):
    task = project.get("task")
    if task not in GRAPHS or not project.get("models_dir"):
        return {}
    root = Path(project["models_dir"]) / model_id
    name = ANOMALY if task == "anomaly" else META
    data = file(root / name)
    if data.get("engine") in ("getitune", "rfdetr_obb", "frozen_classifier", "patch") and data["task"] != task:
        raise Unread()
    if data.get("task") == "image_enhancement" and not _has_graph(root, "enhancement.onnx"):
        raise Unread()
    if data.get("engine") in ("getitune", "rfdetr_obb", "frozen_classifier", "patch") or (
            task == "anomaly" and "tileSize" in data):
        graph = "patch.onnx" if data.get("engine") == "patch" else GRAPHS[task]
        if not _has_graph(root, graph):
            raise Unread()
    return data


def unreadable(project, model_id):
    try:
        require(project, model_id)
    except Unread:
        return True
    return False


def optional(path):
    try:
        return file(path)
    except Unread:
        return {}


def anomaly_input(project, model_id):
    """Legacy evidence may have only a policy. It cannot describe the pixels of a portable model."""
    root = Path(project["models_dir"]) / model_id
    saved = _checked(root / ANOMALY, GRAPHS["anomaly"], include_inputs=True)
    if not saved.get("paths") or not _has_graph(root, GRAPHS["anomaly"]):
        raise Unread()
    return saved


def training_paths(path):
    """Pre-manifest recipes can prove photo membership even when they lack inference geometry."""
    try:
        data = results._content(path)
    except results.Damaged:
        raise Unread() from None
    if not isinstance(data, dict) or not data.get("paths") or not FORM.fits(data) or not _safe(data):
        raise Unread()
    return data["paths"]


def contract(project, model_id):
    saved = require(project, model_id)
    if "trainingContract" not in saved or not (Path(project["models_dir"]) / model_id / "training.safetensors").is_file():
        raise ApiV2Error(422, "invalid_options", "이전 모델에 이어 학습할 가중치가 없습니다.")
    if "tileSize" not in saved["trainingContract"]:
        raise Unread()
    return saved["trainingContract"]


def needs_weights(project, model_id, cache):
    from backend.team_upgrade_precheck import records_unapproved_weights
    try:
        saved = require(project, model_id)
    except Unread:
        return True
    return records_unapproved_weights(Path(project["project_dir"]), model_id, cache, metadata=saved)


def unavailable_row(project, model_id, entry, kind, zone):
    """Keep the job and its name, without claims derived from its missing settings."""
    from .display_names import model_reference
    return dict(id=model_id, kind=kind, filesUnreadable=True, model=None, name=entry.get("displayName"),
                displayName=model_reference(project, model_id, entry=entry, zone=zone), note=entry.get("note"),
                trainingOptions=None, splitCounts=entry.get("splitCounts"), searchId=entry.get("searchId"),
                validationOnly=bool(entry.get("validationOnly")), metrics={"val": None, "test": None},
                speed=entry.get("speed"), createdAt=entry["created_at"], splitDigest=entry.get("splitDigest"),
                manifestDigest=entry.get("manifestDigest"), legacyModel=not bool(entry.get("manifestDigest")),
                warmStart=False, canReevaluate=False)


def catalogue_labels(state):
    """An earlier catalogue may omit its empty labels. A malformed list cannot establish a good class."""
    labels = state.get("labels", [])
    if not isinstance(labels, list) or not all(isinstance(name, str) for name in labels):
        raise ApiV2Error(409, "state_unreadable", "프로젝트의 이름표를 읽을 수 없습니다. 관리자에게 확인을 요청하십시오.")
    return labels
