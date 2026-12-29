"""Re-run one cell of the published VisA splits, without giving the fit the test images."""
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys

import numpy as np
from PIL import Image
from sklearn.metrics import roc_auc_score

from backend.api.v2 import anomaly, classification_gate, verdict
from backend.engine import patchcore_runtime
from backend.engine.getitune_runtime import Classifier
from scripts.rebuild.visa_anomaly import manifest
from scripts.rebuild.visa_classification import split_rows
from scripts.rebuild.visa_metrics import counts
from scripts.rebuild.gpu_threads import limit


def fit(name, file, recipe):
    config = dest / file
    config.write_text(json.dumps(recipe))
    subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", f"backend/engine/{name}_fit.py", str(config)],
                   check=True)


def classification():
    rows = split_rows(root, category)
    fit("frozen_classifier", "getitune-input.json", dict(
        rows=[row for row in rows if row[2] != "test"], classes=["ng", "ok"], normal_classes=["ok"],
        device="cuda:0", pretrained=True, frozenBackbone="resnet18", targetReviewShare=.10,
        missRateTarget=.05, advanced=dict(seed=seed)))
    model = Classifier(dest)
    scores = {"val": [], "test": []}
    ranks = []
    for path, truth, split in rows:
        if split == "train":
            continue
        with Image.open(path) as image:
            prediction, confidence = model.predict(image)
        assert np.isfinite(confidence)
        scores[split].append([truth, prediction, round(confidence, 4)])
        if split == "test":
            ranks.append(confidence if prediction == "ng" else 1 - confidence)
    groups = json.loads((dest / "validation-groups.json").read_text())
    policy = classification_gate.policy(scores["val"], {"ok"}, model.metadata, groups, {}, "m")
    actual = verdict.validation_counts(scores["test"], {"ok"}, policy["effectiveThreshold"],
                                       policy["effectiveDefectThreshold"], policy["reviewAllNormal"])
    assert actual["defects"] == 40 and policy["counts"]["defects"] == 12
    auc = roc_auc_score([r[0] == "ng" for r in scores["test"]], ranks)
    (dest / "scores.json").write_text(json.dumps(scores))
    return dict(**actual, auc=float(auc), hold=policy["reason"])


def reference():
    rows = manifest(root, category, "1cls.csv")
    normals = sorted(r["image"] for r in rows if r["split"] == "train")
    assert normals and all(r["label"] == "normal" for r in rows if r["split"] == "train")
    random.Random(42).shuffle(normals)
    n = max(2, round(len(normals) * .1))
    val, paths = normals[:n], normals[n:]
    fit("patchcore", "patchcore-input.json", dict(
        paths=[str(root / p) for p in paths], tileSize=256, overlap=32, merge="max", epochs=1,
        device="cuda:0", pretrained=True, backbone="resnet18.a1_in1k", autoBackbone=True,
        anomalyPolicyVersion=3, targetReviewShare=.10, advanced=dict(seed=seed)))
    recipe = json.loads((dest / "patchcore-input.json").read_text())

    def score(p):
        value = float(patchcore_runtime.evaluate(dest, root / p)[0].max())
        assert np.isfinite(value)
        return value

    calibration = [dict(photoId=p, label="good", split="val", score=score(p)) for p in val]
    policy = anomaly.assessment(calibration, {}, "m", .10, require_release=True)
    test = [(r["label"] == "anomaly", score(r["image"])) for r in rows if r["split"] == "test"]
    actual = counts([(bad, anomaly.decision(value, policy)) for bad, value in test])
    assert actual["defects"] == 100
    (dest / "scores.json").write_text(json.dumps(test))
    return dict(**actual, auc=float(roc_auc_score(*zip(*test))), backbone=recipe["backbone"],
                mode=recipe["inputMode"], hold=policy["reason"])


if __name__ == "__main__":
    limit()
    method, category, number = sys.argv[1:]
    seed = int(number)
    root = Path(os.environ["MV_DEV"]) / "data/datasets/public/visa"
    split, expected = {
        "classification": ("2cls_highshot", "c3331eede15f2da8a75b380d4fbfb24f75ee036ec9a25147eca898da6e972f09"),
        "reference": ("1cls", "a48557e6033318cb90556f706196bc9d247a776a23ea51aecee5a80dd0332995"),
    }[method]
    assert hashlib.sha256((root / f"split_csv/{split}.csv").read_bytes()).hexdigest() == expected
    dest = Path(os.environ["GPU_LANE_OUT"]) / "quality" / method / category / number
    dest.mkdir(parents=True, exist_ok=True)
    result = dict(method=method, category=category, seed=seed,
                  **(classification() if method == "classification" else reference()))
    (dest / "result.json").write_text(json.dumps(result))
    print("QUALITY", json.dumps(result), flush=True)
