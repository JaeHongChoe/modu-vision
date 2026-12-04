"""Freeze all decisions from validation aggregates before opening final cohorts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import random

import numpy as np
from PIL import Image

from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD, detection_validation_policy
from backend.engine.getitune_detection import Detector
from backend.engine.segmentation_runtime import Segmenter, compare
from scripts.rebuild.seed_demo import private_data
from spikes.getitune.dense_cohorts import candidates, digest, interleave, materialize

SEEDS = (41, 42, 43)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_exclusive(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)


def job(variant):
    return "job_" + hashlib.sha256(variant.encode()).hexdigest()[:32]


def select(scratch, sources, task, size, initialization, variants):
    ranks = {}
    for variant in variants:
        stats = [
            read(scratch / f"{source}-{task}-{size}-{seed}" / "models" / job(variant) / "aggregates.json")
            for source in sources for seed in SEEDS
        ]
        if any(not r["defects"] or not (r["found"] + r["missed"]) for r in stats):
            raise ValueError("A validation cohort has no labelled defects")
        ranks[variant] = (
            min(r["matched"] / r["defects"] for r in stats),
            min(r["found"] / (r["found"] + r["missed"]) for r in stats),
            sum(r["matched"] for r in stats) / sum(r["defects"] for r in stats),
            sum(r["found"] for r in stats) / sum(r["found"] + r["missed"] for r in stats),
            -sum(r["false"] for r in stats) / (round(.2 * size) * len(stats)),
            -sum(r["seconds"] for r in stats) / len(stats),
        )
    winner = max(variants, key=ranks.get)
    return [
        dict(source=source, task=task, size=size, initialization=initialization, winner=winner,
             roots=[str(scratch / f"{source}-{task}-{size}-{seed}" / "models" / job(winner)) for seed in SEEDS],
             validationRanks=ranks)
        for source in sources
    ]


def test_cohort(scratch, data, source):
    root = (
        data
        / {
            "robot": "private-b",
            "ceramic": "private-a",
            "visa": "public/visa",
        }[source]
    )
    excluded = set()
    if source != "visa":
        originals, inspected = private_data(
            root, "boxes" if source == "robot" else "polygons"
        )
        excluded.update(digest(r[0]) for r in [*originals, *inspected])
    for p in scratch.glob(source + "-*/models/*/getitune-input.json"):
        excluded.update(r[3] for r in read(p)["rows"])
    rows = []
    for image, ann, bucket, _ in candidates(root, source, heldout=True):
        key = digest(image)
        if key in excluded or source == "ceramic" and int(key[:8], 16) % 5 != 0:
            continue
        excluded.add(key)
        rows.append((image, ann, bucket, None, key))
    cap = {"robot": 80, "visa": 120, "ceramic": len(rows)}[source]
    return list(interleave(rows, random.Random(20261203)))[:cap]


def read_annotation(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))["shapes"]


def score(scratch, decision, cohort):
    source, task, size = decision["source"], decision["task"], decision["size"]
    project = scratch / f"final-{source}-{task}-{size}-{decision['initialization']}"
    v2 = project / "v2"
    v2.mkdir(parents=True, exist_ok=True)
    for seed, path in zip(SEEDS, decision["roots"], strict=True):
        root = Path(path)
        meta = read(root / "model_meta.json")
        classes = list(meta["classes"])
        seed_inputs = v2 / str(seed)
        seed_inputs.mkdir()
        if source == "ceramic":
            labels = {
                s["label"]
                for _, ann, *_ in cohort
                for s in read_annotation(ann)
                if s.get("shape_type") == "polygon"
            }
            classes.extend(sorted(labels.difference(classes)))
        rows = materialize(
            [(r, "val") for r in cohort], seed_inputs, source, task, classes
        )
        pixel_counts = {}
        scores = []
        if task == "detection":
            # The existing evaluator reads the recipe's val rows. Here these are frozen test photos only.
            model = project / "models" / ("job_" + str(seed))
            model.mkdir(parents=True)
            for filename in ("model_meta.json", "detector.onnx"):
                os.link(root / filename, model / filename)
            write_exclusive(model / "getitune-input.json", dict(rows=rows))
            results = Detector(
                dict(models_dir=str(model.parent), project_dir=str(project)), model.name
            ).evaluate()
            matched, defects = (
                results["photosWithMatchedDefect"],
                results["defectivePhotos"],
            )
            values = results["perClass"].values()
            scores = results["validationScores"]
        else:
            runtime = Segmenter(root)
            values = []
            matched = defects = 0
            for im, mask, *_ in rows:
                with Image.open(im) as image, Image.open(mask) as truth:
                    pred, confidence = runtime.run(image)
                    r = compare(np.asarray(truth), pred, classes, confidence)
                    counts = r["perClass"].values()
                    matched += any(c["found"] for c in counts)
                    defects += r["defective"]
                    scores.append((r["defective"], r["score"], None))
                    values.extend(counts)
            pixel_counts = {
                k: sum(v[k] for v in values) for k in ("intersection", "union")
            }
        raw = detection_validation_policy(scores, DEFAULT_REVIEW_THRESHOLD, suspend=False)["counts"]
        held = detection_validation_policy(scores, DEFAULT_REVIEW_THRESHOLD, suspend=True)["counts"]
        agg = dict(
            reviewThreshold=DEFAULT_REVIEW_THRESHOLD,
            wouldPassDefects=raw["missed"], rawReview=raw["review"], goodRejected=raw["rejected"],
            reviewWhileHeld=held["review"],            source=source,
            task=task,
            size=size,
            variant=decision["winner"],
            initialization=decision["initialization"],
            seed=seed,
            photos=len(rows),
            matched=matched,
            defects=defects,
            **pixel_counts,
            **{k: sum(v[k] for v in values) for k in ("found", "missed", "false")},
        )
        write_exclusive(project / f"test-{seed}.json", agg)
        print(json.dumps(agg), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-only", action="store_true", help="Reproduce only the VisA benchmark")
    public_only = parser.parse_args().public_only
    sources = ("visa",) if public_only else ("visa", "robot", "ceramic")
    scratch = Path(os.environ["TMPDIR"]) / "dense-grid"
    data = Path(os.environ["DENSE_DATASETS"])
    decisions = []
    for size in (50, 100, 300, 1000):
        for task, private in (("detection", "robot"), ("segmentation", "ceramic")):
            domains = ["visa"]
            if size <= 100 and private in sources:
                domains.append(private)
            scratch_variants = ["baseline", "length", "scratch" if task == "detection" else "candidate"]
            installed_variants = ["candidate", "tile"] if task == "detection" else ["pretrained", "pretrained_low_lr"]
            for init, variants in (("scratch", scratch_variants), ("pretrained", installed_variants)):
                decisions.extend(select(scratch, domains, task, size, init, variants))
    write_exclusive(scratch / "decisions-before-test.json", decisions)
    cohorts = {
        source: test_cohort(scratch, data, source)
        for source in sources
    }
    for d in decisions:
        score(scratch, d, cohorts[d["source"]])


if __name__ == "__main__":
    main()
