"""Check candidate exports in isolation, recording failures and numeric parity."""

import argparse
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image

from backend.engine import patchcore_runtime


def check(output, methods, size):
    inputs = output / "images"
    inputs.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    paths = []
    for i in range(10):
        path = inputs / f"normal-{i}.png"
        Image.fromarray(rng.integers(0, 255, (256, 256, 3), dtype=np.uint8)).save(path)
        paths.append(str(path))
    result = {}
    for method in methods:
        root = output / method
        root.mkdir(exist_ok=True)
        cfg = root / "patchcore-input.json"
        cfg.write_text(json.dumps(dict(paths=paths[:8], tileSize=size, overlap=32, epochs=1,
                                       device="cuda:0", method=method)), encoding="utf-8")
        with (root / "fit.log").open("w", encoding="utf-8") as log:
            run = subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I",
                                  "backend/engine/anomalib_fit.py", str(cfg), method],
                                 stdout=log, stderr=subprocess.STDOUT)
        if run.returncode:
            result[method] = dict(exitCode=run.returncode, error=(root / "fit.log").read_text(
                encoding="utf-8", errors="replace").splitlines()[-1][:600])
        else:
            maps = [patchcore_runtime.evaluate(root, path)[0] for path in paths[8:]]
            valid = all(grid.shape == (256, 256) and np.isfinite(grid).all() and
                        grid.max() > grid.min() for grid in maps)
            result[method] = dict(exitCode=0, valid=bool(valid),
                                  distinct=not np.array_equal(*maps),
                                  onnxBytes=(root / "patchcore.onnx").stat().st_size)
        (output / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(method, result[method], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("methods", nargs="+", choices=["fastflow", "padim", "reverse_distillation", "stfpm", "dinomaly"])
    parser.add_argument("--size", type=int, choices=[256, 384], default=256)
    args = parser.parse_args()
    check(args.output, args.methods, args.size)
