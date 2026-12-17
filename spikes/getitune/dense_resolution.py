"""Measure a hypothetical integer-pixel box oracle on training-derived validation."""

import argparse
import json
import math
import os
from collections import Counter
from itertools import product
from pathlib import Path

from PIL import Image

from backend.engine.getitune_adapter import detection_input_policy
from spikes.getitune.dense_cohorts import prepare
from backend.api.v2.detection import training_geometry


def pixel_iou(box):
    """Best IoU if all corners must lie on pixel boundaries."""
    x, y, r, b = box
    area = (r - x) * (b - y)
    best = 0.0
    choices = [(math.floor(v), math.ceil(v)) for v in box]
    for l, t, right, bottom in product(*choices):
        if right <= l or bottom <= t:
            continue
        intersection = max(0.0, min(right, r) - max(l, x)) * max(
            0.0, min(bottom, b) - max(t, y)
        )
        best = max(
            best, intersection / (area + (right - l) * (bottom - t) - intersection)
        )
    return best


def cell(data, scratch, source, size, seed):
    _, rows = prepare(
        data, scratch / f"{source}-{size}-{seed}", source, size, seed, "detection"
    )
    return measure_rows(rows, source, size, seed)


def measure_rows(rows, source, size, seed):
    photos = []
    validation = []
    for path, boxes, split, *_ in rows:
        with Image.open(path) as im:
            w, h = im.size
        if split == "train":
            photos.append(
                dict(
                    split=split,
                    width=w,
                    height=h,
                    boxes=[dict(x=x, y=y, w=r - x, h=b - y) for x, y, r, b, _ in boxes],
                )
            )
        else:
            validation.append((w, h, boxes))
    policy = detection_input_policy(training_geometry(photos), "cuda:0")
    counts = {}
    for input_size in sorted({416, 640, 960, policy["inputSize"]}):
        bins = Counter()
        for w, h, boxes in validation:
            scale = input_size / max(w, h)
            for x, y, r, b, _ in boxes:
                edge = min(r - x, b - y) * scale
                bucket = next((k for k in [4, 8, 16] if edge < k), "larger")
                bins[f"total_{bucket}"] += 1
                if pixel_iou([v * scale for v in (x, y, r, b)]) < 0.5:
                    bins[f"lost_{bucket}"] += 1
        counts[input_size] = bins
    return dict(
        source=source,
        size=size,
        seed=seed,
        defaultInput=policy["inputSize"],
        oracle=counts,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--pitting-data", type=Path)
    parser.add_argument(
        "--private-b-source",
        required=True,
        help="Input source identifier for private-b",
    )
    args = parser.parse_args()
    scratch = Path(os.environ["TMPDIR"]) / "resolution"
    for source in (args.private_b_source, "visa"):
        for size in (
            [50, 100] if source == args.private_b_source else [50, 100, 300, 1000]
        ):
            for seed in (41, 42, 43):
                record = cell(args.data, scratch, source, size, seed)
                record["source"] = "visa" if source == "visa" else "private-b"
                print(json.dumps(record), flush=True)
    if args.pitting_data:
        from spikes.getitune.dense_pitting import make
        for size in (50, 100, 300):
            for seed in (41, 42, 43):
                rows = make(args.pitting_data, scratch / f"pitting-{size}-{seed}", size, seed)
                print(json.dumps(measure_rows(rows, "pitting", size, seed)), flush=True)
