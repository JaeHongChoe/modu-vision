"""day_run.py with a look into the server every few minutes: who holds its memory, its files and its connections.

    python backend/tests/bench_held_memory_2026_12_30.py [--every 300] [--plain] --out DIR --hours .5 --line

(the other arguments are those of ``scripts/acceptance/day_run.py``)

``DIR/holders.jsonl`` has one line for each look: the largest holders by where they were allocated, what Python, malloc and
the process say of the memory (Python's part counts from the first look, a minute after the start), the open files by kind, the database connections that are held by who opened them, the threads, and
the caches and collections of the product with the most entries. Tracing makes the server slower and larger
(``tracing``): compare two runs of this file, never one with a run without it. The line is opened in the
measured server only: the shipped release refuses every request of a line, and one every two seconds belongs to the load.
That is why this file lies with the tests and not with the acceptance scripts, which open no lock.

``--plain`` compares speed: nothing is traced, a look only asks malloc and the process, ``DIR/requests.jsonl`` has the
time of every request, and the run ends with its last minute, without the comparison, the backup and the restore."""
import ctypes
import faulthandler
import functools
import gc
import json
import os
from collections import Counter
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import tracemalloc

ROOT = Path(__file__).resolve().parents[2]
FRAMES = 6
opened = {}   # id of a connection -> who opened it


def place(frame):
    return f"{frame.filename.replace(str(ROOT) + '/', '')}:{frame.lineno}"


def connect(*args, _connect=sqlite3.connect, **kwargs):
    db = _connect(*args, **kwargs)
    own = [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_stack(limit=14)[:-1] if "/backend/" in f.filename and f.filename != __file__]
    opened[id(db)] = " < ".join(reversed(own[-3:])) or "outside the product"
    return db


def connections():
    """The connections that something still holds, by who opened them. They are not asked whether they are open: any question
    waits for the lock of a statement that is running, which waits for Python, and the service stands still."""
    return Counter(opened.get(id(one), "unknown") for one in gc.get_objects() if type(one) is sqlite3.Connection)


def files():
    found = Counter()
    for fd in os.listdir("/proc/self/fd"):
        try:
            name = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue
        name = re.sub(r"[0-9a-f]{12,}", "#", Path(name).name if name.startswith("/") else name.partition(":")[0])
        found[re.sub(r"\d+", "#", name)] += 1
    return found


def malloc():
    class Info(ctypes.Structure):
        _fields_ = [(n, ctypes.c_size_t) for n in "arena ordblks smblks hblks hblkhd usmblks fsmblks uordblks fordblks keepcost".split()]
    call = ctypes.CDLL(None).mallinfo2
    call.restype = Info
    info = call()
    return dict(heap=info.arena, mapped=info.hblkhd, used=info.uordblks, free=info.fordblks)


def collections():
    """The product's caches and collections at module level, by their number of entries."""
    found = Counter()
    for name, module in list(sys.modules.items()):
        if not name.startswith("backend"):
            continue
        for key, value in list(vars(module).items()):
            if isinstance(value, functools._lru_cache_wrapper):
                found[f"{name}.{key} (cache)"] = value.cache_info().currsize
            elif isinstance(value, dict | list | set) or hasattr(value, "__len__") and type(value).__module__ == "collections":
                try:
                    found[f"{name}.{key}"] = len(value)
                except TypeError:
                    pass
    return found


def plain(out, start):
    status = Path("/proc/self/status").read_text(encoding="utf-8")
    with out.open("a", encoding="utf-8") as stream:
        print(json.dumps(dict(minute=round((time.monotonic() - start) / 60, 1), time=time.time(), malloc=malloc(),
                              rss=int(re.search(r"VmRSS:\s+(\d+)", status)[1]) * 1024,
                              arenas=os.environ.get("MALLOC_ARENA_MAX"), load=os.getloadavg())), file=stream)


def look(out, start):
    begun = time.monotonic()
    gc.collect()
    status = Path("/proc/self/status").read_text(encoding="utf-8")
    rollup = Path("/proc/self/smaps_rollup").read_text(encoding="utf-8")
    shot = tracemalloc.take_snapshot()
    python, _ = tracemalloc.get_traced_memory()
    by = [dict(at=place(s.traceback[0]), bytes=s.size, blocks=s.count) for s in shot.statistics("lineno")[:40]]
    ways = [dict(way=[place(f) for f in reversed(s.traceback)], bytes=s.size, blocks=s.count) for s in shot.statistics("traceback")[:25]]
    del shot
    types = Counter(type(one).__name__ for one in gc.get_objects()).most_common(20)
    row = dict(minute=round((time.monotonic() - start) / 60, 1), rss=int(re.search(r"VmRSS:\s+(\d+)", status)[1]) * 1024,
               anonymous=int(re.search(r"Anonymous:\s+(\d+)", rollup)[1]) * 1024, python=python,
               tracing=tracemalloc.get_tracemalloc_memory(), malloc=malloc(), holders=by, ways=ways, types=types,
               connections=connections().most_common(), files=files().most_common(),
               threads=Counter(re.sub(r"\d+", "#", t.name) for t in threading.enumerate()).most_common(),
               collections=collections().most_common(30))
    row["seconds"] = round(time.monotonic() - begun, 1)
    with out.open("a", encoding="utf-8") as stream:
        print(json.dumps(row), file=stream)


def serve(out, every, traced, arguments):
    if traced:
        sqlite3.connect = connect
    sys.path[0] = str(ROOT)   # not this folder
    from backend import release_gate, team_server
    release_gate.LINE = True

    stuck = out.with_name("stuck.txt").open("w", encoding="utf-8")

    def rounds():
        start = time.monotonic()
        # What the imports hold does not grow, and tracing it made every look last more than a minute.
        time.sleep(min(60, every))
        if traced:
            tracemalloc.start(FRAMES)
        while True:
            faulthandler.dump_traceback_later(120, file=stuck)   # where every thread is, if a look does not end
            try:
                (look if traced else plain)(out, start)
            except Exception:
                traceback.print_exc()
            faulthandler.cancel_dump_traceback_later()
            time.sleep(every)

    threading.Thread(target=rounds, name="HeldMemory", daemon=True).start()
    sys.argv = ["team_server", *arguments]
    team_server.main()


def main():
    if sys.argv[1:2] == ["--server"]:
        return serve(Path(sys.argv[2]), float(sys.argv[3]), sys.argv[4] == "traced", sys.argv[5:])
    every = "300"
    if sys.argv[1:2] == ["--every"]:
        every = sys.argv[2]
        del sys.argv[1:3]
    traced = "--plain" not in sys.argv
    if not traced:
        sys.argv.remove("--plain")
    out = Path(sys.argv[sys.argv.index("--out") + 1]).resolve() / "holders.jsonl"
    sys.path[0] = str(ROOT / "scripts/acceptance")
    import day_run
    start = subprocess.Popen

    def popen(command, *args, **kwargs):
        if list(command[1:4]) == ["-m", "backend.team_server", "serve"]:
            command = [command[0], __file__, "--server", str(out), every, "traced" if traced else "plain", *command[3:]]
        return start(command, *args, **kwargs)

    if not traced:
        measure = day_run.Plant.measure

        def measured(plant, kind, begun, status):
            row = [kind, round(time.time(), 2), round((day_run.clock() - begun) * 1000, 1), status]
            measure(plant, kind, begun, status)
            with plant.lock, out.with_name("requests.jsonl").open("a", encoding="utf-8") as stream:
                print(json.dumps(row), file=stream)

        day_run.Plant.measure = measured
        day_run.Plant.finish = day_run.Plant.assess = lambda plant: None
    subprocess.Popen = popen
    return day_run.main()


if __name__ == "__main__":
    sys.exit(main())
