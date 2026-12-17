"""Convert the product label store into each trainer's files.

The product store, read from ``getitune_adapter``, is a directory with
``annotations_{train,val,test}.json`` and ``images/<split>/<file>``. Boxes are COCO
``[x, y, width, height]`` and category ids start at 1. The recipe rows this module
also accepts are ``[path, [x1, y1, x2, y2, class], split]``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PIL import Image


def load_store(source):
    """Return classes and rows of (path, xyxy-class boxes, split)."""
    source = Path(source)
    classes = None
    rows = []
    for split in ("train", "val", "test"):
        path = source / f"annotations_{split}.json"
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        classes = [item["name"] for item in data["categories"]]
        boxes = {}
        for ann in data["annotations"]:
            x, y, w, h = ann["bbox"]
            boxes.setdefault(ann["image_id"], []).append(
                [x, y, x + w, y + h, ann["category_id"] - 1]
            )
        for image in data["images"]:
            rows.append((
                str(source / "images" / split / image["file_name"]),
                boxes.get(image["id"], []),
                split,
            ))
    if classes is None:
        raise FileNotFoundError(f"no annotations in {source}")
    return classes, rows


def write_coco(directory, classes, rows, link=True):
    """COCO JSON layout used by RF-DETR (train/valid/test)."""
    directory = Path(directory)
    mapping = {"train": "train", "val": "valid", "test": "test"}
    for split in mapping.values():
        (directory / split).mkdir(parents=True, exist_ok=True)
    grouped = {split: [] for split in mapping.values()}
    for path, boxes, split in rows:
        grouped[mapping[split]].append((path, boxes))
    for split, items in grouped.items():
        images, annotations = [], []
        for index, (path, boxes) in enumerate(items, start=1):
            with Image.open(path) as picture:
                width, height = picture.size
            name = f"{index}{Path(path).suffix or '.png'}"
            dest = directory / split / name
            if not dest.exists():
                if link:
                    os.symlink(Path(path).resolve(), dest)
                else:
                    dest.write_bytes(Path(path).read_bytes())
            images.append({"id": index, "file_name": name, "width": width, "height": height})
            for box in boxes:
                x1, y1, x2, y2, cls = box
                annotations.append({
                    "id": len(annotations) + 1,
                    "image_id": index,
                    "category_id": int(cls) + 1,
                    "bbox": [float(x1), float(y1), float(x2 - x1), float(y2 - y1)],
                    "area": float(max(0, x2 - x1) * max(0, y2 - y1)),
                    "iscrowd": 0,
                })
        payload = {
            "images": images,
            "annotations": annotations,
            "categories": [{"id": i + 1, "name": name} for i, name in enumerate(classes)],
        }
        (directory / split / "_annotations.coco.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
    return directory


def write_yolo(directory, classes, rows, link=True):
    """YOLO txt layout used by the D-FINE and RT-DETRv2 custom configs."""
    directory = Path(directory)
    for split in ("train", "val"):
        (directory / "images" / split).mkdir(parents=True, exist_ok=True)
        (directory / "labels" / split).mkdir(parents=True, exist_ok=True)
    for index, (path, boxes, split) in enumerate(rows):
        if split == "test":
            split = "val"
        with Image.open(path) as picture:
            width, height = picture.size
        name = f"{index}{Path(path).suffix or '.png'}"
        dest = directory / "images" / split / name
        if not dest.exists():
            if link:
                os.symlink(Path(path).resolve(), dest)
            else:
                dest.write_bytes(Path(path).read_bytes())
        lines = []
        for x1, y1, x2, y2, cls in boxes:
            cx = ((x1 + x2) / 2) / width
            cy = ((y1 + y2) / 2) / height
            bw = (x2 - x1) / width
            bh = (y2 - y1) / height
            lines.append(f"{int(cls)} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}\n")
        (directory / "labels" / split / f"{index}.txt").write_text("".join(lines), encoding="utf-8")
    return directory
