"""Scratch probe: prints facts, no names of machines."""
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from backend.tests.test_acceptance_service_sandbox import SANDBOX, installed  # noqa: F401
from backend.tests.test_installer_first_day import run, site  # noqa: F401


def sh(*args, **kw):
    done = subprocess.run(args, capture_output=True, text=True, timeout=60, **kw)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def test_tls(site, capsys):  # noqa: F811
    root, env, tmp = site
    name = sh("hostname", "-f")[1]
    with capsys.disabled():
        print("\nPROBE name length: hostname -f", len(name), "labels", [len(x) for x in name.split(".")],
              "short", len(sh("hostname")[1]), "getfqdn", len(socket.getfqdn()), "openssl", sh("openssl", "version")[1])
        for n in (len(name), 63, 64, 65, 80):
            host = name if n == len(name) else ("a" * 60 + "." + "b" * 60)[:n]
            folder = tmp / f"c{n}"
            done = run(site, "self-signed-cert", "--name", host, "--cert", str(folder / "s.crt"), "--key", str(folder / "s.key"))
            left = sorted(p.name for p in folder.iterdir()) if folder.is_dir() else None
            again = run(site, "self-signed-cert", "--name", host, "--cert", str(folder / "s.crt"), "--key", str(folder / "s.key"))
            words = (done.stdout + done.stderr).replace(name, "<name>").replace(str(tmp), "<tmp>")
            print("PROBE cert length", n, "exit", done.returncode, "says", repr(words[-160:]) if done.returncode else "made",
                  "left", left, "second exit", again.returncode, repr(again.stderr.replace(str(tmp), "<tmp>")[:90]))
        raw = sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=" + "a" * 65,
                 "-keyout", str(tmp / "k"), "-out", str(tmp / "c"))
        print("PROBE openssl itself at 65:", raw[0], repr(raw[2][-260:]))
        for label, extra in (("own name", {}), ("name 64", {"MV_TLS_NAME": "a" * 60 + ".bcd"}), ("name 65", {"MV_TLS_NAME": "a" * 60 + ".bcde"})):
            data = tmp / label.replace(" ", "-")
            done = run(site, "install", extra={"MV_TLS": "self-signed", "MV_DATA": str(data), **extra})
            print("PROBE install", label, "exit", done.returncode, "last words",
                  repr((done.stdout + done.stderr).strip().replace(name, "<name>").replace(str(tmp), "<tmp>")[-200:]),
                  "tls folder", sorted(p.name for p in (data / "tls").iterdir()) if (data / "tls").is_dir() else None)


def test_sandbox(installed, tmp_path, capsys):  # noqa: F811
    found, data = installed
    base = [f"--property={key}={found[key]}" for key in SANDBOX if key in found and key not in ("PrivateUsers", "ProtectHome")]
    base.append("--property=ProtectKernelModules=yes")
    outside = tmp_path / "outside"
    outside.mkdir()
    home = Path.home() / f".zz-probe-{os.getpid()}"
    with capsys.disabled():
        print("\nPROBE home below /home:", os.path.realpath(Path.home()).startswith("/home/"), "temp folder below /home:",
              os.path.realpath(tmp_path).startswith("/home/"))
        print("\nPROBE os", Path("/etc/os-release").read_text().splitlines()[0], "systemd", sh("systemctl", "--version")[1].splitlines()[0])
        for key in ("kernel/apparmor_restrict_unprivileged_userns", "kernel/unprivileged_userns_clone", "user/max_user_namespaces"):
            path = Path("/proc/sys") / key
            print("PROBE", key, path.read_text().strip() if path.exists() else "absent")
        print("PROBE unshare -Ur", sh("unshare", "-Ur", "true"), "with mount", sh("unshare", "-Urm", "mount", "--bind", "/tmp", "/mnt"))
        manager = sh("systemctl", "--user", "show", "-p", "Version", "-p", "SystemState")
        print("PROBE manager", manager)
        script = ("touch %s/probe && echo data-ok; touch %s/probe && echo outside-ok; touch %s && echo home-ok; "
                  "readlink /proc/self/ns/mnt; readlink /proc/self/ns/user; cat /proc/self/uid_map; grep -c . /proc/self/mountinfo; "
                  "grep NoNewPrivs /proc/self/status; true") % (data, outside, home)
        print("PROBE outside", sh("readlink", "/proc/self/ns/mnt"), sh("readlink", "/proc/self/ns/user"), sh("grep", "-c", ".", "/proc/self/mountinfo"))
        sets = {"as the test (PrivateUsers=yes)": ["--property=PrivateUsers=yes", *base], "as the unit (no PrivateUsers)": base,
                "ProtectSystem alone": ["--property=ProtectSystem=strict"],
                "PrivateUsers alone": ["--property=PrivateUsers=yes"],
                "with ProtectHome=read-only too": ["--property=PrivateUsers=yes", "--property=ProtectHome=read-only", *base],
                "with ProtectHome, no PrivateUsers": ["--property=ProtectHome=read-only", *base]}
        for label, props in sets.items():
            for path in (data / "probe", outside / "probe", home):
                path.unlink(missing_ok=True)
            unit = f"zz-probe-{os.getpid()}-{abs(hash(label)) % 10000}"
            done = subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--pipe", f"--unit={unit}",
                                   "--property=LogLevelMax=debug", *props, "/bin/sh", "-c", script], capture_output=True, text=True, timeout=60)
            words = done.stdout.split()
            print("PROBE", label, "exit", done.returncode, [w for w in words if w.endswith("-ok")], done.stdout.strip().splitlines()[-6:],
                  done.stderr.strip()[-200:])
            log = sh("journalctl", "--user", "-u", unit, "--no-pager", "-o", "cat", "-n", "20")
            log = log if log[1] and "No entries" not in log[1] else sh("sudo", "-n", "journalctl", "--no-pager", "-o", "cat", "-n", "40", f"_SYSTEMD_USER_UNIT={unit}.service")
            print("PROBE   journal", repr(log[1].replace(str(tmp_path), "<tmp>").replace(str(Path.home()), "<home>")[-900:]), log[2][-120:])
        home.unlink(missing_ok=True)
        print("PROBE temp folder lies under /home:", str(tmp_path).startswith("/home/"))
        if os.environ.get("GITHUB_ACTIONS"):
            # A throw-away machine: the kernel's restriction as a default Ubuntu 24.04 has it, and a place outside /home.
            place = Path("/srv/zz-probe")
            print("PROBE place", sh("sudo", "-n", "install", "-d", "-m", "777", str(place)))
            for value in ("0", "1"):
                print("PROBE restriction", sh("sudo", "-n", "sysctl", "-w", f"kernel.apparmor_restrict_unprivileged_userns={value}")[1])
                for label, props in sets.items():
                    for path in (data / "probe", outside / "probe", home, place / "probe"):
                        path.unlink(missing_ok=True)
                    done = subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--pipe", *props, "/bin/sh", "-c",
                                           f"touch {place}/probe && echo srv-ok; " + script], capture_output=True, text=True, timeout=60)
                    print("PROBE restriction", value, "|", label, "| exit", done.returncode, [w for w in done.stdout.split() if w.endswith("-ok")],
                          done.stderr.strip()[-160:].replace(str(tmp_path), "<tmp>").replace(str(Path.home()), "<home>"))
            home.unlink(missing_ok=True)
            sh("sudo", "-n", "sysctl", "-w", "kernel.apparmor_restrict_unprivileged_userns=0")
