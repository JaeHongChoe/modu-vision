"""Training entry point. CPU smoke uses a numpy stand-in. GPU trainers are invoked, not imported.

The stand-in checks the option contract, writes the converted dataset, and runs a
couple of iterations that move a linear head toward the tile mean. It does not
download weights and does not claim to be RF-DETR, D-FINE or RT-DETRv2.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from .dataset import load_store, write_coco, write_yolo
from .options import Options
from .schedule import stages
from .tiles import write_training_tiles


def prepare(source, work, options: Options):
    classes, rows = load_store(source)
    rows = [row for row in rows if row[2] != "train"] + [
        row for row in rows if row[2] == "train"
    ][: options.photo_budget]
    if options.tile:
        rows = write_training_tiles(rows, Path(work) / "tiles", options.tile_size, options.tile_overlap)
    if options.family == "rf-detr":
        write_coco(Path(work) / "coco", classes, rows)
    else:
        write_yolo(Path(work) / "yolo", classes, rows)
    return classes, rows


def smoke(source, work, options: Options, iterations=2):
    """A couple of CPU iterations on the converted rows. Returns the falling loss."""
    classes, rows = prepare(source, work, options)
    plan = stages(options)
    train = [(path, boxes) for path, boxes, split in rows if split == "train"]
    if not train:
        raise ValueError("no training photos")
    weight = np.zeros(3, dtype=np.float64)
    losses = []
    step = 0
    for stage in plan:
        rate = 0.1 if stage["freeze_backbone"] else 0.05
        for _ in range(max(1, min(iterations, stage["epochs"]))):
            total = 0.0
            for path, boxes in train:
                with Image.open(path) as picture:
                    mean = np.asarray(picture.convert("RGB").resize((8, 8)), dtype=np.float64).mean(axis=(0, 1)) / 255
                target = 1.0 if boxes else 0.0
                pred = 1 / (1 + np.exp(-float(weight @ mean)))
                total += (pred - target) ** 2
                weight -= rate * (pred - target) * mean
                step += 1
                if options.step_budget and step >= options.step_budget:
                    break
            losses.append(total / len(train))
            if options.step_budget and step >= options.step_budget:
                break
    report = {
        "family": options.family,
        "size": options.size,
        "classes": classes,
        "rows": len(rows),
        "stages": plan,
        "iterations": len(losses),
        "loss": losses,
        "mosaic": options.mosaic,
        "copy_paste": options.copy_paste,
        "device": "cpu",
        "trainer": "numpy-smoke",
    }
    Path(work).mkdir(parents=True, exist_ok=True)
    (Path(work) / "smoke.json").write_text(json.dumps(report), encoding="utf-8")
    return report


def main(argv=None):
    """CPU smoke entry. The GPU trainer is selected but not launched."""
    import argparse
    parser = argparse.ArgumentParser(description="Prepare a detector comparison cell")
    parser.add_argument("--family", required=True)
    parser.add_argument("--size", required=True)
    parser.add_argument("--store", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--photo-budget", type=int, default=50)
    parser.add_argument("--input-size", type=int, default=640)
    parser.add_argument("--tile-size", type=int, default=0)
    parser.add_argument("--tile-overlap", type=int, default=256)
    parser.add_argument("--frozen-warmup", type=int, default=2)
    parser.add_argument("--unfreeze", default="last_stage")
    parser.add_argument("--seed", type=int, default=41)
    parser.add_argument("--weights", default=None)
    args = parser.parse_args(argv)
    options = Options(
        family=args.family, size=args.size, photo_budget=args.photo_budget,
        epochs=args.epochs, step_budget=None, input_size=args.input_size,
        tile=bool(args.tile_size), tile_size=args.tile_size or 1024,
        tile_overlap=args.tile_overlap, frozen_warmup_epochs=args.frozen_warmup,
        unfreeze=args.unfreeze, copy_paste=True, seed=args.seed, weights=args.weights,
    )
    report = smoke(args.store, args.work, options)
    print(json.dumps({"iterations": report["iterations"], "loss": report["loss"]}))
    return report


def gpu_command(options: Options, dataset_dir, weights):
    """Command the GPU worker runs. This process does not execute it."""
    if options.family == "rf-detr":
        return [
            "python", "-m", "spikes.detector_candidates.gpu_entry",
            "--family", "rf-detr", "--size", options.size,
            "--dataset", str(dataset_dir), "--weights", str(weights),
            "--epochs", str(options.epochs), "--input-size", str(options.input_size),
            "--frozen-warmup", str(options.frozen_warmup_epochs),
            "--unfreeze", options.unfreeze,
        ]
    config = {
        "d-fine": f"configs/dfine/dfine_hgnetv2_{options.size}_coco.yml",
        "rt-detrv2": "configs/rtdetrv2/rtdetrv2_r18vd_120e_coco.yml",
    }[options.family]
    return [
        "torchrun", "--nproc_per_node=1", "train.py",
        "-c", config, "-t", str(weights), "--use-amp", "--seed", str(options.seed),
    ]


if __name__ == "__main__":
    main()
