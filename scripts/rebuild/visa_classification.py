"""Evaluate the product classifier on VisA's official two-class high-shot test."""

import argparse
import csv
import json
import random
import subprocess
from collections import defaultdict
from pathlib import Path

from PIL import Image
from sklearn.metrics import precision_recall_curve, roc_auc_score

from scripts.rebuild.benchmark_device import gpu_fit
from backend.api.v2 import verdict
from backend.engine.getitune_runtime import Classifier


def split_rows(root, category):
    strata = defaultdict(list)
    rows = []
    with (root / "split_csv/2cls_highshot.csv").open(encoding="utf-8") as stream:
        for item in csv.DictReader(stream):
            if item["object"] != category:
                continue
            path = str(root / item["image"])
            label = "ng" if item["label"] == "anomaly" else "ok"
            if item["split"] == "test":
                rows.append([path, label, "test"])
            else:
                strata[label].append(path)
    if set(strata) != {"ok", "ng"}:
        raise ValueError("Missing category or training class")
    for label, paths in sorted(strata.items()):
        paths.sort()
        random.Random(42).shuffle(paths)
        n = max(1, round(len(paths) * .2))
        rows.extend([p, label, "val" if i < n else "train"] for i, p in enumerate(paths))
    return rows


def measure(args):
    if args.ceramic_split:
        records = json.loads(args.ceramic_split.read_text(encoding="utf-8"))[0]["rows"]
        rows = [[str(args.root / "classification" / r["label"] / r["name"]), r["label"], r["split"]]
                for r in records]
    else:
        rows = split_rows(args.root, args.category)
    dest = args.output / args.category / (args.backbone or args.preset)
    if args.seed is not None:
        dest = dest / f"seed-{args.seed}"
    dest.mkdir(parents=True, exist_ok=True)
    precise = args.preset == "precise"
    recipe = dict(classes=["ng", "ok"], normal_classes=["ok"], device="cuda",
                  epochs=25 if precise else 5, batch=16, pretrained=False,
                  preset="precision" if precise else "fast",
                  rows=[row for row in rows if row[2] != "test"])
    if args.gate_size:
        # Expand validation only within the official training pool. The original test stays untouched.
        pool = sorted([r for r in rows if r[1]=="ng" and r[2]!="test"])
        if args.gate_size >= len(pool):
            raise ValueError("Insufficient defects for disjoint fitting and release")
        random.Random(42).shuffle(pool)
        for index, row in enumerate(pool):
            row[2] = "val" if index < args.gate_size else "train"
        recipe["rows"] = [r for r in rows if r[2]!="test"]
    if precise:
        recipe["advanced"] = dict(classWeights={"ok": 1., "ng": sum(
            r[1:] == ["ok", "train"] for r in rows) / sum(r[1:] == ["ng", "train"] for r in rows)})
    if args.seed is not None:
        recipe.setdefault("advanced", {})["seed"] = args.seed
    script = "getitune_fit.py"
    if args.backbone:
        recipe.update(frozenBackbone=args.backbone, device="cpu")
        script = "frozen_classifier_fit.py"
    config = dest / "getitune-input.json"
    config.write_text(json.dumps(recipe), encoding="utf-8")
    with gpu_fit(not args.backbone), (dest / "fit.log").open("w", encoding="utf-8") as log:
        subprocess.run([args.engine, "-I", str(Path("backend/engine") / script), str(config)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    model = Classifier(dest)
    scores = defaultdict(list)
    ranks = defaultdict(list)
    for path, truth, split in rows:
        if split == "train":
            continue
        with Image.open(path) as image:
            pred, conf = model.predict(image)
        scores[split].append([truth, pred, round(conf, 4)])
        ranks[split].append(conf if pred == "ng" else 1-conf)
    (dest / "scores.json").write_text(json.dumps(scores), encoding="utf-8")
    policy = verdict.validation_policy(scores["val"], {"ok"}, None, .10 if args.backbone else None)
    if args.backbone:
        from backend.api.v2.classification_gate import policy as release_policy
        groups = json.loads((dest / "validation-groups.json").read_text(encoding="utf-8"))
        policy = release_policy(scores["val"], {"ok"}, model.metadata, groups, {}, "m")
    counts = verdict.validation_counts(scores["test"], {"ok"}, policy["effectiveThreshold"],
                                      policy["effectiveDefectThreshold"], policy["reviewAllNormal"])
    truth = [r[0] == "ng" for r in scores["test"]]
    rank = ranks["test"]
    precision, recall, _ = precision_recall_curve(truth, rank)
    f1 = max(2*p*r/(p+r) if p+r else 0 for p, r in zip(precision, recall))
    result = dict(category=args.category, preset=args.preset, **counts, policy=policy,
                  validationAuroc=roc_auc_score([r[0] == "ng" for r in scores["val"]], ranks["val"]),
                  auroc=roc_auc_score(truth, rank), f1Max=float(f1))
    (dest / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("category")
    parser.add_argument("preset", choices=["fast", "precise"])
    parser.add_argument("--gate-size", type=int)
    parser.add_argument("--ceramic-split", type=Path)
    parser.add_argument("--backbone", choices=["resnet18", "resnet34", "dinov2_s", "wide_resnet50_2"])
    parser.add_argument("--seed", type=int)
    parser.add_argument("--engine", required=True)
    measure(parser.parse_args())
