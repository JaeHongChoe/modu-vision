"""Observe the real command from outside its process group and installation."""
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

step, *command = sys.argv[1:]
root = Path(os.environ["LIFE"])
data = Path(os.environ["MV_DATA"])
log = root / (step + ".log")
start = time.monotonic()
initial = least = shutil.disk_usage(".").free
down = 0


def child_has(parent, argument):
    # Read only the immediate children of our own upgrade shell.
    try:
        children = Path(f"/proc/{parent}/task/{parent}/children").read_text(encoding="utf-8").split()
        for pid in children:
            if argument in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0"):
                return True
    except (FileNotFoundError, ProcessLookupError):
        pass
    return False


def writing():
    for p in (data / "backups").glob(".backup-*"):
        try:
            if p.suffix == "" and p.stat().st_size > 1024:
                return True
        except FileNotFoundError:
            continue
    return False


injected = False
port = socket.socket()
port.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
with log.open("wb") as output:
    job = subprocess.Popen(command, stdout=output, stderr=output, start_new_session=True)
    while job.poll() is None:
        tick = time.monotonic()
        least = min(least, shutil.disk_usage(".").free)
        code = subprocess.call(["curl", "-sf", "--max-time", "1", "--cacert", data / "tls/server.crt",
                                "https://localhost:8443/health"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(25):
            if injected or job.poll() is not None:
                break
            if ((step == "kill-backup" and writing())
                    or (step == "kill-install" and child_has(job.pid, b"deploy/install"))
                    or (step == "kill-migrated" and child_has(job.pid, b"backend.webhook_transport"))):
                # start_new_session isolates every upgrade child from both the runner and systemd.
                if os.getpgid(job.pid) != job.pid:
                    raise RuntimeError("upgrade has no process group of its own")
                os.killpg(job.pid, signal.SIGKILL)
                injected = True
            elif step == "fill" and writing():
                with (data / "backups/filler").open("wb", buffering=0) as filler:
                    os.posix_fallocate(filler.fileno(), 0, max(1, shutil.disk_usage(data).free - 64 * 1024**2))
                    filler.seek(0, os.SEEK_END)
                    for size in (1024**2, 4096):
                        try:
                            while True:
                                filler.write(bytes(size))
                        except OSError as exc:
                            if exc.errno != 28:
                                raise
                print(f"RESULT {step}: data volume free={shutil.disk_usage(data).free}")
                injected = True
            elif step == "port" and writing():
                port.bind(("127.0.0.1", 8443))
                port.listen()
                injected = True
            time.sleep(.02)
        if injected:
            time.sleep(.5)
        if code:
            down += time.monotonic() - tick
if step.startswith("kill-") or step in ("fill", "port"):
    port.close()
    if not injected:
        print(f"FAILED {step}: missed interruption window")
        (root / "failed").touch()
print(f"RESULT {step}: exit={job.returncode} elapsed={time.monotonic()-start:.1f}s downtime={down/60:.3f}min "
      f"start_free={initial} peak_extra={initial-least} bytes")
lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
for i, line in enumerate(lines):
    if step != "return-list" and i < len(lines)-6 and not re.search(r'동의|확인하고|교체 예정|직접 만든 인증서|\?|--ack-|--accept-loss|부족|목록|--approve-', line):
        continue
    if not re.search(r'onnxruntime:Default|RuntimeWarning|://|\d+\.\d+\.\d+\.\d+|password|token|secret|key=|^\w+=', line, re.I):
        line = re.sub(r"\b[A-Z][A-Z_0-9]*=\S+", "[setting]", line)
        print(f"RESULT {step}: {line[:280]}")
sys.exit(job.returncode)
