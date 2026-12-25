"""The stores of a part's record: 200 parts, one after another, as the gateway makes them."""
import logging, os, statistics, subprocess, sys, tempfile, threading, time
sys.path[:0] = ["zz", "integrations/python", "integrations/gateway"]
from guard import guard
if "--traced" not in sys.argv: guard()
import receipts as R
from modu_line import Decision
class P:
    def __init__(s, n): s.seq, s.token, s.key, s.record, s.identity = n, f"t-{n}", (n, 1, n), None, str(n); s.program, s.written, s.decision = 1, None, None
def one(n, folder, parts, pause):
    r = R.Receipts(folder); r.startup(); a, b, c = [], [], []
    for i in range(1, parts + 1):
        p = P(i); t = time.monotonic(); r.register(p); r.show(p); p.record.stored.result(30); a.append(time.monotonic() - t)
        time.sleep(pause)
        r.decide(p.record, Decision("합격", [], [], f"{i:032x}")); p.written = [1]
        t = time.monotonic(); r.show(p).result(30); b.append(time.monotonic() - t)
        t = time.monotonic(); r.end(p, 1)
        while not r.stored(): time.sleep(.0005)
        c.append(time.monotonic() - t); time.sleep(pause)
    ms = lambda x: "median %.1f ms, 95%% %.1f, longest %.1f" % (1000 * statistics.median(x), 1000 * sorted(x)[int(len(x) * .95)], 1000 * max(x))
    print(n, "| before the photo:", ms(a), "| before the pass is shown:", ms(b), "| both:", ms([x + y for x, y in zip(a, b)]), "| what the PLC took:", ms(c), flush=True)
    return r
base = tempfile.mkdtemp(dir=os.getcwd() + "/zz")
if "--traced" in sys.argv:
    one("traced", base, 20, 0); sys.exit()
for k in range(2):
    print("load", os.getloadavg()); one(f"round {k + 1}", f"{base}/{k}", 200, .02)
r = R.Receipts(base + "/x"); print("synchronous =", r._open().execute("pragma synchronous").fetchone(), "journal =", r._open().execute("pragma journal_mode").fetchone(), "sqlite", R.sqlite3.sqlite_version)
out = subprocess.run(["strace", "-f", "-e", "trace=fsync,fdatasync,sync_file_range", "-y", sys.executable, __file__, "--traced"], capture_output=True, text=True)
lines = [l for l in out.stderr.splitlines() if "sync(" in l]
import collections, re
print("sync calls for 20 parts (3 waits each):", len(lines), collections.Counter(re.sub(r".*?(\w+)\(\d+<.*?([^/>]*)>.*", r"\1 \2", l) for l in lines).most_common())
