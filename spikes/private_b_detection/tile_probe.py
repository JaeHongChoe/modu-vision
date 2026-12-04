"""Apply an existing full-photo detector to overlapping robot crops for a sensitivity check."""

import argparse
from collections import defaultdict
from pathlib import Path
import time

import numpy as np
import onnxruntime as ort
from PIL import Image

from backend.engine.getitune_portable import detect, iou, MAX_BOXES
from spikes.private_b_detection.run import read_json, save_json, split_data


def starts(length, tile):
    end = max(0, length - tile)
    return sorted({*range(0, end, tile // 2), end})


def merge(rows, nms_iou):
    result = []
    for candidates in rows.values():
        boxes = np.asarray(candidates)
        order = np.argsort(-boxes[:, 4], kind="stable")
        while order.size:
            first, rest = order[0], order[1:]
            result.append(boxes[first].tolist())
            order = rest[iou(boxes[first, :4], boxes[rest, :4]) <= nms_iou]
    return sorted(result, key=lambda box: -box[4])


def run(data, model, output, fold, tile):
    meta = read_json(model / "model_meta.json")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model / "detector.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    _, _, _, targets = next(split for split in split_data(data, "robot") if split[0] == fold)
    output.mkdir(parents=True, exist_ok=True)
    records = []
    tile_truncations = 0
    started = time.monotonic()
    for photo in targets[fold]:
        grouped = defaultdict(list)
        truncations = []
        with Image.open(photo.path) as source:
            photo_rgb = source.convert("RGB")
        for y in starts(photo.height, tile):
            for x in starts(photo.width, tile):
                crop = photo_rgb.crop((x, y, min(x+tile, photo.width), min(y+tile, photo.height)))
                boxes, overflow = detect(session, meta, crop, minimum_score=.001)
                if overflow is not None:
                    truncations.append(overflow)
                for b in boxes:
                    grouped[b["cls"]].append([x+b["x"], y+b["y"], x+b["x"]+b["w"],
                                              y+b["y"]+b["h"], b["confidence"]])
        merged = merge(grouped, meta["nms_iou"])
        if len(merged) > MAX_BOXES:
            truncations.append(merged[MAX_BOXES][4])
        records.append(dict(group=photo.group, size=[photo.width, photo.height],
                            truth=[b[:4] for b in photo.boxes], predictions=merged[:MAX_BOXES],
                            overflow=max(truncations, default=None)))
        tile_truncations += bool(truncations)
    save_json(output / f"pred-{fold}.json", records)
    save_json(output / "timing.json", dict(photos=len(records), seconds=time.monotonic()-started,
                                          photos_with_any_truncation=tile_truncations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("data", "model", "output"):
        parser.add_argument(path, type=Path)
    parser.add_argument("--fold", default="fold0", choices=[f"fold{i}" for i in range(4)])
    parser.add_argument("--tile", type=int, default=1024)
    args = parser.parse_args()
    if args.tile < 2:
        parser.error("tile must be at least two pixels")
    run(args.data, args.model, args.output, args.fold, args.tile)
