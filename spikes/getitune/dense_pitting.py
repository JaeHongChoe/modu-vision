"""Construct a public grouped detection cohort from the publisher's annotated photos."""

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import random

from PIL import Image
from spikes.getitune.dense_cohorts import digest
from spikes.getitune.dense_grid import trial


def partitions(data):
    rows = json.loads((data / "image_data.json").read_text())["images"]
    parent = {}

    def group(key):
        parent.setdefault(key, key)
        while parent[key] != key:
            key = parent[key]
        return key

    for row in rows:
        ids = row["wear_dev"] or ["type-1"]
        for member in ids:
            parent[group(member)] = group(ids[0])
    result = defaultdict(list)
    for row in rows:
        if row["annotations"]:
            result[group((row["wear_dev"] or ["type-1"])[0])].append(row)
    return [result[key] for key in sorted(result)]


def fixed_groups(data):
    groups = partitions(data)
    random.Random(20261203).shuffle(groups)
    return groups


def materialize_entry(data, directory, entry, split):
    image = data / "data" / entry["filename"]
    key = digest(image)
    path = directory / (key + image.suffix)
    if not path.exists():
        os.link(image, path)
    boxes = []
    with Image.open(path) as im:
        w, h = im.size
    doc = json.loads((data / "label" / entry["annotations"]).read_text())
    for shape in doc["shapes"]:
        if shape["label"].strip().lower() != "pitting":
            continue
        xx, yy = zip(*shape["points"])
        box = [
            max(0, min(xx)),
            max(0, min(yy)),
            min(w, max(xx)),
            min(h, max(yy)),
            0,
        ]
        if box[0] < box[2] and box[1] < box[3]:
            boxes.append(box)
    return [str(path), boxes, split, key, key]



def heldout(data, directory):
    directory.mkdir(parents=True, exist_ok=True)
    return [materialize_entry(data, directory, entry, "val")
            for group in fixed_groups(data)[:2] for entry in group]


def make(data, project, size, seed):
    groups = fixed_groups(data)[2:]  # Reserve the first two whole groups for final evaluation.
    rng = random.Random(seed)
    rng.shuffle(groups)
    val, train = [], []
    for g in groups:
        (val if len(val) < size // 5 else train).extend(g)
    if len(train) < size - size // 5 or len(val) < size // 5:
        return None
    directory = project / "v2"
    directory.mkdir(parents=True, exist_ok=True)
    result = []
    for split, pool, count in [
        ("train", train, size - size // 5),
        ("val", val, size // 5),
    ]:
        for entry in rng.sample(pool, count):
            result.append(materialize_entry(data, directory, entry, split))
    if len(set(r[3] for r in result)) != len(result):
        raise ValueError("Byte duplicates in public cohort")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--variants", nargs="+", default=[
        "pretrained", "native", "large", "backbone", "long", "balanced", "no_mosaic"
    ])
    args = parser.parse_args()
    for size in (50, 100, 300, 1000):
        for seed in (41, 42, 43):
            project = (
                Path(os.environ["TMPDIR"])
                / "dense-grid"
                / f"pitting-detection-{size}-{seed}"
            )
            rows = make(args.data, project, size, seed)
            if rows is None:
                print("unavailable", size, seed, flush=True)
                continue
            print(
                "pitting",
                size,
                seed,
                "positive validation photos",
                sum(bool(r[1]) and r[2] == "val" for r in rows),
                flush=True,
            )
            if not args.inspect:
                for variant in args.variants:
                    print(variant, trial(project, rows, ["pitting"], "detection", variant, seed),
                          flush=True)
