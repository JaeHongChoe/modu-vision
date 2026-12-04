"""Prepare server-only, nested photo cohorts for spatial validation. No test pixels are read."""

from collections import defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path
import random

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import find_objects, label


def candidates(root, source, *, heldout=False):
    if source == "visa":
        for r in csv.DictReader(
            (root / "split_csv/2cls_highshot.csv").open(encoding="utf-8")
        ):
            if r["split"] == ("test" if heldout else "train"):
                yield root / r["image"], root / r["mask"] if r["mask"] else None, (
                    r["object"],
                    r["label"],
                ), None
    elif source == "robot":
        folds = {}
        for f in range(4):
            for line in (
                (root / f"robot_folds/fold{f}_holdout.txt")
                .read_text(encoding="utf-8")
                .splitlines()
            ):
                folds[Path(line).name] = f
        for image in sorted((root / "robot/images").glob("*.jpg")):
            fold = folds[image.name]
            ann = root / "robot/labels" / (image.stem + ".txt")
            if (fold == 0) == heldout and ann.is_file():
                coords = [
                    list(map(float, line.split()))
                    for line in ann.read_text(encoding="utf-8").splitlines()
                ]
                if any(
                    min(x - w / 2, y - h / 2) < -1e-8
                    or max(x + w / 2, y + h / 2) > 1 + 1e-8
                    for _, x, y, w, h in coords
                ):
                    continue
                yield image, ann, bool(ann.stat().st_size), (
                    "val" if fold == 1 else "train"
                )
    else:
        for ann in sorted((root / "labelme").rglob("*.json")):
            d = json.loads(ann.read_text(encoding="utf-8-sig"))
            image = ann.parent / Path(d["imagePath"]).name
            if image.is_file() and any(
                s.get("shape_type") == "polygon" for s in d["shapes"]
            ):
                yield image, ann, "defect", None


def digest(image):
    with image.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def interleave(entries, rng):
    buckets = defaultdict(list)
    for row in entries:
        buckets[row[2]].append(row)
    keys = sorted(buckets)
    for key in keys:
        rng.shuffle(buckets[key])
    while any(buckets.values()):
        for key in keys:
            if buckets[key]:
                yield buckets[key].pop()


def prepare(data, project, source, size, seed, task):
    root = (
        data
        / {
            "visa": "public/visa",
            "robot": "private-b",
            "ceramic": "private-a",
        }[source]
    )
    v2 = project / "v2"
    v2.mkdir(parents=True, exist_ok=True)
    catalog = project.parent / f"{source}-catalog.json"
    if not catalog.exists():
        seen = set()
        entries = []
        for image, ann, bucket, split in candidates(root, source):
            key = digest(image)
            if key in seen:
                continue
            seen.add(key)
            # Reserve one fifth of ceramic photos for final evaluation; all three seeds share this boundary.
            if source == "ceramic" and int(key[:8], 16) % 5 == 0:
                continue
            entries.append([str(image), str(ann) if ann else None, bucket, split, key])
        catalog.write_text(json.dumps(entries), encoding="utf-8")
    entries = json.loads(catalog.read_text(encoding="utf-8"))
    entries = [
        (Path(p), Path(a) if a else None, tuple(k) if isinstance(k, list) else k, s, h)
        for p, a, k, s, h in entries
    ]
    rng = random.Random(seed)
    nval = max(1, round(0.2 * size))
    if source == "robot":
        rows = [
            (r, s)
            for s, n in (("train", size - nval), ("val", nval))
            for r in list(interleave([r for r in entries if r[3] == s], rng))[:n]
        ]
    else:
        ordered = list(interleave(entries, rng))[:size]
        # A stratified cyclic cohort must not assign e.g. only one category to validation.
        rng.shuffle(ordered)
        rows = [(r, "val" if i < nval else "train") for i, r in enumerate(ordered)]
    if len(rows) != size:
        raise ValueError("Insufficient unique photos")
    classes = ["background", "defect"] if task == "segmentation" else ["defect"]
    if source == "ceramic":
        classes = ["background"] + sorted(
            {
                s["label"]
                for (_, a, *_), split in rows
                if split == "train"
                for s in json.loads(a.read_text(encoding="utf-8-sig"))["shapes"]
                if s.get("shape_type") == "polygon"
            }
        )
    if source == "robot":
        import yaml

        classes = list(
            yaml.safe_load((root / "robot.yaml").read_text(encoding="utf-8"))["names"]
        )
        classes = [f"defect-{i+1}" for i in range(len(classes))]
    return classes, materialize(rows, v2, source, task, classes)


def materialize(rows, v2, source, task, classes):
    result = []
    for (image, ann, _, _, key), split in rows:
        dest = v2 / (key + image.suffix)
        if not dest.exists():
            os.link(image, dest)
        with Image.open(image) as im:
            w, h = im.size
        maskpath = v2 / (key + "-mask.png")
        if source == "robot":
            boxes = []
            for line in ann.read_text(encoding="utf-8").splitlines():
                cls, x, y, bw, bh = map(float, line.split())
                bounds = [
                    (x - bw / 2) * w,
                    (y - bh / 2) * h,
                    (x + bw / 2) * w,
                    (y + bh / 2) * h,
                ]
                if min(bounds) < -1e-5 or bounds[2] > w + 1e-5 or bounds[3] > h + 1e-5:
                    raise ValueError(
                        "Unexpected out-of-bounds annotation in qualified cohort"
                    )
                boxes.append([*bounds, int(cls)])
        else:
            if not maskpath.exists():
                if source == "ceramic":
                    mask = Image.new("L", (w, h))
                    draw = ImageDraw.Draw(mask)
                    for shape in json.loads(ann.read_text(encoding="utf-8-sig"))[
                        "shapes"
                    ]:
                        if shape.get("shape_type") == "polygon":
                            draw.polygon(
                                [tuple(p) for p in shape["points"]],
                                classes.index(shape["label"]),
                            )
                elif ann:
                    with Image.open(ann) as mask_raw:
                        mask = Image.fromarray(
                            (np.asarray(mask_raw.convert("L")) > 0).astype(np.uint8)
                        )
                else:
                    mask = Image.new("L", (w, h))
                mask.save(maskpath)
            if task == "detection":
                with Image.open(maskpath) as mask:
                    slices = find_objects(
                        label(np.asarray(mask) > 0, structure=np.ones((3, 3)))[0]
                    )
                boxes = [[x.start, y.start, x.stop, y.stop, 0] for y, x in slices]
        result.append(
            [
                str(dest),
                str(maskpath) if task == "segmentation" else boxes,
                split,
                key,
                key,
            ]
        )
    return result
