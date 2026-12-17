"""Product result contract for a detection comparison cell.

A photo hit is a defect photo with at least one same-class box at IoU 0.5.
Object recall is one-to-one same-class matches over ground-truth boxes.
False boxes are predictions that match no remaining ground-truth box.
"""

from __future__ import annotations


def iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    left, top = max(ax1, bx1), max(ay1, by1)
    right, bottom = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, right - left) * max(0.0, bottom - top)
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union else 0.0


def match(predictions, truth, threshold=0.5):
    """Greedy score-ordered one-to-one match. Returns hits and false-box count."""
    ordered = sorted(predictions, key=lambda box: box[5], reverse=True)
    used = [False] * len(truth)
    hits = 0
    for pred in ordered:
        best, best_iou = None, threshold
        for index, box in enumerate(truth):
            if used[index] or int(box[4]) != int(pred[4]):
                continue
            score = iou(pred[:4], box[:4])
            if score >= best_iou:
                best, best_iou = index, score
        if best is None:
            continue
        used[best] = True
        hits += 1
    return hits, len(ordered) - hits


def summarise(photos):
    """``photos`` is a list of (predictions, truth). Truth boxes have no score."""
    defect_photos = 0
    hit_photos = 0
    objects = 0
    found = 0
    false_boxes = 0
    for predictions, truth in photos:
        hits, false = match(predictions, truth)
        if truth:
            defect_photos += 1
            objects += len(truth)
            found += hits
            if hits:
                hit_photos += 1
        false_boxes += false
    return {
        "photos": len(photos),
        "defect_photos": defect_photos,
        "photo_hits": hit_photos,
        "photo_hit_rate": (hit_photos / defect_photos) if defect_photos else None,
        "objects": objects,
        "object_hits": found,
        "object_recall": (found / objects) if objects else None,
        "false_boxes": false_boxes,
    }
