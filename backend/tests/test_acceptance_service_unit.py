"""Acceptance review: the shipped unit does not run with more privilege than it needs.

The unit is a user service, so these are the sandbox settings a user manager applies
without root. A setting removed from the file fails this test.
"""
from pathlib import Path


UNIT = Path("deploy/modu-team.service")
REQUIRED = {
    "NoNewPrivileges": "yes",
    "UMask": "0077",
    "ProtectSystem": "strict",
    "PrivateTmp": "yes",
    "ProtectKernelTunables": "yes",
    "ProtectKernelModules": "yes",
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
