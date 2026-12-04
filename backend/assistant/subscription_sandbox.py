"""Offline containment fixture for the experimental subscription provider."""

from hashlib import sha256
from pathlib import Path

VERSION = "0.130.0"


def credential_home(data: Path, actor_id: str) -> Path:
    # The caller supplies a verified product user ID. Never use it as a path.
    identifier = sha256(actor_id.encode("utf-8")).hexdigest()
    root = data / "assistant-subscriptions"
    home = root / identifier
    for directory in (root, home):
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or directory.stat().st_mode & 0o077:
            raise PermissionError("자격 증명 디렉터리 권한을 확인하십시오.")
    return home


def offline_command(tools: Path, data: Path, actor_id: str, *args: str) -> list[str]:
    """Construct an offline namespace. No system home, product data or host network."""
    vendor = (
        tools / f"assistant-codex-{VERSION}" / "node_modules/@openai/codex-linux-x64"
        / "vendor/x86_64-unknown-linux-musl"
    )
    return [
        str(vendor / "codex-resources/bwrap"),
        "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--ro-bind", str(vendor / "codex/codex"), "/bin/codex",
        "--bind", str(credential_home(data, actor_id)), "/connection",
        "--tmpfs", "/scratch", "--chdir", "/scratch", "--dev", "/dev",
        "--setenv", "HOME", "/scratch", "--setenv", "CODEX_HOME", "/connection",
        "--setenv", "PATH", "/bin", "--", "/bin/codex", *args,
    ]
