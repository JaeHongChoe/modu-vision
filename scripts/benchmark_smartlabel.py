"""Run with the isolated smart-label interpreter and PYTHONPATH=. on the data server."""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
import onnxruntime as ort

from backend.engine.smartlabel.model import Segmenter
from backend.engine.smartlabel.worker import tile


def examples(root):
    for p in sorted((root / "private-a/labelme").glob("*/*.json")):
        yield (
            "private-a",
            p.with_suffix(".jpg"),
            json.loads(p.read_text(encoding="utf-8"))["shapes"],
        )
    folder = root / "private-c"
    for line in (
        next(folder.glob("**/inputs/*.jsonl"))
        .read_text(encoding="utf-8")
        .splitlines()
    ):
        row = json.loads(line)
        shapes = (
            json.loads((folder / row["label_path"][1:]).read_text(encoding="utf-8"))[
                "shapes"
            ]
            if row.get("label_path")
            else []
        )
        yield "private-c", folder / row["image_path"][1:], shapes
    folder = root / "private-b/robot"
    for img in sorted((folder / "images").glob("*")):
        with Image.open(img) as im:
            w, h = im.size
        shapes = []
        for line in (
            (folder / "labels" / (img.stem + ".txt"))
            .read_text(encoding="utf-8")
            .splitlines()
        ):
            _, cx, cy, bw, bh = map(float, line.split())
            shapes.append(
                {
                    "points": [
                        [(cx - bw / 2) * w, (cy - bh / 2) * h],
                        [(cx + bw / 2) * w, (cy + bh / 2) * h],
                    ],
                    "shape_type": "rectangle",
                }
            )
        yield "robot", img, shapes


def timed(fn, *args):
    start = time.perf_counter()
    value = fn(*args)
    return value, (time.perf_counter() - start) * 1000


def evaluate(model, cohort, path, shapes):
    with Image.open(path) as image:
        image.load()
        whole, ms = timed(model.embedding, str(path), image)
        yield dict(cohort=cohort, embeddingMs=ms)
        for shape in shapes:
            pts = np.asarray(shape["points"])
            lo, hi = pts.min(0), pts.max(0)
            center = (lo + hi) / 2
            crops = [None, tile(image.size, *center)] if cohort == "qc115" else [None]
            for crop in crops:
                feature = whole
                if crop:
                    feature, ms = timed(model.embedding, str(path), image, crop)
                    yield dict(cohort=cohort, tileEmbeddingMs=ms)
                left, top, right, bottom = crop or (0, 0, *image.size)
                size = right - left, bottom - top
                offset = np.array([left, top])
                truth_image = Image.new("1", image.size)
                draw = ImageDraw.Draw(truth_image)
                points = list(map(tuple, pts))
                if cohort == "robot":
                    draw.rectangle(points, fill=1)
                else:
                    draw.polygon(points, fill=1)
                total = truth_image.histogram()[1]
                truth = np.asarray(truth_image.crop((left, top, right, bottom)))
                if not truth.any():
                    continue
                coords = [center - offset]
                labels = [1]
                scores = []
                for click in range(6):
                    box = click == 0
                    prompts = [lo - offset, hi - offset] if box else coords
                    (mask, _), latency = timed(
                        model.predict, feature, size, prompts, [2, 3] if box else labels
                    )
                    if cohort == "robot":
                        bounds = cv2.boundingRect(mask.view(np.uint8))
                        x, y, w, h = bounds
                        mask.fill(False)
                        mask[y : y + h, x : x + w] = True
                    overlap = np.count_nonzero(truth & mask)
                    iou = overlap / max(1, total + np.count_nonzero(mask) - overlap)
                    scores.append([iou, latency])
                    if not box:
                        if iou >= 0.7 or click == 5:
                            break
                        missed, extra = truth & ~mask, mask & ~truth
                        positive = missed.sum() >= extra.sum()
                        error = missed if positive else extra
                        # Correct at the deepest error pixel, with a one-pixel exterior boundary.
                        distances = cv2.distanceTransform(
                            np.pad(error.view(np.uint8), 1), cv2.DIST_L2, 3
                        )[1:-1, 1:-1]
                        y, x = np.unravel_index(distances.argmax(), error.shape)
                        coords.append((x, y))
                        labels.append(int(positive))
                yield dict(
                    cohort=cohort,
                    tile=bool(crop),
                    span=float(max(hi - lo)),
                    scores=scores,
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("models", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--gpu", action="store_true")
    args = p.parse_args()
    if args.gpu:
        ort.preload_dlls(directory="")
    model = Segmenter(args.models, args.gpu)
    with args.output.open("w", encoding="utf-8") as stream:
        for cohort, path, shapes in examples(args.root):
            for row in evaluate(model, cohort, path, shapes):
                print(json.dumps(row), file=stream, flush=True)
