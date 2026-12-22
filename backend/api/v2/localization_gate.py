"""Operating permission for spatial models. Checkpoint photos never add field evidence."""
import json
from pathlib import Path

from backend.engine.training_recipes import PINNED_WEIGHTS
from . import field_evidence, store


def shown_scores(evaluation):
    """[(defective, highest score, overflow score), ...] of the photos the evaluation shows."""
    return evaluation.get("testScores" if evaluation.get("split") == "test" else "validationScores") or ()


def validation_part(evaluation):
    """The same evaluation on the photos that chose the checkpoint. Rankings and cutoff previews read only this."""
    if "validation" not in evaluation:
        return evaluation
    return {**{key: value for key, value in evaluation.items() if key not in ("testScores", "mistakes")},
            **evaluation["validation"]}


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
    limited = sum(row[2] is not None and row[2] >= floor for row in shown_scores(evaluation))
    return max(limited, reported)


def incomplete(evaluation):
    return evaluation.get("countsComplete") is False or bool(limited_photos(evaluation))


def detection_counts(evaluation):
    return {} if incomplete(evaluation) else evaluation.get("perClass", {})


def sufficient_localization(counts):
    found = sum(c["found"] for c in counts.values())
    total = found + sum(c["missed"] for c in counts.values())
    return found > total * .1


def weaker_counts(evaluation):
    """The counts the operating gate judges: a model that locates too little in either cohort stays held."""
    chosen = detection_counts(validation_part(evaluation))
    return detection_counts(evaluation) if sufficient_localization(chosen) else chosen


def weaker_segmentation_counts(rows):
    chosen = segmentation_counts(rows, "val")
    return segmentation_counts(rows) if sufficient_localization(chosen) else chosen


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


def shown_split(rows):
    """Test photos chose nothing, so they are what is shown whenever a model has some."""
    return "test" if any(row["split"] == "test" for row in rows) else "val"


def segmentation_counts(rows, split=None):
    split = split or shown_split(rows)
    values = [c for row in rows if row["split"] == split for c in row["perClass"].values()]
    return {"all": {key: sum(c[key] for c in values) for key in ("found", "missed")}}


def validation_recall(task, result, counts, split=None):
    """Report matched targets of the shown photos using the evaluator's already matched counts."""
    def rate(hit, total):
        return dict(hit=hit, total=total, rate=hit / total if total else None)

    if task == "detection":
        if incomplete(result):
            return None
        hit, total = result.get("photosWithMatchedDefect"), result.get("defectivePhotos")
        photos = rate(hit, total) if hit is not None and total is not None else None
    else:
        rows = result.get("photos", [])
        split = split or shown_split(rows)
        defects = [row for row in rows if row["split"] == split and row["defective"]]
        hits = sum(any(c["found"] for c in row["perClass"].values()) for row in defects)
        photos = rate(hits, len(defects))
    found = sum(c["found"] for c in counts.values())
    missed = sum(c["missed"] for c in counts.values())
    return dict(photo=photos, object=rate(found, found + missed))


def current(project, model_id, state):
    root = Path(project["models_dir"]) / model_id
    if project["task"] == "detection":
        path = root / "detection_evaluation.json"
        counts = {}
        if path.is_file() and not path.is_symlink():
            from backend.engine.getitune_detection import Detector
            counts = weaker_counts(Detector(project, model_id).saved_evaluation(state.get("review_threshold")))
    else:
        path = root / "segmentation-results.json"
        counts = weaker_segmentation_counts(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}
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
