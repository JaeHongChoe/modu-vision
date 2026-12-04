"""Serialize GPU fits across benchmark processes in this worktree on the Linux server."""
from contextlib import contextmanager
import os
from pathlib import Path


@contextmanager
def gpu_fit(enabled=True):
    if not enabled:
        yield
        return
    import fcntl
    directory = os.environ["TMPDIR"]
    with (Path(directory) / "inspection-benchmark-gpu.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
