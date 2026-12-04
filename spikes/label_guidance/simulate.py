"""Compare the product queue scoring with random in repeated, paired training rounds."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from backend.api.v2.label_queue import Model
from backend.api.v2.verdict import detection_verdict, validation_counts, validation_policy
from backend.engine.getitune_detection import Detector
from backend.engine.getitune_portable import iou
from backend.engine.getitune_runtime import Classifier
from backend.engine.label_priority import Candidate, disagree, embedding, rank
from spikes.private_b_detection.run import split_data
from spikes.label_guidance.faithfulness import digest, fit


def classification(source):
    rng = np.random.default_rng(61202)
    splits = {name: [] for name in ("train", "val", "test")}
    seen = set()
    for label in ("ng", "ok"):
        paths = []
        for photo in sorted((source / "classification" / label).rglob("*")):
            if photo.suffix.lower() in {".png", ".bmp", ".jpg", ".jpeg", ".webp"}:
                key = digest(photo)
                if key not in seen:
                    paths.append(str(photo))
                    seen.add(key)
        rng.shuffle(paths)
        size = max(2, len(paths) // 5)
        for split, subset in [("val", paths[:size]), ("test", paths[size:2 * size]),
                              ("train", paths[2 * size:])]:
            splits[split].extend((path, label) for path in subset)
    return splits


def detection(source):
    fold, pool, val, targets = next(split_data(source, "robot"))
    test = targets[fold]
    test_ids = {row.digest for row in test}
    val = [row for row in val if row.digest not in test_ids]
    holdout_ids = test_ids | {row.digest for row in val}
    # Preserve the source fold and hold one additional part out for validation.
    holdout_groups = {row.group for row in val + test}
    pool = [row for row in pool if row.digest not in holdout_ids and row.group not in holdout_groups]
    def single_class(records):
        return [(str(row.path), [[*box[:4], 0] for box in row.boxes]) for row in records]
    return {key: single_class(records) for key, records in (("train", pool), ("val", val), ("test", test))}


def read(path):
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGB")


def detected(runtime, rows):
    return [(truth, runtime.predict(read(path))) for path, truth in rows]


def evaluate(runtime, splits, task, threshold):
    if task == "classification":
        def predictions(rows):
            return [(label, *runtime.predict(read(path))) for path, label in rows]
        calibration = validation_policy(predictions(splits["val"]), {"ok"}, threshold)
        facts = validation_counts(predictions(splits["test"]), {"ok"}, calibration["effectiveThreshold"],
                                  calibration["effectiveDefectThreshold"], calibration["reviewAllNormal"])
        return {**facts, "threshold": calibration["effectiveThreshold"],
                "defectThreshold": calibration["effectiveDefectThreshold"],
                "reviewAllNormal": calibration["reviewAllNormal"]}

    facts = Counter(total=len(splits["test"]), missed=0, rejected=0, review=0,
                    missedRegions=0, falseBoxes=0, defects=0, good=0, regions=0)
    for truth, boxes in detected(runtime, splits["test"]):
        decision = detection_verdict(boxes, threshold)
        facts["defects" if truth else "good"] += 1
        facts["missed"] += bool(truth) and decision == "OK"
        facts["rejected"] += not truth and decision == "NG"
        facts["review"] += decision == "REVIEW"
        remaining = np.ones(len(truth), dtype=bool)
        xyxy = np.asarray(truth, dtype=float).reshape(-1, 5)[:, :4]
        for box in boxes:
            if box["confidence"] < threshold:
                continue
            pred = np.asarray([box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"]])
            overlaps = iou(pred, xyxy) if truth else np.empty(0)
            matched = np.flatnonzero(remaining & (overlaps >= .3))
            if matched.size:
                remaining[matched[overlaps[matched].argmax()]] = False
            else:
                facts["falseBoxes"] += 1
        facts["regions"] += len(truth)
        facts["missedRegions"] += int(remaining.sum())
    return dict(facts, threshold=threshold)



def runtime_for(root, task):
    if task == "classification":
        model = Classifier(root)
        graph = root / "classifier.onnx"
    else:
        model = Detector({"models_dir": root.parent}, root.name)
        graph = root / "detector.onnx"
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    model.session = ort.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])
    return model

def simulate(work, splits, task, seed, epochs, rounds, batch):
    rng = np.random.default_rng(seed)
    pool = dict(splits["train"])
    classes = ["ng", "ok"] if task == "classification" else ["defect"]
    positives = [path for path, truth in pool.items() if truth == "ng" or isinstance(truth, list) and truth]
    positive_set = set(positives)
    negatives = [path for path in pool if path not in positive_set]
    initial = [*rng.choice(positives, min(5, len(positives)), replace=False).tolist(),
               *rng.choice(negatives, min(15, len(negatives)), replace=False).tolist()]
    if not positives or not initial or len(pool) < len(initial) + rounds * batch:
        raise ValueError(f"Too few independent training pool photos for {task}")
    features = {path: embedding(read(path)) for path in pool}
    threshold = .6
    selected = {key: list(initial) for key in ("rank", "random")}
    previous = None
    for step in range(rounds + 1):
        for method in (("both",) if step == 0 else ("rank", "random")):
            labelled = selected["rank" if method == "both" else method]
            root = work / task / f"seed-{seed}" / f"job_{step}_{method}"
            rows = [[path, pool[path], "train", Path(path).stem, Path(path).name] for path in labelled]
            for split in ("val", "test"):
                rows.extend([path, truth, split, Path(path).stem, Path(path).name]
                            for path, truth in splits[split])
            if not (root / "model_meta.json").is_file():
                fit(root, rows, task, classes, epochs, seed)
            runtime = runtime_for(root, task)
            facts = evaluate(runtime, splits, task, threshold)
            print(json.dumps(dict(task=task, seed=seed, method=method, round=step,
                                  labelled=len(labelled), **facts)), flush=True)
            if step == rounds:
                continue
            if method in ("both", "random"):
                unlabelled = sorted(pool.keys() - set(selected["random"]))
                selected["random"].extend(rng.choice(unlabelled, size=batch, replace=False).tolist())
            if method in ("both", "rank"):
                scorer = Model.__new__(Model)
                scorer.runtime, scorer.task = runtime, task
                scorer.decision_settings = (threshold, None, {"ok"})
                if task == "classification":
                    calibration = validation_policy(
                        [(truth, *runtime.predict(read(path))) for path, truth in splits["val"]],
                        {"ok"}, threshold,
                    )
                    scorer.decision_settings = (threshold, calibration, {"ok"})
                candidates = []
                for path in sorted(pool.keys() - set(labelled)):
                    image = read(path)
                    margin, prediction = scorer.assess(image)
                    different = previous is not None and disagree(previous.assess(image)[1], prediction)
                    candidates.append(Candidate(path, features[path], margin, different))
                selected["rank"].extend(item["photoId"] for item in rank(
                    candidates, [features[path] for path in labelled], batch))
                previous = scorer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("task", choices=["classification", "detection"])
    parser.add_argument("--seeds", nargs="+", type=int, default=[17, 29, 71])
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--batch", type=int, default=15)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    splits = (classification if args.task == "classification" else detection)(args.data.resolve())
    print(json.dumps(dict(task=args.task, cohort={key: len(rows) for key, rows in splits.items()})), flush=True)
    for seed in args.seeds:
        simulate(args.work.resolve(), splits, args.task, seed, args.epochs, args.rounds, args.batch)


if __name__ == "__main__":
    main()
