"""Read archived evidence in place and emit only cohort aggregates."""

import json
import os
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from sklearn.metrics import roc_auc_score

from backend.api.v2 import anomaly
from scripts.rebuild.private_anomaly import private_c, private_c_groups


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def review_yield(test, calibration):
    policy = anomaly.assessment(calibration, {}, "patchcore_auto", 0.10, require_release=True)
    queue = sorted(
        (r for r in test if anomaly.decision(r["score"], policy) == "REVIEW"), key=lambda r: -r["score"]
    )
    result = []
    for fraction in (0.1, 0.25, 0.5, 1):
        cutoff = queue[int(np.ceil(len(queue) * fraction)) - 1]["score"]
        prefix = [r for r in queue if r["score"] >= cutoff]
        result.append((sum(r["label"] == "defect" for r in prefix), len(prefix)))
    return np.array(result)


def capture(path):
    with Image.open(path) as im:
        im.draft("L", (1024, 683))
        a = np.asarray(im.convert("L").resize((512, 342)), dtype=np.uint8)
    edge = cv2.Canny(a, 40, 100) > 0
    rim = np.ones(a.shape, bool)
    rim[34:-34, 51:-51] = False
    return [
        a.mean(),
        np.std(a),
        cv2.Laplacian(a, cv2.CV_32F).var(),
        a[rim].mean(),
        edge.mean(),
        path.stat().st_size / 1024**2,
    ]


def run(data):
    root = data / "quality-runs/quality-defaults-20261203"
    visa = []
    for path in sorted((root / "final-ad").glob("*/patchcore_auto/score-rows.json")):
        obj = read(path)
        held = set(obj["held"])
        visa.append(
            review_yield(
                [r for r in obj["records"] if r["photoId"] in held], obj["calibration"] + obj["evidence"]
            )
        )
    print("VisA review", np.sum(visa, axis=0).tolist())
    for path in sorted((root / "final-private/private-a").rglob("score-rows.json")):
        rows = read(path)
        val = [r for r in rows if r["split"] == "val"]
        audit = {r["photoId"] for r in [r for r in val if r["label"] == "defect"][1::2]}
        calibration = [dict(r, split="test" if r["photoId"] in audit else "val") for r in val]
        print(
            "ceramic review",
            path.parent.name,
            review_yield([r for r in rows if r["split"] == "test"], calibration).tolist(),
        )
    private = data / "datasets/private-c"
    train, val, test = private_c(private)
    lots = private_c_groups(private)
    rows = read(next((root / "final-private/private-c").rglob("score-rows.json")))
    score = {r["photoId"]: r["score"] for r in rows}
    defects = [score[str(p)] for p, y in test if y]
    per_lot = defaultdict(list)
    for p, y in test + val:
        if not y:
            per_lot[lots[str(p)]].append(score[str(p)])
    auc = [roc_auc_score([0] * len(g) + [1] * len(defects), g + defects) for g in per_lot.values()]
    print("Five held-good groups, conditional on same test defects", np.min(auc), np.mean(auc), np.max(auc))
    for name, photos in (
        ("train-good", train),
        ("val-good", [p for p, y in val if not y]),
        ("test-good", [p for p, y in test if not y]),
        ("test-defect", [p for p, y in test if y]),
    ):
        print(name, np.median([capture(p) for p in photos], axis=0).round(3).tolist())


if __name__ == "__main__":
    run(Path(os.environ["MV_DATA"]))
