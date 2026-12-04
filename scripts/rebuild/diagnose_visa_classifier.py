"""Validation-only supervised linear probe on the admitted frozen ResNet18 features."""
import argparse
import csv
import sys
import json
import random
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
import timm
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from frozen_features import Features, extract


def measure(root, category, backbone, random_seed=None):
    groups = defaultdict(list)
    with (root / "split_csv/2cls_highshot.csv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row["object"] == category and row["split"] == "train":
                groups[row["label"]].append(root / row["image"])
    paths, truth, validation = [], [], []
    for label, group in sorted(groups.items()):
        group.sort()
        random.Random(42).shuffle(group)
        hold = max(1, round(len(group) * .2))
        paths.extend(group)
        truth.extend([label == "anomaly"] * len(group))
        validation.extend(i < hold for i in range(len(group)))
    model = Features(backbone).eval()
    if random_seed is not None:
        torch.manual_seed(random_seed)
        model.network = timm.create_model("resnet18", pretrained=False, features_only=True, out_indices=(2,3,4)).eval()
    x = extract(model, paths, "cpu")
    y, val = np.array(truth), np.array(validation)
    scaler = StandardScaler().fit(x[~val])
    head = LogisticRegression(class_weight="balanced", max_iter=1000)
    head.fit(scaler.transform(x[~val]), y[~val])
    score = head.decision_function(scaler.transform(x[val]))
    return dict(category=category, backbone=backbone, seed=random_seed, validationGood=int(sum(~y[val])), validationDefect=int(sum(y[val])),
                validationAuroc=roc_auc_score(y[val], score))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("categories", nargs="+")
    parser.add_argument("--backbone", default="resnet18")
    parser.add_argument("--random-seed", type=int)
    args = parser.parse_args()
    if args.random_seed is not None and args.backbone != "resnet18":
        parser.error("the cold initialization control uses ResNet-18")
    torch.set_num_threads(3)
    for category in args.categories:
        print(json.dumps(measure(args.root, category, args.backbone, args.random_seed)), flush=True)
