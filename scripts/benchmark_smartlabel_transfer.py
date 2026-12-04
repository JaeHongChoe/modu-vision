"""Simulate accepted seeds with label polygons and validate on other photos."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import onnxruntime as ort
from backend.engine.smartlabel.model import Segmenter


def evaluate(root, model):
    classes = ("Bow", "Crack")
    seeds = defaultdict(list)
    samples = []
    seen = set()
    for p in sorted(root.glob("*/*.json")):
        image = p.with_suffix(".jpg")
        with image.open("rb") as stream:
            key = hashlib.file_digest(stream, "sha256").hexdigest()
        if key not in seen:
            seen.add(key)
            samples.append(
                (key, image, json.loads(p.read_text(encoding="utf-8"))["shapes"])
            )
    validation = defaultdict(list)
    test = defaultdict(list)
    for key, image, shapes in sorted(samples):
        with Image.open(image) as img:
            f = model.embedding(key, img)
            signature = f["image_embed"].mean(axis=(0, 2, 3))
            signature /= max(1.0e-12, np.linalg.norm(signature))
            for cls in classes:
                truth = [s["points"] for s in shapes if s["label"] == cls]
                if int(key[:8], 16) % 4 == 0:
                    if truth and len(seeds[cls]) < 3:
                        points = np.asarray(truth[0]) / img.size
                        seeds[cls].append((signature, [points.min(0), points.max(0)]))
    for key, image, shapes in samples:
        fold = int(key[:8], 16) % 4
        if fold == 0:
            continue
        with Image.open(image) as img:
            f = model.embedding(key, img)
            vector = f["image_embed"].mean(axis=(0, 2, 3))
            vector /= max(1.0e-12, np.linalg.norm(vector))
            for cls in classes:
                similarity, index = max(
                    (float(vector @ v), i) for i, (v, _) in enumerate(seeds[cls])
                )
                points = np.array(seeds[cls][index][1]) * img.size
                mask, score = model.predict(f, img.size, points, [2, 3])
                hit = False
                for s in shapes:
                    if s["label"] != cls:
                        continue
                    t = Image.new("1", img.size)
                    ImageDraw.Draw(t).polygon(list(map(tuple, s["points"])), fill=1)
                    truth = np.asarray(t)
                    if np.count_nonzero(truth & mask) >= 0.5 * np.count_nonzero(
                        truth | mask
                    ):
                        hit = True
                        break
                (validation if fold == 1 else test)[cls].append(
                    (similarity * score, hit, bool(mask.any()))
                )
    for cls in classes:
        rows = validation[cls]
        threshold = None
        for value in sorted({s for s, _, exists in rows if exists}, reverse=True):
            if sum(
                s >= value and not hit and exists for s, hit, exists in rows
            ) > 0.1 * len(rows):
                break
            threshold = value

        def metrics(rows):
            selected = [
                hit
                for s, hit, exists in rows
                if threshold is not None and s >= threshold and exists
            ]
            return {
                "photos": len(rows),
                "proposals": len(selected),
                "hits": sum(selected),
                "false": selected.count(False),
            }

        print(
            json.dumps(
                dict(
                    label=cls,
                    seeds=len(seeds[cls]),
                    threshold=threshold,
                    validation=metrics(rows),
                    test=metrics(test[cls]),
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("models")
    args = p.parse_args()
    ort.preload_dlls(directory="")
    evaluate(args.root, Segmenter(args.models, True))
