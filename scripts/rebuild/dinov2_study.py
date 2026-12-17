"""Run the preregistered benchmark serially on a shared host; keep private rows on that host."""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from itertools import batched, product
import json
import os
from pathlib import Path
import subprocess

from scripts.rebuild.select_dinov2_candidate import METHODS, select


def run(args):
    env = os.environ.copy()
    with (args.root / "split_csv/1cls.csv").open(encoding="utf-8") as stream:
        categories = sorted({r["object"] for r in csv.DictReader(stream) if r["split"] == "train"})
    validation = args.output / "validation"
    lock = args.output / "selection.json"
    if args.phase == "validation":
        for category in categories:
            for seed in range(41, 46):
                for method in METHODS:
                    result = validation / f"{category}-{method}-{seed}.json"
                    if result.exists():
                        continue
                    subprocess.run([
                        env["MODU_ANOMALY_PYTHON"], "-m", "scripts.rebuild.dinov2_validation",
                        str(args.root), str(validation), category, method, str(seed), "--device", "cuda",
                    ], check=True, env=env)
        decision = select(args.root, validation)
        if not lock.exists():
            with lock.open("x", encoding="utf-8") as stream:
                json.dump(decision, stream, indent=2)
        elif json.loads(lock.read_text(encoding="utf-8")) != decision:
            raise ValueError("Existing selection differs from validation results")
        return
    decision = json.loads(lock.read_text(encoding="utf-8"))
    if decision != select(args.root, validation):
        raise ValueError("Selection differs from training-only evidence")
    # Fitting is serialized by gpu_fit; completed graphs are scored on CPU.
    env["MODU_PATCH_ORT_DEVICE"] = "cpu"

    def score(cell):
        shots, seed, category, method = cell
        cmd = [env["VISION_AI_PYTHON"], "-m", "scripts.rebuild.visa_anomaly", str(args.root),
               str(args.output / "official"), category, method, "--seed", str(seed), "--size", "384",
               "--wait-for-gpu"]
        if (category, seed, shots) != ("candle", 42, None):
            cmd.append("--compact")
        if shots is not None:
            cmd.extend(("--shots", str(shots)))
        subprocess.run(cmd, check=True, env=env)
        print(json.dumps(dict(category=category, method=method, seed=seed, shots=shots)), flush=True)

    cells = product((None, 1, 4, 16, 64), range(41, 46), categories, ("patchcore_auto", *METHODS))
    with ThreadPoolExecutor(max_workers=args.cpu_jobs) as pool:
        for group in batched(cells, args.cpu_jobs):
            list(pool.map(score, group))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["validation", "official"])
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cpu-jobs", type=int, choices=(1, 2), default=2)
    run(parser.parse_args())
