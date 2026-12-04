"""Controlled native-tile versus whole-frame validation for anomaly recipes."""

import argparse
import csv
import json
import os
from pathlib import Path
import random
import subprocess

from PIL import Image
from sklearn.metrics import roc_auc_score

from backend.engine import patchcore_runtime
from backend.engine.anomalib_recipes import RECIPES


def compare(root, output, category, method):
    folder = output / category / method
    folder.mkdir(parents=True, exist_ok=True)
    with (root / "split_csv/2cls_highshot.csv").open(encoding="utf-8") as stream:
        rows = [r for r in csv.DictReader(stream) if r["object"] == category and r["split"] == "train"]
    good, bad = [[root / r["image"] for r in rows if r["label"] == label] for label in ("normal", "anomaly")]
    rng = random.Random(42)
    rng.shuffle(good)
    rng.shuffle(bad)
    train = good[:96]
    val = good[96:144] + bad[:48]
    truth = [False] * 48 + [True] * 48
    resized = {}
    data = output / category / "inputs"
    data.mkdir(exist_ok=True)
    for i, p in enumerate(train + val):
        path = data / f"{i}.png"
        if not path.is_file():
            with Image.open(p) as im:
                im.convert("RGB").resize((256, 256), Image.Resampling.BILINEAR).save(path)
        resized[p] = path
    scores = {}
    spec = RECIPES["anomalib_" + method]
    for transform, mapping in [("native", {}), ("resized", resized)]:
        dest = folder / transform
        dest.mkdir(exist_ok=True)
        config = dest / "patchcore-input.json"
        config.write_text(json.dumps(dict(paths=[str(mapping.get(p, p)) for p in train], tileSize=256,
                                          overlap=32, backbone=spec.backbone, epochs=spec.epochs,
                                          anomalyMethod=method, device="cuda:0")), encoding="utf-8")
        with (dest / "fit.log").open("w", encoding="utf-8") as log:
            subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", "backend/engine/anomalib_fit.py", str(config)],
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        values = [float(patchcore_runtime.evaluate(dest, mapping.get(p, p))[0].max()) for p in val]
        scores[transform] = float(roc_auc_score(truth, values))
        patchcore_runtime.session.cache_clear()
    (folder / "summary.json").write_text(json.dumps(scores), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("category")
    parser.add_argument("method", choices=[r.method for r in RECIPES.values()])
    args = parser.parse_args()
    compare(args.root, args.output, args.category, args.method)
