"""Paired, source-separated PP-OCR recognition assay; all image bytes stay on the server."""

import argparse
from collections import defaultdict
import json
import hashlib
from pathlib import Path
from time import perf_counter

from backend.engine import ocr_runtime as engine
from backend.engine.ocr_calibration import calibrate
from scripts.rebuild.ocr_benchmark import sample


def trial(args):
    scene = args.scene
    rows = json.loads((scene / "manifest.json").read_text(encoding="utf-8")) if scene else None
    if scene:
        rows = rows[64:256]
        if len(rows) != 192:
            raise ValueError("Prepare the complete 256-photo evaluation subset")
    calibration = 256 if args.large_calibration else 96
    n = len(rows) if scene else calibration + args.test_count
    digest = hashlib.sha256(args.tuned.read_bytes()).hexdigest() if args.tuned else None
    regions = [
        {
            "rule": {
                "allowed": "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
            }
            if scene
            else {"length": 9}
        }
    ]
    if args.latin_code:
        if scene:
            raise ValueError("The Latin code cohort is generated only")
        regions = [{"rule": {"pattern": "KA-######"}}]

    def seed_range(start, count):
        return [
            n for n in range(start, start + 2 * count) if not args.latin_code or n % 3
        ][:count]

    seeds = seed_range(
        5000 if args.large_calibration else 3000, calibration
    ) + seed_range(args.test_seed or (20000 if args.large_calibration else 10000), args.test_count)
    samples, stats = [], defaultdict(list)
    missing = 0
    for i in range(n):
        truth, data = (
            (rows[i]["text"], (scene / rows[i]["file"]).read_bytes())
            if scene
            else sample(seeds[i], invalid_digit=args.challenge and i % 2 == 1)
        )
        import io
        from PIL import Image

        w, h = Image.open(io.BytesIO(data)).size
        recipe = dict(
            size=[w, h],
            regions=[dict(**regions[0], box=[0, 0, w, h])],
            automatic=args.automatic,
            tuned=args.tuned,
            digest=digest,
            enhanced=args.enhanced,
            detector=args.detector or args.model,
            recognizer=args.model,
        )
        start = perf_counter()
        result = engine.predict(data, recipe, args.assets, args.provider)
        if result.get("processingError"):
            raise RuntimeError(result)
        row = (
            result["readings"][0]
            if result["reason"] is None
            else {"text": "", "confidence": 0}
        )
        duration = (perf_counter() - start) * 1000
        samples.append([(truth, row)])
        if i < (128 if scene else calibration):
            continue
        missing += result["reason"] is not None
        style = (
            "scene" if scene else ["print", "contrast", "dot", "engraved"][seeds[i] % 4]
        )
        stats[style].append((truth, row, duration))
    fit, audit = (64, 128) if scene else (calibration // 2, calibration)
    policy = calibrate(regions, samples[:fit], samples[fit:audit])[0]
    print(
        args.detector or args.model,
        args.model,
        args.enhanced,
        policy,
        "regionCountMismatch",
        missing,
    )
    for name, group in [*stats.items(), ("all", sum(stats.values(), []))]:
        curve = []
        for threshold in [0, 0.50, 0.65, 0.8, 0.9, 0.95, 0.99, regions[0]["threshold"]]:
            exact = review = wrong = passed = 0
            for truth, row, _ in group:
                match = row["text"] == truth
                exact += match
                ok = engine.satisfies(row["text"], regions[0]["rule"])
                decisive = (
                    threshold is not None
                    and row["confidence"] > threshold
                    and bool(row["text"])
                )
                review += not decisive or (
                    not ok and args.enhanced and row["confidence"] <= 0.95
                )
                passed += decisive and ok
                wrong += decisive and ok and not match
            curve.append([threshold, exact, review, wrong, passed])
        print(
            name,
            len(group),
            round(sum(item[2] for item in group) / len(group), 2),
            curve,
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("assets", type=Path)
    p.add_argument("--test-seed", type=int)
    p.add_argument("--test-count", type=int, default=192)
    p.add_argument("--challenge", action="store_true")
    p.add_argument("--large-calibration", action="store_true")
    p.add_argument("--latin-code", action="store_true")
    p.add_argument("--detector", choices=["mobile", "server"])
    p.add_argument("--automatic", action="store_true")
    p.add_argument("--provider", default="CPUExecutionProvider")
    p.add_argument("--model", choices=["mobile", "server"], default="mobile")
    p.add_argument("--enhanced", action="store_true")
    p.add_argument("--scene", type=Path)
    p.add_argument("--tuned", type=Path)
    trial(p.parse_args())
