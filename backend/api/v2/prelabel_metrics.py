"""Score policies for human review, measured on the model's frozen validation split."""

from collections import defaultdict
from math import ceil
from statistics import median

BUDGETS = (1, 3, 5, 10)
MIN_PHOTOS = 20
MIN_DEFECT_PHOTOS = 5


def xyxy(box):
    return box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"]


def overlap(a, b):
    left, top, right, bottom = a
    x, y, r, d = b
    area = (right - left) * (bottom - top)
    common = max(0, min(right, r) - max(left, x)) * max(0, min(bottom, d) - max(top, y))
    if not common:
        return 0.0, False
    iou = common / (area + (r - x) * (d - y) - common)
    points = x <= (left + right) / 2 <= r and y <= (top + bottom) / 2 <= d
    return iou, iou >= 0.1 or common >= area / 2 or points


def calibrate(rows):
    """Sweep distinct scores, consuming ties together. A null threshold selects no boxes."""
    photos = len(rows)
    positive = sum(bool(truth) for truth, _, _ in rows)
    total = sum(len(truth) for truth, _, _ in rows)
    result = dict(validationPhotos=photos, defectivePhotos=positive, truthBoxes=total, budgets=[])
    if photos < MIN_PHOTOS or positive < MIN_DEFECT_PHOTOS:
        return dict(result, status="insufficient_validation",
                    minimumPhotos=MIN_PHOTOS, minimumDefectivePhotos=MIN_DEFECT_PHOTOS)
    scores = defaultdict(list)
    for index, (truth, predictions, _) in enumerate(rows):
        for box in predictions:
            matches = [overlap(xyxy(box), target[:4]) for target in truth]
            pointing = [n for n, (_, yes) in enumerate(matches) if yes]
            strict = sorted(((-iou, n) for n, (iou, _) in enumerate(matches) if iou >= 0.5))
            scores[box["confidence"]].append((index, pointing, strict))

    counts = [0] * photos
    points = [set() for _ in rows]
    matched = [set() for _ in rows]
    false = found = strict_found = 0
    thresholds = iter(BUDGETS)
    budget = next(thresholds)

    def metrics(threshold):
        ordered = sorted(counts)
        return dict(threshold=threshold, falsePerPhoto=false / photos,
                    pointingRecall=found / total, iou50Recall=strict_found / total,
                    medianProposals=median(counts), p90Proposals=ordered[ceil(.9 * photos) - 1],
                    truncatedPhotos=sum(cap is not None and cap >= threshold for _, _, cap in rows)
                    if threshold is not None else 0)

    last_score = None
    for score in sorted(scores, reverse=True):
        same_score = scores[score]
        additional_false = sum(not pointing for _, pointing, _ in same_score)
        while (false + additional_false) / photos > budget:
            result["budgets"].append(dict(metrics(last_score), budget=budget))
            budget = next(thresholds, None)
            if budget is None:
                return dict(result, status="ready")
        false += additional_false
        for index, pointing, strict in same_score:
            counts[index] += 1
            new = set(pointing) - points[index]
            found += len(new)
            points[index].update(new)
            for _, target in strict:
                if target not in matched[index]:
                    matched[index].add(target)
                    strict_found += 1
                    break
        last_score = score
    for remaining in (budget, *thresholds):
        result["budgets"].append(dict(metrics(last_score), budget=remaining))
    return dict(result, status="ready")
