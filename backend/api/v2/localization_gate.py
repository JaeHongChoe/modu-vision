"""Operating permission for spatial models. Checkpoint photos never add field evidence."""
import json
from pathlib import Path

from backend.engine.training_recipes import DENSE_WEIGHTS
from . import field_evidence, store


def policy(project, model_id, state, counts):
    found = sum(c["found"] for c in counts.values())
    total = found + sum(c["missed"] for c in counts.values())
    reason = "insufficient_localization" if found <= total * .1 else "miss_bound_exceeded"
    meta = {}
    if project.get("models_dir"):
        path = Path(project["models_dir"]) / model_id / "model_meta.json"
        if path.is_file() and not path.is_symlink():
            meta = json.loads(path.read_text(encoding="utf-8"))
    approved = DENSE_WEIGHTS.get(meta.get("recipe"))
    initialized = bool(approved and meta.get("pretrained") and meta.get("initialWeightsSha256") == approved[1])
    if reason != "insufficient_localization" and not initialized:
        reason = "scratch_initialization"
    threshold = store.review_threshold(state)
    facts = dict(threshold=threshold, missRateUpper95=None, independentDefects=0,
                 independentMisses=0, reason=reason, reviewAllNormal=True,
                 prospectiveOnly=True)
    return field_evidence.apply(project, model_id, state, facts)


def segmentation_counts(rows):
    values = [c for row in rows if row["split"] == "val" for c in row["perClass"].values()]
    return {"all": {key: sum(c[key] for c in values) for key in ("found", "missed")}}


def validation_recall(task, result, counts):
    """Report matched targets using the evaluator's already matched counts."""
    def rate(hit, total):
        return dict(hit=hit, total=total, rate=hit / total if total else None)

    if task == "detection":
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
        path = root / "detection_evaluation.json"
        counts = json.loads(path.read_text(encoding="utf-8")).get("perClass", {}) if path.is_file() else {}
    else:
        path = root / "segmentation-results.json"
        counts = segmentation_counts(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}
    return policy(project, model_id, state, counts)
