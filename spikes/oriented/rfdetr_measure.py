"""Evaluate a frozen OBB graph and both archived baselines on identical photos."""
import argparse
import json
from pathlib import Path
import time

import numpy as np
import onnxruntime as ort
from PIL import Image

from backend.engine.getitune_portable import detect
from backend.engine.oriented_geometry import RotatedBox
from backend.engine.oriented_metrics import summarize
from backend.engine.oriented_portable import refine


def run(recipe, graph, baseline, provider):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    def session(path):
        result = ort.InferenceSession(str(path), options, providers=[provider])
        if result.get_providers()[0] != provider:
            raise RuntimeError(f"{provider} unavailable")
        return result
    cfg = json.loads(recipe.read_text(encoding="utf-8"))
    legacy = json.loads((baseline / "model_meta.json").read_text(encoding="utf-8"))
    native = dict(classes=cfg["classes"], input_size=[384,384], engine="rfdetr_obb", score_floor=.01, numSelect=300)
    sessions = session(graph), session(baseline / "detector.onnx"), session(baseline / "orientation.onnx")
    for name in ("axis", "legacy", "native"):
        rows, durations = [], []
        def predict(im):
            boxes, _ = detect(sessions[0] if name == "native" else sessions[1], native if name == "native" else legacy, im)
            if name == "legacy":
                refine(im, boxes, sessions[2])
            elif name == "axis":
                for b in boxes:
                    w,h = b["w"],b["h"]
                    b["rotated"] = RotatedBox(cx=b["x"]+w/2, cy=b["y"]+h/2, width=max(w,h), height=min(w,h),
                                              angle=0 if w>=h else -90).model_dump()
            return boxes
        for path, _, split, *_ in cfg["rows"]:
            if split != "test":
                continue
            with Image.open(path) as im:
                if not rows:
                    predict(im.copy())
                start = time.perf_counter()
                boxes = predict(im)
                durations.append((time.perf_counter()-start)*1000)
                rows.append((cfg["orientedLabels"][path], boxes))
        print(json.dumps(dict(model=name, ms=float(np.mean(durations)), **summarize(rows,cfg["classes"],(1,3,5)))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("recipe","graph","baseline"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--provider", default="CPUExecutionProvider")
    run(**vars(parser.parse_args()))
