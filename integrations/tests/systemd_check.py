"""Both systemd user units, started by systemd, driving a line end to end.

    python systemd_check.py <wheel folder> <work folder>     (MODU_MEDIAMTX and MODU_FFMPEG set)

A private `systemd --user` manager cannot start on the development server (its cgroup is not
delegated to the account), so the shipped unit files run as transient units of the account's
running user manager. Every line of each unit's [Service] section becomes a systemd-run
property with %h replaced by a home folder inside the work folder; only the log goes to a file
in that folder. Nothing is written to the account's unit folders, no manager-wide command
(daemon-reload, reset-failed without a name) is used, and only units named here are queried,
killed or stopped.

The home folder holds what the manual installs: a venv made from the offline wheels with hashes
required, the gateway (with the SDK), the collector, site.toml, camera.toml and key.env. The
camera is an RTSP server on loopback, the PLC a Modbus server simulator (the gateway in
modbus-client mode, so the not-ready frame written on stop can be read back from PLC memory)
and the inference server a stub that passes any real camera frame.
"""
import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
INTEGRATIONS = HERE.parent
sys.path[:0] = [str(HERE), str(INTEGRATIONS / "gateway"), str(INTEGRATIONS / "collector")]

from linesim import InferenceStub, Ladder, MemoryPlc  # noqa: E402
from test_rtsp import Publisher, RtspServer  # noqa: E402

SUFFIX = str(os.getpid())
UNITS = {"gateway": f"modu-line-check-{SUFFIX}.service", "collector": f"modu-collector-check-{SUFFIX}.service"}
INITIAL = [0, 0, 3, 0, 1] + [0] * 10


def sh(*args, check=True, env=None):
    done = subprocess.run(args, capture_output=True, encoding="utf-8", env=env, timeout=600)
    if check and done.returncode != 0:
        raise RuntimeError(f"{args}: {done.returncode} {done.stdout} {done.stderr}")
    return done


class Background:
    def __enter__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        return self

    def run(self, coroutine, timeout=30):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


def install(home, wheels):
    """The manual's install steps, into `home` instead of the service account's home."""
    dest, cfg = home / ".local/share/modu-line", home / ".config/modu-line"
    for folder in (dest / "gateway", dest / "collector", cfg, home / ".config/systemd/user",
                   home / ".local/state/modu-line/spool"):
        folder.mkdir(parents=True, exist_ok=True)
    base = getattr(sys, "_base_executable", sys.executable)
    # This script's own PYTHONPATH must not leak into the install, or pip finds the packages
    # already "installed" there and puts nothing in the venv.
    clean = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
    sh(base, "-m", "venv", str(dest / "venv"), env=clean)
    done = sh(str(dest / "venv/bin/python"), "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
              "--no-index", "--find-links", wheels, "--require-hashes", "-r",
              str(INTEGRATIONS / "gateway/constraints-linux-py313.txt"), env=clean)
    assert "Successfully installed" in done.stdout, done.stdout
    for source, target in ((INTEGRATIONS / "gateway", dest / "gateway"),
                           (INTEGRATIONS / "python/modu_line", dest / "gateway/modu_line"),
                           (INTEGRATIONS / "collector", dest / "collector")):
        shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    for unit in ("gateway/modu-line.service", "collector/modu-collector.service"):
        shutil.copy(INTEGRATIONS / unit, home / ".config/systemd/user")
    return dest, cfg


def verify(home):
    units = sorted(str(p) for p in (home / ".config/systemd/user").glob("*.service"))
    done = sh("systemd-analyze", "--user", "verify", *units, check=False, env={**os.environ, "HOME": str(home)})
    return {"returncode": done.returncode, "output": (done.stdout + done.stderr).strip()}


def service_lines(unit_file, home):
    section, lines = None, []
    for line in Path(unit_file).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Service]" and "=" in line:
            lines.append(line.replace("%h", str(home)))
    return lines


def start(unit_file, name, home, log):
    lines = service_lines(unit_file, home)
    command = next(line.split("=", 1)[1] for line in lines if line.startswith("ExecStart="))
    properties = [f"--property={line}" for line in lines if not line.startswith("ExecStart=")]
    properties += [f"--property=StandardOutput=append:{log}", f"--property=StandardError=append:{log}"]
    sh("systemd-run", "--user", f"--unit={name}", f"--setenv=HOME={home}", *properties, "--", *command.split())


def show(name, *props):
    out = sh("systemctl", "--user", "show", name, *[f"--property={p}" for p in props]).stdout
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


def wait(predicate, seconds, what):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = predicate()
        if value:
            return value
        time.sleep(.2)
    raise AssertionError(f"timed out: {what}")


def fresh_status(path, **expect):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if time.time() - data.get("updatedAt", 0) > 3:
        return None
    return data if all(data.get(k) == v for k, v in expect.items()) else None


def camera_ready(path, since=0.0):
    """Up and streaming since `since`: a free-running part armed before the stream's clock is
    trusted is a recheck, and the file a killed collector left behind does not count."""
    status = fresh_status(path, camera="up")
    return status if status and status.get("frames", 0) >= 30 and status["updatedAt"] > since else None


def parts(bg, ladder, stub, first, count):
    results = []
    for seq in range(first, first + count):
        entry = bg.run(ladder.cycle(seq, idle_timeout=20), timeout=60)
        # The model passes every part; no camera proves what it photographed, so the line must recheck it.
        words = entry["words"] or []
        record = stub.by_decision().get("".join(f"{w:04x}" for w in words[5:13]))
        ok = (words[4:5] == [0] and record is not None and record["key"].endswith(f"-{seq}") and record["is_jpeg"]
              and record["capture"] == "unproven")
        results.append({"seq": seq, "output": entry["output"], "own_frame": ok})
    return results


def main(wheels, work):
    work = Path(work)
    shutil.rmtree(work, ignore_errors=True)
    home = work / "home"
    report = {"units": UNITS}
    dest, cfg = install(home, wheels)
    report["verify"] = verify(home)
    rtsp = RtspServer(work)
    rtsp.start()
    publisher = Publisher(work, rtsp.url(), "h264")
    stub = InferenceStub()
    stub.default_want = "pass"
    stub.start()
    state = home / ".local/state/modu-line"
    started = []
    with Background() as bg:
        plc = bg.run(MemoryPlc("modbus-client").start())
        host, port = plc.gateway_endpoint()
        try:
            (cfg / "site.toml").write_text(
                f'mode = "modbus-client"\nhost = "{host}"\nport = {port}\ninference_url = "{stub.url}"\n'
                f'spool = "{state}/spool"\nstatus_file = "{state}/gateway-status.json"\n'
                "watchdog = 1\ndeadline = 4\npoll = 0.02\n", encoding="utf-8")
            (cfg / "camera.toml").write_text(
                f'spool = "{state}/spool"\nstatus_file = "{state}/collector-status.json"\n\n[camera]\n'
                f'kind = "rtsp"\nurl = "{rtsp.url()}"\nffmpeg = "{os.environ["MODU_FFMPEG"]}"\nsettle_s = 0.3\n', encoding="utf-8")
            (cfg / "key.env").write_text("MODU_LINE_KEY=systemd-check-key\n", encoding="utf-8")
            (cfg / "key.env").chmod(0o600)
            wait(lambda: len(publisher.made()) > 30, 20, "RTSP publisher")

            start(INTEGRATIONS / "collector/modu-collector.service", UNITS["collector"], home, work / "collector.log")
            started.append(UNITS["collector"])
            start(INTEGRATIONS / "gateway/modu-line.service", UNITS["gateway"], home, work / "gateway.log")
            started.append(UNITS["gateway"])
            report["properties"] = {role: show(name, "ActiveState", "NoNewPrivileges", "UMask", "Restart",
                                               "RestartUSec", "EnvironmentFiles", "ExecStart")
                                    for role, name in UNITS.items()}
            wait(lambda: camera_ready(state / "collector-status.json"), 30, "collector streaming")
            ladder = Ladder(plc, part_deadline=6.0, gateway_watchdog=1.5)
            bg.run(ladder.__aenter__())
            report["steady"] = parts(bg, ladder, stub, 1, 5)

            sh("systemctl", "--user", "kill", "--signal=SIGKILL", "--kill-who=main", UNITS["collector"])
            wait(lambda: show(UNITS["collector"], "NRestarts")["NRestarts"] == "1", 15, "collector restart")
            restarted = time.time()
            wait(lambda: camera_ready(state / "collector-status.json", restarted), 30, "collector streaming again")
            report["after_collector_sigkill"] = {"NRestarts": 1, "parts": parts(bg, ladder, stub, 6, 3)}

            sh("systemctl", "--user", "kill", "--signal=SIGKILL", "--kill-who=main", UNITS["gateway"])
            wait(lambda: show(UNITS["gateway"], "NRestarts")["NRestarts"] == "1", 15, "gateway restart")
            report["after_gateway_sigkill"] = {"NRestarts": 1, "parts": parts(bg, ladder, stub, 9, 3)}

            report["file_modes"] = {p.name: oct(p.stat().st_mode & 0o777)
                                    for p in (state / "gateway-status.json", state / "collector-status.json")}
            bg.run(ladder.__aexit__(None, None, None))
            sh("systemctl", "--user", "stop", UNITS["gateway"])
            report["plc_words_after_stop"] = bg.run(plc.read())
            sh("systemctl", "--user", "stop", UNITS["collector"])
            started.clear()
            report["log_tail"] = {name: (work / f"{name}.log").read_text(encoding="utf-8").splitlines()[-4:]
                                  for name in ("gateway", "collector")}
        finally:
            for name in started:
                sh("systemctl", "--user", "stop", name, check=False)
            for name in UNITS.values():
                sh("systemctl", "--user", "reset-failed", name, check=False)
            report["left_running"] = [name for name in UNITS.values()
                                      if sh("systemctl", "--user", "is-active", name, check=False).stdout.strip()
                                      in ("active", "activating")]
            bg.run(plc.stop())
            publisher.stop()
            rtsp.kill()
            stub.stop()

    every = report["steady"] + report["after_collector_sigkill"]["parts"] + report["after_gateway_sigkill"]["parts"]
    report["ok"] = (report["verify"]["returncode"] == 0 and all(p["output"] == "recheck" and p["own_frame"] for p in every)
                    and report["plc_words_after_stop"][:5] == INITIAL[:5] and not report["left_running"]
                    and set(report["file_modes"].values()) == {"0o600"})
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
