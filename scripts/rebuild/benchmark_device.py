"""Serialize GPU fits across benchmark processes in this worktree on the Linux server."""
from contextlib import contextmanager
import os
import subprocess
from time import sleep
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


def wait_for_gpu():
    while True:
        if os.getloadavg()[0] <= 40:
            listing = subprocess.check_output([
                "nvidia-smi", "--query-gpu=uuid,memory.used,utilization.gpu", "--format=csv,noheader,nounits",
            ], text=True, encoding="utf-8", errors="replace")
            busy = subprocess.check_output([
                "nvidia-smi", "--query-compute-apps=gpu_uuid", "--format=csv,noheader",
            ], text=True, encoding="utf-8", errors="replace").splitlines()
            for line in listing.splitlines():
                uuid, memory, utilization = (field.strip() for field in line.split(","))
                if uuid not in busy and int(memory) < 64 and int(utilization) == 0:
                    return uuid
        sleep(30)
