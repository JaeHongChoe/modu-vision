"""Operating permission for spatial models. Checkpoint photos never add field evidence."""
from pathlib import Path

from backend.engine import model_files
from backend.engine.training_recipes import PINNED_WEIGHTS
from . import field_evidence, missed_evidence, store, stored_results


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
        meta = missed_evidence.or_unknown(project, model_id, lambda: stored_results.described(project, model_id, "model_meta.json"), {})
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


def measured_counts(project, model_id, threshold, detector=None):
    """The found and missed locations of the detector's evaluation. One that cannot measure the photos of its training
    found nothing: it opens no pass, and everything else goes on. The results page says which photo it is."""
    from .errors import NotKnownYet
    try:
        return detection_counts(stored_results.detector(project, model_id, threshold, detector))
    except stored_results.NotMeasured:
        return {}
    except NotKnownYet as pending:
        if not pending.failed:
            raise
        return {}


def make_for_a_page(project, model_id, root):
    """A page does not say that a model finds too little while its first job evaluates it: ``NotKnownYet``. Without an
    evaluation, and after a job that failed, there are no counts, and those open no pass."""
    from backend.engine.getitune_detection import Detector
    from . import evaluation_jobs, training_options
    from .errors import ApiV2Error, NotKnownYet

    if not evaluation_jobs.in_a_job(project, model_id):
        return
    try:
        if project["task"] == "detection":
            Detector(project, model_id).saved_evaluation()
        else:
            training_options.finish_evidence(project, root, "segmentation")
    except NotKnownYet as pending:
        if not pending.failed:
            raise
    except (ApiV2Error, OSError, ValueError, RuntimeError):
        pass   # the results page of the model says what is wrong with it


def current(project, model_id, state):
    """The permission by the evaluation stored with the model. One that is damaged, or that the engine cannot make again for
    the cut-off in force, shows nothing: automatic pass stays held, and the project, its list and an inspection go on
    without its numbers."""
    try:
        counts = missed_evidence.or_unknown(project, model_id, lambda: stored_counts(project, model_id, state))
    except stored_results.NotMade:
        counts = None
    facts = policy(project, model_id, state, counts or {})
    return dict(facts, reason="model_evidence_unavailable", reviewAllNormal=True) if counts is None else facts


def stored_counts(project, model_id, state):
    root = Path(project["models_dir"]) / model_id
    name = "detection_evaluation.json" if project["task"] == "detection" else "segmentation-results.json"
    if model_files.stored(root / name) is None:
        make_for_a_page(project, model_id, root)
    if project["task"] == "detection":
        path = Path(project["models_dir"]) / model_id / "detection_evaluation.json"
        if not path.is_file() or path.is_symlink():
            return {}
        return measured_counts(project, model_id, state.get("review_threshold"))
    return segmentation_counts(stored_results.file(project, model_id, "segmentation-results.json") or [])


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
