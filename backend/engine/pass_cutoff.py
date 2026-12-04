"""Select a supervised pass cutoff from cross-fitted training predictions."""
import math

from scipy.stats import beta


def training_cutoff(scores, normal, groups, review_share, miss_target):
    good = sorted(float(s) for s, is_good in zip(scores, normal, strict=True) if is_good)
    defect_scores = {}
    for score, is_good, group in zip(scores, normal, groups, strict=True):
        if not is_good:
            defect_scores[group] = max(float(score), defect_scores.get(group, 0.))
    worst = sorted(defect_scores.values(), reverse=True)
    n = len(worst)
    budget = miss_target / 2
    # Only the independent release set provides a bound on deployment risk.
    # Here the bound is a fixed design rule for allowable training misses.
    supported = n > 0 and -math.expm1(math.log(.05)/n) <= budget
    allowed = 0
    if supported:
        high = n
        while high - allowed > 1:
            mid = (allowed + high) // 2
            if beta.ppf(.95, mid + 1, n - mid) <= budget:
                allowed = mid
            else:
                high = mid
    cutoff = None
    if good and worst and review_share < 1:
        good_cut = good[int(len(good) * review_share)]
        candidate = max(.60, good_cut, round(worst[allowed] + .0001, 4))
        if candidate <= 1:
            cutoff = candidate
    return dict(cutoff=cutoff, trainingDefectGroups=n, allowedTrainingMisses=allowed,
                trainingMissBudget=budget, trainingMissTarget=miss_target,
                cutoffMethod="half_target" if supported else "zero_observed")
