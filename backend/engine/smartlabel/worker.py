"""Private JSON-lines worker launched with MODU_SMARTLABEL_PYTHON."""

import base64
import io
import json
import logging
import os
import sys

import cv2
import numpy as np
from PIL import Image, ImageOps

from .model import Segmenter


def tile(size, x, y):
    width, height = size
    left = max(0, min(int(x) - 512, width - 1024))
    top = max(0, min(int(y) - 512, height - 1024))
    return left, top, min(width, left + 1024), min(height, top + 1024)


def pixel_hull(vertices):
    centers = cv2.convexHull(vertices).reshape(-1, 2)
    corners = np.array([[0, 0], [0, 1], [1, 0], [1, 1]], dtype=centers.dtype)
    cells = (centers[:, None] + corners).reshape(-1, 2)
    return cv2.convexHull(cells)


def calculate(model, req):
    path = req["path"]
    crop = tuple(req["crop"]) if req.get("crop") else None
    identity = req["digest"], crop
    features = model.cached(*identity)
    if features is None:
        with Image.open(path) as raw:
            if raw.width * raw.height > 65_000_000:
                raise ValueError("사진 크기 제한을 초과했습니다.")
            image = ImageOps.exif_transpose(raw)
            features = model.embedding(identity[0], image, crop)
    if req.get("signature"):
        vector = features["image_embed"].mean(axis=(0, 2, 3))
        return {"signature": (vector / max(1e-12, np.linalg.norm(vector))).tolist()}
    if req.get("embed"):
        return {"ready": True}
    left, top, right, bottom = crop or (0, 0, *req["size"])
    size = right - left, bottom - top
    previous = None
    if req.get("previous"):
        with Image.open(io.BytesIO(base64.b64decode(req["previous"]))) as im:
            previous = im.crop((left, top, right, bottom))
    coords = [(x - left, y - top) for x, y in req["coords"]]
    mask, score = model.predict(features, size, coords, req["labels"], previous)
    binary = np.asarray(mask, np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return {"empty": True}
    vertices = np.concatenate(contours)
    x, y, w, h = cv2.boundingRect(vertices)
    offset = np.array([left, top])
    rotated = cv2.boxPoints(cv2.minAreaRect(pixel_hull(vertices))) + offset
    polygons = []
    for contour in contours:
        outline = cv2.approxPolyDP(contour, 1, True)
        if cv2.contourArea(outline) == 0:
            outline = pixel_hull(contour)
        polygons.append((outline.reshape(-1, 2) + offset).tolist())
    full = Image.new("1", tuple(req["size"]))
    full.paste(Image.fromarray(mask), (left, top))
    stream = io.BytesIO()
    full.save(stream, format="PNG")
    return dict(
        maskPng=base64.b64encode(stream.getvalue()).decode("ascii"),
        polygons=polygons,
        tightBox=[left + x, top + y, w, h],
        rotatedBox=rotated.tolist(),
        score=score,
    )


def main():
    gpu = os.getenv("MODU_SMARTLABEL_DEVICE", "cpu") == "cuda"
    if gpu:
        import onnxruntime

        onnxruntime.preload_dlls(directory="")
    model = Segmenter(os.environ["MODU_SMARTLABEL_MODELS"], gpu)
    for line in sys.stdin:
        try:
            result = calculate(model, json.loads(line))
            output = json.dumps(result, allow_nan=False)
        except Exception:
            logging.exception("Smart labeling worker request failed")
            output = json.dumps({"error": "engine_failure"})
        print(output, flush=True)


if __name__ == "__main__":
    main()
