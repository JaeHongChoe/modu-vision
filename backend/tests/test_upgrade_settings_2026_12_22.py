"""An upgrade installs what is installed, for the device the service uses, and returns on a data folder that is a mount.

The composition is read from the installer's record, the engine folders and the service environment. The last tests run
the real deploy/upgrade on the small installation of test_backup_secrets_by_hand_2026_12_22.
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from backend import service_environment, upgrade_return
from backend.tests import test_backup_secrets_by_hand_2026_12_22 as by_hand

REPO = by_hand.REPO
linux = by_hand.pytestmark
site, upgrade = by_hand.site, by_hand.upgrade
NOTHING = dict.fromkeys(service_environment.OPTIONS, False)


@pytest.fixture
def place(tmp_path, monkeypatch):
    """(data folder, checkout, service environment file) without anything installed or set."""
    for name in list(os.environ):
        if name.startswith(("MV_", "MODU_")) or name in service_environment.OWN + service_environment.DEVICES:
            monkeypatch.delenv(name)
    data, checkout, service = tmp_path / "data", tmp_path / "checkout", tmp_path / "service"
    data.mkdir()
    checkout.mkdir()
    service.write_text(f"MV_DATA={data}\n")
    monkeypatch.setenv("MODU_SERVICE_ENV", str(service))
    return data, checkout, service


def receipt(checkout, text):
    path = checkout / service_environment.RECEIPT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n")


def torch(checkout, cuda):
    path = checkout / ".team-engine/lib/python3.13/site-packages/torch/version.py"
    path.parent.mkdir(parents=True)
    path.write_text(f"from typing import Optional\n__version__ = 'x'\ncuda: Optional[str] = {cuda!r}\nhip: Optional[str] = None\n")


@pytest.mark.parametrize("record,build,service_device,expected", [
    (None, None, None, "cpu"), ("cpu:0:0:0:0:0:0", None, None, "cpu"), ("cuda:0:0:0:0:0:0", None, None, "cuda"),
    (None, "13.0", None, "cuda"), (None, "", "cpu", "cpu"), (None, None, "cuda", "cuda"),
    ("cuda:0:0:0:0:0:0", "13.0", "cpu", "cuda"), ("a record of another form", "13.0", None, "cuda")])
def test_a_gpu_installation_is_recognised_without_any_variable(place, record, build, service_device, expected):
    data, checkout, service = place
    if record:
        receipt(checkout, record)
    if build is not None:
        torch(checkout, build or None)
    if service_device:
        service.write_text(service.read_text() + f"MV_DEVICE={service_device}\n")
    assert service_environment.upgrade_settings(data, checkout)["MV_DEVICE"] == expected


def test_engines_the_last_installation_did_not_name_are_still_installed(place):
    data, checkout, _ = place
    receipt(checkout, "cpu:0:0:1:0:0:0")
    by_hand.script(checkout / ".team-anomaly" / "bin" / "python", "#!/bin/sh\n")
    (checkout / ".team-enhancement").mkdir()  # an interrupted installation: nothing uses it
    listed = checkout / "deploy" / "optional-weights.tsv"
    listed.parent.mkdir()
    lines = [f"MV_ENABLE_{name}\t{target}\t{hashlib.sha256(b'installed').hexdigest()}\thttps://invalid/\n"
             for name, target in (("OCR", "det.onnx"), ("OCR_SERVER", "server.onnx"))]
    listed.write_text("".join(lines))
    (data / "weights").mkdir()
    (data / "weights" / "det.onnx").write_bytes(b"installed")
    (data / "weights" / "server.onnx").write_bytes(b"put there by somebody else")
    assert service_environment.composition(data, checkout) == (
        "cuda", {**NOTHING, "OCR_TRAIN": True, "ANOMALY": True, "OCR": True})


@pytest.mark.parametrize("name,value", [("MV_DEVICE", "cpu"), ("MV_ENABLE_ENHANCEMENT", "0"), ("MV_DEVICE", "gpu")])
def test_a_setting_that_takes_something_away_is_refused(place, monkeypatch, name, value):
    data, checkout, _ = place
    receipt(checkout, "cuda:0:0:0:1:0:0")
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match="MV_DEVICE" if value != "0" else name):
        service_environment.upgrade_settings(data, checkout)


def test_adding_an_engine_is_the_administrators_choice(place, monkeypatch):
    data, checkout, _ = place
    receipt(checkout, "cuda:0:0:0:0:0:0")
    monkeypatch.setenv("MV_ENABLE_ANOMALY", "1")
    assert service_environment.upgrade_settings(data, checkout)["MV_ENABLE_ANOMALY"] == "1"


def test_the_settings_are_those_of_the_service_of_this_data_folder(place, monkeypatch):
    data, checkout, service = place
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", "/of/this/shell")
    service.write_text(f'MV_DATA="{data}"\nMODU_WEBHOOK_ALLOWLIST=192.0.2.19/32\nCUDA_VISIBLE_DEVICES=\n')
    found = service_environment.upgrade_settings(data, checkout)
    assert (found["MODU_WEBHOOK_ALLOWLIST"], found["CUDA_VISIBLE_DEVICES"], found["PRETRAINED_WEIGHTS_CACHE_DIR"]) == (
        "192.0.2.19/32", "", "")
    service.write_text(f"MV_DATA={data}-of-another-installation\nMV_DEVICE=cuda\nMODU_WEBHOOK_ALLOWLIST=192.0.2.19/32\n")
    found = service_environment.upgrade_settings(data, checkout)
    assert found["MV_DEVICE"] == "cpu" and not set(found) & set(service_environment.OWN)


def test_a_release_that_no_longer_installs_an_engine_is_noticed(place, monkeypatch, capsys):
    data, checkout, _ = place
    monkeypatch.setenv("MV_DEVICE", "cuda")
    monkeypatch.setenv("MV_ENABLE_ANOMALY", "1")
    assert service_environment.main("installed", data, checkout) == 0  # no record to compare with
    receipt(checkout, "cuda:1:0:0:0:0:0")
    assert service_environment.main("installed", data, checkout) == 0
    receipt(checkout, "cuda:0:0:0:0:0:0")
    assert service_environment.main("installed", data, checkout) == 1
    assert "MV_ENABLE_ANOMALY=1" in capsys.readouterr().err


def test_the_folder_of_the_file_system_is_neither_kept_nor_moved(tmp_path):
    for name in ("lost+found", "projects"):
        (tmp_path / name).mkdir()
    assert upgrade_return.entries(tmp_path) == ["projects"]


@linux
def test_a_conflicting_setting_stops_the_upgrade_before_the_service(upgrade, site, tmp_path):
    receipt(tmp_path / "checkout", "cuda:0:0:0:0:0:0")
    site[1]["MV_DEVICE"] = "cpu"
    done, service, archives = upgrade(None)
    assert done.returncode == 1 and "MV_DEVICE=cpu" in done.stderr, (done.stdout, done.stderr)
    assert not service and not archives


@linux
def test_the_installer_is_told_the_installed_composition(upgrade, tmp_path):
    receipt(tmp_path / "checkout", "cuda:1:0:0:0:0:1")
    done, service, _ = upgrade(None, install=f'#!/bin/sh\nenv > "{tmp_path}/told"\n')
    assert done.returncode == 0, done.stderr
    told = (tmp_path / "told").read_text().splitlines()
    assert {"MV_DEVICE=cuda", "MV_ENABLE_ANOMALY=1", "MV_ENABLE_OCR_SERVER=1", "MV_ENABLE_OCR=0", "MV_YES=1"} <= set(told)
    assert "학습 장치 cuda · 선택 구성 MV_ENABLE_ANOMALY MV_ENABLE_OCR_SERVER" in done.stdout
    # Nobody waited for the answer of the server, so nobody says that it started.
    assert "Team service started at" not in done.stdout and service == ["stop", "start"]


@linux
@pytest.mark.parametrize("record,tool", [({"installing": True}, "/.team-previous/tools/upgrade"), ({}, "/deploy/upgrade")],
                         ids=["", "begun by an earlier release"])
def test_an_unfinished_upgrade_does_not_start_with_the_machine(tmp_path, record, tool):
    """Power failed between the switch and the comparison: the enabled service must not judge with the new release."""
    kept = tmp_path / ".before-upgrade"
    kept.mkdir()
    upgrade_return.write_json(kept / "return.json", {"phase": "switching", **record})
    done = subprocess.run([REPO / "deploy" / "run"], env={**os.environ, "MV_DATA": str(tmp_path)}, capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 1 and "끝나지 않은 업그레이드" in done.stderr
    assert f"{tool} --return" in done.stderr


@linux
@pytest.mark.parametrize("mode", ["--return", "--discard-previous"])
@pytest.mark.parametrize("changed", ["tool", "record"])
def test_the_shell_runs_no_tool_and_deletes_nothing_after_a_change(upgrade, site, tmp_path, mode, changed):
    done, before, _ = upgrade(None)
    assert done.returncode == 0, done.stderr
    data, checkout, ran = site[0], tmp_path / "checkout", tmp_path / "ran"
    if changed == "tool":
        (checkout / ".team-previous/tools/upgrade_return.py").write_text(f"open({str(ran)!r}, 'w')\n")
    else:
        path = data / ".before-upgrade/return.json"
        path.write_text(path.read_text().replace('"entries": [', '"entries": ["../elsewhere", '))
    kept = sorted(path for folder in (data / ".before-upgrade", checkout / ".team-previous") for path in folder.rglob("*"))
    done = by_hand.run([REPO / "deploy/upgrade", mode, checkout, *([tmp_path / "teamctl"] if mode == "--return" else [])],
                       {**site[1], "MV_UPGRADE_START_WAIT": "0"})
    assert done.returncode == 1 and "아무것도 실행하거나 지우지 않았습니다" in done.stderr, (done.stdout, done.stderr)
    assert not ran.exists() and (tmp_path / "teamctl.log").read_text().split() == before
    assert kept == sorted(path for folder in (data / ".before-upgrade", checkout / ".team-previous")
                          for path in folder.rglob("*"))


# The data folder as a file system of its own, seen only by the upgrade. Its content is copied out for the test.
MOUNTED = """
mount -t tmpfs none "$MV_DATA"
cp -a "$SEED/." "$MV_DATA"
mkdir "$MV_DATA/lost+found"
"$@"
status=$?
cp -a "$MV_DATA/." "$RESULT"
exit $status
"""


@linux
def test_a_return_on_a_data_folder_that_is_a_mount_point(upgrade, site, tmp_path):
    namespace = ["unshare", "--user", "--map-root-user", "--mount"]
    if not shutil.which("unshare") or subprocess.run([*namespace, "true"], capture_output=True).returncode:
        pytest.skip("this account may not make a mount namespace")
    data, env, service_file = site
    seed, result = tmp_path / "seed", tmp_path / "result"
    shutil.copytree(data, seed)
    result.mkdir()
    # In the namespace this account is root, whose home it may not read.
    env.update(SEED=str(seed), RESULT=str(result), MODU_SERVICE_ENV=str(service_file))
    # The new release damages the data and dies: everything has to come back inside the one file system.
    install = ('#!/bin/sh\necho changed > "$MV_DATA/tls/server.key"\nrm -r "$MV_DATA/settings"\n'
               'touch "$MV_DATA/of the new release"\nexit 7\n')
    done, service, _ = upgrade(by_hand.OLD_BACKUP, install=install, wrap=[*namespace, "bash", "-c", MOUNTED, "bash"])
    assert done.returncode == 7, (done.stdout, done.stderr)
    assert "이전 버전으로 되돌리고" in done.stdout and service == ["stop", "stop", "start"], (done.stdout, done.stderr)

    def files(folder):
        return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*")
                if path.is_file() and "backups" not in path.parts
                # Two stores of every used installation: the program that makes the backup starts them where there are none.
                and path.name not in {store + end for store in (".context.sqlite3", "resource_leases.sqlite3")
                                      for end in ("", "-wal", "-shm", "-journal")}}
    assert files(result) == files(seed)
    assert (result / "lost+found").is_dir()
    assert not list((result / "backups").glob(".after-upgrade-*")) and not (result / ".before-upgrade").exists()
    assert len(list((result / "backups").glob("*.tar.gz"))) == 1
