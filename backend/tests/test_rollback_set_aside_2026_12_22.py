"""deploy/rollback: what is said and asked before data recorded after the backup is set aside, a data folder that is a
mount point, and the order code, packages, data. Synthetic data; the package installer and the service manager are
stand-ins, the server behind /health is the real one. The mount is a real one in a name space of the test's own.
"""
from contextlib import closing
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from backend import team_restore, team_rollback
from backend.team_contents import RETURN_WORK, SET_ASIDE, STATE, beside_the_data
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")
REPO = Path(__file__).resolve().parents[2]
# Opens the data folder the way deploy/install of the older release does, and says which one it was given.
INSTALL = """#!/usr/bin/env bash
set -euo pipefail
[[ ${FAIL:-} != install ]]
[[ -x .team-backend/bin/python ]] || { mkdir -p .team-backend/bin; cp "$SPARE_PYTHON" .team-backend/bin/python; }
.team-backend/bin/python -m backend.team_server init --data "$MV_DATA" --admin admin
echo '{"device": "cpu", "message": "this machine"}' > "$MV_DATA/state/inspection-device.json"
echo "$MV_DATA" >> "$SERVICE_LOG.install"
echo "install" >> "$SERVICE_LOG"
"""
# Runs a command with DATA mounted on itself. Only that command and what it starts see the mount.
MOUNTED = """
import ctypes, os, sys
from pathlib import Path
uid, gid = os.getuid(), os.getgid()
os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNS)
Path("/proc/self/setgroups").write_text("deny")
Path("/proc/self/uid_map").write_text(f"{uid} {uid} 1")
Path("/proc/self/gid_map").write_text(f"{gid} {gid} 1")
libc = ctypes.CDLL(None, use_errno=True)
assert libc.mount(None, b"/", None, 16384 | (1 << 18), None) == 0, os.strerror(ctypes.get_errno())
for folder in sys.argv[1].split(os.pathsep):
    folder = os.fsencode(folder)
    assert libc.mount(folder, folder, None, 4096, None) == 0, os.strerror(ctypes.get_errno())
os.execvp(sys.argv[2], sys.argv[2:])
"""


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "시험 설치"
    root.mkdir()
    made = rollback.Site(root)
    spare = root / "python"
    shutil.copy2(made.checkout / ".team-backend/bin/python", spare)
    made.env["SPARE_PYTHON"] = str(spare)
    rollback.script(made.checkout / "deploy/install", INSTALL)
    made.previous = made.commit()
    try:
        yield made
    finally:
        made.run("deploy/teamctl", "stop", check=False)


def project(site, monkeypatch):
    """A real project with four photos and one decision. Returns the call that adds to it."""
    from fastapi.testclient import TestClient

    from backend.api.v2 import decision_records
    from backend.main import create_app
    from backend.tests.test_api_v2 import create, imported

    for name, folder in [("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_FLOW_TEMPLATE_DIR", "flows")]:
        monkeypatch.setenv(name, str(site.data / folder))

    def add(pid, offset, per_label, decision):
        app = create_app(project_dir=str(site.data / "projects"))
        with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
            pid = pid or create(api)
            imported(api, pid, per_label=per_label, offset=offset)
        v2 = next((site.data / "projects").glob(f"*-{pid}/v2"))
        with decision_records.connection(v2) as db:
            decision_records.save(db, dict(decisionId=decision, time="2026-12-03T00:00:00Z", modelId="none"))
        return pid

    return add


def backup(site):
    archive = site.data / "backups" / "before.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    site.run("deploy/backup", archive)
    (site.data / "new only").write_text("written after the backup")
    return archive


def command(site, *options, previous=None):
    """The one command of the guide."""
    text = rollback.rollback_commands()
    assert text.count('modu-rollback" "$MV_RELEASE"') == 1
    text = text.replace('modu-rollback" "$MV_RELEASE"', " ".join(['modu-rollback"', *options, '"$MV_RELEASE"']))
    return ["bash", "-c", text], dict(MV_RELEASE=site.head(), MV_PREVIOUS=previous or site.previous,
                                      MV_BACKUP_NAME="before.tar.gz")


def typed(site, answer, *options, **extra):
    """The command as a person runs it: with a terminal."""
    line, values = command(site, *options)
    return rollback.typed(site, line[-1], answer, **{**values, **extra})


def unattended(site, *options, mounted=(), **extra):
    line, values = command(site, *options)
    if mounted:
        line = [sys.executable, "-c", MOUNTED, os.pathsep.join(map(str, mounted)), *line]
    return site.run(*line, check=False, **{**values, **extra})


def content(folder, but=()):
    return {str(path.relative_to(folder)): path.read_bytes() for path in sorted(folder.rglob("*"))
            if path.is_file() and path.relative_to(folder).parts[0] not in {"backups", *but}}


def test_the_return_counts_what_is_new_says_where_it_goes_and_waits_for_the_word(site, monkeypatch):
    add = project(site, monkeypatch)
    pid = add(None, 0, 2, "before")
    backup(site)
    add(pid, 100, 3, "after")
    catalogue, = site.data.glob("projects/*/v2/catalog.sqlite")
    with closing(sqlite3.connect(catalogue)) as db, db:
        db.executemany("insert into jobs values(?,0,0,?)", [
            ("new", json.dumps(dict(kind="training", last_state="done"))),
            ("failed", json.dumps(dict(kind="training", last_state="failed"))),
            ("deleted", json.dumps(dict(kind="training", last_state="done", deletedAt="2026-12-04T00:00:00Z")))])
    before = content(site.data)

    refused = typed(site, "yes")
    assert refused.returncode == 1 and "확인을 입력하지 않아 되돌리지 않았습니다" in refused.stderr
    assert "백업한 뒤에 새로 만든 자료 · 사진 6장 · 모델 1개 · 판정 1건" in refused.stdout
    announced = re.search(r"다음 폴더에 보존합니다 · (.+)", refused.stdout)[1]
    assert announced.startswith(f"{site.data}.after-upgrade-")
    assert "바뀌지 않았습니다" in refused.stderr
    assert not site.log.exists() and content(site.data) == before
    assert [path.name for path in site.data.parent.glob("team data*")] == ["team data"]

    done = typed(site, "rollback")
    assert done.returncode == 0, done.stderr
    kept, = site.data.parent.glob("team data.after-upgrade-*")
    assert f"보존합니다 · {kept}" in done.stdout
    assert content(kept) == before  # nothing of it was opened by the older release or changed by the return
    v2, = site.data.glob("projects/*/v2")
    with closing(sqlite3.connect(v2 / "line-decisions.sqlite")) as db:
        assert db.execute("select id from decisions").fetchall() == [("before",)]


def test_a_run_without_a_terminal_needs_the_option(site):
    backup(site)
    before = content(site.data)
    refused = unattended(site)
    assert refused.returncode == 1 and "--accept-set-aside" in refused.stderr
    assert not site.log.exists() and content(site.data) == before
    assert [path.name for path in site.data.parent.glob("team data*")] == ["team data"]
    done = unattended(site, "--accept-set-aside")
    assert done.returncode == 0, done.stderr
    assert "백업한 뒤에 새로 만든 자료 · 사진 0장 · 모델 0개 · 판정 0건" in done.stdout


def test_a_count_that_cannot_be_taken_is_not_shown_as_nothing(tmp_path, capsys):
    data, work = tmp_path / "data", tmp_path / "work"
    for root in (data, work / team_rollback.STORES):
        store = root / "projects/one/v2/catalog.sqlite"
        store.parent.mkdir(parents=True)
        with closing(sqlite3.connect(store)) as db, db:
            db.execute("create table photos(id text)")
            db.execute("insert into photos values('a')")
    recorded = dict(snapshot=None, expected=dict(photos=2, models=0, decisions=0))  # the archive names one photo of two
    (work / team_rollback.COUNTED).write_text(json.dumps(recorded))
    team_rollback.newer(data, work, tmp_path / "kept")
    told = capsys.readouterr().out
    assert "사진 수를 읽지 못함 · 모델 수를 읽지 못함 · 판정 0건" in told and "기준 시각 · 기록 없음" in told


@pytest.mark.parametrize("interrupted", ["", "while the data moves", "in the restore"])
def test_a_mounted_data_folder_is_set_aside_inside_itself(site, interrupted):
    archive = backup(site)
    before = content(site.data)
    inode = (site.data / "accounts/accounts.sqlite").stat().st_ino
    (site.data / "lost+found").mkdir()
    helper = site.checkout / "backend" / ("team_rollback.py" if interrupted == "while the data moves" else "team_restore.py")
    whole = helper.read_text()
    if interrupted:
        at = {"while the data moves": "            os.rename(entry, saved / entry.name)\n",
              "in the restore": "        manifest = json.loads((root / MANIFEST).read_bytes())\n"}[interrupted]
        assert whole.count(at) == 1
        stop = "            if (saved / 'backups').exists(): os._exit(9)\n" if at.startswith("            ") \
            else "        os._exit(9)\n"
        helper.write_text(whole.replace(at, stop + at))
        site.run("git", "add", "-A")
        site.commit()
        cut = unattended(site, "--accept-set-aside", mounted=[site.data])
        assert cut.returncode != 0 and "멈춘 단계" in cut.stderr
        kept, = site.data.glob(SET_ASIDE + "*")
        assert str(kept) in cut.stderr and (site.data / team_restore.INCOMPLETE).exists()
        # No server starts on what is there now, and a plain restore does not clear it while data is still moving.
        with pytest.raises(RuntimeError, match="복원이 끝나지 않은"):
            from backend.team_server import make_app

            make_app(site.data, site.checkout / "web/dist", "https://localhost")
        # The same command goes on. Its release is the one it began with, so the break is taken out of its tool.
        rollback.script(site.checkout.parent / "bin/tar", f"""#!/bin/sh
/usr/bin/tar "$@" || exit
case "$*" in *tool*) cp "{site.checkout.parent}/whole.py" "$3/backend/{helper.name}";; esac
""")
        (site.checkout.parent / "whole.py").write_text(whole)
        state = (site.data / RETURN_WORK / "state").read_text().split()
        line, values = command(site, "--accept-set-aside")
        values["MV_RELEASE"] = state[0]
        done = site.run(sys.executable, "-c", MOUNTED, site.data, *line, check=False, **values)
    else:
        done = unattended(site, "--accept-set-aside", mounted=[site.data])
    assert done.returncode == 0, done.stderr
    kept, = site.data.glob(SET_ASIDE + "*")
    assert content(kept) == before and (kept / "backups" / archive.name).exists()
    assert (kept / "accounts/accounts.sqlite").stat().st_ino == inode  # moved, not copied
    assert not list(site.data.parent.glob("team data.*"))
    assert not (site.data / "new only").exists() and not (site.data / RETURN_WORK).exists()
    assert (site.data / "tls/server.key").read_bytes() == site.key and site.health() == 200
    assert (site.data / "lost+found").is_dir() and not (site.data / team_restore.INCOMPLETE).exists()

    # The next backup holds the data and not what was set aside.
    site.run("deploy/teamctl", "stop")
    site.run("git", "checkout", "-q", "--detach", values["MV_RELEASE"] if interrupted else "HEAD")
    after = site.data / "backups" / "after.tar.gz"
    told = site.run("deploy/backup", after).stdout
    with tarfile.open(after) as tar:
        names = tar.getnames()
    assert not [name for name in names if beside_the_data(name.split("/")[0])] and "accounts/accounts.sqlite" in names
    assert "백업에 넣지 않음" not in told


def test_a_mount_inside_the_data_folder_is_refused_before_anything_stops(site):
    backup(site)
    before = content(site.data)
    refused = unattended(site, "--accept-set-aside", mounted=[site.data / "backups"])
    assert refused.returncode == 1 and f"따로 마운트한 폴더가 있습니다: {site.data}/backups" in refused.stderr
    assert not site.log.exists() and content(site.data) == before


def test_code_and_packages_come_back_before_the_data_moves(site):
    """The older release is installed without opening the data of the newer one, and the data stays when that fails."""
    backup(site)
    before = content(site.data)
    release = site.head()
    failed = unattended(site, "--accept-set-aside", FAIL="install")
    assert failed.returncode != 0 and "멈춘 단계: 이전 버전 설치" in failed.stderr
    assert "데이터 폴더는 바뀌지 않았습니다" in failed.stderr and f"--detach {release}" in failed.stderr
    assert content(site.data) == before and not list(site.data.parent.glob("team data.*"))

    done = unattended(site, "--accept-set-aside")
    assert done.returncode == 0, done.stderr
    assert site.calls() == ["stop", "stop", "install", "start"]
    given = Path((site.log.parent / (site.log.name + ".install")).read_text().strip())
    assert given != site.data and not given.exists()
    kept, = site.data.parent.glob("team data.after-upgrade-*")
    assert content(kept) == before
    # What the installer learned about this machine is in place; its throw-away administrator is not.
    assert json.loads((site.data / "state/inspection-device.json").read_text())["message"] == "this machine"
    assert content(site.data)["accounts/accounts.sqlite"][:16] == b"SQLite format 3\0" and site.health() == 200


def test_broken_packages_are_replaced_before_the_backup_is_read(site):
    backup(site)
    before = content(site.data)
    (site.checkout / ".team-backend/bin/python").unlink()
    refused = typed(site, "no")
    assert refused.returncode == 1 and content(site.data) == before
    assert "이전 버전을 먼저 설치한 뒤" in refused.stderr and "백업한 뒤에 새로 만든 자료" in refused.stdout
    (site.checkout / ".team-backend/bin/python").unlink()
    done = typed(site, "rollback")
    assert done.returncode == 0, done.stderr
    kept, = site.data.parent.glob("team data.after-upgrade-*")
    assert content(kept) == before and site.health() == 200


def test_a_forgotten_device_does_not_turn_a_gpu_installation_into_a_cpu_one(site):
    backup(site)
    site.run("git", "checkout", "-q", "--detach", "HEAD")
    (site.checkout / ".team-backend/.installed-options").write_text("cuda:1:0:0:0:0:0\n")
    for given, named in [({"MV_DEVICE": ""}, "MV_DEVICE=cuda"), ({"MV_DEVICE": "cpu"}, "MV_DEVICE=cuda"),
                         ({"MV_DEVICE": "cuda"}, "MV_ENABLE_ANOMALY=1")]:
        refused = unattended(site, "--accept-set-aside", **given)
        assert refused.returncode == 1 and named in refused.stderr
        assert not site.log.exists()
    done = unattended(site, "--accept-set-aside", MV_DEVICE="cuda", MV_ENABLE_ANOMALY="1")
    assert done.returncode == 0, done.stderr


def test_too_little_room_for_the_backup_is_refused_before_the_stop(tmp_path, monkeypatch):
    data, work = tmp_path / "data", tmp_path / "work"
    (data / "projects").mkdir(parents=True)
    work.mkdir()
    archive = tmp_path / "backup.tar.gz"
    monkeypatch.setenv("MODU_SERVICE_ENV", os.devnull)
    team_restore.backup(data, archive)
    usage = shutil.disk_usage(tmp_path)
    monkeypatch.setattr(team_rollback.shutil, "disk_usage", lambda path: usage._replace(free=10))
    with pytest.raises(ValueError, match="공간이 부족"):
        team_rollback.check(data, archive, work)


def test_restore_into_an_empty_mounted_folder(site):
    """What a container and a fresh disk need: the volume is there, empty and cannot be replaced."""
    archive = site.data.parent / "outside.tar.gz"
    site.run("deploy/backup", archive)
    volume = site.data.parent / "volume"
    volume.mkdir()

    def restore(*mounted):
        line = ["deploy/restore", archive]
        if mounted:
            line = [sys.executable, "-c", MOUNTED, volume, *line]
        return site.run(*line, check=False, MV_DATA=str(volume))

    assert "이미 있습니다" in restore().stderr  # an ordinary folder that exists is refused as before
    (volume / "something").write_text("kept")
    refused = restore(volume)
    assert refused.returncode == 1 and "이미 자료가 있습니다" in refused.stderr
    assert (volume / "something").read_text() == "kept"
    (volume / "something").unlink()
    done = restore(volume)
    assert done.returncode == 0, done.stderr
    assert json.loads((volume / team_restore.BINDING).read_text())["root"] == str(volume)
    assert (volume / "accounts/accounts.sqlite").exists() and not (volume / team_restore.INCOMPLETE).exists()
    receipt = json.loads((volume / "backups/last-restore.json").read_text())
    assert receipt["verified"] and receipt["snapshotAt"]


def test_the_upgrade_example_reads_the_installed_device(tmp_path):
    text = (REPO / "docs/deploy.md").read_text(encoding="utf-8")
    block, = [b for b in re.findall(r"```bash\n(.*?)```", text, re.S) if "MV_DEVICE=$(" in b]
    line, = [line.strip() for line in block.splitlines() if "MV_DEVICE=$(" in line]
    assert "export MV_DEVICE=cpu" not in text
    (tmp_path / ".team-backend").mkdir()

    def device():
        return subprocess.run(["bash", "-c", f'{line}\necho "$MV_DEVICE"'], cwd=tmp_path, capture_output=True, text=True)

    assert device().returncode != 0  # unknown is not cpu
    (tmp_path / ".team-backend/.installed-options").write_text("cuda:1:0:0:0:0:0\n")
    assert device().stdout == "cuda\n"


def test_every_record_of_the_machine_is_a_file_of_the_product():
    from backend import inspection_device

    assert inspection_device.STATE in STATE


@pytest.mark.parametrize("signal_name", ["INT", "TERM", "HUP"])
def test_a_backup_that_is_cut_starts_the_service_again(site, signal_name):
    """The guide says so. A forced end (KILL) and a power failure are named there as the exceptions."""
    import signal
    import time

    log = site.log
    rollback.script(site.checkout / "deploy/teamctl", f'#!/bin/sh\necho "$1" >> "{log}"\n')
    rollback.script(site.checkout.parent / "bin/systemctl",
                    '#!/bin/sh\ncase "$*" in *Result*) echo success;; *) echo active;; esac\n')
    waiting = site.data.parent / "python that waits"
    rollback.script(waiting, f'#!/bin/sh\necho working >> "{log}"\nexec sleep 60\n')
    running = subprocess.Popen(["deploy/backup", "--stop-service", str(site.data.parent / "x.tar.gz")], cwd=site.checkout,
                               env={**site.env, "VISION_AI_PYTHON": str(waiting)}, start_new_session=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if log.exists() and "working" in log.read_text():
            break
        time.sleep(.1)
    os.killpg(running.pid, getattr(signal, "SIG" + signal_name))
    assert running.wait(30) != 0
    assert log.read_text().split() == ["stop", "working", "start"]
