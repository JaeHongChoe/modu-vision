import os

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import inspection, inspection_retention, lifecycle
from backend.api.v2.errors import ApiV2Error
from backend.team_restore import data_lock
from backend.tests.test_api_v2 import create, server
from backend.tests.test_team_server import team  # noqa: F401


def test_installation_backup_lock_is_exclusive(tmp_path):
    with data_lock(tmp_path):
        with pytest.raises(ValueError, match="실행 중"):
            with data_lock(tmp_path):
                pytest.fail("a second writer obtained the installation lock")
    with data_lock(tmp_path):
        pass


def test_initial_admin_retries_inside_the_installation_lock(tmp_path, monkeypatch):
    import sys
    from backend import team_server

    passwords = iter(["short", "a strong initial phrase"])
    def choose(prompt):
        assert "관리자 비밀번호" in prompt and "12자 이상" in prompt
        with pytest.raises(ValueError, match="실행 중"):
            with data_lock(tmp_path):
                pytest.fail("initial setup released the lock")
        return next(passwords)

    monkeypatch.setattr(sys, "argv", ["team-server", "init", "--data", str(tmp_path)])
    monkeypatch.setattr(team_server.getpass, "getpass", choose)
    original_mask = os.umask(0o077)
    try:
        team_server.main()
        team_server.main()
    finally:
        os.umask(original_mask)
    first, = team_server.AccountStore(tmp_path / "accounts" / "accounts.sqlite").users()
    assert first["administrator"] and not first["password_change_required"]


@pytest.mark.parametrize("eof, message", [(True, "받지 못했습니다"), (False, "세 번 거절")])
def test_first_admin_prompt_explains_how_to_retry(monkeypatch, eof, message):
    from backend import team_server

    def choose(_):
        if eof:
            raise EOFError
        return "short"

    monkeypatch.setattr(team_server.getpass, "getpass", choose)
    with pytest.raises(SystemExit, match=message + ".*설치를 다시 실행하십시오"):
        team_server.bootstrap_administrator(None, "admin")


def test_write_admission_and_home_warning(tmp_path, monkeypatch):
    from backend.main import create_app

    app = create_app(str(tmp_path / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    pid = create(api)
    monkeypatch.setattr(lifecycle, "capacity", lambda path: (1024, 1, 10))
    project = f"/api/v2/projects/{pid}"
    for method, path in (
        ("PATCH", "/photos/photo"),
        ("PUT", "/photos/photo/annotation"),
        ("PUT", "/photos/photo/mask"),
        ("POST", "/imports/reserve"),
        ("POST", "/imports"),
        ("POST", "/models/model/infer"),
        ("PUT", "/line-decisions/decision/confirmation"),
        ("POST", "/inspections/run/photos/1/decision"),
        ("PUT", "/inspections/run/photos/1/regions/0/decision"),
        ("DELETE", "/inspections/run/photos/1/decision"),
        ("POST", "/inspections/run/copy"),
    ):
        result = api.request(method, project + path)
        assert result.status_code == 507, (method, path, result.text)
        assert result.json()["message"] == lifecycle.DISK_MESSAGE
    assert api.post(project + "/photos/delete", json={"photoIds": []}).status_code != 507
    assert api.get("/api/v2/home").json()["storageWarning"] == {
        "message": lifecycle.DISK_MESSAGE, "freeBytes": 1, "minimumFreeBytes": 10,
    }


def test_today_storage_warning_is_visible_only_to_project_managers_and_admins(team, monkeypatch):
    from backend.tests.test_team_server import login

    app, api = team
    admin = login(api, "admin")
    project = api.post("/api/v2/projects", headers=admin, json={"name": "Storage"}).json()
    member, = [user for user in app.state.accounts.users() if not user["administrator"]]
    monkeypatch.setattr(lifecycle, "capacity", lambda path: (1024, 1, 10))
    assert api.get("/api/v2/home").json()["storageWarning"]
    login(api, "member")
    assert api.get("/api/v2/home").json()["storageWarning"] is None
    admin = login(api, "admin")
    assigned = api.put(f"/api/v2/projects/{project['id']}/access/assignment", headers=admin,
                       json={"userId": member["id"], "role": "manager"})
    assert assigned.is_success, assigned.text
    login(api, "member")
    assert api.get("/api/v2/home").json()["storageWarning"]


def test_output_space_and_retention_only_delete_marked_copies(tmp_path, monkeypatch):
    if not hasattr(os, "setxattr"):
        pytest.skip("Linux output filesystem required")
    source = tmp_path / "source.png"
    source.write_bytes(b"example")
    label = tmp_path / "합격"
    label.mkdir()
    filename = "a" * 32 + "-1-원본.png"
    legacy_name = "a" * 32 + "-2.png"
    fd = os.open(label, os.O_RDONLY)
    try:
        monkeypatch.setattr(lifecycle, "capacity", lambda path: (1024, 10, 10))
        with pytest.raises(ApiV2Error, match=lifecycle.DISK_MESSAGE):
            inspection.copy_file(source, fd, filename)
        assert not (label / filename).exists()
        monkeypatch.setattr(lifecycle, "capacity", lambda path: (1024, 100, 10))
        monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "2")
        inspection.copy_file(source, fd, filename)
        inspection.copy_file(source, fd, legacy_name)
        external = label / ("b" * 32 + "-1.png")
        external.write_bytes(b"example")
    finally:
        os.close(fd)
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        inspection_retention.sweep(fd, 0)
        assert (label / filename).is_file()
        inspection_retention.sweep(fd, 2**62)
        assert not (label / filename).exists()
        assert not (label / legacy_name).exists()
        assert external.read_bytes() == b"example"
        assert source.read_bytes() == b"example"
    finally:
        os.close(fd)


def test_concurrent_members_import_to_one_project(team):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN, login
    from backend.tests.test_api_v2 import png

    app, admin = team
    admin_headers = login(admin, "admin")
    base = "/api/v2/projects/" + admin.post("/api/v2/projects", headers=admin_headers, json={"name": "공동 접수"}).json()["id"]
    account = next(user for user in app.state.accounts.users() if user["username"] == "member")
    admin.put(base + "/access/assignment", headers=admin_headers,
              json={"userId": account["id"], "role": "labeller"}).raise_for_status()
    with TestClient(app, base_url=ORIGIN) as member:
        member_headers = login(member, "member")
        barrier = Barrier(2)
        def upload(client, headers, shade):
            barrier.wait(timeout=10)
            return client.post(base + "/imports", headers=headers, files={"files": ("part.png", png(shade))})

        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(upload, client, headers, shade) for client, headers, shade in
                    ((admin, admin_headers, 10), (member, member_headers, 20))]
            for job in jobs:
                response = job.result()
                assert response.is_success, response.text
                assert response.json()["import"]["added"] == 1
        rows = admin.get(base + "/photos").json()["items"]
        assert len(rows) == 2 and rows[0]["id"] != rows[1]["id"]


@pytest.mark.parametrize(("unit_state", "linger", "timer_state", "warnings"), [
    ("enabled", "yes", "enabled", []),
    ("enabled-runtime", "yes", "enabled", ["boot_unit_disabled"]),
    ("enabled", "no", "enabled", ["boot_linger_unconfirmed"]),
    ("disabled", "", "enabled", ["boot_unit_disabled", "boot_linger_unconfirmed"]),
    ("enabled", "yes", "disabled", ["backup_schedule_disabled"]),
])
def test_boot_check_names_missing_settings(tmp_path, unit_state, linger, timer_state, warnings):
    import subprocess
    from pathlib import Path

    scripts = {
        "systemctl": (
            f'case "$*" in *modu-team-backup.timer) echo "{timer_state}";; '
            f'*) echo "{unit_state}";; esac'
        ),
        "loginctl": f"echo '{linger}'",
    }
    for command, contents in scripts.items():
        path = tmp_path / command
        path.write_text(f"#!/bin/sh\n{contents}\n")
        path.chmod(0o700)
    # check-boot ends with deploy/check-installation, which reports other installations running on the
    # same host. Run a copy of teamctl beside a stand-in so the result does not depend on what else
    # runs on the machine; the stand-in records that it was called.
    deploy = tmp_path / "deploy"
    deploy.mkdir()
    controller = deploy / "teamctl"
    controller.write_bytes((Path(__file__).resolve().parents[2] / "deploy" / "teamctl").read_bytes())
    controller.chmod(0o700)
    called = tmp_path / "installation-checked"
    stand_in = deploy / "check-installation"
    stand_in.write_text(f"#!/bin/sh\ntouch '{called}'\n")
    stand_in.chmod(0o700)
    check = subprocess.run([controller, "check-boot"], capture_output=True, text=True,
                           env={**os.environ, "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"]})
    assert check.returncode == int(bool(warnings))
    assert [line.split("[")[1].split("]")[0] for line in check.stderr.splitlines()] == warnings
    assert called.exists()


def test_backup_row_counts_the_archive_an_upgrade_made_with_an_older_release(tmp_path):
    import json
    from datetime import datetime, timezone

    backups = tmp_path / "backups"
    backups.mkdir()
    assert lifecycle.backup_status(tmp_path).finishedAt is None
    (backups / "manual-copy.tar.gz").write_bytes(b"")
    assert lifecycle.backup_status(tmp_path).finishedAt is None
    archive = backups / "20261201T010203Z-0123456789ab-Ab12Cd34.tar.gz"
    archive.write_bytes(b"")
    os.utime(archive, (1_800_000_000, 1_800_000_000))
    assert lifecycle.backup_status(tmp_path).finishedAt == datetime.fromtimestamp(1_800_000_000, timezone.utc)
    (backups / "last-success.json").write_text(json.dumps({"finishedAt": "2027-02-01T00:00:00+00:00"}), encoding="utf-8")
    assert lifecycle.backup_status(tmp_path).finishedAt == datetime(2027, 2, 1, tzinfo=timezone.utc)


def test_running_installation_warning_scope(tmp_path, monkeypatch, capsys):
    import socket
    import subprocess
    import sys
    from uuid import uuid4
    from backend import team_installation as install

    if not sys.platform.startswith("linux"):
        pytest.skip("Linux abstract sockets required")
    monkeypatch.setattr(install, "PREFIX", f"@test-{uuid4().hex[:12]}:")
    own, second = tmp_path / "one", tmp_path / "two"
    with socket.socket(socket.AF_UNIX) as unrelated:
        unrelated.bind(f"\0{install.PREFIX[1:]}other-{uuid4().hex}")
        with install.running_installation(own):
            install.warn_other_installation(own)
            assert capsys.readouterr().err == ""
            with install.running_installation(second):
                assert capsys.readouterr().err.strip() == install.WARNING
                assert "[another_installation]" in install.WARNING
                assert "GPU 공유는 지원하지 않습니다" in install.WARNING
                assert "기존 서비스를 임의로 중지하지 마십시오" in install.WARNING
                assert "관리자" in install.WARNING and "학습을 시작하지 마십시오" in install.WARNING
                install.warn_other_installation(own)
                assert capsys.readouterr().err.strip() == install.WARNING
            install.warn_other_installation(own)
            assert capsys.readouterr().err == ""
            for folder, expected in ((own, ""), (second, install.WARNING)):
                probe = subprocess.run([sys.executable, "-c", """
import sys
from backend import team_installation
team_installation.PREFIX = sys.argv[1]
with team_installation.running_installation(sys.argv[2]):
    pass
""", install.PREFIX, str(folder)], capture_output=True, text=True, check=True)
                assert probe.stderr.strip() == expected


def test_schedule_warning_tracks_changes_while_prediction_continues(server, monkeypatch):
    from backend.tests.test_api_v2 import imported, png, train

    app, api = server
    pid = create(api)
    imported(api, pid)
    model = train(api, pid)["modelId"]
    from backend.tests.test_operating_model import _designate
    from backend.tests.test_inspection_runs import terminal
    _designate(api, pid, model).raise_for_status()
    project_url = f"/api/v2/projects/{pid}"
    monkeypatch.setattr(app.state, "team_accounts", object(), raising=False)
    for enabled in (False, False, True, False):
        monkeypatch.setattr(lifecycle, "backup_timer_enabled", lambda: enabled)
        view = api.get(project_url + "/operations-status")
        view.raise_for_status()
        assert view.json()["backupScheduleRequired"] is (not enabled)
        prediction = api.post(f"{project_url}/models/{model}/predict", files={"file": ("sample.png", png())})
        prediction.raise_for_status()
        assert prediction.json()["prediction"]
        submitted = api.post(f"{project_url}/models/{model}/inspections/upload",
                             files={"files": ("sample.png", png())})
        submitted.raise_for_status()
        run = project_url + "/inspections/" + submitted.json()["id"]
        assert terminal(api, run)["processed"] == 1
