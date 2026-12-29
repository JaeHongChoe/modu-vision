"""CPU ONNX inference with original-coordinate thresholded components."""

import io
from pathlib import Path
import uuid
import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw
from backend.engine.patchcore_tiles import score_map


def _options():
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    return options


def session(root):
    from .inspection_session import session as create_session
    return create_session(root / "patchcore.onnx", _options())


class Model:
    """An anomaly model held in memory. Every photo gets its own session, opened from the held bytes."""

    def __init__(self, root):
        self.root = root
        self.files = self.session = None

    def load_files(self, files):
        self.files = files
        self.session = files.session("patchcore.onnx", _options())  # serves the first photo

    def next_session(self):
        ready, self.session = self.session, None
        return ready or self.files.session("patchcore.onnx", _options())


def evaluate(root, source, shapes=(), model=None):
    from backend.api.v2 import model_description
    if model is None:
        cfg = model_description.file(root / "patchcore-input.json", required=True)
        engine = session(root)
    else:
        cfg = model_description.bound(model.files, "patchcore-input.json")
        engine = model.next_session()
    a = score_map(
        source, cfg, lambda b: engine.run(None, {engine.get_inputs()[0].name: b})[0]
    )
    peaks = []
    for shape in shapes:
        mask = Image.new("1", (a.shape[1], a.shape[0]))
        pts = [tuple(p) for p in shape["points"]]
        draw = ImageDraw.Draw(mask)
        if shape["shape_type"] == "rectangle":
            xs, ys = zip(*pts)
            draw.rectangle((min(xs), min(ys), max(xs), max(ys)), fill=1)
        else:
            draw.polygon(pts, fill=1)
        peaks.append(
            {
                "label": shape["label"],
                "score": float(a[np.asarray(mask)].max(initial=0)),
            }
        )
    return a, peaks


def render(a, threshold):
    mask = (a >= threshold).astype("uint8")
    import hashlib
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    regions = [
        dict(x=int(x), y=int(y), w=int(w), h=int(h), pixels=int(n))
        for x, y, w, h, n in stats[1:]
    ]
    for index, region in enumerate(regions, 1):
        x, y, w, h = (region[k] for k in ("x", "y", "w", "h"))
        area = labels[y:y+h, x:x+w] == index
        region["geometryScoreHash"] = hashlib.sha256(area.tobytes() + a[y:y+h, x:x+w][area].tobytes()).hexdigest()
    # Preserve subthreshold signals for human review. Warm pixels reach the
    # calibration threshold; cool pixels show variation below it.
    low = float(a.min())
    cool = np.clip((a - low) / max(threshold - low, 1e-8), 0, 1)
    hot = np.clip((a - threshold) / max(float(a.max()) - threshold, 1e-8), 0, 1)
    flagged = mask.astype(bool)
    rgba = np.empty((*a.shape, 4), np.uint8)
    rgba[:, :, 0] = np.where(flagged, 255, 0)
    rgba[:, :, 1] = np.where(flagged, 160 * (1 - hot), 170 * cool)
    rgba[:, :, 2] = np.where(flagged, 0, 255)
    rgba[:, :, 3] = np.where(flagged, 125 + 95 * hot, 90 * cool)
    encoded = io.BytesIO()
    Image.fromarray(rgba).save(encoded, format="PNG")
    return encoded.getvalue(), regions


def save_overlay(root, png):
    import hashlib
    import os

    key = hashlib.sha256(png).hexdigest()[:32]
    folder = root / "heatmaps"
    folder.mkdir(exist_ok=True)
    dest = folder / (key + ".png")
    if not dest.exists() or dest.read_bytes() != png:
        tmp = folder / uuid.uuid4().hex
        tmp.write_bytes(png)
        os.replace(tmp, dest)
    return key
