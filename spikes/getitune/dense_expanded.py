"""Indicative private-a evaluation. Use only groups disjoint from training for reporting."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import sys

import numpy as np
import onnxruntime as ort
from PIL import Image
import torch

from backend.engine.segmentation_geometry import run_mask
from backend.engine.inspection_session import session

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from patchcore_fit import fit
from patchcore_tiles import score_map


def evaluate(root, records):
    recipe = json.loads((root / "getitune-input.json").read_text())
    seed = recipe["advanced"]["seed"]
    defective_groups = {r["group"] for r in records.values() if r["role"] == "defect"}
    goods = defaultdict(list)
    for key, r in sorted(records.items()):
        if r["role"] == "good" and r["group"] not in defective_groups:
            goods[r["group"]].append(r["path"])
    groups = sorted(goods)
    random.Random(seed).shuffle(groups)
    good = [Path(goods[g][0]) for g in groups[:96]]
    if len(good) < 96:
        raise ValueError("Insufficient independent good groups")
    train = [row for row in recipe["rows"] if row[2] == "train"]
    seen = {records[row[3]]["group"] for row in train}
    val = [
        Path(row[0])
        for row in recipe["rows"]
        if row[2] == "val" and records[row[3]]["group"] not in seen
    ]
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    seg = session(root / "segmenter.onnx", options)
    meta = json.loads((root / "model_meta.json").read_text())
    model = fit(
        good[:32],
        "cpu",
        256,
        32,
        mode="whole",
        samples_per_tile=64,
        bank_size=512,
        seed=seed,
    )

    def forward(batch):
        return model(torch.from_numpy(batch)).numpy()

    def scores(path):
        with Image.open(path) as image:
            labels, conf = run_mask(seg, meta, image)
        peak = float(conf[labels > 0].max(initial=0))
        distance = float(
            score_map(
                path, dict(inputMode="whole", tileSize=256, overlap=32), forward
            ).max()
        )
        return peak, distance

    reference = np.array([scores(p) for p in good[32:64]])

    def features(path):
        spatial, anomaly = scores(path)
        rank = (reference <= (spatial, anomaly)).mean(axis=0)
        return spatial, anomaly, rank.max()

    thresholds = np.min([features(Path(r[0])) for r in train], axis=0)
    caught = (np.array([features(p) for p in val]) >= thresholds).sum(axis=0)
    saved = (np.array([features(p) for p in good[64:]]) < thresholds).sum(axis=0)
    return dict(
        seed=seed,
        registeredSize=len(recipe["rows"]),
        defects=len(val),
        good=32,
        sent=caught.tolist(),
        goodSaved=saved.tolist(),
        thresholds=thresholds.tolist(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for argument in ("root", "groups", "output"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    torch.set_num_threads(2)
    with torch.inference_mode():
        result = evaluate(args.root, json.loads(args.groups.read_text()))
    args.output.write_text(json.dumps(result))
