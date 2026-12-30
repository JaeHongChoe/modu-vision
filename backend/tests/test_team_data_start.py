"""R751. A missing data disk must not look like a new installation."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


# Exercise the real CLI, lock and app construction without a web build or listening on a port.
SERVER = """
from functools import partial
import uvicorn
from backend import team_server
team_server.StaticFiles = partial(team_server.StaticFiles, check_dir=False)
def listen(app, **kw):
    print("started", len(app.state.accounts.users()), "accounts")
uvicorn.run = listen
team_server.main()
"""


def run(root, command, *args, incoming=""):
    env = {**os.environ, "MODU_SERVICE_ENV": os.devnull, "HOME": str(root.parent)}
    if command in ("serve", "init", "reset-admin-password"):
        argv = ["-c", SERVER, command, "--data", root, *args]
    else:
        argv = ["-m", "backend.team_restore", command, root, *args]
    return subprocess.run([sys.executable, *argv], input=incoming, text=True, capture_output=True, timeout=120,
                          cwd=Path(__file__).resolve().parents[2], env=env)


@pytest.mark.parametrize("missing", [True, False], ids=["missing", "empty"])
@pytest.mark.parametrize("command", ["serve", "reset-admin-password", "backup", "check", "migrate"])
def test_no_command_writes_to_a_missing_or_empty_disk(tmp_path, missing, command):
    root = tmp_path / "검사 자료"
    if not missing:
        root.mkdir()
    archive = tmp_path / "save.tar.gz"
    args = {"serve": ["--behind-proxy"], "reset-admin-password": ["--admin", "admin"], "backup": [archive]}
    result = run(root, command, *args.get(command, []))
    assert result.returncode != 0, (result.stdout, list(root.glob("*")))
    if command == "serve":
        assert result.returncode == 78
        assert "서비스 설정" in result.stderr and "deploy/install" in result.stderr
    assert str(root) in result.stderr and "마운트" in result.stderr and "디스크" in result.stderr, result.stderr
    assert ("옮" in result.stderr and "연결" in result.stderr if missing else "설치" in result.stderr)
    assert "Traceback" not in result.stderr and "Errno" not in result.stderr
    assert root.exists() is not missing and not list(root.glob("*")) and not archive.exists()


def test_interrupted_first_setup_cannot_serve_until_init_finishes(tmp_path):
    root = tmp_path / "data"
    assert run(root, "init").returncode != 0
    stopped = run(root, "serve", "--behind-proxy")
    assert stopped.returncode != 0 and "설치" in stopped.stderr and not (root / "projects").exists()
    assert run(root, "init", incoming="a first installation phrase\n").returncode == 0
    started = run(root, "serve", "--behind-proxy")
    assert started.returncode == 0 and "started 1 accounts" in started.stdout, started.stderr


def test_restore_uses_a_new_destination_and_refuses_an_unmounted_empty_folder(tmp_path):
    root = tmp_path / "data"
    archive = tmp_path / "save.tar.gz"
    assert run(root, "init", incoming="a first installation phrase\n").returncode == 0
    assert run(root, "serve", "--behind-proxy").returncode == 0
    saved = run(root, "backup", archive)
    assert saved.returncode == 0, saved.stderr
    empty = tmp_path / "empty"
    empty.mkdir()
    result = run(empty, "restore", archive)
    assert result.returncode and str(empty) in result.stderr and "마운트" in result.stderr and "설치" in result.stderr
    assert not list(empty.iterdir())
    restored = tmp_path / "restored"
    result = run(restored, "restore", archive)
    assert result.returncode == 0, result.stderr
    assert "started 1 accounts" in run(restored, "serve", "--behind-proxy").stdout


@pytest.fixture
def launch(tmp_path):
    repo = Path(__file__).resolve().parents[2]
    install = tmp_path / "install"
    for script in ("run", "offline/start", "site-zone"):
        target = install / "deploy" / script
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / "deploy" / script, target)
    (install / ".offline-device").write_text("cpu\n")
    (install / ".offline-weights").mkdir()
    python = install / ".team-backend/bin/python"
    python.parent.mkdir(parents=True)
    # Exercise the real init and application. A probe leaves a trace if it runs.
    python.write_text("""#!/bin/bash
if [[ $1 != -m ]]; then
    exec "$INTERPRETER" "$@"
elif [[ $2 == backend.inspection_device ]]; then
    mkdir -p "$MV_DATA/state" && echo cpu
else
    shift 2
    exec "$INTERPRETER" -c "$SERVER" "$@"
fi
""")
    python.chmod(0o755)
    parent = tmp_path / "volume"
    parent.mkdir()
    data = parent / "data folder"

    def start(script, *args, incoming=""):
        return subprocess.run(["bash", "deploy/" + script, *args], cwd=install, input=incoming, text=True,
                              env={**os.environ, "HOME": str(tmp_path), "MV_DATA": str(data), "PYTHONPATH": str(repo),
                                   "INTERPRETER": sys.executable, "SERVER": SERVER, "MV_TIMEZONE": "Asia/Seoul",
                                   "MODU_SERVICE_ENV": os.devnull}, capture_output=True, timeout=120)
    return data, start


@pytest.mark.parametrize("script", ["run", "offline/start"])
@pytest.mark.parametrize("state", ["missing", "empty", "no_account_file"])
def test_launcher_refuses_before_writing_and_an_old_unit_can_retry(launch, script, state):
    root, start = launch
    if state != "missing":
        root.mkdir()
    if state == "no_account_file":
        (root / "accounts").mkdir()
        (root / "keep").write_bytes(b"existing")

    def tree():
        return {p: p.read_bytes() if p.is_file() else None for p in root.parent.rglob("*")}

    before = tree()
    for _ in range(2):
        result = start(script, "--behind-proxy")
        assert tree() == before
        assert result.returncode == 78 and not result.stdout
        assert len(result.stderr.splitlines()) == 1
        assert all(word in result.stderr for word in
                   (str(root), "디스크", "마운트", "서비스 설정", "deploy/install", "deploy/offline/start --init-only"))


def test_offline_init_only_prepares_a_folder_both_launchers_can_start(launch):
    root, start = launch
    made = start("offline/start", "--init-only", incoming="a first installation phrase\n")
    assert made.returncode == 0 and (root / "accounts/accounts.sqlite").is_file(), made.stderr
    for script in ("run", "offline/start"):
        result = start(script, "--behind-proxy")
        assert result.returncode == 0 and "started 1 accounts" in result.stdout, result.stderr
    assert (root / "state").is_dir() and (root / "weights").is_dir()


def test_installed_unit_prevents_restarting_on_configuration_error():
    unit = (Path(__file__).resolve().parents[2] / "deploy/modu-team.service").read_text().splitlines()
    assert "Restart=on-failure" in unit and "RestartPreventExitStatus=78" in unit
