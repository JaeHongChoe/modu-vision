"""The one thread for the records: ended by an error, slow, full disk, left waiting."""
import gc, logging, os, subprocess, sys, tempfile, threading, time
sys.path[:0] = ["zz", "integrations/python", "integrations/gateway"]
import importlib.util
if "old" in sys.argv:
    spec = importlib.util.spec_from_file_location("receipts", "zz/old_receipts.py"); m = importlib.util.module_from_spec(spec); sys.modules["receipts"] = m; spec.loader.exec_module(m)
import receipts as R
from stores_shape import P
from modu_line import Decision
logging.basicConfig(level="INFO", format="LOG %(levelname)s %(message)s", stream=sys.stdout)
threading.excepthook = lambda a: print("the thread ended:", a.exc_type.__name__, a.exc_value)
def folder(): return tempfile.mkdtemp(dir=os.getcwd() + "/zz")
print("== 1 the start of the report thread fails once, inside the writer thread")
def report(row): return 200
r = R.Receipts(folder(), report); r.startup()
p = P(1); r.register(p); r.show(p); p.record.stored.result(5)
start = threading.Thread.start; n = [0]
def failing(self):
    if self.name == "receipts-report": n[0] += 1; raise RuntimeError("can't start new thread")
    start(self)
threading.Thread.start = failing
p.written = [3]; r.end(p, 1); time.sleep(.5); threading.Thread.start = start
q = P(2); r.register(q); r.show(q)
print("tried", n[0], "| next part stored in 3 s:", q.record.wait(3), "| failed =", r.failed, "| thread alive:", r.writer and r.writer.is_alive(), "| writer:", r.writer)
r.end(q, 3); time.sleep(.3); print("ended parts all stored:", r.stored(), "| waiting:", len(r.queue))
if "old" in sys.argv: sys.exit()
print("== 2 the folder cannot be written for 2.5 s (as a full disk)")
r = R.Receipts(folder()); r.startup(); rec = r._record; until = time.monotonic() + 2.5
def full(rows):
    if time.monotonic() < until: raise R.sqlite3.OperationalError("database or disk is full")
    rec(rows)
r._record = full
ps = [P(i) for i in range(1, 6)]
for p in ps: r.register(p); r.show(p)
print("after 1 s stored:", ps[0].record.wait(1), "failed =", r.failed); print("later:", ps[-1].record.wait(5), "failed =", r.failed, "rows:", [x[0] for x in r._open().execute("select part from parts order by id")])
print("== 3 real full file system"); 
print("== 4 the gateway stops with stores waiting")
code = """
import sys,time; sys.path[:0]=['zz','integrations/python','integrations/gateway']
import receipts as R; from stores_shape import P
r=R.Receipts(sys.argv[1]); r.startup(); st=r._store
def slow(rows): time.sleep(.7); st(rows)
r._store=slow
for i in range(1,4):
    p=P(i); r.register(p); r.show(p); p.written=[3]
    if i<3: r.end(p,3)
    time.sleep(.05)
print('ends with', len(r.queue),'waiting'); t=time.monotonic()
"""
f = folder(); t = time.monotonic(); o = subprocess.run([sys.executable, "-c", code, f], capture_output=True, text=True); print(o.stdout.strip(), o.stderr.strip()[-300:], "process took %.2f s" % (time.monotonic() - t))
r = R.Receipts(f); r.startup(); db = r._open(); print("results:", [tuple(x) for x in db.execute("select part,verdict from results")], "parts:", [tuple(x) for x in db.execute("select part,received,unknown from parts")], "opened:", r.opened and r.opened["part"], "newest:", r.newest and r.newest.seq)
