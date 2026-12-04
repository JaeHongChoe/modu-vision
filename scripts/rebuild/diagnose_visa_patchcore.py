"""Controlled validation ablation of product tiling and embedding sampling."""

import argparse
from contextlib import redirect_stdout
import csv
import json
import os
from pathlib import Path
import random
import sys
import tempfile

import numpy as np
from PIL import Image
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from patchcore_fit import fit
from patchcore_tiles import score_map
from sklearn.metrics import roc_auc_score


def compare(root, category, wide=False):
    # All inputs are from the official high-shot training split, never its test.
    with (root / "split_csv/2cls_highshot.csv").open(encoding="utf-8") as stream:
        rows = [r for r in csv.DictReader(stream) if r["object"] == category and r["split"] == "train"]
    good, defect = [[root / r["image"] for r in rows if r["label"] == role] for role in ("normal", "anomaly")]
    rng = random.Random(42)
    rng.shuffle(good)
    rng.shuffle(defect)
    train, val = good[:96], good[96:144] + defect[:48]
    truth = [False] * 48 + [True] * 48
    rows = []
    with tempfile.TemporaryDirectory() as folder, torch.inference_mode():
        resized = {}
        for i, p in enumerate(train + val):
            path = Path(folder) / f"{i}.png"
            with Image.open(p) as im:
                im.convert("RGB").resize((256, 256), Image.Resampling.BILINEAR).save(path)
            resized[p] = path
        settings = [("native", {}, 2, "resnet18", 512), ("resized", resized, 2, "resnet18", 512),
                    ("resized", resized, 32, "resnet18", 512)]
        if wide:
            settings += [("resized", resized, 32, "wide_resnet50_2", 512),
                         ("resized", resized, 256, "wide_resnet50_2", 2048)]
        for name, mapping, samples, backbone, bank in settings:
            weights = None
            if backbone == "wide_resnet50_2":
                weights = (Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name("wide_resnet50_2.racm_in1k.safetensors"),
                           "03b71d65fb2c73bb0de079a1781009f27a782ec481d2f64ab3bde9b1cdec3000")
            np.random.seed(42)
            torch.manual_seed(42)
            with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stdout(sink):
                model = fit([mapping.get(p, p) for p in train], "cuda", 256, 32, backbone=backbone, samples_per_tile=samples,
                            bank_size=bank, benchmark_weights=weights)
            scores, raw_scores = [], []
            peaks = []
            def forward(batch):
                prediction = model.model(torch.from_numpy(batch).cuda())
                peaks.append(float(prediction.pred_score.max()))
                return prediction.anomaly_map.cpu().numpy()
            for p in val:
                peaks.clear()
                grid = score_map(mapping.get(p, p), dict(tileSize=256, overlap=32), forward)
                scores.append(float(grid.max()))
                raw_scores.append(max(peaks))
            rows.append(dict(transform=name, backbone=backbone, bankSize=bank, samplesPerTile=samples, training=len(train),
                             validation=len(val), imageAUROC=roc_auc_score(truth, scores),
                             rawAnomalibScoreAUROC=roc_auc_score(truth, raw_scores)))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("category")
    parser.add_argument("--wide", action="store_true")
    args = parser.parse_args()
    print(json.dumps(compare(args.root, args.category, args.wide), indent=2))
