"""Class-aware one-to-one rotated pointing and IoU matches, descending score with ties."""
from collections import defaultdict

import cv2
import numpy as np

from .oriented_geometry import RotatedBox, angle_error, rotated_iou


def summarize(rows, classes, budgets=(1,3,5,10)):
    scores = defaultdict(list)
    total = 0
    for photo, (annotations, boxes) in enumerate(rows):
        truth = [(RotatedBox(**a["rotated"]), classes[a["category_id"]-1]) for a in annotations]
        total += len(truth)
        for b in boxes:
            pred = RotatedBox(**b["rotated"])
            matches = []
            for j,(target,cls) in enumerate(truth):
                if cls != b["cls"]:
                    continue
                overlap = rotated_iou(pred,target)
                inside = cv2.pointPolygonTest(target.corners().astype(np.float32),(pred.cx,pred.cy),False)>=0
                if inside or overlap >= .1:
                    error = angle_error(pred.angle,target.angle) if target.width>1.05*target.height else None
                    matches.append((overlap,(photo,j),error))
            scores[b["confidence"]].append(sorted(matches,reverse=True))
    pointed, strict, overlaps, errors = set(),set(),[],[]
    false = 0
    # Record counts at score ties. Compute distributions only at requested budgets.
    records = [(None,0,0,0,0)]
    strict_records = [(None, 0, 0)]
    candidates_seen = 0
    for score,group in sorted(scores.items(), reverse=True):
        for candidates in group:
            for overlap,key,error in candidates:
                if key not in pointed:
                    pointed.add(key)
                    overlaps.append(overlap)
                    if error is not None:
                        errors.append(error)
                    break
            else:
                false += 1
            take_strict(candidates, strict)
        candidates_seen += len(group)
        strict_records.append((score, candidates_seen - len(strict), len(strict)))
        records.append((score,false,len(pointed),len(strict),len(errors)))
    metrics = []
    for budget in budgets:
        threshold, fp, hits, tight, axes = next(row for row in reversed(records) if row[1] <= budget*len(rows))
        strict_threshold, strict_fp, strict_hits = next(
            row for row in reversed(strict_records) if row[1] <= budget * len(rows)
        )
        metrics.append(dict(budget=budget,strictIou50Recall=strict_hits/total if total else None,
                            strictFalsePerPhoto=strict_fp/max(1,len(rows)),strictThreshold=strict_threshold,threshold=threshold,falsePerPhoto=fp/max(1,len(rows)),
                            pointingRecall=hits/total if total else None,iou50Recall=tight/total if total else None,
                            matched=hits,meanRotatedIoU=float(np.mean(overlaps[:hits])) if hits else None,
                            angleCount=axes,angleMedian=float(np.median(errors[:axes])) if axes else None,
                            angleP90=float(np.percentile(errors[:axes],90)) if axes else None))
    return dict(photos=len(rows),truthBoxes=total,budgets=metrics)

def take_strict(candidates, strict):
    """The strict IoU50 column, independent of the more lenient pointing matches."""
    for overlap, key, _ in candidates:
        if overlap >= .5 and key not in strict:
            strict.add(key)
            return key
    return None


def strict_matches(labels, boxes, visible=None):
    """One photo at a fixed cutoff instead of a false-positive budget."""
    targets = [RotatedBox(**a["rotated"]) for a in labels]
    strict, matches = set(), {}
    for j in sorted(range(len(boxes)), key=lambda k: -boxes[k]["confidence"]):
        box = boxes[j]
        pred = RotatedBox(**box["rotated"])
        candidates = [(rotated_iou(pred, target), i, None) for i, target in enumerate(targets)
                      if labels[i]["cls"] == box["cls"] and (visible is None or visible(i, j))]
        index = take_strict(sorted(candidates, reverse=True), strict)
        if index is not None:
            matches[j] = index
    return matches
