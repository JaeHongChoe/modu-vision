"""Release evidence for a fixed, training-only pass cutoff between the good label and every kind of defect."""
import math
from collections import defaultdict

from scipy.stats import beta

from . import label_names, pass_line, store
from .verdict import NO_CUTOFF_FAMILY, validation_counts, verdict


def upper95(misses, defects):
    if not defects:
        return None
    if misses == defects:
        return 1.
    return float(beta.ppf(.95, misses+1, defects-misses))


def needed(misses, defects, target):
    # For a fixed count of misses, find the first sample size whose bound
    # passes. Additional photos are assumed to have zero further misses.
    if not misses:
        return max(0, math.ceil(math.log(.05) / math.log1p(-target)) - defects)
    low, high = defects, max(1, defects)
    while upper95(misses, high) > target:
        high *= 2
    while low < high:
        mid = (low + high) // 2
        if upper95(misses, mid) <= target:
            high = mid
        else:
            low = mid + 1
    return low - defects


def ranked_capture(ranking):
    ranking.sort(key=lambda row: -row[0])
    total_bad = sum(bad for _, bad in ranking)
    capture = []
    for fraction in (.05, .10, .25, .50):
        k = math.ceil(len(ranking)*fraction)
        # Include every tie at the boundary in both the workload and the yield.
        top = [r for r in ranking if k and r[0] >= ranking[k-1][0]]
        caught = sum(bad for _,bad in top)
        capture.append(dict(fraction=fraction, reviewed=len(top), total=len(ranking), defectsFound=caught,
                            totalDefects=total_bad, defectShare=caught/total_bad if total_bad else None))
    return capture


def stricter_cutoff(training, saved):
    """The pass cutoff in force: a project value only when it is stricter (higher) than the training cutoff.

    A saved value never loosens the training cutoff, including one saved for an earlier model."""
    if isinstance(saved, (int, float)) and not isinstance(saved, bool) and training is not None and training < saved <= 1:
        return float(saved), "project"
    return training, "training"


def missing_cutoff_reason(meta):
    """Why this model has no pass cutoff. With ``cutoff_remedy`` the one answer for the result page, the designation
    dialog, the report, the reason of an inspected photo and every advice.

    Too few photos are the reason only for a model that derives its cutoff from the training photos. Until 2026-12-29 the
    fast classifier derived one between two labels only: a record of three or more without the mark of the rule
    (``cutoffMethod``) or the labels that were too few for it (``shortLabels``) is from before."""
    if meta.get("engine") != "getitune":
        gate = meta.get("passGate") or {}
        earlier = len(meta.get("classes") or []) > 2 and not gate.keys() & {"cutoffMethod", "shortLabels"}
        return "more_than_two_labels" if earlier else "no_training_pass_cutoff"
    earlier = (meta.get("trainingOptions") or {}).get("warmStart")
    return "model_without_pass_cutoff" if meta.get("pretrained") or earlier else "trained_from_nothing"


def cutoff_remedy(reason, state):
    """What would open the pass of a model that never derives a cutoff: only the fast classifier derives one, between
    the good label and every kind of defect. None for every other reason, and for a project of a single label."""
    if reason in NO_CUTOFF_FAMILY and len(store.all_labels({"photos": {}, **state})) >= 2:
        return "fast_classifier"
    return None


def unlearned_defect(state, classes, *, spatial=False):
    """Whether a label with photos is none of the classes that the model learned.

    Each class of the model is taken to the one label of today that it is (``label_names.present``: by its exact name, then by
    the log, then by another spelling), and only that label is learned. An old catalogue can hold several labels of the same
    letters, two kinds of defect among them: the spelling of one says nothing about the other."""
    used = state.get("photoLabels")
    if not isinstance(used, list):
        return True
    if spatial and not classes:
        return True
    if not used or not classes or (not spatial and store.explicit_roles(state) and not state.get("normal_label")):
        return False
    current = dict(state, photos={}, labels=list(dict.fromkeys([*state.get("labels", []), *used])))
    known = {label_names.present(current, name, current["labels"]) for name in classes}
    if not spatial:
        known.add(store.normal_label(current))
    return not known.issuperset(used)


def policy(rows, normal, meta, groups, state, model_id):
    gate = meta["passGate"]
    target = store.miss_rate_target(state)
    same_role = gate.get("normalClass") in normal and len(normal) == 1
    valid = same_role and gate.get("cutoff") is not None
    training = gate.get("cutoff") if valid else 1.
    # The miss evidence stays at the training cutoff it was measured for. A stricter project cutoff only removes
    # passes, so that evidence remains an upper bound; serving, the report and the preview use the stricter one.
    cutoff = training
    effective, threshold_source = stricter_cutoff(training, state.get("review_threshold")) if valid else (training, "training")
    # Day-one calibration (calibration.py) may raise the pass cut-off further and moves the reject cut-off.
    calibrated = (state.get("calibrations") or {}).get(model_id) or {} if valid else {}
    raised = calibrated.get("passCutoff")
    if isinstance(raised, (int, float)) and not isinstance(raised, bool) and effective < raised <= 1:
        effective, threshold_source = float(raised), "calibration"
    reject = calibrated.get("rejectCutoff")
    reject = float(reject) if isinstance(reject, (int, float)) and not isinstance(reject, bool) and .5 <= reject <= 1 else .60
    defects = defaultdict(bool)
    ranking = []
    failed_groups = set()
    for (truth, prediction, confidence), group in zip(rows, groups, strict=True):
        if group is None:
            continue
        if prediction not in meta.get("classes", [prediction]) or confidence is None or not 0 <= confidence <= 1:
            failed_groups.add(group)
            continue
        is_defect = truth not in normal
        if is_defect:
            defects[group] |= prediction in normal and confidence >= cutoff
        ranking.append((1-confidence if prediction in normal else confidence, is_defect))
    for group in failed_groups:
        defects.pop(group, None)
    n, misses = len(defects), sum(defects.values())
    bound = upper95(misses, n)
    missing = missing_cutoff_reason(meta) if gate.get("cutoff") is None else None
    if missing == "more_than_two_labels":
        reason = missing  # whichever label is the good one now
    elif not same_role:
        reason = "normal_label_changed"
    elif unlearned_defect(state, meta.get("classes")):
        reason = "label_added_after_training"
    elif missing:
        reason = missing
    else:
        reason = "miss_bound_exceeded" if bound is None or bound > target else None
    # No manager exception or release clears a held reason (miss_bound_exceeded included); a new evaluation does.
    record, override = {}, False
    withheld = bool(reason)
    capture = ranked_capture(ranking)
    review_rows = []
    for (truth, prediction, confidence), group in zip(rows, groups, strict=True):
        if group is None or confidence is None or not 0 <= confidence <= 1 or prediction not in meta.get("classes", [prediction]):
            continue
        action = verdict(prediction, confidence, normal, effective if prediction in normal else reject)
        if action == "REVIEW" or (action == "OK" and withheld):
            review_rows.append((1-confidence if prediction in normal else confidence, truth not in normal))

    counts = validation_counts(rows, normal, effective, reject, withheld)
    selected = validation_counts(rows, normal, training, .60, withheld)
    training_evidence = {key: gate[key] for key in ("cutoffMethod", "trainingDefectGroups", "allowedTrainingMisses",
                                                   "trainingMissBudget", "trainingMissTarget") if key in gate}
    return dict(split="val", source="training_crossfit", reason=reason, remedy=cutoff_remedy(reason, state),
                normalLabelChanged=not same_role, reviewAllNormal=withheld,
                **({"trainingCutoff":training_evidence} if training_evidence else {}),
                **({} if valid else {"noPassLine": True, "ordinaryThreshold": store.review_threshold(state)}),
                **({"passLine": pass_line.after_training(meta, reason)}
                   if reason in ("no_training_pass_cutoff", "more_than_two_labels") or (
                       reason in NO_CUTOFF_FAMILY and pass_line.without_line(meta.get("recipe"))) else {}),
                selectedThreshold=training, effectiveThreshold=effective, thresholdSource=threshold_source,
                selectedDefectThreshold=.60, effectiveDefectThreshold=reject, counts=counts, selectedCounts=selected,
                targetReviewShare=meta.get("targetReviewShare", .1), missRateTarget=target,
                independentDefects=n,
                # Nothing passes the 1 that stands in for a missing line: no miss could be measured there, which is not 0.
                independentMisses=misses if valid else None, missRateUpper95=bound if valid else None,
                additionalZeroMissDefectsNeeded=needed(misses,n,target) if valid and reason != "label_added_after_training" else None,
                validationRanking=capture, validationReviewRanking=ranked_capture(review_rows), autoOkOverride=record if override else None,
                limitation="학습과 독립인 불량 묶음의 미검률에 대한 단측 95% 상한입니다. 추가 필요량은 이후 미검이 0건일 때의 값입니다. 같은 부품의 사진은 한 묶음으로 셉니다.")
