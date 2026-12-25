"""TEMPORARY: how long a collector stands under the spool lock when the file it places is in use, and whether the
gateway, which asks for the lock at the worst moment (just after the collector got it), still gets it in time."""
import json
import multiprocessing
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "gateway"), str(ROOT / "collector"), str(ROOT / "python")]
from collector import Armed, Spool  # noqa: E402
from line_platform import LOCK_SECONDS, replace_file, spool_lock  # noqa: E402


def place(folder, bound, rounds, go, held):
    """As Spool._place: lock, is it still armed, replace. With ``bound`` the file is in use all the time."""
    spool, armed, times = Spool(folder), Armed(1, "t", 0.0, 1e12), []
    for n in range(rounds):
        name = f"{n}.jpg"
        temporary = folder / f".{name}.tmp"
        temporary.write_bytes(b"x" * 300_000)
        reader = temporary.open("rb") if bound else None
        with spool_lock(folder, .5) as got:
            begun = time.monotonic()
            go.set()
            if got and spool._still_armed(armed):
                try:
                    replace_file(temporary, folder / name, begun + (bound or .05))
                except PermissionError:
                    pass
        times.append(time.monotonic() - begun)
        if reader:
            reader.close()
        time.sleep(.03)
    held.put(times)


def ms(values):
    values = sorted(values)
    return (f"median={statistics.median(values) * 1000:.1f} p99={values[int(.99 * (len(values) - 1))] * 1000:.1f} "
            f"max={values[-1] * 1000:.1f}")


if __name__ == "__main__":
    label, rounds = sys.argv[1], int(sys.argv[2])
    for bound in (None, .02, .03, .05, .07, .1):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "armed.json").write_text(json.dumps(dict(part=1, token="t", armedAt=0, deadlineAt=1e12)))
            go, held = multiprocessing.Event(), multiprocessing.Queue()
            worker = multiprocessing.Process(target=place, args=(folder, bound, rounds, go, held))
            worker.start()
            got, waits = 0, []
            for _ in range(rounds):
                go.wait(30)
                go.clear()
                begun = time.monotonic()
                with spool_lock(folder, LOCK_SECONDS) as mine:
                    waits.append(time.monotonic() - begun)
                got += mine
            times = held.get(timeout=60)
            worker.join()
        print(f"LOCK {label} bound={'none, file free' if bound is None else int(bound * 1000)} collector_held_ms {ms(times)} "
              f"gateway_got_lock={got}/{rounds} gateway_waited_ms {ms(waits)}", flush=True)
    os._exit(0)
