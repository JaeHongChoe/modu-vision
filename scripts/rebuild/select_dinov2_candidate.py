"""Freeze the training-only recommendation without reading any official test results."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean

METHODS = ("anomalydino_s", "dinomaly", "anomalydino_b", "dinomaly_b")


def select(root, validation):
    with (root / "split_csv/1cls.csv").open(encoding="utf-8") as stream:
        categories = sorted({r["object"] for r in csv.DictReader(stream) if r["split"] == "train"})
    if len(categories) != 12:
        raise ValueError("Expected twelve VisA training categories")
    means = {}
    for method in METHODS:
        scores = []
        for category in categories:
            for seed in range(41, 46):
                row = json.loads((validation / f"{category}-{method}-{seed}.json").read_text(encoding="utf-8"))
                if (row["category"], row["seed"], row["method"], row["train"], row["validationPairs"]) != (
                    category, seed, method, 96, 48,
                ) or not 0 <= row["imageAUROC"] <= 1:
                    raise ValueError("Unexpected validation cell")
                scores.append(row["imageAUROC"])
        means[method] = mean(scores)
    best = max(METHODS, key=means.get)
    small = {"anomalydino_b": "anomalydino_s", "dinomaly_b": "dinomaly"}.get(best)
    return dict(candidate=best, cpuFallback=small, validationImageAUROC=means)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("validation", type=Path)
    parser.add_argument("lock", type=Path)
    args = parser.parse_args()
    decision = select(args.root, args.validation)
    with args.lock.open("x", encoding="utf-8") as stream:
        json.dump(decision, stream, indent=2)
