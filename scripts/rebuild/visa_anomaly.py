"""Score the official VisA one-class test and freeze operating policies independently."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import resource
from time import perf_counter

import numpy as np
from PIL import Image

from scripts.rebuild.benchmark_device import gpu_fit, wait_for_gpu
from backend.api.v2 import anomaly
from backend.engine import patchcore_runtime
from backend.engine.anomalib_recipes import RECIPES
from scripts.rebuild.visa_metrics import PixelAUC, counts, metrics


def manifest(root, category, filename):
    with (root / "split_csv" / filename).open(encoding="utf-8") as stream:
        return [r for r in csv.DictReader(stream) if r["object"] == category]


def run(args):
    folder = args.output / args.category / args.model
    if args.seed is not None:
        folder = folder / f"seed-{args.seed}" / (f"shots-{args.shots}" if args.shots else "full")
    folder.mkdir(parents=True, exist_ok=True)
    # Each cell may be scheduled independently. Only reuse a fully scored
    # cell with the same protocol, source code and both official CSV files.
    with (folder/"benchmark.lock").open("a",encoding="utf-8") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        files = [Path(__file__), Path("backend/api/v2/anomaly.py"), Path("backend/engine/anomalib_fit.py"),
                 Path("backend/engine/dino_neighbours.py"), Path("backend/engine/anomalib_recipes.py"),
                 Path("backend/engine/patchcore_fit.py"), Path("backend/engine/patchcore_budget.py"), Path("backend/engine/anomaly_input.py"),
                 Path("backend/engine/patchcore_tiles.py"), args.root/"split_csv/1cls.csv",
                 args.root/"split_csv/2cls_highshot.csv"]
        signature = [str(args.root.resolve()),args.model,args.category,args.size,args.seed,args.shots,
                     *(hashlib.sha256(p.read_bytes()).hexdigest() for p in files)]
        receipt = folder/"completed-protocol.json"
        required = ["summary.json", "score-rows.json"]
        if not args.compact:
            required.append("patchcore.onnx")
        if (not args.force and not args.score_existing and receipt.is_file()
                and json.loads(receipt.read_text(encoding="utf-8")) == signature
                and all((folder/name).is_file() for name in required)):
            return
        receipt.unlink(missing_ok=True)
        fit_and_score(args, folder)
        receipt.write_text(json.dumps(signature),encoding="utf-8")
        if args.compact:
            (folder / "patchcore.onnx").unlink()


def fit_and_score(args, folder):
    rows = manifest(args.root, args.category, "1cls.csv")
    normals = sorted(r["image"] for r in rows if r["split"] == "train")
    if not normals or any(r["label"] != "normal" for r in rows if r["split"] == "train"):
        raise ValueError("Invalid official one-class training split")
    random.Random(42).shuffle(normals)
    n = max(2, round(len(normals) * .1))
    val = normals[:n]
    paths = normals[n:]
    if args.shots:
        if args.seed is None or args.shots > len(paths):
            raise ValueError("Few-shot fitting needs a seed and enough training normals")
        paths = random.Random(args.seed).sample(paths, len(paths))[:args.shots]
    recipe = dict(paths=[str(args.root / p) for p in paths], tileSize=args.size,
                  overlap=32, merge="max", epochs=1, device="cuda:0", pretrained=True,
                  backbone="resnet34.a1_in1k" if args.model == "patchcore34" else "resnet18.a1_in1k")
    if args.seed is not None:
        recipe.update(seed=args.seed, advanced=dict(seed=args.seed), inputMode="whole")
    if args.model == "patchcore_auto":
        recipe["autoBackbone"] = True
    selected = RECIPES.get("anomalib_" + args.model)
    if selected:
        recipe.update(anomalyMethod=selected.method, backbone=selected.backbone, epochs=selected.epochs)
    config = folder / "patchcore-input.json"
    fit_seconds = None
    if args.score_existing:
        saved = json.loads(config.read_text(encoding="utf-8"))
        requested = dict(saved)
        if recipe.get("autoBackbone") and saved.get("autoBackbone"):
            if saved.get("backbone") not in ("resnet18.a1_in1k","wide_resnet50_2.racm_in1k"):
                raise ValueError("Unrecognized saved automatic backbone")
            requested["backbone"] = recipe["backbone"]
            requested["tileSize"] = saved.get("geometryReferenceSize", saved["tileSize"])
        if any(requested.get(key) != value for key, value in recipe.items()):
            raise ValueError("Saved training recipe does not match requested settings")
    else:
        config.write_text(json.dumps(recipe), encoding="utf-8")
        with gpu_fit(), (folder / "fit.log").open("w", encoding="utf-8") as log:
            env = os.environ.copy()
            if args.wait_for_gpu:
                env["CUDA_VISIBLE_DEVICES"] = wait_for_gpu()
            started = perf_counter()
            script = "anomalib_fit.py" if selected else "patchcore_fit.py"
            subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", "backend/engine/" + script,
                            str(config)], check=True, stdout=log, stderr=subprocess.STDOUT, env=env)
            fit_seconds = perf_counter() - started
    if args.seed is not None and args.model == "patchcore_auto":
        fitted = json.loads(config.read_text(encoding="utf-8"))
        if (fitted["backbone"], fitted["tileSize"], fitted["featureBudget"]) != (
            "wide_resnet50_2.racm_in1k", 512, 2,
        ):
            raise ValueError("Benchmark requires the whole-photo doubled Wide-ResNet default")
    latencies = []
    def score(name):
        start = perf_counter()
        result = patchcore_runtime.evaluate(folder, args.root / name)[0]
        latencies.append(perf_counter()-start)
        return result

    calibration = [dict(photoId=p, label="good", split="val", score=float(score(p).max())) for p in val]
    only_good = anomaly.assessment(calibration, {}, args.model, .10, require_release=True)
    hist = PixelAUC()
    records = []
    for r in rows:
        if r["split"] != "test":
            continue
        grid = score(r["image"])
        if r["mask"]:
            with Image.open(args.root / r["mask"]) as im:
                truth = np.asarray(im) > 0
        else:
            truth = np.zeros(grid.shape, dtype=bool)
        hist.update(truth, grid)
        records.append(dict(photoId=r["image"], label="defect" if r["mask"] else "good", score=float(grid.max())))
    # The official one-class test contains all defects. Use only predesignated
    # high-shot training defects for a separate calibrated operating point.
    high = {r["image"]: r["split"] for r in manifest(args.root, args.category, "2cls_highshot.csv")}
    dev = sorted((r for r in records if r["label"] == "defect" and high[r["photoId"]] == "train"),
                 key=lambda r: r["photoId"])
    random.Random(42).shuffle(dev)
    evidence = [dict(r, split="val" if i % 2 == 0 else "test") for i, r in enumerate(dev)]
    mixed = anomaly.assessment(calibration + evidence, {}, args.model, .10, require_release=True)
    held = [r for r in records if high[r["photoId"]] == "test"]
    def decisions(group, facts):
        return counts([(r["label"] == "defect", anomaly.decision(r["score"], facts)) for r in group])
    val_checks = calibration + [r for r in evidence if r["split"] == "val"]
    held_ids = {r["photoId"] for r in held}
    if held_ids.intersection(paths + val) or any(r["photoId"] in held_ids for r in evidence):
        raise ValueError("Acceptance photos overlap with fitting, calibration or gate checks")
    (folder / "score-rows.json").write_text(json.dumps(dict(calibration=calibration, evidence=evidence,
                                                            records=records, held=sorted(held_ids))), encoding="utf-8")
    report = dict(acceptance=metrics([r["label"] == "defect" for r in held], [r["score"] for r in held]),
                  meanMsPerPhoto=1000*np.mean(latencies), p95MsPerPhoto=1000*np.percentile(latencies, 95),
                  inferenceProcessPeakMiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                  category=args.category, model=args.model, size=json.loads(config.read_text(encoding="utf-8"))["tileSize"], train=len(paths),
                  heldOutNormals=len(val), **hist.result(), **metrics([r["label"] == "defect" for r in records],
                                                                   [r["score"] for r in records]),
                  onnxBytes=(folder / "patchcore.onnx").stat().st_size, fitExportSeconds=fit_seconds,
                  onlyGoodIntersection={
                      **decisions(held, only_good),
                      "goodReview": sum(r["label"] == "good" and anomaly.decision(r["score"], only_good) == "REVIEW"
                                        for r in held),
                  },
                  onlyGood=decisions(records, only_good), calibrated=decisions(held, mixed),
                  calibratedThreshold=mixed["threshold"], gate=mixed["reason"],
                  validation=decisions(val_checks, mixed), validationOnlyGood=decisions(val_checks, only_good))
    (folder / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("category")
    parser.add_argument("--seed", type=int, choices=range(41, 46))
    parser.add_argument("--shots", type=int, choices=[1, 4, 16, 64])
    parser.add_argument("--wait-for-gpu", action="store_true")
    parser.add_argument("--compact", action="store_true", help="Discard the benchmark graph after scoring")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--score-existing", action="store_true")
    parser.add_argument("model", choices=["patchcore_auto", "patchcore18", "patchcore34", *(r.method for r in RECIPES.values())])
    parser.add_argument("--size", type=int, choices=[256, 384], default=256)
    run(parser.parse_args())
