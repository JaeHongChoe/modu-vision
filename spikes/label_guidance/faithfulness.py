"""Peak-in-region experiment. Print aggregate counts only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from backend.engine.class_activation import camera_map
from backend.engine.getitune_runtime import Classifier


def fit(root, rows, task, classes, epochs, seed=472):
    root.mkdir(parents=True, exist_ok=True)
    size = 416 if task == "detection" else 224
    recipe = dict(rows=rows, task=task, classes=classes, epochs=epochs, batch=8,
                  pretrained=False, device="cuda:0", preset="fast", input_size=size,
                  advanced=dict(seed=seed, inputSize=size),
                  normal_classes=["ok"] if task == "classification" else [])
    path = root / "getitune-input.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    runner = Path(__file__).resolve().parents[2] / "backend/engine/getitune_fit.py"
    with (root / "fit.log").open("w", encoding="utf-8") as log:
        subprocess.run([os.environ["MODU_GETITUNE_PYTHON"], "-I", "-u", str(runner), str(path)],
                       stdout=log, stderr=subprocess.STDOUT, check=True, timeout=1800)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def synthetic(root):
    photos = root / "synthetic"
    photos.mkdir(exist_ok=True)
    rng = np.random.default_rng(20261202)
    rows, regions = [], []
    for index in range(240):
        ng = index % 2 == 0
        split = "train" if index < 160 else "val" if index < 192 else "test"
        image = Image.fromarray(rng.integers(32, 125, (224, 224, 3), dtype=np.uint8))
        mask = Image.new("1", image.size)
        if ng:
            x, y = rng.integers(16, 162, size=2).tolist()
            bounds = (x, y, x + 45, y + 45)
            ImageDraw.Draw(image).rectangle(bounds, fill=(235, 26, 32))
            ImageDraw.Draw(mask).rectangle(bounds, fill=1)
        path = photos / f"{index}.png"
        image.save(path)
        rows.append([str(path), "ng" if ng else "ok", split])
        if ng and split == "test":
            regions.append((path, mask))
    return rows, regions


def ceramic(data):
    images = {".jpg", ".jpeg", ".png", ".bmp"}
    located = {}
    for info in sorted((data / "labelme").rglob("*.json")):
        record = json.loads(info.read_text(encoding="utf-8-sig"))
        if not record.get("shapes"):
            continue
        path = info.with_name(Path(record.get("imagePath") or info.with_suffix(".jpg").name).name)
        if not path.is_file():
            continue
        key = digest(path)
        if key in located:
            continue
        with Image.open(path) as image:
            if image.size != (record.get("imageWidth"), record.get("imageHeight")) or image.getexif().get(274, 1) != 1:
                continue
            mask = Image.new("1", image.size)
        draw = ImageDraw.Draw(mask)
        for shape in record["shapes"]:
            points = [tuple(point) for point in shape["points"]]
            if shape["shape_type"] == "polygon" and len(points) >= 3:
                draw.polygon(points, fill=1)
            elif shape["shape_type"] == "rectangle" and len(points) == 2:
                (x1, y1), (x2, y2) = points
                draw.rectangle((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), fill=1)
        if mask.getbbox():
            # The peak uses nearest grid-cell centers after full-photo resizing.
            located[key] = (path, mask.resize((512, 512), Image.Resampling.NEAREST))
    rng = np.random.default_rng(20261202)
    rows = []
    for label in ("ng", "ok"):
        unique = {}
        for path in sorted((data / "classification" / label).rglob("*")):
            if path.suffix.lower() in images:
                key = digest(path)
                if key not in located:
                    unique.setdefault(key, path)
        paths = list(unique.values())
        rng.shuffle(paths)
        rows.extend([str(p), label, "val" if i < max(2, len(paths) // 5) else "train"]
                    for i, p in enumerate(paths))
    return rows, list(located.values())


def evaluate(model, regions):
    summary = dict(total=len(regions), predictedDefect=0, predictedMapHits=0,
                   targetDefectMapHits=0, missingPredictedMaps=0, missingTargetMaps=0,
                   meanRegionFraction=0.0)
    for path, mask in regions:
        summary["meanRegionFraction"] += (mask.width * mask.height - mask.histogram()[0]) / (mask.width * mask.height)
        with Image.open(path) as image:
            prediction, _ = model.predict(ImageOps.exif_transpose(image))
            _, predicted_grid = camera_map(model, image, prediction)
            _, target_grid = camera_map(model, image, "ng")
        summary["predictedDefect"] += prediction == "ng"
        for grid, metric, missing in [(predicted_grid, "predictedMapHits", "missingPredictedMaps"),
                                      (target_grid, "targetDefectMapHits", "missingTargetMaps")]:
            if grid is None:
                summary[missing] += 1
                continue
            y, x = np.unravel_index(grid.argmax(), grid.shape)
            summary[metric] += bool(mask.getpixel((int((x + .5) * mask.width / grid.shape[1]),
                                                   int((y + .5) * mask.height / grid.shape[0]))))
    if regions:
        summary["meanRegionFraction"] /= len(regions)
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("ceramic", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    for name, epochs in [("synthetic", 12), ("ceramic", 8)]:
        rows, regions = synthetic(work) if name == "synthetic" else ceramic(args.ceramic.resolve())
        root = work / ("model-" + name)
        if not (root / "classifier-cam.onnx").exists():
            fit(root, rows, "classification", ["ng", "ok"], epochs)
        print(name, len(rows), evaluate(Classifier(root), regions), flush=True)


if __name__ == "__main__":
    main()
