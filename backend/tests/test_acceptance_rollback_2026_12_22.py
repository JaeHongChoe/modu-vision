"""Acceptance: a failed upgrade leaves the service stopped, and the rollback of docs/deploy.md brings the old one back.

The commands of the document run exactly as written, in scratch folders: a small checkout of this repository, a data
folder with its own certificate, and the real server behind it. The backup carries no private key, so the restored
folder starts without one. scripts/acceptance/upgrade_rehearsal.sh cannot see that: it keeps using the certificate of
the original folder. The package installer, uv, Node.js, npm and systemd are stand-ins; nothing outside the test folder is
touched.
"""
import os
import pty
import re
import shutil
import socket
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
    .team-backend/bin/python -m backend.team_server serve --data "$MV_DATA" --port "$SERVICE_PORT" \\
        --origin "https://localhost:$SERVICE_PORT" --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key" \\
        > "$SERVICE_LOG.server" 2>&1 < /dev/null &
    echo $! > "$SERVICE_PID"
fi
"""


# The same tool makes the backup first; only its last step fails.
MIGRATION_FAILS = ("import sys\nif __name__ == '__main__' and sys.argv[1] == 'migrate':\n    sys.exit('migration failed')\n"
                   + (REPO / "backend" / "team_restore.py").read_text(encoding="utf-8"))


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def rollback_commands():
    text = (REPO / "docs" / "deploy.md").read_text(encoding="utf-8")
    blocks = [block for block in re.findall(r"```bash\n(.*?)```", text, re.S) if "$MV_PREVIOUS" in block]
    assert len(blocks) == 1
    return blocks[0]


class Site:
    def __init__(self, tmp):
        self.checkout, self.data, home, tools = tmp / "checkout", tmp / "team data", tmp / "home", tmp / "bin"
        self.log, self.pid = tmp / "service.log", tmp / "service.pid"
        for name in ("uv", "npm"):
            script(tools / name, "#!/bin/sh\nexit 0\n")
        # What systemd prints of the unit that TEAMCTL stands in for.
        script(tools / "systemctl", '#!/bin/sh\ncase "$*" in *ExecStart*) echo "ExecStart={ path=/run ; argv[]=/run '
                                    '--port $SERVICE_PORT --cert /server.crt ; }";; esac\n')
        script(tools / "node", "#!/bin/sh\necho 24\n")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        kept = {name: os.environ[name] for name in ("PYTHONPATH", "TMPDIR", "LD_LIBRARY_PATH") if name in os.environ}
        self.env = {**kept, "PATH": f"{tools}:/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8",
                    "GIT_CONFIG_GLOBAL": os.devnull, "MV_DATA": str(self.data), "MV_DEVICE": "cpu",
                    "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                    "SERVICE_LOG": str(self.log), "SERVICE_PID": str(self.pid), "SERVICE_PORT": str(self.port)}
        shutil.copytree(REPO / "backend", self.checkout / "backend",
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copytree(REPO / "deploy", self.checkout / "deploy")
        script(self.checkout / "deploy" / "teamctl", TEAMCTL)
        script(self.checkout / "deploy" / "install", "#!/bin/sh\nexit 0\n")
        (self.checkout / "web" / "dist" / "assets").mkdir(parents=True)
        (self.checkout / "web" / "dist" / "index.html").write_text("frontend")
        (self.checkout / ".gitignore").write_text(".team-backend\n__pycache__\nweb/dist\n")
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

    def health(self):
        """The status of /health over the certificate the installation had from the start; None when nothing serves."""
        context = ssl.create_default_context(cadata=self.certificate.decode())
        for _ in range(120):
            try:
                with urllib.request.urlopen(f"https://localhost:{self.port}/health", context=context, timeout=5) as reply:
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


def typed(site, command, answer, **values):
    """Run a command of the document with a terminal and type an answer."""
    keyboard, terminal = pty.openpty()
    try:
        os.write(keyboard, (answer + "\n").encode())
        return subprocess.run(["bash", "-c", command], cwd=site.checkout, env={**site.env, **values}, stdin=terminal,
                              capture_output=True, text=True, timeout=240)
    finally:
        os.close(keyboard)
        os.close(terminal)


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


@pytest.mark.parametrize("name,text", [
    ("deploy/install", "#!/bin/sh\necho no packages >&2\nexit 7\n"),
    ("backend/team_restore.py", MIGRATION_FAILS),
], ids=["install fails", "migration fails"])
def test_an_upgrade_that_fails_after_its_backup_leaves_the_service_stopped(site, name, text):
    release = site.release(name, text)
    done = upgrade(site, release, check=False)
    assert done.returncode != 0
    assert "Verified pre-upgrade backup: " in done.stdout and "started" not in done.stdout
    assert site.calls() == ["stop"] and site.head() == release


def test_an_installer_that_does_not_read_the_password_does_not_stop_the_rollback(site):
    """The first installer of a release may end before the password for its scratch folder is even written."""
    script(Path(site.env["PATH"].split(":")[0]) / "od", '#!/bin/sh\nsleep 2\nexec /usr/bin/od "$@"\n')
    archive = site.data / "backups" / "before.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    site.run("deploy/backup", archive)
    back = typed(site, rollback_commands(), "rollback", MV_RELEASE=site.previous, MV_PREVIOUS=site.previous,
                 MV_BACKUP_NAME=archive.name)
    assert back.returncode == 0, back.stderr


@pytest.mark.parametrize("install,upgraded", [("#!/bin/sh\nexit 7\n", False), ("#!/bin/sh\nexit 0 # new\n", True)],
                         ids=["after a failed upgrade", "after an upgrade that ran"])
def test_the_rollback_of_the_document_starts_the_previous_release_with_its_own_data(site, install, upgraded):
    release = site.release("deploy/install", install)
    site.run("deploy/teamctl", "start")
    assert site.health() == 200
    done = upgrade(site, release, check=False)
    assert (done.returncode == 0) == upgraded, done.stderr
    assert (site.health() == 200) == upgraded
    (site.data / "after the upgrade").write_text("only in the kept folder")
    backup = Path(re.search(r"Verified pre-upgrade backup: (.+)", done.stdout).group(1)).name

    back = typed(site, rollback_commands(), "rollback", MV_RELEASE=release, MV_PREVIOUS=site.previous,
                 MV_BACKUP_NAME=backup)
    assert back.returncode == 0, back.stderr
    assert "서버 응답 확인" in back.stdout

    assert site.head() == site.previous
    assert site.health() == 200, (back.stdout, site.log.with_name("service.log.server").read_text()[-2000:])
    kept, = site.data.parent.glob("team data.after-upgrade-*")
    assert (kept / "after the upgrade").exists() and not (site.data / "after the upgrade").exists()
    key = site.data / "tls" / "server.key"
    assert key.read_bytes() == site.key and key.stat().st_mode & 0o777 == 0o600
    assert (site.data / "mail password").read_text() == "mail-relay-secret"
    assert (site.data / "secrets" / "note").read_text() == "kept in secrets"
    assert "재설정 필요 · 개인 키 tls/server.key" in back.stdout
