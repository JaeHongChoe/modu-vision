"""Score frozen candidate recipes using only training normals and synthetic validation defects."""

import argparse
import csv
import json
import os
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import onnxruntime as ort
from sklearn.metrics import roc_auc_score

from backend.engine.anomalib_recipes import RECIPES
from scripts.rebuild.benchmark_device import wait_for_gpu
from scripts.rebuild.patchcore_followup import pairs


def run(args):
    with (args.root / "split_csv/1cls.csv").open(encoding="utf-8") as stream:
        paths = sorted(args.root / row["image"] for row in csv.DictReader(stream)
                       if row["object"] == args.category and row["split"] == "train" and row["label"] == "normal")
    random.Random(42).shuffle(paths)
    if len(paths) < 144:
        raise ValueError("Insufficient training normals")
    spec = RECIPES["anomalib_" + args.method]
    args.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output) as tmp:
        folder = Path(tmp)
        recipe = dict(paths=list(map(str, paths[:96])), inputMode="whole", tileSize=384, overlap=32,
                      device=args.device, advanced=dict(seed=args.seed), epochs=spec.epochs, anomalyMethod=spec.method)
        config = folder / "recipe.json"
        config.write_text(json.dumps(recipe), encoding="utf-8")
        with (folder / "fit.log").open("w", encoding="utf-8") as log:
            env = os.environ.copy()
            env["CUDA_VISIBLE_DEVICES"] = wait_for_gpu() if args.device == "cuda" else ""
            started = perf_counter()
            result = subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", "backend/engine/anomalib_fit.py",
                                     str(config)], stdout=log, stderr=subprocess.STDOUT, env=env)
        if result.returncode:
            raise RuntimeError((folder / "fit.log").read_text(encoding="utf-8")[-4000:])
        seconds = perf_counter() - started
        from PIL import Image
        from torch.nn import functional as F
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        graph = folder / "patchcore.onnx"
        session = ort.InferenceSession(str(graph), opts, providers=["CPUExecutionProvider"])
        scores = []
        for pair, size in pairs(paths[96:144]):
            for photo in F.interpolate(pair, size=(384, 384), mode="bilinear", align_corners=False):
                grid = session.run(None, {session.get_inputs()[0].name: photo[None].numpy()})[0][0, 0]
                scores.append(float(np.asarray(Image.fromarray(grid).resize(size, Image.Resampling.BILINEAR)).max()))
        summary = dict(category=args.category, method=args.method, seed=args.seed, train=96,
                       validationPairs=48, imageAUROC=roc_auc_score([0, 1]*48, scores),
                       fitExportSeconds=seconds, onnxBytes=graph.stat().st_size)
        target = args.output / f"{args.category}-{args.method}-{args.seed}.json"
        (folder / "result.json").write_text(json.dumps(summary), encoding="utf-8")
        (folder / "result.json").replace(target)
        print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("category")
    parser.add_argument("method", choices=["dinomaly", "dinomaly_b", "anomalydino_s", "anomalydino_b"])
    parser.add_argument("seed", type=int, choices=range(41, 46))
    parser.add_argument("--device", choices=["cpu", "cuda"], required=True)
    run(parser.parse_args())
