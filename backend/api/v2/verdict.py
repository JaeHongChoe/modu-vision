"""The pass / fail / review rule of /api/v2 predict, in one place.

Inputs are facts only: the classifier's top label and confidence, the model's class names, the project's recorded
normal label (with the earlier names it had, so a model trained before a rename still matches), the model's own class
roles as a fallback, and the project's review threshold.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

DEFAULT_REVIEW_THRESHOLD = 0.6

# Neither the absence of a trained cutoff nor changing the class it referred to
# can be cured by opening a new stream of prospective evidence.
# More photos cannot cure these either: this family of models never derives a cutoff (getitune_fit.py, passGate).
NO_CUTOFF_FAMILY = frozenset(("trained_from_nothing", "model_without_pass_cutoff", "more_than_two_labels"))
# An added defect holds the gate, but the model still scored the photo under its learned cutoff.
UNSCORED = NO_CUTOFF_FAMILY | {"no_training_pass_cutoff", "normal_label_changed"}
NO_VALID_CUTOFF = UNSCORED | {"label_added_after_training"}


def project_normal_classes(classes: Iterable[str], state: dict, model_roles: Optional[Mapping[str, str]] = None) -> set:
    """An explicit role is authoritative, including when a model lacks that class. Which spelling of a good name is good says
    ``label_names.called_good``, for the evaluations as well."""
    from . import label_names, store
    names = store.normal_names(state)
    if not names:
        return normal_classes(classes, names, model_roles, fallback_unmatched=False)
    others = label_names.apart(state)
    return {name for name in map(str, classes) if label_names.called_good(name, names, others)}


OF_TRAINING = "labelsOfTraining"   # in the state of a comparison: its labels are those of the training of the model


def one_good_class(state: dict, normal: set) -> bool:
    """With a good label in the project a model needs exactly one class for it. Two stand there when an earlier name of the
    good label, or its name of today, was a defect when the model learned it: nobody can tell which of them means good. A
    project that is asked for its good label (``normalLabelRequired``) has none, and no class of a model stands for it."""
    if state.get(OF_TRAINING):   # for them the model has its good class
        return True
    if state.get("normalLabelRequired"):
        return False
    return not state.get("normal_label") or len(normal) == 1


def own_good_class(state: dict, normal: set, metadata: Mapping) -> bool:
    """With a good label in the project a model passes by itself only by the one class that its own record names as the good one
    it learned (the pass line, ``passGate``). A name alone does not tell: a label of the same name can have been a defect then."""
    return one_good_class(state, normal) and (
        not state.get("normal_label") or state.get(OF_TRAINING, False) or (metadata.get("passGate") or {}).get("normalClass") in normal)


def normal_classes(classes: Iterable[str], recorded: Optional[Iterable[str]], model_roles: Optional[Mapping[str, str]],
                   *, fallback_unmatched=True) -> set:
    """The model classes that mean normal: the project's recorded normal label first (``store.role_key``);
    the legacy fallback to model roles or built-in names is disabled for unmatched project labels."""
    if recorded is None:
        # A category named 'OK' is still a category if the user selected no good class.
        return set()
    from backend.engine.class_semantics import ROLE_NORMAL, class_role
    from .store import role_key
    classes = [str(name) for name in classes]
    wanted = {role_key(name) for name in recorded if name}
    if wanted:
        matched = {name for name in classes if role_key(name) in wanted}
        if matched or not fallback_unmatched:
            return matched
    return {name for name in classes if class_role(name, model_roles) == ROLE_NORMAL}


def verdict(prediction: Optional[str], confidence: Optional[float], normal: set,
            review_threshold: float = DEFAULT_REVIEW_THRESHOLD) -> Optional[str]:
    """None without a normal class (the label alone is the answer); REVIEW when the confidence is below the
    threshold; otherwise OK for a normal top label and NG for any other."""
    if not normal:
        return None
    if prediction and prediction not in normal and confidence is None:
        return "NG"
    if confidence is None or not prediction or not 0 <= confidence <= 1 or confidence < review_threshold:
        return "REVIEW"
    return "OK" if prediction in normal else "NG"


def routed(decision: Optional[str], pass_held, *, reject_held=False) -> Optional[str]:
    """Day-one routing of the model's own verdict, shared by the model report and every inspection.

    While automatic pass is held only a pass goes to a person: a confident reject stays a reject and an uncertain
    photo stays in review. Nothing here turns a held pass into a pass. Inspection additionally sends a random share
    of the rejects to a person (field_evidence.route); that sample keeps ``sampleOf='NG'``. A separate rejection
    stop sends all remaining reject candidates to a person, regardless of the automatic pass rule."""
    if decision == "NG" and reject_held:
        return "REVIEW"
    return "REVIEW" if decision == "OK" and pass_held else decision


def detection_threshold(meta, override=None):
    """Preserve all detections at the original default and recover lower calibrated scores."""
    if override is not None:
        return float(override)
    return min(DEFAULT_REVIEW_THRESHOLD, meta.get("confidence", DEFAULT_REVIEW_THRESHOLD))


# Which way a pass gets easier, by task: a class is accepted from the threshold up; a found place or an anomaly score
# is a defect from the threshold up.
_EASIER = {"classification": -1, "detection": 1, "segmentation": 1, "anomaly": 1}


def looser_threshold(task, now, proposed):
    """Would ``proposed`` let more pass than ``now``, the threshold in force? The one answer for the server's refusal,
    the assistant's card and their tests; the threshold preview of the results asks the same (``stricterOrEqual``)."""
    side = _EASIER.get(task)
    return side is not None and now is not None and proposed is not None and (proposed - now) * side > 0


def detection_verdict(boxes, threshold):
    if not boxes:
        return "OK"
    confidence = max(box["confidence"] for box in boxes)
    if confidence >= threshold:
        return "NG"
    if confidence >= max(.3, threshold - .2):
        return "REVIEW"
    return "OK"


def validation_counts(rows, normal, threshold, defect_threshold=None, review_all_normal=False):
    missed = rejected = review_good = review_defect = good = 0
    for truth, prediction, confidence in rows:
        good += truth in normal
        cutoff = threshold if prediction in normal or defect_threshold is None else defect_threshold
        decision = verdict(prediction, confidence, normal, cutoff)
        if review_all_normal and decision == "OK":
            decision = "REVIEW"
        missed += truth not in normal and decision == "OK"
        rejected += truth in normal and decision == "NG"
        review_good += truth in normal and decision == "REVIEW"
        review_defect += truth not in normal and decision == "REVIEW"
    return dict(total=len(rows), good=good, defects=len(rows)-good, missed=missed,
                rejected=rejected, review=review_good+review_defect,
                reviewGood=review_good, reviewDefect=review_defect)


def called_good_counts(rows, normal, threshold, defect_threshold=None):
    """What a model without a pass line says at its ordinary decision (``threshold``: the review threshold in force).

    A line of 1 stands in for the missing one where a photo is judged, and nothing reaches it. Counted at that line no
    good photo passes and no defect is missed, which says nothing about the model. Here every defect that it called good
    is missed, however sure it was: sending the photo to a person is no finding of the defect."""
    found = [row for row in rows if row[0] in normal or row[1] not in normal]
    counts = validation_counts(found, normal, threshold, defect_threshold)
    missed = len(rows) - len(found)
    return dict(counts, total=len(rows), defects=counts["defects"] + missed, missed=missed)


def validation_policy(rows, normal, override, review_share=None, *, own=True):
    """Choose the smallest stricter cutoff that sends observed false passes to review. ``own``: ``own_good_class``."""
    default = DEFAULT_REVIEW_THRESHOLD
    false_pass_scores = [score for truth, predicted, score in rows
                         if truth not in normal and predicted in normal and score >= default]
    selected = default
    review_all_normal = 1. in false_pass_scores
    if review_all_normal:
        selected = 1.
    elif false_pass_scores:
        # predict reports four decimal places. At exactly 1.0 no higher cutoff exists.
        selected = round(max(false_pass_scores) + .0001, 4)
    if review_share is not None:
        import math
        # Reserve the least-confident fraction of correctly predicted normal
        # validation photos for review, in addition to every observed false pass.
        good = sorted(score for truth, pred, score in rows if truth in normal and pred in normal)
        if good:
            rank = min(len(good)-1, math.floor(len(good)*review_share))
            selected = max(selected, good[rank])
        if not good or review_share == 1:
            review_all_normal = True
    effective = selected if override is None else override
    held = review_all_normal and override is None or not own
    evidence = validation_counts(rows, normal, selected, default, review_all_normal)
    n = evidence["defects"]
    # Exact one-sided 95% bound for zero misses at a fixed operating point. A cutoff
    # chosen with these same cases still needs an independent production evaluation.
    upper = 1 - .05 ** (1/n) if n and not evidence["missed"] else None
    return dict(**({"targetReviewShare": review_share} if review_share is not None else {}),
                split="val", selectedThreshold=selected, effectiveThreshold=effective,
                reviewAllNormal=held,
                source="server" if override is None else "project", selectedCounts=evidence,
                selectedDefectThreshold=default, effectiveDefectThreshold=default if override is None else override,
                counts=validation_counts(rows, normal, effective, default if override is None else override, held),
                zeroMissUpper95AtFixedThreshold=upper,
                reason=("normal_label_changed" if not own else
                        "reduce_validation_misses" if selected != default else "retained_default"),
                limitation="기준을 고른 검증 표본입니다. 생산 라인의 미검률은 독립 시험으로 확인해야 합니다.")


def detection_pass_evidence(scores, threshold):
    floor = min(threshold, max(.3, threshold - .2))
    missed = sum(score == 0 or score < floor for score in scores)
    supported = bool(scores) and missed == 0
    return dict(defectiveValidationPhotos=len(scores), falsePasses=missed,
                zeroMissUpper95AtFixedThreshold=1 - .05 ** (1 / len(scores)) if supported else None,
                allowAutomaticPass=supported)


def detection_validation_policy(rows, override, *, suspend=None, default=DEFAULT_REVIEW_THRESHOLD, split="val"):
    """Reconstruct serving verdicts, including overflow and the empty-result guard."""
    def summarize(threshold):
        floor = min(threshold, max(.3, threshold - .2))
        defective_scores = [score or 0. for defect, score, _ in rows if defect]
        evidence = detection_pass_evidence(defective_scores, threshold)
        if suspend is not None:
            evidence["allowAutomaticPass"] = not suspend
        good = missed = rejected = review_good = review_defect = 0
        for defect, score, overflow in rows:
            good += not defect
            boxes = [] if score is None else [{"confidence": score}]
            decision = detection_verdict(boxes, threshold)
            if (overflow is not None and overflow >= floor) or (decision == "OK" and not evidence["allowAutomaticPass"]):
                decision = "REVIEW"
            missed += defect and decision == "OK"
            rejected += not defect and decision == "NG"
            review_good += not defect and decision == "REVIEW"
            review_defect += defect and decision == "REVIEW"
        counts = dict(total=len(rows), good=good, defects=len(rows)-good, missed=missed,
                      rejected=rejected, review=review_good+review_defect,
                      reviewGood=review_good, reviewDefect=review_defect)
        return evidence, counts

    effective = default if override is None else override
    evidence, counts = summarize(effective)
    selected = counts if effective == default else summarize(default)[1]
    return dict(split=split, selectedThreshold=default, effectiveThreshold=effective,
                source="server" if override is None else "project", selectedCounts=selected, counts=counts,
                passEvidence=evidence, reason="empty_detection_validation_guard")
