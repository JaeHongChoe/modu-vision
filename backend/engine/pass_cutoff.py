"""Select a supervised pass cutoff from cross-fitted training predictions."""


def learned_good(normal):
    """The class that the record of a model names as the good one it learned. With two of them nobody can tell which one it is."""
    return normal[0] if len(normal) == 1 else None


def training_cutoff(scores, normal, groups, review_share, miss_target):
    """The pass line lies above every training defect group, however many there are, or there is no line.

    One defect group at the top score therefore leaves no line, even when its label is wrong. The remedy is to check
    the original and its label, record the correction and train again; never drop that score or reuse an earlier line.

    ``cutoffMethod`` tells the rule from the stored record alone. This rule writes "above_every_training_defect".
    Before 2026-12-22 the values were "zero_observed" and "half_target"; those lines may have admitted
    ``allowedTrainingMisses`` groups, within ``trainingMissBudget``, a field this rule no longer writes.
    ``miss_target`` does not move the line; it is only recorded."""
    good = sorted(float(s) for s, is_good in zip(scores, normal, strict=True) if is_good)
    defect_scores = {}
    for score, is_good, group in zip(scores, normal, groups, strict=True):
        if not is_good:
            defect_scores[group] = max(float(score), defect_scores.get(group, 0.))
    cutoff = None
    if good and defect_scores and review_share < 1:
        good_cut = good[int(len(good) * review_share)]
        candidate = max(.60, good_cut, round(max(defect_scores.values()) + .0001, 4))
        if candidate <= 1:
            cutoff = candidate
    return dict(cutoff=cutoff, trainingDefectGroups=len(defect_scores), allowedTrainingMisses=0,
                trainingMissTarget=miss_target, cutoffMethod="above_every_training_defect")
