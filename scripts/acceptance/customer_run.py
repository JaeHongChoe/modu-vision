"""Observe the real command from outside its process group and installation."""
import os
import re
import shutil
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
with log.open("wb") as output:
    job = subprocess.Popen(command, stdout=output, stderr=output, start_new_session=True)
    while job.poll() is None:
        tick = time.monotonic()
        least = min(least, shutil.disk_usage(".").free)
        code = subprocess.call(["curl", "-sf", "--max-time", "1", "--cacert", data / "tls/server.crt",
                                "https://localhost:8443/health"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(.5)
        if code:
            down += time.monotonic() - tick
print(f"RESULT {step}: exit={job.returncode} elapsed={time.monotonic()-start:.1f}s downtime={down/60:.3f}min "
      f"start_free={initial} peak_extra={initial-least} bytes")
lines = log.read_text(errors="replace").splitlines()
for i, line in enumerate(lines):
    if i < len(lines)-6 and not re.search(r'동의|확인하고|\?|--ack-|--accept-loss|부족|목록|--approve-', line):
        continue
    if not re.search(r'://|\d+\.\d+\.\d+\.\d+|password|token|secret|key=|^\w+=', line, re.I):
        print(f"RESULT {step}: {line[:280]}")
sys.exit(job.returncode)
