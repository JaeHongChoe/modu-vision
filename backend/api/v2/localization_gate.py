"""Operating permission for spatial models. Checkpoint photos never add field evidence."""
import json
from pathlib import Path

from backend.engine.training_recipes import PINNED_WEIGHTS
from . import field_evidence, missed_evidence, store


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


def policy(project, model_id, state, counts):
    reason = "miss_bound_exceeded" if sufficient_localization(counts) else "insufficient_localization"
    meta = {}
    if project.get("models_dir"):
        path = Path(project["models_dir"]) / model_id / "model_meta.json"
        if path.is_file() and not path.is_symlink():
            meta = json.loads(path.read_text(encoding="utf-8"))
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
    """The permission by the evaluation stored with the model. One that cannot be read shows nothing: automatic pass stays
    held, and the project, its list and an inspection go on without its numbers."""
    counts = missed_evidence.or_unknown(project, model_id, lambda: stored_counts(project, model_id, state))
    facts = policy(project, model_id, state, counts or {})
    return dict(facts, reason="model_evidence_unavailable", reviewAllNormal=True) if counts is None else facts


def stored_counts(project, model_id, state):
    root = Path(project["models_dir"]) / model_id
    if project["task"] == "detection":
        path = root / "detection_evaluation.json"
        counts = {}
        if path.is_file() and not path.is_symlink():
            from backend.engine.getitune_detection import Detector
            counts = detection_counts(Detector(project, model_id).saved_evaluation(state.get("review_threshold")))
    else:
        path = root / "segmentation-results.json"
        counts = segmentation_counts(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}
    sufficient_localization(counts)  # The policy counts them; they must be numbers.
    return counts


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
