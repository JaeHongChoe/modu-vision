"""Folder permissions granted on the screen: an upgrade in place keeps them, and nothing that brings the data or the
registry from elsewhere does. The upgrade output and the administrator's screen say how many of each there are."""
import os
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

from backend import folder_grants, team_restore
from backend.tests.folder_admin import grant
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401  (fixture)
    REG, allow, client_for, isolated, register,
)

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def granted(tmp_path):
    """A data folder with two permissions, one registration, and a third permission that waits already."""
    data, shares = tmp_path / "data", [tmp_path / name for name in ("one", "two", "three")]
    (data / "projects").mkdir(parents=True)
    team_restore.write_json(data / team_restore.BINDING, dict(root=str(data)))
    for share in shares:
        (share / "in").mkdir(parents=True)
        (share / "out").mkdir()
    with client_for(data) as api:
        for share in shares:
            allow(api, share)
        register(api, shares[0])
        assert api.get(REG).json()["grantsReview"] is None
    with closing(sqlite3.connect(data / folder_grants.REGISTRY)) as db, db:
        db.execute("update roots set pending=1 where path=?", (str(shares[2]),))
    return data, shares


def migrate(data):
    return subprocess.run([sys.executable, "-m", "backend.team_restore", "migrate", str(data)], cwd=REPO, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def seen(data):
    with client_for(data) as api:
        state = api.get(REG).json()
    review = state["grantsReview"]
    return len(state["roots"]), review and (review["result"], review["kept"], review["waiting"])


def audited(data):
    with closing(sqlite3.connect(data / folder_grants.REGISTRY)) as db:
        return db.execute("select count(*) from audit where event='suspend_root'").fetchone()[0]


def test_an_upgrade_in_place_keeps_the_permissions_and_says_so(granted):
    data, _ = granted
    out = migrate(data)
    assert "허용 경로 · 유지 2개 · 승인 대기 1개" in out and "이전부터 승인을 기다리는" in out
    assert "재확인 필요" not in out
    assert seen(data) == (2, ("kept", 2, 1)) and audited(data) == 0
    assert seen(data) == (2, ("kept", 2, 1))  # and a restart after it


@pytest.mark.parametrize("first", ["migrate", "start"])
@pytest.mark.parametrize("way", ["copy elsewhere", "copy put back", "copy after deletion", "moved", "restored",
                                 "registry elsewhere", "registry put back", "earlier version"])
def test_data_from_elsewhere_waits_for_approval(granted, tmp_path, way, first):
    data, shares = granted
    target, result = data, "copied"
    if way == "copy elsewhere":
        target, result = Path(shutil.copytree(data, tmp_path / "copy")), "moved"
    elif way == "copy put back":
        copy = shutil.copytree(data, tmp_path / "copy")
        data.rename(tmp_path / "old")
        Path(copy).rename(data)
    elif way == "copy after deletion":
        # A new folder can get the inode number of the one that was deleted right before.
        shutil.copytree(data, tmp_path / "copy")
        shutil.rmtree(data)
        shutil.copytree(tmp_path / "copy", data)
    elif way == "moved":
        target, result = data.rename(tmp_path / "moved"), "moved"
    elif way == "restored":
        team_restore.backup(data, tmp_path / "backup.tar.gz")
        target, result = tmp_path / "restored", "moved"
        team_restore.restore(target, tmp_path / "backup.tar.gz")
    elif way == "registry elsewhere":
        target = tmp_path / "other"
        (target / "projects").mkdir(parents=True)
        shutil.copytree(data / "accounts", target / "accounts")
        shutil.copy2(data / folder_grants.REGISTRY, target)
    elif way == "registry put back":
        # Kept aside while the original still exists: it is another file.
        copy = shutil.copy2(data / folder_grants.REGISTRY, tmp_path / "copy.sqlite")
        os.replace(copy, data / folder_grants.REGISTRY)
    else:
        result = "unrecorded"
        with closing(sqlite3.connect(data / folder_grants.REGISTRY)) as db, db:
            db.execute("drop table data_folder")
    if first == "migrate":
        out = migrate(target)
        kept = "kept" if way == "restored" else result  # the restore put them back to waiting, and bound them
        assert "허용 경로 · 유지 0개 · 승인 대기 3개" in out and team_restore.GRANTS_WAITING[kept] in out
        result = kept
    elif way in ("copy elsewhere", "moved"):
        team_restore.migrate(target, team_restore.old_root(target), restore=True)  # the team server does so at its start
    assert seen(target) == (0, (result, 0, 3))
    assert way == "restored" or audited(target) == 2
    with client_for(target) as api:  # approved here, it stays approved here
        item = next(row for row in api.get(REG).json()["allowedFolders"] if row["path"] == str(shares[0]))
        assert grant(api, shares[0], pendingId=item["id"]).status_code == 201
    assert "유지 1개 · 승인 대기 2개" in migrate(target)
    assert seen(target) == (1, ("kept", 1, 2))


def test_a_registry_without_permissions_reports_nothing(tmp_path):
    data = tmp_path / "data"
    (data / "projects").mkdir(parents=True)
    with client_for(data) as api:
        api.get(REG).raise_for_status()
    assert "허용 경로" not in migrate(data)
    assert seen(data) == (0, None)


@pytest.mark.skipif(sys.platform != "linux", reason="the installation tools run on Linux")
def test_the_upgrade_tool_keeps_them_and_prints_the_numbers(granted, tmp_path):
    """The real deploy/upgrade, with stand-ins for the service, the toolchain and the installation of packages."""
    data, _ = granted
    checkout, tools = tmp_path / "checkout", tmp_path / "tools"
    shutil.copytree(REPO / "backend", checkout / "backend", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    (checkout / "deploy").mkdir()
    tools.mkdir()
    for script_name in ("upgrade", "prepared.py", "require-data"):
        shutil.copy2(REPO / "deploy" / script_name, checkout / "deploy")
    shutil.copy2(REPO / "deploy" / "RELEASE", checkout / "deploy")
    (checkout / ".gitattributes").write_text("deploy/RELEASE export-subst\n")

    def script(path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)

    script(checkout / "deploy" / "install", "true")
    script(checkout / ".team-backend" / "bin" / "python", f'exec "{sys.executable}" "$@"')
    script(tools / "teamctl", f'echo "$1" >> "{tmp_path}/service"')
    script(tools / "node", "echo 24")
    script(tools / "uv", "true")
    script(tools / "npm", "true")
    (checkout / ".gitignore").write_text(".team-backend/\n__pycache__/\n")

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", *args], cwd=checkout, check=True,
                              capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "installed")
    git("commit", "-qm", "next", "--allow-empty")
    target = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", "HEAD~1")
    env = {key: value for key, value in os.environ.items() if not key.startswith("MODU_INSPECTION")}
    env.update(MV_DATA=str(data), MV_UPGRADE_START_WAIT="0", PATH=f"{tools}:{os.environ['PATH']}")
    env.pop("MV_INSTALL_ENV", None)
    done = subprocess.run([str(checkout / "deploy" / "upgrade"), str(checkout), str(tools / "teamctl"), target],
                          env=env, capture_output=True, text=True, encoding="utf-8", timeout=240)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    assert (checkout / ".team-backend/.installed-data").read_text() == f"{data}\n"
    assert "허용 경로 · 유지 2개 · 승인 대기 1개" in done.stdout
    assert (tmp_path / "service").read_text().split() == ["stop", "start"]
    assert seen(data) == (2, ("kept", 2, 1))
