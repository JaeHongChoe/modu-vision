"""Reproduce a paired region-label and folder-label experiment from frozen manifests.

Run with the isolated timm interpreter; all outputs stay under --output.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from statistics import mean
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from pooled_patch_reference import fit, regions_for
from patch_inspection import candidates, inspect


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cohorts(args):
    folder = []
    for r in json.loads(args.folder_record.read_text(encoding="utf-8"))[0]["rows"]:
        path = args.folders / r["label"] / r["name"]
        folder.append([str(path), r["label"], r["split"]])
    splits = {
        r["photoId"]: r["split"]
        for r in json.loads(args.region_record.read_text(encoding="utf-8"))
    }
    region = []
    names = ["background", *args.classes]
    for side in args.labelme.rglob("*.json"):
        record = json.loads(side.read_text(encoding="utf-8"))
        path = side.with_suffix(".jpg")
        if not path.exists():
            path = side.parent / Path(record["imagePath"]).name
        if not path.is_file():
            continue
        key = digest(path)
        if key not in splits:
            continue
        mask = Image.new("L", (record["imageWidth"], record["imageHeight"]))
        draw = ImageDraw.Draw(mask)
        for shape in record["shapes"]:
            if shape["label"] in args.classes:
                draw.polygon(
                    [tuple(pt) for pt in shape["points"]],
                    fill=names.index(shape["label"]),
                )
        dest = args.output / (key + ".png")
        mask.save(dest)
        region.append([str(path), str(dest), splits.pop(key)])
    if splits:
        raise ValueError("Some frozen region photos could not be recovered.")
    by_digest = defaultdict(list)
    for row in folder:
        by_digest[digest(row[0])].append(row)
    folder = [r for group in by_digest.values() for r in group]
    groups = defaultdict(set)
    for path, _, split in folder:
        groups[digest(path)].add(split)
    # Preserve every historical test photo; remove conflicting training and
    # calibration photos instead. Protect held-out photos in both cohorts.
    held = {digest(path) for path, _, split in folder + region if split == "test"}
    training = {}
    for name, rows in (("classification", folder), ("segmentation", region)):
        training[name] = [
            r
            for r in rows
            if r[2] == "test"
            or (
                digest(r[0]) not in held
                and (name != "classification" or len(groups[digest(r[0])]) == 1)
            )
        ]
    return folder, region, training


def match_photo(records, regions, threshold):
    pairs = []
    boxes = candidates(records, threshold)
    for bindex, box in enumerate(boxes):
        x, y, w, h = (box[k] for k in ("x", "y", "width", "height"))
        for index, (_, (left, top, right, bottom), pixels, area) in enumerate(regions):
            l, t, r, b = (
                max(x, left),
                max(y, top),
                min(x + w, right),
                min(y + h, bottom),
            )
            if l >= r or t >= b:
                continue
            intersection = np.count_nonzero(
                pixels[t - top : b - top, l - left : r - left]
            )
            iou = intersection / (area + w * h - intersection)
            if iou >= 0.1:
                pairs.append((iou, bindex, index))
    used_regions, used_boxes = set(), set()
    hits = Counter()
    for _, bindex, index in sorted(pairs, reverse=True):
        if bindex not in used_boxes and index not in used_regions:
            hits[regions[index][0]] += 1
            used_boxes.add(bindex)
            used_regions.add(index)
    return hits, len(boxes) - len(used_boxes)


def localization(score_maps, truths):
    best = {budget: Counter() for budget in (1, 3, 5)}
    truth_counts = Counter(r[0] for regions in truths for r in regions)
    # Every cluster's bounding box contains a whole positive tile. When even
    # the largest truth cannot cover 10% of the smallest tile, recall is zero
    # at every possible threshold, including the no-candidate endpoint.
    minimum_area = min(t[2] * t[3] for records in score_maps for t in records)
    if all(
        area < 0.1 * minimum_area for regions in truths for _, _, _, area in regions
    ):
        return dict(hits=best, truths=truth_counts)
    events = defaultdict(set)
    for index, records in enumerate(score_maps):
        for tile in records:
            events[tile[-1]].add(index)
    previous = [(Counter(), 0) for _ in truths]
    total = Counter()
    false = 0
    for threshold, changed in sorted(events.items(), reverse=True):
        for index in changed:
            old, old_false = previous[index]
            hits, new_false = match_photo(score_maps[index], truths[index], threshold)
            total.subtract(old)
            total.update(hits)
            false += new_false - old_false
            previous[index] = (hits, new_false)
        for budget in best:
            if false <= budget * len(truths) and total.total() > best[budget].total():
                best[budget] = total.copy()
    return dict(hits=best, truths=truth_counts)


def evaluate(job, folder, region, args):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(
        str(job / "patch.onnx"), options, providers=["CPUExecutionProvider"]
    )
    meta = json.loads((job / "model_meta.json").read_text(encoding="utf-8"))
    result = {}
    for name, rows in (("folder", folder), ("region", region)):
        counts = Counter()
        durations = []
        maps, truths = [], []
        for path, truth, split in rows:
            if split != "test":
                continue
            start = time.monotonic()
            out = inspect(
                path, meta, lambda x: session.run(None, {"tiles": x})[0], False
            )
            durations.append(time.monotonic() - start)
            if out["score"] is None:
                raise RuntimeError("A tile could not be scored.")
            counts[
                (truth if name == "folder" else "defect") + "_" + out["verdict"]
            ] += 1
            if name == "region":
                regions = regions_for(
                    "segmentation",
                    truth,
                    ["background", *args.classes],
                    (out["width"], out["height"]),
                )
                for cls in {r[0] for r in regions}:
                    counts[cls + "_" + out["verdict"]] += 1
                truths.append(regions)
                maps.append(out["scoreMap"])
        result[name] = dict(counts=counts, secondsPerPhoto=mean(durations))
        if maps:
            result[name].update(localization(maps, truths))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("folder-record", "region-record", "folders", "labelme", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--classes", nargs="+", required=True)
    parser.add_argument("--normal", default="ok")
    parser.add_argument(
        "--evaluate-only",
        action="store_true",
        help="Evaluate existing model folders under --output.",
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    folder, region, training = cohorts(args)
    for backbone, size, stride in [
        ("resnet18", 256, 128),
        ("resnet34", 256, 128),
        ("resnet18", 256, 256),
        ("resnet18", 128, 64),
    ]:
        for task, rows in training.items():
            job = args.output / f"{task}-{backbone}-{size}-{stride}"
            job.mkdir(exist_ok=True)
            if not args.evaluate_only:
                fit(
                    dict(
                        advanced=dict(
                            model="patch_" + backbone,
                            patchSize=size,
                            stride=stride,
                            epochs=6,
                        ),
                        task=task,
                        device="cuda:0",
                        rows=rows,
                        classes=sorted({r[1] for r in folder})
                        if task == "classification"
                        else ["background", *args.classes],
                        normal_classes=[args.normal],
                    ),
                    job,
                )
            result = evaluate(job, folder, region, args)
            (job / "evaluation.json").write_text(
                json.dumps(result, indent=2), encoding="utf-8"
            )
            print(job.name, json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
