"""Validation-only spatial and PatchCore photo scores on registered public cohorts."""

import argparse
import json
from pathlib import Path
import random
import sys

import numpy as np
import onnxruntime as ort
from PIL import Image
import torch

from backend.engine.segmentation_geometry import run_mask
from backend.engine.getitune_portable import detect

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from patchcore_fit import fit
from patchcore_tiles import score_map


def score(model_root, cache):
    recipe = json.loads((model_root / "getitune-input.json").read_text())
    meta = json.loads((model_root / "model_meta.json").read_text())
    segment = recipe["task"] == "segmentation"
    rows = []
    for path, annotation, split, key, _ in recipe["rows"]:
        if split not in ("train", "val"):
            continue
        if segment:
            with Image.open(annotation) as mask:
                positive = bool(mask.getbbox())
        else:
            positive = bool(annotation)
        rows.append((Path(path), positive, split, key))
    goods = sorted(
        (r for r in rows if r[2] == "train" and not r[1]), key=lambda r: r[3]
    )
    rng = random.Random(recipe["advanced"]["seed"])
    rng.shuffle(goods)
    if len(goods) < 4:
        raise ValueError(
            "Too few training good photos for fitting and reference scores"
        )
    good_fit, reference = goods[::2], goods[1::2]
    evaluation = [r for r in rows if r[2] == "val"]
    paths = reference + evaluation
    anomaly_path = cache.with_suffix(".onnx")
    if cache.is_file() and anomaly_path.is_file():
        anomalies = json.loads(cache.read_text())
    else:
        torch.manual_seed(recipe["advanced"]["seed"])
        model = fit(
            [r[0] for r in good_fit],
            "cpu",
            256,
            32,
            mode="whole",
            samples_per_tile=64,
            bank_size=512,
            seed=recipe["advanced"]["seed"],
        )

        torch.onnx.export(
            model, torch.zeros(1, 3, 256, 256), str(anomaly_path),
            opset_version=17, dynamo=False,
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        anomaly = ort.InferenceSession(str(anomaly_path), options, providers=["CPUExecutionProvider"])
        def forward(batch):
            return anomaly.run(None, {anomaly.get_inputs()[0].name:batch})[0]

        anomalies = {
            r[3]: float(
                score_map(
                    r[0], dict(inputMode="whole", tileSize=256, overlap=32), forward
                ).max()
            )
            for r in paths
        }
        cache.write_text(json.dumps(anomalies))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    runtime = ort.InferenceSession(
        str(model_root / ("segmenter.onnx" if segment else "detector.onnx")),
        options,
        providers=["CPUExecutionProvider"],
    )
    spatial = {}
    for path, _, _, key in paths:
        with Image.open(path) as image:
            if segment:
                mask, conf = run_mask(runtime, meta, image)
                spatial[key] = float(conf[mask > 0].max(initial=0))
            else:
                predictions, _ = detect(runtime, meta, image)
                spatial[key] = max((p["confidence"] for p in predictions), default=0.0)
    ref = np.array([(spatial[key], anomalies[key]) for *_, key in reference])
    (model_root / "fusion-reference.json").write_text(json.dumps(
        dict(anomalyModel=str(anomaly_path),reference=ref.tolist())))
    scores = []
    for _, positive, _, key in evaluation:
        pair = spatial[key], anomalies[key]
        scores.append((positive, *pair, float(np.max((ref <= pair).mean(axis=0)))))
    thresholds = np.min([r[1:] for r in scores if r[0]], axis=0)
    saved = np.sum([np.array(r[1:]) < thresholds for r in scores if not r[0]], axis=0)
    return dict(
        goodFit=len(good_fit),
        goodReference=len(reference),
        good=sum(not r[0] for r in scores),
        defects=sum(r[0] for r in scores),
        thresholds=thresholds.tolist(),
        goodSaved=saved.tolist(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("model", "cache", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    torch.set_num_threads(2)
    with torch.inference_mode():
        result = score(args.model, args.cache)
    args.output.write_text(json.dumps(result))
