"""The two lists of the first page while several pages ask. The server is the real listener, the clients another process.

    python -m scripts.rebuild.measure_home_load run --out DIR --sizes 50,100 --clients 1,3,6 --seconds 45 [--detail]

``--detail`` also counts statements, connections, opened files and the stacks of the busy threads. That costs time, so the
times come from a run without it. ``--status 0,2,10`` asks for the operations status of one project that many times a second
while an inspection of that project runs and writes. Only inference is replaced, and all data lies in a temporary folder of its own.
"""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import contextlib
import contextvars
from datetime import datetime
import functools
import json
import os
from pathlib import Path
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

PASSWORD, OWN = "fixture-password-123", "fixture-password-456"
REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- inside the server

def instrument(out, detail):
    import builtins
    import io
    import sqlite3

    import fastapi.routing
    from backend.api.v2 import store

    current = contextvars.ContextVar("load_cost", default=None)
    running, guard = collections.Counter(), threading.Lock()
    log = open(out, "a", buffering=1, encoding="utf-8")
    threadpool = fastapi.routing.run_in_threadpool

    async def measured(call, *args, **kwargs):
        name = getattr(kwargs.get("function"), "__name__", "")
        today = name == "review_queue" and kwargs["arguments"].get("includeOtherProjects")
        if name not in ("home_summary", "list_projects", "operations_status") and not today:
            return await threadpool(call, *args, **kwargs)
        asked = time.monotonic()
        number = kwargs["arguments"]["request"].headers.get("x-load-id")

        @functools.wraps(call)
        def inside(*a, **k):
            cost = collections.Counter(status=1) if name == "operations_status" else collections.Counter()
            token = current.set(cost)
            began, cpu = time.monotonic(), time.thread_time()
            log.write(json.dumps(dict(began=number)) + "\n")
            with guard:
                running[name] += 1
                together = running[name]
            try:
                return call(*a, **k)
            finally:
                with guard:
                    running[name] -= 1
                current.reset(token)
                log.write(json.dumps(dict(id=number, route=name, queued=began - asked, wall=time.monotonic() - began,
                                          cpu=time.thread_time() - cpu, together=together, ended=time.time(), **cost)) + "\n")
        return await threadpool(inside, *args, **kwargs)
    fastapi.routing.run_in_threadpool = measured

    def longest(cost, key, since):
        if cost is not None:
            cost[key] = max(cost[key], time.monotonic() - since)

    # How long one answer keeps a database: open from ``connect`` to ``close``, and its longest transaction in it.
    class Watched(sqlite3.Connection):
        cost = since = None

        def told(self, sql):
            word = sql.split(None, 1)[0].lower() if sql.strip() else ""
            if word == "begin":
                self.since = time.monotonic()
            elif word in ("commit", "rollback", "end"):
                self.ended()

        def ended(self):
            if self.since is not None:
                longest(self.cost, "transaction " + self.name, self.since)
                self.since = None

        def close(self):
            if self.cost is not None:
                self.ended()
                longest(self.cost, "open " + self.name, self.opened)
                self.cost = None
            super().close()
    connect = sqlite3.connect

    def watched(database, *a, **k):
        cost = current.get()
        if cost is None or not cost["status"]:
            return connect(database, *a, **k)
        made = connect(database, *a, **dict(k, factory=type("Watched", (Watched, k.get("factory", sqlite3.Connection)), {})
                                            if "factory" in k else Watched))
        # The ledger is attached to an empty database.
        made.name = "ledger" if database == ":memory:" else Path(str(database).partition("?")[0]).name
        made.cost, made.opened = cost, time.monotonic()
        made.set_trace_callback(made.told)
        return made
    sqlite3.connect = watched

    holders, original_lock = {}, store.project_lock

    class Timed:
        def __init__(self, lock):
            self.lock = lock

        def __getattr__(self, name):
            return getattr(self.lock, name)

        def acquire(self, *a, **k):
            cost = current.get()
            holder, began = holders.get(id(self.lock)), time.monotonic()
            got = self.lock.acquire(*a, **k)
            waited = time.monotonic() - began
            if got:
                self.since = time.monotonic()
                holders[id(self.lock)] = sys._getframe(2 if sys._getframe(1).f_code.co_name == "__enter__" else 1).f_code.co_qualname
            if cost is not None:
                cost["locks"] += 1
                cost["lock_wait"] += waited
                if waited > .05:
                    cost[f"held_by {holder}"] += 1
            return got

        def __enter__(self):
            return self.acquire()

        def release(self):
            longest(current.get(), "held project_lock", self.since)
            self.lock.release()

        def __exit__(self, *exc):
            self.release()
    store.project_lock = lambda project: Timed(original_lock(project))

    def processor():
        """Which thread used the processor, by name. The threads of a pool count as one."""
        while True:
            time.sleep(2)
            used = collections.Counter()
            for one in threading.enumerate():
                with contextlib.suppress(OSError):
                    fields = Path(f"/proc/self/task/{one.native_id}/stat").read_text(encoding="utf-8").rpartition(")")[2].split()
                    used[one.name.rstrip("0123456789-_")] += (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
            here = usage(os.getpid())
            log.write(json.dumps(dict(at=time.time(), used=used, threads=here["threads"], mb=here["mb"], files=here["files"])) + "\n")
    threading.Thread(target=processor, daemon=True, name="load-processor").start()

    if not detail:
        return

    # What became of every computation of a project: given on and kept, or lost, and by what.
    from backend.api.v2 import at_rest, shared_cards
    compute = shared_cards.Page._compute

    def computed(self, project, call, key, mine, before):
        cpu = time.thread_time()
        try:
            return compute(self, project, call, key, mine, before)
        finally:
            row = dict(at=time.time(), computed=self.kind, cpu=time.thread_time() - cpu, whole=mine.whole, keep=mine.note.keep,
                       error=type(mine.error).__name__ if mine.error else None)
            if not mine.whole:
                row["why"] = ("just written" if not (self.still and at_rest.settled(before[1], before[0]))
                              else "written meanwhile")
            log.write(json.dumps(row) + "\n")
    shared_cards.Page._compute = computed

    def differ(old, new, place=""):
        """Which part of the state of a project is another one now."""
        if type(old) is type(new) is tuple and len(old) == len(new) and not all(type(part) is int for part in old):
            return [name for n, (a, b) in enumerate(zip(old, new)) if a != b for name in differ(a, b, f"{place}.{n}")]
        return [place]
    leaves = shared_cards._leaves

    def left(answer, arrived, rights, person, marks=None):
        given = leaves(answer, arrived, rights, person, marks)
        if not given and answer.whole and marks is not None and answer.marks != marks:
            log.write(json.dumps(dict(at=time.time(), dropped=differ(answer.marks, marks))) + "\n")
        return given
    shared_cards._leaves = left

    def count(module, name, key):
        original = getattr(module, name)

        def counted(*args, **kwargs):
            result, cost = original(*args, **kwargs), current.get()
            if cost is not None:
                cost[key] += 1
                if key == "connect":
                    result.set_trace_callback(lambda _: cost.update(sql=1))
            return result
        setattr(module, name, counted)
    count(sqlite3, "connect", "connect")
    for module in (io, builtins, os):
        count(module, "open", "open")

    def sample():
        seen, last = collections.Counter(), time.monotonic()
        while True:
            time.sleep(.05)
            names = {t.ident: t.name for t in threading.enumerate()}
            for ident, frame in sys._current_frames().items():
                stack = []
                while frame:
                    file = frame.f_code.co_filename
                    if file.startswith(str(REPO)):
                        stack.append(f"{Path(file).stem}.{frame.f_code.co_name}")
                    frame = frame.f_back
                if stack:
                    seen[names.get(ident, "?").split("_")[0].rstrip("0123456789-") + " | " + " < ".join(stack[:4])] += 1
            if time.monotonic() - last > 10:
                Path(str(out) + ".stacks").write_text(json.dumps(seen.most_common(60), indent=1), encoding="utf-8")
                last = time.monotonic()
    threading.Thread(target=sample, daemon=True, name="load-sampler").start()


def loops():
    """Stop and start what the background does for each project in every round, to see its part in the time."""
    from backend.api.v2 import alert_mail, decision_records, drift, drift_watch, operations_status
    known = [(module, name, getattr(module, name)) for module, name in (
        (alert_mail, "deliver"), (decision_records, "deliver"), (drift, "queue_alerts"), (drift_watch, "tick"),
        (operations_status, "queue_alerts"))]

    def turn(on):
        for module, name, original in known:
            setattr(module, name, original if on else lambda *a, **k: False)
    return turn


def serve(args):
    data = Path(args.data)
    for name, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
        os.environ[name] = str(data / folder)
    from backend import team_server
    from backend.api.v2 import inspection
    from backend.tests.test_crosscheck_verdict import goodbad, held_pass, terminal, upload

    inspection.routes._model = lambda *a, **k: {}
    writes = threading.Event()

    def predict(request, project, model, body, name, **k):
        if writes.is_set():
            time.sleep(.05)   # as a graphics processor would take, so that the inspection goes on writing
        return held_pass(name)
    inspection.routes._predict = predict
    instrument(data / "server.jsonl", args.detail)
    made = []
    make = team_server.make_app
    team_server.make_app = lambda *a, **k: made.append(make(*a, **k)) or made[-1]

    def commands():
        import httpx
        api, there = httpx.Client(base_url=args.origin, verify=False, timeout=600), 0
        turn = loops()

        def inspect():
            """One inspection of 100 photos after the other in the project that the status is asked of."""
            own = httpx.Client(base_url=args.origin, verify=False, timeout=600)
            own.headers.update(sign_in(own, args.origin))
            base = "/api/v2/projects/" + own.get("/api/v2/projects", params=dict(limit=1)).json()["items"][0]["id"]
            while writes.is_set():
                run = upload(own, base, [f"{time.time_ns()}-{n}.png" for n in range(100)])
                while writes.is_set() and own.get(run).json().get("state") not in ("completed", "aborted", "failed", "needs_review"):
                    time.sleep(1)
        for line in sys.stdin:
            if line.strip() == "inspect":
                writes.set()
                threading.Thread(target=inspect, daemon=True, name="load-inspect").start()
                print("inspect", flush=True)
                continue
            if line.strip() == "rest":
                writes.clear()
                print("rest", flush=True)
                continue
            if not line.strip().isdigit():
                turn(line.strip() == "loops")
                print(line.strip(), flush=True)
                continue
            wanted = int(line)
            if not there:
                api.headers.update(sign_in(api, args.origin))

            def one(i):
                _, base, _ = goodbad(made[-1].state.core, api, f"부하 {i}")
                assert terminal(api, upload(api, base, ["part.png"]))["processed"] == 1
            there = max(there, args.there)
            with ThreadPoolExecutor(6) as pool:   # most of it is waiting for the disk
                list(pool.map(one, range(there, wanted)))
            there = wanted
            print(f"seeded {there}", flush=True)
    threading.Thread(target=commands, daemon=True, name="load-seed").start()
    sys.argv = ["team_server", "serve", "--data", str(data), "--port", str(args.port), "--origin", args.origin,
                "--cert", str(data.parent / "cert.pem"), "--key", str(data.parent / "key.pem")]
    team_server.main()


# ---------------------------------------------------------------- the clients

def sign_in(api, origin, name="admin", password=PASSWORD):
    answer = api.post("/api/session/login", headers={"Origin": origin}, json=dict(username=name, password=password))
    answer.raise_for_status()
    return {"Origin": origin, "X-CSRF-Token": answer.json()["csrf_token"]}


def closed(args, httpx, cookies):
    """``closed`` first pages one after the other, each closed after half a second. Then the next list and the next home."""
    rows = []
    for n, route in enumerate(["home"] * args.closed + ["projects", "home"]):
        number, last = f"{args.name}-0-{route}-{n}", n >= args.closed
        began, row = time.monotonic(), dict(id=f"{args.name}-0-{route}-{n}", route=route, leaves=not last)
        try:
            with httpx.Client(base_url=args.origin, verify=False, cookies=cookies[0], timeout=300 if last else .5) as api:
                body = api.get("/api/v2/" + route, params=dict(limit=args.limit), headers={"x-load-id": number}).json()
            row.update(status=200, items=len(body["items"]), uncounted=len(body.get("uncounted", ())))
        except httpx.TimeoutException:
            row.update(status="left")
        rows.append(dict(row, seconds=time.monotonic() - began, at=time.time()))
    Path(args.out).write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")


def load(args):
    """``clients`` pages ask for both lists every ``every`` seconds; the last ``leaving`` of them give up and ask again. They
    belong to ``persons`` different administrators. Every ``writes`` seconds the note of a project is changed, if asked for."""
    import httpx

    first = httpx.Client(base_url=args.origin, verify=False, timeout=600)
    first.headers.update(sign_in(first, args.origin))
    cookies = [first.cookies]
    for n in range(1, args.persons):
        one, name = httpx.Client(base_url=args.origin, verify=False, timeout=600), f"person-{n}"
        first.post("/api/session/users", json=dict(username=name, password=PASSWORD, administrator=True))   # there since the run before
        try:
            sign_in(one, args.origin, name, OWN)
        except httpx.HTTPStatusError:   # a new account first replaces its password
            one.headers.update(sign_in(one, args.origin, name))
            one.post("/api/session/password", json=dict(current_password=PASSWORD, new_password=OWN)).raise_for_status()
            sign_in(one, args.origin, name, OWN)
        cookies.append(one.cookies)
    if args.closed:
        return closed(args, httpx, cookies)
    end, rows, guard = time.monotonic() + args.seconds, [], threading.Lock()

    named = first.get("/api/v2/projects", params=dict(limit=1)).json()["items"][0]["id"]   # an inspection of it writes (``--status``)
    today = ""
    if args.today:   # it names one project, as the page does, and tells of all
        today = f"projects/{named}/review?summary=true&includeOtherProjects=true"

    def ask(api, route, number):
        if route != "today":
            return api.get("/api/v2/" + route, params=dict(limit=args.limit), headers={"x-load-id": number})
        return api.get("/api/v2/" + today, headers={"x-load-id": number})

    def of_named(route, body):
        """What this answer says of the project whose inspection writes: ``shown`` with the age of its figures, or why not."""
        if route == "today":
            state = body["unavailable"].get(named, "shown")
            at = (body.get("readAt") or {}).get(named)
        else:
            row = next((row for row in body["items"] if row.get("projectId", row.get("id")) == named), None)
            state = "shown" if row else next((key for key in ("uncounted", "stoppedProjects") if any(
                one["projectId"] == named for one in body.get(key, ()))), "missing")
            at = row and row.get("readAt")
        return dict(named=state, age=round(time.time() - datetime.fromisoformat(at).timestamp(), 2) if at else 0)

    def page(who, route, leaves):
        api, n = httpx.Client(base_url=args.origin, verify=False, cookies=cookies[who % len(cookies)], timeout=args.patience if leaves else args.longest), 0
        while (began := time.monotonic()) < end:
            n += 1
            number = f"{args.name}-{who}-{route}-{n}"
            row = dict(id=number, route=route, leaves=leaves)
            try:
                answer = ask(api, route, number)
                body = answer.json()
                if answer.status_code == 200:
                    row.update(of_named(route, body))
                if route == "today" and answer.status_code == 200:
                    body = dict(items=[1, *body["otherProjects"]], uncounted=body["unavailable"])
                row.update(status=answer.status_code, items=len(body.get("items", ())), uncounted=len(body.get("uncounted", ())),
                           stopped=len(body.get("stoppedProjects", ())))
            except httpx.TimeoutException:
                row.update(status="left")
            row.update(seconds=time.monotonic() - began, at=time.time())
            with guard:
                rows.append(row)
            if row["status"] != "left":
                time.sleep(max(0, args.every - (time.monotonic() - began)))
    def writer():
        listed = first.get("/api/v2/projects", params=dict(limit=args.limit)).json()["items"]
        n = 0
        while args.writes and time.monotonic() < end:
            one, n = listed[n % len(listed)], n + 1
            first.patch(f"/api/v2/projects/{one['id']}", json=dict(name=f"부하 쓰기 {args.name} {n}")).raise_for_status()
            time.sleep(args.writes)
    def status():
        """At fixed moments, whether the one before was answered or not: many people, not one patient client."""
        named = first.get("/api/v2/projects", params=dict(limit=1)).json()["items"][0]["id"]
        apis = [httpx.Client(base_url=args.origin, verify=False, cookies=one, timeout=args.longest) for one in cookies]

        def one(n, due):
            row = dict(id=f"{args.name}-0-status-{n}", route="status", leaves=False)
            try:
                row.update(status=apis[n % len(apis)].get(f"/api/v2/projects/{named}/operations-status",
                                                          headers={"x-load-id": row["id"]}).status_code)
            except httpx.TimeoutException:
                row.update(status="left")
            with guard:
                rows.append(dict(row, seconds=time.monotonic() - due, at=time.time()))
        with ThreadPoolExecutor(64) as pool:
            due, n = time.monotonic(), 0
            while due < end:
                time.sleep(max(0, due - time.monotonic()))
                n += 1
                pool.submit(one, n, due)
                due += 1 / args.rate
    writes = threading.Thread(target=writer)
    if args.writes:
        writes.start()
    pages = [threading.Thread(target=page, args=(who, route, who >= args.clients - args.leaving))
             for who in range(args.clients) for route in ("projects", "home", *(["today"] if args.today else []))]
    if args.rate:
        pages.append(threading.Thread(target=status))
    for one in pages:
        one.start()
    for one in pages:
        one.join()
    if args.writes:
        writes.join()
    Path(args.out).write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")


# ---------------------------------------------------------------- one measurement

def usage(pid):
    fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rpartition(")")[2].split()
    return dict(cpu=(int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), threads=int(fields[17]),
                mb=int(fields[21]) * os.sysconf("SC_PAGE_SIZE") // 2**20, files=len(os.listdir(f"/proc/{pid}/fd")))


def tell(name, size, clients, leaving, rows, served, before, after, took, now):
    kept = {row["id"]: row for row in rows}
    out = dict(name=name, size=size, clients=clients, leaving=leaving, load=round(os.getloadavg()[0], 1),
               cores=round((after["cpu"] - before["cpu"]) / took, 2), drained=round(now, 1),
               threads=after["threads"], mb=after["mb"], files=after["files"])
    for route, endpoint in (("projects", "list_projects"), ("home", "home_summary"), ("today", "review_queue"),
                            ("status", "operations_status")):
        mine = [row for row in rows if row["route"] == route]
        if not mine:
            continue
        told = sorted(row["seconds"] for row in mine if row["status"] == 200 and not row["leaves"])
        inside = [row for row in served if row["route"] == endpoint and str(row["id"]).startswith(name + "-")]
        after_left = [row["ended"] - kept[row["id"]]["at"] for row in inside if kept.get(row["id"], {}).get("status") == "left"]
        some = lambda key: round(statistics.median([row.get(key, 0) for row in inside] or [0]), 3)
        if route == "status":
            keys = sorted({key for row in inside for key in row if key.startswith(("open ", "transaction ", "held "))})
            out[route] = dict(answers=len(told), median=round(statistics.median(told), 3) if told else None,
                              worst=round(told[-1], 2) if told else None, other=sorted({str(row["status"]) for row in mine if row["status"] != 200}),
                              wall=some("wall"), cpu=some("cpu"), lock_wait=some("lock_wait"), locks=some("locks"),
                              kept={key: [some(key), round(max(row.get(key, 0) for row in inside), 3)] for key in keys})
            continue
        out[route] = dict(
            answers=len(told), median=round(statistics.median(told), 2) if told else None, worst=round(told[-1], 2) if told else None,
            other=sorted({str(row["status"]) for row in mine if row["status"] not in (200, "left")}),
            left=sum(row["status"] == "left" and row["leaves"] for row in mine), none=sum(row["status"] == "left" and not row["leaves"] for row in mine), after_left=round(max(after_left, default=0), 1),
            uncounted=sum(row.get("uncounted", 0) for row in mine), stopped=sum(row.get("stopped", 0) for row in mine),
            short=sum(row.get("items", 0) + row.get("uncounted", 0) != size for row in mine if row["status"] == 200),
            computed=len(inside), together=max((row["together"] for row in inside), default=0), queued=some("queued"),
            wall=some("wall"), cpu=some("cpu"), lock_wait=some("lock_wait"),
            named=dict(collections.Counter(row["named"] for row in mine if "named" in row)),
            older=sum(row.get("age", 0) > 0 for row in mine), oldest=max((row.get("age", 0) for row in mine), default=0),
            **{key: some(key) for key in ("sql", "connect", "open", "locks") if any(key in row for row in inside)},
            holders=dict(sum((collections.Counter({k: v for k, v in row.items() if k.startswith("held_by")}) for row in inside),
                             collections.Counter()).most_common(4)))
    return out


def course(rows, spent, started):
    """Minute by minute: median and worst seconds of both lists, threads, memory and open files. Does anything grow?"""
    told = []
    for minute in range(int((spent[-1]["at"] - started) // 60)):
        inside = lambda row: minute * 60 <= row["at"] - started < minute * 60 + 60
        times = [sorted(row["seconds"] for row in rows if row["route"] == route and row["status"] == 200 and inside(row)) or [0]
                 for route in ("projects", "home")]
        told.append([*(round(n, 2) for one in times for n in (statistics.median(one), one[-1])),
                     *(max(row[key] for row in spent if inside(row)) for key in ("threads", "mb", "files"))])
    return told


def run(args):
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    root = Path(args.keep).resolve() if args.keep else Path(tempfile.mkdtemp(prefix="home-load-"))
    root.mkdir(parents=True, exist_ok=True)
    data, origin = root / "data", f"https://localhost:{args.port}"
    env = dict(os.environ, PYTHONPATH=f"{REPO}/backend/tests/steady_disk:{REPO}", CUDA_VISIBLE_DEVICES="", MODU_SERVICE_ENV="/dev/null")
    env.pop("VISION_RESOURCE_LEASE_DB", None)
    dist = REPO / "web/dist"
    if not dist.exists():
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("load", encoding="utf-8")
    me = [sys.executable, "-m", "scripts.rebuild.measure_home_load"]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # the server below is stopped as well
    server = None
    try:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost", "-keyout", root / "key.pem", "-out", root / "cert.pem"],
                       check=True, capture_output=True)
        if not data.exists():
            subprocess.run([sys.executable, "-m", "backend.team_server", "init", "--data", data], input=PASSWORD + "\n",
                           text=True, encoding="utf-8", check=True, env=env, cwd=REPO, stdout=subprocess.DEVNULL)
        (data / "projects").mkdir(exist_ok=True)
        (data / "server.jsonl").unlink(missing_ok=True)
        there = sum(not one.name.startswith(".") for one in (data / "projects").iterdir())
        errors = open(out / "server.log", "w", encoding="utf-8")
        pinned = ["taskset", "-c", args.cores] if args.cores else []   # as a small server, and beside the work of others
        server = subprocess.Popen([*pinned, *me, "serve", "--data", data, "--port", str(args.port), "--origin", origin,
                                   "--there", str(there), *(["--detail"] if args.detail else [])],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8", cwd=REPO,
                                  env=dict(env, MALLOC_ARENA_MAX="2"))   # as deploy/run starts it
        import httpx
        started = time.monotonic()
        while time.monotonic() - started < 900 and server.poll() is None:
            try:
                if httpx.get(origin + "/health", verify=False).status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(.5)
        print(f"listens after {time.monotonic() - started:.0f} s", flush=True)

        def tell_server(text, reply):
            server.stdin.write(text + "\n")
            server.stdin.flush()
            for line in server.stdout:
                if line.strip() == reply:
                    return
            raise SystemExit((out / "server.log").read_text(encoding="utf-8")[-3000:])

        for size in map(int, args.sizes.split(",")):
            began = time.monotonic()
            tell_server("still", "still")
            tell_server(str(size), f"seeded {size}")
            if not args.still:
                tell_server("loops", "loops")
            print(f"seeded {size} in {time.monotonic() - began:.0f} s", flush=True)
            time.sleep(args.settle)
            idle = usage(server.pid)["cpu"]
            time.sleep(5)
            print(f"{size} projects, nobody asks: {(usage(server.pid)['cpu'] - idle) / 5:.2f} cores", flush=True)
            plans = [(int(n), 0) for n in args.clients.split(",") if n] + [tuple(map(int, plan.split("-"))) for plan in args.leaving.split(",") if plan]
            if args.status and not args.calm:
                tell_server("inspect", "inspect")
                time.sleep(5)
            for clients, leaving, rate in [(*plan, float(rate)) for plan in plans for rate in (args.status or "0").split(",")]:
                name = f"{size}p{clients}c{leaving}l" + (f"{rate:g}s" if args.status else "")
                before, began, started = usage(server.pid), time.monotonic(), time.time()
                subprocess.run([*me, "load", "--origin", origin, "--clients", str(clients), "--leaving", str(leaving), "--seconds",
                                str(args.seconds), "--name", name, "--limit", str(args.limit), "--persons", str(args.persons), "--closed", str(args.closed), "--writes", str(args.writes), "--longest", str(args.longest), "--out", out / f"{name}.jsonl",
                                "--rate", str(rate), *(["--today"] if args.today else [])],
                               check=True, env=env, cwd=REPO)
                after, took, ended = usage(server.pid), time.monotonic() - began, time.time()
                # What a given-up request goes on doing: wait until no list is computed any more.
                quiet = time.monotonic()
                while time.monotonic() - quiet < (300 if args.closed else 40):
                    served = [json.loads(line) for line in (data / "server.jsonl").read_text(encoding="utf-8").splitlines()]
                    if sum("began" in row for row in served) == sum("route" in row for row in served):
                        break
                    time.sleep(.5)
                spent = [row for row in served if "used" in row and started <= row["at"] <= ended]
                served = [row for row in served if "route" in row]
                rows = [json.loads(line) for line in (out / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
                told = tell(name, size, clients, leaving, rows, served, before, after, took, time.monotonic() - quiet)
                if len(spent) > 1:
                    span = spent[-1]["at"] - spent[0]["at"]
                    if not args.closed:
                        told["course"] = course(rows, spent, started)
                    told["by_thread"] = {key: round((n - spent[0]["used"].get(key, 0)) / span, 2) for key, n in spent[-1]["used"].items()
                                         if n - spent[0]["used"].get(key, 0) > .02 * span}
                with open(out / "results.jsonl", "a", encoding="utf-8") as log:
                    log.write(json.dumps(told, ensure_ascii=False) + "\n")
                print(json.dumps(told, ensure_ascii=False), flush=True)
            if args.status and not args.calm:
                tell_server("rest", "rest")
            if args.detail and (stacks := data / "server.jsonl.stacks").exists():
                shutil.copy(stacks, out / f"stacks-{size}.json")
    finally:
        if server:
            server.terminate()
            try:
                server.wait(15)
            except subprocess.TimeoutExpired:
                server.kill()
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "serve", "load"))
    for name, kind, usual in (("out", str, None), ("data", str, None), ("port", int, 8931), ("origin", str, None), ("name", str, "x"),
                              ("sizes", str, "50,100,200,300"), ("seconds", float, 45), ("every", float, 3), ("patience", float, 2), ("longest", float, 60),
                              ("limit", int, 500), ("persons", int, 1), ("closed", int, 0), ("writes", float, 0), ("rate", float, 0), ("status", str, ""), ("settle", float, 5), ("there", int, 0),
                              ("keep", str, None), ("cores", str, "")):
        parser.add_argument("--" + name, type=kind, default=usual)
    parser.add_argument("--clients", default="1,3,6")
    parser.add_argument("--leaving", default="6-2")
    parser.add_argument("--detail", action="store_true")
    parser.add_argument("--today", action="store_true", help="each page asks for the work of today as well")
    parser.add_argument("--calm", action="store_true", help="with --status: no inspection runs")
    parser.add_argument("--still", action="store_true", help="without the background's rounds over all projects")
    args = parser.parse_args()
    if args.command == "load":
        args.clients, args.leaving = int(args.clients), int(args.leaving)
    {"run": run, "serve": serve, "load": load}[args.command](args)


if __name__ == "__main__":
    main()
