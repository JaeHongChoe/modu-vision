"""Release evidence for a fixed, training-only binary pass cutoff."""
import math
from collections import defaultdict

from scipy.stats import beta

from .verdict import validation_counts, verdict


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


def policy(rows, normal, meta, groups, state, model_id):
    gate = meta["passGate"]
    target = state.get("missRateTarget", .05)
    valid = gate.get("normalClass") in normal and len(normal) == 1 and gate.get("cutoff") is not None
    cutoff = gate.get("cutoff") if valid else 1.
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
    reason = "no_training_pass_cutoff" if not valid else "miss_bound_exceeded" if bound is None or bound > target else None
    record = state.get("autoOkOverride") or {}
    signature = dict(modelId=model_id, threshold=cutoff, reason=reason, missRateTarget=target,
                     independentDefects=n, independentMisses=misses)
    override = bool(valid and reason and record.get("enabled") and all(record.get(k)==v for k,v in signature.items()))
    withheld = bool(reason and not override)
    capture = ranked_capture(ranking)
    review_rows = []
    for (truth, prediction, confidence), group in zip(rows, groups, strict=True):
        if group is None or confidence is None or not 0 <= confidence <= 1 or prediction not in meta.get("classes", [prediction]):
            continue
        action = verdict(prediction, confidence, normal, cutoff if prediction in normal else .60)
        if action == "REVIEW" or (action == "OK" and withheld):
            review_rows.append((1-confidence if prediction in normal else confidence, truth not in normal))

    counts = validation_counts(rows, normal, cutoff, .60, withheld)
    training_evidence = {key: gate[key] for key in ("cutoffMethod", "trainingDefectGroups", "allowedTrainingMisses",
                                                   "trainingMissBudget", "trainingMissTarget") if key in gate}
    return dict(split="val", source="training_crossfit", reason=reason, reviewAllNormal=withheld,
                **({"trainingCutoff":training_evidence} if training_evidence else {}),
                selectedThreshold=cutoff, effectiveThreshold=cutoff, selectedDefectThreshold=.60,
                effectiveDefectThreshold=.60, counts=counts, selectedCounts=counts,
                targetReviewShare=meta.get("targetReviewShare", .1), missRateTarget=target,
                independentDefects=n, independentMisses=misses, missRateUpper95=bound,
                additionalZeroMissDefectsNeeded=needed(misses,n,target) if valid else None,
                validationRanking=capture, validationReviewRanking=ranked_capture(review_rows), autoOkOverride=record if override else None,
                limitation="학습과 독립인 불량 묶음의 미검률에 대한 단측 95% 상한입니다. 추가 필요량은 이후 미검이 0건일 때의 값입니다. 같은 부품의 사진은 한 묶음으로 셉니다.")
