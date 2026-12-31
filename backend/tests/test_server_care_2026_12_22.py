"""The administrator's routine server care on the screen: the installed backup schedule, a backup now, how many are
kept, the restore drill, the retention period of output copies, and what to know before an upgrade.

systemd is a stand-in here; test_server_care_systemd_2026_12_22.py runs the same against a real user manager. The backup
scripts, the restore of the drill and the pre-upgrade check are the real ones.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend import backup_drill, backup_rotation, backup_schedule, disk_space, server_settings, team_restore, upgrade_readiness

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux team server")

REPO = Path(__file__).resolve().parents[2]
ORIGIN = "https://team.test"
PASSWORD = "fixture-password-123"


def shown(data, *, timer="active", service="inactive", load="loaded", pid=None, keep="", calendar="*-*-* 03:00:00",
          environment=""):
    """What ``systemctl show`` of systemd 249 and later prints for the three units."""
    return (f"Id=modu-team-backup.timer\nLoadState={load}\nActiveState={timer}\n"
            "NextElapseUSecRealtime=Wed 2026-12-23 03:00:00 UTC\nLastTriggerUSec=Tue 2026-12-22 03:00:00.123456 UTC\n"
            f"TimersCalendar={{ OnCalendar={calendar} ; next_elapse=Wed 2026-12-23 03:00:00 UTC }}\n\n"
            f"Id=modu-team-backup.service\nLoadState={load}\nActiveState={service}\nMainPID=0\n"
            f"Environment=MV_DATA={data} {keep}\n{environment}\n\n"
            f"Id=modu-team.service\nLoadState=loaded\nActiveState=active\nMainPID={pid or os.getpid()}\n")


@pytest.fixture
def units(monkeypatch):
    """The user service manager: ``units.text`` is what it shows, ``units.calls`` what it was asked to do."""
    state = SimpleNamespace(text="", calls=[], refuse="")

    def systemctl(*arguments, timeout=2):
        if arguments[0] == "show":
            return SimpleNamespace(returncode=0, stdout=state.text, stderr="")
        state.calls.append(arguments)
        return SimpleNamespace(returncode=1 if state.refuse else 0, stdout="", stderr=state.refuse)

    monkeypatch.setattr(backup_schedule, "_systemctl", systemctl)
    monkeypatch.setattr(backup_schedule, "longest_gap", lambda calendars: 86400)
    backup_schedule._recent.clear()
    yield state
    backup_schedule._recent.clear()


@pytest.fixture
def server(tmp_path, monkeypatch, units):
    """(application, administrator's client, data folder). The ledger lies in the same data folder."""
    from backend.team_server import make_app

    data, dist = tmp_path / "data", tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    data.mkdir()
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(data / "state"))
    app = make_app(data, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    app.state.accounts.create_user("member", PASSWORD)
    units.text = shown(data)
    yield app, signed_in(app, "admin"), data


def signed_in(app, username):
    client = TestClient(app, base_url=ORIGIN)
    answer = client.post("/api/session/login", headers={"Origin": ORIGIN}, json=dict(username=username, password=PASSWORD))
    assert answer.status_code == 200, answer.text
    client.headers.update({"Origin": ORIGIN, "X-CSRF-Token": answer.json()["csrf_token"]})
    return client


def audited(app, action):
    with app.state.accounts._db() as db:
        return [(row["decision"], json.loads(row["details"])) for row in
                db.execute("select decision, details from permission_audit where action=? order by seq", (action,))]


def picture():
    from backend.tests.test_api_v2 import png

    return png(dot=9)


def with_photo(client):
    project = client.post("/api/v2/projects", json=dict(name="점검 대상", task="classification")).json()["id"]
    sent = client.post(f"/api/v2/projects/{project}/imports", files=[("files", ("part.png", picture(), "image/png"))],
                       data={"relativePaths": ["OK/part.png"]})
    assert sent.status_code == 202, sent.text
    for _ in range(200):
        if client.get(f"/api/v2/projects/{project}/photos").json()["items"]:
            return project
        time.sleep(.05)
    raise AssertionError("the import did not finish")


def tree(folder, *, without=("backups", "tmp")):
    """Every file and link below the folder with its content and times."""
    found = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if relative.parts[0] in without:
            continue
        info = path.lstat()
        found[str(relative)] = (info.st_mode, info.st_mtime_ns if path.is_file() else None,
                                hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
    return found


def used(client):
    """The first requests create the default project, the job ledger and, for one that writes, the project's lock.
    Comparisons start from there."""
    assert client.get("/api/v2/server/backups/controls").status_code == 200
    assert client.delete("/api/v2/server/backups/drill").json()["code"] == "not_running"


# ---------- the installed schedule ----------

@pytest.mark.parametrize("options,state", [
    ({}, "active"), (dict(timer="inactive"), "inactive"), (dict(load="not-found", timer="inactive"), "missing"),
])
def test_the_screen_shows_the_state_of_the_installed_timer(server, units, options, state):
    _, client, data = server
    units.text = shown(data, **options)
    view = client.get("/api/v2/server/backups").json()
    assert view["schedule"] == state
    assert (view["nextRunAt"] == "2026-12-23T03:00:00Z") == (state == "active")
    controls = client.get("/api/v2/server/backups/controls").json()
    commands = "\n".join(controls["scheduleCommands"])
    assert (commands == "") == (state == "active")
    if state == "missing":
        assert controls["start"]["blockedBy"] == "no_schedule"
        assert f"MV_DATA={data}" in commands and "deploy/install-service" in commands
    if state == "inactive":
        assert commands == "systemctl --user enable --now modu-team-backup.timer"
    assert units.calls == [], "reading the state changes nothing"


def test_a_timer_that_backs_up_another_data_folder_is_not_ours(server, units, tmp_path):
    _, client, _ = server
    units.text = shown(tmp_path / "elsewhere")
    assert client.get("/api/v2/server/backups").json()["schedule"] == "other"
    answer = client.post("/api/v2/server/backups/start", json=dict(password=PASSWORD))
    assert (answer.status_code, answer.json()["code"]) == (409, "other_installation")
    assert units.calls == []


def test_the_data_folder_of_the_unit_comes_from_its_environment_file(tmp_path, units):
    data = tmp_path / "data"
    data.mkdir()
    file = tmp_path / "env"
    file.write_text(f'MV_DATA="{data}"\nMV_BACKUP_KEEP=3\n')
    units.text = shown("/wrong", environment=f"EnvironmentFiles={file} (ignore_errors=no)")
    found = backup_schedule.read(data)
    assert found.state == "active" and found.keep == "3"
    assert found.last_trigger == datetime(2026, 12, 22, 3, tzinfo=timezone.utc)


def test_no_service_manager_means_unknown_and_not_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert backup_schedule.read(tmp_path).state == "unknown"


@pytest.mark.parametrize("calendar,local", [("*-*-* 03:00:00", "12:00"), ("*-*-* 03:00:00 Asia/Seoul", "03:00")])
def test_the_next_run_is_read_from_a_timer_with_and_without_a_zone(server, units, monkeypatch, calendar, local):
    """On a server whose clock is UTC: before, the service stopped at noon in Korea."""
    from backend.api.v2.operation_time import server_zone

    _, client, data = server
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    at = "2026-12-23 18:00:00" if "Seoul" in calendar else "2026-12-23 03:00:00"
    units.text = shown(data, calendar=calendar).replace("2026-12-23 03:00:00", at)
    schedule = backup_schedule.read(data)
    assert schedule.state == "active" and schedule.calendar == (calendar,)
    assert schedule.next_run.astimezone(server_zone()).strftime("%H:%M") == local
    view = client.get("/api/v2/server/backups").json()
    assert datetime.fromisoformat(view["nextRunAt"]) == schedule.next_run


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd-analyze")
@pytest.mark.parametrize("calendars,seconds", [
    (("*-*-* 03:00:00",), 86400), (("Sun *-*-* 03:00:00",), 7 * 86400), (("*-*-* 03,12:00:00",), 15 * 3600),
    (("*-*-* 03:00:00 Asia/Seoul",), 86400), (("*-*-* 03:00:00", "*-*-* 15:00:00"), 43200), (("not a calendar",), None),
])
def test_the_interval_is_the_longest_gap_between_two_runs(calendars, seconds):
    backup_schedule.longest_gap.cache_clear()
    assert backup_schedule.longest_gap(calendars) == seconds


@pytest.mark.parametrize("environment,interval,expected", [
    ("93600", 86400, 93600), ("93600", 7 * 86400, 7 * 86400 + 7200), ("93600", None, 93600),
    ("50000", 7 * 86400, 50000), ("0", 86400, 0), ("", 86400, 0), ("x", 86400, None), ("-5", 86400, None),
])
def test_the_installed_overdue_alert_follows_the_installed_schedule(tmp_path, monkeypatch, environment, interval, expected):
    """26 hours fits one backup a day. With a weekly timer it would call every week overdue from the second day on."""
    monkeypatch.setenv("MODU_BACKUP_MAX_AGE_SECONDS", environment)
    monkeypatch.setattr(backup_schedule, "recent", lambda root: backup_schedule.Schedule("active", interval=interval))
    assert backup_schedule.alert_age(tmp_path) == expected


def test_a_lock_that_cannot_be_read_counts_as_held(tmp_path, monkeypatch):
    lock = tmp_path / "upgrade.lock"
    assert not backup_schedule.lock_held(lock)
    lock.touch()
    assert not backup_schedule.lock_held(lock)
    monkeypatch.setattr(Path, "read_text", lambda *args, **options: (_ for _ in ()).throw(PermissionError()))
    assert backup_schedule.lock_held(lock)


def success(root, at, **more):
    (root / "backups").mkdir(parents=True, exist_ok=True)
    row = dict(result="succeeded", kind="scheduled", startedAt=at.isoformat(), finishedAt=at.isoformat(), **more)
    team_restore.write_json(root / "backups" / team_restore.BACKUP_STATUS, row)
    team_restore.record_backup(root, row)


def test_a_success_stamped_before_the_clock_was_set_back_does_not_silence_the_alert(tmp_path, monkeypatch):
    from backend.api.v2.operations_status import storage_issues
    from backend.api.v2.server_setup import backup_overview

    monkeypatch.setenv("MODU_BACKUP_MAX_AGE_SECONDS", "3600")
    now = datetime.now(timezone.utc)
    success(tmp_path, now + timedelta(days=30))
    assert "backup_overdue" in storage_issues(tmp_path, now.timestamp())
    assert backup_overview(tmp_path, True).lastSuccessAhead
    success(tmp_path, now)
    assert storage_issues(tmp_path, now.timestamp()) == [] and not backup_overview(tmp_path, True).lastSuccessAhead


def test_a_backup_cut_by_a_power_failure_is_reported_until_the_next_success(tmp_path):
    from backend.api.v2.operations_status import storage_issues
    from backend.api.v2.server_setup import backup_overview

    now = datetime.now(timezone.utc)
    success(tmp_path, now - timedelta(days=1))
    team_restore.record_backup(tmp_path, dict(result="unconfirmed", kind="scheduled", startedAt=now.isoformat()))
    assert storage_issues(tmp_path, now.timestamp()) == ["backup_failed"]
    assert backup_overview(tmp_path, True).scheduledCutAt == now
    success(tmp_path, now + timedelta(seconds=5))
    assert storage_issues(tmp_path, now.timestamp()) == [] and backup_overview(tmp_path, True).scheduledCutAt is None


# ---------- deploy/backup-scheduled, the script the timer starts ----------

SYSTEMCTL = """#!/usr/bin/env bash
echo "$*" >> "$SYSTEMCTL_LOG"
case "$*" in *ActiveState*) echo "${UNIT_STATE:-inactive}";; *Result*) echo success;; esac
"""


@pytest.fixture
def timer(tmp_path):
    """Runs the real script as the timer does. ``timer.log`` holds what it asked systemd."""
    data, tools = tmp_path / "data", tmp_path / "bin"
    (data / "projects").mkdir(parents=True)
    from backend.tests.prepared_installation import prepare
    prepare(data)
    (data / "sample").write_bytes(os.urandom(4096))
    tools.mkdir()
    (tools / "systemctl").write_text(SYSTEMCTL)
    (tools / "systemctl").chmod(0o755)
    log = tmp_path / "systemctl.log"
    log.touch()
    env = {"PATH": f"{tools}:{os.environ['PATH']}", "HOME": str(tmp_path), "LANG": "C.UTF-8", "MV_DATA": str(data),
           "PYTHONPATH": str(tools),
           "VISION_AI_PYTHON": sys.executable, "SYSTEMCTL_LOG": str(log), "TMPDIR": str(tmp_path),
           "MODU_SERVICE_ENV": "/dev/null"}  # no service, so no file of its settings to ask what stays out

    def hook(extra=""):
        # Python loads just one sitecustomize. Install the test disk before a case adds its own fault.
        disk = REPO / "backend/tests/steady_disk/sitecustomize.py"
        (tools / "sitecustomize.py").write_text(
            f"import runpy\nrunpy.run_path({str(disk)!r}, run_name='sitecustomize')\n" + extra)

    hook()

    def run(**more):
        return subprocess.run([str(REPO / "deploy" / "backup-scheduled")], env={**env, **more}, capture_output=True,
                              text=True, timeout=180)

    return SimpleNamespace(data=data, env=env, run=run, log=log, folder=data / "backups" / "scheduled", hook=hook)


def archive(folder, at, content=b"old"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{at:%Y%m%dT%H%M%S}000000000Z.tar.gz"
    path.write_bytes(content)
    return path


def succeeded(root, path, kind="scheduled"):
    """``path`` becomes a backup that opens and is on record. Only such a one counts among the backups that are kept."""
    import tarfile

    with tarfile.open(path, "w:gz") as tar:
        tar.addfile(tarfile.TarInfo("snapshot"))
    team_restore.record_backup(root, dict(result="succeeded", kind=kind, archive=path.name, sizeBytes=path.stat().st_size))
    return path


def test_the_count_saved_on_the_screen_wins_over_the_environment(timer):
    now = datetime.now(timezone.utc)
    old = [archive(timer.folder, now - timedelta(days=n)) for n in range(1, 6)]
    for path in reversed(old):
        succeeded(timer.data, path)
    server_settings.save(timer.data, backup_schedule.KEEP, 3, "admin")
    done = timer.run(MV_BACKUP_KEEP="1")
    assert done.returncode == 0, done.stderr
    assert [path.exists() for path in old] == [True, True, False, False, False]
    server_settings.save(timer.data, backup_schedule.KEEP, None, "admin")
    assert timer.run(MV_BACKUP_KEEP="1").returncode == 0
    assert len(list(timer.folder.glob("*.tar.gz"))) == 1


@pytest.mark.parametrize("break_it,reason", [
    (lambda data: (data / "server-settings" / "backup-keep.json").write_text("{"), "서버 설정 파일의 내용을 확인할 수 없습니다"),
    (lambda data: server_settings.save(data, backup_schedule.KEEP, None, "admin"), "MV_BACKUP_KEEP에 1부터 9999까지"),
], ids=["unreadable setting", "invalid environment"])
def test_an_unknown_count_deletes_nothing_does_not_stop_the_service_and_says_why(timer, break_it, reason):
    old = [archive(timer.folder, datetime.now(timezone.utc) - timedelta(days=n)) for n in range(1, 6)]
    server_settings.save(timer.data, backup_schedule.KEEP, 2, "admin")
    break_it(timer.data)
    done = timer.run(MV_BACKUP_KEEP="many", UNIT_STATE="active")
    assert done.returncode != 0 and reason in done.stderr
    assert all(path.exists() for path in old) and timer.log.read_text() == ""
    at, told = backup_schedule.failure(timer.data)
    assert at and reason in told


def test_a_backup_that_cannot_fit_does_not_stop_the_service(timer):
    success(timer.data, datetime.now(timezone.utc) - timedelta(days=1), sizeBytes=2**62)
    done = timer.run(UNIT_STATE="active")
    assert done.returncode != 0 and timer.log.read_text() == ""
    assert "서비스를 멈추지 않고 백업을 취소했습니다" in backup_schedule.failure(timer.data)[1]
    assert not list(timer.folder.iterdir())


def test_a_full_disk_during_the_backup_keeps_the_old_ones_and_records_the_reason(timer):
    old = archive(timer.folder, datetime.now(timezone.utc) - timedelta(days=1))
    # sitecustomize makes the archive writer meet a full disk after the service has stopped.
    timer.hook(
        "import errno, tarfile\n"
        "def full(*a, **k): raise OSError(errno.ENOSPC, 'No space left on device')\n"
        "tarfile.TarFile.add = tarfile.TarFile.addfile = full\n")
    done = timer.run(UNIT_STATE="active")
    assert done.returncode != 0
    assert [path for path in timer.folder.iterdir()] == [old], "no partial archive, no rotation"
    assert "No space left on device" in backup_schedule.failure(timer.data)[1]
    calls = timer.log.read_text().splitlines()
    assert [line.split()[1] for line in calls if line.split()[1] in ("stop", "start")] == ["stop", "start"]
    assert team_restore.backup_history(timer.data)[0]["result"] == "failed"
    timer.hook()  # The next run has room again.
    assert timer.run().returncode == 0 and backup_schedule.failure(timer.data) == (None, None)


def test_the_backup_just_made_survives_a_clock_that_was_set_back(timer):
    now = datetime.now(timezone.utc)
    future = [archive(timer.folder, now + timedelta(days=n)) for n in range(1, 4)]
    past = [archive(timer.folder, now - timedelta(days=n)) for n in range(1, 4)]
    for path in (*future, *past[::-1]):   # those of the clock that ran ahead were made first
        succeeded(timer.data, path)
    done = timer.run(MV_BACKUP_KEEP="3")
    assert done.returncode == 0, done.stderr
    left = {path.name for path in timer.folder.glob("*.tar.gz")}
    made = team_restore.backup_history(timer.data)[0]["archive"]
    assert made in left and len(left) == 3
    assert {past[0].name, past[1].name} < left and not left & {path.name for path in future}


def test_the_clock_set_forward_does_not_delete_more_than_the_count(tmp_path):
    folder = tmp_path / "backups" / "scheduled"
    folder.mkdir(parents=True)
    names = [f"202012{day:02}T030000000000000Z.tar.gz" for day in range(10, 20)]
    for name in names + ["notes.txt", "20201220T03.tar.gz"]:
        (folder / name).touch()
    for name in names:
        succeeded(tmp_path, folder / name)
    assert backup_rotation.success_order(tmp_path, None) == names[::-1]
    assert [path.name for path in backup_schedule.rotate(tmp_path, 8, None)] == names[1::-1]


def test_two_runs_at_once_make_one_backup(timer):
    """Two servers, or the timer and an administrator, each believing it is their turn."""
    timer.hook(
        "import tarfile, time\nadd = tarfile.TarFile.add\n"
        "def slowly(*a, **k):\n    time.sleep(1)\n    return add(*a, **k)\ntarfile.TarFile.add = slowly\n")
    both = [subprocess.Popen([str(REPO / "deploy" / "backup-scheduled")], env=timer.env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True) for _ in range(2)]
    ended = [(child.communicate(timeout=180)[1], child.returncode) for child in both]
    assert sorted(code != 0 for _, code in ended) == [False, True], ended
    assert "예약 백업 또는 업그레이드가 진행 중입니다" in next(text for text, code in ended if code)
    assert len(list(timer.folder.glob("*.tar.gz"))) == 1
    assert backup_schedule.failure(timer.data) == (None, None), "the run that succeeded clears the refusal"


def test_a_backup_ended_by_a_shutdown_says_so_and_the_next_one_succeeds(timer):
    timer.hook(
        "import tarfile, time, pathlib, os\nadd = tarfile.TarFile.add\n"
        "def slowly(*a, **k):\n    pathlib.Path(os.environ['STARTED']).touch()\n    time.sleep(30)\n    return add(*a, **k)\n"
        "tarfile.TarFile.add = slowly\n")
    started = timer.data.parent / "started"
    old = archive(timer.folder, datetime.now(timezone.utc) - timedelta(days=1))
    # systemd ends the whole control group of the unit; a session of its own is the same here.
    child = subprocess.Popen([str(REPO / "deploy" / "backup-scheduled")], start_new_session=True, stderr=subprocess.PIPE,
                             env={**timer.env, "STARTED": str(started)}, text=True)
    for _ in range(600):
        if started.exists():
            break
        time.sleep(.05)
    os.killpg(child.pid, signal.SIGTERM)
    child.communicate(timeout=60)
    # Like systemd, start the next run only when every process of this one is gone.
    with pytest.raises(ProcessLookupError):
        for _ in range(600):
            os.killpg(child.pid, 0)
            time.sleep(.05)
    assert child.returncode != 0 and started.exists()
    assert [path.name for path in timer.folder.iterdir()] == [old.name]
    assert backup_schedule.failure(timer.data)[1]
    timer.hook()
    assert timer.run().returncode == 0
    assert len(list(timer.folder.glob("*.tar.gz"))) == 2 and backup_schedule.failure(timer.data) == (None, None)


def test_the_record_names_who_started_a_backup_and_a_stale_request_does_not_count(timer):
    backup_schedule.request(timer.data, "admin")
    assert timer.run().returncode == 0 and timer.run().returncode == 0
    newest, first = team_restore.backup_history(timer.data)
    assert first["requestedBy"] == "admin" and "requestedBy" not in newest
    assert first["kind"] == "scheduled" and first["contentBytes"] >= 4096
    team_restore.write_json(timer.data / "backups" / backup_schedule.REQUEST,
                            dict(at=(datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(), by="admin"))
    assert timer.run().returncode == 0
    assert "requestedBy" not in team_restore.backup_history(timer.data)[0]
    assert not (timer.data / "backups" / backup_schedule.REQUEST).exists()


# ---------- a backup now ----------

ACTIONS = [("POST", "/api/v2/server/backups/start", dict(password=PASSWORD)),
           ("PUT", "/api/v2/server/backups/keep", dict(password=PASSWORD, count=3)),
           ("POST", "/api/v2/server/backups/drill", dict(password=PASSWORD)),
           ("PUT", "/api/v2/server/copy-retention", dict(password=PASSWORD, days=30))]


@pytest.mark.parametrize("method,path,body", ACTIONS)
def test_each_action_needs_the_administrator_and_the_password(server, units, method, path, body):
    app, admin, data = server
    member = signed_in(app, "member")
    used(admin)
    before = tree(data, without=("accounts",))
    assert member.request(method, path, json=body).status_code == 403
    wrong = admin.request(method, path, json=dict(body, password="not the password"))
    assert (wrong.status_code, wrong.json()["code"]) == (403, "reauthentication_failed")
    assert admin.request(method, path, json={k: v for k, v in body.items() if k != "password"}).status_code == 422
    assert units.calls == [] and tree(data, without=("accounts",)) == before


@pytest.mark.parametrize("method,path", [("GET", "/api/v2/server/backups/controls"), ("DELETE", "/api/v2/server/backups/drill"),
                                         ("GET", "/api/v2/server/copy-retention"), ("GET", "/api/v2/server/upgrade-readiness"),
                                         ("POST", "/api/v2/server/upgrade-readiness/check")])
def test_the_rest_is_for_administrators_too(server, method, path):
    app, _, _ = server
    assert signed_in(app, "member").request(method, path).status_code == 403


def test_starting_a_backup_starts_the_unit_of_the_timer_and_is_audited(server, units):
    app, admin, data = server
    answer = admin.post("/api/v2/server/backups/start", json=dict(password=PASSWORD))
    assert answer.status_code == 202, answer.text
    assert units.calls == [("start", "--no-block", "--", "modu-team-backup.service")]
    assert audited(app, "server.backup.start")[-1][0] == "allowed"
    assert json.loads((data / "backups" / "requested.json").read_text())["by"] == "admin"
    assert not (data / "backups" / "history.json").exists(), "the server makes no backup itself"
    # A second server or a second click meanwhile.
    units.text = shown(data, service="activating")
    again = admin.post("/api/v2/server/backups/start", json=dict(password=PASSWORD))
    assert (again.status_code, again.json()["code"]) == (409, "backup_running")
    assert len(units.calls) == 1 and audited(app, "server.backup.start")[-1] == ("denied", dict(reason="backup_running"))


def test_systemd_refusing_the_start_is_shown_and_leaves_no_request(server, units):
    app, admin, data = server
    units.refuse = "Unit modu-team-backup.service is masked."
    answer = admin.post("/api/v2/server/backups/start", json=dict(password=PASSWORD))
    assert answer.status_code == 502 and "masked" in answer.json()["message"]
    assert not (data / "backups" / "requested.json").exists()
    assert [decision for decision, _ in audited(app, "server.backup.start")] == ["allowed", "failed"]


def test_what_keeps_a_backup_from_starting(server, units, monkeypatch):
    _, admin, data = server

    def blocked():
        found = admin.get("/api/v2/server/backups/controls").json()["start"]["blockedBy"]
        answer = admin.post("/api/v2/server/backups/start", json=dict(password=PASSWORD))
        assert (answer.status_code, answer.json()["code"]) == (409, found)
        return found

    units.text = shown(data, pid=1)
    assert blocked() == "not_the_service"
    units.text = ""
    assert blocked() == "schedule_unknown"
    units.text = shown(data)
    (data / "backups").mkdir(exist_ok=True)
    # The lock of deploy/upgrade and deploy/backup, held by another process.
    holder = subprocess.Popen(["flock", str(data / "backups" / "upgrade.lock"), "sh", "-c", "echo held; read x"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline() == "held\n"
        assert blocked() == "maintenance_running"
        free = subprocess.run(["flock", "-n", str(data / "backups" / "upgrade.lock"), "true"]).returncode
        assert free == 1, "asking does not take the lock away"
    finally:
        holder.communicate("\n", timeout=10)
    archive(data / "backups" / "scheduled", datetime.now(timezone.utc), b"x" * 500)
    monkeypatch.setattr(disk_space, "capacity", lambda path: (10000, 509, 10))
    assert blocked() == "disk_nearly_full"
    assert units.calls == []


def test_a_running_training_has_to_be_accepted_first(server, units):
    from backend.engine.job_store import ledger

    app, admin, _ = server
    store, context = ledger(), dict(workspace_id="w", project_id="p", actor_id="a", mode="team")
    for kind in ("training", "inspection"):
        job = store.submit(context, "p", kind, {})
        store.begin_attempt(job.id, job.revision, "test", None, None)
    waiting = store.submit(context, "p", "training", dict(waiting=True))
    store.enqueue(waiting.id, waiting.revision)
    view = admin.get("/api/v2/server/backups/controls").json()["start"]
    assert view["blockedBy"] is None and view["runningWork"] == dict(training=1, inspections=1, other=0)
    refused = admin.post("/api/v2/server/backups/start", json=dict(password=PASSWORD))
    assert (refused.status_code, refused.json()["code"]) == (409, "work_running") and units.calls == []
    assert admin.post("/api/v2/server/backups/start", json=dict(password=PASSWORD, acceptInterruption=True)).status_code == 202
    assert audited(app, "server.backup.start")[-1] == ("allowed", dict(training=1, inspections=1, other=0))


# ---------- how many are kept ----------

def test_the_number_of_backups_is_saved_cleared_and_audited(server, units):
    app, admin, data = server
    units.text = shown(data, keep="MV_BACKUP_KEEP=5")
    assert admin.get("/api/v2/server/backups/controls").json()["keep"] | {} == dict(
        count=5, source="environment", environmentCount=5, savedAt=None, savedBy=None, error=None, changeable=True)
    saved = admin.put("/api/v2/server/backups/keep", json=dict(password=PASSWORD, count=14)).json()["keep"]
    assert (saved["count"], saved["source"], saved["environmentCount"], saved["savedBy"]) == (14, "saved", 5, "admin")
    assert audited(app, "server.backup.keep")[-1] == ("allowed", dict(previous=5, count=14, saved=True))
    for wrong in (0, 10000, -1, "7", 2.5, True):
        assert admin.put("/api/v2/server/backups/keep", json=dict(password=PASSWORD, count=wrong)).status_code == 422
    cleared = admin.put("/api/v2/server/backups/keep", json=dict(password=PASSWORD, count=None)).json()["keep"]
    assert (cleared["count"], cleared["source"]) == (5, "environment")
    units.text = shown(data, load="not-found")
    refused = admin.put("/api/v2/server/backups/keep", json=dict(password=PASSWORD, count=3))
    assert (refused.status_code, refused.json()["code"]) == (409, "no_schedule")


def test_a_full_disk_keeps_the_previous_setting(tmp_path, monkeypatch):
    server_settings.save(tmp_path, backup_schedule.KEEP, 9, "admin")

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(server_settings.os, "fsync", full)
    with pytest.raises(OSError):
        server_settings.save(tmp_path, backup_schedule.KEEP, 2, "admin")
    assert server_settings.load(tmp_path, backup_schedule.KEEP)["value"] == 9
    assert [path.name for path in (tmp_path / "server-settings").iterdir()] == ["backup-keep.json"]


@pytest.mark.parametrize("content", ["", "{", "[]", '{"value":0,"at":"","by":""}', '{"value":true,"at":"","by":""}', "[" * 5000])
def test_a_damaged_setting_is_an_error_and_never_the_default(tmp_path, content):
    (tmp_path / "server-settings").mkdir()
    (tmp_path / "server-settings" / "backup-keep.json").write_text(content)
    with pytest.raises(server_settings.SettingUnreadable):
        server_settings.load(tmp_path, backup_schedule.KEEP)


# ---------- the restore drill ----------

def finished(client, seconds=600):
    """The drill gives way to every other process, so on a busy machine it takes minutes."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        drill = client.get("/api/v2/server/backups/controls").json()["drill"]
        if drill and drill["state"] != "running":
            return drill
        time.sleep(.1)
    data = Path(client.app.state.project_dir).parent
    logs = [path.read_text(errors="replace")[-2000:] for path in data.glob("tmp/backup-drill/*/output.log")]
    raise AssertionError(f"the drill did not end: {logs}")


def backed_up(data, name="20261221T030000000000000Z.tar.gz", kind="scheduled"):
    folder = data / "backups" / ("scheduled" if kind == "scheduled" else "")
    folder.mkdir(parents=True, exist_ok=True)
    (data / "projects").mkdir(exist_ok=True)
    # The installed backup runs after the service stops. These tests keep it alive to check
    # the drill afterwards, so finish queued writes and exclude an overlapping retention sweep.
    from backend.api.v2 import carried, evaluation_newness, line_originals
    assert carried.idle(30)
    assert line_originals.drain(30)
    evaluation_newness.drain()
    with line_originals._disk:
        team_restore.backup(data, folder / name, kind)
    return folder / name


def test_the_drill_restores_the_newest_backup_compares_it_and_leaves_the_live_folder_alone(server):
    app, admin, data = server
    project = with_photo(admin)
    used(admin)
    made = backed_up(data)
    before = tree(data, without=("backups", "tmp", "accounts"))
    kept = tree(data / "backups", without=("last-drill.json",))
    assert admin.post("/api/v2/server/backups/drill", json=dict(password=PASSWORD)).status_code == 202
    assert admin.get(f"/api/v2/projects/{project}").status_code == 200, "the server keeps serving"
    drill = finished(admin)
    assert drill["state"] == "succeeded", drill
    assert (drill["archive"], drill["latest"], drill["projects"], drill["photos"]) == (made.name, True, 1, 1)
    assert drill["photosVerified"] and drill["recordCompared"] and drill["by"] == "admin"
    # Rules that act on a restored folder (interrupted jobs, ended sign-ins, distrusted copies) reached the scratch
    # folder only: every file of the live folder has its old content and time, and the administrator is signed in.
    assert tree(data, without=("backups", "tmp", "accounts")) == before
    assert tree(data / "backups", without=("last-drill.json",)) == kept
    assert not list((data / "tmp").glob("backup-drill*"))
    assert admin.get("/api/session/me").status_code == 200
    assert audited(app, "server.backup.drill")[-1][0] == "allowed"


def test_the_drill_does_not_need_the_live_folder(server, tmp_path):
    """It passes with the live folder gone: nothing it reports can come from there."""
    _, admin, data = server
    with_photo(admin)
    made = backed_up(data)
    record = team_restore.backup_history(data)[0]
    away, elsewhere = data.with_name("moved away"), tmp_path / "elsewhere"
    moved = shutil.copy2(made, tmp_path / made.name)
    elsewhere.mkdir()
    data.rename(away)
    try:
        drill = backup_drill.Drill(elsewhere, lambda path: (0, 2**60, 0))
        result = drill._attempt(elsewhere / "scratch", Path(moved), record, None, 0)
        assert result["state"] == "succeeded" and result["photos"] == 1, result
        assert not data.exists(), "and it did not create one"
    finally:
        away.rename(data)


def test_a_project_whose_settings_cannot_be_read_refuses_the_whole_restore(server, tmp_path):
    """Settings and decision records come back together or not at all; the drill shows the same reason."""
    import io
    import tarfile

    _, admin, data = server
    with_photo(admin)
    damaged = tmp_path / "damaged.tar.gz"
    with tarfile.open(backed_up(data)) as source, tarfile.open(damaged, "w:gz") as target:
        for member in source:
            content = source.extractfile(member) if member.isfile() else None
            if member.name.endswith("/v2/catalog.sqlite"):
                content = io.BytesIO(b"\0" * member.size)
            elif member.name == team_restore.MANIFEST:  # it was unreadable when the backup was made, not changed after
                manifest = json.load(content)
                store, = (name for name in manifest["stores"] if name.endswith("/v2/catalog.sqlite"))
                manifest["stores"][store] = hashlib.sha256(b"\0" * source.getmember(store).size).hexdigest()
                content = io.BytesIO(json.dumps(manifest).encode())
                member.size = len(content.getvalue())
            target.addfile(member, content)
    folder, = data.glob("projects/*-????????")
    reason = f"재확인 필요 · 프로젝트 {folder.name[-8:]} · 저장소를 읽을 수 없습니다 · v2/catalog.sqlite"
    restored = tmp_path / "restored"
    with pytest.raises(ValueError, match=reason):
        team_restore.restore(restored, damaged)
    assert not restored.exists()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = backup_drill.Drill(elsewhere, lambda path: (0, 2**60, 0))._attempt(elsewhere / "scratch", damaged, None, None, 0)
    assert result["state"] == "failed" and result["error"] == reason, result


def test_the_drill_process_gets_nothing_of_the_servers_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("MV_DATA", "/live")
    monkeypatch.setenv("MODU_SMTP_PASSWORD_FILE", "/live/secret")
    given = backup_drill.environment(tmp_path / "scratch")
    assert "MV_DATA" not in given and "MODU_SMTP_PASSWORD_FILE" not in given
    assert all(value.startswith(str(tmp_path / "scratch")) for name, value in given.items()
               if name.endswith(("_DIR", "_HOME", "HOME", "TMPDIR")))


def test_a_damaged_backup_fails_the_drill_with_a_reason(server):
    _, admin, data = server
    with_photo(admin)
    made = backed_up(data)
    content = bytearray(made.read_bytes())
    content[len(content) // 2] ^= 0xFF
    made.write_bytes(content)
    admin.post("/api/v2/server/backups/drill", json=dict(password=PASSWORD))
    drill = finished(admin)
    assert drill["state"] == "failed" and drill["error"]
    assert str(data) not in drill["error"] and not list((data / "tmp").glob("backup-drill*"))


def test_a_record_that_claims_more_than_the_backup_holds_fails_the_drill():
    result = dict(state="succeeded", projects=1, photos=1, models=0, decisions=0)
    assert backup_drill.compare(result, dict(photos=1, projects=1))["state"] == "succeeded"
    wrong = backup_drill.compare(result, dict(photos=350, projects=1))
    assert wrong["state"] == "failed" and "사진 기록 350, 복원 1" in wrong["error"]


def test_no_backup_and_no_space_refuse_the_drill(server, monkeypatch):
    from backend.api.v2 import lifecycle

    app, admin, data = server
    answer = admin.post("/api/v2/server/backups/drill", json=dict(password=PASSWORD))
    assert (answer.status_code, answer.json()["code"]) == (409, "no_backup")
    backed_up(data)
    monkeypatch.setattr(lifecycle, "capacity", lambda path: (10**9, 1100, 1000))
    answer = admin.post("/api/v2/server/backups/drill", json=dict(password=PASSWORD))
    assert (answer.status_code, answer.json()["code"]) == (507, "disk_nearly_full")
    assert [details["reason"] for _, details in audited(app, "server.backup.drill")] == ["no_backup", "disk_nearly_full"]
    assert not (data / "tmp" / "backup-drill").exists()


def slow_drill(monkeypatch):
    """A child that never ends by itself, in place of the restore."""
    real = subprocess.Popen
    monkeypatch.setattr(backup_drill.subprocess, "Popen",
                        lambda command, **options: real(["sleep", "300"], **options))


@pytest.mark.parametrize("end,state", [("cancel", "cancelled"), ("space", "failed"), ("stop", "interrupted")])
def test_a_drill_ends_early_and_the_server_keeps_its_space(tmp_path, monkeypatch, end, state):
    slow_drill(monkeypatch)
    backed_up(tmp_path)
    free = [2**60]
    drill = backup_drill.Drill(tmp_path, lambda path: (2**61, free[0], 1000))
    _, thread = drill.start("admin")
    with pytest.raises(backup_drill.DrillRefused):
        drill.start("admin")
    if end == "cancel":
        drill.cancel()
    elif end == "space":
        free[0] = 999
    else:
        drill.stop.set()
    thread.join(10)
    assert not thread.is_alive() and drill.record()["state"] == state
    if end == "stop":  # the server is on its way out: the next start removes what is left
        assert (tmp_path / "tmp" / "backup-drill").exists()
        backup_drill.Drill(tmp_path, lambda path: (2**61, 2**60, 0)).recover().join(10)
    assert not list((tmp_path / "tmp").glob("backup-drill*"))


@pytest.mark.parametrize("stored", [True, False])
@pytest.mark.parametrize("work", ["drill", "check"])
def test_a_result_is_told_once_its_record_stands_and_also_when_it_cannot_be_written(tmp_path, monkeypatch, work, stored):
    backed_up(tmp_path)
    if work == "drill":
        module, job = backup_drill, backup_drill.Drill(tmp_path, lambda path: (2**61, 2**60, 0))
        monkeypatch.setattr(job, "_attempt", lambda *_: dict(state="succeeded"))
        start = lambda: job.start("admin")[1]
    else:
        module, job = upgrade_readiness, upgrade_readiness.Check(tmp_path)
        monkeypatch.setattr(upgrade_readiness, "run_check", lambda *_: dict(state="ready", lines=[]))
        start = lambda: job.start("admin", "a" * 40)
    write, reached, go_on = module._write_record, threading.Event(), threading.Event()

    def held(root, row):
        if row["state"] == "running":
            return write(root, row)
        reached.set()
        assert go_on.wait(30)
        if not stored:
            raise OSError("no space left on the device")
        write(root, row)

    monkeypatch.setattr(module, "_write_record", held)
    thread = start()
    assert reached.wait(30) and job.record()["state"] == "running"
    go_on.set()
    thread.join(30)
    assert not thread.is_alive() and job.record()["state"] in ("succeeded", "ready")


def test_a_drill_cut_by_a_restart_is_marked_and_removed(tmp_path):
    scratch = tmp_path / "tmp" / "backup-drill" / "abc" / "data"
    scratch.mkdir(parents=True)
    (scratch / "photo").write_bytes(b"x")
    scratch.chmod(0o500)  # a restored folder can be read-only
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "kept").write_text("kept")
    (scratch.parent / "link").symlink_to(outside)
    (tmp_path / "backups").mkdir()
    team_restore.write_json(tmp_path / "backups" / "last-drill.json", dict(state="running", startedAt="2026-12-22T00:00:00+00:00",
                                                                          archive="a.tar.gz"))
    drill = backup_drill.Drill(tmp_path, lambda path: (1, 1, 0))
    drill.recover().join(10)
    assert drill.record()["state"] == "interrupted" and not list((tmp_path / "tmp").iterdir())
    assert (outside / "kept").read_text() == "kept"


def test_a_backup_made_during_a_drill_does_not_hold_the_scratch_folder(tmp_path):
    import tarfile

    (tmp_path / "tmp" / "backup-drill" / "abc").mkdir(parents=True)
    (tmp_path / "tmp" / "backup-drill" / "abc" / "copy").write_bytes(b"x")
    with tarfile.open(backed_up(tmp_path)) as tar:
        assert not [name for name in tar.getnames() if name.startswith("tmp")]


# ---------- retention of output copies ----------

def test_the_saved_period_wins_over_the_environment_and_can_be_cleared(server, monkeypatch):
    from backend.api.v2 import inspection_retention

    app, admin, data = server
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "30")
    assert admin.get("/api/v2/server/copy-retention").json()["days"] == 30
    saved = admin.put("/api/v2/server/copy-retention", json=dict(password=PASSWORD, days=90)).json()
    assert (saved["days"], saved["source"], saved["environmentDays"], saved["savedBy"]) == (90, "saved", 30, "admin")
    assert inspection_retention.rule(data).days == 90, "copies made from now on follow it, without a restart"
    assert audited(app, "server.copy_retention")[-1] == (
        "allowed", dict(previous=30, days=90, saved=True, includedCopies=None))
    off = admin.put("/api/v2/server/copy-retention", json=dict(password=PASSWORD, days=0)).json()
    assert off["days"] == 0 and inspection_retention.rule(data).days == 0
    cleared = admin.put("/api/v2/server/copy-retention", json=dict(password=PASSWORD, days=None)).json()
    assert (cleared["days"], cleared["source"]) == (30, "environment")
    # The period of the environment is in force again from now on, not from the first time the server met it.
    assert abs(inspection_retention.rule(data).after - time.time()) < 60
    (data / "server-settings" / "copy-retention-days.json").write_text("{")
    assert inspection_retention.rule(data).days == 0, "nothing is deleted while the saved period is unknown"
    assert not inspection_retention.rule(data).covers(time.time())
    assert admin.get("/api/v2/server/copy-retention").json()["error"]
    app.state.core.state.inspection_shutdown.set()


# A period applies to the copies written after it was set. The copies that are there join it only when the
# administrator says so and names how many they are; the choice is recorded.

@pytest.fixture
def copied(server, monkeypatch, tmp_path):
    """Registered output folder with two recorded copies (40 days old, a day old) and a file without a record."""
    from backend.api.v2 import copy_records, inspection_folders, inspection_retention

    app, admin, data = server
    output = tmp_path / "share" / "output"
    (output / "합격").mkdir(parents=True)
    old, new, plain = (output / "합격" / f"{n * 32}-1.png" for n in "abc")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    request = SimpleNamespace(app=app.state.core, state=SimpleNamespace())
    row = dict(id="x", name="보관", input=None, output=str(output))
    with inspection_folders.registry(request) as db:
        db.execute("insert into folders(id,name,output,legacy) values('x','보관',?,0)", (str(output),))

    def record(path, at):
        """The server wrote this file at that time."""
        info, fd = path.stat(), os.open(output, os.O_RDONLY)
        try:
            copy_records.Output(request, "보관", output, fd).wrote([(str(path.relative_to(output)), copy_records.Written(
                info.st_size, info.st_mtime_ns, info.st_ino, hashlib.sha256(path.read_bytes()).hexdigest(), at))])
        finally:
            os.close(fd)

    for path, days in ((old, 40), (new, 1), (plain, None)):
        path.write_bytes(b"x")
        if days:
            record(path, time.time() - days * 86400)

    def swept():
        """What the hourly check does now."""
        inspection_retention.check(request, data, row, [], inspection_retention.rule(data))
        return [path.exists() for path in (old, new, plain)]

    yield SimpleNamespace(request=request, row=row, output=output, old=old, new=new, plain=plain, swept=swept, data=data, record=record,
                          save=lambda **body: admin.put("/api/v2/server/copy-retention",
                                                        json=dict(password=PASSWORD, **body)),
                          view=lambda: admin.get("/api/v2/server/copy-retention").json(),
                          log=lambda: audited(app, "server.copy_retention")[-1])
    app.state.core.state.inspection_shutdown.set()


def test_a_period_leaves_the_copies_that_were_there_unless_they_are_included(copied):
    seen = copied.view()
    assert (seen["existingCopies"], seen["uncoveredCopies"], seen["countError"]) == (2, 2, None)
    # An answer is needed while there are some, and an old caller that does not know the question gets no default.
    refused = copied.save(days=30)
    assert (refused.status_code, refused.json()["code"]) == (409, "earlier_copies_undecided")
    assert "2장" in refused.json()["message"] and copied.log() == ("denied", dict(reason="earlier_copies_undecided"))
    assert not (copied.data / "server-settings").exists()

    kept = copied.save(days=30, includeEarlier=False).json()
    assert kept["days"] == 30 and kept["appliesAfter"] and kept["includedCopies"] is None
    assert (kept["existingCopies"], kept["uncoveredCopies"]) == (2, 2)
    assert copied.log() == ("allowed", dict(previous=0, days=30, saved=True, includedCopies=None))
    assert copied.swept() == [True, True, True], "the expired copy was there before the period"

    # The same period again changes nothing, so it asks nothing. The copies can join it later.
    assert copied.save(days=30).json()["appliesAfter"] == kept["appliesAfter"]
    joined = copied.save(days=30, includeEarlier=True, earlierCopies=2, countedAt=copied.view()["countedAt"])
    assert joined.status_code == 200, joined.text
    assert (joined.json()["appliesAfter"], joined.json()["includedCopies"], joined.json()["uncoveredCopies"]) == (None, 2, 0)
    assert copied.log() == ("allowed", dict(previous=30, days=30, saved=True, includedCopies=2))
    assert copied.swept() == [False, True, True]
    assert copied.save(days=30).json()["includedCopies"] == 2, "saved again, the choice stays"


@pytest.mark.parametrize("answer,code", [
    (dict(includeEarlier=True), "earlier_copies_changed"),
    (dict(includeEarlier=True, earlierCopies=1), "earlier_copies_changed"),
    (dict(includeEarlier=True, earlierCopies=2, countedAt="2026-01-01T00:00:00Z"), "earlier_copies_changed"),
    (dict(includeEarlier=True, earlierCopies=2, countedAt="2999-01-01T00:00:00Z"), "earlier_copies_changed"),
])
def test_the_confirmation_names_the_number_that_is_there(copied, answer, code):
    refused = copied.save(days=30, **answer)
    assert (refused.status_code, refused.json()["code"]) == (409, code)
    assert not (copied.data / "server-settings").exists() and copied.swept() == [True, True, True]


def test_a_copy_made_after_the_count_does_not_undo_the_confirmation(copied):
    seen = copied.view()
    copied.record(copied.plain, time.time() + 1)  # a live inspection goes on writing
    assert copied.save(days=30, includeEarlier=True, earlierCopies=2, countedAt=seen["countedAt"]).status_code == 200


def test_copies_that_cannot_all_be_counted_cannot_be_included(copied, monkeypatch):
    from backend.api.v2 import inspection_retention

    monkeypatch.setattr(inspection_retention, "COUNT_SECONDS", -1)
    seen = copied.view()
    assert seen["existingCopies"] is None and seen["uncoveredCopies"] is None and seen["countError"]
    refused = copied.save(days=30, includeEarlier=True, earlierCopies=0)
    assert (refused.status_code, refused.json()["code"]) == (409, "earlier_copies_unknown")
    assert copied.save(days=30).json()["code"] == "earlier_copies_undecided", "an unknown number is not zero"
    assert copied.save(days=30, includeEarlier=False).status_code == 200


def test_a_changed_period_asks_again_and_covers_only_what_is_written_from_then_on(copied):
    first = copied.save(days=90, includeEarlier=True, earlierCopies=2).json()
    assert first["includedCopies"] == 2
    assert copied.save(days=30).json()["code"] == "earlier_copies_undecided", "a shorter period is a new one"
    assert copied.view()["days"] == 90
    assert copied.save(days=30, includeEarlier=False).json()["uncoveredCopies"] == 2
    assert copied.swept() == [True, True, True]


def test_a_period_of_the_environment_covers_what_is_written_after_the_first_start_with_it(copied, server, monkeypatch):
    from backend.api.v2 import inspection_retention

    app = server[0].state.core
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "30")
    unknown = copied.view()
    assert (unknown["days"], unknown["appliesAfter"], unknown["includedCopies"]) == (30, None, None)
    assert copied.swept() == [True, True, True], "since when it is in force is not known yet"
    inspection_retention.note_environment(copied.data)
    noted = copied.view()["appliesAfter"]
    assert noted and copied.swept() == [True, True, True]
    inspection_retention.start(app)
    assert copied.view()["appliesAfter"] == noted, "a restart is no new period"
    copied.record(copied.new, time.time() - 31 * 86400)
    server_settings.save(copied.data, inspection_retention.ENVIRONMENT, 30, "", after=time.time() - 35 * 86400)
    assert copied.swept() == [True, False, True], "written after the period began, and expired"
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "20")
    assert copied.swept()[0] and copied.view()["appliesAfter"] is None
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0")
    inspection_retention.note_environment(copied.data)
    assert server_settings.load(copied.data, inspection_retention.ENVIRONMENT) is None


@pytest.mark.parametrize("period", ["saved", "of the environment"])
def test_a_restore_deletes_no_copy_by_its_period_until_the_period_is_saved_again(copied, monkeypatch, tmp_path, period):
    """The backup is older than the decision to keep the copies longer."""
    from backend.api.v2 import copy_records, inspection_retention

    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "30")
    if period == "saved":
        server_settings.save(copied.data, inspection_retention.SETTING, 30, "admin", after=0)
    else:
        server_settings.save(copied.data, inspection_retention.ENVIRONMENT, 30, "", after=0)
    archive, restored = tmp_path / "b.tar.gz", tmp_path / "restored"
    team_restore.backup(copied.data, archive)
    assert copied.save(days=90, includeEarlier=False).status_code == 200
    team_restore.restore(restored, archive)
    inspection_retention.note_environment(restored)  # the restored server starts
    found = inspection_retention.rule(restored)
    assert (found.days, found.since) == (30, math.inf)
    body = inspection_retention.check(copied.request, restored, copied.row, [], found)
    assert body["removed"] == 0 and body["left"] == {"before_period": 2}
    assert "보관 기한을 다시 저장하십시오" in body["error"] and copied.old.exists()

    # The screen of a server in this state: the period saved again counts as a new one (ruling on retention).
    server_settings.save(copied.data, inspection_retention.SETTING, 30, "admin", after=0)
    inspection_retention.ask_again(copied.data)
    assert copied.swept() == [True, True, True] and copied.view()["appliesAfter"] is None
    assert copied.save(days=30).json()["code"] == "earlier_copies_undecided"
    days = 30 if period == "saved" else None
    again = copied.save(days=days, includeEarlier=False).json()
    assert again["days"] == 30 and again["appliesAfter"] and again["uncoveredCopies"] == 2
    assert not inspection_retention.rule(copied.data).unknown and copied.swept() == [True, True, True]
    assert copied.save(days=days, includeEarlier=True, earlierCopies=2,
                       countedAt=copied.view()["countedAt"]).status_code == 200
    assert copied.swept() == [False, True, True]
    assert copy_records.FILE in {path.name for path in restored.iterdir()}


def test_a_period_saved_on_the_running_server_deletes_expired_copies(copied):
    assert copied.save(days=30, includeEarlier=True, earlierCopies=2).status_code == 200
    for _ in range(100):
        if not copied.old.exists():
            break
        time.sleep(.05)
    assert not copied.old.exists() and copied.new.exists() and copied.plain.exists()


def test_a_server_that_deletes_no_copies_refuses_the_period(server, monkeypatch):
    from backend.api.v2 import server_care

    _, admin, data = server
    monkeypatch.setattr(server_care, "os", SimpleNamespace(name="nt", environ=os.environ))
    answer = admin.put("/api/v2/server/copy-retention", json=dict(password=PASSWORD, days=30))
    assert (answer.status_code, answer.json()["code"]) == (409, "copy_retention_unavailable")
    assert not (data / "server-settings").exists()
    assert admin.put("/api/v2/server/copy-retention", json=dict(password=PASSWORD, days=0)).status_code == 200


def test_the_restore_on_the_screen_asks_what_stays_out_before_anything_moves(tmp_path, monkeypatch):
    """The names come from the service environment, and its files are gone from the folder once it is set aside."""
    from backend import service_environment

    data, settings = tmp_path / "data", tmp_path / "env"
    (data / "settings").mkdir(parents=True)
    (data / "settings" / "mail").write_text("x")
    settings.write_text(f"MODU_SMTP_PASSWORD_FILE={data}/settings/mail\n")
    monkeypatch.setenv("MODU_SERVICE_ENV", str(settings))
    assert service_environment.left_out(data) == ["secrets", "settings/mail"]
    block = upgrade_readiness.restore_block(True)
    order = [block.index(step) for step in ("sha256sum", "left-out", "teamctl stop", "mv --", "deploy/restore", "teamctl start")]
    assert order == sorted(order)


# ---------- before an upgrade ----------

def test_the_readiness_page_shows_the_installation_and_changes_nothing(server, monkeypatch):
    _, admin, data = server
    monkeypatch.setattr(upgrade_readiness, "source", lambda: (True, "a" * 40, 2))
    monkeypatch.setenv("MV_RUNNING_REVISION", "b" * 40)
    used(admin)
    made = backed_up(data)
    archive = data / "backups" / "20261220T010203Z-0123456789ab-Abcdefgh.tar.gz"
    archive.write_bytes(b"x")
    before = tree(data, without=("accounts",))
    view = admin.get("/api/v2/server/upgrade-readiness").json()
    assert (view["checkout"], view["localChanges"], view["installedRevision"], view["runningRevision"]) == (
        True, 2, "a" * 40, "b" * 40)
    assert (view["rollbackPrevious"], view["rollbackArchive"]) == ("0123456789ab", archive.name)
    commands = view["commands"]
    assert f"export MV_BACKUP_NAME=scheduled/{made.name}\n" in commands["restore"]
    assert f"export MV_BACKUP_SHA256={team_restore.digest(made)}\n" in commands["restore"]
    assert commands["rollback"].endswith(upgrade_readiness.ROLLBACK) and f"export MV_DATA={data}\n" in commands["upgrade"]
    for text in filter(None, commands.values()):
        assert subprocess.run(["bash", "-n"], input=text, text=True, capture_output=True).returncode == 0, text
    assert tree(data, without=("accounts",)) == before


def test_the_rollback_on_the_screen_is_the_one_of_the_document():
    text = (REPO / "docs" / "deploy.md").read_text(encoding="utf-8")
    block, = [found for found in re.findall(r"```bash\n(.*?)```", text, re.S) if "--return" in found]
    assert block.endswith(upgrade_readiness.ROLLBACK)


def test_an_offline_bundle_gets_no_upgrade_command(tmp_path):
    found = upgrade_readiness.commands(tmp_path, False, None, None, False)
    assert "upgrade" not in found and "rollback" not in found and "inventory.py" in found["bundleCheck"]


def checked(client):
    until = time.monotonic() + 60
    while time.monotonic() < until:
        check = client.get("/api/v2/server/upgrade-readiness").json()["check"]
        if check and check["state"] != "running":
            return check
        time.sleep(.1)
    raise AssertionError("the check did not end")


def test_the_upgrade_check_runs_the_installed_release_and_changes_nothing(server):
    app, admin, data = server
    with_photo(admin)
    used(admin)
    before = tree(data, without=("backups", "tmp", "accounts"))
    assert admin.post("/api/v2/server/upgrade-readiness/check").status_code == 202
    check = checked(admin)
    assert (check["state"], check["needsAcknowledgement"], check["lines"], check["by"]) == ("succeeded", False, [], "admin")
    assert tree(data, without=("backups", "tmp", "accounts")) == before
    assert audited(app, "server.upgrade.check")[-1][0] == "allowed"


@pytest.mark.parametrize("script,expected", [
    ("print('업그레이드 시 운영 모델 지정 해제 예정 | p | m', file=sys.stderr); print('다시 실행하십시오.', file=sys.stderr); sys.exit(3)",
     dict(state="succeeded", needsAcknowledgement=True, lines=["업그레이드 시 운영 모델 지정 해제 예정 | p | m"], omitted=0)),
    ("raise SystemExit('읽을 수 없습니다')", dict(state="failed", error="읽을 수 없습니다", lines=[])),
])
def test_what_the_upgrade_check_answers(tmp_path, monkeypatch, script, expected):
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "team_upgrade_precheck.py").write_text("import sys\n" + script)
    monkeypatch.setattr(upgrade_readiness, "REPOSITORY", tmp_path)
    assert upgrade_readiness.run_check(tmp_path, threading.Event()) == expected


def test_the_acknowledgement_is_in_the_command_only_when_the_check_asked_for_it(tmp_path):
    for needed in (True, False):
        text = upgrade_readiness.commands(tmp_path, True, [], None, needed)["upgrade"]
        assert ("--ack-pretrained-removal" in text) == needed


# ---------- rights ----------

def test_the_unit_of_the_web_server_grants_what_it_granted_before():
    """The screen starts a backup by asking the service manager. The unit gets no new path and no new permission."""
    text = (REPO / "deploy" / "modu-team.service").read_text()
    granted = [line for line in text.splitlines() if re.match(r"(No|Protect|ReadWrite|Private|Restrict|Lock|Ambient|Cap|User|Supp)", line)]
    assert granted == [
        "NoNewPrivileges=yes", "PrivateUsers=yes", "ProtectSystem=strict", "ProtectHome=read-only",
        "ReadWritePaths=-%h/.local/share/modu-team", "PrivateTmp=yes",
        "ProtectKernelTunables=yes", "ProtectControlGroups=yes", "RestrictSUIDSGID=yes",
        "LockPersonality=yes", "RestrictRealtime=yes",
    ]
