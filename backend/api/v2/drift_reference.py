"""The compact reference a drift watch compares production photos with.

Built once when an operating model is designated (or on a manager's request for a model designated before this
existed), from what the model's evaluation already recorded: the score of every evaluation photo, the model's own
call at the cutoff, and image statistics of the training photos measured when training started. No photo, file
name or per-photo identifier is stored, only sorted values, cut points and counts.

The score is the defect score each task already records in the decision ledger (higher means more defect-like):
the anomaly score (normalized feature distance) for anomaly models, the confidence of the defect side for
pass/fail classification, and the highest region confidence for detection and segmentation. Evaluation sets are
usually enriched with defects, so the score and rate references use the good evaluation photos only; production
is dominated by good parts, and the few defects it contains move the upper tail only a little.
"""
import logging
from datetime import datetime, timezone
from math import sqrt

from . import drift_measures as dm

logger = logging.getLogger(__name__)
VERSION = 1
FEATURES = ("brightness", "contrast", "sharpness", "pixels")
SAMPLE = 500            # stored score values (quantiles when the cohort is larger)
# Why the evaluation gives no scores to compare with. Each of them can end: the reference is then built again.
CHECKING, UNPROVEN, CHANGED = WAITING = ("orientation_check", "orientation_unproven", "evaluation_changed")
EVALUATION_PHOTOS = 200  # image statistics measured at designation when training did not record them


def valid(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def summary(values, *, sample=False):
    """Distribution summary of one measure: range for the out-of-range test, decile bins for PSI and the chart."""
    ordered = dm.clean(values)
    if not ordered:
        return None
    mean = sum(ordered) / len(ordered)
    sd = sqrt(sum((v - mean) ** 2 for v in ordered) / (len(ordered) - 1)) if len(ordered) > 1 else 0.
    cuts = dm.edges(ordered)
    out = dict(m=len(ordered), mean=mean, sd=sd, median=dm.quantile(ordered, .5),
               range=dm.range_reference(ordered), edges=cuts, counts=dm.counts(ordered, cuts))
    if sample:
        out["sample"] = dm.compact(ordered, SAMPLE)
    return out


# ---------------------------------------------------------------- scores and calls

def evaluation_score(task, row, normal, threshold=None):
    if task == "classification":
        prediction, confidence = row.get("prediction"), row.get("confidence")
        if not normal or not isinstance(prediction, str) or not valid(confidence):
            return None
        return 1 - confidence if prediction == normal else confidence
    score = row.get("score")
    if task == "detection" and valid(score) and valid(threshold):
        # Match the detector's serving floor. A discarded box leaves an empty prediction.
        if score < min(threshold, max(.3, threshold - .2)):
            return 0.
    if task == "detection" and score is None and row.get("verdictAtThreshold") in ("OK", "NG", "REVIEW"):
        return 0.  # no box at all, as an inspection records it
    return float(score) if valid(score) else None


def ledger_score(task, row):
    """The same defect score, read from a decision ledger row of folder, live or line inspection."""
    from . import field_evidence

    if task in ("detection", "segmentation"):
        for value in (field_evidence.assigned(row).get("photoScore"), row.get("fieldPhotoScore")):
            if valid(value):
                return float(value)
        regions = row.get("regions")
        if isinstance(regions, list) and row.get("modelVerdict") in ("OK", "NG", "REVIEW"):
            scores = [r.get("confidence") for r in regions if isinstance(r, dict)]
            if all(valid(s) for s in scores):
                return float(max(scores, default=0.))
        return None
    if valid(row.get("defectScore")):
        return float(row["defectScore"])
    score = row.get("score")
    if task == "anomaly":
        return float(score) if valid(score) else None
    if task == "classification":
        normal = (row.get("policy") or {}).get("normalLabel")
        prediction = row.get("prediction")
        if normal and isinstance(prediction, str) and valid(score):
            return 1 - score if prediction == normal else score
    return None


def evaluation_call(task, row, policy):
    """The model's own call at its cutoff, before any automatic-pass hold: pass, review or reject."""
    raw = row.get("verdictAtThreshold")
    if task == "anomaly" and policy.get("reviewThreshold") is not None and "defectThreshold" in policy:
        from .anomaly import score_decision
        raw = score_decision(row.get("score"), policy["reviewThreshold"], policy["defectThreshold"], suspended=False)
    return {"OK": "pass", "NG": "reject", "REVIEW": "review"}.get(raw)


def unprocessed(row):
    """The record of a photo that the model could not judge: it says re-check like one the model was unsure of. After a
    person's decision the record keeps the reason of before (``modelReason``, on a line ``initialReasons``)."""
    from . import pass_invariant, stored_values, watch

    codes = {code for key in ("modelReason", "reasons", "initialReasons") for code in stored_values.reason_codes(row.get(key))}
    return row["modelVerdict"] == "REVIEW" and not codes.isdisjoint(
        (*pass_invariant.FAILURES, "model_evidence_unavailable", *watch.WITHOUT_PHOTO))


def ledger_call(row):
    from . import field_evidence

    if row.get("modelVerdict") not in ("OK", "NG", "REVIEW"):
        return None
    if row.get("modelWouldPass") is True or row.get("wouldPass") is True:
        return "pass"
    if (row["modelVerdict"] == "NG" or field_evidence.assigned(row).get("rejected")
            or row.get("sampleOf") == "NG" or row.get("rejectSample")):
        return "reject"
    return None if unprocessed(row) else "review"


# ---------------------------------------------------------------- image statistics

def training_inputs(entry):
    """Distributions recorded when training started (drift.training_baseline), if this model has them."""
    recorded = ((entry or {}).get("driftBaseline") or {}).get("distribution")
    if isinstance(recorded, dict) and recorded:
        return {key: recorded[key] for key in FEATURES if isinstance(recorded.get(key), dict)}
    return None


def evaluation_inputs(project, state, photo_ids):
    """Fallback for older models: measure at most EVALUATION_PHOTOS evaluation photos now."""
    from .drift import image_stats
    from .model_manifests import object_path
    photos = state.get("photos") or {}
    chosen = sorted(pid for pid in set(photo_ids) if (photos.get(pid) or {}).get("sha256"))[:EVALUATION_PHOTOS]
    rows = []
    for pid in chosen:
        try:
            stats = image_stats(object_path(project, photos[pid]["sha256"]))
        except Exception:  # an unreadable original only leaves it out of the reference
            stats = None
        if stats:
            rows.append(stats)
    if not rows:
        return None
    return {key: summary([r.get(key) for r in rows]) for key in FEATURES if any(key in r for r in rows)}


# ---------------------------------------------------------------- build

def from_rows(task, rows, policy, inputs, *, model_id, input_source):
    """Pure part of the build: evaluation rows (report_tables.model_rows) to a reference."""
    normal = policy.get("normalLabel") if task == "classification" else None
    good = [r for r in rows if r.get("defective") is False]
    defects = [r for r in rows if r.get("defective") is True]
    notes = []
    if not good:
        notes.append("no_good_evaluation_photos")
    scores = [s for s in (evaluation_score(task, r, normal, policy.get("reviewThreshold")) for r in good) if s is not None]
    defect_scores = [s for s in (evaluation_score(task, r, normal, policy.get("reviewThreshold")) for r in defects) if s is not None]
    calls = [c for c in (evaluation_call(task, r, policy) for r in good) if c is not None]
    score = summary(scores, sample=True)
    if score is not None:
        score["defects"] = len(defect_scores)
        score["defectMedian"] = dm.quantile(dm.clean(defect_scores), .5)
    return dict(version=VERSION, modelId=model_id, task=task, builtAt=datetime.now(timezone.utc).isoformat(),
                evaluationPhotos=len(rows), goodPhotos=len(good), score=score,
                calls=dict(m=len(calls), review=calls.count("review"), reject=calls.count("reject")) if calls else None,
                inputs=inputs or None, inputSource=input_source if inputs else None, notes=notes)


def build(request, project, model_id, measured=None):
    """Reference of ``model_id``; None when its evaluation cannot be read. Never raises (designation goes on).

    Nothing is kept with the model by reading it here. ``measured``: a reference made just before, whose image
    measurements are used again. They come from the model's own frozen photos, which cannot change."""
    from . import read_form
    if project.get("task") not in ("classification", "detection", "segmentation", "anomaly"):
        return None
    try:
        from .report_tables import model_rows
        with read_form.collecting():
            _, state, entry, policy, rows, _ = model_rows(request, project, model_id)
        if policy.get("mode") == "sorting":
            rows = []
        inputs, source = training_inputs(entry), "training"
        if not inputs and measured:
            inputs, source = measured["inputs"], "evaluation"
        elif not inputs:
            inputs, source = evaluation_inputs(project, state, [r.get("photoId") for r in rows]), "evaluation"
        from . import evaluation_orientation
        required = evaluation_orientation.required(project, model_id)
        if required:
            rows = []  # scores of photos read another way than inspection reads them are no reference for it
        reference = from_rows(project["task"], rows, policy, inputs, model_id=model_id, input_source=source)
        if required:
            changed = required.get("status") in ("inputs", "files")
            reference["notes"] = [CHANGED if changed else CHECKING if required.get("checking") else UNPROVEN]
            if changed:
                reference["evaluationChange"] = evaluation_orientation.sentence(required)
        return reference
    except Exception:
        logger.warning("Drift reference unavailable for %s", model_id, exc_info=True)
        return None


def waits(reference):
    return not set(WAITING).isdisjoint((reference or {}).get("notes", []))


def resume_if_waiting(request, project, reference):
    # A check may have finished between reading the rows and committing the designation.
    if waits(reference):
        from . import evaluation_orientation
        evaluation_orientation.schedule(project, app=request.app)


def after_orientation(app, project):
    """Build the reference again that had no scores to compare with, when the evaluation stands by now or something else
    keeps it from that. A later designation or manual rebuild takes precedence."""
    from . import drift_watch, inspection, store

    state = store.metadata(project)[0]
    model = state.get("activeModelId")
    old = state.get(drift_watch.REFERENCE) or {}
    if not model or old.get("modelId") != model or not waits(old):
        return
    updated = build(inspection.project_request(app, project), project, model)
    if not updated or CHECKING in updated["notes"] or all(
            updated.get(key) == old.get(key) for key in ("notes", "evaluationChange")):
        return   # nothing is settled: another reference would only have every input looked at again
    with store.transaction(project) as fresh:
        if fresh.get("activeModelId") == model and fresh.get(drift_watch.REFERENCE) == old:
            fresh[drift_watch.REFERENCE] = updated
            fresh.pop(drift_watch.WATCH, None)
