"""Load project-owned ONNX tiles once for an inspection run."""

import base64
import hashlib
import os
from pathlib import Path
from functools import cached_property
import onnxruntime as ort
from backend.engine import model_files
from backend.engine.patch_inspection import inspect


def load(root):
    from backend.api.v2 import model_description
    graph = root / "patch.onnx"
    if not graph.is_file():
        return None
    meta = root / "model_meta.json"
    if (
        graph.is_symlink()
        or meta.is_symlink()
        or root.is_symlink()
        or root.parent.is_symlink()
    ):
        raise ValueError("Invalid model path")
    return Runtime(graph, model_description.file(meta, required=True))


class Runtime:
    files = None  # model_files.ModelFiles once bound

    def __init__(self, graph, meta):
        self.graph = graph
        self.meta = meta

    @staticmethod
    def _options():
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        return options

    def load_files(self, files):
        from backend.api.v2 import model_description
        self.meta = model_description.bound(files)
        self.session = files.session("patch.onnx", self._options())

    @cached_property
    def session(self):
        from .inspection_session import session
        return session(self.graph, self._options())

    def predict(self, source, overlay=True):
        return inspect(
            source,
            self.meta,
            lambda x: self.session.run(None, {"tiles": x})[0],
            overlay,
        )


def save_overlay(root, result):
    from backend.api.v2.image_cache import write

    overlay = result.get("heatmapOverlay")
    if not overlay:
        return None
    data = base64.b64decode(overlay.split(",", 1)[1], validate=True)
    key = hashlib.sha256(data).hexdigest()
    folder = root / "patch-heatmaps"
    path = folder / (key + ".jpg")
    if any(p.is_symlink() for p in (root.parent, root, folder, path)):
        raise ValueError("Invalid heatmap path")
    if not path.is_file() or path.read_bytes() != data:
        write(path, data)
    return key


def prove_rows(root, recipe, rows):
    from backend.api.v2.model_manifests import prove_inputs

    prove_inputs(root.name, recipe["task"], [
        (row[0], row[3] if len(row) > 4 else None, row[4] if len(row) > 4 else Path(row[0]).name) for row in rows],
        recipe.get("snapshotDigests"))


def evaluate(root, recipe, rows, cancelled=None):
    prove_rows(root, recipe, rows)
    model = load(root)
    evidence = []
    for row in rows:
        path, truth, split = row[:3]
        if cancelled and cancelled.is_set():
            return []
        result = model.predict(path)
        if recipe["task"] == "segmentation":
            from PIL import Image
            import numpy as np

            with Image.open(truth) as mask:
                ids = np.asarray(mask)
                defect = bool(((ids > 0) & (ids < 255)).any())
        elif recipe["task"] == "classification":
            defect = truth not in recipe["normal_classes"]
        else:
            defect = bool(truth)
        extra = {}
        if recipe["task"] == "classification":
            extra.update(
                truth=truth,
                prediction=result.get("prediction"),
                confidence=result.get("confidence"),
            )
        else:
            extra.update(photoId=row[3])
        evidence.append(
            dict(
                **extra,
                name=row[4] if len(row) > 4 else Path(path).name,
                split=split,
                candidates=result["candidates"],
                heatmapKey=save_overlay(root, result),
                defective=defect,
                score=result["score"],
                verdict=result["verdict"],
                verdictAtThreshold=result.get("verdictAtThreshold"),
            )
        )
    return evidence
