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
if "--traced" in sys.argv: asyncio.run(parts(Path(tempfile.mkdtemp(dir=os.getcwd())), 20)); sys.exit()
print("load", os.getloadavg(), "cores", os.cpu_count())
times, ready, whole, results, started = asyncio.run(parts(Path(tempfile.mkdtemp(dir=os.getcwd())), 200))
print("200 parts, results", dict(results)); print(" the record, before the photo is asked for:", ms(times["registered"])); print(" the pass, before the PLC sees it:", ms(times["show"]))
print(" trigger to 'ready':", ms(ready)); print(" trigger to pass:", ms(whole), "(the model answers at once)"); print(" result taken to 'waiting' again:", ms(times["took"]))
print(" threads started ON the PLC cycle:", dict(started))
print("the writer thread ends at part 3:")
def die(n, r):
    if n == 3:
        def bad(): raise MemoryError("ends the thread")
        r._write = bad
threading.excepthook = lambda a: print("  the thread ended:", a.exc_type.__name__)
times, ready, whole, results, started = asyncio.run(parts(Path(tempfile.mkdtemp(dir=os.getcwd())), 6, die)); print("  results", dict(results))
if subprocess.run("command -v strace", shell=True, capture_output=True).returncode == 0:
    out = subprocess.run(["strace", "-f", "-y", "-e", "trace=fsync,fdatasync", sys.executable, __file__, "--traced"], capture_output=True, text=True)
    print("sync calls for 20 parts:", sum("sync(" in l for l in out.stderr.splitlines()))
else: print("no strace here")
