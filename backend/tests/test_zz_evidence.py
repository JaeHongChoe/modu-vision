"""Temporary: what a transient user unit sees under the old and the new settings."""
from pathlib import Path
import subprocess

import pytest

OLD = ["NoNewPrivileges=yes", "ProtectSystem=strict", "PrivateTmp=yes", "ProtectKernelTunables=yes",
       "ProtectKernelModules=yes", "ProtectControlGroups=yes", "RestrictSUIDSGID=yes"]


@pytest.mark.parametrize("name, more", [("as-shipped", []), ("users", ["PrivateUsers=yes"]),
                                        ("users-home", ["PrivateUsers=yes", "ProtectHome=read-only"])])
def test_evidence(tmp_path, name, more):
    data, outside = tmp_path / "data", tmp_path / "outside"
    data.mkdir(), outside.mkdir()
    script = (f"touch {data}/p && echo data-ok; touch {outside}/p && echo outside-ok; "
              f"for p in / /home {data} {outside}; do findmnt -n -o TARGET,VFS-OPTIONS -T $p; done; "
              "test -w /etc/hostname && echo etc-w; true")
    done = subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--pipe",
                           *[f"--property={v}" for v in [*OLD, *more, f"ReadWritePaths={data}"]],
                           "/bin/sh", "-c", script], capture_output=True, text=True, timeout=60)
    version = subprocess.run(["systemctl", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    restrict = Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
    lines = [f"{name} {version} rc={done.returncode} apparmor-userns={restrict.read_text().strip() if restrict.exists() else '-'}",
             *done.stdout.replace(str(tmp_path), "T").splitlines(), done.stderr[:150]]
    pytest.fail(" | ".join(lines)[:210] + "\n" + "\n".join(lines))
