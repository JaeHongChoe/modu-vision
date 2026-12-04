import os
from pathlib import Path
import subprocess

import pytest

from backend.assistant.subscription_sandbox import credential_home, offline_command, VERSION


def test_distinct_private_directories(tmp_path):
    alice = credential_home(tmp_path, "../bob")
    bob = credential_home(tmp_path, "bob")
    assert alice.parent == bob.parent and alice != bob
    assert alice.stat().st_mode & 0o777 == 0o700
    bob.chmod(0o750)
    with pytest.raises(PermissionError):
        credential_home(tmp_path, "bob")


@pytest.mark.skipif("MV_DEV" not in os.environ, reason="requires pinned Linux Codex installation")
def test_pinned_binary_in_namespace(tmp_path):
    tools = Path(os.environ["MV_DEV"]) / "tools"
    cmd = offline_command(tools, tmp_path, "alice", "--version")
    assert subprocess.check_output(cmd, text=True, encoding="utf-8").strip() == f"codex-cli {VERSION}"
    other = credential_home(tmp_path, "bob") / "auth.json"
    other.write_text("test sentinel", encoding="utf-8")
    # Use a trusted diagnostic shell in this test namespace only.
    diagnostic = cmd[:cmd.index("--")] + [
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--", "/usr/bin/sh", "-ec",
        'test ! -e "$1"; test ! -e /proc; test ! -e /home; '
        'test ! -e /raid; test -z "${OPENAI_API_KEY:-}"; test -w /scratch',
        "diagnostic", str(other),
    ]
    subprocess.run(diagnostic, check=True, env={**os.environ, "OPENAI_API_KEY": "sentinel"})
