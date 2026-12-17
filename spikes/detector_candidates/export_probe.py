"""Export and CPU ONNX Runtime probe. Weights come from the operator's cache.

``DETECTOR_WEIGHTS_DIR`` holds files named as the catalogue (``rf-detr-nano.pth`` and
so on). Nothing is downloaded. A missing file is a recorded skip, not a fetch.
"""

from __future__ import annotations

import hashlib
import os
import time
import tracemalloc
from pathlib import Path

import numpy as np

from .catalog import CPU_EXPORT_TARGETS, FAMILIES

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def cache_dir():
    raw = os.environ.get("DETECTOR_WEIGHTS_DIR")
    return Path(raw) if raw else None


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def preprocess(image, size):
    arr = np.asarray(image.convert("RGB").resize((size, size)), dtype=np.float32) / 255
    arr = (arr - MEAN) / STD
    return np.transpose(arr, (2, 0, 1))[None]


def latency(session, tensor, repeats=3):
    name = session.get_inputs()[0].name
    for _ in range(1):
        session.run(None, {name: tensor})
    tracemalloc.start()
    start = time.perf_counter()
    for _ in range(repeats):
        outputs = session.run(None, {name: tensor})
    elapsed = (time.perf_counter() - start) / repeats
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return elapsed, peak, outputs


def probe_session(session, images, size):
    timings = []
    peak = 0
    outputs = []
    for image in images:
        elapsed, used, result = latency(session, preprocess(image, size))
        timings.append(elapsed)
        peak = max(peak, used)
        outputs.append(result)
    return {
        "input_size": size,
        "images": len(images),
        "seconds_per_image": sum(timings) / len(timings),
        "peak_bytes": peak,
    }


def framework_boxes(family, weights, image, size):
    """Run the publisher runtime when it is installed. Returns None if it is not."""
    if family != "rf-detr":
        return None
    try:
        from rfdetr import RFDETRNano, RFDETRSmall
    except ImportError:
        return None
    cls = {"rf-detr-nano": RFDETRNano, "rf-detr-small": RFDETRSmall}.get(weights)
    if cls is None:
        return None
    model = cls(pretrain_weights=str(weights), device="cpu")
    detections = model.predict(image, threshold=0.01)
    return np.concatenate([detections.xyxy, detections.confidence[:, None]], axis=1)


def compare(framework, exported, tolerance=1e-3):
    if framework is None or exported is None:
        return {"equal": None, "reason": "one side missing"}
    if framework.shape != exported.shape:
        return {"equal": False, "reason": f"shape {framework.shape} != {exported.shape}"}
    gap = float(np.max(np.abs(framework - exported)))
    return {"equal": gap <= tolerance, "max_abs": gap}


def record_skip(name, reason):
    return {"name": name, "status": "skipped", "reason": reason}


def available_targets():
    cache = cache_dir()
    found = []
    if cache is None:
        return found
    for family in FAMILIES.values():
        for item in family["weights"]:
            if item["name"] not in CPU_EXPORT_TARGETS:
                continue
            path = cache / f"{item['name']}.pth"
            if path.is_file():
                found.append((item, path))
    return found
