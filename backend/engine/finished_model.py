"""Whether the model a training just finished tells anything apart, for every trainer (R100).

The classification engine drops a useless round while it trains. Every other trainer, and the classification on a
frozen network, ends with one model whatever it learned, and a training without a search is never compared. So each
training ends here: the model answers its own validation photos, as an inspection would before any pass is held, and
a model that finds no defect, or gives good photos the answer of the defects, is not offered as trained.

Only validation counts decide. A detector stores both cohorts together. Validation photos without a defect decide nothing, and neither does a classification
without a good label.
"""
import json
import logging

from backend.engine.training_rounds import NothingLearned, answered, nothing_learned_text, tells_nothing

LOG = logging.getLogger(__name__)
CHECK_FAILED = "learning-check-failed"


def _split(rows, defective, answer):
    """The answers to the defects and to the good photos."""
    return ([answer(r) for r in rows if defective(r)], [answer(r) for r in rows if not defective(r)])


def _patch(root):
    rows = [r for r in json.loads((root / "patch-results.json").read_text(encoding="utf-8")) if r["split"] == "val"]
    return answered(*_split(rows, lambda r: r["defective"], lambda r: r.get("verdictAtThreshold") or r["verdict"]))


def _classification(root, recipe):
    normal = set(recipe.get("normal_classes") or [])
    if not normal:
        return None
    rows = json.loads((root / "validation_scores.json").read_text(encoding="utf-8"))
    # A weak answer goes to a person, but the label it names is what the model learned.
    return answered(*_split(rows, lambda r: r[0] not in normal, lambda r: "OK" if r[1] in normal else "NG"))


def _anomaly(root, recipe, name):
    from backend.api.v2 import anomaly

    rows = [r for r in json.loads((root / name).read_text(encoding="utf-8")) if r["split"] == "val"]
    if not any(r["label"] == "defect" for r in rows):
        return None
    if not all(anomaly.valid_score(r["score"]) for r in rows):
        raise ValueError("A validation photo has no valid score, so the check cannot be made")
    facts = anomaly.assessment(rows, {}, root.name, recipe.get("targetReviewShare"),
                               require_release=recipe.get("anomalyPolicyVersion") == 3, field_gate=True)
    held = dict(facts, reason=None)  # the hold of every pass says nothing about the model
    return answered(*_split(rows, lambda r: r["label"] == "defect", lambda r: anomaly.decision(r["score"], held)))


def _segmentation(root, name):
    from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD
    from backend.engine.segmentation_runtime import decision

    rows = [r for r in json.loads((root / name).read_text(encoding="utf-8")) if r["split"] == "val"]
    placed = any(counts.get("found") for r in rows for counts in r["perClass"].values())
    return answered(*_split(rows, lambda r: r["defective"], lambda r: decision(
        r["score"], DEFAULT_REVIEW_THRESHOLD, dict(allowAutomaticPass=True))[0]), placed=placed)


def _detection(root, cancelled, only_validation):
    from backend.api.v2.localization_gate import validation_part
    from backend.api.v2.verdict import detection_verdict
    from backend.engine.getitune_detection import Detector

    # Candidates must finish their comparison before the held-out photos may be read.
    detector = Detector(dict(project_dir=str(root.parent.parent), models_dir=str(root.parent), task="detection"), root.name)
    detector.cancelled = cancelled
    saved = detector.evaluate_split("val") if only_validation else validation_part(detector.saved_evaluation(finish=True))
    cutoff = saved["confidenceThreshold"]

    def answer(row):
        _, confidence, overflow = row
        if overflow is not None and overflow >= cutoff:
            return "REVIEW"
        return detection_verdict([] if confidence is None else [dict(confidence=confidence)], cutoff)

    return answered(*_split(saved["validationScores"], lambda r: r[0], answer), placed=saved["photosWithMatchedDefect"] > 0)


def counts(root, task, recipe, cancelled=None):
    """How the finished model answered its validation photos (``training_rounds.answered``), or None when that says nothing."""
    only_validation = recipe.get("validation_only")
    if (root / "patch-results.json").is_file():
        return None if task == "classification" and not recipe.get("normal_classes") else _patch(root)
    if task == "classification":
        return _classification(root, recipe)
    if task == "anomaly":
        return _anomaly(root, recipe, "validation-only.json" if only_validation else "anomaly-results.json")
    if task == "segmentation":
        return _segmentation(root, "validation-only.json" if only_validation else "segmentation-results.json")
    return _detection(root, cancelled, only_validation)


def require_learned(root, task, recipe, cancelled=None):
    """Raise NothingLearned for a model that tells nothing apart. A check that cannot be made refuses no model, but it
    leaves the mark that keeps the model from passing a photo by itself (``pass_stops``). Without the mark nobody would
    know of it, so a mark that cannot be saved ends the training as failed."""
    try:
        row = counts(root, task, recipe, cancelled)
    except Exception:
        LOG.exception("The finished model %s could not be checked on its validation photos", root.name)
        (root / CHECK_FAILED).touch()
        return
    (root / CHECK_FAILED).unlink(missing_ok=True)
    if row and not (cancelled is not None and cancelled.is_set()) and tells_nothing(row):
        LOG.warning("The finished model %s tells nothing apart: %s", root.name, row)
        raise NothingLearned(nothing_learned_text(dict(recipe, task=task)))
