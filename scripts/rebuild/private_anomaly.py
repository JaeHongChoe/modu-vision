"""Offline anomaly benchmark; only aggregate summaries may leave the development server."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import random
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw


from scripts.rebuild.benchmark_device import gpu_fit
from backend.api.v2 import anomaly
from backend.engine import patchcore_runtime
from backend.engine.anomalib_recipes import RECIPES
from scripts.rebuild.visa_metrics import PixelAUC, counts, metrics


def photos(folder):
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".bmp", ".png"})


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def private_a(root, seed):
    # Keep the source ordering and digest de-duplication of patchcore_benchmark.py.
    good, bad = [{digest(p): p for p in photos(root / "classification" / k)} for k in ("ok", "ng")]
    goods = [p for key, p in good.items() if key not in bad]
    defects = list(bad.values())
    rng = random.Random(seed)
    rng.shuffle(goods)
    rng.shuffle(defects)
    n = int(.7 * len(goods))
    m = n + (len(goods)-n)//2
    half = len(defects)//2
    val = [(p, False) for p in goods[n:m]] + [(p, True) for p in defects[:half]]
    test = [(p, False) for p in goods[m:]] + [(p, True) for p in defects[half:]]
    return goods[:n], val, test


def private_c_groups(root):
    sources = [root / "additional.jsonl", *sorted(root.glob("**/inputs/*.jsonl"))]
    # Use the same normalized group identifier as the archived split builder.
    groups = {}
    for source in sources:
        if not source.is_file():
            continue
        for line in source.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            text = record.get("lot") or record["relative_source_path"].split("/")[1]
            match = re.search(r"G\d+[A-Z]?", text.upper())
            if not match:
                raise ValueError("Missing group identifier in the private-c source manifest")
            groups[str(root / record["image_path"].lstrip("/"))] = match[0]
    return groups


def private_c(root, manifest=None):
    # Reuse the saved group split and distinguish image truth from available masks.
    docs = manifest or root.parent.parent / "quality-runs/dense-patch-20261201/private-c.json"
    obj = json.loads(docs.read_text(encoding="utf-8"))
    role = {}
    extra = sorted(root.glob("**/inputs/*.jsonl"))
    manifests = [(root / "additional.jsonl", "extra_good")] + [(p, "ok") for p in extra]
    for filename, label in manifests:
        if not filename.is_file():
            continue
        for line in filename.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            path = root / record["image_path"].lstrip("/")
            role[path] = record["cohort"] != label
    train, val = [], []
    for name, _, split in obj["recipe"]["rows"]:
        path = Path(name)
        if split == "train" and not role[path]:
            train.append(path)
        elif split == "val":
            val.append((path, role[path]))
    test = [(Path(r["path"]), bool(r["defect"])) for r in obj["evaluation"]]
    return train, val, test


def private_b(root, fold):
    source = root / "robot"
    parts = []
    for index in range(4):
        manifest = root / "robot_folds" / f"fold{index}_holdout.txt"
        members = []
        for name in manifest.read_text(encoding="utf-8").splitlines():
            photo = source / "images" / Path(name).name
            annotation = source / "labels" / (photo.stem + ".txt")
            members.append((photo, bool(annotation.read_text(encoding="utf-8").strip())))
        parts.append(members)
    val_fold = (fold + 1) % 4
    train = [p for index, members in enumerate(parts) if index not in (fold, val_fold)
             for p, defect in members if not defect]
    return train, parts[val_fold], parts[fold]


def location_evidence(data, model, excluded, threshold, hist):
    labels = {}
    cohorts = {}
    for name in ("labelme", "issue-cases"):
        stats = Counter()
        for path in photos(data / name):
            sidecar = path.with_suffix(".json")
            key = digest(path)
            if key in excluded or not sidecar.is_file():
                stats["excluded"] += 1
                continue
            marks = json.loads(sidecar.read_text(encoding="utf-8")).get("shapes", [])
            if name == "labelme":
                labels[key] = marks
            else:
                marks = labels.get(key, marks)
            grid, _ = patchcore_runtime.evaluate(model, path)
            stats["photos"] += 1
            stats["belowThreshold"] += int(grid.max() < threshold)
            union = np.zeros(grid.shape, dtype=bool)
            for item in marks:
                points = [tuple(v) for v in item["points"]]
                mask = Image.new("1", (grid.shape[1], grid.shape[0]))
                if len(points) >= 3:
                    ImageDraw.Draw(mask).polygon(points, fill=1)
                elif len(points) == 2:
                    xs, ys = zip(*points)
                    ImageDraw.Draw(mask).rectangle((min(xs), min(ys), max(xs), max(ys)), fill=1)
                else:
                    continue
                pixels = np.asarray(mask)
                union |= pixels
                stats["regions"] += 1
                stats["overlaps"] += int(np.any(grid[pixels] >= threshold))
            if name == "labelme" and union.any():
                hist.update(union, grid)
        cohorts[name] = dict(stats)
    return cohorts


def score_photo(task):
    model, path, mask, good_pixels = task
    grid, _ = patchcore_runtime.evaluate(model, path)
    histogram = None
    if mask or good_pixels:
        pixels = PixelAUC()
        if mask:
            with Image.open(mask) as im:
                pixels.update(np.asarray(im) > 0, grid)
        else:
            pixels.update(np.zeros(grid.shape, dtype=bool), grid)
        histogram = pixels.hist
    peak_y, peak_x = np.unravel_index(np.argmax(grid), grid.shape)
    peak = ((peak_x + .5) / grid.shape[1], (peak_y + .5) / grid.shape[0])
    return float(grid[peak_y, peak_x]), histogram, peak


def peak_in_box(path, peak):
    label_path = path.parent.parent / "labels" / (path.stem + ".txt")
    for line in label_path.read_text(encoding="utf-8").splitlines():
        _, cx, cy, w, h = map(float, line.split())
        if abs(peak[0] - cx) <= w / 2 and abs(peak[1] - cy) <= h / 2:
            return True
    return False


def run(args):
    root = args.root
    dataset = args.dataset or root.name
    if dataset == "private-c":
        train, val, test = private_c(root, args.cohort_manifest)
    elif dataset == "private-b":
        train, val, test = private_b(root, args.fold)
    else:
        train, val, test = private_a(root, args.seed)
    hashes = [{digest(p) for p in paths} for paths in (train, [p for p, _ in val], [p for p, _ in test])]
    if hashes[0] & hashes[1] or hashes[0] & hashes[2] or hashes[1] & hashes[2]:
        raise ValueError("Cross-split image duplicate")
    dest = args.output / dataset / args.model / str(args.seed)
    if args.fit_seed is not None:
        dest = dest / f"fit-{args.fit_seed}"
    if dataset == "private-b":
        dest = dest / f"fold-{args.fold}"
    dest.mkdir(parents=True, exist_ok=True)
    config = dest / "patchcore-input.json"
    recipe = dict(paths=[str(p) for p in train], tileSize=256, overlap=32, device="cuda:0",
                  backbone="resnet18.a1_in1k", epochs=8, method=args.model, seed=42)
    if args.fit_seed is not None:
        recipe.update(seed=args.fit_seed, advanced=dict(seed=args.fit_seed))
    recipe["autoBackbone"] = args.model == "patchcore_auto"
    if args.model in ("patchcore18", "patchcore_auto"):
        script = ["backend/engine/patchcore_fit.py", str(config)]
    else:
        script = ["backend/engine/anomalib_fit.py", str(config), args.model]
    selected = RECIPES.get("anomalib_" + args.model)
    if selected:
        recipe.update(anomalyMethod=selected.method, backbone=selected.backbone, epochs=selected.epochs)
    if args.saved_fit:
        import shutil
        saved = json.loads((args.saved_fit / config.name).read_text(encoding="utf-8"))
        # Original-resolution combined runs use the same 256-pixel input before
        # and after the whole-photo resolution experiment.
        if (saved.get("paths") != recipe["paths"] or saved.get("inputMode") != "combined"
                or saved.get("tileSize") != 256 or saved.get("method") != args.model
                or saved.get("backbone") != "wide_resnet50_2.racm_in1k"):
            raise ValueError("Saved fit does not match the requested combined training protocol")
        shutil.copyfile(args.saved_fit/"patchcore.onnx", dest/"patchcore.onnx")
        config.write_text(json.dumps(saved),encoding="utf-8")
    else:
        config.write_text(json.dumps(recipe), encoding="utf-8")
        with gpu_fit(), (dest / "fit.log").open("w", encoding="utf-8") as log:
            subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", *script], check=True,
                           stdout=log, stderr=subprocess.STDOUT)
    hist = PixelAUC()
    qc_masks = {}
    if dataset == "private-c":
        manifest = args.pixel_manifest or root.parent.parent / "quality-runs/dense-patch-20261201/private-c-eval.json"
        selected = json.loads(manifest.read_text(encoding="utf-8"))["recipe"]["rows"]
        qc_masks = {Path(path): mask for path, mask, split in selected if split == "test"}
    lots = private_c_groups(root) if dataset == "private-c" else {}
    evidence = []
    ordered = [(split, path, defect) for split, photos in (("val", val), ("test", test)) for path, defect in photos]
    if dataset == "private-c" and any(str(path) not in lots for _, path, _ in ordered):
        raise ValueError("Missing group membership for the private-c evaluation cohort")
    boxed, located = 0, 0
    tasks = [(dest, path, qc_masks.get(path) if split == "test" else None,
              split == "test" and not defect and not qc_masks) for split, path, defect in ordered]
    with ExitStack() as stack:
        workers = args.cpu_workers
        if workers > 1:
            pool = stack.enter_context(ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")))
            results = pool.map(score_photo, tasks)
        else:
            results = map(score_photo, tasks)
        for i, ((group, path, defect), (score, histogram, peak)) in enumerate(zip(ordered, results, strict=True), 1):
            if dataset == "private-b" and group == "test" and defect:
                boxed += 1
                located += int(peak_in_box(path, peak))
            if histogram is not None:
                hist.hist += histogram
            evidence.append(dict(photoId=str(path), partId=lots.get(str(path)), label="defect" if defect else "good",
                                 score=score, split=group))
            print(f"Scored {i}/{len(tasks)}", flush=True)
    (dest / "score-rows.json").write_text(json.dumps(evidence), encoding="utf-8")
    facts = anomaly.assessment(evidence, {}, args.model)
    held = [r for r in evidence if r["split"] == "test"]
    # Preserve the historical raw threshold comparison, then exercise a gate
    # whose inputs are all available before the held-out test.
    dev = [r for r in evidence if r["split"] == "val"]
    defect_checks = [r for r in dev if r["label"] == "defect"]
    independent = {r["photoId"] for r in defect_checks[1::2]}
    gate_rows = [dict(r, split="test" if r["photoId"] in independent else "val") for r in dev]
    locked = anomaly.assessment(gate_rows, {}, args.model, .10, require_release=True)
    good_only = anomaly.assessment([r for r in dev if r["label"] == "good"], {}, args.model, .10, require_release=True)
    good_decisions = [(r["label"] == "defect", anomaly.decision(r["score"], good_only)) for r in held]
    report = dict(dataset=dataset, model=args.model, seed=args.seed, fitSeed=recipe["seed"], train=len(train),
                  onlyGood={**counts(good_decisions), "goodReview": sum(not defect and decision == "REVIEW"
                                                                       for defect, decision in good_decisions)},
                  calibration=len(val), threshold=facts["threshold"], beforeGate=facts["independent"],
                  gate=locked["reason"], gateThreshold=locked["threshold"], afterGate=counts([(r["label"] == "defect",
                      anomaly.decision(r["score"], locked)) for r in held]),
                  **metrics([r["label"] == "defect" for r in held], [r["score"] for r in held]))
    if dataset == "private-a":
        report["locations"] = location_evidence(root, dest, hashes[0] | hashes[1], facts["threshold"], hist)
    if dataset == "private-c":
        good_groups = {}
        for row in evidence:
            if row["label"] == "good":
                good_groups.setdefault(row["partId"], []).append(row["score"])
        defects = [row["score"] for row in held if row["label"] == "defect"]
        def paired_auc(goods):
            return metrics([False] * len(goods) + [True] * len(defects), goods + defects)["imageAUROC"]
        group_auc = [paired_auc(scores) for scores in good_groups.values()]
        report["lotComparison"] = dict(
            goodGroups=len(good_groups), defects=len(defects),
            pooledAUROC=paired_auc([s for scores in good_groups.values() for s in scores]),
            meanAUROC=float(np.mean(group_auc)), minAUROC=min(group_auc), maxAUROC=max(group_auc),
        )
    if dataset == "private-b":
        report["boxLocalization"] = dict(defectPhotos=boxed, peakInsideAnnotatedBox=located)
    else:
        report.update(hist.result())
    (dest / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("model", choices=["patchcore_auto", "patchcore18", *(r.method for r in RECIPES.values())])
    parser.add_argument("--cpu-workers", type=int, default=1, choices=range(1, 7))
    parser.add_argument("--dataset", choices=["private-a", "private-b", "private-c"])
    parser.add_argument("--cohort-manifest", type=Path)
    parser.add_argument("--pixel-manifest", type=Path)
    parser.add_argument("--fit-seed", type=int, choices=range(41, 46))
    parser.add_argument("--fold", type=int, default=0, choices=range(4))
    parser.add_argument("--saved-fit",type=Path)
    parser.add_argument("--seed", choices=[41, 42, 43], type=int, default=42)
    run(parser.parse_args())
