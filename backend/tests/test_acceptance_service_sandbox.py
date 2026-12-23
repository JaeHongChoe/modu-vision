"""Acceptance review: the sandboxed team unit can still write its data folder, and only that.

``ProtectSystem=strict`` makes the whole file system read-only for the service. Without a writable data folder the
server cannot save anything. The installer renders the unit with the real data folder and the allowed inspection
roots as the only writable paths. The second test starts a real transient unit with the rendered sandbox settings
(``PrivateUsers=yes`` forces a user manager to apply them, as newer systemd versions do on their own) and checks
that the data folder takes a write and a path outside it does not.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SANDBOX = ("NoNewPrivileges", "UMask", "ProtectSystem", "ReadWritePaths", "PrivateTmp", "ProtectKernelTunables",
           "ProtectKernelModules", "ProtectControlGroups", "RestrictSUIDSGID", "LockPersonality", "RestrictRealtime")


@pytest.fixture(autouse=True)
def site_zone(monkeypatch):
    """Without a terminal and on a clock in UTC the installer stops until it is told the zone of the site."""
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")


def settings(text):
    found = {}
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            found[key.strip()] = value.strip()
    return found


@pytest.fixture
def installed(tmp_path):
    """Run deploy/install-service --no-start for a copied checkout; return (rendered unit settings, data folder)."""
    root, home, data = tmp_path / "checkout", tmp_path / "home", tmp_path / "data"
    shutil.copytree(REPO / "deploy", root / "deploy")
    python = root / ".team-backend" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    python.chmod(0o755)
    (data / "tls").mkdir(parents=True)
    for name in ("server.crt", "server.key"):
        (data / "tls" / name).write_text("test", encoding="utf-8")
    env = dict(os.environ, HOME=str(home), MV_DATA=str(data), MODU_INSPECTION_ROOTS="/srv/line-in:/srv/line-out")
    env.pop("XDG_CONFIG_HOME", None)
    done = subprocess.run([str(root / "deploy" / "install-service"), "--no-start"], env=env, capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    unit = home / ".config" / "systemd" / "user" / "modu-team.service"
    return settings(unit.read_text(encoding="utf-8")), data


def test_the_installer_makes_the_data_folder_and_inspection_roots_the_only_writable_paths(installed):
    found, data = installed
    assert found["ProtectSystem"] == "strict"
    assert found["ReadWritePaths"].split() == [str(data), "-/srv/line-in", "-/srv/line-out"]


def test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else(installed, tmp_path):
    if not shutil.which("systemd-run") or subprocess.run(["systemctl", "--user", "is-system-running"],
                                                         capture_output=True).returncode not in (0, 1):
        pytest.skip("no systemd user manager on this machine")
    found, data = installed
    outside = tmp_path / "outside"
    outside.mkdir()
    props = [f"--property={key}={found[key]}" for key in SANDBOX if key in found]
    script = f"touch {data}/probe && echo data-ok; touch {outside}/probe && echo outside-ok; true"
    done = subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--pipe", "--property=PrivateUsers=yes",
                           *props, "/bin/sh", "-c", script], capture_output=True, text=True, timeout=60)
    if "Failed to connect" in done.stderr or "Failed to start" in done.stderr:
        pytest.skip(f"the user manager refused a transient unit: {done.stderr.strip()[:200]}")
    assert "data-ok" in done.stdout, (done.stdout, done.stderr)
    assert "outside-ok" not in done.stdout, (done.stdout, done.stderr)
    assert (data / "probe").exists() and not (outside / "probe").exists()


def test_the_server_loads_when_its_install_folder_is_read_only(tmp_path):
    """The service works in its checkout, which the sandbox makes read-only. A fresh one lacks the ignored folders."""
    checkout = tmp_path / "read only"
    checkout.mkdir()
    checkout.chmod(0o500)
    if os.access(checkout, os.W_OK):
        pytest.skip("this account writes everywhere")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")])),
               PYTHONDONTWRITEBYTECODE="1", HOME=str(tmp_path), CUDA_VISIBLE_DEVICES="")
    done = subprocess.run([sys.executable, "-c", "import backend.main"], cwd=checkout, env=env, capture_output=True,
                          text=True, timeout=240)
    assert done.returncode == 0, done.stderr[-2000:]
    assert not list(checkout.iterdir())
