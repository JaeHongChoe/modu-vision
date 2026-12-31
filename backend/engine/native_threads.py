"""Native pool sizes for both package imports and isolated engine scripts."""
import os


def allowed_threads(wanted: int) -> int:
    # A larger request can leave a native team waiting for workers OpenMP cannot start.
    try:
        available = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        available = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    try:
        ceiling = int(os.environ.get("OMP_THREAD_LIMIT", "0"))
    except ValueError:
        ceiling = 0
    if ceiling > 0:
        available = min(available, ceiling)
    return min(wanted, available)
