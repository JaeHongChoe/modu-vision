"""Run supervised segmentation and patch engines on VisA high-shot, one category at a time."""

import argparse
import base64
import csv
import io
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image

from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD
from backend.engine import patch_runtime, segmentation_runtime
from backend.engine.segmentation_geometry import measure
from scripts.rebuild.visa_classification import split_rows
from scripts.rebuild.visa_metrics import PixelAUC, counts, metrics


def dataset(root, category, folder):
    with (root / "split_csv/2cls_highshot.csv").open(encoding="utf-8") as stream:
        masks = {str(root / r["image"]): r["mask"] for r in csv.DictReader(stream)
                 if r["object"] == category}
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    seen = {}
    for index, (path, role, split) in enumerate(split_rows(root, category)):
        if split == "val":
            seen[role] = seen.get(role, 0) + 1
            if seen[role] % 2 == 0:
                split = "gate"
        if masks[path]:
            mask = folder / f"defect-{index}.png"
            if not mask.exists():
                with Image.open(root / masks[path]) as source:
                    Image.fromarray((np.asarray(source) > 0).astype("uint8")).save(mask)
        else:
            with Image.open(path) as source:
                mask = folder / f"normal-{source.width}-{source.height}.png"
                if not mask.exists():
                    Image.new("L", source.size).save(mask)
        rows.append([path, str(mask), split, f"p{index}", Path(path).name])
    return rows


def measure_family(args):
    folder = args.output / args.category / args.model
    folder.mkdir(exist_ok=True, parents=True)
    rows = dataset(args.root, args.category, args.output / args.category / "masks")
    fit_rows = [r for r in rows if r[2] in ("train", "val")]
    patch = args.model.startswith("patch")
    precise = args.model in ("patch_resnet34", "segnext_s")
    recipe = dict(task="segmentation", classes=["background", "defect"], rows=fit_rows,
                  device="cuda:0", epochs=25 if precise else 8, batch=4, pretrained=patch,
                  preset="precision" if precise else "fast")
    if patch:
        recipe["advanced"] = dict(model=args.model, patchSize=256, stride=128, epochs=36,
                                  seed=42, patience=6, unfreezeBlocks=0)
        engine = os.environ["MODU_ANOMALY_PYTHON"]
        script = "patch_classifier_fit.py"
    else:
        recipe.update(measure(fit_rows))
        if precise:
            recipe["advanced"] = dict(model=args.model)
        engine = args.engine
        script = "getitune_fit.py"
    config = folder / "getitune-input.json"
    if args.score_existing:
        saved = json.loads(config.read_text(encoding="utf-8"))
        if any(saved.get(key) != value for key, value in recipe.items()):
            raise ValueError("Saved training recipe does not match requested settings")
    else:
        config.write_text(json.dumps(recipe), encoding="utf-8")
        with (folder / "fit.log").open("w", encoding="utf-8") as log:
            subprocess.run([engine, "-I", f"backend/engine/{script}", str(config)],
                           stdout=log, stderr=subprocess.STDOUT, check=True)
    runtime = patch_runtime.load(folder) if patch else segmentation_runtime.Segmenter(folder)
    hist = PixelAUC()
    evidence, final = [], []
    for path, mask_path, split, pid, _ in rows:
        if split == "train" or patch and split != "test":
            continue
        with Image.open(mask_path) as mask:
            truth = np.asarray(mask) > 0
        if patch:
            result = runtime.predict(path, overlay=False)
            encoded = result["denseScoreMap"]
            with Image.open(io.BytesIO(base64.b64decode(encoded["png"]))) as im:
                cell = encoded["cellSize"]
                prob = np.asarray(im).repeat(cell, axis=0).repeat(cell, axis=1)[:truth.shape[0], :truth.shape[1]] / 255
            score = result["score"]
        else:
            with Image.open(path) as source:
                pred, confidence = runtime.run(source)
            prob = np.where(pred == 1, confidence, 1-confidence)
            score = float(confidence[pred == 1].max(initial=0))
        row = dict(photoId=pid, split="test" if split == "gate" else split, defective=bool(truth.any()),
                   score=score, perClass={})
        if split == "test":
            final.append((row, result["verdict"] if patch else None, float(prob.max()) if not patch else score))
            hist.update(truth, prob)
        else:
            evidence.append(row)
    if patch:
        validation = counts([(defective, "NG" if score >= runtime.meta["threshold"] else "REVIEW")
                            for defective, score in runtime.meta["validationScores"]])
    else:
        facts = segmentation_runtime.assessment(evidence, DEFAULT_REVIEW_THRESHOLD)["passEvidence"]
        validation = counts([(r["defective"], r["verdict"]) for r in evidence if r["split"] == "val"])
    decisions = [(r["defective"], d if patch else segmentation_runtime.decision(
        r["score"], DEFAULT_REVIEW_THRESHOLD, facts)[1]) for r, d, _ in final]
    summary = dict(category=args.category, model=args.model, validation=validation, **counts(decisions), **hist.result(),
                   **metrics([r["defective"] for r, _, _ in final], [s for _, _, s in final]))
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("category")
    parser.add_argument("--score-existing", action="store_true")
    parser.add_argument("model", choices=["patch_resnet18", "patch_resnet34", "segnext_t", "segnext_s"])
    parser.add_argument("--engine", required=True)
    measure_family(parser.parse_args())
