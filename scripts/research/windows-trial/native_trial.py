"""Trial instrument: starts the team server natively on Windows and says what fails (no product change).

    python native_trial.py facts          what this Python offers for the calls the server makes
    python native_trial.py chain          init and serve, adding one stand-in after another (winposix.py)
    python native_trial.py engine         the training engine: the lock as it is, then the same versions for Windows
    python native_trial.py suite NAME [PARTS] [--only a.spec.ts ...]   web/e2e-team against the specs' own server
    python native_trial.py real           the real entry point: lock, journey, stop during a training, backup, restore

Prints no environment. All data is made here (small drawn pictures, invented accounts).
"""
import collections
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
WEB = REPO / "web"
WORK = Path(os.environ.get("RUNNER_TEMP") or os.environ.get("TEMP") or "/tmp") / "team-trial"
ENGINE = REPO / ".team-engine" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
EVERY = "fcntl,flags,unix,dirfd,fsync,share"  # not "ids": as user 0, tarfile calls os.chown, which Windows lacks
PASSWORD = "harbour lantern " + secrets.token_hex(6)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def say(*words):
    print(*words, flush=True)


def head(text):
    say("\n==== " + text)


def child_env(parts="", utf8=True, **more):
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="", PYTHONPATH=os.pathsep.join([str(HERE), str(REPO)]),
               MV_TRIAL_SHIM=parts, MODU_GETITUNE_PRETRAINED="0", PYTHONUNBUFFERED="1")
    if ENGINE.is_file():
        env["MODU_GETITUNE_PYTHON"] = str(ENGINE)
    env["VISION_AI_PYTHON"] = sys.executable
    env.pop("PYTHONUTF8", None)
    if utf8:
        env["PYTHONUTF8"] = "1"
    env.update(more)
    return env


def run(args, *, env=None, text_in=None, timeout=900, tail=14, cwd=REPO):
    started = time.monotonic()
    try:
        done = subprocess.run([str(a) for a in args], cwd=cwd, env=env, input=(text_in or "").encode(),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        code, raw = done.returncode, done.stdout
    except subprocess.TimeoutExpired as exc:
        code, raw = "timeout", exc.stdout or b""
    text = raw.decode("utf-8", "replace")
    rows = [row for row in text.splitlines() if row.strip()]
    for row in rows[-tail:]:
        say("   |", row[:230])
    say("   -> exit", code, "after %.1f s" % (time.monotonic() - started))
    return code, text


def certificate(folder):
    import datetime
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    folder.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    names = x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))])
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(hours=1))
            .not_valid_after(now + datetime.timedelta(days=1)).add_extension(names, False).sign(key, hashes.SHA256()))
    (folder / "cert.pem").write_bytes(made.public_bytes(serialization.Encoding.PEM))
    (folder / "key.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    return folder / "cert.pem", folder / "key.pem"


def answers(port):
    context = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen("https://localhost:%d/" % port, context=context, timeout=3) as page:
            return page.status == 200
    except OSError:
        return False


class Server:
    def __init__(self, args, env, port, log):
        self.port, self.log = port, Path(log)
        self.log.parent.mkdir(parents=True, exist_ok=True)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.out = self.log.open("ab")
        self.process = subprocess.Popen([str(a) for a in args], cwd=REPO, env=env, stdin=subprocess.DEVNULL,
                                        stdout=self.out, stderr=subprocess.STDOUT, creationflags=flags)

    def ready(self, seconds=120):
        started = time.monotonic()
        while time.monotonic() - started < seconds:
            if self.process.poll() is not None:
                say("   server ended with", self.process.returncode, "after %.1f s" % (time.monotonic() - started))
                return False
            if answers(self.port):
                say("   server answers after %.1f s" % (time.monotonic() - started))
                return True
            time.sleep(0.5)
        say("   no answer in", seconds, "s")
        return False

    def tail(self, rows=14):
        for row in self.log.read_text(encoding="utf-8", errors="replace").splitlines()[-rows:]:
            say("   |", row[:230])

    def stop(self, hard=False, seconds=60):
        """Ctrl+Break is what a Windows service host sends; TerminateProcess is what a forced stop does."""
        started = time.monotonic()
        if self.process.poll() is None:
            if hard or os.name != "nt":
                self.process.kill() if hard else self.process.terminate()
            else:
                import signal
                self.process.send_signal(signal.CTRL_BREAK_EVENT)
            try:
                self.process.wait(seconds)
            except subprocess.TimeoutExpired:
                say("   did not stop in", seconds, "s; terminated")
                self.process.kill()
                self.process.wait()
        self.out.close()
        say("   stopped (%s) with %s after %.1f s" % ("forced" if hard else "asked", self.process.returncode,
                                                    time.monotonic() - started))


def errors_in(log):
    """Tracebacks of a server log: the exception and the last product line it came through, counted."""
    rows = Path(log).read_text(encoding="utf-8", errors="replace").splitlines()
    found, place, inside = collections.Counter(), "", False
    for row in rows:
        if "Traceback (most recent call last)" in row:
            inside, place = True, ""
            continue
        if not inside:
            continue
        frame = re.match(r'\s*(?:\|\s*)?\s*File "([^"]+)", line (\d+), in (\S+)', row)
        if frame:
            path = frame[1].replace("\\", "/")
            if "/backend/" in path and "site-packages" not in path:
                place = "backend/" + path.split("/backend/", 1)[1] + ":" + frame[2] + " " + frame[3]
        elif re.match(r"^[A-Za-z_][\w.]*(Error|Exception|Interrupt|Exit|Expired)\b", row):
            kept = re.sub(r"[0-9a-f]{8,}", "<id>", row)
            kept = re.sub(r"'[A-Z]:[^']*'", "'<path>'", kept)
            found[(kept[:170], place)] += 1
            inside = False
    say("   exceptions in the server's log: %d kinds" % len(found))
    for (what, where), count in found.most_common(30):
        say("   %4d x %s  [%s]" % (count, what, where))


# ---------------------------------------------------------------------------------------------------------------------

def facts():
    import platform
    import stat
    import tempfile
    head("facts of this machine and Python")
    say("system", platform.system(), platform.release(), platform.version(), "| Python", platform.python_version())
    for name in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK", "O_PATH", "fwalk", "geteuid", "fchmod", "killpg", "getpgid",
                 "setxattr", "statvfs", "getloadavg", "sched_getaffinity", "link", "symlink", "fork"):
        say("  os.%-18s %s" % (name, hasattr(os, name)))
    say("  socket.AF_UNIX       ", hasattr(socket, "AF_UNIX"))
    say("  os.supports_dir_fd   ", len(os.supports_dir_fd), "functions; supports_fd", sorted(f.__name__ for f in os.supports_fd))
    say("  rmtree refuses links ", shutil.rmtree.avoids_symlink_attacks)
    say("  absolute path anchor ", repr(Path(tempfile.gettempdir()).anchor), "(backend/api/v2/inspection_folders.py absolute() accepts '/' only)")
    folder = Path(tempfile.mkdtemp(prefix="facts-"))

    def attempt(what, act):
        try:
            say("  %-66s %s" % (what, act() or "works"))
        except BaseException as exc:
            say("  %-66s %s: %s" % (what, type(exc).__name__, str(exc).replace(str(folder), "<folder>")[:110]))

    a, b = folder / "a.txt", folder / "b.txt"
    a.write_text("a")
    b.write_text("b")
    attempt("os.open() of a folder", lambda: os.close(os.open(folder, os.O_RDONLY)))
    with b.open("rb"):
        attempt("os.replace() onto a file another reader has open", lambda: os.replace(a, b))
        attempt("delete of a file another reader has open", b.unlink)
    inner = folder / "inner"
    inner.mkdir()
    (inner / "x").write_text("x")
    with (inner / "x").open("rb"):
        attempt("rename of a folder while a file in it is open", lambda: os.rename(inner, folder / "moved"))
    os.chmod(b, 0o600)
    say("  mode after chmod 0600                                             ", oct(stat.S_IMODE(b.stat().st_mode)))
    attempt("symbolic link as this account", lambda: os.symlink(b, folder / "link"))
    attempt("hard link", lambda: os.link(b, folder / "hard"))
    deep = folder
    for _ in range(12):
        deep = deep / ("n" * 30)

    def long_path():
        deep.mkdir(parents=True)
        (deep / "photo.png").write_text("x")
        return "works at %d characters" % len(str(deep / "photo.png"))
    attempt("path beyond 260 characters", long_path)
    (folder / "Case.png").write_text("1")
    say("  Case.png and case.png are the same file                           ", (folder / "case.png").exists())
    for name in ("aux.png", "colon:name.png", "dot.", "space "):
        attempt("file name %r" % name, lambda name=name: (folder / name).write_text("x") and "kept as %r" % sorted(
            p.name for p in folder.iterdir() if p.is_file() and p.name not in ("a.txt", "b.txt", "link", "hard", "Case.png")))
    attempt("Korean text to a redirected output without PYTHONUTF8", lambda: subprocess.run(
        [sys.executable, "-c", "print('관리자')"], env=child_env(utf8=False), capture_output=True, text=True, encoding="utf-8",
        errors="replace").stderr.strip().splitlines()[-1:] or "works")


STEPS = ("", "fcntl", "fcntl,flags", "fcntl,flags,unix", "fcntl,flags,unix,ids", EVERY)


def chain():
    server = [sys.executable, "-m", "backend.team_server"]
    head("first start as the installer does it, without PYTHONUTF8 and without any stand-in")
    base = WORK / "chain"
    run(server + ["init", "--data", base / "plain", "--admin", "admin"], env=child_env(utf8=False), text_in=PASSWORD + "\n")
    cert, key = certificate(base / "tls")
    dist = WEB / "dist"
    say("web/dist exists:", dist.is_dir())
    data = None
    for parts in STEPS:
        head("stand-ins: " + (parts or "none"))
        folder = base / ("d-" + (parts.replace(",", "-") or "none"))
        say(" init")
        code, _ = run(server + ["init", "--data", folder, "--admin", "admin"], env=child_env(parts), text_in=PASSWORD + "\n",
                      tail=6)
        if code != 0:
            if data is None:
                continue
            folder = data
        else:
            data = folder
        say(" serve")
        port = 8460
        log = base / ("serve-%s.log" % (parts.replace(",", "-") or "none"))
        up = Server(server + ["serve", "--data", folder, "--port", port, "--origin", "https://localhost:%d" % port,
                              "--cert", cert, "--key", key], child_env(parts), port, log)
        ok = up.ready()
        if ok:
            up.stop()
        up.tail(8)
        errors_in(log)


def engine():
    head("training engine with deploy/engine-cpu.txt")
    lock = (REPO / "deploy/engine-cpu.txt").read_text(encoding="utf-8").replace("\\\n", " ")
    rows = [row.strip() for row in lock.splitlines() if re.match(r"^[A-Za-z0-9]", row)]
    torch = [row for row in rows if re.match(r"^(torch|torchvision)==", row)]
    rest = [row for row in rows if row not in torch]
    if not ENGINE.is_file():
        run([sys.executable, "-m", "venv", REPO / ".team-engine"])
    folder = WORK / "engine"
    folder.mkdir(parents=True, exist_ok=True)
    index = ["--index-url", "https://download.pytorch.org/whl/cpu"]
    for name, wanted, extra in (("torch", torch, index), ("rest", rest, [])):
        (folder / name).write_text("\n".join(wanted) + "\n", encoding="utf-8")
        (folder / (name + "-free")).write_text("\n".join(row.split()[0] for row in wanted) + "\n", encoding="utf-8")
        say(name, "with the hashes of the lock (as deploy/install does)")
        run([ENGINE, "-m", "pip", "install", "--no-deps", "--require-hashes", "-r", folder / name, *extra], tail=8)
        say(name, "with the same versions, hashes left out")
        run([ENGINE, "-m", "pip", "install", "--no-deps", "--quiet", "-r", folder / (name + "-free"), *extra], tail=8)
    run([ENGINE, "-m", "pip", "check"], tail=12)
    run([ENGINE, "-c", "import torch, getitune, onnxruntime as o; print(torch.__version__, torch.cuda.is_available(), o.get_available_providers())"])


def playwright(url, specs, junit, password, minutes=100, **more):
    env = dict(os.environ, **more, MV_TEAM_URL=url, MV_TEAM_TEST_PASSWORD=password, PLAYWRIGHT_JUNIT_OUTPUT_NAME=str(junit), CI="1")
    try:
        done = subprocess.run(["node", "node_modules/@playwright/test/cli.js", "test", "-c", "playwright.team.config.ts",
                               *specs, "--reporter=dot,junit"], cwd=WEB, env=env, timeout=minutes * 60,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        say("   playwright exit", done.returncode)
    except subprocess.TimeoutExpired:
        say("   playwright: stopped after", minutes, "minutes")
    if not Path(junit).is_file():
        say("   no result file")
        return
    counts, failed = collections.Counter(), []
    for case in ET.parse(junit).getroot().iter("testcase"):
        node = case.find("failure") if case.find("failure") is not None else case.find("error")
        if node is not None:
            counts["failed"] += 1
            text = [row.strip() for row in re.sub(r"\x1b\[[0-9;]*m", "", node.text or "").splitlines() if row.strip()]
            failed.append((case.get("classname"), case.get("name"), text))
        elif case.find("skipped") is not None:
            counts["skipped"] += 1
        else:
            counts["passed"] += 1
    say("   RESULT passed %(passed)d, failed %(failed)d, skipped %(skipped)d" % collections.defaultdict(int, counts))
    for spec, name, text in failed:
        say("   FAILED %s :: %s" % (spec, name))
        for row in [row for row in text if re.search(r"Error|Expected|Received|expect\(|locator|status|^>", row)][:8]:
            say("        " + row[:220])


def suite(name, parts, specs):
    head("web/e2e-team on native Windows, stand-ins: %s" % (parts or "none"))
    folder = WORK / ("suite-" + name)
    cert, key = certificate(folder)
    data = folder / "data"
    data.mkdir(parents=True, exist_ok=True)
    port = 8471
    idp = folder / "idp"
    idp.mkdir(exist_ok=True)
    secret = secrets.token_urlsafe(24)
    (idp / "client-secret").write_text(secret, encoding="utf-8")
    env = child_env(parts)
    provider = subprocess.Popen([sys.executable, "-m", "backend.tests.oidc_provider", "--out", str(idp), "--host", "127.0.0.1",
                                 "--client-id", "modu-team-e2e", "--client-secret=" + secret, "--redirect-uri",
                                 "https://localhost:%d/api/session/sso/callback" % port], cwd=REPO, env=env,
                                stdout=(folder / "idp.log").open("wb"), stderr=subprocess.STDOUT)
    for _ in range(60):
        if (idp / "port").is_file() and (idp / "port").read_text():
            break
        time.sleep(0.25)
    if (idp / "port").is_file():
        env.update(MODU_OIDC_ISSUER="https://127.0.0.1:" + (idp / "port").read_text().strip(),
                   MODU_OIDC_CLIENT_ID="modu-team-e2e", MODU_OIDC_CLIENT_SECRET_FILE=str(idp / "client-secret"),
                   MODU_OIDC_CA_FILE=str(idp / "cert.pem"), MODU_OIDC_NAME="사내 계정", MODU_OIDC_NEW_ACCOUNTS="approve")
    else:
        say("   the test sign-in provider did not start:", (folder / "idp.log").read_text(errors="replace")[-400:])
    log = folder / "server.log"
    up = Server([sys.executable, WEB / "e2e-assistant/serve.py", "--data", data, "--dist", WEB / "dist", "--port", port,
                 "--origin", "https://localhost:%d" % port, "--cert", cert, "--key", key, "--no-provider"], env, port, log)
    try:
        if not up.ready():
            up.tail(20)
            errors_in(log)
            return
        part = re.search(r"-([12])$", name)
        playwright("https://localhost:%d" % port, [*specs, *(["--shard=%s/2" % part[1]] if part else [])],
                   folder / "junit.xml", "fixture-password-123", minutes=55,
                   **{name: env[name] for name in ("MODU_OIDC_ISSUER",) if name in env})
    finally:
        up.stop()
        provider.kill()
    errors_in(log)


class Client:
    def __init__(self, port, password):
        import httpx
        self.origin = "https://localhost:%d" % port
        self.http = httpx.Client(base_url=self.origin, verify=False, timeout=60)
        done = self.http.post("/api/session/login", json=dict(username="admin", password=password), headers={"Origin": self.origin})
        done.raise_for_status()
        jar = dict(row.split(";", 1)[0].split("=", 1) for row in done.headers.get_list("set-cookie"))
        self.http.cookies.clear()
        self.headers = {"Origin": self.origin, "X-CSRF-Token": jar["__Host-mv-csrf"],
                        "Cookie": "; ".join("%s=%s" % pair for pair in jar.items())}

    def ask(self, method, path, **kw):
        done = self.http.request(method, "/api/v2" + path, headers=self.headers, **kw)
        try:
            return done.status_code, done.json()
        except ValueError:
            return done.status_code, done.text[:200]


def family(pid):
    import psutil
    try:
        return {p.pid: (p.create_time(), " ".join(Path(a).name if os.sep in a else a for a in p.cmdline()[:8]))
                for p in psutil.Process(pid).children(recursive=True)}
    except psutil.Error:
        return {}


def alive(members):
    import psutil
    left = []
    for pid, (born, words) in members.items():
        try:
            if psutil.Process(pid).create_time() == born and psutil.Process(pid).is_running():
                left.append("%s" % words)
        except psutil.Error:
            pass
    return left


WATCH = {
    "no watch": "",
    "blocking read, as in the product": "import os, threading\nthreading.Thread(target=lambda: (os.read(0, 1), os._exit(1)), daemon=True).start()\n",
    "looking every 0.2 s without blocking": """import ctypes, msvcrt, os, threading, time
def watch():
    peek = ctypes.WinDLL("kernel32").PeekNamedPipe
    peek.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 5
    handle = msvcrt.get_osfhandle(0)
    while peek(handle, None, None, None, None, None):
        time.sleep(0.2)
    os._exit(1)
threading.Thread(target=watch, daemon=True).start()
""",
}


def stdin():
    """Does the thread that waits on standard input keep the training engine from loading its libraries?"""
    for library in ("numpy", "torch", "getitune.engine"):
        for name, watch in WATCH.items():
            head_, begun = "import " + library + ": " + name, time.monotonic()
            child = subprocess.Popen([str(ENGINE), "-I", "-u", "-c", watch + "import time; time.sleep(0.5)\nimport %s\nprint('loaded', flush=True)\ntime.sleep(30)" % library],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            timer = __import__("threading").Timer(90, lambda: subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(child.pid)], capture_output=True))
            timer.start()
            line = child.stdout.readline().strip()
            took = time.monotonic() - begun
            timer.cancel()
            say("   %-65s %s" % (head_, "loaded after %.1f s" % took if line == "loaded" else "NOT loaded in 90 s (%s)" % line[:80]))
            if line == "loaded" and watch:
                child.stdin.close()
                begun = time.monotonic()
                try:
                    child.wait(20)
                    say("   %-65s ended %.1f s after its owner closed the pipe" % ("", time.monotonic() - begun))
                except subprocess.TimeoutExpired:
                    say("   %-65s still running 20 s after its owner closed the pipe" % "")
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(child.pid)], capture_output=True)


def patch_engine():
    """On this machine only: the engine script looks at the pipe instead of blocking on it."""
    script = REPO / "backend/engine/getitune_fit.py"
    text = script.read_text(encoding="utf-8")
    old = "    os.read(0, 1)\n    os._exit(1)\n"
    assert old in text
    body = WATCH["looking every 0.2 s without blocking"].split("def watch():\n")[1].split("threading.Thread")[0]
    script.write_text(text.replace(old, "    import ctypes, msvcrt, time\n" + body), encoding="utf-8")
    starter = REPO / "backend/engine/getitune_adapter.py"
    text = starter.read_text(encoding="utf-8")
    assert '"-I", "-u", str(script)' in text
    starter.write_text(text.replace('"-I", "-u", str(script)', '"-I", "-X", "utf8", "-u", str(script)'), encoding="utf-8")
    say("   changed on this machine: a non-blocking look at the pipe, and UTF-8 output of the engine")


def segment():
    """Segmentation training stayed at "preparing": is it slow or stuck, and in which call?"""
    import threading
    import psutil
    spec = WEB / "e2e-team/photo-work.spec.ts"
    text = spec.read_text(encoding="utf-8")
    spec.write_text(text.replace("trainingMs = 170_000", "trainingMs = 400_000"), encoding="utf-8")
    over = threading.Event()

    def look():
        begun = {}
        while not over.wait(20):
            for p in psutil.Process().children(recursive=True):
                try:
                    words = " ".join(p.cmdline())
                    if "engine" not in words.replace("team-engine", "") or p.name().lower() != "python.exe":
                        continue
                    first = begun.setdefault(p.pid, time.monotonic())
                    use = p.cpu_times()
                    say("   [%3d s] %s: cpu %.0f s, %d MB, %d threads" % (time.monotonic() - first, " ".join(
                        Path(w).name for w in p.cmdline()[-4:])[:90], use.user + use.system, p.memory_info().rss >> 20, p.num_threads()))
                    if p.exe().lower().find("team-engine") >= 0 or ".team-engine" in words:
                        done = subprocess.run(["py-spy", "dump", "--pid", str(p.pid)], capture_output=True, text=True,
                                              encoding="utf-8", errors="replace", timeout=60)
                        rows = [r for r in (done.stdout or done.stderr).splitlines() if r.strip()]
                        for row in rows[3:15]:
                            say("        " + row[:170])
                except (psutil.Error, OSError, subprocess.SubprocessError) as exc:
                    say("   look:", type(exc).__name__)
    watcher = threading.Thread(target=look, daemon=True)
    watcher.start()
    suite("segment", "fsync", ["e2e-team/photo-work.spec.ts", "--grep", "보기 전용은 분할과"])
    over.set()
    spec.write_text(text, encoding="utf-8")


def log_times(data):
    """How long each training took, from the folder it wrote."""
    for log in Path(data).glob("projects/*/models/*/local_worker.log"):
        files = [f.stat().st_mtime for f in log.parent.rglob("*") if f.is_file()]
        say("   training folder written over %.0f s; last lines: %s" % (max(files) - min(files), log.read_text(
            encoding="utf-8", errors="replace")[-420:].replace("\n", " ")))


def patient():
    """The first-use spec waits 220 s for a training; a real install on two processors can need longer."""
    for path, old, new in ((WEB / "e2e-team/team.spec.ts", "timeout: 220000", "timeout: 1500000"),
                           (WEB / "playwright.team.config.ts", "timeout: 300_000", "timeout: 1_800_000")):
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


TRACED = """
import sys, traceback
from pathlib import Path
from backend import team_restore
try:
    team_restore.restore(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    print("restored")
except BaseException as exc:
    while exc is not None:
        last = traceback.extract_tb(exc.__traceback__)[-1]
        ours = [f for f in traceback.extract_tb(exc.__traceback__) if "backend" in f.filename][-1]
        print(type(exc).__name__, str(exc)[:200], "| at", Path(ours.filename).name, ours.lineno, ours.name)
        exc = exc.__cause__ or exc.__context__
"""


def patch_restore():
    """On this machine only: compare paths with the separator of Windows, and free the name before the rename."""
    script = REPO / "backend/team_restore.py"
    text = script.read_text(encoding="utf-8")
    for old, new in (('value.startswith(old + "/")', 'value.startswith((old + "/", old + os.sep))'),
                     ("        os.replace(root, retired)\n", "        retired.rmdir()\n        os.replace(root, retired)\n")):
        assert old in text
        text = text.replace(old, new)
    script.write_text(text, encoding="utf-8")
    say("   restore changed on this machine: path separator, and the name freed before the rename")


def real():
    parts = EVERY
    patient()
    server = [sys.executable, "-m", "backend.team_server"]
    base = WORK / "real"
    data = base / "data"
    cert, key = certificate(base / "tls")
    env = child_env(parts, MV_BACKUP_LOCK_WAIT="2")
    port = 8480
    serve = server + ["serve", "--port", port, "--origin", "https://localhost:%d" % port, "--cert", cert, "--key", key]
    log = base / "server.log"
    head("real entry point: init")
    run(server + ["init", "--data", data, "--admin", "admin"], env=env, text_in=PASSWORD + "\n", tail=6)
    head("real entry point: serve")
    up = Server(serve + ["--data", data], env, port, log)
    if not up.ready():
        up.tail(25)
        return
    head("a second server and a backup on the same data folder while it runs (both must be refused)")
    run(server + ["serve", "--port", port + 1, "--origin", "https://localhost:%d" % (port + 1), "--cert", cert, "--key", key,
                  "--data", data], env=env, tail=4, timeout=60)
    run([sys.executable, "-m", "backend.team_restore", "backup", data, base / "early.tar.gz"], env=env, tail=4, timeout=120)
    head("first use in the browser on the real server: account, project, photos, training, one photo judged")
    playwright(up_url := "https://localhost:%d" % port, ["e2e-team/team.spec.ts"], base / "junit.xml", PASSWORD, minutes=15)
    log_times(data)
    try:
        client = Client(port, PASSWORD)
        status, listed = client.ask("GET", "/projects")
        projects = listed.get("items") or listed.get("projects") or []
        project = projects[0]["id"]
        say("   projects:", status, len(projects))
        for hard in (False, True):
            head("stop during a training: " + ("forced (TerminateProcess)" if hard else "asked (Ctrl+Break)"))
            status, job = client.ask("POST", "/projects/%s/training" % project, json={"speed": "precise"})
            say("   training:", status, job.get("state"), job.get("code", ""), str(job.get("message", ""))[:120])
            members = {}
            for _ in range(180):
                now = client.ask("GET", "/projects/%s/jobs/%s" % (project, job.get("id")))[1]
                members = family(up.process.pid) or members
                if now.get("state") == "running" and any("getitune_fit" in words for _, words in members.values()):
                    time.sleep(6)
                    now = client.ask("GET", "/projects/%s/jobs/%s" % (project, job.get("id")))[1]
                    break
                if now.get("state") in ("failed", "completed"):
                    break
                time.sleep(1)
            say("   job:", now.get("state"), now.get("stage"), now.get("progress"), "| children:", [w for _, w in members.values()])
            up.stop(hard=hard)
            for wait in (0, 3, 12):
                time.sleep(wait)
                say("   children still running %d s later:" % wait, alive(members))
            up = Server(serve + ["--data", data], env, port, log)
            if not up.ready():
                up.tail(20)
                return
            client = Client(port, PASSWORD)
            time.sleep(3)
            now = client.ask("GET", "/projects/%s/jobs/%s" % (project, job.get("id")))
            say("   the same job after the restart:", now[0], now[1].get("state"), now[1].get("code") or now[1].get("error"))
        head("registering a server folder with a Windows path")
        share = base / "share" / "입고"
        share.mkdir(parents=True)
        revision = client.ask("GET", "/server/inspection-folders")[1].get("orderRevision")
        say("  ", client.ask("POST", "/server/inspection-folders/roots",
                             json=dict(path=str(share.parent), password=PASSWORD, orderRevision=revision)))
        say("  ", client.ask("POST", "/server/inspection-folders", json=dict(name="입고", input=str(share))))
        head("what the administrator's screen says about backups")
        say("  ", str(client.ask("GET", "/server/backups"))[:300])
    except Exception as exc:
        say("   the journey broke:", type(exc).__name__, str(exc)[:300])
    head("stop, then backup and restore")
    up.stop()
    archive = base / "backup.tar.gz"
    code, _ = run([sys.executable, "-m", "backend.team_restore", "backup", data, archive], env=env, tail=14)
    if code == 0:
        code, _ = run([sys.executable, "-m", "backend.team_restore", "restore", base / "restored", archive], env=env, tail=20)
        if code != 0:
            say(" the whole chain of errors behind that message")
            run([sys.executable, "-c", TRACED, base / "traced", archive], env=dict(
                env, VISION_AI_STUDIO_USER_DATA_DIR=str(base / "traced" / "state")), tail=40)
            patch_restore()
            code, _ = run([sys.executable, "-m", "backend.team_restore", "restore", base / "restored-2", archive], env=env, tail=20)
    if code == 0:
        head("the restored folder on its own: the first folder is moved away")
        restored = base / ("restored-2" if (base / "restored-2").is_dir() else "restored")
        kept = [str(p.relative_to(restored)) for p in restored.rglob("*.json")
                if json.dumps(str(data))[1:-1] in p.read_text(encoding="utf-8", errors="replace")]
        say("   JSON files that still name the first folder:", len(kept), kept[:3])
        os.rename(data, base / "moved-away")
        again = Server(serve + ["--data", restored], env, port, base / "restored.log")
        if again.ready():
            client = Client(port, PASSWORD)
            status, listed = client.ask("GET", "/projects")
            projects = listed.get("items") or listed.get("projects") or [] if isinstance(listed, dict) else listed
            say("   projects after the restore:", status, len(projects))
            for item in projects[:1]:
                for what in ("", "/photos", "/models"):
                    status, body = client.ask("GET", "/projects/%s%s" % (item["id"], what))
                    say("   %s: %s %s" % (what or "project", status, str(body)[:160] if status >= 400 else ""))
            again.stop()
        else:
            again.tail(20)
        errors_in(base / "restored.log")
    errors_in(log)


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    command, rest = sys.argv[1], sys.argv[2:]
    if command == "suite":
        only = rest[rest.index("--only") + 1:] if "--only" in rest else []
        named = rest[:rest.index("--only")] if "--only" in rest else rest
        suite(named[0], EVERY if named[1:] == ["all"] else ",".join(named[1:]), ["e2e-team/" + spec for spec in only])
    else:
        dict(facts=facts, chain=chain, engine=engine, real=real, segment=segment, stdin=stdin, patient=patient,
             **{"patch-engine": patch_engine})[command]()
