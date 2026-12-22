"""Where inspection time goes: folder watch, folder inspection, single photos, the line API and the gateway.

Runs the team server in this process (loopback HTTP, proxy mode) with per-stage timers (stage_timers.py), on
projects trained here from synthetic photos (fast speed, no pretrained weights), and drives each path with 1, 2 and 4
concurrent sources. Every measurement records the host load average before and after. Only aggregate numbers leave
this script; the synthetic photos and projects stay in the work folder.

  setup:    python scripts/rebuild/measure_inspection_throughput.py setup --work DIR
  measure:  python scripts/rebuild/measure_inspection_throughput.py measure --work DIR --label before --out FILE
            [--gateway-python PATH]  (an interpreter with the gateway requirements, for the gateway path)

measure restores the trained data folder from the copy setup made, so runs of two code versions start equal.
No pretrained weights are downloaded or registered: detection and segmentation train from scratch, and setup lets
those synthetic models be designated (inside this process only) so the watch and line paths can be measured.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import locale
import math
import os
from pathlib import Path
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]

TASKS = ("classification", "anomaly", "detection", "segmentation")
SIZE = (1280, 960)
FINISHED = ("completed", "needs_review", "aborted", "failed", "interrupted", "stopped", "done")


def load():
    return list(os.getloadavg())


def pct(values, q):
    if not values:
        return None
    if q == .5:
        return statistics.median(values)
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)]


def stats(values):
    return dict(n=len(values), median=pct(values, .5), p95=pct(values, .95), min=min(values) if values else None,
                max=max(values) if values else None)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def environment(work: Path, data: Path):
    for name, folder in [("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")]:
        os.environ[name] = str(data / folder)
    os.environ.update(MODU_V2_TRAINING_PROFILE="product", MODU_GETITUNE_PRETRAINED="0",
                      MODU_INSPECTION_ROOTS=str(work / "folders"), VISION_AI_STUDIO_API_TOKEN=uuid.uuid4().hex)


class Server:
    def __init__(self, work: Path, timers: bool, *, data=None):
        import requests
        import uvicorn
        data = data or work / "data"
        environment(work, data)
        (data / "web" / "assets").mkdir(parents=True, exist_ok=True)
        self.missing = []
        if timers:
            import stage_timers
            self.missing = stage_timers.install()
        from backend.api.v2 import designation
        # Measurement only (see the docstring): keep the synthetic detection and segmentation models designatable.
        designation.needs_pretrained_file = lambda project, model_id: False
        designation.undesignate_unapproved = lambda project: None
        from backend.team_server import make_app
        self.app = make_app(data, data / "web", "https://bench.test", behind_proxy=True)
        self.port = free_port()
        config = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning", access_log=False,
                                timeout_graceful_shutdown=5)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 120
        while not self.server.started:
            if time.monotonic() > deadline or not self.thread.is_alive():
                raise RuntimeError("server did not start")
            time.sleep(.05)
        self.base = f"http://127.0.0.1:{self.port}/api/v2"
        self.token = self.app.state.core.state.api_token
        if timers:  # a watch worker's pause between scans is waiting, not work
            import stage_timers
            for state in (self.app.state, self.app.state.core.state):
                event = getattr(state, "inspection_shutdown", None)
                if event is not None and not getattr(event.wait, "__stage__", None):
                    event.wait = stage_timers.wrap(event.wait, "watch_idle_wait")
        self.requests = requests
        if timers:
            self.watch_commits = stage_timers.watch_commits

    def client(self):
        session = self.requests.Session()
        session.headers["X-Vision-Token"] = self.token
        return session

    def call(self, session, method, path, **kwargs):
        kwargs.setdefault("timeout", 300)
        response = session.request(method, self.base + path, **kwargs)
        if response.status_code >= 400:
            raise RuntimeError(f"{method} {path}: {response.status_code} {response.text[:400]}")
        return response.json() if response.content else None

    def register_folder(self, body):
        """Folder changes need a signed-in administrator. The account exists only in this restored copy."""
        from fastapi.testclient import TestClient
        from backend.team_server import COOKIE
        origin = "https://bench.test"
        accounts = self.app.state.accounts
        if not hasattr(self, "admin"):
            password = uuid.uuid4().hex
            accounts.bootstrap("bench-admin", password)
            session = accounts.login("bench-admin", password, transport="cookie")
            self.admin = TestClient(self.app, base_url=origin,
                                    headers={"Origin": origin, "X-CSRF-Token": session["csrf_token"]})
            self.admin.cookies.set(COOKIE, session["token"])
        response = self.admin.post("/api/v2/server/inspection-folders", json=body)
        if response.status_code >= 400:
            raise RuntimeError(f"folder registration: {response.status_code} {response.text[:400]}")

    def stop(self):
        self.server.should_exit = True
        self.thread.join(90)


# ----------------------------------------------------------------------------------------------- setup

def setup(args):
    import measure_model_timing as timing
    args.work.mkdir(mode=0o700, parents=True, exist_ok=False)
    work = args.work.resolve()
    (work / "folders").mkdir()
    server = Server(work, timers=False)
    api = server.client()

    class Bridge:  # measure_model_timing's helpers call api.get/post with paths below /api/v2
        def __getattr__(self, name):
            method = getattr(api, name)
            if name in ("get", "post", "put", "patch", "delete"):
                return lambda path, **kw: method(server.base + path, **kw)
            return method

    bridge = Bridge()
    makers = {
        "classification": lambda: timing.classification(bridge, SIZE, ["OK", "NG"], 20),
        "detection": lambda: timing.detection(bridge, SIZE, 40),
        "segmentation": lambda: timing.segmentation(bridge, SIZE, 40),
        "anomaly": lambda: timing.anomaly(bridge, SIZE, 40),
    }
    projects = {}
    try:
        for task in args.tasks.split(","):
            started_at = time.monotonic()
            project = makers[task]()
            body = {"speed": "fast"}
            if task in ("detection", "segmentation"):
                body["confirmations"] = ["pretrained_required"]
            job = server.call(api, "POST", f"/projects/{project}/training", json=body)
            done = timing.wait(bridge, project, job["id"], timeout=5400)
            if done["state"] != "done":
                projects[task] = dict(error=done.get("failureCause") or done.get("error") or done["state"])
                print(task, projects[task], flush=True)
                continue
            model = done.get("modelId") or job["id"]
            server.call(api, "PUT", f"/projects/{project}/models/{model}/active",
                        json={"reason": "처리 속도 측정용 합성 모델"})
            key = server.call(api, "POST", f"/projects/{project}/inference-keys", json={"name": "throughput"})
            projects[task] = dict(project=project, model=model, key=key["key"],
                                  trainingSeconds=round(time.monotonic() - started_at, 1))
            print(task, "ready", projects[task]["trainingSeconds"], "s", flush=True)
    finally:
        server.stop()
    # Training completion queues automatic per-model timing on a background executor.
    # Finish those reads and thumbnail writes before moving the project directory.
    from backend.api.v2 import model_timing
    model_timing._background.shutdown(wait=True)
    (work / "setup.json").write_text(json.dumps(projects, indent=1), encoding="utf-8")
    (work / "data").rename(work / "pristine")
    return 0


# ----------------------------------------------------------------------------------------------- photos

def photos(count: int):
    import measure_model_timing as timing
    out = []
    for i in range(count):
        x, y, w, h = timing.box(*SIZE, 20000 + i)
        mark = [(x, y), (x + w, y), (x + w, y + h)] if i % 3 == 0 else None
        out.append(timing.jpeg(timing.photo(*SIZE, 20000 + i, mark)))
    return out


# ----------------------------------------------------------------------------------------------- scenarios

class Measure:
    def __init__(self, server, setup_rows, images, args):
        self.server, self.rows, self.images, self.args = server, setup_rows, images, args
        import stage_timers
        self.timers = stage_timers

    def prior_runs(self, task):
        """Inspection runs already in the project: every new run and line request reads their evidence."""
        project = self.rows[task]["project"]
        for folder in (self.args.data / "projects").glob("*"):
            try:
                if json.loads((folder / "project.json").read_text(encoding="utf-8")).get("id") == project:
                    return sum(1 for _ in folder.rglob("run.sqlite"))
            except (OSError, ValueError):
                continue
        return None

    def scenario(self, name, task, concurrency, body):
        runs = self.prior_runs(task)
        before = load()
        start = time.perf_counter()
        try:
            result = body()
        except Exception as exc:  # recorded, the remaining scenarios still run
            result = dict(error=f"{type(exc).__name__}: {exc}"[:600])
        end = time.perf_counter()
        after = load()
        start = result.pop("stageStart", start)
        end = result.pop("stageEnd", end)
        result.update(scenario=name, task=task, concurrency=concurrency, seconds=round(end - start, 3), priorRuns=runs,
                      loadBefore=before, loadAfter=after,
                      stages=self.timers.summarize(self.timers.window(start, end)))
        print(json.dumps({k: v for k, v in result.items() if k != "stages"}, ensure_ascii=False), flush=True)
        return result

    # --- single photo: upload one photo, wait for its result
    def single(self, task, concurrency):
        row = self.rows[task]
        latencies, verdicts = [], {}
        per_source = self.args.single

        def source(n):
            api = self.server.client()
            mine = []
            for i in range(per_source):
                data = self.images[(n * per_source + i) % len(self.images)]
                then = time.perf_counter()
                receipt = self.server.call(api, "POST", f"/projects/{row['project']}/models/{row['model']}/inspections/upload",
                                           files=[("files", (f"s{n}-{i}.jpg", data, "image/jpeg"))])
                jid = receipt["id"]
                while True:
                    status = self.server.call(api, "GET", f"/projects/{row['project']}/inspections/{jid}")
                    if status["state"] in FINISHED:
                        break
                    time.sleep(.05)
                mine.append(time.perf_counter() - then)
                page = self.server.call(api, "GET", f"/projects/{row['project']}/inspections/{jid}/photos")
                for item in page["items"]:
                    verdicts[item.get("verdict") or item.get("reason")] = verdicts.get(item.get("verdict") or item.get("reason"), 0) + 1
            return mine

        then = time.perf_counter()
        with futures.ThreadPoolExecutor(concurrency) as pool:
            for mine in pool.map(source, range(concurrency)):
                latencies += mine
        elapsed = time.perf_counter() - then
        return dict(photos=len(latencies), latency=stats(latencies), photosPerMinute=60 * len(latencies) / elapsed,
                    verdicts=verdicts)

    def _folder_files(self, task, index, count, offset=0):
        folder = self.args.work / "folders" / f"{task}-in-{index}"
        for child in folder.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        out = self.args.work / "folders" / f"{task}-out-{index}"
        for child in list(out.iterdir()):
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        return folder

    # --- folder inspection: a folder of photos per source, all started together
    def folder(self, task, concurrency):
        row = self.rows[task]
        count = self.args.folder
        for n in range(concurrency):
            folder = self._folder_files(task, n, count)
            for i in range(count):
                (folder / f"f{n}-{i}.jpg").write_bytes(self.images[(n * count + i) % len(self.images)])
        api = self.server.client()
        then = time.perf_counter()
        jobs = [self.server.call(api, "POST", f"/projects/{row['project']}/models/{row['model']}/inspections/folder",
                                 json={"folder": f"{task} {n}"})["id"] for n in range(concurrency)]
        finished = {}
        while len(finished) < len(jobs):
            for jid in jobs:
                if jid in finished:
                    continue
                status = self.server.call(api, "GET", f"/projects/{row['project']}/inspections/{jid}")
                if status["state"] in FINISHED:
                    finished[jid] = (time.perf_counter() - then, status)
            if len(finished) < len(jobs):
                time.sleep(.25)
        elapsed = time.perf_counter() - then
        processed = sum(s.get("processed", 0) for _, s in finished.values())
        return dict(photos=processed, runSeconds=stats([t for t, _ in finished.values()]),
                    photosPerMinute=60 * processed / elapsed, states=[s["state"] for _, s in finished.values()])

    # --- folder watch: photos written into watched folders, time until each has a result
    def watch(self, task, concurrency, quiet, publication="settled"):
        row = self.rows[task]
        count = self.args.watch
        api = self.server.client()
        jobs = []
        for n in range(concurrency):
            self._folder_files(task, n, count)
            receipt = self.server.call(api, "POST", f"/projects/{row['project']}/models/{row['model']}/inspections/watch",
                                       json={"folder": f"{task} {n}", "quietSeconds": quiet,
                                             "publication": publication, "copyTo": f"{task} {n}"})
            jobs.append(receipt["id"])
        time.sleep(1)
        published, observed = {}, {}
        for n, jid in enumerate(jobs):
            folder = self.args.work / "folders" / f"{task}-in-{n}"
            for i in range(count):
                name = f"w{n}-{i}.jpg"
                temporary = folder / f"{name}.tmp1"
                temporary.write_bytes(self.images[(n * count + i) % len(self.images)])
                os.replace(temporary, folder / name)
                published[jid, name] = time.perf_counter()
        deadline = time.perf_counter() + self.args.watch_timeout
        try:
            # Poll actual result names. Scan order need not match publication order.
            while len(observed) < len(published) and time.perf_counter() < deadline:
                for jid in jobs:
                    path = f"/projects/{row['project']}/inspections/{jid}"
                    if count == 1:
                        if self.server.call(api, "GET", path).get("processed") == 1:
                            key = next(k for k in published if k[0] == jid)
                            observed.setdefault(key, time.perf_counter())
                        continue
                    page = self.server.call(api, "GET", path + "/photos?limit=500")
                    now = time.perf_counter()
                    for item in page["items"]:
                        key = (jid, item["name"])
                        if key in published:
                            observed.setdefault(key, now)
                if len(observed) < len(published):
                    time.sleep(.1)
        finally:
            for jid in jobs:
                self.server.call(api, "POST", f"/projects/{row['project']}/inspections/{jid}/cancel")
            for jid in jobs:
                for _ in range(600):
                    if self.server.call(api, "GET", f"/projects/{row['project']}/inspections/{jid}")["state"] in FINISHED:
                        break
                    time.sleep(.05)
        if len(observed) != len(published):
            raise RuntimeError(f"watch completed {len(observed)}/{len(published)}")
        latencies = [observed[key] - at for key, at in published.items()]
        commits = self.server.watch_commits() if hasattr(self.server, "watch_commits") else {}
        stored = [commits[key] - at for key, at in published.items() if key in commits]
        if hasattr(self.server, "watch_commits") and len(stored) != len(published):
            raise RuntimeError(f"watch commit samples {len(stored)}/{len(published)}")
        span = max(observed.values()) - min(published.values())
        return dict(photos=len(observed), expected=len(published), quietSeconds=quiet, publication=publication,
                    latencyFromWrite=stats(latencies), latencyToCommit=stats(stored),
                    photosPerMinuteFromWrite=60 * len(observed) / span)

    # --- line API: authenticated requests with request keys, as the gateway sends them
    def line(self, task, concurrency):
        row = self.rows[task]
        per_source = self.args.line
        url = f"{self.server.base}/projects/{row['project']}/models/operating/infer?timeoutSeconds=7"
        latencies, reasons, verdicts = [], {}, {}
        guard = threading.Lock()

        def source(n):
            session = self.server.requests.Session()
            session.headers["Authorization"] = "Bearer " + row["key"]
            mine = []
            for i in range(per_source):
                data = self.images[(n * per_source + i) % len(self.images)]
                then = time.perf_counter()
                response = session.post(url, files={"file": (f"l{n}-{i}.jpg", data, "image/jpeg")},
                                        headers={"Idempotency-Key": f"bench-{uuid.uuid4().hex}"}, timeout=60)
                mine.append(time.perf_counter() - then)
                item = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
                with guard:
                    key = (item.get("reasons") or ["200"])[0] if response.status_code == 200 else str(response.status_code)
                    reasons[key] = reasons.get(key, 0) + 1
                    verdicts[item.get("verdict")] = verdicts.get(item.get("verdict"), 0) + 1
            return mine

        warm = self.server.requests.post(url, files={"file": ("warm.jpg", self.images[0], "image/jpeg")},
                                         headers={"Authorization": "Bearer " + row["key"]}, timeout=120)
        if warm.status_code != 200:
            raise RuntimeError(f"line warm-up {warm.status_code}: {warm.text[:400]}")
        start = time.perf_counter()
        with futures.ThreadPoolExecutor(concurrency) as pool:
            for mine in pool.map(source, range(concurrency)):
                latencies += mine
        end = time.perf_counter()
        elapsed = end - start
        return dict(stageStart=start, stageEnd=end, requests=len(latencies), latency=stats(latencies),
                    requestsPerMinute=60 * len(latencies) / elapsed,
                    reasons=reasons, verdicts=verdicts)

    # --- spacing: parts that arrive at a fixed interval, whether or not the previous one was answered
    def spacing(self, task, concurrency):
        """Two parts closer than the time the single line worker is held get 재검 (inference_busy) for the second.
        Each interval uses a key of its own, so the limit of 120 requests a minute for one key does not mix in."""
        row = self.rows[task]
        url = f"{self.server.base}/projects/{row['project']}/models/operating/infer?timeoutSeconds=7"
        api = self.server.client()
        steps = []
        for interval in (float(v) for v in self.args.spacings.split(",")):
            key = self.server.call(api, "POST", f"/projects/{row['project']}/inference-keys",
                                   json={"name": f"spacing {interval}"})["key"]
            count = min(self.args.spacing, 110)

            def send(n, at):
                time.sleep(max(0, at - time.perf_counter()))
                then = time.perf_counter()
                response = self.server.requests.post(
                    url, files={"file": (f"p{n}.jpg", self.images[n % len(self.images)], "image/jpeg")},
                    headers={"Authorization": "Bearer " + key, "Idempotency-Key": f"bench-{uuid.uuid4().hex}"}, timeout=60)
                reason = (response.json().get("reasons") or ["200"])[0] if response.status_code == 200 else str(response.status_code)
                return reason, time.perf_counter() - then

            send(0, 0)  # warm-up, not counted
            before = load()
            start = time.perf_counter() + .5
            with futures.ThreadPoolExecutor(count) as pool:
                answers = list(pool.map(send, range(count), [start + i * interval for i in range(count)]))
            end = time.perf_counter()
            held = [r[2] for r in self.timers.window(start, end) if r[0] == "line_evaluate"]
            reasons = {}
            for reason, _ in answers:
                reasons[reason] = reasons.get(reason, 0) + 1
            busy = reasons.get("inference_busy", 0)
            steps.append(dict(interval=interval, parts=count, busy=busy, reasons=reasons, loadBefore=before,
                              judged=stats([t for reason, t in answers if reason != "inference_busy"]),
                              evaluateSeconds=stats(held)))
            time.sleep(1)
        return dict(steps=steps)

    # --- growth: line requests before and after more inspection runs exist in the project
    def growth(self, task, concurrency):
        row = self.rows[task]
        api = self.server.client()
        steps = []
        for step in range(3):
            if step:
                for i in range(self.args.growth):
                    receipt = self.server.call(api, "POST", f"/projects/{row['project']}/models/{row['model']}/inspections/upload",
                                               files=[("files", (f"g{step}-{i}.jpg", self.images[i % len(self.images)], "image/jpeg"))])
                    while self.server.call(api, "GET", f"/projects/{row['project']}/inspections/{receipt['id']}")["state"] not in FINISHED:
                        time.sleep(.05)
            runs = self.prior_runs(task)
            line = self.line(task, 1)
            if refusals(line):
                raise RuntimeError(f"line refusals: {refusals(line)}")
            start, end = line["stageStart"], line["stageEnd"]
            history = [r for r in self.timers.window(start, end) if r[0] == "history_read"]
            steps.append(dict(priorRuns=runs, lineMedian=line["latency"]["median"], lineP95=line["latency"]["p95"],
                              historyReadMs=1000 * statistics.median(r[2] for r in history) if history else None))
        return dict(steps=steps)

    # --- gateway: real gateway processes with a simulated PLC and camera, against this server
    def gateway(self, task, concurrency):
        row = self.rows[task]
        if not self.args.gateway_python:
            return dict(skipped="no --gateway-python")
        spool = self.args.work / "gateway"
        if spool.exists():
            shutil.rmtree(spool)
        spool.mkdir()
        images = spool / "images"
        images.mkdir()
        for i, data in enumerate(self.images):
            (images / f"{i}.jpg").write_bytes(data)
        out = spool / "result.json"
        url = f"http://127.0.0.1:{self.server.port}/api/v2/projects/{row['project']}/models/operating/infer"
        env = dict(os.environ, MODU_LINE_KEY=row["key"])
        command = [self.args.gateway_python, str(HERE / "gateway_line_driver.py"), "--url", url, "--images", str(images),
                   "--work", str(spool), "--lines", str(concurrency), "--parts", str(self.args.gateway), "--out", str(out)]
        finished = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=1800)
        if finished.returncode != 0:
            return dict(error=(finished.stdout + finished.stderr)[-1500:])
        return json.loads(out.read_text(encoding="utf-8"))


def measure(args):
    source = args.work.resolve(strict=True)
    rows = json.loads((source / "setup.json").read_text(encoding="utf-8"))
    tasks = args.tasks.split(",")
    if not set(tasks) <= set(TASKS) or not all("project" in rows.get(t, {}) for t in tasks):
        raise ValueError("Missing benchmark project")
    # Project metadata contains absolute paths. Restore only to the original location
    # and fail if it already exists, including after an interrupted measurement.
    data = source / "data"
    pristine = source / "pristine"
    if not pristine.is_dir() or pristine.is_symlink() or any(p.is_symlink() for p in pristine.rglob("*")):
        raise ValueError("Missing or unsafe benchmark snapshot")
    shutil.copytree(pristine, data)
    try:
        with tempfile.TemporaryDirectory(dir=source, prefix="measurement-") as scratch:
            work = Path(scratch)
            (work / "folders").mkdir()
            run_args = argparse.Namespace(**(vars(args) | {"work": work, "data": data}))
            return run_measurement(run_args, {t: rows[t] for t in tasks})
    finally:
        shutil.rmtree(data)


def run_measurement(args, rows):
    work = args.work
    images = photos(24)
    server = Server(work, timers=True, data=args.data)
    results = dict(label=args.label, startedAt=time.strftime("%Y-%m-%dT%H:%M:%S%z"), loadStart=load(),
                   missingTimers=server.missing, cpuCount=os.cpu_count(), runs=[], device=device_facts())
    m = Measure(server, rows, images, args)
    try:
        for task in rows:
            for i in range(4):
                for side in ("in", "out"):
                    (work / "folders" / f"{task}-{side}-{i}").mkdir()
                server.register_folder({
                    "name": f"{task} {i}", "input": str(work / "folders" / f"{task}-in-{i}"),
                    "output": str(work / "folders" / f"{task}-out-{i}"), "outputName": f"{task} out {i}"})
        for round_index in range(args.rounds):
            for task in rows:
                for concurrency in [int(c) for c in args.concurrency.split(",")]:
                    for name in args.scenarios.split(","):
                        if name == "single":
                            body = lambda: m.single(task, concurrency)
                        elif name == "folder":
                            body = lambda: m.folder(task, concurrency)
                        elif name == "watch":
                            body = lambda: m.watch(task, concurrency, args.quiet)
                        elif name == "watchrename":
                            body = lambda: m.watch(task, concurrency, args.quiet, "rename")
                        elif name == "line":
                            body = lambda: m.line(task, concurrency)
                        elif name == "growth":
                            if concurrency != 1:
                                continue
                            body = lambda: m.growth(task, 1)
                        elif name == "spacing":
                            if concurrency != 1:
                                continue
                            body = lambda: m.spacing(task, 1)
                        elif name == "gateway":
                            body = lambda: m.gateway(task, concurrency)
                        else:
                            raise SystemExit(f"unknown scenario {name}")
                        run = m.scenario(name, task, concurrency, body)
                        run["round"] = round_index
                        results["runs"].append(run)
                        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        server.stop()
        results["loadEnd"] = load()
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


# The report's stage groups (the request's breakdown). Commits and lock waits follow the stage that made them.
GROUPS = [
    ("수신", ("upload_staging", "folder_receive", "line_key_check", "line_key_activity", "line_handler")),
    ("파일 대기·안정성 확인", ("watch_scan", "intake_read_verify")),
    ("디코드", ("image_decode", "image_verify", "decode_original_check")),
    ("전처리", ("preprocess_postprocess", "region_prepare", "predict_decode_and_rules", "predict_wrapper")),
    ("모델 적재·캐시", ("model_load", "onnx_session_create", "model_cache_lookup", "policy_freeze", "model_check",
                   "model_facts", "field_policy")),
    ("추론", ("inference",)),
    ("후처리", ("overlay_write", "region_finish", "classification_cam", "capture_fault_check")),
    ("판정 기록·커밋", ("decision_record", "decision_lookup", "pass_criterion", "decision_rules", "evidence_fields",
                   "evidence_decode_hash", "history_read", "run_bookkeeping", "project_state_read", "line_record",
                   "line_evaluate", "worker_other", "input_stats_decode")),
    ("파일 복사", ("copy_out",)),
]


# Waiting on the shutdown event (the watch worker between folder checks, and the background loops of the server,
# whose waits fall into every measured window) is idle time, not work on a photo.
IDLE = ("watch_idle_wait",)


def group_of(stage):
    base = stage.split("@", 1)[1] if "@" in stage else stage
    for name, members in GROUPS:
        if base in members:
            return name
    return "판정 기록·커밋" if base == "outside" else "기타"


def refusals(run):
    http = {key: n for key, n in run.get("reasons", {}).items() if key.isdigit() and key != "200" and n}
    gateway = {f"gateway {key}": n for key, n in run.get("gatewayErrors", {}).items() if key != "0" and n}
    return http | gateway


def report(args):
    rows = []
    for path in args.inputs:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for run in data["runs"]:
            rows.append(dict(run, label=data["label"]))
    labels = list(dict.fromkeys(r["label"] for r in rows))
    # Per result: latency median and p95, throughput, line requests answered busy (재검 without judging), and the
    # one-minute load before each repetition.
    print("| 경로 | 과제 | 동시 | " + " | ".join(f"{l} 중앙값 s | {l} p95 s | {l} 분당 | {l} busy | {l} 부하" for l in labels) + " |")
    print("|---|---|---|" + "---|" * (5 * len(labels)))
    keys = list(dict.fromkeys((r["scenario"], r["task"], r["concurrency"]) for r in rows
                              if r["scenario"] not in ("growth", "spacing")))
    for scenario, task, concurrency in keys:
        cells = []
        for label in labels:
            loads = []
            same = [r for r in rows if (r["scenario"], r["task"], r["concurrency"], r["label"]) == (scenario, task, concurrency, label)]
            failures = [r for r in same if "error" in r or refusals(r)]
            if failures:
                codes = sorted({code for r in failures for code in refusals(r)})
                cells += ["–", "–", "오류 " + ", ".join(codes), "–", "–"]
                continue
            ok = [r for r in same if "skipped" not in r]
            loads += [r["loadBefore"][0] for r in same]
            lat = [r.get("latency") or r.get("latencyFromWrite") or r.get("runSeconds") or {} for r in ok]
            rate = [r.get("photosPerMinute") or r.get("requestsPerMinute") or r.get("partsPerMinute")
                    or r.get("photosPerMinuteFromWrite") for r in ok]
            med = [x["median"] for x in lat if x.get("median") is not None]
            p95 = [x["p95"] for x in lat if x.get("p95") is not None and x.get("n", 0) > 1]
            rate = [x for x in rate if x]
            busy = [(r.get("reasons") or {}).get("inference_busy", 0) for r in ok if "reasons" in r]
            asked = sum(r.get("requests") or 0 for r in ok if "reasons" in r)
            cells += [f"{statistics.median(med):.2f}" if med else "–", f"{statistics.median(p95):.2f}" if p95 else "–",
                      f"{statistics.median(rate):.0f}" if rate else ("오류" if same and not ok else "–"),
                      f"{sum(busy)}/{asked}" if busy else "–",
                      f"{min(loads):.0f}–{max(loads):.0f}" if loads else "–"]
        print(f"| {scenario} | {task} | {concurrency} | " + " | ".join(cells) + " |")
    print()
    for label in labels:
        print(f"### {label}: 사진(요청) 한 장당 단계별 시간(ms, 동시 1, 반복 중앙값)\n")
        names = [g for g, _ in GROUPS] + ["기타"]
        print("| 경로 | 과제 | " + " | ".join(names) + " | 합계 |")
        print("|---|---|" + "---|" * (len(names) + 1))
        for scenario, task, concurrency in keys:
            if concurrency != 1:
                continue
            same = [r for r in rows if (r["scenario"], r["task"], r["concurrency"], r["label"]) == (scenario, task, 1, label)
                    and "error" not in r and "skipped" not in r and not refusals(r)]
            per = []
            for r in same:
                n = r.get("photos") or r.get("requests") or r.get("parts") or 1
                totals = dict.fromkeys(names, 0.0)
                for stage, value in r["stages"].items():
                    if stage in IDLE:
                        continue
                    totals[group_of(stage)] += 1000 * value["seconds"] / n
                per.append(totals)
            if not per:
                continue
            values = {g: statistics.median(p[g] for p in per) for g in names}
            print(f"| {scenario} | {task} | " + " | ".join(f"{values[g]:.0f}" for g in names) +
                  f" | {sum(values.values()):.0f} |")
        print()
    spacing = [r for r in rows if r["scenario"] == "spacing" and "steps" in r]
    if spacing:
        print("| 결과 | 과제 | 부품 간격 s | 바쁨 재검 | 판정된 요청 중앙값 s | p95 s | 평가 중앙값 s | p95 s | 부하 |")
        print("|---|---|---|---|---|---|---|---|---|")
        for r in spacing:
            for step in r["steps"]:
                times = [step["judged"]["median"], step["judged"]["p95"], step["evaluateSeconds"]["median"],
                         step["evaluateSeconds"]["p95"]]
                print(f"| {r['label']} | {r['task']} | {step['interval']:.2f} | {step['busy']}/{step['parts']} | "
                      + " | ".join("–" if t is None else f"{t:.2f}" for t in times) + f" | {step['loadBefore'][0]:.0f} |")
        print()
    growth = [r for r in rows if r["scenario"] == "growth" and "steps" in r]
    if growth:
        print("| 결과 | 과제 | 기존 검사 수 | 라인 중앙값 s | 라인 p95 s | 이전 기록 읽기 ms |")
        print("|---|---|---|---|---|---|")
        for r in growth:
            for step in r["steps"]:
                print(f"| {r['label']} | {r['task']} | {step['priorRuns']} | {step['lineMedian']:.2f} | {step['lineP95']:.2f} | "
                      f"{(step['historyReadMs'] or 0):.0f} |")
    return 0


def device_facts():
    facts = {}
    try:
        import onnxruntime
        facts["onnxruntime"] = onnxruntime.__version__
        facts["providers"] = onnxruntime.get_available_providers()
    except ImportError:
        pass
    facts["inspectionDevice"] = os.environ.get("MODU_PATCH_ORT_DEVICE", "cpu")
    try:
        query = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.used,utilization.gpu",
                                "--format=csv,noheader"], capture_output=True, text=True,
                               encoding=locale.getpreferredencoding(False), errors="replace", timeout=20)
        facts["nvidiaSmi"] = query.stdout.strip().splitlines() if query.returncode == 0 else query.stderr.strip()[-300:]
    except (OSError, subprocess.TimeoutExpired) as exc:
        facts["nvidiaSmi"] = str(exc)
    return facts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["setup", "measure", "report"])
    parser.add_argument("inputs", nargs="*", help="result files (report)")
    parser.add_argument("--work", type=Path)
    parser.add_argument("--tasks", default=",".join(TASKS))
    parser.add_argument("--label", default="run")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--concurrency", default="1,2,4")
    parser.add_argument("--scenarios", default="single,folder,watch,line,gateway")
    parser.add_argument("--single", type=int, default=6, help="photos per source, single-photo path")
    parser.add_argument("--folder", type=int, default=12, help="photos per folder")
    parser.add_argument("--watch", type=int, default=12, help="photos per watched folder")
    parser.add_argument("--watch-timeout", type=float, default=300)
    parser.add_argument("--quiet", type=float, default=5, help="watch quietSeconds (product default 5)")
    parser.add_argument("--line", type=int, default=12, help="requests per source, line API")
    parser.add_argument("--spacing", type=int, default=24, help="parts per interval, spacing scenario")
    parser.add_argument("--spacings", default="1,0.6,0.5,0.4,0.3,0.25,0.2,0.15,0.1", help="seconds between parts")
    parser.add_argument("--gateway", type=int, default=12, help="parts per line, gateway path")
    parser.add_argument("--growth", type=int, default=40, help="single-photo runs added per growth step")
    parser.add_argument("--gateway-python")
    args = parser.parse_args(argv)
    if args.command == "report":
        return report(args)
    if args.work is None:
        parser.error("--work is required")
    if args.command == "setup":
        return setup(args)
    if not 1 <= args.watch <= 24:
        parser.error("--watch must be in 1..24 (unique photos)")
    if args.out is None:
        parser.error("--out is required for measure")
    return measure(args)


if __name__ == "__main__":
    raise SystemExit(main())
