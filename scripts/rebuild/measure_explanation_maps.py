"""Measure where classification maps point and what one map costs, on synthetic photos with a known defect.

Each family is fitted with the product's own training script on the same synthetic set (a dark spot on a textured
part; good photos have none), then explained on held-out defect photos:

* the pointing game (Zhang et al., 2016) with one map cell of tolerance: the share of defect photos whose map
  points inside the defect, against the share a randomly placed point would hit;
* the time for one map (the first includes preparing the graph), the prediction alone for comparison, and the PNG.

Usage (development server; writes nothing into the repository):
    python scripts/rebuild/measure_explanation_maps.py --work "$TMPDIR/maps" --families resnet18,dinov2_s,efficientnet_b0
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.engine import class_activation, linear_head_map  # noqa: E402
from backend.engine.dense_backbones import BACKBONES  # noqa: E402
from backend.engine.getitune_runtime import Classifier  # noqa: E402
from backend.tests.explanation_synthetic import peak_hit, photo  # noqa: E402

ENGINE = Path(__file__).resolve().parents[2] / "backend" / "engine"


def dataset(root, size, train, val, seed=3):
    rng = np.random.default_rng(seed)
    rows = []
    for split, count in (("train", train), ("val", val)):
        for index in range(2 * count):
            defect = index % 2 == 0
            image, _ = photo(rng, size, defect=defect)
            path = root / "photos" / f"{split}-{index}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path)
            rows.append([str(path), "NG" if defect else "OK", split])
    return rows


def fit_frozen(root, rows, backbone):
    recipe = root / backbone / "getitune-input.json"
    recipe.parent.mkdir(parents=True, exist_ok=True)
    recipe.write_text(json.dumps(dict(rows=rows, classes=["NG", "OK"], normal_classes=["OK"], device="cpu",
                                      frozenBackbone=backbone, targetReviewShare=.1, missRateTarget=.05)), encoding="utf-8")
    weights = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(BACKBONES["patch_" + backbone][1])
    started = time.monotonic()
    subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", str(ENGINE / "frozen_classifier_fit.py"), str(recipe)],
                   check=True, env=dict(os.environ, MODU_ANOMALY_WEIGHTS=str(weights)))
    return recipe.parent, time.monotonic() - started


def fit_getitune(root, rows, model, epochs):
    recipe = root / model / "getitune-input.json"
    recipe.parent.mkdir(parents=True, exist_ok=True)
    recipe.write_text(json.dumps(dict(rows=rows, classes=["NG", "OK"], normal_classes=["OK"], epochs=epochs, batch=16,
                                      pretrained=bool(os.environ.get("PRETRAINED_WEIGHTS_CACHE_DIR")), device="cpu",
                                      preset="fast", advanced=dict(model=model))), encoding="utf-8")
    started = time.monotonic()
    subprocess.run([os.environ["MODU_GETITUNE_PYTHON"], "-I", "-u", str(ENGINE / "getitune_fit.py"), str(recipe)],
                   check=True, stdout=subprocess.DEVNULL)
    return recipe.parent, time.monotonic() - started


def measure(model, tests):
    linear_head_map._explainers.clear()
    image, _ = tests[0]
    label, _ = model.predict(image)
    started = time.monotonic()
    first = class_activation.explain(model, image, label, seconds=30)
    cold = 1000 * (time.monotonic() - started)
    hits, chances, maps, predictions, pngs, missing = [], [], [], [], [], 0
    caught = 0
    for image, box in tests:
        started = time.monotonic()
        label, _ = model.predict(image)
        caught += label == "NG"
        predictions.append(1000 * (time.monotonic() - started))
        started = time.monotonic()
        outcome = class_activation.explain(model, image, label, seconds=30)
        maps.append(1000 * (time.monotonic() - started))
        if outcome.grid is None:
            missing += 1
            hits.append(False)
            continue
        started = time.monotonic()
        class_activation.overlay(outcome.grid, image.size)
        pngs.append(1000 * (time.monotonic() - started))
        hit, chance = peak_hit(outcome.grid, box, image.size)
        hits.append(hit)
        chances.append(chance)
    return dict(method=first.method, photos=len(tests), calledDefective=int(caught), noMap=missing,
                pointingRate=round(float(np.mean(hits)), 3), chance=round(float(np.mean(chances)), 3),
                grid=list(first.grid.shape) if first.grid is not None else None,
                firstMapMs=round(cold, 1), mapMedianMs=round(statistics.median(maps), 1),
                mapP95Ms=round(float(np.percentile(maps, 95)), 1),
                predictionMedianMs=round(statistics.median(predictions), 1),
                pngMedianMs=round(statistics.median(pngs), 1) if pngs else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--families", default="resnet18,dinov2_s")
    parser.add_argument("--tests", type=int, default=100)
    parser.add_argument("--epochs", type=int, default=20)
    options = parser.parse_args()
    report = {}
    for family in options.families.split(","):
        size = 224 if family.startswith("efficientnet") else 256
        root = options.work / family
        rows = dataset(root, size, 48, 12)
        if family.startswith("efficientnet"):
            folder, seconds = fit_getitune(root, rows, family, options.epochs)
        else:
            folder, seconds = fit_frozen(root, rows, family)
        tests = [photo(np.random.default_rng(5000 + n), size, defect=True) for n in range(options.tests)]
        report[family] = dict(measure(Classifier(folder), tests), trainingSeconds=round(seconds, 1),
                              trainPhotos=96, threads=os.environ.get("OMP_NUM_THREADS"))
        print(family, json.dumps(report[family]), flush=True)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
