"""Whole parts through the PLC cycle with a proven pass: times of the stores, threads started on the cycle, a dead writer."""
import asyncio, collections, logging, os, statistics, subprocess, sys, tempfile, threading, time
from dataclasses import replace
from pathlib import Path
sys.path[:0] = [str(Path("integrations") / x) for x in ("python", "gateway", "collector", "tests")] + ["."]
import gateway, receipts
from test_handshake import serving, stop
from test_received_result import Inspect
from test_review_mqtt_code_2026_12_19 import Link, until
logging.disable(logging.CRITICAL)
ms = lambda x: "median %.1f ms, 95%% %.1f, longest %.1f" % (1000 * statistics.median(x), 1000 * sorted(x)[int(len(x) * .95)], 1000 * max(x))
async def parts(folder, count, before=None, traced=False):
    inspect = Inspect(folder, {n: "합격" for n in range(1, count + 1)}); r = inspect.receipts; health = gateway.Health(None, "x")
    link, main, started = Link(), threading.get_ident(), collections.Counter()
    begin = threading.Thread.start
    def start(self):
        if threading.get_ident() == main: started[self.name.split("-")[0].split("_")[0]] += 1
        begin(self)
    times = dict(registered=[], show=[], took=[]); reg, show, end = r.register, r.show, r.end
    def timed(kind, fut):
        t = time.monotonic(); fut.add_done_callback(lambda _: times[kind].append(time.monotonic() - t)); return fut
    def register(part, known=None): rec = reg(part, known); timed("registered", rec.stored); return rec
    def shown(part):
        f = show(part)
        if part.written[-1:] == [1]: timed("show", f)
        return f
    r.register, r.show = register, shown
    task = await serving(folder, link, inspect, health=health, deadline=5)
    threading.Thread.start = start; ready, whole, results = [], [], collections.Counter()
    try:
        for n in range(1, count + 1):
            if before: before(n, r)
            link.take(); link.seq = 0
            t = time.monotonic()
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0, 8); 
            if n > 1: times["took"].append(time.monotonic() - t)
            t = time.monotonic(); link.seq = n
            await until(lambda: link.words[:2] == [n, 1] or link.words[:2] == [n, 0] and link.words[15] == 2, 8); ready.append(time.monotonic() - t)
            await until(lambda: link.words[:2] == [n, 0] and link.words[15] == 2, 8); whole.append(time.monotonic() - t); results[link.words[2]] += 1
    except TimeoutError: print("  the line stands at part", n, "| words", link.words[:5], "| failed in the status:", health.data.get("receiptsFailed"), "| error word", link.words[4])
    finally:
        threading.Thread.start = begin; await stop(task)
    return times, ready, whole, results, started

print("load", os.getloadavg())
async def gap(folder, seconds, deadline):
    inspect = Inspect(folder, {1: "합격", 2: "합격"}); r = inspect.receipts; st = r._store; link = Link()
    def slow(rows):
        if any("1" in row[6] and row[7] is None and row[1] == 2 for row in rows): time.sleep(seconds)
        st(rows)
    r._store = slow
    task = await serving(folder, link, inspect, deadline=deadline)
    try:
        for n in (1, 2):
            link.take(); link.seq = 0
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0, 8); link.seq = n
            t = time.monotonic(); await until(lambda: link.words[:2] == [n, 0] and link.words[15] == 2, 12)
            at = [w for w, _ in link.writes if w >= t]; print(f"  store of the pass {seconds if n == 2 else 0} s, part has {deadline} s: result {link.words[2]} after {time.monotonic() - t:.2f} s, longest time without a frame for the PLC {max(b - a for a, b in zip([t] + at, at)):.2f} s")
    finally: await stop(task)
for s, d in ((1.2, 3), (1.2, .5), (4, 7), (9, 7)): asyncio.run(gap(Path(tempfile.mkdtemp(dir=os.getcwd())), s, d))
async def reasons(folder):
    """The writer dies: what the state file says."""
    inspect = Inspect(folder, {n: "합격" for n in range(1, 9)}); r = inspect.receipts; health = gateway.Health(None, "x"); link = Link()
    task = await serving(folder, link, inspect, health=health, deadline=1)
    try:
        for n in (1, 2, 3, 4):
            link.take(); link.seq = 0
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0, 4)
            if n == 3:
                def bad(): raise MemoryError()
                r._write = bad
            link.seq = n; await until(lambda: link.words[:2] == [n, 0] and link.words[15] == 2, 4); print("  part", n, "result", link.words[2], "error", link.words[4])
    except TimeoutError: print("  part", n, "gets no 'waiting'; words", link.words[:5], "phase", link.words[15], "| state:", {k: health.data.get(k) for k in ("live", "error", "receiptsFailed", "lastResult", "lastError")})
    finally: await stop(task)
threading.excepthook = lambda a: print("  the thread ended:", a.exc_type.__name__)
print("the writer dies while a part is registered:"); asyncio.run(reasons(Path(tempfile.mkdtemp(dir=os.getcwd()))))
