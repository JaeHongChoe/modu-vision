"""Export isolated benchmark score heads, time all in fresh CPU ONNX processes."""

import csv
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from threading import Event, Thread
from time import perf_counter, process_time
from statistics import median


def export(root, dest, spatial_control=False, official_budget=False):
    import torch
    from backend.engine.patchcore_fit import fit

    if spatial_control:
        from backend.engine import patchcore_fit

        class WithoutPooling(patchcore_fit.PatchcoreModel):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.feature_pooler = torch.nn.Identity()

        patchcore_fit.PatchcoreModel = WithoutPooling

    class Outputs(torch.nn.Module):
        def __init__(self, model):
            super().__init__()
            self.model = model

        def forward(self, x):
            result = self.model(x)
            return result.anomaly_map, result.pred_score

    with (root / "split_csv/1cls.csv").open(encoding="utf-8") as f:
        paths = sorted(
            root / r["image"] for r in csv.DictReader(f) if r["object"] == "candle" and r["split"] == "train"
        )
    random.Random(42).shuffle(paths)
    train = paths[:96]
    profile_photo = paths[96]
    bank_limit = 1536
    if official_budget:
        n_calibration = round(len(paths) * 0.1)
        train = paths[n_calibration:]
        profile_photo = paths[0]
        bank_limit = 4096
    dest.mkdir(parents=True, exist_ok=True)
    with torch.inference_mode():
        for scale in (1,) if spatial_control else (1, 2):
            torch.manual_seed(42)
            wrapper = fit(
                train,
                "cuda",
                512,
                32,
                backbone="wide_resnet50_2",
                mode="whole",
                samples_per_tile=scale * 256,
                bank_size=scale * bank_limit,
                candidate_limit=scale * bank_limit * 4,
            )
            heads = ["map", "raw", "weighted"] if scale == 1 else ["budget"]
            if official_budget:
                heads = [f"official-{scale}x"]
            for head in ["no-pool"] if spatial_control else heads:
                wrapper.model.num_neighbors = 9 if head == "weighted" else 1
                net = Outputs(wrapper.model) if head in ("raw", "weighted") else wrapper
                path = dest / (head + ".onnx")
                torch.onnx.export(
                    net, torch.zeros(1, 3, 512, 512, device="cuda"), str(path), opset_version=17, dynamo=False
                )
                subprocess.run(
                    [
                        os.environ["VISION_AI_PYTHON"],
                        "-m",
                        "scripts.rebuild.profile_patchcore_candidates",
                        "time",
                        str(path),
                        str(profile_photo),
                    ],
                    check=True,
                )


def measure(path, image, gpu=False):
    import numpy as np
    import onnxruntime as ort
    import psutil
    from backend.engine.patchcore_tiles import score_map

    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 4
    if gpu:
        from backend.engine.inspection_session import session
        if os.getenv("MODU_PATCH_ORT_DEVICE") != "cuda:0" or not os.getenv("CUDA_VISIBLE_DEVICES"):
            raise ValueError("Select a single idle GPU for profiling")
        engine = session(path, opt)
    else:
        engine = ort.InferenceSession(str(path), opt, providers=["CPUExecutionProvider"])
    size = engine.get_inputs()[0].shape[-1]
    proc = psutil.Process()
    rss = proc.memory_info().rss
    peak = [rss]
    gpu_memory = []
    if gpu:
        import pynvml
        pynvml.nvmlInit()
        device = os.environ["CUDA_VISIBLE_DEVICES"]
        handle = (pynvml.nvmlDeviceGetHandleByIndex(int(device)) if device.isdecimal()
                  else pynvml.nvmlDeviceGetHandleByUUID(device))
        def owned_memory():
            return sum(p.usedGpuMemory for p in pynvml.nvmlDeviceGetComputeRunningProcesses(handle)
                       if p.pid == os.getpid())
        gpu_memory.append(owned_memory())
    stop = Event()

    def sample():
        while not stop.is_set():
            peak[0] = max(peak[0], proc.memory_info().rss)
            if gpu:
                gpu_memory.append(owned_memory())
            stop.wait(0.002)

    thread = Thread(target=sample)
    thread.start()
    cpu, wall = [], []

    def forward(batch):
        outputs = engine.run(None, {engine.get_inputs()[0].name: batch})
        if len(outputs) > 1 and not np.isfinite(outputs[1]).all():
            raise ValueError("Non-finite photo score")
        return outputs[0]

    try:
        for _ in range(4):
            a, b = process_time(), perf_counter()
            score_map(image, dict(tileSize=size, overlap=32, inputMode="whole"), forward).max()
            cpu.append(process_time() - a)
            wall.append(perf_counter() - b)
    finally:
        stop.set()
        thread.join()
    print(
        json.dumps(
            dict(
                head=path.stem,
                cpuMs=1000 * median(cpu[1:]),
                wallMs=1000 * median(wall[1:]),
                **(dict(gpuSessionMiB=gpu_memory[0] / 2**20, gpuPeakMiB=max(gpu_memory) / 2**20) if gpu else {}),
                sessionMiB=rss / 2**20,
                extraMiB=(peak[0] - rss) / 2**20,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    if sys.argv[1] in ("time", "time-gpu"):
        measure(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[1] == "time-gpu")
    else:
        export(
            Path(sys.argv[1]),
            Path(sys.argv[2]),
            "--without-pooling" in sys.argv[3:],
            "--official-budget" in sys.argv[3:],
        )
