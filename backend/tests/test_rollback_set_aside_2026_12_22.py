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


KEYS = """import sys; from pathlib import Path; from backend.api.v2 import line_keys
folder = Path(sys.argv[1]) / "projects"
if sys.argv[2] == "issue": print(line_keys.issue(folder, "0123abcd", "admin", "라인 3")["id"])
elif sys.argv[2] == "revoke": line_keys.revoke(folder, "0123abcd", sys.argv[3], "admin")
"""


def line_key(site, *what):
    return site.run(".team-backend/bin/python", "-c", KEYS, site.data, *what).stdout.strip()


def stored(folder):
    """The content without the index of a write-ahead log: any reader of an open store marks its place there."""
    return {name: value for name, value in content(folder).items() if not name.endswith("-shm")}


REVOKED = "라인 키 · 라인 3 · 폐기: 지금 예 → 되돌리면 아니요"


def test_a_key_revoked_after_the_backup_is_named_before_the_word_and_kept_in_the_record(site):
    key = line_key(site, "issue")
    backup(site)
    line_key(site, "revoke", key)
    before = stored(site.data)
    refused = typed(site, "no")
    assert refused.returncode == 1 and REVOKED in refused.stdout and "거둔 권한은 다시 생깁니다" in refused.stdout
    assert stored(site.data) == before and not site.log.exists()

    done = typed(site, "rollback")
    assert done.returncode == 0, done.stderr
    assert done.stdout.count(REVOKED) == 1
    kept = json.loads((site.data / "backups/last-return.json").read_text(encoding="utf-8"))
    assert [row["text"] for row in kept["undone"]] == [REVOKED]
    assert kept["backup"] == "before.tar.gz" and kept["previous"] == site.previous
    assert (Path(kept["setAside"]) / "new only").exists() and kept["created"] == dict(photos=0, models=0, decisions=0)
    with closing(sqlite3.connect(site.data / "line-keys.sqlite")) as db:
        assert db.execute("select revoked from keys").fetchall() == [(0,)]


def test_a_key_revoked_while_the_question_was_open_is_asked_about_again(site):
    key = line_key(site, "issue")
    revoke = f'.team-backend/bin/python - "$MV_DATA" revoke {key} <<\'END\'\n{KEYS}END\n'
    rollback.script(site.checkout / "deploy/teamctl",
                    rollback.TEAMCTL.replace('echo "$1" >> "$SERVICE_LOG"\n', 'echo "$1" >> "$SERVICE_LOG"\n'
                                             f"if [[ $1 == stop ]]; then\n{revoke}fi\n"))
    site.previous = site.commit()  # the backup is one of the release that returns; a newer one would be refused
    backup(site)
    release = site.head()
    refused = typed(site, "rollback\nno")
    assert refused.returncode == 1 and "확인을 입력하지 않아" in refused.stderr
    first, second = refused.stdout.split("현재 데이터 전체를 다음 폴더에 보존합니다")
    assert REVOKED not in first and "비교한 권한과 설정에는 백업한 뒤에 바뀐 내용이 없습니다" in first
    assert REVOKED in second and "서비스를 멈춘 뒤에 새로 확인한 내용입니다" in second
    assert site.head() == release and "install" not in site.calls() and (site.data / "new only").exists()


def test_secrets_are_no_change_and_a_store_that_cannot_be_read_is_said_to_be_unread(tmp_path, capsys):
    data, work = tmp_path / "data", tmp_path / "work"
    for root, secret in ((data, "present"), (work / team_rollback.STORES, None)):  # a backup leaves the secret out
        (root / "assistant").mkdir(parents=True)
        with closing(sqlite3.connect(root / "assistant/assistant.sqlite")) as db, db:
            db.execute("create table settings(id integer primary key, config text, secret text)")
            db.execute("insert into settings values(1,?,?)", ('{"model": "a"}', secret))
    (data / "line-keys.sqlite").write_bytes(b"not a database")
    (work / team_rollback.COUNTED).write_text(json.dumps(dict(snapshot=None, expected=None)))
    assert team_rollback.newer(data, work, tmp_path / "kept") is False
    told = capsys.readouterr().out
    assert "비교하지 못함: 라인 키 (" in told and "도우미" not in told and "비교하지 않았습니다" in told
    assert "바뀐 내용이 없습니다" not in told
    assert team_rollback.newer(data, work, tmp_path / "kept") is False and capsys.readouterr().out == ""
    with closing(sqlite3.connect(data / "assistant/assistant.sqlite")) as db:
        assert db.execute("select secret from settings").fetchone() == ("present",)  # only the copy lost it


def test_a_backup_that_names_a_place_outside_the_data_folder_is_refused(site):
    outside = site.data.parent
    for suffix in ("crt", "key"):
        shutil.copy2(site.data / f"tls/server.{suffix}", outside / f"other.{suffix}")
    manifest = dict(version=1, tls=[dict(certificate="../other.crt", key="../other.key",
                                         sha256=team_restore.digest(outside / "other.crt"))])
    (outside / team_restore.MANIFEST).write_text(json.dumps(manifest))
    (site.data / "backups").mkdir(exist_ok=True)
    with tarfile.open(site.data / "backups/before.tar.gz", "w:gz") as tar:
        tar.add(outside / team_restore.MANIFEST, team_restore.MANIFEST)
    refused = unattended(site, "--accept-set-aside")
    assert refused.returncode == 1 and "데이터 폴더 밖을 가리키는 항목" in refused.stderr and "../other.key" in refused.stderr
    assert not site.log.exists()


def test_a_backup_of_a_newer_release_than_the_one_that_returns_is_refused(site):
    """The restore of a return runs with the newer tools, so it is not the restore that notices."""
    returns = site.head()
    (site.checkout / "deploy/later").write_text("")
    site.env["GIT_COMMITTER_DATE"] = "2030-01-01T00:00:00Z"
    later = site.commit()
    backup(site)
    line, values = command(site, "--accept-set-aside", previous=returns)
    refused = site.run(*line, check=False, **values)
    assert refused.returncode == 1 and "되돌아갈 버전보다 새로운 제품 버전" in refused.stderr
    assert later[:12] in refused.stderr and returns[:12] in refused.stderr
    assert site.head() == later and not site.log.exists() and (site.data / "new only").exists()


def test_the_backup_before_an_upgrade_names_the_release_whose_data_it_holds(site):
    """The tool of the new release makes it. Named after that one, the earlier release would refuse its own data."""
    earlier = site.head()
    (site.checkout / "deploy/later").write_text("")
    later = site.commit()
    site.run("git", "checkout", "-q", "--detach", earlier)
    assert rollback.upgrade(site, later, MV_UPGRADE_START_WAIT="0").returncode == 0
    archive, = (site.data / "backups").glob("*.tar.gz")
    with tarfile.open(archive) as tar:
        product = json.loads(tar.extractfile(team_restore.MANIFEST).read())["product"]
    assert product["revision"] == earlier and site.head() == later


def test_a_folder_the_tool_did_not_name_is_no_unfinished_return(site):
    backup(site)
    work = site.data.parent / "team data.rollback"
    work.mkdir()
    (work / "state").write_text(f"{site.head()} {site.previous} before.tar.gz\n{site.checkout}\n")
    refused = unattended(site, "--accept-set-aside")
    assert refused.returncode == 1 and "끝나지 않은 다른 되돌리기" in refused.stderr and not site.log.exists()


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
        state = (site.checkout / ".git/modu-rollback/state").read_text().split()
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
    assert not (site.checkout / ".git/modu-rollback").exists() and (site.data / "backups/last-return.json").exists()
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
