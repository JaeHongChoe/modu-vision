"""The pass / fail / review rule of /api/v2 predict, in one place.

Inputs are facts only: the classifier's top label and confidence, the model's class names, the project's recorded
normal label (with the earlier names it had, so a model trained before a rename still matches), the model's own class
roles as a fallback, and the project's review threshold.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

DEFAULT_REVIEW_THRESHOLD = 0.6


def normal_classes(classes: Iterable[str], recorded: Iterable[str], model_roles: Optional[Mapping[str, str]]) -> set:
    """The model classes that mean normal: the project's recorded normal label first (compared without case);
    only when it names none of the model's classes, the model's recorded roles or the built-in name list."""
    from backend.engine.class_semantics import ROLE_NORMAL, class_role
    classes = [str(name) for name in classes]
    wanted = {name.casefold() for name in recorded if name}
    if wanted:
        matched = {name for name in classes if name.casefold() in wanted}
        if matched:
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


def validation_policy(rows, normal, override, review_share=None):
    """Choose the smallest stricter cutoff that sends observed false passes to review."""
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
    evidence = validation_counts(rows, normal, selected, default, review_all_normal)
    n = evidence["defects"]
    # Exact one-sided 95% bound for zero misses at a fixed operating point. A cutoff
    # chosen with these same cases still needs an independent production evaluation.
    upper = 1 - .05 ** (1/n) if n and not evidence["missed"] else None
    return dict(**({"targetReviewShare": review_share} if review_share is not None else {}),
                split="val", selectedThreshold=selected, effectiveThreshold=effective,
                reviewAllNormal=review_all_normal and override is None,
                source="server" if override is None else "project", selectedCounts=evidence,
                selectedDefectThreshold=default, effectiveDefectThreshold=default if override is None else override,
                counts=validation_counts(rows, normal, effective, default if override is None else override,
                                         review_all_normal and override is None),
                zeroMissUpper95AtFixedThreshold=upper,
                reason="reduce_validation_misses" if selected != default else "retained_default",
                limitation="기준을 고른 검증 표본입니다. 생산 라인의 미검률은 독립 시험으로 확인해야 합니다.")


def detection_pass_evidence(scores, threshold):
    floor = min(threshold, max(.3, threshold - .2))
    missed = sum(score == 0 or score < floor for score in scores)
    supported = bool(scores) and missed == 0
    return dict(defectiveValidationPhotos=len(scores), falsePasses=missed,
                zeroMissUpper95AtFixedThreshold=1 - .05 ** (1 / len(scores)) if supported else None,
                allowAutomaticPass=supported)


def detection_validation_policy(rows, override, *, suspend=None):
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

    default = DEFAULT_REVIEW_THRESHOLD
    effective = default if override is None else override
    evidence, counts = summarize(effective)
    selected = counts if effective == default else summarize(default)[1]
    return dict(split="val", selectedThreshold=default, effectiveThreshold=effective,
                source="server" if override is None else "project", selectedCounts=selected, counts=counts,
                passEvidence=evidence, reason="empty_detection_validation_guard")
