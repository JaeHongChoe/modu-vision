"""Acceptance: the one command of docs/deploy.md for a return brings the old release back, from the backup made before the
upgrade as well, once the upgrade's own copy is gone. test_upgrade_return_2026_12_22 covers the copy.

The command of the document runs exactly as written and every further one exactly as printed, in scratch folders: a small checkout of this repository, a data
folder with its own certificate, and the real server behind it. The backup carries no private key, so the restored
folder starts without one. scripts/acceptance/upgrade_rehearsal.sh cannot see that: it keeps using the certificate of
the original folder. The package installer, uv, Node.js, npm and systemd are stand-ins; nothing outside the test folder is
touched.
"""
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "fixture-password-123"
TEAMCTL = """#!/usr/bin/env bash
# Stand-in for systemd: like a simple unit, a start succeeds even when the server then fails.
echo "$1" >> "$SERVICE_LOG"
if [[ $1 == stop && -f $SERVICE_PID ]]; then
    pid=$(<"$SERVICE_PID")
    kill "$pid" 2>/dev/null || true
    for _ in {1..300}; do kill -0 "$pid" 2>/dev/null || break; sleep .1; done
    rm -f "$SERVICE_PID"
elif [[ $1 == start ]]; then
    # upgrade_return._health reads --port from the running process, so it needs
    # the actual number in argv. Only a bind refusal before readiness can retry.
    : > "$SERVICE_LOG.server"
    ports=()
    for attempt in 1 2 3; do
        port=$(python3 -c 'import socket, sys
while True:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        if str(s.getsockname()[1]) not in sys.argv:
            print(s.getsockname()[1])
            break' "${ports[@]}") || exit 1
        ports+=("$port")
        echo "start $attempt port $port" >> "$SERVICE_LOG.server"
        first=$((1 + $(wc -l < "$SERVICE_LOG.server")))
        MV_RUNNING_REVISION=$(git rev-parse HEAD) .team-backend/bin/python -m backend.team_server serve --data "$MV_DATA" --port "$port" \\
            --origin "https://localhost:$port" --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key" \\
            >> "$SERVICE_LOG.server" 2>&1 < /dev/null &
        pid=$!
        echo "$pid" > "$SERVICE_PID"
        while kill -0 "$pid" 2>/dev/null; do
            grep -q "Uvicorn running on " "$SERVICE_LOG.server" && exit 0
            sleep .05
        done
        grep -q "Uvicorn running on " "$SERVICE_LOG.server" && break
        tail -n +"$first" "$SERVICE_LOG.server" | grep -qi 'error while attempting to bind.*address already in use' || break
    done
    cat "$SERVICE_LOG.server" >&2
fi
"""


# The same tool makes the backup first; only its last step fails.
MIGRATION_FAILS = ("import sys\nif __name__ == '__main__' and sys.argv[1] == 'migrate':\n    sys.exit('migration failed')\n"
                   + (REPO / "backend" / "team_restore.py").read_text(encoding="utf-8"))


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def documented():
    """The one command for a return."""
    text = (REPO / "docs" / "deploy.md").read_text(encoding="utf-8")
    block, = [block for block in re.findall(r"```bash\n(.*?)```", text, re.S) if "--return" in block]
    return block


def follow(site, command=None, steps=5, run=None, **values):
    """As a person does it: run the command, read what it says, run the command it prints. Returns all runs."""
    command, runs = command or documented(), []
    while command and len(runs) < steps:
        runs.append((run or site.run)("bash", "-c", command, check=False, **values))
        said = [line.strip() for line in (runs[-1].stdout + runs[-1].stderr).splitlines() if line.startswith("  MV_DATA=")]
        command = said[0] if runs[-1].returncode in (1, 3) and said else None
    return runs


def long_ago(site):
    """A later release is installed, the copy its upgrade kept is gone, and the backup made before it is there."""
    archive = site.data / "backups" / f"20261201T000000Z-{site.previous[:12]}-abcdef01.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    site.run("deploy/backup", archive, MV_BACKUP_KIND="upgrade")
    (site.data / "new only").write_text("written after the backup")
    (site.checkout / "deploy" / "later").write_text("")
    site.commit()
    return archive


class Site:
    def __init__(self, tmp):
        self.checkout, self.data, home, tools = tmp / "checkout", tmp / "team data", tmp / "home", tmp / "bin"
        self.log, self.pid = tmp / "service.log", tmp / "service.pid"
        for name in ("uv", "npm"):
            script(tools / name, "#!/bin/sh\nexit 0\n")
        script(tools / "systemctl", "#!/bin/sh\nexit 0\n")  # no unit is installed: the usual settings file counts
        script(tools / "node", "#!/bin/sh\necho 24\n")
        kept = {name: os.environ[name] for name in ("PYTHONPATH", "TMPDIR", "LD_LIBRARY_PATH") if name in os.environ}
        self.env = {**kept, "PATH": f"{tools}:/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8",
                    "GIT_CONFIG_GLOBAL": os.devnull, "MV_DATA": str(self.data), "MV_DEVICE": "cpu",
                    "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                    "SERVICE_LOG": str(self.log), "SERVICE_PID": str(self.pid)}
        shutil.copytree(REPO / "backend", self.checkout / "backend",
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copytree(REPO / "deploy", self.checkout / "deploy")
        script(self.checkout / "deploy" / "teamctl", TEAMCTL)
        script(self.checkout / "deploy" / "install", "#!/bin/sh\nexit 0\n")
        (self.checkout / "web" / "dist" / "assets").mkdir(parents=True)
        (self.checkout / "web" / "dist" / "index.html").write_text("frontend")
        (self.checkout / ".gitignore").write_text(".team-backend\n__pycache__\nweb/dist\n")
        (self.checkout / ".gitattributes").write_text("deploy/RELEASE export-subst\n")
        self.run("git", "init", "-q", ".")
        self.previous = self.commit()
        script(self.checkout / ".team-backend" / "bin" / "python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')

        self.data.mkdir()
        self.run(".team-backend/bin/python", "-m", "backend.team_server", "init", "--data", self.data, "--admin", "admin",
                 input=PASSWORD + "\n")
        (self.data / "projects").mkdir(exist_ok=True)
        self.run("deploy/self-signed-cert", "--name", "localhost")
        (self.data / "secrets").mkdir()
        (self.data / "secrets" / "note").write_text("kept in secrets")
        (self.data / "mail password").write_text("mail-relay-secret")
        for path in (self.data / "secrets" / "note", self.data / "mail password"):
            path.chmod(0o600)
        service = home / ".config" / "modu-team" / "env"
        service.parent.mkdir(parents=True)
        service.write_text(f"MV_DATA={self.data}\nMODU_SMTP_PASSWORD_FILE={self.data}/mail password\n")
        self.certificate = (self.data / "tls" / "server.crt").read_bytes()
        self.key = (self.data / "tls" / "server.key").read_bytes()

    def run(self, *args, check=True, input="", **extra):
        done = subprocess.run([str(arg) for arg in args], cwd=self.checkout, env={**self.env, **extra},
                              capture_output=True, text=True, timeout=240, input=input)
        assert not check or done.returncode == 0, (args, done.stdout[-3000:], done.stderr[-3000:])
        return done

    def commit(self):
        self.run("git", "add", "-A")
        self.run("git", "-c", "user.name=test", "-c", "user.email=test@invalid", "commit", "-q", "-m", "release")
        return self.head()

    def head(self):
        return self.run("git", "rev-parse", "HEAD").stdout.strip()

    def release(self, name, text):
        """A next release whose given file is different; the previous one stays installed."""
        script(self.checkout / name, text)
        release = self.commit()
        self.run("git", "checkout", "-q", "--detach", self.previous)
        return release

    @property
    def address(self):
        # Every service start can publish a different port.
        log = Path(f"{self.log}.server").read_text(errors="replace")
        found = re.search(r"Uvicorn running on https://[^ ]+:(\d+)", log)
        if not found:
            raise OSError("waiting for the listener")
        return f"https://localhost:{found[1]}"

    def health(self):
        """The status of /health over the certificate the installation had from the start; None when nothing serves."""
        context = ssl.create_default_context(cadata=self.certificate.decode())
        for _ in range(120):
            try:
                with urllib.request.urlopen(self.address + "/health", context=context, timeout=5) as reply:
                    return reply.status
            except (urllib.error.URLError, OSError):
                try:
                    os.kill(int(self.pid.read_text()), 0)
                except (OSError, ValueError):
                    return None
                time.sleep(.5)
        return None

    def calls(self):
        return self.log.read_text().split()


@pytest.fixture
def site(tmp_path):
    made = Site(tmp_path)
    try:
        yield made
    finally:
        made.run("deploy/teamctl", "stop", check=False)


def upgrade(site, release, **options):
    # The document has the administrator run the new release's tool from outside the checkout.
    return site.run(REPO / "deploy" / "upgrade", site.checkout, site.checkout / "deploy" / "teamctl", release, **options)


def test_the_command_of_the_document_starts_the_previous_release_with_its_own_data(site):
    release = site.release("deploy/install", "#!/bin/sh\nexit 0 # new\n")
    site.run("deploy/teamctl", "start")
    assert site.health() == 200
    done = upgrade(site, release, check=False)
    assert done.returncode == 0, done.stderr
    assert site.health() == 200
    (site.data / "after the upgrade").write_text("only in the kept folder")
    backup = Path(re.search(r"Verified pre-upgrade backup: (.+)", done.stdout).group(1)).name
    site.run("deploy/upgrade", "--discard-previous", site.checkout)

    runs = follow(site)
    assert [run.returncode for run in runs] == [1, 3, 0], [(run.stdout, run.stderr) for run in runs]
    assert f"--from-backup {backup} " in runs[0].stderr and site.previous in runs[1].stdout
    assert f"이전 버전으로 되돌리고 서비스를 시작했습니다: {site.previous}" in runs[2].stdout

    assert site.head() == site.previous
    assert site.health() == 200, (runs[2].stdout, site.log.with_name("service.log.server").read_text()[-2000:])
    kept, = site.data.parent.glob("team data.after-upgrade-*")
    assert (kept / "after the upgrade").exists() and not (site.data / "after the upgrade").exists()
    key = site.data / "tls" / "server.key"
    assert key.read_bytes() == site.key and key.stat().st_mode & 0o777 == 0o600
    assert (site.data / "mail password").read_text() == "mail-relay-secret"
    assert (site.data / "secrets" / "note").read_text() == "kept in secrets"
    # What came along needs no new entry; what no backup holds is said before and after.
    for run in runs[1:]:
        assert "실시간 검사를 다시 시작하십시오" in run.stdout and "tls/server.key" not in run.stdout
    assert not (site.data / ".before-upgrade").exists() and not (site.checkout / ".team-previous").exists()
