"""Held files, late frames and restarts of the collector, on Linux with Windows' refusal imitated: a file another program has
open can be neither renamed, replaced nor removed (error 32). Invariants: no photo lost in silence, none to a wrong part,
no part confirmed that had two frames or none of its own."""
import collections, fnmatch, importlib.util, json, logging, os, random, shutil, sys, tempfile, time
from pathlib import Path
sys.path[:0] = ["zz", "integrations/python", "integrations/gateway", "integrations/collector"]
from guard import guard
guard()
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
import types; sys.modules['protocols'] = types.SimpleNamespace(INITIAL=[0] * 18, transport=None)   # pymodbus is not here and not needed
import collector as new, gateway, line_platform
Path("integrations/collector/zz_old_collector.py").write_text(Path("zz/old_collector.py").read_text())
old = load("integrations/collector/zz_old_collector.py", "zz_old_collector")
from sources import Frame
LAG = .004
class Source:
    kind = "scripted"
    def __init__(s): s.queue = []
    def open(s): pass
    def close(s): pass
    def check(s): pass
    def drain(s): s.queue.clear()
    def trigger(s): pass
    def next(s, t):
        now = time.monotonic(); r = [f for f in s.queue if f.arrived <= now]
        if r: s.queue.remove(r[0]); return r[0]
        time.sleep(.0005)
    def shot(s, label, at=None):
        at = time.monotonic() if at is None else at
        s.queue.append(Frame(arrived=at, jpeg=label.encode(), pixel_format="JPEG", device_seconds=at - LAG - 1000))
class Held:
    """pattern -> refusals left (inf: until release)"""
    def __init__(s): s.rules = {}
    def refuse(s, *paths):
        for pattern, left in list(s.rules.items()):
            if left > 0 and any(fnmatch.fnmatch(os.path.basename(str(p)), pattern) and os.path.exists(p) for p in paths):
                s.rules[pattern] = left - 1; e = PermissionError(13, "held", str(paths[0])); e.winerror = 32; raise e
held = Held(); replace, unlink = os.replace, os.unlink
os.replace = lambda a, b, **k: (held.refuse(a, b), replace(a, b, **k))[1]
def un(p, **k): held.refuse(p); return unlink(p, **k)
os.unlink = un
Path.unlink = lambda self, missing_ok=False: un(self) if self.exists() or not missing_ok else None
class Log(logging.Handler):
    def __init__(s): super().__init__(); s.rows = []
    def emit(s, r): s.rows.append((r.levelname, r.getMessage()))
def make(mod, folder):
    src = Source(); c = mod.Collector(src, mod.Spool(folder), trigger="hardware", reconnect_seconds=0); c.step(); return src, c
def play(mod, seed, script=None, show=False):
    rng = random.Random(seed); folder = Path(tempfile.mkdtemp(dir=base)); held.rules.clear(); log = Log(); logging.getLogger().handlers[:] = [log]
    logging.getLogger().setLevel("WARNING")
    frames = gateway.SpoolFrames(folder); frames.run = "production"; frames.startup()
    (folder / "commissioning.json").write_text('{"run":"production"}')
    src, c = make(mod, folder); bad, stat, shots, spools = [], collections.Counter(), {}, [c.spool]
    def drive():
        nonlocal src, c
        while src.queue:
            try: c.step(wait=0)
            except OSError as e: stat["collector ended"] += 1; queue = src.queue; src, c = make(mod, folder); spools.append(c.spool); stat["frames in its queue then"] += len(queue)
    def warm():
        now = time.monotonic()
        for i in range(5): label = f"w{len(shots)}"; shots[label] = 0; src.shot(label, now - .03 + i * .005)
        drive()
    c.step(wait=0); warm()
    for n in range(1, len(script) + 1 if script else 4):
        if rng.random() < .2 and not script: src, c = make(mod, folder); spools.append(c.spool); stat["restart between"] += 1; rng.random() < .7 and warm()
        part = gateway.Part(n, f"aaaaaaaa-{n}-{n}", time.monotonic() + 30); part.armed_at = time.monotonic(); frames.arm(part); time.sleep(.001); c.step(wait=0)
        events = script[n - 1] if script and n <= len(script) else None
        if events is None:
            k = rng.choice([0, 1, 1, 1, 2, 2, 3]); events = [("shot", rng.choice([None, None, "jpg", "source", "marker", "apart", "all"]), rng.choice([2, 99])) for _ in range(k)]
            events.insert(rng.randint(0, len(events)), ("take",)); events.insert(rng.randint(0, len(events)), ("confirm",))
            if rng.random() < .15: events.insert(rng.randint(0, len(events)), ("restart",))
            if rng.random() < .5: events.insert(rng.randint(0, len(events)), ("release",))
        if show: print('     part', n, events)
        mine, ok, taken, unmarked = [], None, None, sum(s.unmarked if hasattr(s, "unmarked") else 0 for s in spools)
        for e in [*events, ("take",), ("confirm",)]:
            if e[0] == "shot":
                names = {"jpg": [f".{part.token}.jpg*tmp"], "source": [f"{part.token}.source", f".{part.token}.source*tmp"], "marker": [f".{part.token}.ambiguous*tmp"], "apart": [".*T*tmp", ".aaaa*-*-*-*.tmp"]}
                for what in (names if e[1] == "all" else [e[1]] if e[1] else []):
                    for p in names[what]: held.rules[p] = 1e9 if e[2] == 99 else e[2]
                label = f"p{n}-{len(shots)}"; shots[label] = n
                if ok is None: mine.append(label)
                src.shot(label); drive()
            elif e[0] == "restart": src, c = make(mod, folder); spools.append(c.spool); stat["restart in a part"] += 1
            elif e[0] == "release": held.rules.clear()
            elif e[0] == "take" and taken is None and ok is None:
                if (folder / f"{part.token}.jpg").exists() or (folder / f"{part.token}.untimed").exists():
                    try: taken = frames.take(part)[0].decode()
                    except (gateway.Refused, OSError) as x: taken = ""
            elif e[0] == "confirm" and ok is None and (e is not events or True):
                if taken is None and e is not None and any(x[0] == "shot" for x in events) and not mine: continue
                try: ok = bool(taken) and frames.confirm(part)
                except (gateway.Refused, OSError): ok = False
        frames.withdraw(part)
        try: frames.close(part)
        except OSError: stat["close refused"] += 1
        said = sum(s.unmarked if hasattr(s, "unmarked") else 0 for s in spools) > unmarked
        if ok:
            stat["confirmed"] += 1
            if shots.get(taken) != n: bad.append(f"part {n} confirmed with {taken!r}")
            if len(mine) != 1: bad.append(f"part {n} confirmed after {len(mine)} frames" + (", counted" if said else ", in silence"))
        else: stat["not confirmed"] += 1
        c.step(wait=0)
    held.rules.clear(); frames.close_again()
    found = collections.Counter(); left = []
    for p in folder.rglob("*"):
        if p.is_file() and ".jpg" in p.name:
            if p.name.endswith("tmp"): left.append((p.read_text(), p.name))
            else: found[p.read_text()] += 1
    for label, n in shots.items():
        if not found[label]:
            tmp = [x for x in left if x[0] == label]
            named = [x for x in tmp if any(x[1] in m for _, m in log.rows)]
            if named: stat["photo left as a named temporary file"] += 1
            else: bad.append(f"photo {label} " + ("left as a temporary file nobody named" if tmp else "gone") + (", a line says so" if any("not kept" in m for _, m in log.rows) else ", in silence"))
        if found[label] > 1: stat["photo there twice"] += 1
    if show:
        for r in log.rows: print("     log", *r)
        print("     files", sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()))
    shutil.rmtree(folder); return bad, stat
base = tempfile.mkdtemp(dir=os.getcwd() + "/zz")
H = 99
cases = {
 "first photo held, one frame": [[("shot", "jpg", H)]],
 "first photo held, second frame free": [[("shot", "jpg", H), ("release",), ("shot", None, 0)]],
 "first photo held, collector restarted, second frame": [[("shot", "jpg", H), ("release",), ("restart",), ("shot", None, 0)]],
 "taken, second frame, .source held": [[("shot", None, 0), ("take",), ("shot", "source", H)]],
 "taken, second frame, marker held": [[("shot", None, 0), ("take",), ("shot", "marker", H)]],
 "taken, second frame, .source and marker held": [[("shot", None, 0), ("take",), ("shot", "all", H)]],
 "second frame BEFORE the gateway took the first, marker held": [[("shot", None, 0), ("shot", "marker", H), ("take",)]],
 "second frame before the take, .source held": [[("shot", None, 0), ("shot", "source", H), ("take",)]],
 "photo without a part held for good": [[("shot", None, 0), ("take",), ("confirm",), ("shot", "apart", H)]],
}
for name, script in cases.items():
    for which, mod in (("new", new), ("old", old)):
        bad, stat = play(mod, 1, script); print(f"{name:60s} {which}: {bad or 'nothing wrong'} | {dict(stat)}", flush=True)
print(); play(new, 1, cases["second frame BEFORE the gateway took the first, marker held"], show=True)
end = time.monotonic() + 45
for which, mod in (("new", new), ("old", old)):
    total, kinds, seeds, n = collections.Counter(), collections.Counter(), {}, 0
    end = time.monotonic() + 20
    while time.monotonic() < end and n < 3000:
        bad, stat = play(mod, n); total += stat
        import re
        for b in bad: k = re.sub(r"p?\d+(-\d+)?", "N", b.replace("0 frames","none")); kinds[k] += 1; seeds.setdefault(k, n)
        n += 1
    if mod is new:
        for k, s in seeds.items(): print('\n--', k, 'seed', s); play(mod, s, show=True)
    print(f"\n{which}: {n} random plays of 3 parts; wrong: {dict(kinds)} first seeds {seeds}\n   {dict(total)}", flush=True)
