"""Linux, from the repository root via day_run.sh. No access to an installed site's database."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import random
import re
import secrets
import shutil
import socket
import ssl
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import psutil
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'integrations/python')]
ZONE = ZoneInfo("Asia/Seoul")
HOST = socket.inet_ntoa(bytes((127, 0, 0, 1)))
REG = "/api/v2/server/inspection-folders"
PROJECTS = "/api/v2/projects"
clock = time.monotonic


def child_environment():
    # Only the test server and backup tool. This driver still measures the real disk during the run.
    path = os.pathsep.join(filter(None, (str(ROOT / "backend/tests/steady_disk"), os.environ.get("PYTHONPATH"))))
    return dict(os.environ, PYTHONPATH=path)


def environment(data):
    for name, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs"),
                         ("XDG_CACHE_HOME", "cache")):
        os.environ[name] = str(data / folder)
    os.environ['MV_DATA'] = str(data)
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)


def photo(i, bad=False, large=False):
    size = 480 if large else 128
    image = Image.new("RGB", (size, size), (90, 125, 140))
    if large:
        image = Image.frombytes("RGB", image.size, random.Random(i).randbytes(3 * size**2))
    pen = ImageDraw.Draw(image)
    pen.ellipse((12, 12, size - 12, size - 12), fill=(195, 195, 195))
    if bad:
        pen.rectangle((45, 40, 75, 60), fill=(140, 15, 20))
    image.putpixel((1, 1), (i % 256, i // 256 % 256, i // 65536))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def now():
    return datetime.now(ZONE)


def free_port():
    with socket.socket() as s:
        s.bind((HOST, 0))
        port = s.getsockname()[1]
    if subprocess.check_output(["ss", "-Hltn", "sport", "=", str(port)]):
        raise RuntimeError("포트를 사용할 수 없습니다.")
    return port


class Tracebacks:
    """Preserve code locations only. A source line, message or path may identify a person or a session."""
    frame = re.compile(r'^\s*File "(?:.*[/\\])?([A-Za-z_]\w*\.py)", line (\d+), in ([\w<>.]+)\s*$')
    exception = re.compile(r'^([A-Za-z_]\w*(?:\.\w+)*)(?=:|\s*$)')

    def __init__(self, root):
        self.path = root / "exceptions.json"
        self.kinds = {}
        self.frames = None
        # Defer creation until after the plant has a counter for a failed write.

    def line(self, text):
        if text.strip() == "Traceback (most recent call last):":
            self.frames = []
            self.at = now().isoformat()
            return
        if self.frames is None:
            return
        if match := self.frame.match(text):
            self.frames.append(" ".join(match.groups()))
        elif match := self.exception.match(text):
            key = (self.frames[-1] if self.frames else "unknown") + " " + match[1]
            kind = self.kinds.setdefault(key, dict(count=0, first=self.at, stack=self.frames))
            kind.update(count=kind["count"] + 1, last=self.at)
            self.frames = None
            # A service restart reuses this collector. A stop during the write leaves the previous file intact.
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.kinds, indent=2), encoding="utf-8")
            temporary.replace(self.path)
            return key


class Plant:
    def __init__(self, root, mail):
        self.root, self.mail = root, mail
        self.data = root / 'data'
        self.accounts = ["operator" + str(i) for i in range(4)]
        self.password = "Aa7-" + secrets.token_urlsafe(24)
        self.sessions = []
        self.backlog = 0
        self.projects, self.runs, self.models = [], [], []
        self.errors = Counter()
        self.delays = Counter()
        self.samples = defaultdict(list)
        self.hour_samples = defaultdict(list)
        self.hourly = []
        self.trace_sites = Counter()
        self.traces = Tracebacks(root)
        try:
            self.traces.path.write_text("{}", encoding="utf-8")
        except OSError:
            self.errors["trace write"] += 1
        self.stale = Counter()
        self.lock = threading.Lock()
        self.inputs = [dict(), dict()]
        self.verdicts = {}
        self.lines = {}
        self.pids = []
        self.line = None
        self.child = None
        self.thread = None
        self.ctx = ssl.create_default_context(cafile=str(root / "cert.pem"))
        self.port = free_port()
        self.origin = f"https://localhost:{self.port}"

    def setup(self):
        from backend.engine.shared_accounts import AccountStore
        (self.data / "projects").mkdir(parents=True)
        users = AccountStore(self.data / "accounts/accounts.sqlite")
        users.bootstrap(self.accounts[0], self.password)
        for name in self.accounts[1:]:
            users.create_user(name, self.password)
        self.start(self.data)

    def start(self, data):
        environment(data)
        self.child = subprocess.Popen([sys.executable, '-m', 'backend.team_server', 'serve', '--data', str(data),
                                      '--port', str(self.port), '--origin', self.origin, '--device', 'cpu',
                                      '--cert', str(self.root / 'cert.pem'), '--key', str(self.root / 'key.pem')],
                                      env=child_environment(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.pids.append(self.child.pid)
        self.thread = threading.Thread(target=self.logs, args=(self.child.stdout,))
        self.thread.start()
        print(now(), "server", self.child.pid, flush=True)
        for user in self.accounts:
            client = httpx.Client(base_url=self.origin, headers={"Origin": self.origin},
                                  verify=self.ctx, timeout=30, trust_env=False,
                                  limits=httpx.Limits(keepalive_expiry=1.5))
            self.sessions.append(client)
            if len(self.sessions) == 1:
                end = clock() + 180
                while self.child.poll() is None and clock() < end:
                    try:
                        if client.get("/health").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(.3)
                else:
                    raise RuntimeError("서비스 시작 실패")
            result = self.call("login", "/api/session/login", "POST", user=len(self.sessions)-1,
                               json=dict(username=user, password=self.password))
            client.headers["X-CSRF-Token"] = result["csrf_token"]

    def stop(self):
        for client in self.sessions:
            client.close()
        self.sessions.clear()
        if self.child is not None:
            if self.child.poll() is None:
                self.child.terminate()
                try:
                    self.child.wait(timeout=120)
                except subprocess.TimeoutExpired:
                    self.child.kill()
                    self.child.wait()
                    self.errors['shutdown'] += 1
            else:
                self.errors['early exit'] += 1
            self.thread.join()
            self.child.stdout.close()
            self.child = None

    def call(self, kind, path, method='GET', user=0, raw=False, **kwargs):
        start = clock()
        status = 0
        try:
            response = self.sessions[user].request(method, path, **kwargs)
            status = response.status_code
            if not response.is_success:
                try:
                    reason = response.json().get("code")
                except ValueError:
                    reason = "unknown"
                raise RuntimeError(f"{kind} {status} {reason}")
            return response.content if raw else response.json()
        finally:
            self.measure(kind, start, status)

    def job(self, base, receipt, report=False):
        end = clock() + 1200
        while clock() < end:
            path = "/report-jobs/" if report else "/jobs/"
            item = self.call("report-status" if report else "job", base + path + receipt['id'])
            if item["state"] in ("completed", "done"):
                return item
            if item["state"] in ("failed", "stopped", "aborted"):
                raise RuntimeError(f"job {item['state']} {item.get('error')}")
            time.sleep(1)
        raise TimeoutError(path)

    def train(self, task, round_no=0):
        if not round_no:
            props = dict(name=task, task=task, teamDefaultRole="inspector")
            if task == 'classification':
                props["normalLabel"] = "good"
            pid = self.call("project", PROJECTS, "POST", json=props)['id']
            base = PROJECTS + "/" + pid
            self.projects.append(base)
        else:
            base = self.projects[0]
        print(now(), "training", task, round_no)
        files, paths = [], []
        for i in range(16 if task != 'anomaly' else 8):
            name = f"image-{round_no}-{i}.png"
            bad = task != 'anomaly' and i % 2 == 1
            files.append(("files", (name, photo(i + round_no * 100 + 500000, bad), "image/png")))
            paths.append(('defect/' if bad else 'good/') + name)
        form = dict(relativePaths=paths) if task == "classification" else dict(label="good") if task == "anomaly" else {}
        self.job(base, self.call("import", base + "/imports", "POST", files=files, data=form))
        if task == "detection":
            self.call("label", base + "/labels", "POST", json={"name": "mark"})
            for p in self.call("photos", base + "/photos")['items']:
                boxes = [dict(id="one", cls="mark", x=45, y=40, w=30, h=20)] if int(p["name"].split('-')[-1].split('.')[0])%2 else []
                self.call("box", base + "/photos/" + p['id'] + "/annotation", "PUT",
                          json=dict(revision=0, reviewed=True, boxes=boxes))
        recipe = dict(speed="fast")
        if task == "detection":
            recipe["confirmations"] = ["pretrained_required"]
            recipe["advanced"] = dict(model="yolox_tiny", inputSize=320, epochs=1, pretrained=False)
        model = self.job(base, self.call("train", base + "/training", "POST", json=recipe))["modelId"]
        if round_no:
            return
        self.models.append(model)
        if task != "detection":
            self.call("designate", base + "/models/" + model + "/active", "PUT",
                      json=dict(reason="장시간 시험용 합성 사진 모델", expectedActiveModelId=None))

    def install(self, line):
        for task in ("classification", "anomaly", "detection"):
            self.train(task)
        share = self.root / "plant"
        share.mkdir()
        self.call("allow", REG + "/roots", "POST", json=dict(path=str(share), password=self.password,
                  orderRevision=self.call("folders", REG)["orderRevision"]))
        for i, base in enumerate(self.projects[:2]):
            folder = f"camera{i}"
            src, dest = share / f"in{i}", share / f"out{i}"
            src.mkdir()
            dest.mkdir()
            self.call("register", REG, "POST", json=dict(name=folder, input=str(src), output=str(dest)))
            receipt = self.call("watch", base + "/models/" + self.models[i] + "/inspections/watch", "POST",
                                json=dict(folder=folder, copyTo=folder, quietSeconds=.2, maxAttempts=2))
            self.runs.append(base + "/inspections/" + receipt['id'])
        base = self.projects[0]
        self.call("mail", base + "/alert-mail", "PUT", json=dict(recipients=["test@" + "local.invalid"]))
        self.call("send", base + "/alert-mail/test", "POST")
        if line:
            from modu_line import Client

            class ObservedClient(Client):
                # The client maps 429 and 5xx to a safe re-check. Keep the wire status too.
                def _connection(inner, timeout=None):
                    conn = super()._connection(timeout)
                    original = conn.getresponse

                    def response():
                        result = original()
                        observation.status = result.status
                        return result

                    conn.getresponse = response
                    return conn

            self.wire = observation = threading.local()
            path = base + "/line-originals"
            settings = self.call("kept", path)["settings"]
            self.call("limit", path + "/settings", "PUT", json=dict(days=1, gigabytes=1, expected=settings))
            key = self.call("issue", base + "/inference-keys", "POST", json=dict(name="입력"))["key"]
            self.line = ObservedClient(self.origin + base + "/models/operating/infer", key, str(self.root / "cert.pem"), timeout=20, retries=0)

    def _info(self, *args):
        try:
            self.log.info(*args)
        except Exception:
            self.errors["service log"] += 1

    def measure(self, kind, start, status):
        self._info("HTTP %s %s", kind, status)
        try:
            with self.lock:
                self.samples[kind].append((round((clock() - start)*1000, 2), status))
                if status >= 500 or not status:
                    self.errors[f"{kind} HTTP {status}"] += 1
        except Exception:
            self.errors["measurement"] += 1

    def logs(self, source):
        # stop() joins the previous reader. Never attach its unfinished stack to a new service.
        self.traces.frames = None
        for line in source:
            text = line.decode(errors="replace")
            self._info(text.rstrip("\r\n"))
            try:
                level = re.search(r'\b(INFO|WARNING|ERROR|DEBUG|CRITICAL)\b', text)
                kind = self.traces.line(text)
                with self.lock:
                    self.levels[level[0] if level else "other"] += 1
                    if "Traceback (most recent call last)" in text:
                        self.errors["traceback"] += 1
                    if kind:
                        self.trace_sites[kind] += 1
            except Exception:
                # A broken collector must not stop the pipe and block the service.
                self.errors["trace write"] += 1

    def feed(self, i, n):
        # Reuse an older name after a full minute. A duplicate has its own name and receipt.
        seq = n % 200
        name = f'p{n - 20 if seq == 81 else n}.png'
        original = n-1 if seq == 27 else n
        data = photo(original + i*100000, original % 20 == 0)
        if seq == 49:
            data = b"broken-" + str(n).encode()
        folder = self.root / "plant" / f"in{i}"
        temp = folder / "incoming.tmp"
        temp.write_bytes(data)
        temp.replace(folder / name)
        digest = hashlib.sha256(data).hexdigest()
        self.inputs[i][name, digest] = ("skip" if seq == 27 else "broken" if seq == 49 else
                                        "bad" if n % 20 == 0 else "normal")
        self.journal.write(json.dumps([i, name, digest, self.inputs[i][name, digest]]) + "\n")

    def line_input(self, n):
        data = photo(n, n % 20 == 0, large=True)
        name = f"part{n}.png"
        start = clock()
        self.wire.status = 0
        reply = self.line.inspect_bytes(data, name, part_id=str(n))
        self.measure("line", start, self.wire.status)
        if not reply.decision_id or reply.verdict == "합격":
            self.errors["line " + str(reply.refusal or reply.verdict)] += 1
        digest = hashlib.sha256(data).hexdigest()
        self.lines[name, digest] = reply.decision_id
        self.journal.write(json.dumps(["line", name, digest, reply.decision_id]) + "\n")

    def decide(self, n):
        run = self.runs[0]
        status = self.call("inspection", run)
        rows = self.call("rows", run + "/rows", params=dict(after=self.last, limit=10))
        for item in rows["items"]:
            pid = int(item["id"])
            self.last = pid
            if item["verdict"] != "REVIEW" or item.get("decision") or item.get("inputIssue"):
                continue
            if int(item['name'][1:-4]) % 200 == 49:
                continue
            path = f"{run}/photos/{pid}/decision"
            guard = dict(revision=item["decisionRevision"], policyRevision=status["policyRevision"])
            result = self.call("reject", path, "POST", json=dict(decision="NG", **guard))
            undo = n % 17 == 0
            self.verdicts[pid] = undo
            self.journal.write(json.dumps(["NG", pid, undo]) + "\n")
            if undo:
                guard["revision"] = result["decisionRevision"]
                self.call("undo", path, "DELETE", params=guard)
            return
        self.errors["no verdict candidate"] += 1

    def exports(self):
        base = self.projects[0]

        def report():
            receipt = self.call("report", base + "/models/" + self.models[0] + "/reports", "POST")
            urls = self.job(base, receipt, report=True)["downloadUrls"]
            if not any(urls.values()):
                self.errors["no report"] += 1
            for kind, url in urls.items():
                if url and not self.call("report-" + kind, url, raw=True, timeout=180):
                    self.errors["empty report"] += 1

        def sheet():
            preview = self.call("preview", base + "/evaluation-sheet-preview", timeout=180)
            self.call("sheet", base + "/evaluation-sheets", "POST", json=dict(expected=preview["inputs"]), timeout=180)

        # A rejected sheet must not prevent either CSV request for this hour.
        for name, run in (
            ("report", report), ("sheet", sheet),
            ("results", lambda: self.call("results", self.runs[0] + "/results.csv", raw=True, timeout=180)),
            ("decisions", lambda: self.call("decisions", base + "/decisions?format=csv&limit=1000", raw=True, timeout=180)),
        ):
            try:
                if run() == b"":
                    self.errors["empty " + name] += 1
            except Exception as exc:
                self.errors[f"export {name} {type(exc).__name__} {str(exc)[:80]}"] += 1

    def operations(self):
        base = self.projects[0]
        if clock() >= self.next_day:
            self.day = self.call("day", base + "/operation-day", user=3)
            self.next_day = clock() + 59
        day = self.day
        self.call("summary", base + "/decision-summary", user=3,
                  params={k: day[k] for k in ("start", "end")})
        self.days.add(day["day"])

    def work(self, seconds):
        # web/src/api/homeHooks.ts, inspectionPolling.ts, screens/access/{TodayQueue,ExpertAnswers}
        # and screens/operation/{OperationOverview,useToday}.
        from concurrent.futures import ThreadPoolExecutor
        base = self.projects[0]
        tasks = [
            (3, "folders", lambda n: [self.feed(i, n) for i in range(2)]),
            (10, "verdict", self.decide),
            (5, "health", lambda n: self.call("health", "/health")),
            (15, "home", lambda n: self.call("home", "/api/v2/home")),
            (30, "review", lambda n: self.call("review", base + "/review?summary=true&includeOtherProjects=true")),
            (30, "answers", lambda n: self.call("answers", base + "/review/questions/answers")),
            (1, "watch1", lambda n: self.call("watch1", self.runs[0], user=1)),
            (1, "watch2", lambda n: self.call("watch2", self.runs[1], user=2)),
            (15, "status", lambda n: self.call("status", base + "/operations-status", user=3)),
            (30, "summary", lambda n: self.operations()),
            (3600, "exports", lambda n: self.exports()),
            (10800, "train", lambda n: self.train("classification", n)),
            (60, "minute", lambda n: self.minute(n)),
        ]
        if self.line:
            tasks.append((2, "line", self.line_input))
        self.last = 0
        self.days = set()
        self.next_day = 0
        self.started = now()
        print("start", self.started, "end", self.started + timedelta(seconds=seconds), "pid", os.getpid())
        self.call("projects", PROJECTS + "?limit=5")
        self.operations()
        self.ready()
        start = clock()
        backup, restart = 21600, 28800
        ticks = Counter()
        pending = {}
        # Give pages different phases. A browser never starts another poll of a still-pending query.
        offsets = dict(watch1=.2, watch2=.7, health=1.3, home=3.1, status=7.5, answers=12.4, review=8.2,
                       summary=19, verdict=1.5)
        line_pending = []
        self.backlog = 0

        def perform(key, fn, n):
            try:
                fn(n)
            except Exception as exc:
                message = f"{key} {type(exc).__name__} {str(exc)[:100]}"
                self.errors[message] += 1
                if self.errors[message] == 1:
                    print(now(), message)

        with ThreadPoolExecutor(10) as pool:
            while True:
                elapsed = min(clock() - start, seconds)
                if self.child.poll() is not None:
                    raise RuntimeError("서비스 중단")
                for interval, key, fn in tasks:
                    n = int((elapsed + offsets.get(key, 0)) // interval)
                    if ticks[key] >= n:
                        continue
                    if key == "line":
                        line_pending = [f for f in line_pending if not f.done()]
                        if len(line_pending) >= 6:
                            continue
                    elif key in pending and not pending[key].done():
                        continue
                    if key == "line" and line_pending:
                        self.backlog += 1
                    if ticks[key] + 1 < n:
                        self.delays[key] += n - ticks[key] - 1
                        if key in ("line", "folders", "verdict", "minute", "health"):
                            self.errors["missed " + key] += n - ticks[key] - 1
                    ticks[key] = n
                    future = pool.submit(perform, key, fn, n)
                    if key == "line":
                        line_pending.append(future)
                    else:
                        pending[key] = future
                if elapsed >= seconds:
                    break
                if elapsed >= min(backup, restart):
                    before = clock()
                    for future in [*pending.values(), *line_pending]:
                        future.result()
                    # The product takes an exclusive data lock for backup. Drain and restart for that too.
                    self.stop()
                    if elapsed >= backup:
                        self.backup()
                        backup += 21600
                    if elapsed >= restart:
                        restart += 28800
                    self.start(self.data)
                    self.ready()
                    self.maintenance.append(round(clock() - before, 2))
                    start += self.maintenance[-1]
                time.sleep(.08)
        for key, interval in (("folders", 3), ("verdict", 10), ("line", 2), ("minute", 60)):
            if (key != "line" or self.line) and ticks[key] < int(seconds // interval):
                self.errors["unfinished " + key] += 1
        if seconds < 3600:
            self.exports()
        self.ready()
        if seconds % 60:
            self.minute(math.ceil(seconds/60))
        print(now(), "draining", self.errors)

    def ready(self):
        end = clock() + 180
        for run in self.runs:
            while True:
                try:
                    status = self.call("reopen", run)
                    if status["state"] == "running":
                        break
                except RuntimeError as exc:
                    if " 503 " not in str(exc):
                        raise
                if clock() >= end:
                    raise TimeoutError("검사 재개")
                time.sleep(1)

    def backup(self):
        archive = self.root / "last.tar.gz"
        staging = self.root / "new.tar.gz"
        self.archive("backup", self.data, staging)
        staging.replace(archive)
        return archive

    def archive(self, action, data, path, *args):
        environment(data)
        result = subprocess.run([sys.executable, "-m", "backend.team_restore", action, str(data), str(path), *args],
                                env=child_environment(), capture_output=True, text=True, timeout=1800,
                                encoding="utf-8", errors="replace")
        if result.returncode:
            raise RuntimeError(action + " " + result.stderr[-500:])

    def minute(self, n):
        processes = []
        server = psutil.Process(self.child.pid)
        for proc in [server, *server.children(recursive=True)]:
            try:
                with proc.oneshot():
                    processes.append(dict(pid=proc.pid, rss=proc.memory_info().rss, fds=proc.num_fds(),
                                          threads=proc.num_threads(), sockets=len(proc.net_connections(kind="inet"))))
            except psutil.NoSuchProcess:
                continue
        if not processes or sum(p["rss"] for p in processes) > 8*1024**3:
            self.errors["process memory"] += 1
        groups = {}
        for directory in (self.data, self.root / 'tmp'):
            sizes = Counter()
            for folder, dirs, files in os.walk(directory):
                for name in files:
                    path = Path(folder) / name
                    try:
                        stat = path.lstat()
                    except FileNotFoundError:
                        continue
                    kind = path.suffix or "no suffix"
                    if re.fullmatch(r"\.[a-f0-9]{10,}", kind):
                        kind = "digest"
                    sizes[kind] += stat.st_size
                    if directory.name == 'tmp' and time.time() - stat.st_mtime > 3600:
                        self.errors["stale temp"] += 1
                        self.stale[path.name] += 1
            groups[directory.name] = sizes
        with self.lock:
            samples, self.samples = self.samples, defaultdict(list)
            levels, self.levels = self.levels, Counter()
        for key, rows in samples.items():
            self.hour_samples[key].extend(rows)
        if n % 60 == 0:
            self.hourly.append(self.timings(self.hour_samples))
            self.hour_samples.clear()
        timings = self.timings(samples)
        info = dict(minute=n, time=now().isoformat(), processes=processes, sizes=groups, requests=timings,
                    free=shutil.disk_usage(self.root).free, levels=levels, load=os.getloadavg(), mail=len(self.mail.messages))
        if self.line:
            try:
                kept = self.call("kept", self.projects[0] + "/line-originals")
                info['line'] = {k: kept[k] for k in ('usedBytes', 'limitBytes', 'level')}
                if kept['usedBytes'] > kept['limitBytes']:
                    self.errors["line retention"] += 1
            except (httpx.HTTPError, RuntimeError):
                self.errors["line retention unreadable"] += 1
        with (self.root / 'minutes.jsonl').open('a', encoding="utf-8") as stream:
            print(json.dumps(info), file=stream)
        self.minutes.append(info)
        if n % 60 == 0:
            print(now(), "minute", n, processes, "issues", self.errors)

    @staticmethod
    def timings(samples):
        timings = {}
        for key, rows in samples.items():
            values = sorted(ms for ms, status in rows)
            timings[key] = dict(n=len(rows), median=statistics.median(values), p95=values[math.ceil(.95*len(rows))-1],
                                max=max(values), server=sum(status >= 500 for _, status in rows),
                                limited=sum(status == 429 for _, status in rows),
                                conflict=sum(status == 409 for _, status in rows))
        return timings

    def assess(self):
        # Compare like-for-like steady windows inside each uninterrupted service lifetime.
        groups = defaultdict(list)
        for row in self.minutes:
            groups[row['processes'][0]['pid']].append(row)
        for rows in groups.values():
            if len(rows) < 50:
                continue
            early, late = rows[10:25], rows[-15:]
            for field, margin in (("rss", 128*1024**2), ("fds", 12), ("threads", 6)):
                def typical(window):
                    return statistics.median(sum(p[field] for p in r['processes']) for r in window)
                if typical(late) > typical(early) + margin:
                    self.errors['growth ' + field] += 1
            for key in {k for row in rows for k in row['requests']}:
                def latency(window):
                    return [r['requests'][key]['p95'] for r in window if key in r['requests']]
                a, b = latency(early), latency(late)
                if a and b and statistics.median(b) > max(2*statistics.median(a), statistics.median(a)+100):
                    self.errors['slower ' + key] += 1
        if self.line and len(self.minutes) >= 720 and not any(
                r['line']['usedBytes'] >= r['line']['limitBytes'] * .98 for r in self.minutes if 'line' in r):
            self.errors["line limit not exercised"] += 1
        if not self.mail.messages:
            self.errors['mail'] += 1
        if len(self.minutes) >= 720 and len(self.days) < 2:
            self.errors["midnight"] += 1
        if not (self.root / "service.log").stat().st_size:
            self.errors["missing service log"] += 1

    def audit(self, restored=False):
        def check(value, reason):
            if not value:
                self.errors[("restore " if restored else "") + reason] += 1

        def csv_rows(data):
            return csv.DictReader(io.StringIO(data.decode("utf-8-sig")))

        counts = []
        for i, run in enumerate(self.runs):
            base = self.projects[i]
            jid = run.rsplit("/", 1)[1]
            check(self.call("project-read", base)["activeModelId"] == self.models[i], "model")
            records = {}
            after = ""
            while True:
                params = dict(after=after, limit=1000)
                page = self.call("records", base + "/decisions", params=params, timeout=180)
                sheet = self.call("record-csv", base + "/decisions", raw=True, params=dict(params, format="csv"), timeout=180)
                for row, export in zip(page["items"], csv_rows(sheet), strict=True):
                    key = row["decisionId"]
                    check(key == export["판정 번호"] and row["verdict"] == export["판정"], "decision csv")
                    check(key not in records, "duplicate receipt")
                    records[key] = row
                    if row["overrideHistory"]:
                        check(json.loads(export["판정 변경 이력"]) == row["overrideHistory"], "history csv")
                after = page["nextCursor"]
                if not after:
                    break
            seen = Counter()
            line = {}
            judged = set()
            for key, row in records.items():
                identity = row["name"], row.get("photoHash")
                if row["source"] == "api":
                    line[identity] = key
                    check(row["verdict"] != "합격", "line pass")
                    continue
                seen[identity] += 1
                kind = self.inputs[i].get(identity)
                check((row["verdict"] == "건너뜀") == (kind == "skip"), "duplicate handling")
                if kind != "skip":
                    judged.add(key)
                if kind in ("broken", "bad"):
                    check(row["verdict"] != "합격", "unsafe pass")
            check(seen == Counter(self.inputs[i].keys()), "receipt mismatch")
            check(line.keys() == (self.lines if i == 0 else {}).keys(), "line identities")
            check(len(line) == sum(r["source"] == "api" for r in records.values()), "line duplicate")
            if not i:
                check(all(value is None or line.get(key) == value for key, value in self.lines.items()), "line ids")
                check(sum(len(r["overrideHistory"]) for r in records.values()) ==
                      len(self.verdicts) + sum(self.verdicts.values()), "unmatched actions")
            results = self.call("results", run + "/results.csv", raw=True, timeout=180)
            result_ids = set()
            for row in csv_rows(results):
                key = jid + "-" + row["번호"]
                check(key not in result_ids and key in judged, "unexpected result")
                result_ids.add(key)
                if i == 0 and int(row["번호"]) in self.verdicts:
                    undo = self.verdicts[int(row["번호"])]
                    check(row["수정 판정"] == ("" if undo else "불합격"), "verdict csv")
            check(result_ids == judged, "result count")
            if not i:
                copies = defaultdict(list)
                if not restored:
                    for path in (self.root / "plant/out0").glob("*/*"):
                        if path.is_file() and path.name.startswith(jid + "-"):
                            copies[hashlib.sha256(path.read_bytes()).hexdigest()].append(path.parent.name)
                for pid, undo in self.verdicts.items():
                    row = records.get(f"{jid}-{pid}", {})
                    acts = row.get("overrideHistory", [])
                    check([a.get("decision") for a in acts] == (["NG", None] if undo else ["NG"]), "verdict history")
                    if not restored:
                        check(copies[row.get("photoHash")] == [row.get("verdict")], "copy verdict")
            counts.append(dict(input=len(self.inputs[i]), receipts=len(records), results=len(result_ids),
                               line=len(line), changes=sum(len(r["overrideHistory"]) for r in records.values())))
        return counts

    def finish(self):
        # Allow final atomic publications and copy moves to settle before taking a snapshot.
        deadline = clock() + 300
        time.sleep(8)
        while True:
            try:
                if not any(self.call("drain", run).get("queueLength") for run in self.runs):
                    break
            except (httpx.HTTPError, RuntimeError):
                self.errors["drain unreadable"] += 1
            if clock() >= deadline:
                self.errors["undrained"] += 1
                break
            time.sleep(2)
        self.before = self.checked_audit()
        self.stop()
        archive = self.backup()
        restored = self.root / "restored"
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        self.archive("restore", restored, archive, digest)
        self.start(restored)
        self.ready_restored()
        self.after = self.checked_audit(True)
        if self.before != self.after:
            self.errors["restore totals"] += 1

    def checked_audit(self, restored=False):
        for attempt in range(3):
            try:
                return self.audit(restored)
            except (httpx.HTTPError, RuntimeError) as exc:
                self.errors["audit " + str(exc)[:80]] += 1
                time.sleep(2)
        return None

    def ready_restored(self):
        end = clock() + 300
        while clock() < end:
            try:
                for run in self.runs:
                    self.call("restored", run)
                return
            except RuntimeError as exc:
                if "upgrade_check_running" not in str(exc):
                    raise
                time.sleep(2)
        raise TimeoutError("복원 점검")

    def report(self, summary):
        outcome = "보류" if self.errors else "통과"
        summary.update(outcome=outcome, hourly=self.hourly, staleNames=self.stale,
                       serviceLogBytes=(self.root / "service.log").stat().st_size)
        (self.root / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        lines = [
            f"# 장시간 운전 시험 · {outcome}",
            f"측정 {len(self.minutes)}분 / 계획 {summary['hours'] * 60:g}분 · 메일 {summary['mail']}통",
            f"서비스 로그 {summary['serviceLogBytes']:,}바이트 · 예외별 첫 호출 경로와 발생 시각은 exceptions.json에 있습니다.",
            "", "|시간|서버 RSS (MiB)|열린 파일|스레드|데이터 (MiB)|홈 p95 (ms)|라인 p95 (ms)|5xx|",
            "|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for row, calls in zip((r for r in self.minutes if r['minute'] % 60 == 0), self.hourly):
            proc = row['processes'][0]
            values = [row['minute']//60, round(proc['rss']/2**20), proc['fds'], proc['threads'],
                      round(sum(row['sizes']['data'].values())/2**20),
                      *(calls.get(key, {}).get('p95', '—') for key in ('home', 'line')),
                      sum(item['server'] for item in calls.values())]
            lines.append("|" + "|".join(map(str, values)) + "|")
        lines.extend(["", "## 입력과 판정 대조", "", "|구분|감시 입력|전체 기록|검사 결과|라인 기록|수정·취소|",
                      "|---|---:|---:|---:|---:|---:|"])
        for label, key in (("원본", "counts"), ("복원", "restored")):
            for i, item in enumerate(summary[key] or [], 1):
                lines.append(f"|{label} {i}|" + "|".join(map(str, item.values())) + "|")
        if self.errors:
            lines.extend(["", "## 보류 사유", ""])
            lines.extend(f"- {reason} ({n}회)" for reason, n in self.errors.most_common())
        lines.extend(["", "분별 관측값은 minutes.jsonl, 시간별 요청 통계와 예외 위치는 result.json에 있습니다."])
        (self.root / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    import logging
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hours", type=float, default=12)
    parser.add_argument("--line", action="store_true")
    args = parser.parse_args()
    if not 0 < args.hours <= 20:
        parser.error("한 번의 시험은 0시간 초과 20시간 이하입니다.")
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    if not (ROOT / "web/dist/assets").is_dir():
        parser.error("팀 웹 화면을 먼저 빌드하십시오.")
    (root / 'tmp').mkdir()
    (root / 'pid').write_text(str(os.getpid()), encoding="utf-8")
    environment(root / "data")
    for key in list(os.environ):
        if key.startswith(("MODU_SMTP_", "MODU_OIDC_", "MODU_INSPECTION_", "MODU_ASSISTANT_")):
            del os.environ[key]
    os.environ.update(TMPDIR=str(root / "tmp"), MODU_SERVICE_ENV=os.devnull,
                      MODU_PATCH_ORT_DEVICE="cpu", MV_TIMEZONE="Asia/Seoul", MODU_GETITUNE_PRETRAINED="0")
    from backend.tests.mail_listener import MailListener, self_signed
    self_signed(root)
    with MailListener() as mail, (root / "input.jsonl").open("w", buffering=1, encoding="utf-8") as journal:
        os.environ.update(MODU_SMTP_HOST=HOST, MODU_SMTP_PORT=str(mail.port),
                          MODU_SMTP_SECURITY="none", MODU_SMTP_FROM="notice@" + "local.invalid")
        plant = Plant(root, mail)
        plant.journal = journal
        plant.log = logging.getLogger("service")
        plant.log.setLevel(logging.INFO)
        plant.log.propagate = False
        try:
            log = logging.FileHandler(root / "service.log", encoding="utf-8")
            log.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
            plant.log.addHandler(log)
        except OSError:
            plant.errors["service log"] += 1
        plant.minutes, plant.maintenance, plant.levels = [], [], Counter()
        try:
            plant.setup()
            plant.install(args.line)
            plant.work(args.hours * 3600)
            if len(plant.verdicts) != int(args.hours * 360):
                plant.errors["verdict count"] += 1
            plant.finish()
            plant.stop()
            plant.assess()
        except BaseException as exc:
            plant.errors[str(exc)[:300] or type(exc).__name__] += 1
            raise
        finally:
            plant.stop()
            summary = dict(hours=args.hours, line=args.line, minutes=len(plant.minutes), pids=plant.pids,
                           maintenance=plant.maintenance, delays=plant.delays, lineOverlap=plant.backlog,
                           mail=len(mail.messages), issues=plant.errors,
                           counts=getattr(plant, 'before', None), restored=getattr(plant, 'after', None),
                           traceSites=plant.trace_sites, days=sorted(getattr(plant, "days", [])))
            print(now(), summary)
            plant.report(summary)
        return int(bool(plant.errors))


if __name__ == "__main__":
    sys.exit(main())
