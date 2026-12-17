"""Freeze settings and per-seed validation thresholds without reading final images."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

from spikes.getitune.dense_diagnosis import diagnose


def job(name):
    return "job_" + hashlib.sha256(name.encode()).hexdigest()[:32]


def artifact_hashes(root, task, fusion):
    paths = [root / "model_meta.json", root / ("segmenter.onnx" if task == "segmentation" else "detector.onnx")]
    if fusion:
        reference = root / "fusion-reference.json"
        paths.extend([reference, Path(json.loads(reference.read_text())["anomalyModel"])])
    hashes = {}
    for path in paths:
        with path.open("rb") as stream:
            hashes[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def quality(rows):
    safety = min(r["sent"] / r["defects"] for r in rows)
    saved = min(r["goodSaved"] / r["good"] for r in rows if r["good"])
    loc = min(r["located"] / r["defects"] for r in rows)
    counts = [
        c for r in rows for k, c in r["strata"].items() if k.startswith("short_px/")
    ]
    objects = sum(c.get("shown", 0) for c in counts) / sum(
        sum(c.values()) for c in counts
    )
    fp = sum(r["false"] for r in rows) / sum(r["defects"] + r["good"] for r in rows)
    return (
        int(safety >= 0.95) + int(saved >= 0.3) + int(loc >= 0.7),
        safety,
        saved,
        loc,
        objects,
        -fp,
        -mean(r["seconds"] for r in rows),
    )


def select(grid, private_a, private_b):
    decisions = []
    for task, variants, private in (
        (
            "detection",
            [
                "pretrained",
                "native",
                "large",
                "backbone",
                "long",
                "balanced",
                "no_mosaic",
            ],
            private_b,
        ),
        (
            "segmentation",
            ["pretrained", "large", "long", "pretrained_low_lr"],
            private_a,
        ),
    ):
        for size in (50, 100, 300, 1000):
            ranks = {}
            cells = {}
            sources = ["visa", private] if size <= 100 else ["visa"]
            if task == "detection" and size <= 300:
                sources.append("pitting")
            for variant in variants:
                records = []
                for source in sources:
                    for seed in (41, 42, 43):
                        root = (
                            grid
                            / f"{source}-{task}-{size}-{seed}"
                            / "models"
                            / job(variant)
                        )
                        agg = json.loads((root / "aggregates.json").read_text())
                        cached = root / "diagnosis-v3.json"
                        if not cached.exists():
                            cached.write_text(json.dumps(diagnose(root)))
                        data = json.loads(cached.read_text())
                        records.append(
                            dict(
                                **data,
                                seconds=agg["seconds"],
                                root=str(root),
                                seed=seed,
                                source=source,
                            )
                        )
                ranks[variant] = quality(records)
                cells[variant] = records
            # Projects without training good photos keep the spatial score.
            fused = []
            for row in cells["pretrained"]:
                if row["source"] in (private_a, "pitting"):
                    fused.append(row)
                    continue
                model = Path(row["root"])
                name = "frozen-fusion.json" if size <= 100 else "fusion.json"
                counts = json.loads((model / name).read_text())
                if (counts["defects"], counts["good"]) != (row["defects"], row["good"]):
                    raise ValueError("Spatial and anomaly validation cohorts differ")
                fused.append(dict(row, threshold=counts["thresholds"][2],
                                  goodSaved=counts["goodSaved"][2], fusion=True))
            ranks["pretrained_fusion"] = quality(fused)
            cells["pretrained_fusion"] = fused
            winner = max(ranks, key=ranks.get)
            decisions.append(
                dict(
                    task=task,
                    size=size,
                    winner=winner,
                    ranks=ranks,
                    cells=[
                        dict(
                            root=r["root"],
                            seed=r["seed"],
                            source=r["source"],
                            threshold=r["threshold"],
                            fusion=r.get("fusion", False),
                            hashes=artifact_hashes(Path(r["root"]), task, r.get("fusion", False)),
                        )
                        for r in cells[winner]
                    ],
                )
            )
    return decisions


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("grid", type=Path)
    parser.add_argument("--private-a-source", required=True)
    parser.add_argument("--private-b-source", required=True)
    args = parser.parse_args()
    decisions = select(args.grid, args.private_a_source, args.private_b_source)
    with (args.grid / "spatial-decisions.json").open("x") as out:
        json.dump(decisions, out, indent=2)
