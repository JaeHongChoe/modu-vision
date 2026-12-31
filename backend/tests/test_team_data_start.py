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


def tree(parent):
    return {p: p.read_bytes() if p.is_file() else None for p in parent.rglob("*")}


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
    before = tree(tmp_path)
    for _ in range(2):
        result = run(root, command, *args.get(command, []))
        assert result.returncode == 78, result.stderr
        assert tree(tmp_path) == before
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
    assert result.returncode and str(empty) in result.stderr and "마운트" in result.stderr and "아직 없는" in result.stderr and "설치" not in result.stderr
    assert not list(empty.iterdir())
    restored = tmp_path / "restored"
    result = run(restored, "restore", archive)
    assert result.returncode == 0, result.stderr
    assert "started 1 accounts" in run(restored, "serve", "--behind-proxy").stdout


@pytest.fixture
def launch(tmp_path):
    repo = Path(__file__).resolve().parents[2]
    install = tmp_path / "install"
    shutil.copytree(repo / "deploy", install / "deploy")
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("systemctl", "uv", "npm", "curl"):
        (tools / name).write_text("#!/bin/sh\nexit 91\n")
        (tools / name).chmod(0o755)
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
        cmd = ([sys.executable, "-m", "backend." + script] if script.startswith(("team_", "inspection_"))
               else ["bash", "deploy/" + script])
        return subprocess.run([*cmd, *args], cwd=install, input=incoming, text=True,
                              env={**os.environ, "HOME": str(tmp_path), "MV_DATA": str(data), "PYTHONPATH": str(repo),
                                   "XDG_CONFIG_HOME": str(tmp_path / "config"), "PATH": f"{tools}:/usr/bin:/bin",
                                   "INTERPRETER": sys.executable, "VISION_AI_PYTHON": sys.executable,
                                   "SERVER": SERVER, "MV_TIMEZONE": "Asia/Seoul",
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

    before = tree(root.parent)
    for _ in range(2):
        result = start(script, "--behind-proxy")
        assert tree(root.parent) == before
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


def test_installed_unit_retries_when_the_disk_is_late():
    unit = (Path(__file__).resolve().parents[2] / "deploy/modu-team.service").read_text().splitlines()
    assert "Restart=on-failure" in unit and "RestartPreventExitStatus=78" not in unit and "RestartSec=5" in unit


@pytest.mark.parametrize("entry", [
    ("backup", "copy.tar.gz"), ("backup", "--stop-service", "copy.tar.gz"), ("backup-scheduled",),
    ("resume-after-backup",), ("upgrade", ".", "deploy/teamctl", "1234567"),
    ("upgrade", "--return", ".", "deploy/teamctl"),
    ("install-service", "--self-signed", "--no-start"), ("self-signed-cert",), ("install-optional", "weights"),
    ("register-pretrained",), ("install-runtime", "cpu"), ("inspection_device", "probe", "--data", "{data}"),
    ("install",), ("offline/start", "--init-only"), ("restore", "save.tar.gz"),
    ("team_server", "init", "--data", "{data}"), ("team_restore", "restore", "{data}", "save.tar.gz"),
], ids=lambda entry: " ".join(entry[:2]))
@pytest.mark.parametrize("state", ["missing", "empty"])
def test_maintenance_never_replaces_a_registered_disk(launch, tmp_path, entry, state):
    data, start = launch
    if state == "empty":
        data.mkdir()
    unit = tmp_path / "config/systemd/user/modu-team.service"
    unit.parent.mkdir(parents=True)
    unit.write_text(f'[Service]\nReadWritePaths="{data}" "/another folder"\n')
    (tmp_path / "install/.team-service-stopped.log").write_text(f"{data}\n")
    before = tree(data.parent)
    for _ in range(2):
        result = start(*(arg.format(data=data) for arg in entry))
        assert tree(data.parent) == before
        assert result.returncode == 78 and str(data) in result.stderr, result.stderr
        assert len(result.stderr.splitlines()) == 1 and "디스크" in result.stderr
        if entry[0] == "restore":
            assert "직접 로그인" in result.stderr and "deploy/teamctl stop" not in result.stderr
        if entry[0] in {"install", "offline/start", "team_server", "team_restore", "restore",
                        "self-signed-cert", "install-optional"}:
            assert "등록" in result.stderr and "--new-installation" in result.stderr
        assert not (tmp_path / "install/.team-backend/.installed-data").exists()


@pytest.mark.parametrize("source", ["settings", "receipt"])
def test_either_record_protects_the_path_even_without_a_unit(launch, tmp_path, source):
    data, start = launch
    receipt = tmp_path / "install/.team-backend/.installed-data"
    if source == "settings":
        env = tmp_path / "config/modu-team/env"
        env.parent.mkdir(parents=True)
        env.write_text(f"MV_DATA={data}\n")
    else:
        receipt.write_text(f"{data}\n")
    for _ in range(2):
        refused = start("offline/start", "--init-only")
        assert refused.returncode == 78 and not data.exists() and "--new-installation" in refused.stderr
    done = start("offline/start", "--init-only", "--new-installation", incoming="a first installation phrase\n")
    assert done.returncode == 0 and receipt.read_text() == f"{data}\n", done.stderr


def test_start_remembers_a_prepared_folder_after_update_or_move(launch, tmp_path):
    data, start = launch
    receipt = tmp_path / "install/.team-backend/.installed-data"
    done = start("offline/start", "--init-only", incoming="a first installation phrase\n")
    assert done.returncode == 0 and receipt.read_text() == f"{data}\n", done.stderr
    receipt.unlink()
    assert start("run", "--behind-proxy").returncode == 0
    assert receipt.read_text() == f"{data}\n"
    receipt.write_text(f"{tmp_path / 'former path'}\n")
    assert start("offline/start", "--behind-proxy").returncode == 0
    assert receipt.read_text() == f"{data}\n"


def test_no_receipt_until_the_first_account_and_no_state_from_a_probe(launch, tmp_path):
    from backend import inspection_device
    from deploy.prepared import DataFolderError

    data, start = launch
    assert start("offline/start", "--init-only").returncode != 0
    assert not (tmp_path / "install/.team-backend/.installed-data").exists()
    before = tree(data.parent)
    with pytest.raises(DataFolderError):
        inspection_device.write(data, {"device": "cpu"})
    assert tree(data.parent) == before


def test_restore_to_an_empty_mounted_volume_on_another_machine(tmp_path, monkeypatch):
    import tarfile
    from backend import team_restore
    from backend.tests.prepared_installation import prepare

    source = tmp_path / "source"
    prepare(source)
    (source / "projects").mkdir()
    archive, target = tmp_path / "save.tar.gz", tmp_path / "new"
    monkeypatch.setenv("MODU_SERVICE_ENV", os.devnull)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "isolated"))
    receipt = Path(".team-backend/.installed-data")
    receipt.parent.mkdir()
    receipt.write_text(f"{source}\n")
    team_restore.backup(source, archive)
    with tarfile.open(archive) as tar:
        assert all(".installed-data" not in name for name in tar.getnames())
    receipt.unlink()
    target.mkdir()
    inode = target.stat().st_ino
    monkeypatch.setattr(team_restore, "is_mount", lambda path: path == target)
    monkeypatch.setattr(sys, "argv", ["restore", "restore", str(target), str(archive)])
    old_mask = os.umask(0o077)
    try:
        team_restore.main()
    finally:
        os.umask(old_mask)
    assert target.stat().st_ino == inode and (target / "accounts/accounts.sqlite").is_file()


def test_first_certificate_and_optional_files_can_precede_the_first_account(launch):
    data, start = launch
    issued = start("self-signed-cert", "--name", "localhost")
    assert issued.returncode == 0 and {item.name for item in data.iterdir()} == {"tls"}, issued.stderr
    saved = (data / "tls/server.crt").read_bytes()
    assert start("install-optional", "weights").returncode == 0
    assert not (data / "accounts").exists()
    made = start("offline/start", "--init-only", incoming="a first installation phrase\n")
    assert made.returncode == 0 and (data / "tls/server.crt").read_bytes() == saved, made.stderr


@pytest.mark.parametrize("registered", [False, True, "stopped"])
def test_restore_command_can_create_a_missing_destination(launch, tmp_path, registered, monkeypatch):
    from backend import team_restore
    from backend.tests.prepared_installation import prepare

    data, start = launch
    source, archive = tmp_path / "source", tmp_path / "save.tar.gz"
    prepare(source)
    (source / "projects").mkdir()
    monkeypatch.setenv("MODU_SERVICE_ENV", os.devnull)
    team_restore.backup(source, archive)
    receipt = tmp_path / "install/.team-backend/.installed-data"
    if registered:
        receipt.write_text(f"{data}\n")
        if registered == "stopped":
            settings = tmp_path / "config/modu-team/env"
            settings.parent.mkdir(parents=True)
            settings.write_text(f'MV_DATA="{data}"\n')
            (tmp_path / "tools/systemctl").write_text(
                '#!/bin/sh\n[ "$2" = show ] || touch "$HOME/unexpected-command"\necho inactive\n')
        before = tree(data.parent)
        for _ in range(2):
            refused = start("restore", archive)
            assert refused.returncode == 78 and tree(data.parent) == before and "--new-installation" in refused.stderr
    result = start("restore", *(["--new-installation"] if registered else []), archive)
    assert result.returncode == 0 and (data / "accounts/accounts.sqlite").is_file(), result.stderr
    assert not (tmp_path / "unexpected-command").exists()
    assert result.stdout.index("--host 127.0.0.1") < result.stdout.index("관리 → 통보 설정") < result.stdout.index("deploy/teamctl start")
    assert "라인 키" in result.stdout and "계정 권한" in result.stdout and "시작하기 전에" in result.stdout


def test_unreadable_account_journal_blocks_recovery_without_a_write(tmp_path):
    import sqlite3
    from backend.tests.prepared_installation import prepare

    root = tmp_path / "data"
    path = prepare(root)
    with sqlite3.connect(path) as db:
        assert db.execute("pragma journal_mode").fetchone() == ("delete",)
    journal = path.with_name(path.name + "-journal")
    journal.write_bytes(b"journal")
    before = tree(root)
    journal.chmod(0)
    try:
        result = run(root, "serve", "--behind-proxy")
        assert result.returncode == 78 and "복구" in result.stderr and "저널" in result.stderr
        assert "Traceback" not in result.stderr
    finally:
        journal.chmod(0o600)
    assert tree(root) == before


def test_a_restore_marker_alone_never_allows_an_upgrade_return(launch, tmp_path):
    data, start = launch
    (data / ".before-upgrade").mkdir(parents=True)
    (data / ".team-restore-incomplete").write_text("set aside in progress\n")
    (data / ".before-upgrade/return.json").write_text('{"phase": "returning"}')
    before = tree(data.parent)
    for _ in range(2):
        result = start("upgrade", "--return", ".", "deploy/teamctl")
        assert result.returncode == 78 and "복원" in result.stderr
        assert tree(data.parent) == before


@pytest.mark.parametrize("state", ["active", "activating", "deactivating"])
def test_restore_waits_for_a_stopped_service_without_writing(launch, tmp_path, state):
    data, start = launch
    settings = tmp_path / "config/modu-team/env"
    settings.parent.mkdir(parents=True)
    settings.write_text(f'MV_DATA="{data}"\n')
    (tmp_path / "tools/systemctl").write_text(f'#!/bin/sh\n[ "$2" = show ] || exit 91\necho {state}\n')
    for present in (False, True):
        if present:
            data.mkdir()
        before = tree(tmp_path)
        for _ in range(2):
            result = start("restore", "--new-installation", tmp_path / "unused.tar.gz")
            assert result.returncode == 78 and "deploy/teamctl stop" in result.stderr
            assert tree(tmp_path) == before
