"""Copy-paste of labelled defects onto good photos, restricted to a part mask.

Mosaic is off. The caller passes it as False and this module refuses to invent one.
"""

from __future__ import annotations

import numpy as np
from PIL import Image


def defects(image, boxes):
    crops = []
    for x1, y1, x2, y2, cls in boxes:
        box = (int(x1), int(y1), int(x2), int(y2))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        crops.append((image.crop(box), cls, box[2] - box[0], box[3] - box[1]))
    return crops


def paste(good, crop, part_mask, rng):
    """Paste one defect crop inside the part mask. Returns the local xyxy box."""
    width, height = good.size
    cw, ch = crop.size
    if cw >= width or ch >= height:
        return None
    mask = np.asarray(part_mask.convert("L")) if part_mask is not None else None
    for _ in range(20):
        x = int(rng.integers(0, width - cw + 1))
        y = int(rng.integers(0, height - ch + 1))
        if mask is not None and mask[y:y + ch, x:x + cw].mean() < 128:
            continue
        good.paste(crop, (x, y))
        return [x, y, x + cw, y + ch]
    return None


def copy_paste(good, defect_image, defect_boxes, part_mask=None, seed=0, copies=1):
    """Return a new photo and boxes. Mosaic is not applied."""
    rng = np.random.default_rng(seed)
    canvas = good.convert("RGB").copy()
    boxes = []
    for crop, cls, *_ in defects(defect_image.convert("RGB"), defect_boxes):
        for _ in range(copies):
            placed = paste(canvas, crop, part_mask, rng)
            if placed is not None:
                boxes.append([*placed, cls])
    return canvas, boxes
