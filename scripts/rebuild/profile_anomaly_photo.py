"""Measure first-photo incremental RSS and warm latency in a fresh Linux process."""
import argparse
import json
from pathlib import Path
from statistics import median
from threading import Event, Thread
from time import perf_counter

import psutil
from backend.engine.patchcore_runtime import evaluate, session


def measure(root):
    recipe = json.loads((root/"patchcore-input.json").read_text(encoding="utf-8"))
    source = Path(recipe["paths"][0])
    session(root)
    process = psutil.Process()
    baseline = process.memory_info().rss
    peak = [baseline]
    done = Event()
    def sample():
        while not done.is_set():
            peak[0] = max(peak[0], process.memory_info().rss)
            done.wait(.002)
    watcher = Thread(target=sample)
    watcher.start()
    times = []
    try:
        for _ in range(4):
            start = perf_counter()
            grid,_ = evaluate(root, source)
            times.append(perf_counter()-start)
            h,w = grid.shape
            del grid
    finally:
        done.set()
        watcher.join()
    result = dict(width=w,height=h,runtime="CPU ONNX",baselineMiB=baseline/2**20,
                  extraMiB=(peak[0]-baseline)/2**20,peakMiB=peak[0]/2**20,
                  firstMs=times[0]*1000,warmMedianMs=median(times[1:])*1000)
    (root/"profile.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    measure(parser.parse_args().root)
