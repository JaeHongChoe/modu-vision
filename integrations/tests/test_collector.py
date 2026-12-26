"""Collector rules: pixel decoding, and which frame becomes which part.

The binding tests drive the real Collector and Spool with a scripted source, so the times
of every frame are chosen by the test. The camera and stream integrations are in
test_gige.py (Aravis fake GigE camera through Harvesters) and test_rtsp.py (MediaMTX and
ffmpeg).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import base64
from contextlib import contextmanager, nullcontext
import ctypes
import errno
import os
import hashlib
from io import BytesIO
import json
from pathlib import Path
import random
import threading
import time

import numpy as np
from PIL import Image
import pytest

from collector import Clock, Collector, Connection, Spool, load
from gateway import Part, SpoolFrames
import line_platform
from linesim import lock_file_in_use, read_status
from pixels import FORMATS, demosaic, to_jpeg, to_rgb
from sources import CameraLost, Frame, onvif_stream_uri, username_token, with_credentials


# --------------------------------------------------------------------------- pixels

def mosaic(rgb, pattern):
    height, width, _ = rgb.shape
    raw = np.zeros((height, width), dtype=rgb.dtype)
    for index, colour in enumerate(pattern):
        raw[index // 2::2, index % 2::2] = rgb[index // 2::2, index % 2::2, "RGB".index(colour)]
    return raw


@pytest.mark.parametrize("pattern,name", [("RGGB", "BayerRG8"), ("GRBG", "BayerGR8"), ("GBRG", "BayerGB8"), ("BGGR", "BayerBG8")])
def test_bayer_patterns_recover_a_flat_colour_exactly(pattern, name):
    rgb = np.zeros((6, 8, 3), dtype=np.uint8)
    rgb[...] = (200, 100, 50)
    out = to_rgb(name, mosaic(rgb, pattern).tobytes(), 8, 6)
    assert (out == rgb).all()


def test_bayer_pattern_is_not_confused_with_its_neighbour():
    rgb = np.zeros((4, 4, 3), dtype=np.uint8)
    rgb[..., 0] = 255                     # pure red
    raw = mosaic(rgb, "RGGB").tobytes()
    assert (to_rgb("BayerRG8", raw, 4, 4)[..., 0] == 255).all()
    assert (to_rgb("BayerBG8", raw, 4, 4)[..., 2] == 255).all()   # read with the wrong pattern it turns blue


def test_twelve_bit_bayer_scales_to_eight_bits():
    rgb = np.zeros((4, 4, 3), dtype=np.uint16)
    rgb[...] = (4095, 2048, 0)
    out = to_rgb("BayerGR12", mosaic(rgb, "GRBG").astype("<u2").tobytes(), 4, 4)
    assert (out == (255, 128, 0)).all()


@pytest.mark.parametrize("name,bits", [("Mono8", 8), ("Mono10", 10), ("Mono12", 12), ("Mono16", 16)])
def test_mono_keeps_grey_values(name, bits):
    top = (1 << bits) - 1
    values = np.array([0, top // 2, top, 1], dtype=np.uint8 if bits == 8 else "<u2")
    out = to_rgb(name, values.tobytes(), 2, 2)
    expected = [round(v * 255 / top) for v in values.astype(int)]
    assert out[..., 0].ravel().tolist() == expected
    assert (out[..., 0] == out[..., 1]).all() and (out[..., 1] == out[..., 2]).all()


def test_packed_or_wrong_layout_is_refused():
    with pytest.raises(ValueError, match="above 10 bits"):
        to_rgb("Mono10", np.array([1024, 0, 0, 0], dtype="<u2").tobytes(), 2, 2)
    with pytest.raises(ValueError, match="samples"):
        to_rgb("Mono12", bytes(6), 2, 2)
    with pytest.raises(ValueError, match="unsupported"):
        to_rgb("Mono12Packed", bytes(6), 2, 2)
    with pytest.raises(ValueError):
        demosaic(np.zeros((1, 4)), "RGGB")


def test_rgb_and_bgr_and_jpeg():
    pixel = np.array([[[10, 20, 30]]], dtype=np.uint8)
    assert to_rgb("RGB8", pixel.tobytes(), 1, 1).tolist() == [[[10, 20, 30]]]
    assert to_rgb("BGR8", pixel.tobytes(), 1, 1).tolist() == [[[30, 20, 10]]]
    jpeg = to_jpeg("Mono8", bytes([128]) * 64, 8, 8)
    image = Image.open(BytesIO(jpeg))
    assert image.size == (8, 8) and image.format == "JPEG"
    assert {"Mono8", "Mono10", "Mono12", "BayerRG8", "BayerBG12"} <= set(FORMATS)


# --------------------------------------------------------------------------- binding

EPOCH = 1000.0  # host monotonic time minus camera time
LAG = .004      # exposure to arrival on an idle link


class ScriptedSource:
    """A camera whose frames the test places in time. Offsets are seconds after arming."""

    kind = "scripted"

    def __init__(self):
        self.queue = []
        self.is_open = False
        self.opens = 0
        self.triggers = []
        self.fail_next = None
        self.fail_open = 0

    def open(self):
        if self.fail_open:
            self.fail_open -= 1
            raise CameraLost("camera rebooting")
        self.is_open = True
        self.opens += 1

    def close(self):
        self.is_open = False

    def trigger(self):
        self.triggers.append(time.monotonic())

    def drain(self):
        self.queue = [f for f in self.queue if f.arrived > time.monotonic()]

    def check(self):
        return None

    def next(self, timeout):
        if self.fail_next is not None:
            error, self.fail_next = self.fail_next, None
            raise error
        now = time.monotonic()
        ready = [f for f in self.queue if f.arrived <= now]
        if ready:
            frame = min(ready, key=lambda f: f.arrived)
            self.queue.remove(frame)
            return frame
        time.sleep(min(timeout, .002))
        return None

    def add(self, arrived, *, device=None, label="x"):
        self.queue.append(Frame(arrived=arrived, jpeg=f"frame-{label}".encode(), pixel_format="JPEG",
                                device_seconds=device))

    def shot(self, arrived, *, label="x", jpeg=None, lag=LAG):
        """A frame stamped by the camera, `lag` seconds before it arrived."""
        self.queue.append(Frame(arrived=arrived, jpeg=jpeg if jpeg is not None else f"frame-{label}".encode(),
                                pixel_format="JPEG", device_seconds=arrived - lag - EPOCH))

    def warm(self, before, count=5):
        """Earlier frames of a running camera: they verify its clock before `before`."""
        for i in range(count):
            self.shot(before - .05 + i * .005, label="warm")


def arm(spool_dir, part, token, *, deadline=1.0):
    now = time.monotonic()
    payload = {"part": part, "token": token, "armedAt": now, "deadlineAt": now + deadline}
    (spool_dir / ".armed.tmp").write_text(json.dumps(payload), encoding="utf-8")
    (spool_dir / ".armed.tmp").replace(spool_dir / "armed.json")
    return now


def disarm(spool_dir):
    (spool_dir / "armed.json").write_text(json.dumps({"part": 0, "token": None}), encoding="utf-8")


def run_for(collector, seconds):
    """For this long, and until every frame that came in this time is dealt with: a machine or a disk that stands makes
    the collector late, and the frames wait in the camera's queue."""
    end = time.monotonic() + seconds
    while time.monotonic() < end or any(frame.arrived <= end for frame in collector.source.queue):
        assert time.monotonic() < end + 10, f"{len(collector.source.queue)} frames still wait"
        collector.step(wait=.002)
    collector.step(wait=.002)   # the time may have passed before the first one


def run_until(collector, ready, seconds=10):
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, "did not happen"
        collector.step(wait=.002)


def handle_all(collector, source, seconds=10):
    """Until the collector has dealt with every frame. A disk can stand for most of a second in one write (seen on
    Windows: 0.93 s); the frames behind it wait in the camera's queue and are not lost, they are only late."""
    end = time.monotonic() + seconds
    while source.queue:
        assert time.monotonic() < end, f"{len(source.queue)} frames still wait"
        collector.step(wait=.002)


@pytest.fixture
def line(tmp_path):
    spool = tmp_path / "spool"
    spool.mkdir()
    disarm(spool)
    return spool


def make(line, trigger, **kw):
    source = ScriptedSource()
    collector = Collector(source, Spool(line), trigger=trigger, reconnect_seconds=.05, **kw)
    collector.step()
    return source, collector


def make_software(line, **kw):
    """A software-triggered camera that photographed one part since it was opened. The photo of the first
    part after every opening is not used: an earlier collector's trigger may still be answered."""
    source, collector = make(line, "software", **kw)
    arm(line, 1, "run-1-1")
    collector.step()
    assert len(source.triggers) == 1
    source.add(time.monotonic(), label="first")
    collector.step()
    assert (line / "run-1-1.untimed").exists() and not (line / "run-1-1.jpg").exists()
    disarm(line)
    collector.step()
    source.triggers.clear()
    return source, collector


def test_hardware_trigger_takes_the_first_frame_after_arming_and_marks_a_second(line):
    source, collector = make(line, "hardware")
    source.warm(time.monotonic() - .1)
    run_for(collector, .02)
    at = arm(line, 7, "run-1-7")
    source.shot(at - .05, label="before")        # captured before the part was armed
    source.shot(at + .02, label="ours")
    source.shot(at + .06, label="second")
    run_for(collector, .15)
    assert (line / "run-1-7.jpg").read_bytes() == b"frame-ours"
    assert (line / "run-1-7.ambiguous").exists()
    assert collector.counts["too_early"] == 1 and collector.counts["ambiguous"] == 1


@pytest.mark.parametrize("stamped", [False, True])
def test_hardware_trigger_without_a_verified_camera_clock_is_a_recheck(line, stamped):
    """No camera timestamp, or too few frames to verify the delay: the exposure time is unknown,
    so a frame that may come from an earlier trigger is never handed to this part."""
    source, collector = make(line, "hardware")
    at = arm(line, 7, "run-1-7")
    add = source.shot if stamped else source.add
    add(at + .02, label="ours")
    add(at + .04, label="second")
    run_for(collector, .1)
    assert not (line / "run-1-7.jpg").exists()
    assert (line / "run-1-7.untimed").exists() and (line / "run-1-7.ambiguous").exists()
    assert collector.counts["untimed"] == 1 and collector.counts["delivered"] == 0
    assert collector.timestamps is stamped and not collector.clock.trusted()


def test_frames_without_an_armed_part_are_dropped(line):
    source, collector = make(line, "hardware")
    now = time.monotonic()
    source.add(now + .01)
    source.add(now + .02)
    run_for(collector, .08)
    assert collector.counts["no_part"] == 2
    assert not list(line.glob("*.jpg"))


@pytest.mark.parametrize("warm", [True, False])
def test_camera_timestamp_decides_capture_time_not_arrival(line, warm):
    """A frame exposed before arming but transferred late belongs to no part.

    Without earlier frames the late frame is the first the clock sees: its whole delay would
    be taken for the path's delay and the frame dated after arming. It is a recheck instead."""
    source, collector = make(line, "hardware")
    offset = 1000.0
    if warm:
        # Teach the clock the camera's offset with frames that arrive 5 ms after capture.
        now = time.monotonic()
        for i in range(5):
            source.add(now + .005 + i * .004, device=now + i * .004 - offset)
        run_for(collector, .05)
    at = arm(line, 8, "run-1-8")
    source.add(at + .03, device=at - .02 - offset, label="old")     # captured 20 ms before arming
    source.add(at + .05, device=at + .04 - offset, label="ours")
    run_for(collector, .12)
    if warm:
        assert (line / "run-1-8.jpg").read_bytes() == b"frame-ours"
        assert not (line / "run-1-8.ambiguous").exists()
    else:
        assert not (line / "run-1-8.jpg").exists()
        assert (line / "run-1-8.untimed").exists()


def stamped(arrived, device):
    return Frame(arrived=arrived, jpeg=b"x", pixel_format="JPEG", device_seconds=device)


def test_clock_dates_a_queued_frame_by_its_timestamp_and_its_floor_rises_slowly():
    clock = Clock()
    for i in range(5):
        assert clock.captured(stamped(100 + i * .1 + .05, i * .1)) == pytest.approx(100 + i * .1 + .05)
    assert clock.trusted_since() == pytest.approx(100.45)
    # Made at camera time 0.5, held one second in a network buffer: dated when it was made.
    assert clock.captured(stamped(101.55, .5)) == pytest.approx(100.55, abs=.01)
    # A stream that stays a second behind is still dated early a minute later (floor creeps 0.5 %).
    for i in range(600):
        captured = clock.captured(stamped(101.65 + i * .1, .6 + i * .1))
    assert 101.65 + 599 * .1 - captured > .6
    # Camera time going backwards means the camera or stream restarted: the mapping starts again.
    clock.captured(stamped(200, 3.0))
    assert clock.trusted_since() == float("inf")


def test_clock_is_not_verified_by_a_first_frame_that_waited_in_a_queue():
    clock = Clock()
    # The first frame, made at camera time 0, sat 0.3 s in a buffer. The next ones arrive 4 ms
    # after capture. Taking the first delay as the path's would date old frames 0.3 s too late.
    assert clock.captured(stamped(100.3, 0.0)) == pytest.approx(100.3)
    for i in range(4, 8):
        clock.captured(stamped(100 + i * .1 + .004, i * .1))
    assert not clock.trusted()                    # the drop discarded the agreement so far
    clock.captured(stamped(100.804, .8))
    assert clock.trusted() and clock.trusted_since() == pytest.approx(100.804)
    # Dated with the verified delay, a frame made at camera time 0.85 and held 0.35 s is old.
    assert clock.captured(stamped(101.2, .85)) == pytest.approx(100.854, abs=.005)


@pytest.mark.parametrize("seconds, untrusted", [(1, 0), (10, 5)])
def test_one_uneven_delay_and_the_time_between_parts(seconds, untrusted):
    """What one photo that comes 30 ms late costs. A second after the last one it can only have waited: the known delay
    stays, and so does the check. After 10 s the drift of the two clocks (5 ms a second) could explain it as well: the
    check starts again with it, and once more with the next usual photo. The late part and the four after it are
    rechecks, the fifth is judged."""
    clock, lags, trusted = Clock(), [.005] * 5 + [.035] + [.005] * 7, []
    for n, lag in enumerate(lags):
        made = n * seconds
        clock.captured(stamped(100 + made + lag, made))
        trusted.append(clock.trusted())
    assert trusted == [False] * 4 + [True] + [False] * untrusted + [True] * (8 - untrusted)


@pytest.mark.parametrize("trigger", ["hardware", "software"])
def test_a_photo_without_a_part_that_waits_for_its_file_does_not_cost_the_next_part_its_photo(line, monkeypatch, trigger):
    """A file in use holds the collector's loop up to LOCK_SECONDS. A photo's arrival is noted where it is received, not
    in this loop: the camera clock stays verified, and the next part only starts later by that time."""
    source, collector = make(line, trigger) if trigger == "hardware" else make_software(line)
    source.warm(time.monotonic() - .1)
    run_for(collector, .02)
    keep, armed = collector.spool.unattributed, []

    def slow(*args, **kwargs):
        """The next part is armed while the loop stands, and a camera on the PLC's line answers in that time."""
        armed.append(arm(line, 2, "run-1-2", deadline=5))
        if trigger == "hardware":
            source.shot(armed[0] + LAG + .01, label="ours")
        time.sleep(line_platform.LOCK_SECONDS)
        return keep(*args, **kwargs)
    monkeypatch.setattr(collector.spool, "unattributed", slow)
    source.shot(time.monotonic(), label="nobody")
    end, shot = time.monotonic() + 4, trigger == "hardware"
    while time.monotonic() < end and not (line / "run-1-2.jpg").exists():
        collector.step(wait=.002)
        if source.triggers and not shot:
            shot = True
            source.shot(time.monotonic() + LAG, label="ours")
    assert len(armed) == 1 and collector.clock.trusted() and collector.counts["untimed"] == (trigger == "software")
    assert (line / "run-1-2.jpg").read_bytes() == b"frame-ours", collector.counts


@pytest.mark.parametrize("native", [False, pytest.param(True, marks=pytest.mark.skipif(
    os.name != "nt", reason="a program that shares only reading keeps others out on Windows only"))])
def test_a_lock_file_in_use_costs_the_part_of_that_moment_its_photo_and_no_other(line, monkeypatch, native):
    source, collector = make(line, "hardware")
    source.warm(time.monotonic() - .1)
    run_for(collector, .02)

    def photo(part, done):
        source.shot(arm(line, part, f"run-1-{part}", deadline=5) + LAG + .01, label=f"part{part}")
        end = time.monotonic() + 4
        while time.monotonic() < end and not done():
            collector.step(wait=.002)
    with lock_file_in_use(line, native, monkeypatch):
        photo(2, lambda: any((line / "unattributed").glob("run-1-2*")))
    assert not (line / "run-1-2.jpg").exists()   # no photo, so the part is a recheck; the photo is inspected apart
    assert [path.read_bytes() for path in (line / "unattributed").glob("run-1-2*")] == [b"frame-part2"]
    photo(3, (line / "run-1-3.jpg").exists)
    assert (line / "run-1-3.jpg").read_bytes() == b"frame-part3" and collector.camera == "up", collector.counts


def test_a_photo_in_use_does_not_keep_the_spool_lock_from_the_gateway(line, monkeypatch):
    """The gateway asks for the lock just after the collector got it, and the file the collector places stays in use."""
    armed_at = arm(line, 2, "run-1-2", deadline=5)
    spool, placing, got = Spool(line), threading.Event(), []

    def refuse(source, target):
        placing.set()
        error = PermissionError(13, "in use", str(source), None, str(target))
        error.winerror = 32
        raise error

    def gateway_side():
        assert placing.wait(5)
        with line_platform.spool_lock(line, line_platform.LOCK_SECONDS) as held:
            got.append(held)
    waiter = threading.Thread(target=gateway_side)
    waiter.start()
    monkeypatch.setattr(line_platform.os, "replace", refuse)
    assert armed_at and not spool.deliver(spool.armed(), b"photo")
    waiter.join(5)
    assert got == [True]


def test_hardware_frame_of_an_expired_part_is_not_taken_for_the_next(line):
    """Part 1 closed without its frame; the frame arrives while part 2 is armed."""
    source, collector = make(line, "hardware")
    source.warm(time.monotonic() - .1)
    handle_all(collector, source)
    first = arm(line, 1, "run-1-1", deadline=.05)
    run_for(collector, .06)
    second = arm(line, 2, "run-1-2")
    source.queue.append(Frame(arrived=second + .01, jpeg=b"frame-old", pixel_format="JPEG",
                              device_seconds=first + .01 - LAG - EPOCH))
    handle_all(collector, source)
    assert not list(line.glob("run-1-2.*"))
    assert collector.counts["too_early"] == 1


def test_free_run_refuses_frames_that_waited_in_a_queue_even_when_they_arrive_late(line):
    """A one-way network hold releases old frames after arming: their timestamps date them."""
    source, collector = make(line, "free", settle=.05)
    now = time.monotonic()
    for i in range(8):
        source.add(now + i * .005, device=i * .005)
    run_for(collector, .1)
    at = arm(line, 11, "run-1-11")
    base = at - now
    # Frames made 50 to 10 ms before arming, delivered 100 ms after it in a burst.
    for k, made in enumerate((base - .05, base - .03, base - .01)):
        source.add(at + .1 + k * .001, device=made, label=f"old{k}")
    source.add(at + .16, device=base + .1, label="ours")
    run_for(collector, .25)
    assert (line / "run-1-11.jpg").read_bytes() == b"frame-ours"
    assert collector.counts["too_early"] >= 3


def test_free_run_needs_the_clock_trusted_before_arming(line):
    source, collector = make(line, "free", settle=.02)
    now = time.monotonic()
    at = arm(line, 12, "run-1-12")
    for i in range(10):
        source.add(at + .01 + i * .01, device=at - now + i * .01)
    run_for(collector, .2)
    assert not (line / "run-1-12.jpg").exists() and (line / "run-1-12.untimed").exists()


class PhotoFromBeforeTheTrigger(AssertionError):
    pass


def test_free_run_keeps_to_its_part_when_a_reconnected_stream_is_slower(line):
    """The delay of an RTSP stream is not a property of the installation: it is fixed anew at every connection.

    Measured with the real chain of test_rtsp.py at 15 frames a second: 2 to 8 whole frames (0.13 to 0.53 s), much the
    same for as long as the connection lasts. So a settle time longer than the delay measured at commissioning can be
    shorter than the delay after the next reconnect. The clock then dates every frame too late by the difference,
    trusts itself, and a photo taken before the part was armed, of the part before it, is used for this one.
    """
    source, collector = make(line, "free", settle=.3)

    def stream(lag):
        now = time.monotonic()
        for i in range(8):
            source.shot(now - .6 + i / 15, lag=lag)
        run_for(collector, .02)
        while source.queue:
            collector.step(wait=.002)

    stream(lag=3 / 15)                            # as commissioned: settle is longer than the delay
    assert collector.clock.trusted()
    source.fail_next = CameraLost("stream ended")
    while source.opens < 2:
        collector.step(wait=.002)
    stream(lag=6 / 15)
    assert collector.clock.trusted()
    at = arm(line, 13, "run-1-13", deadline=5)
    source.shot(at + .32, lag=6 / 15, label="before")   # taken 0.08 s before the part was armed
    source.shot(at + .75, lag=6 / 15, label="ours")
    while not (line / "run-1-13.jpg").exists() and time.monotonic() < at + 5:
        collector.step(wait=.002)
    # No photo at all would be a recheck and safe; a photo of the part before is not.
    if (line / "run-1-13.jpg").exists() and (line / "run-1-13.jpg").read_bytes() == b"frame-before":
        raise PhotoFromBeforeTheTrigger("the part was given a photo taken 0.08 s before it was armed")


def test_a_free_running_part_that_cannot_be_shown_a_photo_is_told_at_once(line):
    """The stream took 0.4 s to begin, so any frame may be that old: before this deadline none can be shown to be of the
    part. The stream is opened again, once, because it may begin sooner."""
    source, collector = make(line, "free", settle=.05)
    opened = time.monotonic()

    def stream(begin, seconds, lag=.02):
        for i in range(int(seconds * 100)):
            source.shot(begin + i * .01, lag=lag)

    stream(opened + .4, .5)
    run_for(collector, .5)
    at = arm(line, 1, "run-1-1", deadline=.3)
    while not (line / "run-1-1.untimed").exists():
        assert time.monotonic() < at + .2
        collector.step(wait=.002)
    disarm(line)
    source.queue.clear()
    while source.opens < 2:
        collector.step(wait=.002)
    stream(time.monotonic() + .01, 5)
    run_for(collector, .1)
    arm(line, 2, "run-1-2", deadline=1)
    run_until(collector, (line / "run-1-2.jpg").exists)
    assert (line / "run-1-2.jpg").exists() and source.opens == 2


@pytest.mark.parametrize("change", ["none", "slow camera", "fast camera", "restarted"])
def test_the_bound_of_a_connection_never_dates_a_frame_too_late(change):
    """Whatever constant delay the path has, and whether the first frames waited longer or not."""
    rng = random.Random(change)
    for _ in range(200):
        opened, delay = 100.0, rng.uniform(0, 3)
        queue, drift = rng.choice([0, rng.uniform(0, 2)]), {"slow camera": 1, "fast camera": -1}.get(change, 0) * rng.uniform(0, 1e-3)
        connection, taken, epoch, arrived = Connection(opened), opened + rng.uniform(0, 1), rng.uniform(-1e5, 1e5), 0
        for i in range(200):
            taken += rng.uniform(.02, .2)
            if change == "restarted" and i == 100:
                epoch -= 1000
            arrived = max(arrived, taken + delay + max(0, queue - i * .05))
            shown = connection.captured(Frame(arrived=arrived, jpeg=b"", pixel_format="JPEG",
                                              device_seconds=epoch + (taken - opened) * (1 - drift)))
            assert shown <= taken + 1e-6
    assert connection.captured(Frame(arrived=arrived + 1, jpeg=b"", pixel_format="JPEG", device_seconds=None)) == float("-inf")


def test_a_photo_without_a_part_carries_the_run_it_was_taken_in(line):
    """A frame that may be from before the run began carries none: nobody sends it."""
    def publish(run):
        (line / "armed.json").write_text(json.dumps({"part": 0, "token": None, "run": run}), encoding="utf-8")

    def runs():
        return sorted(str(line_platform.run_of(path.name)) for path in (line / "unattributed").iterdir())

    publish("production")
    source, collector = make(line, "hardware")
    source.warm(time.monotonic() + .1)
    handle_all(collector, source)
    assert runs() == ["production"] * 5
    old = time.monotonic()
    publish("a" * 16)
    collector.step()
    source.shot(time.monotonic(), lag=time.monotonic() - old + LAG)
    source.shot(time.monotonic() + .05)
    handle_all(collector, source)
    assert runs() == ["None", "a" * 16] + ["production"] * 5


class Reader:
    """Another program (a virus scanner, a backup) opens the photo while it still has its temporary name, in the folder
    ``where``. Windows refuses to rename or remove a file that is open like this. It lets go after the first refusal,
    or with ``stays`` only when `close` is called. Only the refusal of a photo counts: that of another file, for instance
    of armed.json while the collector reads it, neither lets the photo go nor keeps it from being held. With
    ``armed_first`` the next armed.json is refused once, before any photo comes."""

    def __init__(self, monkeypatch, where, stays, armed_first=False):
        self.held, self.refused, self.renamed, self.others = [], [], [], []
        write, replace = Path.write_bytes, os.replace

        def written(path, data):
            count = write(path, data)
            if path.parent == where and ".jpg" in path.name and not self.refused:
                self.held.append(open(path, "rb"))
            return count

        def rename(source, target):
            nonlocal armed_first
            try:
                if armed_first and Path(target).name == "armed.json":
                    armed_first = False
                    with open(target, "rb"):
                        replace(source, target)
                else:
                    replace(source, target)
                self.renamed.append(Path(target))
            except PermissionError:
                if ".jpg" not in Path(source).name:
                    self.others.append(Path(source).name)
                    raise
                self.refused.append(Path(source))
                if not stays:
                    self.close()
                raise

        monkeypatch.setattr(Path, "write_bytes", written)
        monkeypatch.setattr(os, "replace", rename)

    def close(self):
        while self.held:
            self.held.pop().close()


on_windows = pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to rename a file that is open")


def _in_production(line, **values):
    (line / "armed.json").write_text(json.dumps({"part": 0, "token": None, "run": "production", **values}), encoding="utf-8")


@on_windows
@pytest.mark.parametrize("place", ["of the part", "without a part"])
def test_a_photo_that_is_read_for_a_moment_keeps_its_name(line, monkeypatch, caplog, place):
    _in_production(line)
    source, collector = make(line, "hardware")
    source.warm(time.monotonic() + .1)
    handle_all(collector, source)
    before = set((line / "unattributed").iterdir())
    reader = Reader(monkeypatch, line if place == "of the part" else line / "unattributed", False)
    now = time.monotonic()
    if place == "of the part":
        _in_production(line, part=7, token="run-1-7", armedAt=now, deadlineAt=now + 5)
    source.shot(now + .03, label="read")
    handle_all(collector, source)
    found = [line / "run-1-7.jpg"] if place == "of the part" else list(set((line / "unattributed").iterdir()) - before)
    assert reader.refused and [path.read_bytes() for path in found] == [b"frame-read"]
    if place == "of the part":
        assert json.loads((line / "run-1-7.source").read_text(encoding="utf-8"))["run"] == "production"
    else:
        assert line_platform.run_of(found[0].name) == "production"
    assert not list(line.rglob(".*.jpg*")) and collector.counts["not_kept"] == 0
    assert not caplog.records


@on_windows
def test_a_photo_without_a_part_that_stays_open_is_counted_and_its_only_copy_named(line, tmp_path, monkeypatch, caplog):
    _in_production(line)
    source, collector = make(line, "hardware", status_file=tmp_path / "status.json")
    reader = Reader(monkeypatch, line / "unattributed", True)
    source.shot(time.monotonic(), label="held")
    source.shot(time.monotonic(), label="next")
    handle_all(collector, source)
    reader.close()
    collector.write_status(force=True)
    [left] = (line / "unattributed").glob(".*")
    assert left.read_bytes() == b"frame-held"
    [message] = [record.getMessage() for record in caplog.records]
    assert left.name in message and message.endswith("(PermissionError 32)")
    status = read_status(tmp_path / "status.json")
    assert (status["not_kept"], status["unattributed"]) == (1, 1)
    assert [path.read_bytes() for path in (line / "unattributed").glob("[!.]*")] == [b"frame-next"]


@contextmanager
def opened(path, write):
    """Another program has ``path`` open and lets others read it, or read and write, but not remove it."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0x80000000, 3 if write else 1, None, 3, 0, None)   # GENERIC_READ, OPEN_EXISTING
    assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
    try:
        yield
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def _one_photo_taken(line, part_code=None):
    """A part with one photo, which the gateway has taken; a second frame must keep it from being confirmed."""
    frames = SpoolFrames(line, part_code=part_code)
    source, collector = make(line, "hardware", status_file=line / "status.json")
    source.warm(time.monotonic() + .1)
    handle_all(collector, source)
    part = Part(1, "run-1-1", time.monotonic() + 5)
    frames.arm(part)
    if part_code:
        collector.spool.part_code = part_code
        code = Spool(line, part_code, code_only=True)
        assert code._place(code.armed(), "run-1-1.cameracode", '{"token": "run-1-1", "code": "A"}')
    source.shot(time.monotonic() + .03, label="first")
    handle_all(collector, source)
    assert frames.take(part)[0] == b"frame-first"
    return frames, part, source, collector


@on_windows
@pytest.mark.parametrize("write", [False, True], ids=["others may read", "others may read and write"])
@pytest.mark.parametrize("camera", ["photo", "code"])
def test_a_second_frame_is_marked_while_another_program_holds_the_first_ones_file(line, camera, write):
    """What the gateway needs for a pass cannot be taken away: the marker says it alone, and the collector goes on."""
    frames, part, source, collector = _one_photo_taken(line, "camera" if camera == "code" else None)
    with opened(line / ("run-1-1.source" if camera == "photo" else "run-1-1.cameracode"), write):
        if camera == "photo":
            source.shot(time.monotonic(), label="second")
            handle_all(collector, source)
        else:
            code = Spool(line, "camera", code_only=True)
            assert code.ambiguous(code.armed()) and not code.unmarked
        assert (line / ("run-1-1.ambiguous" if camera == "photo" else "run-1-1.codeambiguous")).exists()
        assert not frames.confirm(part)
    assert not collector.spool.unmarked


@on_windows
def test_a_second_frame_whose_marker_is_held_still_keeps_the_part_from_passing(line, monkeypatch):
    """The other way round: the file goes, the marker cannot get its name. As with a full disk (X3), no pass."""
    frames, part, source, collector = _one_photo_taken(line)
    write, holds = Path.write_text, []

    def written(path, *args, **kwargs):
        count = write(path, *args, **kwargs)
        if ".ambiguous" in path.name:
            holds.append(opened(path, True))
            holds[-1].__enter__()
        return count

    monkeypatch.setattr(Path, "write_text", written)
    source.shot(time.monotonic(), label="second")
    try:
        handle_all(collector, source)
        assert holds and not (line / "run-1-1.ambiguous").exists() and not frames.confirm(part)
    finally:
        for hold in holds:
            hold.__exit__(None, None, None)
    assert not collector.spool.unmarked


@on_windows
@pytest.mark.parametrize("full", [False, True], ids=["held", "full disk"])
def test_a_second_frame_nothing_can_mark_is_an_error_line_and_counted(line, monkeypatch, caplog, full):
    frames, part, source, collector = _one_photo_taken(line)
    place = collector.spool._place

    def refused(armed, name, data):
        if not name.endswith(".ambiguous"):
            return place(armed, name, data)
        if full:
            raise OSError(errno.ENOSPC, "full")
        return False

    monkeypatch.setattr(collector.spool, "_place", refused)
    source.shot(time.monotonic(), label="second")
    with opened(line / "run-1-1.source", True):
        with pytest.raises(OSError, match="full") if full else nullcontext():
            handle_all(collector, source)
    [message] = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    assert "token=run-1-1" in message and "may be confirmed with one of them" in message
    collector.write_status(force=True)
    assert read_status(line / "status.json")["ambiguous_unmarked"] == 1


@pytest.mark.parametrize("taken", [False, True], ids=["before the gateway took the photo", "after it"])
@pytest.mark.parametrize("full", [False, True], ids=["not placed", "full disk"])
def test_a_marker_that_cannot_be_written_is_told_when_nothing_else_says_it(line, monkeypatch, caplog, taken, full):
    """A gateway that takes the photo after the second frame does not know that its evidence was there."""
    if taken:
        frames, part, source, collector = _one_photo_taken(line)
    else:
        frames = SpoolFrames(line)
        source, collector = make(line, "hardware")
        source.warm(time.monotonic() + .1)
        handle_all(collector, source)
        part = Part(1, "run-1-1", time.monotonic() + 5)
        frames.arm(part)
        source.shot(time.monotonic() + .03, label="first")
        handle_all(collector, source)
    place = collector.spool._place

    def refused(armed, name, data):
        if not name.endswith(".ambiguous"):
            return place(armed, name, data)
        if full:
            raise OSError(errno.ENOSPC, "full")
        return False

    monkeypatch.setattr(collector.spool, "_place", refused)
    source.shot(time.monotonic(), label="second")
    with pytest.raises(OSError, match="full") if full else nullcontext():
        handle_all(collector, source)
    if not taken:
        assert frames.take(part)[0] == b"frame-first"
    told = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    # Known limit (R256): that part is confirmed, but no longer in silence.
    assert (frames.confirm(part), len(told), collector.spool.unmarked) == ((False, 0, 0) if taken else (True, 1, 1))
    assert taken or "token=run-1-1" in told[0]


def test_a_third_frame_is_no_error_when_the_second_one_is_marked(line, monkeypatch, caplog):
    frames, part, source, collector = _one_photo_taken(line)
    armed = collector.spool.armed()
    assert collector.spool.ambiguous(armed)
    (line / "run-1-1.source").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(Path, "unlink", _in_use("run-1-1.source", Path.unlink))
    monkeypatch.setattr(collector.spool, "_place", lambda *args: False)
    collector.spool.ambiguous(armed)
    assert not collector.spool.unmarked and not [r for r in caplog.records if r.levelname == "ERROR"]
    assert not frames.confirm(part)


def test_the_evidence_is_taken_away_at_the_second_try_when_the_marker_fails(line, monkeypatch, caplog):
    """Another program holds it for a moment only."""
    frames, part, source, collector = _one_photo_taken(line)
    monkeypatch.setattr(Path, "unlink", _in_use("run-1-1.source", Path.unlink, times=1))
    monkeypatch.setattr(collector.spool, "_place", lambda *args: False)
    assert collector.spool.ambiguous(collector.spool.armed())
    assert not (line / "run-1-1.source").exists() and not frames.confirm(part)
    assert not collector.spool.unmarked and not [r for r in caplog.records if r.levelname == "ERROR"]


def _in_use(name, unlink, times=None):
    """Path.unlink as Windows answers it while another program has the file ``name`` open."""
    left = [times]

    def refusing(path, *args, **kwargs):
        if path.name == name and left[0] != 0:
            left[0] = left[0] and left[0] - 1
            error = PermissionError(13, "in use", str(path))
            error.winerror = 32
            raise error
        return unlink(path, *args, **kwargs)
    return refusing


@pytest.mark.parametrize("number", [errno.ENOSPC, errno.EACCES], ids=["full disk", "missing rights"])
def test_a_disk_that_refuses_the_photo_of_a_part_is_an_error_as_before(line, monkeypatch, number):
    """Only a file another program holds is dealt with like a part that closed."""
    source, collector = make(line, "hardware")
    source.warm(time.monotonic() + .1)
    handle_all(collector, source)
    at, replace = arm(line, 7, "run-1-7"), os.replace

    def refusing(source, target):
        if Path(target).name == "run-1-7.jpg":
            raise OSError(number, "refused")
        replace(source, target)

    monkeypatch.setattr(os, "replace", refusing)
    source.shot(at + .02, label="ours")
    with pytest.raises(OSError) as error:
        handle_all(collector, source)
    assert error.value.errno == number
    assert not list(line.glob("*.jpg")) and not list(line.glob(".run-1-7*")) and collector.counts["delivered"] == 0


class PhotoFromBeforeTheTrigger(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=PhotoFromBeforeTheTrigger,
                   reason="free run: the stream's delay changes with every connection and can exceed settle afterwards")
def test_free_run_keeps_to_its_part_when_a_reconnected_stream_is_slower(line):
    """The delay of an RTSP stream is not a property of the installation: it is fixed anew at every connection.

    Measured with the real chain of test_rtsp.py at 15 frames a second: 2 to 8 whole frames (0.13 to 0.53 s), much the
    same for as long as the connection lasts. So a settle time longer than the delay measured at commissioning can be
    shorter than the delay after the next reconnect. The clock then dates every frame too late by the difference,
    trusts itself, and a photo taken before the part was armed, of the part before it, is used for this one.
    """
    source, collector = make(line, "free", settle=.3)

    def stream(lag):
        now = time.monotonic()
        for i in range(8):
            source.shot(now - .6 + i / 15, lag=lag)
        run_for(collector, .02)
        while source.queue:
            collector.step(wait=.002)

    stream(lag=3 / 15)                            # as commissioned: settle is longer than the delay
    assert collector.clock.trusted()
    source.fail_next = CameraLost("stream ended")
    while source.opens < 2:
        collector.step(wait=.002)
    stream(lag=6 / 15)
    assert collector.clock.trusted()
    at = arm(line, 13, "run-1-13", deadline=5)
    source.shot(at + .32, lag=6 / 15, label="before")   # taken 0.08 s before the part was armed
    source.shot(at + .75, lag=6 / 15, label="ours")
    while not (line / "run-1-13.jpg").exists() and time.monotonic() < at + 5:
        collector.step(wait=.002)
    # No photo at all would be a recheck and safe; a photo of the part before is not.
    if (line / "run-1-13.jpg").exists() and (line / "run-1-13.jpg").read_bytes() == b"frame-before":
        raise PhotoFromBeforeTheTrigger("the part was given a photo taken 0.08 s before it was armed")


def test_software_trigger_fires_once_and_ignores_older_frames(line):
    source, collector = make_software(line)
    at = arm(line, 9, "run-1-9")
    source.add(at - .01, label="queued")          # sitting in the queue from before
    run_for(collector, .01)
    assert len(source.triggers) == 1
    fired = source.triggers[0]
    source.add(fired + .02, label="ours")
    run_for(collector, .1)
    assert (line / "run-1-9.jpg").read_bytes() == b"frame-ours"
    assert len(source.triggers) == 1


def test_software_trigger_is_repeated_after_the_camera_reconnects_mid_part(line):
    source, collector = make_software(line)
    arm(line, 10, "run-1-10", deadline=2.0)
    run_for(collector, .01)
    assert len(source.triggers) == 1
    source.fail_next = CameraLost("cable pulled")
    source.fail_open = 2                          # two failed attempts while it reboots
    run_until(collector, lambda: len(source.triggers) == 2)
    run_for(collector, .1)
    assert collector.counts["reconnects"] == 1 and source.opens == 2
    assert len(source.triggers) == 2
    source.add(source.triggers[-1] + .01, label="after-reconnect")
    run_for(collector, .05)
    # The trigger from before the reconnection may be answered too: which of the two this is, is unknown.
    assert (line / "run-1-10.untimed").exists() and not (line / "run-1-10.jpg").exists()
    arm(line, 11, "run-1-11")
    run_until(collector, lambda: len(source.triggers) == 3)
    source.add(time.monotonic(), label="next")
    run_for(collector, .02)
    assert (line / "run-1-11.jpg").read_bytes() == b"frame-next"


def test_software_trigger_fires_again_without_a_frame_and_extra_frames_stay_this_part(line):
    source, collector = make_software(line, retrigger=.05)
    arm(line, 15, "run-1-15")
    run_until(collector, lambda: len(source.triggers) >= 2)
    assert len(source.triggers) >= 2 and collector.counts["retriggers"] >= 1
    first = source.triggers[0]
    source.add(time.monotonic() + .005, label="late-first")
    source.add(time.monotonic() + .01, label="second")
    run_for(collector, .05)
    assert first < time.monotonic()
    assert (line / "run-1-15.jpg").read_bytes() == b"frame-late-first"
    assert not (line / "run-1-15.ambiguous").exists()
    assert collector.counts["extra"] == 1
    fired = len(source.triggers)
    run_for(collector, .12)
    assert len(source.triggers) == fired          # no more triggers once the part has its frame


def test_free_run_waits_for_settle_and_a_steady_stream(line):
    source, collector = make(line, "free", settle=.05, stall=.05)
    start = time.monotonic()
    for i in range(500):                         # 100 frames per second, steady
        source.shot(start + i * .01, label=f"f{i}")
    run_for(collector, .1)
    at = arm(line, 11, "run-1-11")
    run_until(collector, (line / "run-1-11.jpg").exists, .95)
    delivered = (line / "run-1-11.jpg").read_bytes().decode()
    index = int(delivered.split("-f")[1])
    assert start + index * .01 >= at + .05


def test_the_status_says_how_long_a_part_has_to_stay_before_a_free_running_camera(line, tmp_path):
    before = time.monotonic()
    source, collector = make(line, "free", settle=.05, status_file=tmp_path / "collector.json")

    def told():
        collector.write_status(force=True)
        return read_status(tmp_path / "collector.json")["photoAfterSeconds"]

    # The machine may stand between two lines of this test: the bound is what this very connection shows.
    opened = collector.connection.opened
    assert before <= opened <= time.monotonic()
    run_for(collector, .02)
    assert told() is None                        # no frame yet: this connection shows nothing
    start = time.monotonic()
    for i in range(1000):                        # the stream begins 0.2 s after this, and lasts 10 s
        source.shot(start + .2 + i * .01, label=f"f{i}")
    run_for(collector, .4)
    after = told()
    # The first frame can have been on its way since the connection was opened, and the settle time comes on top. Never
    # less than that (the status has whole milliseconds), and 0.02 s more at the most.
    needed = .05 + start + .2 - opened
    assert needed >= .25 and round(needed, 3) <= after <= needed + .02, (needed, after)
    at = arm(line, 11, "run-1-11", deadline=after + 1)
    run_for(collector, after + .1)
    index = int((line / "run-1-11.jpg").read_bytes().decode().split("-f")[1])
    assert at + .05 <= start + .2 + index * .01 <= at + after + .02


def test_free_run_refuses_frames_after_a_stall_or_a_burst(line):
    source, collector = make(line, "free", settle=.02, stall=.05)
    start = time.monotonic()
    for i in range(10):
        source.shot(start + i * .01)
    run_for(collector, .12)
    at = arm(line, 12, "run-1-12", deadline=.6)
    # The stream stalls for 0.15 s, then frames without a camera time arrive in a burst: nothing dates them.
    burst_at = at + .15
    for i in range(8):
        source.add(burst_at + i * .0005, label=f"burst{i}")
    for i in range(3):
        source.add(burst_at + .01 + i * .01, label=f"steady{i}")
    run_for(collector, .4)
    assert not (line / "run-1-12.jpg").exists()
    assert collector.counts["unsteady"] > 0


def test_a_part_closed_before_the_frame_is_written_gets_nothing(line):
    source, collector = make(line, "hardware")
    at = arm(line, 13, "run-1-13")
    disarm(line)                                  # the gateway timed out and closed the part
    source.add(at + .01)
    run_for(collector, .05)
    assert not list(line.glob("*.jpg"))


def test_delivered_frame_is_copied_to_the_watched_folder(line, tmp_path):
    watched = tmp_path / "watched"
    source, collector = make(line, "hardware", mirror_folder=watched, status_file=tmp_path / "collector.json")
    source.warm(time.monotonic() - .1)
    run_for(collector, .02)
    at = arm(line, 14, "run-1-14")
    source.shot(at + .01, label="ours")
    run_for(collector, .05)
    assert (watched / "part-14-run-1-14.jpg").read_bytes() == b"frame-ours"
    assert not list(watched.glob(".*"))
    collector.write_status(force=True)
    status = read_status(tmp_path / "collector.json")
    assert status["camera"] == "up" and status["delivered"] == 1
    assert status["timestamps"] is True and status["clockVerified"] is True


def test_the_clock_is_not_called_verified_while_a_photo_is_missing(line, tmp_path):
    source, collector = make(line, "hardware", status_file=tmp_path / "collector.json")
    source.warm(time.monotonic() - .1)
    run_for(collector, .02)

    def verified():
        collector.write_status(force=True)
        return read_status(tmp_path / "collector.json")["clockVerified"]

    assert verified()
    arm(line, 15, "run-1-15")
    run_for(collector, .02)
    disarm(line)                                  # its photo never came: the next one may be it
    run_for(collector, .02)
    assert not verified()


def test_status_is_written_into_a_folder_that_does_not_exist_yet(line, tmp_path):
    status = tmp_path / "state" / "modu-line" / "collector-status.json"
    source, collector = make(line, "hardware", status_file=status)
    collector.write_status(force=True)
    assert read_status(status)["camera"] in ("up", "down")
    if os.name != "nt":
        assert status.parent.stat().st_mode & 0o777 == 0o700


def test_a_status_file_that_cannot_be_written_is_logged_once_with_its_relative_path(line, tmp_path, caplog):
    blocked = tmp_path / "config" / "state"
    blocked.parent.mkdir()
    blocked.write_text("a file where the status folder should be", encoding="utf-8")
    with caplog.at_level("WARNING", logger="modu.collector"):
        source, collector = make(line, "hardware", status_file=blocked / "collector-status.json",
                                 config_dir=blocked.parent)
        for _ in range(3):
            collector.write_status(force=True)
    messages = [record.getMessage() for record in caplog.records if "status" in record.getMessage()]
    assert len(messages) == 1, messages
    assert os.path.join("state", "collector-status.json") in messages[0] and str(tmp_path) not in messages[0]
    # Once the folder can be created again the status is written, and a later failure is reported again.
    blocked.unlink()
    collector.write_status(force=True)
    assert (blocked / "collector-status.json").is_file()


def test_config_is_checked(tmp_path):
    def write(text):
        path = tmp_path / "c.toml"
        path.write_text(text, encoding="utf-8")
        return path
    good = f'spool = "{tmp_path.as_posix()}/spool"\n[camera]\nkind = "genicam"\nproducer = "/x.cti"\ntrigger = "software"\npixel_format = "BayerRG8"\n'
    assert load(write(good))["camera"]["trigger"] == "software"
    for bad in ['spool = "relative"\n[camera]\nkind = "genicam"\n',
                f'spool = "{tmp_path.as_posix()}"\n[camera]\nkind = "gige"\n',
                f'spool = "{tmp_path.as_posix()}"\n[camera]\nkind = "rtsp"\nurl = "rtsp://localhost/x"\ntrigger = "software"\n',
                f'spool = "{tmp_path.as_posix()}"\n[camera]\nkind = "genicam"\npixel_format = "Mono12Packed"\n',
                f'spool = "{tmp_path.as_posix()}"\n[camera]\nkind = "rtsp"\nsettle_s = -1\n']:
        with pytest.raises(ValueError):
            load(write(bad))


@pytest.mark.parametrize("camera", ['kind = "rtsp"\nurl = "rtsp://localhost/x"', 'kind = "onvif"\nhost = "localhost"',
                                    'kind = "uvc"', 'kind = "genicam"\ntrigger = "free"'])
@pytest.mark.parametrize("section", ["camera", "code_camera"])
def test_a_free_running_camera_needs_a_measured_settle_time(tmp_path, camera, section):
    main = camera if section == "camera" else 'kind = "genicam"'
    text = f'spool = "{tmp_path.as_posix()}"\n' + ('part_code = "camera"\n' if section == "code_camera" else "")
    text += f"[camera]\n{main}\n" + (f"[code_camera]\n{camera}\n" if section == "code_camera" else "")
    path = tmp_path / "camera.toml"
    for missing in ("", "settle_s = 0\n"):
        path.write_text(text + missing, encoding="utf-8")
        with pytest.raises(ValueError, match="settle_s.*기본값이 없습니다"):
            load(path)
    path.write_text(text + "settle_s = 0.6\n", encoding="utf-8")
    assert load(path)[section]["settle_s"] == .6
    with pytest.raises(ValueError, match="settle_s"):
        Collector(ScriptedSource(), Spool(tmp_path), trigger="free")


# --------------------------------------------------------------------------- ONVIF and URLs

def test_onvif_stream_uri_sends_a_password_digest_and_stays_on_the_configured_host():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return None

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            seen.append((self.path, body))
            nonce = base64.b64decode(body.split("Base64Binary\">")[1].split("<")[0])
            created = body.split("utility-1.0.xsd\">")[1].split("<")[0]
            digest = body.split("#PasswordDigest\">")[1].split("<")[0]
            expected = base64.b64encode(hashlib.sha1(nonce + created.encode() + b"camera-pass").digest()).decode()
            if digest != expected:
                self.send_response(401)
                self.end_headers()
                return
            if "GetCapabilities" in body:
                reply = "<XAddr>http://inside-nat/onvif/media</XAddr>"
            elif "GetProfiles" in body:
                reply = '<trt:Profiles xmlns:trt="http://www.onvif.org/ver10/media/wsdl" token="main"/>'
            else:
                reply = "<Uri>rtsp://127.0.0.1:8554/main</Uri>"
            data = f'<?xml version="1.0"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body>{reply}</s:Body></s:Envelope>'.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        uri = onvif_stream_uri("127.0.0.1", server.server_address[1], "operator", "camera-pass")
    finally:
        server.shutdown()
    assert uri == "rtsp://127.0.0.1:8554/main"
    # The media service address the camera reported (another host) was rewritten to the configured host.
    assert [path for path, _ in seen] == ["/onvif/device_service", "/onvif/media", "/onvif/media"]
    assert "operator" in username_token("operator", "x")
    assert with_credentials("rtsp://127.0.0.1:8554/a", "op", "p@ss") == "rtsp://op:p%40ss@127.0.0.1:8554/a"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_onvif_never_follows_a_redirect(status):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return None

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(self.path)
            self.send_response(status)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            seen.append(self.path)
            self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(OSError, match=str(status)):
            onvif_stream_uri("127.0.0.1", server.server_address[1], "operator", "camera-pass")
    finally:
        server.shutdown()
        server.server_close()
    assert seen == ["/onvif/device_service"]


def test_clock_after_a_long_pause_starts_again_instead_of_taking_the_delay_for_drift():
    clock = Clock()
    for i in range(5):
        clock.captured(stamped(100 + i * .1 + .05, i * .1))
    assert clock.trusted()
    # Half an hour later a frame is 0.6 s late: drift could explain it, a queue as well.
    clock.captured(stamped(1900 + .65, 1800))
    assert not clock.trusted()
    # Drift within the agreement needs no new check.
    clock.reset()
    for i in range(5):
        clock.captured(stamped(100 + i * .1 + .05, i * .1))
    clock.captured(stamped(1900 + .065, 1800))
    assert clock.trusted() and not clock.behind(1900.1)


def test_clock_follows_a_nominal_frame_rate_that_is_slightly_off():
    clock = Clock()
    for i in range(20000):   # 11 minutes; the camera counts 1/30 s per frame and makes 29.97 per second
        captured = clock.captured(stamped(100 + i / 29.97, i / 30))
        assert captured == pytest.approx(100 + i / 29.97, abs=.001)
    assert clock.trusted_since() < 101


def test_software_triggered_camera_that_stays_one_photo_behind_is_never_verified(line):
    """Each trigger brings the previous part's photo, always with the same delay (RL2)."""
    source, collector = make(line, "software", retrigger=0)
    held = None   # (exposure, label, opening) waiting in the camera path
    for n in range(1, 10):
        before = len(source.triggers)
        arm(line, n, f"run-1-{n}", deadline=.08)
        run_for(collector, .02)
        # A part whose deadline passed before the first step produced no exposure or reply.
        if len(source.triggers) > before:
            exposure, opening = time.monotonic(), source.opens
            if held and held[2] == opening:
                source.add(exposure, device=held[0] - EPOCH, label=held[1])
            held = exposure, f"part-{n}", opening
        run_for(collector, .08)
    wrong = [path.name for path in line.glob("run-1-*.jpg")
             if path.read_bytes() != f"frame-part-{path.stem.rsplit('-', 1)[1]}".encode()]
    assert not wrong and collector.counts["reconnects"] >= 1


def test_a_stream_delayed_for_a_while_keeps_its_verified_clock(line):
    """A busy computer delays every frame by 0.3 s for half a minute. The delay is never taken for the
    path's own: frames stay dated when they were made, and the stream is not opened again."""
    source, collector = make(line, "free", settle=.2)
    start = time.monotonic() - 60
    for i in range(600):
        at = i / 10
        source.add(start + at + (.35 if at > 25 else .05), device=start + at - EPOCH)
        collector.step(wait=0)
        if at > 25:
            assert collector.clock.trusted() and collector.clock.floor - EPOCH < .06
    assert source.opens == 1


@pytest.mark.parametrize("step", [.003, .008, .015])
def test_clock_is_not_verified_while_a_backlog_drains(step):
    """After opening, frames arrive 0.6 s late and each a little less so: that delay is not the path's."""
    clock, unsafe = Clock(), 0
    for i in range(600):
        made = i / 15
        delay = .05 + max(0, .6 - i * step)
        captured = clock.captured(stamped(100 + made + delay, made))
        unsafe = unsafe + 1 if clock.trusted() and captured - (100 + made + .05) > .1 else 0
        assert unsafe <= 5, i   # a third of a second: shorter than any settle time plus one frame
    assert clock.trusted()


def test_clock_stays_verified_while_the_camera_oscillator_is_fast():
    clock = Clock()
    for i in range(20000):   # 22 minutes; the delay seems to shrink by 0.1 %
        clock.captured(stamped(100 + i / 15 * .999, i / 15))
        assert clock.trusted() or i < 4
