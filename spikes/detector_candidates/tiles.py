"""Tiled training data and tiled inference. MIT. Written here; SAHI is not imported.

Training tiles keep a defect tile when at least a quarter of the defect area remains,
and keep hard-negative tiles (empty of defects, ranked by gradient energy) up to one
third of the defect-tile count. Inference maps tile boxes back to the photo and merges
them with class-wise non-maximum suppression.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image


def windows(size, tile, overlap):
    if tile <= 0 or not 0 <= overlap < tile:
        raise ValueError("tile size and overlap are inconsistent")
    step = tile - overlap
    width, height = size
    nx = 1 + math.ceil(max(0, width - tile) / step)
    ny = 1 + math.ceil(max(0, height - tile) / step)
    for iy in range(ny):
        y = min(iy * step, max(0, height - tile))
        for ix in range(nx):
            x = min(ix * step, max(0, width - tile))
            yield x, y, min(x + tile, width), min(y + tile, height)


def clip_box(box, window, minimum_fraction=0.25):
    x1, y1, x2, y2, cls = box
    left, top, right, bottom = window
    a, b = max(x1, left), max(y1, top)
    c, d = min(x2, right), min(y2, bottom)
    if a >= c or b >= d:
        return None
    kept = (c - a) * (d - b)
    full = max(1e-9, (x2 - x1) * (y2 - y1))
    if kept < minimum_fraction * full:
        return None
    return [a - left, b - top, c - left, d - top, cls]


def texture(image, window):
    arr = np.asarray(image.crop(window).convert("L").resize((64, 64)), dtype=np.float32)
    return float(np.square(np.diff(arr, axis=1)).mean() + np.square(np.diff(arr, axis=0)).mean())


def training_tiles(image, boxes, tile, overlap, hard_negative_ratio=1 / 3):
    """Return (window, local boxes) for defect tiles and hard-negative tiles."""
    positives, empty = [], []
    for window in windows(image.size, tile, overlap):
        local = [clipped for box in boxes if (clipped := clip_box(box, window))]
        if local:
            positives.append((window, local))
        elif all(clip_box(box, window, minimum_fraction=0) is None for box in boxes):
            empty.append(window)
    empty.sort(key=lambda window: texture(image, window), reverse=True)
    keep = math.ceil(len(positives) * hard_negative_ratio) if positives else min(1, len(empty))
    return positives + [(window, []) for window in empty[:keep]]


def write_training_tiles(rows, directory, tile, overlap):
    """Write cropped tiles next to a row list the dataset writers accept."""
    directory = Path_safe(directory)
    written = []
    for index, (path, boxes, split) in enumerate(rows):
        if split != "train":
            written.append((path, boxes, split))
            continue
        with Image.open(path) as image:
            image = image.convert("RGB")
            for j, (window, local) in enumerate(training_tiles(image, boxes, tile, overlap)):
                dest = directory / f"tile-{index}-{j}.png"
                image.crop(window).save(dest)
                written.append((str(dest), local, split))
    return written


def Path_safe(directory):
    from pathlib import Path
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    left, top = max(ax1, bx1), max(ay1, by1)
    right, bottom = min(ax2, bx2), min(ay2, by2)
    inter = max(0, right - left) * max(0, bottom - top)
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union else 0.0


def merge_boxes(boxes, iou_threshold=0.5):
    """Class-wise greedy NMS. Each box is x1, y1, x2, y2, class, score."""
    ordered = sorted(boxes, key=lambda box: box[5], reverse=True)
    kept = []
    used = [False] * len(ordered)
    for i, box in enumerate(ordered):
        if used[i]:
            continue
        kept.append(box)
        for j in range(i + 1, len(ordered)):
            other = ordered[j]
            if not used[j] and other[4] == box[4] and iou(box[:4], other[:4]) >= iou_threshold:
                used[j] = True
    return kept


def tiled_infer(image, predict, tile, overlap, iou_threshold=0.5):
    """Run ``predict(crop) -> boxes`` on each window and merge in photo coordinates.

    ``predict`` returns x1, y1, x2, y2, class, score in crop coordinates.
    """
    collected = []
    for left, top, right, bottom in windows(image.size, tile, overlap):
        for x1, y1, x2, y2, cls, score in predict(image.crop((left, top, right, bottom))):
            collected.append([x1 + left, y1 + top, x2 + left, y2 + top, cls, score])
    return merge_boxes(collected, iou_threshold)
