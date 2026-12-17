"""Run registry on local disk: configuration, provenance, metrics as JSON lines, TensorBoard events.

No external services. A run directory contains::

    config.json        resolved configuration
    run.json           git commit and dirty flag, command line, manifest and shard checksums,
                       package versions, GPU models, world size, start time
    data.json          eligible rows per licence class and source; label vocabularies
    selection.jsonl    images drawn per source in each epoch (what the model actually saw)
    metrics.jsonl      one JSON object per logged step, drift and evaluation events
    tb/                TensorBoard event files (when tensorboard is installed)
    checkpoints/       ckpt-<step>/ directories, written atomically
    eval/              evaluation results
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

import torch

PACKAGES = ("torch", "torchvision", "timm", "numpy", "pillow", "safetensors", "scikit-learn", "tensorboard")


def git_state(start: Path) -> dict:
    def run(*args):
        try:
            return subprocess.run(["git", *args], cwd=start, capture_output=True, text=True, timeout=20,
                                  check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain", "--untracked-files=no")
    return {"commit": commit, "dirty": bool(status) if status is not None else None}


def environment() -> dict:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    gpus = []
    if torch.cuda.is_available():
        gpus = [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]
    return {"python": sys.version.split()[0], "platform": platform.platform(terse=True), "packages": versions,
            "cuda": torch.version.cuda, "cudnn": torch.backends.cudnn.version() if torch.cuda.is_available() else None,
            "visible_gpus": gpus, "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES")}


class Registry:
    def __init__(self, directory: str | Path, rank: int = 0):
        self.dir = Path(directory)
        self.rank = rank
        self.writer = None
        if rank == 0:
            (self.dir / "checkpoints").mkdir(parents=True, exist_ok=True)
            (self.dir / "eval").mkdir(exist_ok=True)
            try:
                from torch.utils.tensorboard import SummaryWriter
                self.writer = SummaryWriter(str(self.dir / "tb"))
            except Exception:  # noqa: BLE001 - TensorBoard is optional
                self.writer = None

    def write_json(self, name: str, payload: dict) -> None:
        if self.rank:
            return
        tmp = self.dir / f"{name}.part"
        tmp.write_text(json.dumps(payload, indent=1, sort_keys=True, default=str), encoding="utf-8")
        os.replace(tmp, self.dir / name)

    def start(self, config: dict, extra: dict) -> None:
        if self.rank:
            return
        self.write_json("config.json", config)
        runs = []
        if (self.dir / "run.json").exists():
            runs = json.loads((self.dir / "run.json").read_text(encoding="utf-8")).get("sessions", [])
        session = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "argv": sys.argv,
                   "git": git_state(Path(__file__).resolve().parent), "environment": environment(), **extra}
        self.write_json("run.json", {"sessions": runs + [session]})

    def append(self, name: str, record: dict) -> None:
        if self.rank:
            return
        with open(self.dir / name, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True, default=float) + "\n")

    def log(self, step: int, record: dict) -> None:
        if self.rank:
            return
        self.append("metrics.jsonl", {"step": step, "time": round(time.time(), 3), **record})
        if self.writer is not None:
            for key, value in record.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    self.writer.add_scalar(key, value, step)
            self.writer.flush()

    def close(self) -> None:
        if self.writer is not None:
            self.writer.close()


def read_jsonl(path: str | Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
