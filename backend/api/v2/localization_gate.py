"""Operating permission for spatial models. Checkpoint photos never add field evidence."""
import json
from pathlib import Path

from backend.engine import model_files
from backend.engine.training_recipes import PINNED_WEIGHTS
from . import field_evidence, store


def limited_photos(evaluation):
    """Both legacy and current evaluations must cover the whole review band.

    The engine counts truncations at the reject threshold. Inspection also needs
    boxes at the lower review threshold, which can overflow independently.
    """
    threshold = evaluation.get("confidenceThreshold")
    reported = evaluation.get("truncatedPhotos") or 0
    if threshold is None:
        return reported
    floor = min(threshold, max(.3, threshold - .2))
    limited = sum(row[2] is not None and row[2] >= floor for row in evaluation.get("validationScores") or ())
    return max(limited, reported)


def incomplete(evaluation):
    return evaluation.get("countsComplete") is False or bool(limited_photos(evaluation))


def detection_counts(evaluation):
    return {} if incomplete(evaluation) else evaluation.get("perClass", {})


def sufficient_localization(counts):
    found = sum(c["found"] for c in counts.values())
    total = found + sum(c["missed"] for c in counts.values())
    return found > total * .1


# A model that located a defect in fewer of the validation photos that hold one does not inspect.
PHOTO_LOCATION_TARGET = .7

FEW_FOUND = "이 모델로 검사하지 마십시오. 불량을 찾는 비율이 낮아 폴더 검사 화면에서 시험·운영 검사를 시작할 수 없습니다."
REFUSALS = {
    "box_limit": "이 모델로 검사하지 마십시오. 박스 수가 한도를 넘은 사진이 있어 불량을 찾는 비율을 확인하지 못했습니다.",
    "few_located": FEW_FOUND,
    "few_photos": FEW_FOUND,
}


def inspection_refusal(task, result):
    """THE ONE ANSWER to "may a model with this evaluation inspect": None, or why not (``reason``, ``message``).

    The result page and both start screens say what this says, the home card leads to a new training by it, and a
    designation is refused by it. Only the weakness of the model itself is asked here: a missing approval of the
    pretrained file has its own answer (``designation.needs_pretrained_file``). A result without a measured defect gives
    no refusal."""
    if task not in ("detection", "segmentation") or not isinstance(result, dict) or result.get("family") == "patch":
        return None
    try:
        if task == "detection":
            if incomplete(result):
                return dict(reason="box_limit", message=REFUSALS["box_limit"])
            counts = result.get("perClass")
        else:
            counts = segmentation_counts(result["photos"]) if result.get("photos") else None
        # An earlier record can hold the summary without the rows it was counted from.
        recall = validation_recall(task, result, counts) if counts else result.get("validationRecall")
        found, total = recall["object"]["hit"], recall["object"]["total"]
        photos = recall.get("photo") or {}
        if not total:
            return None
        if not sufficient_localization({"all": dict(found=found, missed=total - found)}):
            reason = "few_located"
        elif photos.get("total") and photos["hit"] / photos["total"] < PHOTO_LOCATION_TARGET:
            reason = "few_photos"
        else:
            return None
    except (KeyError, TypeError, AttributeError, ValueError):
        return None
    return dict(reason=reason, message=REFUSALS[reason])


def recorded_refusal(project, model_id, state=None):
    """``inspection_refusal`` from the saved evaluation files only, for the pages that never run a model.

    ``state``: answer for the review threshold in force, and None when no saved evaluation was made at it."""
    task = project.get("task")
    if task not in ("detection", "segmentation") or not project.get("models_dir"):
        return None

    def saved(name):
        path = Path(project["models_dir"]) / model_id / name
        if not path.is_file() or path.is_symlink():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    if task == "segmentation":
        # The engine saves the photo rows as a list; the result screen reads the same rows.
        rows = saved("segmentation-results.json")
        return inspection_refusal(task, dict(photos=rows)) if isinstance(rows, list) else None
    override = store.review_threshold(state) if state and state.get("review_threshold") is not None else None
    if override is None:
        return inspection_refusal(task, saved("detection_evaluation.json"))
    for name in ("detection_evaluation.json", "detection_evaluation_override.json"):
        result = saved(name)
        if isinstance(result, dict) and result.get("confidenceThreshold") == override:
            return inspection_refusal(task, result)
    return None


def policy(project, model_id, state, counts):
    reason = "miss_bound_exceeded" if sufficient_localization(counts) else "insufficient_localization"
    meta = {}
    if project.get("models_dir"):
        text = model_files.stored(Path(project["models_dir"]) / model_id / "model_meta.json")
        meta = {} if text is None else json.loads(text)
    # YOLOX-S counts once its pinned file is approved; the automatic setting uses it then (dense_auto).
    approved = PINNED_WEIGHTS.get(meta.get("recipe"))
    initialized = bool(approved and meta.get("pretrained") and meta.get("initialWeightsSha256") == approved[1])
    if reason != "insufficient_localization" and not initialized:
        reason = "scratch_initialization"
    threshold = store.review_threshold(state)
    if project.get("task") == "detection":
        from .verdict import detection_threshold
        threshold = detection_threshold(meta, state.get("review_threshold"))
    # Validation localization screens model quality. Release requires fresh scored bundles.
    facts = dict(threshold=threshold, missRateUpper95=None, independentDefects=0,
                 independentMisses=0, reason=reason, reviewAllNormal=True,
                 dense=True)
    return field_evidence.apply(project, model_id, state, facts)


def segmentation_counts(rows):
    values = [c for row in rows if row["split"] == "val" for c in row["perClass"].values()]
    return {"all": {key: sum(c[key] for c in values) for key in ("found", "missed")}}


def validation_recall(task, result, counts):
    """Report matched targets using the evaluator's already matched counts."""
    def rate(hit, total):
        return dict(hit=hit, total=total, rate=hit / total if total else None)

    if task == "detection":
        if incomplete(result):
            return None
        hit, total = result.get("photosWithMatchedDefect"), result.get("defectivePhotos")
        photos = rate(hit, total) if hit is not None and total is not None else None
    else:
        defects = [row for row in result.get("photos", []) if row["split"] == "val" and row["defective"]]
        hits = sum(any(c["found"] for c in row["perClass"].values()) for row in defects)
        photos = rate(hits, len(defects))
    found = sum(c["found"] for c in counts.values())
    missed = sum(c["missed"] for c in counts.values())
    return dict(photo=photos, object=rate(found, found + missed))


def current(project, model_id, state):
    root = Path(project["models_dir"]) / model_id
    if project["task"] == "detection":
        counts = {}
        if model_files.stored(root / "detection_evaluation.json") is not None:
            from backend.engine.getitune_detection import Detector
            counts = detection_counts(Detector(project, model_id).saved_evaluation(state.get("review_threshold")))
    else:
        text = model_files.stored(root / "segmentation-results.json")
        counts = {} if text is None else segmentation_counts(json.loads(text))
    return policy(project, model_id, state, counts)


def recall_first_sorting(scores):
    """Describe pre-hold review routing at a validation-derived zero-miss cutoff."""
    rows = [(positive, score or 0.) for positive, score, *_ in scores]
    positives = [score for positive, score in rows if positive]
    if not positives:
        return None
    threshold = min(positives)
    good = [score for positive, score in rows if not positive]
    return dict(threshold=threshold, defects=len(positives), good=len(good),
                goodSaved=sum(score < threshold for score in good))
