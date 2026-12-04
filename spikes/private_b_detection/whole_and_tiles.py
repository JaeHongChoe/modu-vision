"""Benchmark a whole-photo pass and tile passes through one tiled checkpoint."""
import argparse
from pathlib import Path
import time

import numpy as np
import onnxruntime as ort
from PIL import Image

from backend.engine.getitune_portable import detect, iou, MAX_BOXES
from .run import read_json, save_json, split_data


def fuse(candidates, threshold):
    candidates.sort(key=lambda box: -box["confidence"])
    if not candidates:
        return []
    boxes = np.array([[p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"]] for p in candidates])
    labels = np.asarray([p["cls"] for p in candidates])
    remaining = np.arange(len(boxes))
    kept = []
    while remaining.size:
        i, rest = remaining[0], remaining[1:]
        kept.append(candidates[i])
        remaining = rest[(labels[rest] != labels[i]) | (iou(boxes[i], boxes[rest]) <= threshold)]
    return kept


def run(data, domain, source, output):
    for split, _, _, targets in split_data(data, domain):
        root = source / split
        dest = output / split
        dest.mkdir(exist_ok=True, parents=True)
        meta = read_json(root/"model_meta.json")
        whole = {key: value for key, value in meta.items() if key not in ("tileSize", "tileOverlap")}
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        opts.inter_op_num_threads = 1
        session = ort.InferenceSession(str(root/"detector.onnx"), opts, providers=["CPUExecutionProvider"])
        for key, rows in targets.items():
            if (dest/f"pred-{key}.json").exists():
                continue
            elapsed, records = [], []
            for row in rows:
                with Image.open(row.path) as im:
                    begin = time.monotonic()
                    tiled, cap1 = detect(session, meta, im, .001)
                    full, cap2 = detect(session, whole, im, .001)
                    merged = fuse(tiled + full, meta["nms_iou"])
                    elapsed.append(time.monotonic() - begin)
                overflow = [v for v in (cap1, cap2) if v is not None]
                if len(merged) > MAX_BOXES:
                    overflow.append(merged[MAX_BOXES]["confidence"])
                records.append(dict(group=row.group, size=[row.width, row.height],
                    truth=[box[:4] for box in row.boxes], overflow=max(overflow, default=None),
                    predictions=[[p["x"], p["y"], p["x"]+p["w"], p["y"]+p["h"], p["confidence"]]
                                 for p in merged[:MAX_BOXES]]))
            save_json(dest/f"latency-{key}.json", elapsed)
            save_json(dest/f"pred-{key}.json", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("domain", choices=["aps", "robot"])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    run(**vars(parser.parse_args()))
