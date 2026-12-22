"""Third security review C, branch fx-deploy-1: a scheduled backup starts a service that another run keeps stopped.

Run in a copy of the branch; without its code the file is skipped. The real script runs with a stand-in for
``deploy/teamctl``: no service of this machine is touched. The test states the safe behaviour last."""
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "resume-after-backup"
if not SCRIPT.is_file():
    pytest.skip("only on the reviewed branch", allow_module_level=True)


def executable(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def test_the_service_stays_stopped_while_another_run_holds_the_maintenance_lock(tmp_path):
    """``modu-team-backup.service`` runs the script after every scheduled backup, also after one that ended at once
    because a manual backup or an upgrade holds ``upgrade.lock``."""
    data, log = tmp_path / "data", tmp_path / "started"
    (data / "backups").mkdir(parents=True)
    executable(tmp_path / "checkout/deploy/resume-after-backup", SCRIPT.read_text())
    executable(tmp_path / "checkout/deploy/teamctl", f'#!/bin/sh\necho "$1" >> "{log}"\n')
    # GNU ``realpath -m``, which macOS does not have.
    executable(tmp_path / "bin/realpath", f'#!/bin/sh\nexec "{sys.executable}" -c '
               '"import os,sys; print(os.path.realpath(sys.argv[-1]))" "$@"\n')
    (data / "backups/.service-stopped-by-backup").touch()   # the manual backup stopped the service and is at work
    with open(data / "backups/upgrade.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = subprocess.run([shutil.which("bash"), str(tmp_path / "checkout/deploy/resume-after-backup")],
                              capture_output=True, text=True, timeout=30,
                              env={**os.environ, "MV_DATA": str(data), "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"})
    if done.returncode not in (0, 1) or "root" in done.stderr:
        pytest.fail(done.stderr)
    assert not log.exists(), log.read_text()
