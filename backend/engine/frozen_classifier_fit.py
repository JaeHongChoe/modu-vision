"""Fit and export a supervised linear classifier on admitted whole-image features."""
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
from time import monotonic

if __name__ == "__main__" and "--owned" in sys.argv:
    def stop_on_exit():
        os.read(0, 1)
        os._exit(1)
    threading.Thread(target=stop_on_exit, daemon=True).start()

sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__ == "__main__":
    import stay_offline
    stay_offline.install()
import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import logsumexp
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold
from sklearn.preprocessing import StandardScaler
import torch
from frozen_features import Features, extract, WEIGHTS, MEAN, STD
from native_threads import allowed_threads
from pass_cutoff import learned_good


def coefficients(features, labels):
    scaler = StandardScaler().fit(features)
    head = LogisticRegression(class_weight="balanced", max_iter=1000)
    head.fit(scaler.transform(features), labels)
    w = head.coef_ / scaler.scale_
    intercept = head.intercept_ - w @ scaler.mean_
    if w.shape[0] == 1:
        w = np.vstack((np.zeros_like(w), w))
        intercept = np.r_[0., intercept]
    return w, intercept


def fit(path):
    start = monotonic()
    recipe = json.loads(path.read_text(encoding="utf-8"))
    backbone = recipe["frozenBackbone"]
    classes = recipe["classes"]
    # In the order given: the folds below are drawn by the place of a row, so an order by path would let a file name decide.
    rows = [(p, classes.index(label)) for p, label, split, *_ in recipe["rows"] if split == "train"]
    y = np.array([i for _, i in rows])
    if set(y) != set(range(len(classes))) or len(classes) < 2:
        raise ValueError("각 클래스의 학습 사진이 필요합니다.")
    torch.set_num_threads(allowed_threads(3))
    # The adapter exposes only the reserved physical GPU to this subprocess.
    device = "cuda:0" if recipe["device"].startswith("cuda") else "cpu"
    torch.manual_seed(recipe.get("advanced", {}).get("seed", 472))
    encoder = Features(backbone).eval().to(device)
    features = extract(encoder, [p for p, _ in rows], device)
    # Estimate temperature on cross-fitted training scores. Validation remains
    # untouched until the fixed cutoff is checked for release.
    groups = recipe.get("groups", {})
    if not groups:
        for filename, _, split, *_ in recipe["rows"]:
            if split in ("train", "val"):
                with open(filename, "rb") as stream:
                    groups[filename] = hashlib.file_digest(stream, "sha256").hexdigest()
    train_groups = np.array([groups[p] for p,_ in rows])
    unique_train = set(train_groups)
    release_groups = [groups[p] if groups[p] not in unique_train else None
                      for p, _, split, *_ in recipe["rows"] if split == "val"]
    if recipe.get("validation_only"):
        release_groups = [None] * len(release_groups)
    (path.parent / "validation-groups.json").write_text(json.dumps(release_groups), encoding="utf-8")
    splits = min(3, *(len(set(train_groups[y==c])) for c in np.unique(y)))
    partitions = []
    # The labels that leave no cross-fitted scores, and therefore no pass line: too few different photos.
    short = [name for c, name in enumerate(classes) if len(set(train_groups[y==c])) < 2]
    if splits >= 2:
        if len(unique_train) == len(y):
            partitions = list(StratifiedKFold(splits, shuffle=True, random_state=42).split(features, y))
        else:
            partitions = list(StratifiedGroupKFold(splits, shuffle=True, random_state=42).split(features, y, train_groups))
        short = [name for c, name in enumerate(classes) if any(c not in y[t] for t,_ in partitions)]
        if short:
            splits = 0
    normal = recipe.get("normal_classes", [])
    gate = dict(cutoff=None, normalClass=learned_good(normal))
    temperature = 1.
    at_bound = False
    if splits >= 2:
        logits = np.zeros((len(y), len(classes)))
        for train, hold in partitions:
            w, bias = coefficients(features[train], y[train])
            logits[hold] = features[hold] @ w.T + bias
        def loss(log_temperature):
            scaled = logits * np.exp(-log_temperature)
            return (logsumexp(scaled, axis=1) - scaled[np.arange(len(y)), y]).mean()
        optimum = minimize_scalar(loss, bounds=(-3, 3), method="bounded").x
        # Bounded minimization stops within xatol (default 1e-5), just inside the interval.
        at_bound = bool(abs(optimum) >= 3 - 1e-5)
        temperature = float(np.exp(optimum))
        # One good label against every kind of defect together. The line lies at 0.60 or above, so the good label is
        # also the top one of every photo that reaches it.
        if gate["normalClass"] in classes:
            idx = classes.index(gate["normalClass"])
            scaled = logits / temperature
            scores = np.round(np.exp(scaled[:, idx] - logsumexp(scaled, axis=1)), 4)
            from pass_cutoff import training_cutoff
            gate.update(training_cutoff(scores, y == idx, train_groups,
                                        recipe.get("targetReviewShare", .10), recipe.get("missRateTarget", .05)))
    elif gate["normalClass"] in classes:
        gate["shortLabels"] = short
    w, bias = coefficients(features, y)
    linear = torch.nn.Linear(w.shape[1], len(classes))
    with torch.no_grad():
        linear.weight.copy_(torch.from_numpy(w / temperature))
        linear.bias.copy_(torch.from_numpy(bias / temperature))
    predictor = torch.nn.Sequential(encoder.cpu(), linear).eval()
    with torch.inference_mode():
        torch.onnx.export(predictor, torch.zeros(1, 3, 256, 256), path.parent / "classifier.onnx",
                          opset_version=17, dynamo=False)
    name, filename, sha = WEIGHTS[backbone]
    options = dict(model="frozen_" + backbone, inputSize=256, backbone=name,
                   weightFile=filename, weightsSha256=sha, weightLicence="Apache-2.0",
                   calibrationFolds=splits, temperatureAtBound=at_bound, temperature=temperature, trainingSeconds=monotonic()-start,
                   pretrained=True, warmStart=None, explanation=None, head="balanced_logistic_regression")
    meta = dict(engine="frozen_classifier", recipe=options["model"], classes=classes, task="classification",
                passGate=gate, targetReviewShare=recipe.get("targetReviewShare", .10), input_size=[256, 256], mean=MEAN, std=STD, trainingOptions=options,
                device=recipe["device"], pretrained=True, pretrained_source="https://huggingface.co/timm/" + name)
    if "enhancement" in recipe:
        meta["enhancement"] = recipe["enhancement"]
    (path.parent / "model_meta.json").write_text(json.dumps(meta), encoding="utf-8")


if __name__ == "__main__":
    fit(Path(sys.argv[1]))
