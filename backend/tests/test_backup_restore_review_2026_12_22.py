"""The install and restore review of 2026-12-22: room for a backup, the overdue alert, runs that end without a result,
the check of a start after a reboot, what a restore compares, and backups of a newer version.

The scripts are the real ones; systemd is a stand-in.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from types import SimpleNamespace

import pytest

from backend import backup_schedule, server_settings, team_restore
from backend.tests.test_crosscheck_security_2026_12_17 import rewrite_archive
from backend.tests.test_installer_first_day import MANAGER, free_port, run as install, site, stand_in  # noqa: F401
from backend.tests.test_server_care_2026_12_22 import (  # noqa: F401
    archive, backed_up, finished, PASSWORD, server, shown, succeeded, success, timer, units, with_photo,
)

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux team server")

REPO = Path(__file__).resolve().parents[2]
ALERT = "MODU_BACKUP_MAX_AGE_SECONDS"


def capacity(root):
    from backend.api.v2.lifecycle import capacity as measured

    return measured(root)


def upgrade_archive(folder, at, content=b"old"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{at:%Y%m%dT%H%M%SZ}-0123456789ab-Xy12Zw34.tar.gz"
    path.write_bytes(content)
    return path


# ---------- F-05: a backup never uses up the space the server needs ----------

def test_a_backup_that_would_leave_less_than_the_server_needs_is_not_started(timer):
    """It would fit, and the server would then refuse photos, training and sign-in with "disk nearly full"."""
    _, free, minimum = capacity(timer.data)
    assert free > minimum
    success(timer.data, datetime.now(timezone.utc) - timedelta(days=1), sizeBytes=free - minimum // 2)
    done = timer.run(UNIT_STATE="active")
    assert done.returncode != 0 and timer.log.read_text() == "", "the service keeps running"
    assert not list(timer.folder.iterdir())
    at, reason = backup_schedule.failure(timer.data)
    assert at and "디스크 여유 공간이 부족하여" in reason and team_restore.human_size(minimum) in reason


def test_a_backup_that_grew_ends_before_it_takes_the_space_the_server_needs(timer):
    """The size of the last backup is only an estimate. The writer looks at the disk itself."""
    old = archive(timer.folder, datetime.now(timezone.utc) - timedelta(days=1))
    (timer.tools / "sitecustomize.py").write_text(
        "import os, shutil\nreal = shutil.disk_usage\n"
        "def usage(path):\n"
        "    total, used, free = real(path)\n"
        "    begun = any(name.startswith('.backup-') for name in os.listdir(os.environ['MV_DATA'] + '/backups/scheduled'))\n"
        "    return type(real(path))(total, used, 1000 if begun else free)\n"
        "shutil.disk_usage = usage\n")
    done = timer.run(PYTHONPATH=str(timer.tools), UNIT_STATE="active")
    assert done.returncode != 0
    assert list(timer.folder.iterdir()) == [old], "no partial archive, no rotation"
    assert "디스크 여유 공간" in backup_schedule.failure(timer.data)[1]
    stops = [line.split()[1] for line in timer.log.read_text().splitlines() if line.split()[1] in ("stop", "start")]
    assert stops == ["stop", "start"], "the server comes back"


def test_backups_left_by_upgrades_are_kept_by_number_too(timer):
    now = datetime.now(timezone.utc)
    root = timer.data / "backups"
    left = [upgrade_archive(root, now - timedelta(days=30 * n)) for n in range(1, 6)]
    for path in left[::-1]:
        succeeded(timer.data, path, kind="upgrade")
    by_hand = root / "before-the-audit.tar.gz"
    by_hand.write_bytes(b"mine")
    done = timer.run()
    assert done.returncode == 0, done.stderr
    assert [path.exists() for path in left] == [True, True, True, False, False]
    assert by_hand.exists(), "only the names deploy/upgrade gives are counted"


def test_lowering_the_number_frees_the_space_the_next_backup_needs(timer, monkeypatch):
    """Otherwise a full disk stops every backup, and rotation, which comes after a backup, never runs again."""
    now = datetime.now(timezone.utc)
    old = [archive(timer.folder, now - timedelta(days=n)) for n in range(1, 6)]
    for path in old[::-1]:
        succeeded(timer.data, path)
    success(timer.data, now - timedelta(days=1), sizeBytes=2**62)
    server_settings.save(timer.data, backup_schedule.KEEP, 2, "admin")
    assert timer.run().returncode != 0
    assert [path.exists() for path in old] == [True, True, False, False, False], "the number still stays"


def test_the_screen_says_whether_the_backups_share_the_file_system_and_how_many_stay(server, monkeypatch):
    _, client, data = server
    backed_up(data)
    view = client.get("/api/v2/server/backups").json()
    assert view["sameFileSystem"] is True and view["upgradeKeep"] == 3
    real = os.stat

    def elsewhere(path, *args, **options):
        info = real(path, *args, **options)
        return SimpleNamespace(st_dev=info.st_dev + 1) if str(path) == str(data / "backups") else info

    monkeypatch.setattr(backup_schedule.os, "stat", elsewhere)
    assert backup_schedule.same_file_system(data) is False
    assert backup_schedule.same_file_system(data / "gone") is None, "not known is not 'another disk'"


# ---------- F-06: silence is not success ----------

@pytest.mark.parametrize("value,interval,limit", [(None, 86400, 180000), ("", 7 * 86400, 14 * 86400 + 7200), (None, None, 180000)])
def test_a_missing_backup_is_reported_without_any_setting(tmp_path, monkeypatch, value, interval, limit):
    """An installation from before the setting existed has none. Two missed runs and two hours is the period."""
    from backend.api.v2.operations_status import storage_issues

    monkeypatch.delenv(ALERT, raising=False)
    if value is not None:
        monkeypatch.setenv(ALERT, value)
    monkeypatch.setattr(backup_schedule, "recent", lambda root: backup_schedule.Schedule("active", interval=interval))
    (tmp_path / "accounts").mkdir()
    (tmp_path / "accounts" / "accounts.sqlite").touch()
    now = datetime.now(timezone.utc)
    success(tmp_path, now)
    assert "backup_overdue" not in storage_issues(tmp_path, now.timestamp() + limit - 60)
    assert "backup_overdue" in storage_issues(tmp_path, now.timestamp() + limit + 60)
    monkeypatch.setenv(ALERT, "0")
    assert "backup_overdue" not in storage_issues(tmp_path, now.timestamp() + 100 * limit), "0 is a person's choice"


def test_a_run_that_cannot_make_its_folder_leaves_its_reason(timer):
    """It ended before the failure trap was set."""
    (timer.data / "backups").mkdir()
    (timer.data / "backups" / "scheduled").write_text("a file where the folder belongs")
    assert timer.run().returncode != 0
    at, reason = backup_schedule.failure(timer.data)
    assert at and reason


def test_a_run_killed_before_it_wrote_anything_is_a_failure_without_a_result(server, units):
    """Only systemd saw it: no mark, no history row."""
    from backend.api.v2.operations_status import storage_issues

    _, client, data = server
    ended = datetime.now(timezone.utc) - timedelta(minutes=5)
    units.text = shown(data, service="failed", environment=f"InactiveEnterTimestamp={ended:%a %Y-%m-%d %H:%M:%S} UTC")
    backup_schedule._recent.clear()
    view = client.get("/api/v2/server/backups").json()
    assert view["scheduledCutAt"] and "backup_failed" in view["issues"]
    assert "backup_failed" in storage_issues(data, datetime.now(timezone.utc).timestamp())
    success(data, datetime.now(timezone.utc))
    assert client.get("/api/v2/server/backups").json()["scheduledCutAt"] is None


# ---------- F-08: the start after a reboot ----------

@pytest.mark.parametrize("linger,code", [("yes", 0), ("no", 3)])
def test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down(site, linger, code):  # noqa: F811
    root, env, tmp = site
    shutil.copy2(REPO / "deploy" / "teamctl", root / "deploy" / "teamctl")
    stand_in(site, "loginctl", f"echo {linger}")
    assert install(site, "install").returncode == 0
    port = free_port()
    # The installer requires a real connection after enable. Answer once and close.
    listen = (f"{sys.executable} -c 'import socket; s = socket.create_server((\"127.0.0.1\", {port})); "
              "s.settimeout(20); s.accept()[0].close(); s.close()' >/dev/null 2>&1 &")
    manager = MANAGER.replace("*enable*)", "*is-enabled*) echo enabled;;\n    *enable*)")
    stand_in(site, "systemctl", manager.format(started=listen, state="active", step=0))
    done = install(site, "install-service", "--port", port, "--self-signed")
    assert done.returncode == code, done.stdout + done.stderr
    assert ("재부팅한 뒤에는 서비스와 예약 백업이 자동으로 시작되지 않습니다" in done.stderr) == (code == 3)
    assert f"접속 주소: https://localhost:{port}" in done.stdout, "the service was installed and started either way"


# ---------- F-12: what a restore compares ----------

def command(*arguments):
    import subprocess

    return subprocess.run([str(REPO / "deploy" / arguments[0]), *map(str, arguments[2:])], capture_output=True, text=True,
                          env={**os.environ, "MV_DATA": str(arguments[1]), "VISION_AI_PYTHON": sys.executable})


def test_a_restore_takes_the_checksum_the_backup_printed(server, tmp_path):
    _, client, data = server
    with_photo(client)
    made = tmp_path / "made.tar.gz"
    said = command("backup", data, made)
    assert said.returncode == 0, said.stderr
    expected = team_restore.digest(made)
    assert expected in said.stdout
    view = client.get("/api/v2/server/backups").json()
    assert view["lastArchive"] == made.name and view["lastArchiveSha256"] == expected
    assert view["history"][0]["archiveSha256"] == expected

    restored = command("restore", tmp_path / "restored", made, expected.upper())
    assert restored.returncode == 0, restored.stderr
    other = command("restore", tmp_path / "other", made, "0" * 64)
    assert other.returncode == 1 and "SHA-256" in other.stderr and expected in other.stderr
    assert not (tmp_path / "other").exists()
    typed = command("restore", tmp_path / "typed", made, expected[:-1])
    assert typed.returncode != 0 and not (tmp_path / "typed").exists(), "a cut value is not 'no value'"


def altered(made, target, store, change):
    """The same backup with one statement applied to one of its stores."""
    copy = target.with_suffix(".sqlite")

    def tamper(name, content):
        if Path(name).name != store:
            return content
        copy.write_bytes(content)
        with sqlite3.connect(copy) as db:
            assert db.execute(change).rowcount > 0, name
        db.close()
        return copy.read_bytes()

    rewrite_archive(made, target, tamper)
    assert copy.exists(), "the backup holds that store"
    return target


def with_receipt(client, data):
    """A project with an inspection receipt, a permission change and an issued line key on record."""
    from backend.api.v2 import line_keys

    project = with_photo(client)
    folder, = data.glob("projects/*/v2")
    receipt = folder / "inspections" / "run-1"
    receipt.mkdir(parents=True)
    with sqlite3.connect(receipt / "run.sqlite") as db:
        db.execute("create table receipt(verdict text)")
        db.execute("insert into receipt values('NG')")
    db.close()
    client.put("/api/v2/server/backups/keep", json=dict(password=PASSWORD, count=4)).raise_for_status()
    with line_keys.connect(data / "projects") as db:
        line_keys.audit(db, "key", project, "created", "admin")
    with sqlite3.connect(data / "line-keys.sqlite") as db:  # out of the write-ahead log, for altered()
        db.execute("pragma wal_checkpoint(truncate)")
    db.close()


@pytest.mark.parametrize("store,change", [
    ("run.sqlite", "update receipt set verdict='OK'"),
    ("accounts.sqlite", "delete from permission_audit"),
    ("line-keys.sqlite", "delete from audit"),
])
def test_a_restore_refuses_changed_inspection_receipts_and_audit_records(server, tmp_path, store, change):
    _, client, data = server
    with_receipt(client, data)
    changed = altered(backed_up(data), tmp_path / "altered.tar.gz", store, change)
    with pytest.raises(ValueError, match=store):
        team_restore.restore(tmp_path / "restored", changed)
    assert not (tmp_path / "restored").exists()


def test_the_drill_compares_the_same_list(server, tmp_path):
    _, client, data = server
    with_receipt(client, data)
    made = backed_up(data)
    client.post("/api/v2/server/backups/drill", json=dict(password=PASSWORD)).raise_for_status()
    drill = finished(client)
    assert drill["state"] == "succeeded" and drill["storesVerified"], drill
    # Without a record of its own SHA-256, only the list inside the archive can tell.
    altered(made, tmp_path / "altered.tar.gz", "run.sqlite", "update receipt set verdict='OK'").replace(made)
    (data / "backups" / "history.json").unlink()
    client.post("/api/v2/server/backups/drill", json=dict(password=PASSWORD)).raise_for_status()
    drill = finished(client)
    assert drill["state"] == "failed" and "run.sqlite" in drill["error"], drill


def test_an_older_backup_without_that_list_restores_and_says_what_was_not_compared(server, tmp_path, capsys):
    _, client, data = server
    with_photo(client)

    def older(name, content):
        if name != team_restore.MANIFEST:
            return content
        manifest = json.loads(content)
        del manifest["stores"], manifest["product"]
        return json.dumps(dict(manifest, version=1)).encode()

    rewrite_archive(backed_up(data), tmp_path / "older.tar.gz", older)
    capsys.readouterr()
    team_restore.restore(tmp_path / "restored", tmp_path / "older.tar.gz")
    assert "검사 기록과 감사 기록의 비교 기준이 없는" in capsys.readouterr().out
    receipt = json.loads((tmp_path / "restored" / "backups" / team_restore.RESTORE_STATUS).read_bytes())
    assert receipt["storesVerified"] is False and receipt["verified"] is True


# ---------- F-14: a backup of a newer version ----------

OLD = dict(version="0.1.0", revision="a" * 40, committedAt="2026-12-01T00:00:00+00:00")
NEW = dict(version="0.1.0", revision="b" * 40, committedAt="2026-12-20T00:00:00+00:00")
NEXT = dict(version="0.2.0", revision="c" * 40, committedAt="2026-11-01T00:00:00+00:00")
UNKNOWN = dict(version="0.1.0", revision=None, committedAt=None)


@pytest.mark.parametrize("wrote,here,answer", [
    (NEW, OLD, "refused"), (NEXT, NEW, "refused"), (OLD, NEW, "restored"), (NEW, NEW, "restored"), (NEW, NEXT, "restored"),
    (NEW, UNKNOWN, "not told"), (UNKNOWN, NEW, "not told"),
])
def test_an_older_version_refuses_the_backup_of_a_newer_one(server, tmp_path, monkeypatch, capsys, wrote, here, answer):
    from backend import product_version

    _, client, data = server
    with_photo(client)
    monkeypatch.setattr(product_version, "current", lambda: wrote)
    made = backed_up(data)
    monkeypatch.setattr(product_version, "current", lambda: here)
    capsys.readouterr()
    if answer == "refused":
        with pytest.raises(ValueError) as refused:
            team_restore.restore(tmp_path / "restored", made)
        for product in (wrote, here):
            assert product["version"] in str(refused.value) and product["revision"][:12] in str(refused.value)
        assert not (tmp_path / "restored").exists()
        return
    team_restore.restore(tmp_path / "restored", made)
    told = capsys.readouterr().out
    assert ("버전의 앞뒤를 확인하지 못했습니다" in told) == (answer == "not told"), told
    receipt = json.loads((tmp_path / "restored" / "backups" / team_restore.RESTORE_STATUS).read_bytes())
    assert receipt["newerThanServer"] is (None if answer == "not told" else False)


def test_the_version_comes_from_the_checkout_or_from_the_file_of_a_source_archive(tmp_path):
    import subprocess

    from backend import product_version
    from backend.main import VERSION

    copy = tmp_path / "copy"
    (copy / "deploy").mkdir(parents=True)
    shutil.copy2(REPO / ".gitattributes", copy)
    shutil.copy2(REPO / "deploy" / "RELEASE", copy / "deploy")
    assert product_version.of(copy) == dict(version=VERSION, revision=None, committedAt=None), "nothing is guessed"
    git = ["git", "-C", str(copy), "-c", "user.name=t", "-c", "user.email=t@localhost"]
    for step in (["init", "-q"], ["add", "."], ["commit", "-qm", "one"]):
        subprocess.run([*git, *step], check=True, capture_output=True)
    known = product_version.of(copy)
    assert known["revision"] == subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    assert datetime.fromisoformat(known["committedAt"])
    # What the offline bundle and a source download contain.
    unpacked = tmp_path / "unpacked"
    unpacked.mkdir()
    subprocess.run(["tar", "-x", "-C", str(unpacked)], check=True,
                   input=subprocess.check_output([*git, "archive", "HEAD"]))
    assert product_version.of(unpacked) == known


# ---------- what a restore lets in again (security review SB-ft-adminops-1-1) ----------

@pytest.mark.usefixtures("opened_release")
def test_a_restore_lists_the_access_of_the_backup_and_says_what_was_withdrawn_since(server, tmp_path, capsys):
    from backend.api.v2 import line_keys
    from backend.api.v2.server_setup import RestoreRecord, backup_overview

    app, client, data = server
    project = with_photo(client)
    projects = data / "projects"
    kept = line_keys.issue(projects, project, "admin", "1호기")
    gone = line_keys.issue(projects, project, "admin", "2호기")
    before = line_keys.issue(projects, project, "admin", "폐기한 장비")
    assert line_keys.revoke(projects, project, before["id"], "admin")
    with app.state.accounts._db() as db:
        member = db.execute("select id from users where username='member'").fetchone()
    client.put(f"/api/v2/projects/{project}/access/assignment", json=dict(userId=member["id"], role="inspector")).raise_for_status()
    made = backed_up(data)
    snapshot = json.loads(manifest_of(made))["snapshot_at"]
    assert line_keys.revoke(projects, project, gone["id"], "admin")
    capsys.readouterr()
    team_restore.restore(tmp_path / "restored", made)
    told = capsys.readouterr().out
    assert line_keys.authorize(tmp_path / "restored" / "projects", project, gone["key"])[0] == 200

    from backend.api.v2.display_names import local_timestamp
    sentence, = (line for line in told.splitlines() if line.startswith("접근 권한 확인"))
    assert local_timestamp(snapshot, seconds=True) in sentence
    for word in ("회수한 라인 키", "사용 중지한 계정", "변경한 비밀번호", "회수한 역할"):
        assert word in sentence
    listed = [line for line in told.splitlines() if line.startswith("사용할 수 있는 라인 키")]
    assert len(listed) == 2 and all("점검 대상" in line and "발급 20" in line for line in listed), listed
    assert "1호기" in told and "2호기" in told and "폐기한 장비" not in told
    for secret in (kept["key"], gone["key"], before["key"]):
        assert secret not in told
    assert "계정 · admin · 사용 중 · 관리자" in told and "계정 · member · 사용 중 · 점검 대상 검사자" in told
    assert told.index("접근 권한 확인") < told.index(team_restore.REENTER)

    receipt = json.loads((tmp_path / "restored" / "backups" / team_restore.RESTORE_STATUS).read_bytes())
    assert not any(secret in json.dumps(receipt) for secret in (kept["key"], gone["key"]))
    shown = backup_overview(tmp_path / "restored", True).lastRestore.access
    assert shown.backedUpAt == datetime.fromisoformat(snapshot) and shown.listed
    assert {key.name for key in shown.lineKeys} == {"1호기", "2호기"} and all(key.issuedAt for key in shown.lineKeys)
    assert {(person.username, person.administrator, tuple(role.role for role in person.roles)) for person in shown.accounts} == {
        ("admin", True, ()), ("member", False, ("inspector",))}
    del receipt["access"]
    assert RestoreRecord.model_validate(receipt).access is None, "an older receipt says nothing, not 'none'"


def manifest_of(archive):
    import tarfile

    with tarfile.open(archive) as tar:
        return tar.extractfile(team_restore.MANIFEST).read()


def test_a_list_that_cannot_be_read_or_does_not_fit_is_not_shown_as_empty(tmp_path):
    from backend import restored_access
    from backend.api.v2.server_setup import RestoredAccess

    (tmp_path / "projects").mkdir()
    (tmp_path / "line-keys.sqlite").write_bytes(b"\0" * 4096 + b"x")
    found = restored_access.collect(tmp_path, None)
    assert found["lineKeys"] is None and found["accounts"] == [] and found["backedUpAt"] is None
    told = "\n".join(restored_access.told(found))
    assert "라인 키 저장소를 읽지 못해" in told and "라인 키 · 없음" not in told and "이 백업에서는 확인할 수 없음" in told
    shown = RestoredAccess.model_validate(restored_access.for_receipt(found))
    assert shown.lineKeysCount is None and shown.accountsCount == 0
    many = dict(found, lineKeys=[dict(id=str(n), name="장비" * 50, project="프로젝트", issuedAt=None) for n in range(3000)])
    shown = RestoredAccess.model_validate(restored_access.for_receipt(many))
    assert (shown.listed, shown.lineKeys, shown.lineKeysCount) == (False, None, 3000)
    assert len(list(restored_access.told(many))) > 3000, "the output of the restore names every one"
    forged = dict(found, lineKeys=[dict(id="1", name="a\n계정 · \x1b[2J", project="p", issuedAt=None)])
    assert all("\n" not in line and "\x1b" not in line for line in restored_access.told(forged))
