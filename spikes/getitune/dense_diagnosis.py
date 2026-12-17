"""Report anonymous validation counts from a finished dense-grid checkpoint."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np
from PIL import Image

from backend.engine.getitune_detection import Detector
from backend.engine.getitune_portable import iou
from backend.engine.segmentation_geometry import components, run_mask, tile_geometry
from backend.engine.segmentation_runtime import compare, Segmenter


def truth_regions(label, classes, segment):
    if segment:
        with Image.open(label) as mask:
            return components(np.asarray(mask), classes)[1]
    return [dict(cls=classes[k], x=x, y=y, w=r - x, h=b - y) for x, y, r, b, k in label]


def matched_boxes(truth, predictions):
    found = {}
    for box in predictions:
        candidates = [
            i
            for i, target in enumerate(truth)
            if i not in found and target["cls"] == box["cls"]
        ]
        if not candidates:
            continue

        def corners(r):
            return [r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"]]

        overlaps = iou(
            np.array(corners(box)), np.array([corners(truth[i]) for i in candidates])
        )
        if overlaps.max() >= 0.5:
            found[candidates[int(overlaps.argmax())]] = box["confidence"]
    return found


def diagnose(root):
    recipe = json.loads((root / "getitune-input.json").read_text())
    segment = recipe["task"] == "segmentation"
    classes = recipe["classes"]
    runtime = (
        Segmenter(root)
        if segment
        else Detector(dict(models_dir=root.parent), root.name)
    )
    meta = runtime.meta
    train = Counter()
    for _, label, split, *_ in recipe["rows"]:
        if split == "train":
            train.update(r["cls"] for r in truth_regions(label, classes, segment))
    photos = []
    strata = defaultdict(Counter)
    for path, label, split, *_ in recipe["rows"]:
        if split != "val":
            continue
        truth = truth_regions(label, classes, segment)
        with Image.open(path) as im:
            w, h = im.size
            if segment:
                pred, conf = runtime.run(im)
                with Image.open(label) as mask:
                    result = compare(np.asarray(mask), pred, classes, conf)
                scores = {
                    i: 1.0
                    for i, r in enumerate(truth)
                    if r not in result["missedRegions"]
                }
                if result["missedRegions"]:
                    weak, weak_conf = run_mask(runtime.session, meta, im, background_cutoff=.1)
                    with Image.open(label) as mask:
                        relaxed = compare(np.asarray(mask), weak, classes, weak_conf)
                    for i, region in enumerate(truth):
                        if i not in scores and region not in relaxed["missedRegions"]:
                            scores[i] = 0.0
                peak = result["score"]
                tile, _ = tile_geometry(meta, im.size)
                false = len(result["falseRegions"])
            else:
                boxes = runtime.predict(im)
                scores = matched_boxes(truth, boxes)
                peak = max((b["confidence"] for b in boxes), default=0.0)
                tile = meta.get("tileSize")
                false = sum(b["confidence"] > meta["confidence"] for b in boxes) - sum(
                    s > meta["confidence"] for s in scores.values()
                )
        iw, ih = meta["input_size"]
        cw, ch = (min(w, tile), min(h, tile)) if tile else (w, h)
        sx, sy = iw / cw, ih / ch
        if not segment:
            sx = sy = min(sx, sy)
        shown = 0.0 if segment else meta["confidence"]
        for i, r in enumerate(truth):
            edge = min(r["w"] * sx, r["h"] * sy)
            freq = train[r["cls"]]
            keys = [
                "short_px/"
                + (
                    "<4"
                    if edge < 4
                    else "4-8"
                    if edge < 8
                    else "8-16"
                    if edge < 16
                    else "16+"
                ),
                "train_objects/"
                + ("<10" if freq < 10 else "10-49" if freq < 50 else "50+"),
                "source_long_px/"
                + (
                    "<1024"
                    if max(w, h) < 1024
                    else "1024-2047"
                    if max(w, h) < 2048
                    else "2048+"
                ),
            ]
            for key in keys:
                strata[key][
                    "shown"
                    if scores.get(i, 0.0) > shown
                    else "below"
                    if i in scores
                    else "absent"
                ] += 1
        photos.append(
            (bool(truth), peak, max(scores.values(), default=0.0) > shown, false)
        )
    threshold = min((p for defective, p, _, _ in photos if defective), default=None)
    return dict(
        threshold=threshold,
        defects=sum(d for d, *_ in photos),
        good=sum(not d for d, *_ in photos),
        goodSaved=sum(not d and p < threshold for d, p, _, _ in photos)
        if threshold is not None
        else None,
        sent=sum(d and p >= threshold for d, p, _, _ in photos)
        if threshold is not None
        else None,
        located=sum(hit for _, _, hit, _ in photos),
        false=sum(fp for *_, fp in photos),
        strata=strata,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    print(json.dumps(diagnose(args.model)))
