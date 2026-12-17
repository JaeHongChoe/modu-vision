"""Run one GPU worker sequentially. Commit the protocol before using held-out data."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import numpy as np
from PIL import Image

from backend.api.v2.training_options import dense_epochs
from backend.engine.getitune_adapter import dense_time_budget, detection_input_policy
from backend.engine.getitune_detection import Detector
from backend.engine.segmentation_geometry import measure
from backend.engine.segmentation_runtime import Segmenter, compare
from spikes.getitune.dense_cohorts import prepare


def wait_for_gpu():
    visible = os.environ["CUDA_VISIBLE_DEVICES"]
    if "," in visible or not visible:
        raise ValueError("Set one physical GPU for the sequential benchmark")
    while True:
        busy = subprocess.check_output(
            ["nvidia-smi", "-i", visible, "--query-compute-apps=pid", "--format=csv,noheader"],
            text=True,
        ).strip()
        if not busy and os.getloadavg()[0] <= 40:
            return
        print("Waiting for the selected GPU or host load", flush=True)
        time.sleep(60)


def trial(project, rows, classes, task, variant, seed):
    from backend.api.v2.detection import training_geometry

    train = [r for r in rows if r[2] == "train"]
    if task == "detection":
        photos = []
        for path, boxes, *_ in train:
            with Image.open(path) as im:
                w, h = im.size
            photos.append(
                dict(
                    split="train",
                    width=w,
                    height=h,
                    boxes=[dict(x=x, y=y, w=r - x, h=b - y) for x, y, r, b, _ in boxes],
                )
            )
        sizing = detection_input_policy(training_geometry(photos), "cuda:0")
        geometry = dict(input_size=sizing["inputSize"])
        limit = 5 if geometry["input_size"] == 640 else 1
    else:
        geometry = measure(rows)
        limit = 8

    experiments = {"native", "large", "backbone", "long", "balanced", "no_mosaic"}
    adv = dict(seed=seed)
    if variant != "baseline":
        limit = dense_epochs(len(train), "cuda:0")
    # scratch_fixed: the same recipe as scratch, rerun after the YOLOX prior and learning-rate fix.
    if variant in experiments or variant in ("candidate", "scratch", "scratch_fixed", "pretrained", "pretrained_low_lr", "tile"):
        if task == "segmentation":
            adv["patience"] = 15
            if variant == "pretrained_low_lr":
                adv["learningRate"] = 0.00006
            if geometry["tileSize"]:
                geometry.update(tileSize=256, tileOverlap=64, autoTile=True)
        else:
            adv["learningRate"] = 0.001
            if variant == "tile" and sizing["reason"] == "small_boxes":
                # Use the qualified overlap. Check training dimensions before fitting.
                from math import ceil

                tile = 1024
                while any(
                    (1 + ceil(max(0, p["width"] - tile) / (tile * 0.75)))
                    * (1 + ceil(max(0, p["height"] - tile) / (tile * 0.75)))
                    > 64
                    for p in photos
                ):
                    tile *= 2
                geometry.update(tileSize=tile, tileOverlap=tile // 4)
    if variant == "native":
        geometry.update(input_size=640, tileSize=640, tileOverlap=160)
    if variant == "large":
        geometry["input_size"] = 960 if task == "detection" else 768
    if variant == "backbone":
        adv["model"] = "yolox_s"
    if variant == "no_mosaic":
        adv["augmentation"] = "none"
    if variant == "long":
        limit *= 2
        adv["patience"] = 20
    recipe = dict(
        task=task,
        rows=rows,
        classes=classes,
        device="cuda:0",
        epochs=limit,
        batch=4,
        preset="fast",
        validation_only=True,
        pretrained=variant in experiments or variant in ("pretrained", "pretrained_low_lr")
        or (task == "detection" and variant in ("candidate", "tile")),
        advanced=adv,
        **geometry,
    )
    if variant != "baseline":
        recipe["trainingBudgetSeconds"] = dense_time_budget(len(train), recipe["device"])
    if variant == "long":
        recipe["trainingBudgetSeconds"] *= 2
    if variant == "balanced":
        recipe["rarePhotoSampler"] = True
    if variant == "backbone":
        recipe["pinWeights"] = True
    job = "job_" + hashlib.sha256(variant.encode()).hexdigest()[:32]
    models = project / "models"
    root = models / job
    root.mkdir(parents=True, exist_ok=True)
    stats = root / "aggregates.json"
    if stats.is_file():
        return json.loads(stats.read_text(encoding="utf-8"))
    path = root / "getitune-input.json"
    path.write_text(json.dumps(recipe), encoding="utf-8")
    wait_for_gpu()
    start = time.monotonic()
    with (root / "fit.log").open("wb") as log:
        subprocess.run(
            [
                os.environ["MODU_GETITUNE_PYTHON"],
                "-I",
                "backend/engine/getitune_fit.py",
                str(path),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    seconds = round(time.monotonic() - start, 1)
    if task == "detection":
        r = Detector(
            dict(models_dir=str(models), project_dir=str(project)), job
        ).evaluate()
        values = r["perClass"].values()
        matched = r["photosWithMatchedDefect"]
        defects = r["defectivePhotos"]
    else:
        runtime = Segmenter(root)
        values = []
        matched = defects = 0
        for photo, mask, split, *_ in rows:
            if split == "train":
                continue
            with Image.open(photo) as im, Image.open(mask) as truth:
                pred, conf = runtime.run(im)
                result = compare(np.asarray(truth), pred, classes, conf)
                found = result["perClass"].values()
                matched += any(c["found"] for c in found)
                defects += result["defective"]
                values.extend(found)
    out = dict(
        matched=matched,
        defects=defects,
        seconds=seconds,
        **{k: sum(v[k] for v in values) for k in ("found", "missed", "false")},
    )
    stats.write_text(json.dumps(out), encoding="utf-8")
    return out


def main(args):
    scratch = Path(os.environ["TMPDIR"]) / "dense-grid"
    data = Path(os.environ["DENSE_DATASETS"])
    for seed in args.seeds:
        for size in args.sizes:
            for source, task in (
                ("ceramic", "segmentation"),
                ("robot", "detection"),
                ("visa", "detection"),
                ("visa", "segmentation"),
            ):
                if source not in args.sources or (source != "visa" and size > 100):
                    continue
                project = scratch / f"{source}-{task}-{size}-{seed}"
                classes, rows = prepare(data, project, source, size, seed, task)
                variants = args.variants
                if variants == ["paired"]:
                    variants = (
                        ["pretrained", "candidate"]
                        if task == "segmentation"
                        else ["candidate", "scratch"]
                    )
                for variant in variants:
                    if variant == "pretrained_low_lr" and task != "segmentation":
                        continue
                    if variant in ("tile", "scratch_fixed", "balanced", "no_mosaic", "native", "backbone") and task != "detection":
                        continue
                    out = trial(project, rows, classes, task, variant, seed)
                    print(
                        json.dumps(
                            dict(
                                source=source,
                                task=task,
                                size=size,
                                seed=seed,
                                variant=variant,
                                **out,
                            )
                        ),
                        flush=True,
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", type=int, nargs="+", required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[41, 42, 43])
    parser.add_argument("--sources", nargs="+", default=["robot", "ceramic", "visa"])
    parser.add_argument(
        "--variants", nargs="+", default=["baseline", "length", "candidate"]
    )
    main(parser.parse_args())
