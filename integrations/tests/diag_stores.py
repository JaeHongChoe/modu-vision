"""Diagnosis only: how long the two stores of a part take, 200 parts, in the order of the gateway."""
import sqlite3
import statistics
import sys
import tempfile
import time

import gateway
from modu_line import Decision
from receipts import Receipts

N = int(sys.argv[1])
with tempfile.TemporaryDirectory(dir=sys.argv[2] if sys.argv[2:] else None, ignore_cleanup_errors=True) as folder:
    store = Receipts(folder)
    store.startup()
    db = store._open()
    print("STORES", sys.platform, "sqlite", sqlite3.sqlite_version, "synchronous", db.execute("pragma synchronous").fetchone()[0],
          "journal", db.execute("pragma journal_mode").fetchone()[0], "fullfsync", db.execute("pragma fullfsync").fetchone())
    first, second, stores = [], [], []
    for name in ("_record", "_store"):
        def timed(rows, write=getattr(store, name)):
            if rows:
                start = time.perf_counter()
                write(rows)
                stores.append(time.perf_counter() - start)
        setattr(store, name, timed)
    for n in range(1, N + 1):
        part = gateway.Part(n, f"t-{n}", 0, (n, 1, n))
        part.program = 1
        start = time.perf_counter()
        store.register(part)
        store.show(part)
        part.record.stored.result(60)
        first.append(time.perf_counter() - start)
        store.identify(part.record, str(n))
        part.decision = Decision("합격", [], [], f"{n:032x}", str(n), "model", "v1", "criterion")
        store.decide(part.record, part.decision)
        part.written.append(1)
        start = time.perf_counter()
        store.show(part).result(60)
        second.append(time.perf_counter() - start)
        store.end(part, 1)
        while store.writer is not None:
            time.sleep(.001)
    for name, values in (("before the photo", first), ("before the pass", second), ("one transaction", stores)):
        values.sort()
        print("STORES", name, len(values), "median %.4f s, 95 %% %.4f s, longest %.4f s" % (
            statistics.median(values), values[int(len(values) * .95)], values[-1]))
