"""Summarize locked VisA cells without exporting per-photo scores or opaque identifiers."""

import argparse
import json
from pathlib import Path
from statistics import mean, median

from scripts.rebuild.select_dinov2_candidate import METHODS


def summarize(root, shots, through_seed=45):
    categories = sorted(p.name for p in root.iterdir() if p.is_dir())
    if len(categories) != 12:
        raise ValueError("Expected twelve category directories")
    settings = {}
    for method in ("patchcore_auto", *METHODS):
        category_scores = {}
        totals = []
        cells = []
        for seed in range(41, through_seed + 1):
            counts = dict(good=0, defects=0, goodReview=0, defectPass=0, missed=0, falseFail=0, review=0)
            for cat in categories:
                path = root / cat / method / f"seed-{seed}" / shots / "summary.json"
                row = json.loads(path.read_text(encoding="utf-8"))
                if row["model"] != method or row["category"] != cat:
                    raise ValueError("Score receipt identifiers differ from its directory")
                if shots != "full" and row["train"] != int(shots.split("-")[1]):
                    raise ValueError("Incorrect few-shot sample size")
                cells.append(row)
                category_scores.setdefault(cat, []).append((
                    row["imageAUROC"], row["pixelAUROC"], row["acceptance"]["imageAUROC"],
                ))
                good, mixed = row["onlyGoodIntersection"], row["calibrated"]
                if (good["good"], good["defects"]) != (mixed["good"], mixed["defects"]):
                    raise ValueError("Operating points use different cohorts")
                for name in ("good", "defects", "goodReview"):
                    counts[name] += good[name]
                counts["defectPass"] += good["missed"]
                counts["missed"] += mixed["missed"]
                counts["falseFail"] += mixed["rejected"]
                counts["review"] += mixed["review"]
            if (counts["good"], counts["defects"]) != (391, 480):
                raise ValueError("Incomplete independent intersection")
            totals.append(counts)
        by_category = {
            cat: dict(zip(("image", "pixel", "intersection"), map(mean, zip(*rows, strict=True)), strict=True))
            for cat, rows in category_scores.items()
        }
        settings[method] = dict(
            byCategory=by_category,
            macro={name: mean(r[name] for r in by_category.values()) for name in ("image", "pixel", "intersection")},
            perSeedCounts=totals,
            meanCounts={name: mean(r[name] for r in totals) for name in totals[0]},
            medianFitExportSeconds=median(r["fitExportSeconds"] for r in cells),
            medianOnnxBytes=median(r["onnxBytes"] for r in cells),
        )
    return settings


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("official", type=Path)
    parser.add_argument("shots", choices=("full", "shots-1", "shots-4", "shots-16", "shots-64"))
    parser.add_argument("--through-seed", type=int, choices=range(41, 46), default=45)
    args = parser.parse_args()
    print(json.dumps(summarize(args.official, args.shots, args.through_seed), indent=2))
