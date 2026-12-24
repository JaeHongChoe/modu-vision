"""Run the documented line installation with private fixtures and deterministic timestamps."""
import os
import secrets

import pytest

from test_reinstall_2026_12_22 import manual_block, pc  # noqa: F401

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Linux line installation")


class Mismatch(AssertionError):
    pass


def test_same_second_replacements_preserve_the_original(pc):
    home, cfg, run = pc
    command = manual_block("1) 설치")
    clock = home.parent / "bin/date"
    clock.write_text("#!/bin/sh\necho 20261222-120000\n")
    clock.chmod(0o755)
    run(command)
    original = secrets.token_bytes(32)
    (cfg / "key.env").write_bytes(original)
    run(command, REPLACE_CONFIG="yes")
    assert any(p.read_bytes() == original for p in cfg.glob("key.env.before-*"))
    run(command, REPLACE_CONFIG="yes")
    if not any(p.read_bytes() == original for p in cfg.glob("key.env.before-*")):
        raise Mismatch("The original was overwritten")


@pytest.mark.parametrize("replace", ["yes", "no"])
def test_existing_key_permissions(pc, replace):
    _, cfg, run = pc
    command = manual_block("1) 설치")
    run(command)
    key = cfg / "key.env"
    key.write_text("MODU_LINE_KEY=" + secrets.token_hex(32))
    key.chmod(0o644)
    run(command, REPLACE_CONFIG=replace)
    if any(p.stat().st_mode & 0o077 for p in cfg.glob("key.env*")):
        raise Mismatch("Key remained readable to other users")
