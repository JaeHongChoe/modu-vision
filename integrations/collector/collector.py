"""Camera collector: one frame per armed part token, handed to the gateway's spool.

The gateway is the only program that talks to the PLC. Before it tells the PLC it is busy
with a part, it writes `armed.json` in the spool folder: the part number, a token unique to
this trigger occurrence, and the monotonic times the part was armed and must be done by.
The collector delivers `<token>.jpg` for that token only, under these rules:

- software trigger: queued frames are dropped, the collector fires TriggerSoftware (again
  after `retrigger` seconds without a frame), and the first frame captured after the first
  trigger is the part's frame;
- hardware trigger: the PLC fires the camera only after the gateway reports busy, so the
  first frame captured after the part was armed is the part's frame; a second frame for the
  same token marks the part ambiguous (`<token>.ambiguous`) and the gateway answers recheck;
- free run: the first frame captured at least `settle` seconds after arming is the part's
  frame, provided its capture time was trustworthy since before arming (see below).

Capture time comes from the frame's own timestamp whenever there is one: the GenICam device
timestamp, or the stream timestamp FFmpeg reports for RTSP and UVC. It is mapped to this
host's monotonic clock by the smallest delay seen (`Clock`), so a frame that sat in a queue
is dated when it was made, not when it arrived. Without a timestamp the arrival time is used
and the stream must have run steadily (no gap, no burst of queued frames) since before
arming. The mapping dates a frame by when it would have arrived without queueing, so
`settle` must cover the shortest delay from exposure to arrival, most of it inside the
camera; the commissioning checklist measures it. A frame that fits no armed token is dropped
and counted. Nothing here decides pass or reject; the gateway sends the frame to the server
through the line inference request.

A copy of every delivered frame can also go to the product's watched folder
(`mirror_folder`), written under a temporary name and renamed when complete.

The gateway and the collector must run on the same host: both use CLOCK_MONOTONIC.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import signal
import statistics
import threading
import time
import tomllib

from pixels import FORMATS, to_jpeg
from sources import CameraLost, FfmpegSource, GenicamSource, environment_password, onvif_stream_uri, with_credentials

LOG = logging.getLogger("modu.collector")


@dataclass(frozen=True)
class Armed:
    part: int
    token: str
    armed_at: float
    deadline_at: float


class Spool:
    def __init__(self, folder):
        self.folder = Path(folder)

    def armed(self):
        try:
            raw = json.loads((self.folder / "armed.json").read_text())
        except (OSError, ValueError):
            return None
        if not raw.get("token"):
            return None
        try:
            return Armed(int(raw["part"]), str(raw["token"]), float(raw["armedAt"]), float(raw["deadlineAt"]))
        except (KeyError, TypeError, ValueError):
            return None

    def _still_armed(self, armed):
        current = self.armed()
        return current is not None and current.token == armed.token

    def deliver(self, armed, jpeg):
        """Write `<token>.jpg` atomically while the token is still armed. Returns True if written."""
        temporary = self.folder / f".{armed.token}.tmp"
        temporary.write_bytes(jpeg)
        final = self.folder / f"{armed.token}.jpg"
        if final.exists() or (self.folder / "inspected" / final.name).exists():
            temporary.unlink(missing_ok=True)
            self.ambiguous(armed)
            return False
        if not self._still_armed(armed):
            temporary.unlink(missing_ok=True)
            return False
        os.replace(temporary, final)
        return True

    def ambiguous(self, armed):
        marker = self.folder / f".{armed.token}.ambiguous.tmp"
        marker.write_text("second frame for one part\n")
        os.replace(marker, self.folder / f"{armed.token}.ambiguous")


def mirror(folder, armed, jpeg):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"part-{armed.part}-{armed.token}.jpg"
    temporary = folder / f".{name}.partial"
    temporary.write_bytes(jpeg)
    os.replace(temporary, folder / name)


class Clock:
    """Maps camera (or stream) timestamps to this host's monotonic clock.

    lag = arrival - camera time. The smallest lag seen is the fixed delay of the path; a frame
    that waited in a queue (a full network buffer, a stalled reader) arrives with a larger lag
    and is dated by its camera time, so it counts as old. The floor may rise only slowly, by
    `creep` seconds per second: enough for oscillator drift and for a camera that counts frames
    at a nominal rate slightly off its real one (30 against 29.97 frames per second is 0.1 %),
    far too slow to absorb a queue. A stream that falls behind keeps being dated early: its
    frames are refused, never handed to a newer part. The mapping
    starts again when camera time goes backwards (the camera or the stream restarted) and is
    trusted once `settled` frames have been seen since then.
    """

    def __init__(self, creep=5e-3, settled=5):
        self.creep, self.settled = creep, settled
        self.reset()

    def reset(self):
        self.floor = self.last_device = self.last_arrival = None
        self.seen = 0
        self.since = float("inf")

    def captured(self, frame):
        if frame.device_seconds is None:
            return frame.arrived
        if self.last_device is not None and frame.device_seconds < self.last_device:
            self.reset()
        lag = frame.arrived - frame.device_seconds
        if self.floor is None:
            self.floor = lag
        else:
            self.floor = min(self.floor + self.creep * max(0.0, frame.arrived - self.last_arrival), lag)
        self.last_device, self.last_arrival = frame.device_seconds, frame.arrived
        self.seen += 1
        if self.seen == self.settled:
            self.since = frame.arrived
        return frame.device_seconds + self.floor

    def trusted_since(self):
        return self.since


class Stream:
    """Steadiness of a free-running stream: gaps and bursts of queued frames."""

    def __init__(self, stall, steady_frames=5):
        self.stall, self.steady_frames = stall, steady_frames
        self.arrivals = deque(maxlen=32)
        self.last_gap_at = -1e18
        self.steady = 0

    def reset(self, now):
        self.arrivals.clear()
        self.last_gap_at = now
        self.steady = 0

    def period(self):
        if len(self.arrivals) < 3:
            return None
        gaps = [b - a for a, b in zip(self.arrivals, list(self.arrivals)[1:])]
        return statistics.median(gaps)

    def add(self, arrived):
        if self.arrivals:
            gap = arrived - self.arrivals[-1]
            period = self.period()
            if gap > self.stall:
                self.last_gap_at = arrived
                self.steady = 0
            elif period and gap < period * .4:
                # Frames arriving much faster than the stream's rate were queued somewhere.
                self.last_gap_at = arrived
                self.steady = 0
            else:
                self.steady += 1
        self.arrivals.append(arrived)

    def trusted_since(self):
        return self.last_gap_at if self.steady >= self.steady_frames else float("inf")


class Collector:
    def __init__(self, source, spool, *, trigger, settle=.2, stall=.5, mirror_folder=None, status_file=None,
                 config_dir=None, reconnect_seconds=1.0, check_seconds=1.0, retrigger=.5, lost_after=2.0, first_frame=8.0):
        if trigger not in ("hardware", "software", "free"):
            raise ValueError("trigger must be hardware, software or free")
        self.source, self.spool, self.trigger = source, spool, trigger
        self.settle, self.stall = settle, stall
        self.mirror_folder, self.status_file = mirror_folder, Path(status_file) if status_file else None
        # Log lines name the status file relative to the configuration folder, never by absolute path.
        self.config_dir = Path(config_dir) if config_dir else (self.status_file.parent if self.status_file else None)
        self.status_failing = False
        self.reconnect_seconds, self.check_seconds = reconnect_seconds, check_seconds
        self.retrigger = retrigger
        self.lost_after = lost_after
        # A stream reader needs a moment after opening (RTSP setup, codec probing, waiting for a
        # key frame) before the first frame; the no-frame watchdog waits this long for it.
        self.first_frame = first_frame
        self.frames_since_open = 0
        self.clock = Clock()
        self.stream = Stream(stall)
        self.current = None
        self.delivered = False
        self.triggered_at = None
        self.last_trigger = 0.0
        self.next_open = 0.0
        self.last_frame = time.monotonic()
        self.last_checked = time.monotonic()
        self.counts = {"frames": 0, "delivered": 0, "ambiguous": 0, "no_part": 0, "too_early": 0,
                       "unsteady": 0, "reconnects": 0, "late_parts": 0, "retriggers": 0, "extra": 0}
        self.camera = "down"
        self.last_error = None
        self.status_written = 0.0

    # -- status --------------------------------------------------------------------------------

    def write_status(self, force=False):
        if self.status_file is None:
            return
        now = time.monotonic()
        if not force and now - self.status_written < 1:
            return
        self.status_written = now
        data = {"camera": self.camera, "kind": getattr(self.source, "kind", "?"), "trigger": self.trigger,
                "lastError": self.last_error, "updatedAt": time.time(), **self.counts}
        temporary = self.status_file.with_suffix(".tmp")
        try:
            self.status_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary.write_text(json.dumps(data, ensure_ascii=False))
            os.replace(temporary, self.status_file)
        except OSError as error:
            # A persistent failure is reported once, not once a second; a later recovery and a new
            # failure are reported again. Without the file the doctor cannot see the collector.
            if not self.status_failing:
                LOG.warning("collector status file %s not written (%s); the doctor cannot follow this collector",
                            os.path.relpath(self.status_file, self.config_dir), type(error).__name__)
            self.status_failing = True
        else:
            self.status_failing = False

    # -- one step --------------------------------------------------------------------------------

    def _lost(self, error):
        self.last_error = f"{type(error).__name__}: {error}"
        if self.camera == "up":
            LOG.warning("camera lost: %s", self.last_error)
        self.camera = "down"
        self.source.close()
        self.counts["reconnects"] += 1
        self.next_open = time.monotonic() + self.reconnect_seconds
        self.triggered_at = None
        self.clock.reset()
        self.stream.reset(time.monotonic())

    def _open(self):
        try:
            self.source.open()
        except Exception as error:  # producer missing, camera absent, stream refused
            self.last_error = f"{type(error).__name__}: {error}"
            self.source.close()
            self.next_open = time.monotonic() + self.reconnect_seconds
            return False
        self.camera = "up"
        self.frames_since_open = 0
        self.last_frame = self.last_checked = time.monotonic()
        self.clock.reset()
        self.stream.reset(time.monotonic())
        LOG.info("camera open kind=%s trigger=%s", getattr(self.source, "kind", "?"), self.trigger)
        return True

    def _switch(self, armed):
        if self.current is not None and not self.delivered:
            self.counts["late_parts"] += 1
            LOG.warning("part=%d token=%s closed without a frame", self.current.part, self.current.token)
        self.current, self.delivered, self.triggered_at = armed, False, None

    def _eligible(self, captured, timed):
        armed = self.current
        if self.trigger == "software":
            return self.triggered_at is not None and captured >= self.triggered_at
        if self.trigger == "hardware":
            return captured >= armed.armed_at
        # Free run: the frame must be from after arming plus `settle`, judged by a mapping that was
        # already trusted when the part was armed (camera timestamps), or by arrival times from a
        # stream that has been steady since before arming (no timestamps).
        trusted = self.clock.trusted_since() if timed else self.stream.trusted_since()
        return captured >= armed.armed_at + self.settle and trusted <= armed.armed_at

    def _handle(self, frame):
        self.counts["frames"] += 1
        self.frames_since_open += 1
        self.last_frame = frame.arrived
        if self.trigger == "free":
            self.stream.add(frame.arrived)
        captured = self.clock.captured(frame)
        armed = self.current
        if armed is None or frame.arrived > armed.deadline_at:
            self.counts["no_part"] += 1
            return
        if self.delivered:
            if self.trigger == "hardware" and captured >= armed.armed_at:
                # The PLC fired the camera twice for one part number: which frame is the part is unknown.
                self.spool.ambiguous(armed)
                self.counts["ambiguous"] += 1
                LOG.warning("part=%d token=%s second frame: ambiguous", armed.part, armed.token)
            else:
                # Software trigger: the collector fired every frame after arming, all of this part.
                # Free run: later frames are expected and not needed.
                self.counts["extra"] += 1
            return
        if not self._eligible(captured, frame.device_seconds is not None):
            key = "unsteady" if self.trigger == "free" and captured >= armed.armed_at + self.settle else "too_early"
            self.counts[key] += 1
            return
        jpeg = frame.jpeg if frame.jpeg is not None else to_jpeg(frame.pixel_format, frame.data, frame.width, frame.height)
        if self.spool.deliver(armed, jpeg):
            self.delivered = True
            self.counts["delivered"] += 1
            LOG.info("part=%d token=%s frame delivered lag=%.3f", armed.part, armed.token, time.monotonic() - armed.armed_at)
            if self.mirror_folder:
                try:
                    mirror(self.mirror_folder, armed, jpeg)
                except OSError as error:
                    LOG.warning("watched folder copy failed: %s", error)

    def step(self, wait=.005):
        armed = self.spool.armed()
        if (armed and armed.token) != (self.current and self.current.token):
            self._switch(armed)
        if self.camera != "up":
            if time.monotonic() < self.next_open or not self._open():
                time.sleep(wait)
                return
        try:
            now = time.monotonic()
            if (self.trigger == "software" and self.current is not None and not self.delivered
                    and now < self.current.deadline_at):
                if self.triggered_at is None:
                    self.source.drain()
                    self.triggered_at = now
                    self.source.trigger()
                elif self.retrigger and now - self.last_trigger >= self.retrigger:
                    # No frame yet (a lost packet or trigger): fire again. The part is still held
                    # and armed, so any frame captured after the first trigger is this part's.
                    self.counts["retriggers"] += 1
                    self.source.trigger()
                    self.last_trigger = now
                if self.last_trigger < self.triggered_at:
                    self.last_trigger = self.triggered_at
            frame = self.source.next(wait)
            if frame is not None:
                self._handle(frame)
                self.last_checked = frame.arrived
            else:
                now = time.monotonic()
                silent = now - self.last_frame
                quiet = self.lost_after if self.frames_since_open else max(self.lost_after, self.first_frame)
                if self.lost_after and ((self.trigger == "free" and silent > quiet) or (
                        self.trigger == "software" and self.triggered_at is not None and not self.delivered
                        and now - max(self.triggered_at, self.last_frame) > self.lost_after)):
                    # A camera that restarted quickly accepts commands but no longer streams to us.
                    raise CameraLost(f"no frame for {self.lost_after:.1f} s")
                if now - self.last_checked > self.check_seconds:
                    self.source.check()
                    self.last_checked = now
        except CameraLost as error:
            self._lost(error)
        except ValueError as error:
            # A frame the collector cannot decode is never delivered; the part times out to recheck.
            self.last_error = f"ValueError: {error}"
            LOG.warning("frame refused: %s", error)
        self.write_status()

    def run(self, stop):
        while not stop.is_set():
            self.step()
        self.source.close()
        self.camera = "down"
        self.write_status(force=True)


# --------------------------------------------------------------------------- configuration

TRIGGERS = ("hardware", "software", "free")


def load(path):
    with Path(path).open("rb") as handle:
        raw = tomllib.load(handle)
    spool = raw.get("spool")
    if not spool or not Path(spool).is_absolute():
        raise ValueError("spool must be the gateway's absolute spool folder")
    camera = raw.get("camera") or {}
    kind = camera.get("kind")
    if kind not in ("genicam", "rtsp", "onvif", "uvc"):
        raise ValueError("camera kind must be genicam, rtsp, onvif or uvc")
    trigger = camera.get("trigger", "free" if kind != "genicam" else "hardware")
    if trigger not in TRIGGERS or (kind != "genicam" and trigger != "free"):
        raise ValueError("RTSP, ONVIF and UVC cameras run free; GenICam takes hardware, software or free")
    pixel_format = camera.get("pixel_format")
    if pixel_format is not None and pixel_format not in FORMATS:
        raise ValueError(f"pixel format must be one of {sorted(FORMATS)}")
    for name in ("settle_s", "stall_s", "retrigger_s", "lost_s", "first_frame_s"):
        value = camera.get(name)
        if value is not None and not (isinstance(value, (int, float)) and 0 <= value <= 10):
            raise ValueError(f"{name} must be 0 to 10 seconds")
    return raw


def open_source(camera):
    kind = camera["kind"]
    if kind == "genicam":
        return GenicamSource(camera.get("producer"), serial=camera.get("serial") or None,
                             exposure_us=camera.get("exposure_us"), gain_db=camera.get("gain_db"),
                             pixel_format=camera.get("pixel_format"), trigger=camera.get("trigger", "hardware"),
                             trigger_line=camera.get("trigger_line", "Line1"))
    ffmpeg = camera.get("ffmpeg", "ffmpeg")
    password = environment_password(camera.get("password_env", "MODU_CAMERA_PASSWORD"))
    if kind == "onvif":
        url = onvif_stream_uri(camera["host"], camera.get("port", 80), camera.get("user", ""), password)
        return FfmpegSource(with_credentials(url, camera.get("user", ""), password), ffmpeg=ffmpeg)
    if kind == "rtsp":
        return FfmpegSource(with_credentials(camera["url"], camera.get("user", ""), password), ffmpeg=ffmpeg)
    options = []
    if camera.get("width") and camera.get("height"):
        options += ["-video_size", f"{camera['width']}x{camera['height']}"]
    if camera.get("input_format"):
        options += ["-input_format", camera["input_format"]]
    return FfmpegSource(camera.get("device", "/dev/video0"), ffmpeg=ffmpeg, input_format="v4l2", input_options=options)


def main(path):
    raw = load(path)
    camera = raw["camera"]
    source = open_source(camera)
    collector = Collector(source, Spool(raw["spool"]), trigger=camera.get("trigger", "hardware" if camera["kind"] == "genicam" else "free"),
                          settle=camera.get("settle_s", .2), stall=camera.get("stall_s", .5),
                          retrigger=camera.get("retrigger_s", .5), lost_after=camera.get("lost_s", 2.0),
                          first_frame=camera.get("first_frame_s", 8.0),
                          mirror_folder=raw.get("mirror_folder") or None, status_file=raw.get("status_file"),
                          config_dir=Path(path).resolve().parent)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    collector.run(stop)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    main(parser.parse_args().config)
