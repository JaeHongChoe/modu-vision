"""A return after the upgrade's own copy is gone (backend/return_from_backup.py, then deploy/upgrade --return): what is said
and asked before data recorded after the backup is set aside, a data folder that is a mount point, and what happens when
it is cut or fails. Synthetic data; the package installer and the service manager are stand-ins, the server behind /health
is the real one. The mount is a real one in a name space of the test's own.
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

from backend import return_from_backup, team_restore, upgrade_changes, upgrade_return
from backend.team_contents import KEPT, SET_ASIDE, STATE, beside_the_data
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback
from backend.tests.test_acceptance_rollback_2026_12_22 import follow, long_ago

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")
REPO = Path(__file__).resolve().parents[2]
# Opens the data folder the way deploy/install of the older release does, and says what it was given.
INSTALL = """#!/usr/bin/env bash
set -euo pipefail
[[ ${FAIL:-} != install ]] || { rm -f .team-backend/bin/python; exit 7; }
[[ -x .team-backend/bin/python ]] || cp "$SPARE_PYTHON" .team-backend/bin/python
[[ ! -e "$MV_DATA/new only" ]]
.team-backend/bin/python -m backend.team_server init --data "$MV_DATA" --admin admin
echo '{"device": "cpu", "message": "this machine"}' > "$MV_DATA/state/inspection-device.json"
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
            decision_records.save(db, dict(decisionId=decision, time="2026-12-03T00:00:00Z", modelId="none", source="run"))
        return pid

    return add


def mounted(site, *folders):
    """How follow() runs a command: with these folders mounted on themselves."""
    def run(*command, **options):
        return site.run(sys.executable, "-c", MOUNTED, os.pathsep.join(map(str, folders)), *command, **options)
    return run


def content(folder):
    return {str(path.relative_to(folder)): path.read_bytes() for path in sorted(folder.rglob("*"))
            if path.is_file() and path.relative_to(folder).parts[0] not in {"backups", "cache", KEPT}
            and not path.name.endswith("-shm")  # any reader of an open store marks its place there
            and (path.stat().st_size or not path.name.endswith("-wal"))}  # and leaves an empty one behind


def untouched(site, release, before):
    """Nothing was stopped, exchanged or left behind."""
    assert site.head() == release and content(site.data) == before and not site.log.exists()
    assert not (site.data / KEPT).exists() and not (site.checkout / upgrade_return.RUNTIMES).exists()
    assert not aside(site)


def aside(site):
    return [*site.data.parent.glob("team data.*"), *(site.data / "backups").glob(".after*"), *site.data.glob(".after*")]


def prepare(site, archive, *options, **extra):
    return site.run("deploy/upgrade", "--return", "--from-backup", archive.name, *options, site.checkout,
                    site.checkout / "deploy/teamctl", check=False, **extra)


BEFORE, AFTER = "a" * 32 + "-1", "b" * 32 + "-1"   # decisions on photos of two inspections, none of a line


def test_the_return_names_what_is_new_and_does_nothing_until_a_person_says_so(site, monkeypatch):
    add = project(site, monkeypatch)
    pid = add(None, 0, 2, BEFORE)
    long_ago(site)
    add(pid, 100, 3, AFTER)
    release, before = site.head(), content(site.data)

    runs = follow(site, steps=2)
    assert [run.returncode for run in runs] == [1, 3], [(run.stdout, run.stderr) for run in runs]
    assert "추가한 사진 6건" in runs[1].stdout and "새 판정 1건" in runs[1].stdout
    assert not site.log.exists() and site.head() == release and content(site.data) == before and not aside(site)
    # A second look says the same again: the copy is there now, and nobody has agreed to anything.
    again, = follow(site, steps=1)
    assert again.returncode == 3 and "새 판정 1건" in again.stdout and not site.log.exists()

    done = follow(site)[-1]
    assert done.returncode == 0, (done.stdout, done.stderr)
    kept, = aside(site)
    assert f"{kept}에 남겨 두었습니다" in done.stdout
    assert content(kept) == before  # nothing of it was opened by the older release or changed by the return
    v2, = site.data.glob("projects/*/v2")
    with closing(sqlite3.connect(v2 / "line-decisions.sqlite")) as db:
        assert db.execute("select id from decisions").fetchall() == [(BEFORE,)]
    # The restored data belongs to the place where it lies now, and no trace of the place where it was unpacked is left.
    assert json.loads((site.data / team_restore.BINDING).read_text())["root"] == str(site.data)
    assert team_restore.inventory(site.data)[pid]["photos"] == 4
    assert not [name for name, data in content(site.data).items()
                if KEPT.encode() in data and "/evaluations/" not in name]
    receipt = json.loads((site.data / "backups/last-restore.json").read_text())
    assert receipt["verified"] and receipt["photos"] == 4


KEYS = """from backend import release_gate; release_gate.LINE = True  # what an earlier release did
import sys; from pathlib import Path; from backend.api.v2 import line_keys
folder = Path(sys.argv[1]) / "projects"
if sys.argv[2] == "issue": print(line_keys.issue(folder, "0123abcd", "admin", "라인 3")["id"])
elif sys.argv[2] == "revoke": line_keys.revoke(folder, "0123abcd", sys.argv[3], "admin")
"""


def line_key(site, *what):
    return site.run(".team-backend/bin/python", "-c", KEYS, site.data, *what).stdout.strip()


REVOKED = "라인 키 · 라인 3 · 폐기: 지금 예 → 되돌리면 아니요"


@pytest.mark.usefixtures("opened_release")
def test_a_key_revoked_after_the_backup_is_named_before_the_word_and_kept_in_the_record(site):
    key = line_key(site, "issue")
    long_ago(site)
    line_key(site, "revoke", key)
    before = content(site.data)
    listed = follow(site, steps=2)[-1]
    assert listed.returncode == 3 and REVOKED in listed.stdout, (listed.stdout, listed.stderr)
    assert content(site.data) == before and not site.log.exists()

    done = follow(site)[-1]
    assert done.returncode == 0, (done.stdout, done.stderr)
    note, = (site.checkout / upgrade_return.NOTES).iterdir()
    assert REVOKED in note.read_text(encoding="utf-8") and REVOKED in done.stdout
    kept, = aside(site)
    assert (kept / "new only").exists()
    with closing(sqlite3.connect(site.data / "line-keys.sqlite")) as db:
        assert db.execute("select revoked from keys").fetchall() == [(0,)]


@pytest.mark.usefixtures("opened_release")
def test_a_key_revoked_after_the_list_was_read_is_asked_about_again(site):
    key = line_key(site, "issue")
    revoke = f'.team-backend/bin/python - "$MV_DATA" revoke {key} <<\'END\'\n{KEYS}END\n'
    rollback.script(site.checkout / "deploy/teamctl",
                    rollback.TEAMCTL.replace('echo "$1" >> "$SERVICE_LOG"\n', 'echo "$1" >> "$SERVICE_LOG"\n'
                                             f"if [[ $1 == stop && ! -e $SERVICE_LOG.once ]]; then\n"
                                             f"touch \"$SERVICE_LOG.once\"\n{revoke}fi\n"))
    site.previous = site.commit()  # the backup is one of the release that returns; a newer one would be refused
    long_ago(site)
    issued = line_key(site, "issue")  # a change to agree to: the list is not empty
    release = site.head()
    runs = follow(site, steps=3)
    assert issued and runs[1].returncode == 3 and REVOKED not in runs[1].stdout
    assert runs[2].returncode == 3 and REVOKED in runs[2].stdout and "확인한 목록과 지금의 기록이 다릅니다" in runs[2].stderr
    assert site.head() == release and site.calls() == ["stop", "start"] and (site.data / "new only").exists()


def test_a_secret_no_backup_holds_is_not_said_to_come_back_and_an_unread_store_is_named(tmp_path):
    now, then = tmp_path / "now", tmp_path / "then"
    for root, secret in ((now, "present"), (then, None)):
        (root / "assistant").mkdir(parents=True)
        with closing(sqlite3.connect(root / "assistant/assistant.sqlite")) as db, db:
            db.execute("create table settings(id integer primary key, config text, secret text)")
            db.execute("insert into settings values(1,?,?)", ('{"model": "a"}', secret))
    (now / "line-keys.sqlite").write_bytes(b"not a database")
    told = [upgrade_changes.sentence(row) for row in upgrade_changes.compare(now, then)]
    assert [line for line in told if "라인 키" in line and "비교하지 못함" in line]
    secret, = [line for line in told if "되돌리면" in line]
    assert "도우미" in secret and secret.endswith("지금 새 값 → 되돌리면 없음") and "present" not in secret


def test_a_backup_that_names_a_place_outside_the_data_folder_is_refused(site):
    archive, outside = long_ago(site), site.data.parent
    release, before = site.head(), content(site.data)
    for suffix in ("crt", "key"):
        shutil.copy2(site.data / f"tls/server.{suffix}", outside / f"other.{suffix}")
    manifest = dict(version=1, tls=[dict(certificate="../other.crt", key="../other.key",
                                         sha256=team_restore.digest(outside / "other.crt"))])
    (outside / team_restore.MANIFEST).write_text(json.dumps(manifest))
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(outside / team_restore.MANIFEST, team_restore.MANIFEST)
    refused = prepare(site, archive)
    assert refused.returncode == 1 and "데이터 폴더 밖을 가리키는 항목" in refused.stderr and "../other.key" in refused.stderr
    untouched(site, release, before)


def test_nothing_is_brought_through_a_link_that_leads_out_of_the_data_folder(site):
    """The service can write in the data folder; the return runs without the limits of the service."""
    outside = site.data.parent / "outside"
    outside.mkdir()
    (outside / "note").write_text("of somebody else")
    manifest = dict(withheld=[dict(kind="secret_file", path="leads out/note")])
    (site.data / "leads out").symlink_to(outside)
    assert "leads out/note" in return_from_backup._secret_names(site.data, manifest)
    copy = site.data.parent / "copy"
    copy.mkdir()
    with pytest.raises(ValueError, match="데이터 폴더 밖을 가리키는 항목"):
        return_from_backup._bring(site.data, copy, "leads out/note")
    (copy / "leads out").symlink_to(outside)
    (site.data / "leads out").unlink()
    (site.data / "leads out").mkdir()
    (site.data / "leads out/note").write_text("planted")
    with pytest.raises(ValueError, match="데이터 폴더 밖을 가리키는 항목"):
        return_from_backup._bring(site.data, copy, "leads out/note")
    assert (outside / "note").read_text() == "of somebody else"


def test_a_backup_of_a_newer_release_than_the_one_that_returns_is_refused(site):
    """The restore of a return runs with the newer tools, so it is not the restore that notices."""
    returns, before = site.head(), None
    (site.checkout / "deploy/later").write_text("")
    site.env["GIT_COMMITTER_DATE"] = "2030-01-01T00:00:00Z"
    later = site.commit()
    archive = site.data / "backups" / f"20261201T000000Z-{returns[:12]}-abcdef01.tar.gz"  # named after an earlier one
    archive.parent.mkdir(exist_ok=True)
    site.run("deploy/backup", archive, MV_BACKUP_KIND="upgrade")
    before = content(site.data)
    refused = prepare(site, archive)
    assert refused.returncode == 1 and "되돌아갈 버전보다 새로운 제품 버전" in refused.stderr, refused.stderr
    assert later[:12] in refused.stderr and returns[:12] in refused.stderr
    untouched(site, later, before)


def test_a_backup_of_the_installed_release_is_no_return(site):
    archive = site.data / "backups" / "by hand.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    site.run("deploy/backup", archive)
    before = content(site.data)
    refused = prepare(site, archive)
    assert refused.returncode == 1 and "지금 설치된 버전입니다" in refused.stderr
    untouched(site, site.previous, before)
    nothing, = follow(site)
    assert nothing.returncode == 1 and "업그레이드 전 백업도 없습니다" in nothing.stderr


def test_the_copy_of_the_upgrade_is_not_replaced_by_one_from_the_backup(site):
    """The copy holds what no backup holds."""
    (site.checkout / "deploy/later").write_text("")
    later = site.commit()
    site.run("git", "checkout", "-q", "--detach", site.previous)
    assert rollback.upgrade(site, later, MV_UPGRADE_START_WAIT="0").returncode == 0
    kept = content(site.data / KEPT)
    archive, = (site.data / "backups").glob("*.tar.gz")
    refused = prepare(site, archive)
    assert refused.returncode == 1 and "--from-backup 없이 되돌리십시오" in refused.stderr
    assert content(site.data / KEPT) == kept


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


@pytest.mark.parametrize("backups", ["beside the data", "on a volume of their own"])
def test_a_mounted_data_folder_is_exchanged_inside_itself(site, backups):
    archive = long_ago(site)
    release, before = site.head(), content(site.data)
    inode = (site.data / "accounts/accounts.sqlite").stat().st_ino
    (site.data / "lost+found").mkdir()
    folders = [site.data] + [site.data / "backups"] * (backups != "beside the data")
    runs = follow(site, run=mounted(site, *folders))
    assert runs[-1].returncode == 0, (runs[-1].stdout, runs[-1].stderr)
    kept, = aside(site)
    assert kept.parent == (site.data / "backups" if len(folders) == 1 else site.data) and kept.name.startswith(SET_ASIDE)
    assert content(kept) == before and archive.exists()
    assert (kept / "accounts/accounts.sqlite").stat().st_ino == inode  # moved, not copied
    assert not (site.data / "new only").exists() and not (site.data / KEPT).exists()
    assert (site.data / "tls/server.key").read_bytes() == site.key and site.health() == 200
    assert (site.data / "lost+found").is_dir() and not (site.data / team_restore.INCOMPLETE).exists()

    # The next backup holds the data and not what was set aside.
    site.run("deploy/teamctl", "stop")
    site.run("git", "checkout", "-q", "--detach", release)
    after = site.data / "backups" / "after.tar.gz"
    told = site.run("deploy/backup", after).stdout
    with tarfile.open(after) as tar:
        names = tar.getnames()
    assert not [name for name in names if beside_the_data(name.split("/")[0])] and "accounts/accounts.sqlite" in names
    assert "백업에 넣지 않음" not in told


def test_a_mount_inside_the_data_folder_is_refused_before_anything_stops(site):
    archive = long_ago(site)
    release, before = site.head(), content(site.data)
    refused = follow(site, steps=2, run=mounted(site, site.data / "accounts"))[-1]
    assert refused.returncode == 1 and f"따로 마운트한 폴더가 있습니다: {site.data}/accounts" in refused.stderr
    untouched(site, release, before)
    # Mounted only after the list was read: the exchange looks again before it moves the first entry.
    listed = prepare(site, archive)
    late = follow(site, listed.stdout.splitlines()[-1].strip(), steps=1, run=mounted(site, site.data / "accounts"))[0]
    assert late.returncode == 1 and "따로 마운트한 폴더가 있습니다" in late.stderr
    assert site.head() == release and content(site.data) == before and not aside(site)


@pytest.mark.parametrize("where", ["in the restore", "while the data moves"])
def test_a_return_that_is_cut_goes_on_with_the_same_command(site, where):
    """Cut without a chance to clean up, as by a power failure."""
    broken = site.data.parent / "cut here"
    name, at = {"in the restore": ("team_restore.py", "        manifest = json.loads((root / MANIFEST).read_bytes())\n"),
                "while the data moves": ("upgrade_return.py", "        os.rename(source, live / name)\n")}[where]
    helper = site.checkout / "backend" / name
    whole = helper.read_text()
    assert whole.count(at) == 1
    long_ago(site)
    helper.write_text(whole.replace(at, f"        if os.path.exists({str(broken)!r}): os._exit(9)\n{at}"))
    release, before = site.commit(), content(site.data)
    broken.touch()
    cut = follow(site)[-1]
    assert cut.returncode not in (0, 1, 3), (cut.stdout, cut.stderr)
    broken.unlink()
    if where == "in the restore":
        assert site.head() == release and content(site.data) == before and not site.log.exists()
        assert not (site.data / KEPT / upgrade_return.RECORD).exists()
    else:
        assert "이미 되돌린 부분" in cut.stderr or "deploy/upgrade" in cut.stderr or cut.stderr == ""
        assert (site.data / team_restore.INCOMPLETE).exists() and site.head() == site.previous
        # No server starts on what is there now, by hand or by the service manager, and it says what to do.
        with pytest.raises(RuntimeError, match="복원이 끝나지 않은"):
            from backend.team_server import make_app

            make_app(site.data, site.checkout / "web/dist", "https://localhost")
        started = site.run("deploy/run", check=False)
        assert started.returncode == 1 and ".team-previous/tools/upgrade --return" in started.stderr
    done = follow(site, None if where == "in the restore" else started.stderr.splitlines()[-1].strip())[-1]
    assert done.returncode == 0, (done.stdout, done.stderr)
    kept, = aside(site)
    assert content(kept) == before and site.head() == site.previous and site.health() == 200
    assert not (site.data / team_restore.INCOMPLETE).exists() and not (site.data / "new only").exists()


def test_the_earlier_packages_are_installed_on_the_earlier_data(site):
    """The older release never opens the data of the newer one, and an installation that fails is taken up again although
    it left no usable Python."""
    long_ago(site)
    before = content(site.data)
    failed = follow(site, FAIL="install", steps=3)[-1]
    assert failed.returncode == 1 and "실행 환경을 설치하지 못했습니다" in failed.stderr
    kept, = aside(site)
    assert content(kept) == before and not (site.data / "new only").exists()
    command = [line for line in failed.stderr.splitlines() if line.startswith("  MV_DATA=")][0].strip()
    done, = follow(site, command)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert site.calls() == ["stop", "stop", "install", "start"] and aside(site) == [kept]
    # What the installer learned about this machine is in place.
    assert json.loads((site.data / "state/inspection-device.json").read_text())["message"] == "this machine"
    assert site.health() == 200 and not (site.data / KEPT).exists()


def test_a_forgotten_device_does_not_turn_a_gpu_installation_into_a_cpu_one(site):
    archive = long_ago(site)
    release, before = site.head(), content(site.data)
    (site.checkout / ".team-backend/.installed-options").write_text("cuda:1:0:0:0:0:0\n")
    for given, named in [({"MV_DEVICE": "cpu"}, "MV_DEVICE=cpu"), ({"MV_DEVICE": "", "MV_ENABLE_ANOMALY": "0"}, "MV_ENABLE_ANOMALY=0")]:
        refused = prepare(site, archive, **given)
        assert refused.returncode == 1 and named in refused.stderr
        untouched(site, release, before)
    assert prepare(site, archive, MV_DEVICE="").returncode == 3  # not given: as installed
    told = (site.checkout / upgrade_return.RUNTIMES / "tools/settings").read_text().splitlines()
    assert {"MV_DEVICE=cuda", "MV_ENABLE_ANOMALY=1"} <= set(told)


def test_too_little_room_for_the_backup_is_refused_before_anything_is_written(site, monkeypatch):
    archive = long_ago(site)
    release, before = site.head(), content(site.data)
    monkeypatch.setenv("MODU_SERVICE_ENV", os.devnull)
    usage = shutil.disk_usage(site.data)
    monkeypatch.setattr(return_from_backup.shutil, "disk_usage", lambda path: usage._replace(free=10))
    with pytest.raises(ValueError, match="공간이 부족"):
        return_from_backup.prepare(site.data, site.checkout, archive.name, site.checkout)
    untouched(site, release, before)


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
    # The backup stops the unit directly while it holds the manual-stop lock.
    rollback.script(site.checkout.parent / "bin/systemctl",
                    '#!/bin/sh\ncase "$*" in "--user stop -- modu-team.service") echo stop >> "$SERVICE_LOG";; '
                    '*Result*) echo success;; *) echo active;; esac\n')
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
