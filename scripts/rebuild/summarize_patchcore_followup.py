"""Summarize complete benchmark runs; individual photo data stays on the server."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score
from scipy.stats import spearmanr


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def validation(folder):
    baseline = records(folder / "validation.jsonl")
    control = records(folder / "no-pool.jsonl")
    if len(baseline) != 120 or len(control) != 60:
        raise ValueError("Expected twelve categories, five paired seeds and two budgets")
    scores = []
    print("| 품목 | 기준 지도 | 평활화 전 최대 | 주변 9개 가중 | 예산 두 배 | 공간 평균 끔 |")
    print("|---|---:|---:|---:|---:|---:|")
    for category in sorted({r["category"] for r in baseline}):
        groups = [
            [r for r in rows if r["category"] == category and r["budget"] == scale]
            for rows, scale in ((baseline, 1), (baseline, 2), (control, 1))
        ]
        if any(Counter(r["seed"] for r in group) != Counter(range(41, 46)) for group in groups):
            raise ValueError("Incomplete category")
        base, large, without = [np.mean([r["auc"] for r in group], axis=0) for group in groups]
        row = [*base, large[0], without[0]]
        scores.append(row)
        print("| " + category + " | " + " | ".join(f"{x:.4f}" for x in row) + " |")
    scores = np.array(scores)
    print("| 평균 | " + " | ".join(f"{x:.4f}" for x in scores.mean(axis=0)) + " |")
    print("minimum paired deltas", np.min(scores - scores[:, :1], axis=0).round(5))


def official(folder):
    from scripts.rebuild.report_anomaly_defaults import PUBLISHED

    rows = records(folder / "official.jsonl")
    if len(rows) != 120:
        raise ValueError("Official evaluation is incomplete")
    means = []
    print("| 품목 | 기준 5시드 평균 | 예산 두 배 평균 | 차이 | 두 배 예산 − 문헌 |")
    print("|---|---:|---:|---:|---:|")
    for cat, publication in PUBLISHED.items():
        both = []
        for budget in (1, 2):
            sub = [r for r in rows if r["category"] == cat and r["budget"] == budget]
            if Counter(r["seed"] for r in sub) != Counter(range(41, 46)):
                raise ValueError("Seeds missing from official evaluation")
            both.append(np.mean([r["auc"] for r in sub]))
        before, after = both
        means.append(both)
        print(f"| {cat} | {before:.4f} | {after:.4f} | {after - before:+.4f} | {after - publication:+.4f} |")
    before, after = np.mean(means, axis=0)
    print(f"| 평균 | {before:.4f} | {after:.4f} | {after - before:+.4f} | {after - 0.951:+.4f} |")


def maps(folder):
    rows = records(folder / "maps.jsonl")
    if len(rows) != 90 or len({r["photoId"] for r in rows}) != 90:
        raise ValueError("Expected all original validation and test photos exactly once")
    print("max absolute replay error", max(abs(r["peak"] - r["score"]) for r in rows))
    print("rank correlation", spearmanr([r["peak"] for r in rows], [r["score"] for r in rows]).statistic)
    for name, sub in (
        ("original", [r for r in rows if r["split"] == "test"]),
        ("five-good-lots", [r for r in rows if r["label"] == "good" or r["split"] == "test"]),
    ):
        labels = [r["label"] == "defect" for r in sub]
        print(
            name,
            {
                key: round(roc_auc_score(labels, [r[key] for r in sub]), 4)
                for key in ("score", "peak", "central", "robust", "standard")
            },
        )
    for label in ("good", "defect"):
        group = [r for r in rows if r["split"] == "test" and r["label"] == label]
        print(
            label,
            "rim peak",
            sum(r["outside"] for r in group),
            "bright and flat",
            sum(r["peakInBrightFlatArea"] for r in group),
            "median gradient percentile",
            np.median([r["peakEdgePercentile"] for r in group]),
        )
    marked = [r for r in rows if "peakOnDefect" in r]
    print(
        "marked",
        len(marked),
        "peak inside",
        sum(r["peakOnDefect"] for r in marked),
        "median within-photo lesion percentile",
        np.median([r["lesionMedianRank"] for r in marked]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", choices=["validation", "maps", "official"])
    args = parser.parse_args()
    folder = Path(os.environ["MV_DATA"]) / "quality-runs/quality-followup-20261203"
    {"maps": maps, "validation": validation, "official": official}[args.report](folder)
