"""Acceptance review: the shipped unit does not run with more privilege than it needs.

The unit is a user service, so these are the sandbox settings a user manager applies
without root. A setting removed from the file fails this test, and so does one that was added without a proof: a user's
service manager refuses some settings, and then the service never starts (``ProtectKernelModules``, status 218).
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

UNIT = Path("deploy/modu-team.service")
REQUIRED = {
    "NoNewPrivileges": "yes",
    "UMask": "0077",
    "PrivateUsers": "yes",
    "ProtectHome": "read-only",
    "ProtectSystem": "strict",
    "PrivateTmp": "yes",
    "ProtectKernelTunables": "yes",
    "ProtectControlGroups": "yes",
    "RestrictSUIDSGID": "yes",
    "LockPersonality": "yes",
    "RestrictRealtime": "yes",
}


def test_the_team_unit_sandboxes_the_service():
    text = UNIT.read_text(encoding="utf-8")
    found = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            found[key.strip()] = value.strip()
    missing = {key: value for key, value in REQUIRED.items() if found.get(key) != value}
    assert not missing, missing
    assert found["ExecStart"].startswith("%h/modu-vision/deploy/run")
    assert "--cert" in found["ExecStart"] and "--key" in found["ExecStart"]


# Refused with status 218, 216 or 211 by the user's service manager of Ubuntu 22.04 (systemd 249), each tried alone.
REFUSED = {"ProtectKernelModules", "ProtectKernelLogs", "ProtectClock", "PrivateDevices", "CapabilityBoundingSet",
           "AmbientCapabilities", "User", "Group", "SupplementaryGroups", "IOSchedulingClass"}
# What scripts/acceptance/installed_service.sh has started on clean Ubuntu 22.04 and 24.04 (installed-service.yml). A new
# setting comes here after that run, not before.
STARTED = {*REQUIRED, "ReadWritePaths", "Type", "WorkingDirectory", "EnvironmentFile", "Environment", "ExecStart", "ExecStopPost",
           "Restart", "RestartSec", "KillMode", "TimeoutStopSec"}


def service_lines(path):
    section = re.search(r"(?ms)^\[Service\]$(.*?)(?=^\[|\Z)", Path(path).read_text(encoding="utf-8"))[1]
    return [line.strip() for line in section.splitlines() if "=" in line and not line.lstrip().startswith("#")]


@pytest.mark.parametrize("unit", ("deploy/modu-team.service", "deploy/modu-team-backup.service"))
def test_the_unit_holds_only_settings_that_were_started_on_a_clean_machine(unit):
    names = {line.partition("=")[0].strip() for line in service_lines(unit)}
    assert not names & REFUSED, "a user's service manager refuses these: the service would never start"
    assert names <= STARTED, "first prove it with scripts/acceptance/installed_service.sh on Ubuntu 22.04 and 24.04"


def test_the_service_manager_of_this_account_accepts_each_setting_alone():
    """Alone, because a neighbour can hide a refusal: with PrivateUsers=yes, 22.04 accepts what 24.04 refuses."""
    if not shutil.which("systemd-run") or subprocess.run(["systemctl", "--user", "is-system-running"],
                                                         capture_output=True).returncode not in (0, 1):
        pytest.skip("no systemd user manager on this machine")

    def status(*lines):
        return subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--collect",
                               *(f"--property={line}" for line in lines), "/bin/true"], capture_output=True, timeout=60).returncode

    if status():
        pytest.skip("the user manager starts no transient unit here")
    lines = [line for line in service_lines(UNIT) if re.match("NoNew|UMask|Private|Protect|Restrict|Lock", line)]
    assert len(lines) >= 11
    refused = {line: code for line in lines if (code := status(line))}
    assert not refused, refused
    assert not (code := status(*lines)), code
