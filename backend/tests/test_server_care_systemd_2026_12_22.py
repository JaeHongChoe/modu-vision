"""Acceptance: a backup started on the screen, with the installed units under a real systemd user manager.

The installer renders the units for a scratch installation. They get names of their own, are linked for this session
only, and are removed at the end. The server runs with the sandbox of its unit (``PrivateUsers=yes`` forces a user
manager to apply it, as newer systemd versions do on their own), so this also shows that starting a backup and the
restore drill need no right the web process did not have. Nothing of another installation is read or touched.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import uuid
from zoneinfo import ZoneInfo

import httpx
import pytest

from backend import backup_schedule

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux team server")

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "fixture-password-123"


def systemctl(*arguments, check=True):
    done = subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True, timeout=120)
    assert not check or done.returncode == 0, (arguments, done.stderr)
    return done.stdout.strip()


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


class Installation:
    def __init__(self, tmp):
        self.name = f"mv-test-{uuid.uuid4().hex[:12]}"
        self.data, checkout, home, tools = tmp / "data", tmp / "checkout", tmp / "home", tmp / "bin"
        self.origin = "https://localhost"
        self.startup = tmp / "listener.log"
        shutil.copytree(REPO / "backend", checkout / "backend", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copytree(REPO / "deploy", checkout / "deploy")
        (checkout / "web" / "dist" / "assets").mkdir(parents=True)
        (checkout / "web" / "dist" / "index.html").write_text("frontend", encoding="utf-8")
        script(checkout / ".team-backend" / "bin" / "python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        # The installer looks for a server of another installation under the default unit name.
        script(tools / "systemctl", "#!/bin/sh\nexit 0\n")
        env = {**os.environ, "HOME": str(home), "PATH": f"{tools}:{os.environ['PATH']}", "MV_DATA": str(self.data),
               "MV_DEVICE": "cpu", "CUDA_VISIBLE_DEVICES": "", "MV_TIMEZONE": "Asia/Seoul"}
        for name in ("XDG_CONFIG_HOME", "MODU_INSPECTION_ROOTS", "MV_TEAM_UNIT", "VISION_AI_PYTHON"):
            env.pop(name, None)
        self.data.mkdir()
        self.checkout = checkout

        def run(*command, input=""):
            done = subprocess.run([str(part) for part in command], cwd=checkout, env=env, capture_output=True, text=True,
                                  timeout=240, input=input)
            assert done.returncode == 0, (command, done.stdout[-2000:], done.stderr[-2000:])

        run(".team-backend/bin/python", "-m", "backend.team_server", "init", "--data", self.data, "--admin", "admin",
            input=PASSWORD + "\n")
        (self.data / "projects").mkdir(exist_ok=True)
        # The installer validates a positive port even with --no-start. It never
        # serves here. Only the scratch unit below starts the actual listener.
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            run("deploy/install-service", "--no-start", "--self-signed", "--port", port, "--origin", self.origin)

        self.server, self.backup, self.timer = (self.name + end for end in (".service", "-backup.service", "-backup.timer"))
        more = {"MV_TEAM_UNIT": self.server, "MV_BACKUP_UNIT": self.name + "-backup", "HOME": str(home),
                "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
        more |= {name: os.environ[name] for name in ("PYTHONPATH", "LD_LIBRARY_PATH") if os.environ.get(name)}
        lines = "".join(f'Environment="{name}={value}"\n' for name, value in more.items())
        self.files = []
        for ending, extra in ((".service", lines + "PrivateUsers=yes\n"), ("-backup.service", lines), ("-backup.timer", "")):
            text = (home / ".config/systemd/user" / f"modu-team{ending}").read_text(encoding="utf-8")
            if ending == ".service":
                assert f"--port {port} " in text
                text = text.replace(f"--port {port} ", "--port 0 ")
                extra += f"StandardError=truncate:{self.startup}\n"
            path = tmp / (self.name + ending)
            path.write_text(text.replace("[Service]\n", "[Service]\n" + extra), encoding="utf-8")
            self.files.append(path)
        self.client = httpx.Client(base_url=self.origin, timeout=30, headers={"Origin": self.origin},
                                   verify=ssl.create_default_context(cafile=str(self.data / "tls" / "server.crt")))

    def start(self):
        systemctl("link", "--runtime", *map(str, self.files))
        systemctl("start", self.server, self.timer)
        self.serving()
        answer = self.client.post("/api/session/login", json=dict(username="admin", password=PASSWORD))
        assert answer.status_code == 200, answer.text
        self.client.headers["X-CSRF-Token"] = answer.json()["csrf_token"]

    def remove(self):
        self.client.close()
        for unit in (self.timer, self.backup, self.server):
            systemctl("stop", unit, check=False)
        systemctl("disable", "--runtime", self.server, self.backup, self.timer, check=False)
        systemctl("reset-failed", self.server, self.backup, check=False)
        systemctl("daemon-reload", check=False)

    def pid(self):
        return int(systemctl("show", self.server, "-p", "MainPID", "--value"))

    def serving(self, seconds=180):
        def healthy():
            if int(systemctl("show", self.server, "-p", "NRestarts", "--value") or 0) > 1:
                pytest.fail("the server does not stay up\n" + self.log())
            if not self.startup.exists():
                return False
            address = re.search(r"Uvicorn running on https://[^ ]+:(\d+)", self.startup.read_text(errors="replace"))
            if not address:
                return False
            self.client.base_url = f"{self.origin}:{address[1]}"
            try:
                return self.client.get("/health").status_code == 200
            except httpx.TransportError:
                return False

        self.until(healthy, seconds)

    def until(self, reached, seconds=180):
        end = time.monotonic() + seconds
        while not reached():
            if time.monotonic() > end:
                pytest.fail("not reached in time\n" + self.log())
            time.sleep(0.3)

    def log(self):
        server = self.startup.read_text(errors="replace")[-2000:] if self.startup.exists() else ""
        return server + subprocess.run(["journalctl", "--user", "-n", "40", "--no-pager", "-o", "cat", "-u", self.server,
                               "-u", self.backup], capture_output=True, text=True).stdout[-4000:]

    def get(self, path):
        answer = self.client.get("/api/v2" + path)
        assert answer.status_code == 200, answer.text
        return answer.json()


@pytest.fixture
def installation(tmp_path):
    try:
        state = subprocess.run(["systemctl", "--user", "is-system-running"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("no systemd user manager on this machine")
    if state.stdout.strip() not in ("running", "degraded", "starting"):
        pytest.skip("no systemd user manager on this machine")
    made = Installation(tmp_path)
    try:
        made.start()
        yield made
    finally:
        made.remove()
        left = systemctl("list-unit-files", "--no-legend", made.name + "*", check=False)
        assert not left, left


def test_two_requests_on_the_screen_make_one_backup_and_the_service_comes_back(installation):
    site = installation
    overview = site.get("/server/backups")
    assert overview["schedule"] == "active" and overview["nextRunAt"] and overview["intervalSeconds"] == 86400
    # 03:00 of the installation's zone, whatever the clock of this machine is.
    assert datetime.fromisoformat(overview["nextRunAt"]).astimezone(ZoneInfo("Asia/Seoul")).strftime("%H:%M") == "03:00"
    controls = site.get("/server/backups/controls")
    assert controls["start"]["blockedBy"] is None and controls["scheduleCommands"] == []
    before = site.pid()

    body = dict(password=PASSWORD)
    assert site.client.post("/api/v2/server/backups/start", json=body).status_code == 202
    try:
        second = site.client.post("/api/v2/server/backups/start", json=body)
        assert second.status_code in (409, 503), second.text
    except httpx.TransportError:
        pass  # the service already stopped
    # Directly too, as the timer would: systemd joins the run.
    systemctl("start", "--no-block", site.backup)

    success = site.data / "backups" / "last-success.json"
    site.until(success.is_file)
    site.until(lambda: systemctl("show", site.backup, "-p", "ActiveState", "--value") in ("inactive", "failed"))
    assert systemctl("show", site.backup, "-p", "Result", "--value") == "success"
    site.serving()
    assert site.pid() not in (0, before)

    archives = list((site.data / "backups" / "scheduled").glob("*.tar.gz"))
    assert len(archives) == 1 and re.fullmatch(r"\d{8}T\d{15}Z\.tar\.gz", archives[0].name)
    overview = site.get("/server/backups")
    assert [(row["result"], row["kind"], row["requestedBy"]) for row in overview["history"]] == [
        ("succeeded", "scheduled", "admin")]
    assert overview["scheduledFailureAt"] is None and not overview["running"]

    # The restore drill inside the sandbox of the service: the server stays the same process.
    serving = site.pid()
    answer = site.client.post("/api/v2/server/backups/drill", json=body)
    assert answer.status_code == 202, answer.text
    site.until(lambda: site.get("/server/backups/controls")["drill"]["state"] != "running")
    drill = site.get("/server/backups/controls")["drill"]
    assert drill["state"] == "succeeded" and drill["archive"] == archives[0].name, json.dumps(drill, ensure_ascii=False)
    assert not (site.data / "tmp" / "backup-drill").exists()
    assert site.pid() == serving
    assert drill["storesVerified"] and overview["scheduledCutAt"] is None

    # A run that is killed before it can write anything: only systemd knows.
    script(site.checkout / "deploy" / "backup-scheduled", "#!/bin/sh\nexec sleep 600\n")
    systemctl("start", "--no-block", site.backup)
    site.until(lambda: systemctl("show", site.backup, "-p", "MainPID", "--value") not in ("", "0"))
    systemctl("kill", "--signal=KILL", site.backup)
    site.until(lambda: systemctl("show", site.backup, "-p", "ActiveState", "--value") == "failed")
    assert site.get("/server/backups")["scheduledCutAt"]

    # As an upgrade does it: the line of the timer changes while the timer runs, and the next run follows.
    def next_run():
        shown = systemctl("show", "--timestamp=us+utc", site.timer, "-p", "NextElapseUSecRealtime", "--value")
        return backup_schedule._stamp(shown)

    timer = site.files[2]
    text = timer.read_text(encoding="utf-8")
    assert "OnCalendar=*-*-* 03:00:00 Asia/Seoul\n" in text and next_run().hour == 18
    timer.write_text(text.replace(" Asia/Seoul", " America/Phoenix"), encoding="utf-8")
    systemctl("daemon-reload")
    assert next_run().hour == 10, "03:00 in Phoenix, which has no summer time"


# ---------- what the installer and the upgrade say about the timer ----------

@pytest.fixture
def timer(tmp_path):
    """A daily timer with a name of its own that starts nothing but ``true``, under the real user manager."""
    try:
        state = subprocess.run(["systemctl", "--user", "is-system-running"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("no systemd user manager on this machine")
    if state.stdout.strip() not in ("running", "degraded", "starting"):
        pytest.skip("no systemd user manager on this machine")
    name = f"mv-test-{uuid.uuid4().hex[:12]}"
    units = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "systemd" / "user"
    drop_in = units / f"{name}.timer.d"
    service, clock = tmp_path / f"{name}.service", tmp_path / f"{name}.timer"
    service.write_text("[Service]\nType=oneshot\nExecStart=/bin/true\n", encoding="utf-8")
    clock.write_text("[Timer]\nOnCalendar=*-*-* 03:00:00 Asia/Seoul\n", encoding="utf-8")

    def said():
        done = subprocess.run(["bash", REPO / "deploy/site-zone", "--backup", "Asia/Seoul"], capture_output=True, text=True,
                              env={**os.environ, "MV_BACKUP_UNIT": name}, timeout=60)
        assert done.returncode == 0, done.stderr
        return done.stdout, done.stderr

    try:
        systemctl("link", "--runtime", service, clock)
        systemctl("start", clock.name)
        yield clock, drop_in, said
    finally:
        systemctl("stop", clock.name, check=False)
        shutil.rmtree(drop_in, ignore_errors=True)
        systemctl("disable", "--runtime", service.name, clock.name, check=False)
        systemctl("daemon-reload", check=False)
        systemctl("reset-failed", clock.name, check=False)
        left = systemctl("list-unit-files", "--no-legend", name + "*", check=False)
        assert not left, left


def test_the_sentence_about_the_backup_is_the_answer_of_the_real_service_manager(timer):
    clock, drop_in, said = timer
    shown, warned = said()
    assert re.search(r"현장 시간대\(Asia/Seoul\) 03시에 실행합니다\. 다음 실행: \d{4}-\d\d-\d\d 03:00\.", shown), (shown, warned)

    drop_in.mkdir(parents=True)
    (drop_in / "override.conf").write_text("[Timer]\nOnCalendar=\nOnCalendar=*-*-* 04:30:00 Asia/Seoul\n", encoding="utf-8")
    systemctl("daemon-reload")
    shown, warned = said()
    assert "일정(*-*-* 04:30:00 Asia/Seoul)" in shown and " 04:30(Asia/Seoul)" in shown and "03시" not in shown, (shown, warned)

    systemctl("stop", clock.name)
    shown, warned = said()
    assert not shown and "꺼져 있어" in warned and f"systemctl --user enable --now {clock.name}" in warned, (shown, warned)

    shutil.rmtree(drop_in)
    clock.write_text("[Timer]\nOnCalendar=*-*-* 03:00:00 Asia/Seoull\n", encoding="utf-8")
    systemctl("daemon-reload")
    shown, warned = said()
    assert not shown and "불러오지 못해" in warned and "enable --now" in warned, (shown, warned)
