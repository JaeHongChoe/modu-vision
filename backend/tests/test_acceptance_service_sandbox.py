"""Acceptance review: the sandboxed team unit can still write its data folder, and only that.

``ProtectSystem=strict`` makes the whole file system read-only for the service. Without a writable data folder the
server cannot save anything. The installer renders the unit with the real data folder and the allowed inspection
roots as the only writable paths. The second test starts a real transient unit with the rendered sandbox settings, and
nothing added to them, and checks that the data folder takes a write while a path outside it and the home folder do not.
``strict`` alone does neither for a user service: systemd 249 ignores it without ``PrivateUsers=yes``, and every version
leaves ``/home`` to ``ProtectHome=``.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SANDBOX = ("NoNewPrivileges", "UMask", "PrivateUsers", "ProtectHome", "ProtectSystem", "ReadWritePaths", "PrivateTmp", "ProtectKernelTunables",
           "ProtectControlGroups", "RestrictSUIDSGID", "LockPersonality", "RestrictRealtime")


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


def install(tmp_path, *, systemd_run=None, data=None, roots="/srv/line-in:/srv/line-out", kept_env=None):
    """Run deploy/install-service --no-start for a copied checkout; return (reply, unit file, data folder)."""
    root, home, data = tmp_path / "checkout", tmp_path / "home", data or tmp_path / "data"
    shutil.copytree(REPO / "deploy", root / "deploy")
    python = root / ".team-backend" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    python.chmod(0o755)
    if data.is_relative_to(tmp_path):
        from backend.tests.prepared_installation import prepare
        prepare(data)
        (data / "tls").mkdir(parents=True)
        for name in ("server.crt", "server.key"):
            (data / "tls" / name).write_text("test", encoding="utf-8")
    env = dict(os.environ, HOME=str(home), MV_DATA=str(data), MODU_INSPECTION_ROOTS=roots)
    env.pop("XDG_CONFIG_HOME", None)
    if systemd_run is not None:
        (tmp_path / "bin").mkdir()
        (tmp_path / "bin/systemd-run").write_text(f"#!/bin/sh\n{systemd_run}\n", encoding="utf-8")
        (tmp_path / "bin/systemd-run").chmod(0o755)
        env["PATH"] = f"{tmp_path / 'bin'}:{env['PATH']}"
    if kept_env is not None:
        (home / ".config/modu-team").mkdir(parents=True)
        (home / ".config/modu-team/env").write_text(f"MV_DATA={data}\n{kept_env}\n", encoding="utf-8")
    done = subprocess.run([str(root / "deploy" / "install-service"), "--no-start"], env=env, capture_output=True,
                          text=True, timeout=60)
    return done, home / ".config" / "systemd" / "user" / "modu-team.service", data


@pytest.fixture
def installed(tmp_path):
    done, unit, data = install(tmp_path)
    assert done.returncode == 0, done.stderr
    return settings(unit.read_text(encoding="utf-8")), data


def test_registration_names_each_missing_folder_and_when_to_restart(tmp_path):
    roots = [tmp_path / name for name in ("기존 폴더", "입력 폴더", "출력 폴더")]
    roots[0].mkdir()
    done, _, _ = install(tmp_path, systemd_run="echo data; echo asked", roots=os.pathsep.join(map(str, roots)))
    assert done.returncode == 0 and str(roots[0]) not in done.stderr
    for path in roots[1:]:
        assert any(str(path) in line and "서비스를 다시 시작" in line for line in done.stderr.splitlines())
        assert not path.exists()


def test_the_installer_makes_the_data_folder_and_inspection_roots_the_only_writable_paths(installed):
    found, data = installed
    assert found["ProtectSystem"] == "strict"
    assert found["ProtectHome"] == "read-only" and found["PrivateUsers"] == "yes"
    assert found["ReadWritePaths"].split() == [f"-{data}", "-/srv/line-in", "-/srv/line-out"]


def test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else(installed, tmp_path):
    if not shutil.which("systemd-run") or subprocess.run(["systemctl", "--user", "is-system-running"],
                                                         capture_output=True).returncode not in (0, 1):
        pytest.skip("no systemd user manager on this machine")
    found, data = installed
    outside = tmp_path / "outside"
    outside.mkdir()
    props = [f"--property={key}={found[key]}" for key in SANDBOX if key in found]
    # What the unit sees goes into a failure message: the mounts of these four places and nothing else of the machine.
    script = (f"touch {data}/probe && echo data-ok; touch {outside}/probe && echo outside-ok; "
              'test -w "$1" && echo home-writable; '
              f"for place in / /home {data} {outside}; do findmnt -n -o TARGET,VFS-OPTIONS -T $place; done; true")
    done = subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--pipe", *props, "/bin/sh", "-c", script, "_",
                           str(Path.home())], capture_output=True, text=True, timeout=60)
    if "Failed to connect" in done.stderr or "Failed to start" in done.stderr:
        pytest.skip(f"the user manager refused a transient unit: {done.stderr.strip()[:200]}")
    version = subprocess.run(["systemctl", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    seen = (version, done.returncode, done.stdout, done.stderr)
    assert "data-ok" in done.stdout, seen
    assert "outside-ok" not in done.stdout, seen
    assert "home-writable" not in done.stdout, seen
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

# --- What the installer says about this machine -------------------------------------------------------------------------

def test_the_installer_confirms_a_restriction_that_holds(tmp_path):
    done, unit, data = install(tmp_path, systemd_run='printf "%s\\n" "$@" > "$0.log"; echo data; echo asked')
    assert "Environment=MODU_SERVICE_WRITE_RESTRICTION=applied" in unit.read_text()
    assert done.returncode == 0 and "쓰기 제한 확인" in done.stdout and "쓰기 제한" not in done.stderr
    asked = (tmp_path / "bin/systemd-run.log").read_text(encoding="utf-8")
    for line in ("PrivateUsers=yes", "ProtectHome=read-only", "ProtectSystem=strict", f"ReadWritePaths=-{data} "):
        assert f"--property={line}" in asked


def test_the_installer_says_plainly_that_the_restriction_does_not_hold(tmp_path):
    done, unit, _ = install(tmp_path, systemd_run="echo data; echo outside; echo asked")
    assert "Environment=MODU_SERVICE_WRITE_RESTRICTION=unrestricted" in unit.read_text()
    assert done.returncode == 0 and "쓰기 제한 확인" not in done.stdout
    assert "경고" in done.stderr and "데이터 폴더 밖에도 쓸 수 있습니다" in done.stderr
    assert "ProtectSystem=strict" in unit.read_text(encoding="utf-8")


@pytest.mark.parametrize("answer", ["exit 226", "exit 217", "exit 218", "echo asked"])
def test_a_machine_that_cannot_start_a_restricted_service_gets_one_that_starts(tmp_path, answer):
    done, unit, _ = install(tmp_path, systemd_run=answer)
    assert "Environment=MODU_SERVICE_WRITE_RESTRICTION=disabled" in unit.read_text()
    assert done.returncode == 0 and "경고" in done.stderr and "제한 없이 등록했습니다" in done.stderr
    found = settings(unit.read_text(encoding="utf-8"))
    assert not [key for key in found if re.match("Private|Protect|ReadWritePaths", key)]
    assert found["ExecStart"] and found["NoNewPrivileges"] == "yes"


def test_a_restriction_nobody_could_check_is_not_called_confirmed(tmp_path):
    done, unit, _ = install(tmp_path, systemd_run="exit 1")
    assert "Environment=MODU_SERVICE_WRITE_RESTRICTION=unknown" in unit.read_text()
    assert done.returncode == 0 and "확인하지 못했습니다" in done.stderr and "쓰기 제한 확인" not in done.stdout
    assert "ProtectSystem=strict" in unit.read_text(encoding="utf-8")


# --- Folders the service would not see ------------------------------------------------------------------------------------

@pytest.mark.parametrize("folder", ["/tmp", "/var/tmp"])
def test_a_temporary_folder_is_refused_before_anything_is_written(tmp_path, folder):
    done, unit, _ = install(tmp_path, data=Path(folder) / "modu-team-never-created")
    assert done.returncode == 2 and "임시 폴더" in done.stderr and not unit.exists()


def test_an_inspection_folder_below_a_temporary_folder_is_refused(tmp_path):
    done, unit, _ = install(tmp_path, roots="/srv/line-in:/tmp/line-out")
    assert done.returncode == 2 and "/tmp/line-out" in done.stderr and not unit.exists()


def test_the_weight_folder_outside_the_data_folder_stays_writable(tmp_path):
    done, unit, data = install(tmp_path, systemd_run="exit 1", kept_env="PRETRAINED_WEIGHTS_CACHE_DIR=/srv/weights")
    assert done.returncode == 0, done.stderr
    writable = settings(unit.read_text(encoding="utf-8"))["ReadWritePaths"].split()
    assert writable == [f"-{data}", "-/srv/line-in", "-/srv/line-out", "-/srv/weights"]
