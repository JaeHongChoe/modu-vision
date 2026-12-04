"""Bind the offline verification result to this installation and security configuration."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys


PACKAGE = "assistant-codex-0.172.0"
TESTS = [
    "backend/tests/test_assistant_codex_tools.py",
    "backend/tests/test_assistant_codex_mcp.py",
    "backend/tests/test_assistant_subscription_launch.py",
    "backend/tests/test_assistant_codex_permissions.py",
    "backend/tests/test_assistant_subscription_sandbox.py",
]


def fingerprint(tools):
    pkg = tools / PACKAGE
    files = [
        tools / "node/bin/node",
        pkg / "models.json",
        *sorted(Path(__file__).parent.glob("*.py")),
    ]
    files.extend(
        sorted(p for p in (pkg / "node_modules/@openai").rglob("*") if p.is_file())
    )
    digest = hashlib.sha256()
    for path in files:
        with path.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def qualified(tools):
    if not tools:
        return False
    try:
        return (tools / PACKAGE / ".verified").read_text(
            encoding="ascii"
        ) == fingerprint(tools)
    except OSError:
        return False


def main():
    tools = Path(os.environ["MV_DEV"]) / "tools"
    pkg = tools / PACKAGE
    marker = pkg / ".verified"
    marker.unlink(missing_ok=True)
    before = fingerprint(tools)
    env = {**os.environ, "MV_CODEX_PROBE_INSTALL": str(pkg), "CUDA_VISIBLE_DEVICES": ""}
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            *TESTS,
            "--basetemp=" + os.path.join(env["TMPDIR"], "q"),
        ],
        env=env,
        check=True,
    )
    if before != fingerprint(tools):
        raise RuntimeError("검증 중 실행 파일이 변경됐습니다.")
    marker.write_text(before, encoding="ascii")


if __name__ == "__main__":
    main()
