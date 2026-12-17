"""Evaluate all frozen spatial decisions on one reserved cohort per source."""

import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

from backend.engine.getitune_detection import Detector
from backend.engine.segmentation_runtime import Segmenter, compare
from backend.engine.patchcore_tiles import score_map
from spikes.getitune.dense_cohorts import materialize
from spikes.getitune.dense_final import test_cohort, write_exclusive
from spikes.getitune.dense_diagnosis import matched_boxes, truth_regions
from spikes.getitune.dense_pitting import heldout
from spikes.getitune.dense_select import artifact_hashes


def score(root, rows, classes, task, cutoff, fusion=False):
    segment = task == "segmentation"
    if fusion:
        recipe = json.loads((root / "fusion-reference.json").read_text())
        reference = np.asarray(recipe["reference"])
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        anomaly = ort.InferenceSession(recipe["anomalyModel"], options, providers=["CPUExecutionProvider"])
        input_name = anomaly.get_inputs()[0].name

        def forward(batch):
            return anomaly.run(None, {input_name: batch})[0]
    runtime = (
        Segmenter(root)
        if segment
        else Detector(dict(models_dir=root.parent), root.name)
    )
    counts = dict(
        defects=0, good=0, goodSaved=0, sent=0, located=0, found=0, missed=0, false=0
    )
    for photo, annotation, *_ in rows:
        with Image.open(photo) as image:
            if segment:
                mask, confidence = runtime.run(image)
                with Image.open(annotation) as truth:
                    result = compare(np.asarray(truth), mask, classes, confidence)
                values = result["perClass"].values()
                found, missed, false = (
                    sum(v[k] for v in values) for k in ("found", "missed", "false")
                )
                peak = result["score"]
            else:
                truth = truth_regions(annotation, classes, False)
                boxes = runtime.predict(image)
                shown = [
                    b for b in boxes if b["confidence"] > runtime.meta["confidence"]
                ]
                found = len(matched_boxes(truth, shown))
                missed = len(truth) - found
                false = len(shown) - found
                peak = max((b["confidence"] for b in boxes), default=0.0)
        if fusion:
            anomaly_peak = score_map(
                photo, dict(inputMode="whole", tileSize=256, overlap=32), forward
            ).max()
            peak = float(np.max((reference <= (peak, anomaly_peak)).mean(axis=0)))
        counts["found"] += found
        counts["missed"] += missed
        counts["false"] += false
        counts["located"] += found > 0
        positive = found + missed > 0
        counts["defects"] += positive
        counts["good"] += not positive
        counts["goodSaved"] += not positive and peak < cutoff
        counts["sent"] += positive and peak >= cutoff
    return counts


def run(grid, data, pitting_data):
    decisions = json.loads((grid / "spatial-decisions.json").read_text())
    for decision in decisions:
        for cell in decision["cells"]:
            root = Path(cell["root"])
            if not root.is_relative_to(grid) or cell["hashes"] != artifact_hashes(
                root, decision["task"], cell["fusion"]
            ):
                raise ValueError("The selected checkpoint or score reference changed")
    cohorts = {
        source: test_cohort(grid, data, source)
        for source in {c["source"] for d in decisions for c in d["cells"]}
        if source != "pitting"
    }
    if any(not cohort for cohort in cohorts.values()):
        raise ValueError("Reserved cohort has no eligible photographs")
    for d in decisions:
        for cell in d["cells"]:
            root = Path(cell["root"])
            destination = root / "frozen-spatial-test.json"
            if destination.exists():
                continue
            classes = list(
                json.loads((root / "model_meta.json").read_text())["classes"]
            )
            if cell["source"] == "pitting":
                rows = heldout(pitting_data, root / "reserved")
                used = {r[3] for r in json.loads((root / "getitune-input.json").read_text())["rows"]}
                if any(r[3] in used for r in rows) or len({r[3] for r in rows}) != len(rows):
                    raise ValueError("Byte duplicates in reserved pitting cohort")
                counts = score(root, rows, classes, d["task"], cell["threshold"])
                write_exclusive(destination, dict(**counts, threshold=cell["threshold"]))
                continue
            cohort = cohorts[cell["source"]]
            if d["task"] == "segmentation" and cell["source"] != "visa":
                labels = {
                    s["label"]
                    for _, ann, *_ in cohort
                    for s in json.loads(ann.read_text(encoding="utf-8-sig"))["shapes"]
                    if s.get("shape_type") == "polygon"
                }
                classes.extend(sorted(labels.difference(classes)))
            inputs = root / "reserved"
            inputs.mkdir(exist_ok=True)
            rows = materialize(
                [(r, "val") for r in cohort], inputs, cell["source"], d["task"], classes
            )
            counts = score(root, rows, classes, d["task"], cell["threshold"], cell["fusion"])
            write_exclusive(destination, dict(**counts, threshold=cell["threshold"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("grid", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("--pitting-data", type=Path, required=True)
    args = parser.parse_args()
    run(args.grid, args.data, args.pitting_data)
