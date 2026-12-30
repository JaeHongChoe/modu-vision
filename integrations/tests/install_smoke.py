"""Smoke run of an installed line PC environment.

The interpreter running this script is the one under test (the venv made from the offline
wheels). It checks that only the locked distributions are installed, imports what the gateway
and the collector load, converts a Bayer frame, finds the fake GigE camera when the GenICam
tools are given, and runs five parts on every PLC protocol through the real gateway process,
auditing each reject against the model's verdict on that part's own frame. A pass of the model must reach
the PLC as a recheck: this release passes no part.

    python install_smoke.py <lock file> <work folder>
"""
import asyncio
import importlib
from importlib import metadata
import os
from pathlib import Path
import re
import subprocess
import sys
import time

MODES = ("modbus-server", "modbus-client", "opcua-server", "melsec-3e", "melsec-3e-ascii", "xgt-fenet",
         "ethernet-ip", "ethernet-ip-io")
MODULES = ("pymodbus", "asyncua", "cryptography", "numpy", "PIL.Image", "harvesters.core", "genicam.genapi",
           "paho.mqtt.client", "zxingcpp", "mqtt_output", "part_code", "gateway", "families", "enip_io", "doctor", "collector", "sources", "pixels")


def normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_matches_lock(lock):
    locked = {normal(m.group(1)): m.group(2) for m in re.finditer(r"^([A-Za-z0-9_.-]+)==(\S+)", lock.read_text(encoding="utf-8"), re.M)}
    present = {normal(d.metadata["Name"]): d.version for d in metadata.distributions()}
    present.pop("pip", None)
    assert present == locked, f"installed {sorted(set(present.items()) ^ set(locked.items()))}"
    print(f"installed = lock: {len(locked)} distributions")


def bayer_frame():
    from pixels import to_jpeg
    width, height = 64, 48
    data = bytes((x * 4 + y) % 256 for y in range(height) for x in range(width))
    jpeg = to_jpeg("BayerRG8", data, width, height)
    assert jpeg[:2] == b"\xff\xd8"
    print("BayerRG8 64x48 -> JPEG", len(jpeg), "bytes")


def fake_camera():
    producer, fake = os.environ.get("MODU_GENTL_PRODUCER"), os.environ.get("MODU_FAKE_GV")
    if not (producer and fake):
        print("GenICam: skipped (no producer given)")
        return
    from sources import GenicamSource
    process = subprocess.Popen([fake, "-i", "127.0.0.1", "-s", "MODUSMOKE1"], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 15
        while time.monotonic() < end:
            try:
                devices = GenicamSource(producer).discover()
                if any(d["serial"] == "MODUSMOKE1" for d in devices):
                    print("GenICam: fake camera found through Harvesters", devices)
                    return
            except Exception:
                pass
            time.sleep(.3)
        raise AssertionError("GenICam: fake camera not found")
    finally:
        process.kill()
        process.wait(5)


async def parts(mode, folder):
    from linesim import Line, audit
    plan = lambda seq: ("reject" if seq % 3 == 0 else "pass", "now")
    async with Line(mode, folder, plan=plan) as line:
        await line.warm()
        for seq in range(1, 6):
            await line.ladder.cycle(seq)
        outputs = [entry["output"] for entry in line.ladder.outputs]
        wrong = audit(line.ladder.outputs, line.stub, line.camera)
    expected = ["reject" if seq % 3 == 0 else "recheck" for seq in range(1, 6)]
    assert not wrong and outputs == expected, (mode, outputs, wrong)
    print(f"{mode}: {outputs} audit clean")


def main(lock, work):
    print("python", sys.version.split()[0], "prefix", "venv" if sys.prefix != sys.base_prefix else "system")
    assert sys.prefix != sys.base_prefix, "run this with the line PC venv's python"
    installed_matches_lock(Path(lock))
    for name in MODULES:
        importlib.import_module(name)
    print("imports:", ", ".join(MODULES))
    bayer_frame()
    fake_camera()
    for mode in MODES:
        asyncio.run(parts(mode, Path(work) / mode))
    print("smoke passed")


if __name__ == "__main__":
    main(*sys.argv[1:3])
