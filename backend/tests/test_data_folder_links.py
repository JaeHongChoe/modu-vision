"""A link planted in the data folder is not followed out of it by the deploy scripts (third security review, part C).

The server may write in its data folder and nowhere else. The scripts run outside that confinement, so a link the
server left behind must not lead them to another file of the account. Real scripts in a copied checkout with stand-in
tools (test_install_guards.py); no service, no download.
"""
import fcntl
import io
import json
import shutil
import subprocess
import sys
import tarfile

import pytest

from backend import inspection_device
from backend.tests.test_install_guards import DEPLOY, ROOT, executable, linux, run, service, site  # noqa: F401 (fixtures)

LINK = "바로 가기"


@pytest.fixture
def outside(tmp_path):
    folder = tmp_path / "outside"
    folder.mkdir()
    (folder / "keep").write_text("keep\n")
    return folder


def untouched(folder):
    return [p.name for p in folder.rglob("*")] == ["keep"] and (folder / "keep").read_text() == "keep\n"


def plant(site, name, target):
    link = site[2] / "data" / name
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)


def real_python(site):
    path = site[2] / "bin/real-python"
    executable(path, f'#!/bin/sh\nPYTHONPATH="{ROOT}" exec "{sys.executable}" "$@"\n')
    return path


# --- Backup -----------------------------------------------------------------------------------------------------------

@linux
@pytest.mark.parametrize("name, target", [("backups/upgrade.lock", "keep"), ("backups/upgrade.lock", "new"),
                                          ("backups", ".")])
def test_backup_refuses_a_link_in_place_of_its_lock_and_leaves_the_service_running(service, outside, name, target):
    root, env, tmp = service
    (tmp / "data/backups").rmdir()
    plant(service, name, outside / target)
    reply = run(service, "backup", "--stop-service", str(tmp / "b.tar.gz"), VISION_AI_PYTHON="/bin/true")
    assert untouched(outside)
    assert reply.returncode == 1 and LINK in reply.stderr
    assert (tmp / "state").read_text() == "active\n"


@linux
def test_the_mark_of_a_stopped_service_is_not_written_where_the_server_can_put_a_link(service, outside):
    root, env, tmp = service
    plant(service, "backups/.service-stopped-by-backup", outside / "new")
    reply = run(service, "backup", "--stop-service", str(tmp / "b.tar.gz"), VISION_AI_PYTHON="/bin/true")
    assert reply.returncode == 0, reply.stderr
    assert untouched(outside)


@linux
@pytest.mark.parametrize("name, target", [("backups/scheduled", "."), ("backups/scheduled/a.tar.gz", "new")])
def test_backup_refuses_an_archive_path_that_leaves_the_data_folder(site, outside, name, target):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create

    data = site[2] / "data"
    app = create_app(project_dir=str(data / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        create(api)
    plant(site, name, outside / target)
    reply = run(site, "backup", str(data / "backups/scheduled/a.tar.gz"), VISION_AI_PYTHON=str(real_python(site)))
    assert untouched(outside)
    assert reply.returncode == 1 and LINK in reply.stderr
    assert json.loads((data / "backups/history.json").read_text())[0]["result"] == "failed"
    # The path an administrator types outside the data folder is still theirs to choose.
    (site[2] / "disk").symlink_to(site[2] / "home")
    reply = run(site, "backup", str(site[2] / "disk/a.tar.gz"), VISION_AI_PYTHON=str(real_python(site)))
    assert reply.returncode == 0, reply.stderr


# --- Starting the service again (SC-fx-deploy-1-1) ----------------------------------------------------------------------

@linux
def test_the_service_starts_only_when_no_other_backup_or_upgrade_is_at_work(service):
    root, env, tmp = service
    mark = root / ".team-service-stopped.log"
    (tmp / "state").write_text("inactive\n")
    mark.write_text(f"{tmp / 'data'}\n")
    with open(tmp / "data/backups/upgrade.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        reply = run(service, "resume-after-backup")
        assert reply.returncode == 0 and "진행 중" in reply.stderr
        assert (tmp / "state").read_text() == "inactive\n" and mark.exists()
    assert run(service, "resume-after-backup").returncode == 0
    assert (tmp / "state").read_text() == "active\n" and not mark.exists()


@linux
def test_the_mark_counts_for_its_own_data_folder_only_and_a_planted_lock_does_not_keep_the_service_down(service, outside):
    root, env, tmp = service
    mark = root / ".team-service-stopped.log"
    (tmp / "state").write_text("inactive\n")
    mark.write_text(f"{tmp / 'other'}\n")
    assert run(service, "resume-after-backup").returncode == 0
    assert (tmp / "state").read_text() == "inactive\n"
    mark.write_text(f"{tmp / 'data'}\n")
    plant(service, "backups/upgrade.lock", outside / "keep")
    assert run(service, "resume-after-backup").returncode == 0
    assert (tmp / "state").read_text() == "active\n" and untouched(outside)


# --- Installation -------------------------------------------------------------------------------------------------------

@linux
@pytest.mark.parametrize("name, target", [("accounts", "."), ("accounts/accounts.sqlite", "new")])
def test_install_refuses_an_account_store_behind_a_link(site, outside, name, target):
    plant(site, name, outside / target)
    reply = run(site, "install")
    assert reply.returncode == 1 and LINK in reply.stderr
    assert untouched(outside) and not (site[2] / "uv.log").exists()


@linux
def test_a_link_that_stays_inside_the_data_folder_is_no_reason_to_stop(site):
    (site[2] / "data/store").mkdir(parents=True)
    plant(site, "accounts", site[2] / "data/store")
    assert run(site, "install").returncode == 0


@linux
@pytest.mark.parametrize("name, target, code", [
    ("state", ".", 1), ("state/runtime-install.json", "keep", 1), ("state/inspection-device.json", "new", 1),
    ("state/runtime-install.tmp", "keep", 0), ("state/inspection-device.tmp", "new", 0)])
def test_install_runtime_writes_its_records_inside_the_data_folder(site, outside, name, target, code):
    root, env, tmp = site
    (root / ".team-backend/bin").mkdir(parents=True)
    shutil.copy2(real_python(site), root / ".team-backend/bin/python")
    plant(site, name, outside / target)
    reply = run(site, "install-runtime", "remove", "openvino", MV_INSPECTION_DEVICE="cpu")
    assert untouched(outside)
    assert reply.returncode == code, reply.stderr
    assert (LINK in reply.stderr) == bool(code)
    if not code:
        assert json.loads((tmp / "data/state/runtime-install.json").read_text())["events"][-1]["action"] == "remove"


def test_the_device_record_is_not_written_through_a_link(tmp_path, outside):
    state = tmp_path / "data/state"
    state.mkdir(parents=True)
    (state / "inspection-device.tmp").symlink_to(outside / "keep")
    inspection_device.write(tmp_path / "data", {"device": "cpu"})
    assert untouched(outside)
    assert inspection_device.state_path(tmp_path / "data").stat().st_mode & 0o777 == 0o600


@linux
def test_install_optional_refuses_a_weight_folder_that_leads_outside(site, outside):
    shutil.copy2(DEPLOY / "install-optional", site[0] / "deploy/install-optional")
    group = (DEPLOY / "optional-weights.tsv").read_text().split()[0]
    executable(site[2] / "bin/curl", '#!/bin/sh\necho curl >> "$UV_LOG"\nexit 1\n')
    plant(site, "weights", outside)
    reply = run(site, "install-optional", "weights", **{group: "1"})
    assert reply.returncode == 1 and LINK in reply.stderr
    assert untouched(outside) and not (site[2] / "uv.log").exists()


@linux
@pytest.mark.parametrize("name, target", [("tls", "."), ("tls/server.key", "new"), ("tls/server.crt", "new")])
def test_no_certificate_is_written_through_a_link(site, outside, name, target):
    plant(site, name, outside / target)
    reply = run(site, "self-signed-cert", "--name", "vision.example.internal")
    assert reply.returncode == 1 and reply.stderr
    assert untouched(outside)


# --- Restore and removal --------------------------------------------------------------------------------------------------

@linux
def test_restore_refuses_an_archive_whose_link_leads_outside(site, outside):
    archive = site[2] / "a.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        link = tarfile.TarInfo("projects")
        link.type, link.linkname = tarfile.SYMTYPE, str(outside)
        tar.addfile(link)
        file = tarfile.TarInfo("projects/new")
        file.size = 1
        tar.addfile(file, io.BytesIO(b"x"))
    reply = run(site, "restore", str(archive), VISION_AI_PYTHON=str(real_python(site)))
    assert reply.returncode == 1 and "밖을 가리킵니다" in reply.stderr
    assert untouched(outside) and not (site[2] / "data").exists()


@linux
def test_removing_the_data_folder_leaves_what_its_links_point_at(site, outside):
    root, env, tmp = site
    plant(site, "projects", outside)
    plant(site, "file", outside / "keep")
    before = (outside / "keep").stat().st_mode, outside.stat().st_mode
    reply = subprocess.run(["bash", str(root / "deploy/uninstall"), "--purge-data"], cwd=root, env=env, text=True,
                           capture_output=True, input=f"{tmp / 'data'}\n", timeout=60)
    assert reply.returncode == 0, reply.stderr
    assert not (tmp / "data").exists() and untouched(outside)
    assert ((outside / "keep").stat().st_mode, outside.stat().st_mode) == before


# --- Scripts being reworked on other branches ------------------------------------------------------------------------------

@linux
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="SC-fx-deploy-1-2: deploy/upgrade gets it after its rework is merged")
def test_upgrade_does_not_empty_a_file_behind_its_lock(site, outside):
    root, env, tmp = site
    subprocess.run("git init -q . && git add deploy && git -c user.name=t -c user.email=t@localhost commit -qm t",
                   shell=True, cwd=root, check=True, env=env)
    plant(site, "backups/upgrade.lock", outside / "keep")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    reply = run(site, "upgrade", str(root), "/bin/true", commit)
    if "Usage" in reply.stderr:
        pytest.fail(reply.stderr)  # it never came to the lock
    assert untouched(outside)


@linux
@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="SC-fx-deploy-1-2: deploy/backup-scheduled gets it after its rework is merged")
def test_a_failed_scheduled_backup_leaves_no_file_outside(service, outside):
    plant(service, "backups/last-scheduled-failure", outside / "new")
    run(service, "backup-scheduled", VISION_AI_PYTHON="/bin/false")
    assert untouched(outside)
