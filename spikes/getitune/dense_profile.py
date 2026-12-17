"""Profile decoding, tiling, inference and merging on one photo at a time."""

import argparse
import json
import os
from pathlib import Path
from statistics import mean
import subprocess
import threading
import time

import numpy as np
import onnxruntime as ort
from PIL import Image
import psutil

from backend.engine.getitune_portable import detect
from backend.engine.inspection_session import session
from backend.engine.inspection_tiles import windows
from backend.engine.segmentation_geometry import run_mask, tile_geometry


def profile(root):
    gpu = os.environ.get("MODU_PATCH_ORT_DEVICE", "cpu") != "cpu"
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    meta = json.loads((root / "model_meta.json").read_text())
    recipe = json.loads((root / "getitune-input.json").read_text())
    segment = recipe["task"] == "segmentation"
    process = psutil.Process()
    initial = process.memory_info().rss
    runtime = session(
        root / ("segmenter.onnx" if segment else "detector.onnx"), options if segment else None
    )
    photos = [r[0] for r in recipe["rows"] if r[2] == "val"][:20]

    def run(path):
        with Image.open(path) as im:
            if segment:
                run_mask(runtime, meta, im)
                tile, overlap = tile_geometry(meta, im.size)
            else:
                detect(runtime, meta, im)
                tile, overlap = meta.get("tileSize"), meta.get("tileOverlap")
            return (
                len(list(windows(im.size, tile, overlap)))
                if tile and overlap is not None
                else 1
            )

    run(photos[0])
    rss, vram, durations, tiles = [], [], [], []
    done = threading.Event()

    def sample():
        while not done.is_set():
            rss.append(process.memory_info().rss)
            if gpu:
                output = subprocess.check_output(
                    [
                        "nvidia-smi",
                        "--query-compute-apps=pid,used_memory",
                        "--format=csv,noheader,nounits",
                    ],
                    text=True,
                )
                for line in output.splitlines():
                    pid, used = line.split(",")
                    if int(pid) == process.pid:
                        vram.append(int(used))
            done.wait(0.05)

    thread = threading.Thread(target=sample)
    thread.start()
    try:
        for path in photos:
            start = time.perf_counter()
            tiles.append(run(path))
            durations.append(time.perf_counter() - start)
    finally:
        done.set()
        thread.join()
    return dict(
        device="gpu" if gpu else "cpu",
        photos=len(photos),
        meanSeconds=mean(durations),
        p90Seconds=float(np.percentile(durations, 90)),
        meanViews=mean(tiles),
        peakProcessMiB=max(rss) / 2**20,
        additionalProcessMiB=(max(rss) - initial) / 2**20,
        peakGPUProcessMiB=max(vram, default=None),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    print(json.dumps(profile(p.parse_args().model)))
