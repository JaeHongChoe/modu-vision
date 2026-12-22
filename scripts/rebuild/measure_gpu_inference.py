"""Model inference alone, CPU against GPU, for the graphs measure_inspection_throughput.py trained.

The product's inspection device setting (MODU_PATCH_ORT_DEVICE=cuda:N) needs onnxruntime with the CUDA execution
provider in the backend environment. Where that is missing, run this with an interpreter that has onnxruntime-gpu to
see what the GPU would change in the inference stage only. Prints one JSON line per graph.

  python scripts/rebuild/measure_gpu_inference.py MODEL_DIR [MODEL_DIR ...] [--runs 40]
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import time

import numpy as np
import onnxruntime as ort

GRAPHS = ("classifier.onnx", "detector.onnx", "segmenter.onnx", "patch.onnx", "patchcore.onnx")


def feeds(session, root):
    meta = {}
    for name in ("model_meta.json", "patchcore-input.json"):
        if (root / name).is_file():
            meta.update(json.loads((root / name).read_text(encoding="utf-8")))
    side = meta.get("input_size") or [meta.get("tileSize") or meta.get("imgsz") or 512] * 2
    if isinstance(side, int):
        side = [side, side]
    out = {}
    for item in session.get_inputs():
        shape = []
        for index, dim in enumerate(item.shape):
            if isinstance(dim, int) and dim > 0:
                shape.append(dim)
            elif index == 0:
                shape.append(1)
            elif index == 1:
                shape.append(3)
            else:
                shape.append(side[1] if index == len(item.shape) - 2 else side[0])
        dtype = np.float32 if "float" in item.type else np.int64
        out[item.name] = np.random.default_rng(0).random(shape).astype(dtype)
    return out


def timed(path, root, providers, runs):
    options = ort.SessionOptions()
    started = time.perf_counter()
    session = ort.InferenceSession(str(path), options, providers=providers)
    opened = time.perf_counter() - started
    data = feeds(session, root)
    for _ in range(5):
        session.run(None, data)
    times = []
    for _ in range(runs):
        started = time.perf_counter()
        session.run(None, data)
        times.append(time.perf_counter() - started)
    times.sort()
    return dict(provider=session.get_providers()[0], openMs=round(opened * 1000, 1),
                medianMs=round(statistics.median(times) * 1000, 2), p95Ms=round(times[int(.95 * (len(times) - 1))] * 1000, 2),
                input={k: list(v.shape) for k, v in data.items()})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--runs", type=int, default=40)
    args = parser.parse_args()
    available = ort.get_available_providers()
    for root in args.models:
        for name in GRAPHS:
            path = root / name
            if not path.is_file():
                continue
            row = dict(graph=name, load=os.getloadavg(), onnxruntime=ort.__version__,
                       cpu=timed(path, root, ["CPUExecutionProvider"], args.runs))
            if "CUDAExecutionProvider" in available:
                try:
                    row["cuda"] = timed(path, root, [("CUDAExecutionProvider", {"device_id": 0}), "CPUExecutionProvider"],
                                        args.runs)
                except Exception as exc:  # reported, not hidden
                    row["cuda"] = dict(error=f"{type(exc).__name__}: {exc}"[:300])
            else:
                row["cuda"] = dict(error="CUDAExecutionProvider not available", providers=available)
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
