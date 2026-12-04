"""Run the product adapter on server-only YOLO splits and cache portable predictions."""

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import statistics
import threading
import time

import onnxruntime as ort
from PIL import Image
import yaml

from backend.engine.getitune_adapter import detection_input_size, train
from backend.engine.getitune_portable import detect

APS_STEM = re.compile(r"(\d{8})_(\d+)_(\d+)")


@dataclass
class Photo:
    path: Path
    group: str
    width: int
    height: int
    boxes: list
    digest: str


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def photos(folder, robot_groups=None):
    rows = {}
    for path in sorted((folder / "images").iterdir()):
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}:
            continue
        with Image.open(path) as image:
            width, height = image.size
            if image.getexif().get(274, 1) not in (1, None):
                raise ValueError("Unexpected EXIF orientation")
        label = folder / "labels" / f"{path.stem}.txt"
        boxes = []
        if not label.is_file():
            raise ValueError("YOLO annotation file is missing")
        for line in label.read_text(encoding="utf-8").splitlines():
            cls, cx, cy, w, h = map(float, line.split())
            if cls != int(cls) or not 0 <= cls < 11 or w <= 0 or h <= 0:
                raise ValueError("Invalid YOLO annotation")
            x1, y1 = max(0, (cx - w/2)*width), max(0, (cy - h/2)*height)
            x2, y2 = min(width, (cx + w/2)*width), min(height, (cy + h/2)*height)
            if not x1 < x2 or not y1 < y2:
                raise ValueError("YOLO annotation is outside the photo")
            boxes.append([x1, y1, x2, y2, int(cls)])
        if robot_groups is not None:
            group = robot_groups[path.stem]["bar_cd"]
        else:
            match = APS_STEM.fullmatch(path.stem)
            if match is None:
                raise ValueError("APS filename has no date/barcode grouping")
            group = match.group(2)
        if path.stem in rows:
            raise ValueError("Duplicate photo stem")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        rows[path.stem] = Photo(path, group, width, height, boxes, digest)
    return rows


def manifest(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    keys = [Path(line).stem for line in lines if line.strip()]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate stem in split manifest")
    return set(keys)


def split_data(data, domain):
    if domain == "aps":
        splits = {key: list(photos(data / domain / key).values()) for key in ("train", "val", "test")}
        yield "aps", splits["train"], splits["val"], {"val": splits["val"], "test": splits["test"]}
        return

    rows = photos(data / "robot", read_json(data / "robot/meta.json"))
    seen = set()
    seen_groups = set()
    for fold in range(4):
        base = data / "robot_folds" / f"fold{fold}_"
        holdout = manifest(Path(f"{base}holdout.txt"))
        training = manifest(Path(f"{base}train.txt"))
        groups = {rows[key].group for key in holdout}
        if (seen & holdout or seen_groups & groups or training != rows.keys() - holdout
                or groups & {rows[key].group for key in training}):
            raise ValueError("Robot folds are not disjoint by part")
        seen.update(holdout)
        seen_groups.update(groups)
        fitted = [rows[key] for key in sorted(training)]
        # Keep the supplied training set. Select checkpoints on a training-part subset,
        # without using this fold's holdout. This is training monitoring, not validation.
        monitor_group = min({row.group for row in fitted})
        yield f"fold{fold}", fitted, [row for row in fitted if row.group == monitor_group], {
            f"fold{fold}": [rows[key] for key in sorted(holdout)]}
    if seen != rows.keys():
        raise ValueError("Incomplete robot OOF coverage")


def coco_rows(rows, classes):
    images = []
    annotations = []
    for index, row in enumerate(rows):
        name = f"{index}{row.path.suffix}"
        images.append(dict(id=index, width=row.width, height=row.height, file_name=name,
                           photoId=str(index), originalName=name))
        for x1, y1, x2, y2, category in row.boxes:
            annotations.append(dict(image_id=index, bbox=[x1, y1, x2-x1, y2-y1],
                                    category_id=1 if len(classes) == 1 else category+1))
    return dict(images=images, annotations=annotations, categories=[dict(name=c) for c in classes])


def write_coco(folder, split, rows, coco):
    directory = folder / "images" / split
    directory.mkdir(parents=True, exist_ok=True)
    for photo, entry in zip(rows, coco["images"], strict=True):
        path = directory / entry["file_name"]
        if path.is_symlink():
            if path.resolve() != photo.path:
                raise ValueError("Existing run directory uses a different photo manifest")
        else:
            path.symlink_to(photo.path)
    save_json(folder / f"annotations_{split}.json", coco)


class Progress:
    def on_training_start(self, details):
        print(details, flush=True)

    def on_step_end(self, batch, count, loss, epoch):
        if batch == 0 or batch + 1 == count:
            print(f"epoch={epoch+1} step={batch+1}/{count} loss={loss:.4f}", flush=True)


def describe(rows, size):
    scales = [size / max(row.width, row.height) for row in rows]
    area_edges = [(max(0, (x2-x1)*(y2-y1)))**.5 for row in rows for x1,y1,x2,y2,_ in row.boxes]
    short_edges = [min(x2-x1, y2-y1)*scale for row,scale in zip(rows,scales,strict=True)
                   for x1,y1,x2,y2,_ in row.boxes]
    return dict(photos=len(rows), groups=len({row.group for row in rows}), boxes=len(area_edges),
                clean=sum(not row.boxes for row in rows), dimensions=Counter(
                    f"{row.width}×{row.height}" for row in rows).most_common(8),
                long_edge_median=statistics.median(max(row.width, row.height) for row in rows),
                stored_area_edge_lt16=sum(edge < 16 for edge in area_edges),
                input_area_edge_lt16=sum((x2-x1)*(y2-y1)*scale**2 < 256
                    for row,scale in zip(rows,scales,strict=True) for x1,y1,x2,y2,_ in row.boxes),
                input_short_edge_lt4=sum(edge < 4 for edge in short_edges),
                input_short_edge_median=statistics.median(short_edges))


def predict(root, targets):
    meta = read_json(root / "model_meta.json")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(root / "detector.onnx"), options, providers=["CPUExecutionProvider"])
    for split, rows in targets.items():
        out = root / f"pred-{split}.json"
        if out.exists():
            continue
        evidence = []
        seconds = []
        for row in rows:
            with Image.open(row.path) as image:
                start = time.monotonic()
                predictions, overflow = detect(session, meta, image, minimum_score=.001)
                seconds.append(time.monotonic() - start)
            evidence.append(dict(group=row.group, size=[row.width, row.height],
                truth=[box[:4] for box in row.boxes], overflow=overflow,
                predictions=[[p["x"], p["y"], p["x"]+p["w"], p["y"]+p["h"], p["confidence"]]
                             for p in predictions]))
        save_json(root / f"latency-{split}.json", seconds)
        save_json(out, evidence)


def run(args):
    if args.output.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Use a server-only run directory outside the repository")
    names = yaml.safe_load((args.data / f"{args.domain}.yaml").read_text(encoding="utf-8"))["names"]
    classes = ["defect"] if args.classes == 1 else [names[i] for i in range(11)]
    for split, training, monitor, targets in split_data(args.data, args.domain):
        if args.fold and split != args.fold:
            continue
        root = args.output / split
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        source = root / "source"
        if (args.tile or args.reserve_monitor) and args.domain == "robot":
            monitoring = {row.digest for row in monitor}
            training = [row for row in training if row.digest not in monitoring]
        training_coco = coco_rows(training, classes)
        size = args.size or detection_input_size(training_coco, "cuda:0")
        hashes = {row.digest for row in training}
        config = dict(model=args.model, classes=classes, size=size,
                      epochs=args.epochs, batch=args.batch, pretrained=True)
        advanced = dict(model=args.model)
        if args.tile:
            advanced.update(tileSize=args.tile, tileOverlap=args.overlap)
            config.update(advanced)
        if args.reserve_monitor:
            config["reserveMonitor"] = True
        configuration = root / "run-config.json"
        if configuration.exists() and read_json(configuration) != config:
            raise ValueError("Existing run directory has a different training configuration")
        spec = dict(task="detection", preset="precise", dataset_path=str(source),
                    output_dir=str(root), device="cuda:0", config_overrides=dict(input_size=size, epochs=args.epochs,
                        batch_size=args.batch, pretrained=True, device="cuda:0",
                        advanced=advanced))
        stats = dict(size=size, train=describe(training, size),
                     targets={key: describe(rows, size) for key, rows in targets.items()},
                     exact_train_overlaps={key: sum(r.digest in hashes for r in rows)
                                           for key, rows in targets.items()})
        save_json(root / "data-summary.json", stats)
        print(split, stats, flush=True)
        if args.inspect:
            continue
        write_coco(source, "train", training, training_coco)
        write_coco(source, "val", monitor, coco_rows(monitor, classes))
        if not (root / "model_meta.json").exists():
            save_json(configuration, config)
            begin = time.monotonic()
            train(spec, Progress(), threading.Event())
            save_json(root / "time.json", {"train_export_seconds": time.monotonic()-begin})
        predict(root, targets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=lambda s: Path(s).resolve())
    parser.add_argument("output", type=lambda s: Path(s).resolve())
    parser.add_argument("domain", choices=["robot", "aps"])
    parser.add_argument("--fold", choices=[f"fold{i}" for i in range(4)])
    parser.add_argument("--model", choices=["yolox_tiny", "yolox_s"], default="yolox_tiny")
    parser.add_argument("--classes", type=int, choices=[1, 11], default=1)
    parser.add_argument("--size", type=int, choices=[320, 416, 640])
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--reserve-monitor", action="store_true")
    parser.add_argument("--tile", type=int, default=0)
    parser.add_argument("--overlap", type=int, default=128)
    parser.add_argument("--inspect", action="store_true")
    run(parser.parse_args())
