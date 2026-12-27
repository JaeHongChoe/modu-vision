"""Whether the server can use the training device it was started for (service-readiness S3).

The server is started with ``--device`` (``auto``, ``cpu`` or ``cuda[:n]``). ``auto`` falls back to the CPU on
purpose, so only an explicit CUDA choice can be unusable. The isolated trainer interpreter is asked how many CUDA
devices it sees; the answer is kept for a short time so the home screen and the GPU page can poll it cheaply.
The same sentence is used by the training preflight, the GPU page and the home screen.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

UNAVAILABLE = "서버가 설정된 GPU를 쓸 수 없어 학습을 시작할 수 없습니다."
UNCHECKED = "서버가 설정된 GPU를 쓸 수 있는지 확인하지 못해 학습을 시작할 수 없습니다."
ACTION = ("관리자는 서버에서 GPU 드라이버와 장치 상태를 확인하고, 서버 시작 설정의 장치 지정을 점검한 뒤 "
          "서버를 다시 시작하십시오.")
CACHE_SECONDS = 60.0

_lock = threading.Lock()
_cache: dict[tuple, tuple[float, int | None]] = {}


class TrainingDevice(BaseModel):
    """``state``: ``ok`` the configured device is usable, ``cpu`` the server trains on the CPU by its setting,
    ``unavailable`` the configured GPU cannot be used, ``unchecked`` the trainer could not be asked,
    ``engine_missing`` the task's training environment is not installed (task_availability)."""
    state: Literal["ok", "cpu", "unavailable", "unchecked", "engine_missing"]
    preference: str
    visibleDevices: int | None = None
    message: str | None = None
    action: str | None = None


def preference(request) -> str:
    return getattr(request.app.state, "device_preference", None) or "auto"


# A preflight may try several models. Read the selected GPU once, in the same interpreter
# that already checks visibility. Never put its free memory in the device count cache.
_memory = ContextVar("preflight_memory", default=None)


@contextmanager
def memory_snapshot(preference):
    token = _memory.set((requested_index(preference) or 0, {}))
    try:
        yield
    finally:
        _memory.reset(token)


def _probe(python: str) -> int | None:
    """How many CUDA devices the trainer interpreter sees; None when it cannot be asked."""
    snapshot = _memory.get()
    command = "import torch; n=torch.cuda.device_count() if torch.cuda.is_available() else 0; print(n)"
    if snapshot is not None:
        index, readings = snapshot
        command += (f"\nif n > {index}:\n try: print(torch.cuda.mem_get_info({index})[0])"
                    "\n except (RuntimeError, AssertionError): pass")
    try:
        lines = subprocess.check_output([python, "-I", "-c", command], text=True, encoding="utf-8",
                                        timeout=30).splitlines()
        if snapshot is not None:
            readings[python, index] = int(lines[1]) if len(lines) > 1 else None
        return int(lines[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def free_bytes(variable, index):
    python = os.environ[variable]
    snapshot = _memory.get()
    if snapshot is not None and (python, index) in snapshot[1]:
        free = snapshot[1][python, index]
        if free is None:
            raise ValueError("GPU memory unknown")
        return free
    return int(subprocess.check_output(
        [python, "-I", "-c", "import sys, torch; print(torch.cuda.mem_get_info(int(sys.argv[1]))[0])", str(index)],
        timeout=30, text=True, encoding="utf-8"))


def visible_devices(python: str, *, fresh: bool = False) -> int | None:
    key = (python, os.environ.get("CUDA_VISIBLE_DEVICES"))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and not fresh and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    count = _probe(python)
    with _lock:
        _cache[key] = (time.monotonic(), count)
    return count


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def requested_index(choice: str) -> int | None:
    match = re.fullmatch(r"cuda(?::([0-9]+))?", choice)
    return int(match[1] or 0) if match else None


def status(request, *, variable: str = "MODU_GETITUNE_PYTHON", fresh: bool = False) -> dict:
    """The training device state. Never raises; an unconfigured trainer is reported elsewhere (engine setup)."""
    choice = preference(request)
    if not choice.startswith("cuda"):
        return TrainingDevice(state="cpu" if choice == "cpu" else "ok", preference=choice).model_dump()
    python = os.environ.get(variable, "")
    if not Path(python).is_absolute() or not Path(python).is_file():
        return TrainingDevice(state="ok", preference=choice).model_dump()
    count = visible_devices(python, fresh=fresh)
    if count is None:
        return TrainingDevice(state="unchecked", preference=choice, message=UNCHECKED, action=ACTION).model_dump()
    index = requested_index(choice)
    if index is None or index >= count:
        return TrainingDevice(state="unavailable", preference=choice, visibleDevices=count,
                              message=UNAVAILABLE, action=ACTION).model_dump()
    return TrainingDevice(state="ok", preference=choice, visibleDevices=count).model_dump()


def used(request, variable: str = "MODU_GETITUNE_PYTHON") -> str:
    """``cpu`` or ``cuda``: what a training started now would run on. ``auto`` depends on the GPUs that work today,
    so the setting alone does not say it. ``unknown`` when the trainer cannot be asked."""
    choice = preference(request)
    if choice != "auto" and not choice.startswith("cuda"):
        return "cpu"
    count = visible_devices(os.environ.get(variable, ""))
    if count is None:
        return "unknown"
    if choice == "auto":
        return "cuda" if count else "cpu"
    index = requested_index(choice)
    return "cuda" if index is not None and index < count else "unknown"


def problem(request) -> dict | None:
    """The device state only when training cannot start because of it."""
    current = status(request)
    return current if current["state"] in ("unavailable", "unchecked") else None


def frozen_memory(state, defaults):
    """Additional RAM for the worker and frozen ResNet-18 fit, including standardization and the solver."""
    if defaults.get("frozen_backbone") != "resnet18":
        return None
    import psutil
    from backend.engine.dense_auto import memory_limit
    from backend.engine.patchcore_budget import available_host_bytes
    from .scratch_recipe import training_photos

    # 3 levels, 2x2 average and maximum pooling, float32. Allow four copies for the
    # folds and float64 solver. See training-memory-2026-12-27.md for both processes.
    row = (128 + 256 + 512) * 2 * 2 * 2 * 4
    required = 1536 * 1024**2 + training_photos(state) * row * 4
    available = available_host_bytes(psutil.virtual_memory().available)
    limit = memory_limit(available)
    return dict(estimatedBytes=required, availableBytes=available, limitBytes=limit, fits=required <= limit)


def check_frozen_memory(state, defaults):
    from .training_options import invalid
    memory = frozen_memory(state, defaults)
    if memory and not memory["fits"]:
        invalid(f"빠른 분류에 필요한 서버 메모리가 부족합니다. 예상 사용량 {memory['estimatedBytes']:,} B, "
                f"가용 메모리 {memory['availableBytes']:,} B, 한도(가용 메모리의 80%) {memory['limitBytes']:,} B입니다. "
                "다른 작업이 끝난 뒤 다시 학습하십시오.")
