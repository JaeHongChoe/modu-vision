"""Diagnosis only: what an open file does to the collector on this platform."""
import ctypes
import errno
import json
import os
from pathlib import Path
import threading
import time

import pytest

import collector as new
import diag_old_collector as old
import gateway
from test_collector import ScriptedSource, Reader, line  # noqa: F401


def say(*values):
    print("DIAG", *values, flush=True)


def reader(path, sharing):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0x80000000, sharing, None, 3, 0, None)
    assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
    return lambda: kernel.CloseHandle(ctypes.c_void_p(handle))


def camera_at(module, folder, mode="hardware", **kw):
    source = ScriptedSource()
    camera = module.Collector(source, module.Spool(folder, trigger=mode), trigger=mode, retrigger=0, **kw)
    camera.step(0)
    for n in range(5):
        source.shot(time.monotonic() - 2 + n * .1)
        camera.step(0)
    return camera, source


def part_of(frames, token="t-1"):
    part = gateway.Part(1, token, time.monotonic() + 5)
    frames.arm(part)
    time.sleep(.01)
    return part


def step(camera, source):
    try:
        while source.queue:
            camera.step(0)
        return "goes on"
    except Exception as error:
        return f"ends: {type(error).__name__} winerror {getattr(error, 'winerror', None)} errno {getattr(error, 'errno', None)}"


@pytest.mark.parametrize("stays", [False, True])
@pytest.mark.parametrize("which", ["old", "new"])
def test_place(line, monkeypatch, which, stays):  # noqa: F811
    camera, source = camera_at(dict(old=old, new=new)[which], line)
    part_of(gateway.SpoolFrames(line))
    r = Reader(monkeypatch, line, stays)
    source.shot(time.monotonic())
    outcome = step(camera, source)
    r.close()
    say("photo of the part held", "long" if stays else "one try", which, outcome, "tries", len(r.refused),
        "photo there", (line / "t-1.jpg").exists(), "left", [p.name for p in line.glob(".t-1*")],
        "apart", [p.name.split("-")[0:2] for p in (line / "unattributed").glob("t-1*")])


@pytest.mark.parametrize("sharing", [1, 3])
def test_free_run_next_frame(line, monkeypatch, sharing):  # noqa: F811
    """The reader holds the first temporary file and lets nobody write; the next frame is of the same part."""
    spool = new.Spool(line, trigger="free")
    part_of(gateway.SpoolFrames(line))
    armed, closers, write = spool.armed(), [], Path.write_bytes

    def written(self, data):
        write(self, data)
        if not closers:
            closers.append(reader(self, sharing))
    monkeypatch.setattr(Path, "write_bytes", written)
    first = spool.deliver(armed, b"one")
    try:
        second = spool.deliver(armed, b"two")
    except Exception as error:
        second = repr(error)
    closers[0]()
    say("free run, reader shares", sharing, "first", first, "second", second, "photo", (line / "t-1.jpg").exists(),
        "left", [p.name for p in line.glob(".t-1*")])


@pytest.mark.parametrize("held", [None, "read", "read+write"])
def test_second_frame_while_source_is_read(line, held):  # noqa: F811
    camera, source = camera_at(new, line)
    frames = gateway.SpoolFrames(line)
    part = part_of(frames)
    source.shot(time.monotonic())
    first = step(camera, source)
    taken = frames.take(part)[0]
    close = reader(line / "t-1.source", dict(read=1).get(held, 3)) if held else lambda: None
    source.shot(time.monotonic(), label="second")
    second = step(camera, source)
    marker = (line / "t-1.ambiguous").exists()
    confirmed = frames.confirm(part)
    close()
    say("second frame, .source read by another program:", held, "| first", first, "| second", second, "| marker", marker,
        "| the gateway confirms the one photo", confirmed, "| photo", taken, "| counted", camera.counts["ambiguous"])


@pytest.mark.parametrize("name", [".spool.lock", "armed.json"])
@pytest.mark.parametrize("sharing", [1, 3])
def test_other_files(line, name, sharing):  # noqa: F811
    camera, source = camera_at(new, line)
    frames = gateway.SpoolFrames(line)
    part_of(frames)
    with new.spool_lock(line, .1):
        pass
    close = reader(line / name, sharing)
    source.shot(time.monotonic())
    outcome = step(camera, source)
    close()
    say(name, "read by another program, shares", sharing, outcome, "photo", (line / "t-1.jpg").exists())
