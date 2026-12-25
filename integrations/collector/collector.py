"""Camera collector: one frame per armed part token, handed to the gateway's spool.

The gateway is the only program that talks to the PLC. Before it tells the PLC it is busy
with a part, it writes `armed.json` in the spool folder: the part number, a token unique to
this trigger occurrence, and the monotonic times the part was armed and must be done by.
The collector delivers `<token>.jpg` for that token only, under these rules:

- hardware trigger: the PLC fires the camera only after the gateway reports busy, so the
  first frame exposed after the part was armed is the part's frame. Exposure is known only
  from the camera's own timestamp on a verified clock (see below); a frame without one, or
  while the clock is not yet verified, is marked `<token>.untimed` and the gateway answers
  recheck. A second frame for the same token marks the part ambiguous (`<token>.ambiguous`)
  and the gateway answers recheck;
- software trigger: queued frames are dropped, the collector fires TriggerSoftware (again
  after `retrigger` seconds without a frame), and the first frame captured after the first
  trigger is the part's frame. If a trigger fired for an earlier part may still be answered,
  only a frame dated by a verified clock is taken; any other is marked untimed. The first frame
  after the camera was opened is such a frame: a collector that ran before may have fired;
- free run: the first frame captured at least `settle` seconds after arming is the part's
  frame, provided its capture time was trustworthy since before arming (see below). `settle` has no
  default. A constant delay longer than `settle` still hands over a frame made before the part, the
  delay can change with every reconnection, and the collector cannot measure it.

These rules drop frames that are certainly or possibly of another part. They prove nothing: a path that
delays every frame by the same time looks right to all of them. The gateway therefore passes no part on
their word (`capture_unproven`); it sends the photo to the server so that a reject stands.

Before the frame the collector writes `<token>.source`, which says how its camera is triggered. Every frame of
a triggered camera that is not delivered goes to `unattributed/`: the gateway inspects it apart, because a
defect in it must be found even though nobody can say which part it shows.

Capture time comes from the frame's own timestamp whenever there is one: the GenICam device
timestamp, or the stream timestamp FFmpeg reports for RTSP and UVC. It is mapped to this
host's monotonic clock by the smallest delay seen (`Clock`), so a frame that sat in a queue
is dated when it was made, not when it arrived. The mapping is verified only after several
frames agree on that delay: the first frame's delay alone is never trusted, because that
frame may itself have waited in a queue. Without a timestamp nothing
shows when a frame was taken, and a part photographed by trigger or by a free-running stream gets none.
The mapping dates a frame by when it would have arrived without queueing. A free-running stream is
late by a time of its own on every connection (decoder, server, network), and no check of times shows a constant delay. So a
frame of such a camera is used only when it is shown, for this connection, to be younger than the part
(`Connection`): the first frame cannot have been on the way for longer than the connection was open,
apart from the time a frame spends inside the camera or a relay behind it, which `settle` has to cover and the commissioning checklist
measures. A connection that cannot show it gives the part no photo. A frame that fits no armed token is dropped and
counted. Nothing here decides pass or reject; the gateway sends the frame to the server
through the line inference request.

Every file written for a token is put in place under the spool lock shared with the gateway,
after checking that the token is still armed. Once the gateway has withdrawn a token nothing
more is written for it.

A copy of every delivered frame can also go to the product's watched folder
(`mirror_folder`), written under a temporary name and renamed when complete.

The gateway and the collector must run on the same host: both use time.monotonic().
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import signal
import sys
import threading
import time
import tomllib

from pixels import FORMATS, to_jpeg

# The gateway folder is installed next to this one and shares the spool lock.
_GATEWAY = str(Path(__file__).resolve().parents[1] / "gateway")
if _GATEWAY not in sys.path:
    sys.path.append(_GATEWAY)
from line_platform import replace_file, sharing_error, spool_lock, with_run  # noqa: E402
from sources import (CameraLost, FfmpegSource, GenicamSource, environment_password, onvif_stream_uri,  # noqa: E402
                     with_credentials)

WINDOWS = os.name == "nt"
LOG = logging.getLogger("modu.collector")
SETTLE_REQUIRED = ("자유 촬영 카메라에는 settle_s(초)를 반드시 지정하십시오. 기본값이 없습니다. 카메라 앞에 밀리초 시계를 "
                   "띄워 놓고 부품 등록 시각과 찍힌 시계를 비교해 노출부터 도착까지 걸리는 시간을 잽니다. 카메라를 여러 번 "
                   "다시 연결해 재고 가장 긴 값에 여유를 더하십시오. 값을 지정해도 자유 촬영 카메라의 부품은 자동 합격하지 않습니다.")
HELD_SECONDS = .03  # longest wait for a file in use while the collector itself holds the spool lock. The gateway waits
                    # .1 s for the lock: on Windows it always got it with .03 s and missed it with .1 s in 4 of 10 tries
LOCK_SECONDS = .5   # longest wait for the spool lock; the gateway holds it for milliseconds,
                    # and for 0.1 s at most while another program keeps armed.json open


@dataclass(frozen=True)
class Armed:
    part: int
    token: str
    armed_at: float
    deadline_at: float
    part_code: str | None = None
    run: str | None = None     # production, or the id of the commissioning run


READ = object()


class Spool:
    def __init__(self, folder, part_code=None, *, code_only=False, trigger=None):
        self.folder = Path(folder)
        self.part_code, self.code_only = part_code, code_only
        self.trigger = trigger   # how the camera is triggered
        self.unmarked = 0        # parts with two frames that could not be marked, see `ambiguous`

    def armed(self):
        try:
            raw = json.loads((self.folder / "armed.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not raw.get("token"):
            return None
        try:
            return Armed(int(raw["part"]), str(raw["token"]), float(raw["armedAt"]), float(raw["deadlineAt"]),
                         raw.get("partCode"), raw.get("run"))
        except (KeyError, TypeError, ValueError):
            return None

    def run(self):
        """The run of the gateway that wrote armed.json, or None when it cannot be read."""
        try:
            return json.loads((self.folder / "armed.json").read_text(encoding="utf-8")).get("run")
        except (OSError, ValueError, AttributeError):
            return None

    def _still_armed(self, armed):
        current = self.armed()
        return current is not None and current.token == armed.token

    def _occupied(self, armed):
        """This camera already produced something for the token: any further frame is a second one."""
        token = armed.token
        if self.code_only:
            names = (f"{token}.cameracode", f"{token}.codeuntimed")
        else:
            names = (f"{token}.jpg", f"inspected/{token}.jpg", f"taken/{token}.jpg", f"{token}.photocode",
                     f"{token}.untimed")
        return any((self.folder / name).exists() for name in names)

    def _place(self, armed, name, data):
        """Put `name` in place for the token, under the spool lock and only while it is armed.

        The gateway withdraws a token under the same lock before it confirms the part, so a file
        either is in place before that confirmation or is never written. Returns True if written.
        False also when another program holds the file (Windows): that costs this part its photo, not the
        parts after it theirs.
        """
        temporary = self.folder / f".{name}.tmp"
        if temporary.exists():   # left by an earlier frame of the part, and perhaps still held
            temporary = self.folder / f".{name}.{time.monotonic_ns()}.tmp"
        if isinstance(data, str):
            temporary.write_text(data, encoding="utf-8")
        else:
            temporary.write_bytes(data)
        placed = False
        try:
            with spool_lock(self.folder, LOCK_SECONDS) as held:
                if held and self._still_armed(armed):
                    replace_file(temporary, self.folder / name, time.monotonic() + HELD_SECONDS)
                    placed = True
        except PermissionError as error:
            if not sharing_error(error):
                raise
            LOG.warning("%s not placed, another program holds it%s (%s)", temporary.name,
                        " or this account may not change it" if error.winerror == 5 else "", _number(error))
        finally:
            if not placed:
                try:
                    temporary.unlink(missing_ok=True)
                except PermissionError as error:
                    if not sharing_error(error):
                        raise
        return placed

    def deliver(self, armed, jpeg):
        """Write `<token>.jpg` atomically while the token is still armed. Returns True if written."""
        if self._occupied(armed):
            self.ambiguous(armed)
            return False
        if self.code_only or self.part_code in ("photo", "both") or self.part_code != armed.part_code:
            if not self._deliver_code(armed, jpeg):
                return False
            if self.code_only:
                return True
        # Placed before the frame, so the gateway never finds the frame without it.
        if not self._place(armed, f"{armed.token}.source", json.dumps(dict(token=armed.token, trigger=self.trigger,
                                                                          run=armed.run))):
            return False
        return self._place(armed, f"{armed.token}.jpg", jpeg)

    def _deliver_code(self, armed, jpeg):
        # The primary sidecar precedes the JPEG. The other camera has its own
        # capture clock and can finish before the inspection frame arrives.
        from part_code import read
        suffix = "cameracode" if self.code_only else "photocode"
        eci = None
        if self.part_code != armed.part_code:
            code, reason = None, "code_configuration"
        else:
            try:
                code, eci, reason = read(jpeg)
            except Exception as error:
                LOG.warning("part code unreadable (%s)", type(error).__name__)
                code, reason = None, "code_unreadable"
        return self._place(armed, f"{armed.token}.{suffix}",
                           json.dumps(dict(token=armed.token, code=code, eci=eci, reason=reason, trigger=self.trigger)))

    def ambiguous(self, armed):
        """Mark a second frame for the token. Nothing is marked once the token was withdrawn.

        What the gateway needs for a pass is taken away first: that needs no space and no lock. A gateway that has
        taken the first photo by then misses it, so the part cannot pass, marker or not. One that takes the photo
        only afterwards does not know that it was there: then the marker alone has to say it, as it has to when
        another program holds that file (Windows). A marker that cannot be written is counted and told in both cases.
        Returns True when the marker is in place or that file is gone."""
        if not self._still_armed(armed):
            return False
        marker, code = f"{armed.token}.{'code' if self.code_only else ''}ambiguous", self.folder / f"{armed.token}.cameracode"

        def take_away():
            """True: done. None: there is none. False: another program holds it."""
            try:
                if self.code_only:   # the code stays readable: it still names the recheck
                    replace_file(code, self.folder / marker)
                else:
                    (self.folder / f"{armed.token}.source").unlink()
                return True
            except FileNotFoundError:
                return None
            except PermissionError as error:
                if not sharing_error(error):
                    raise
                return False

        photo = self.folder / f"{armed.token}.jpg"
        early = not self.code_only and photo.exists()   # asked before: the gateway looks for the file, then takes the photo
        gone, placed = take_away(), False
        if gone and self.code_only:
            return True
        try:
            placed = self._place(armed, marker, "second frame for one part\n")
        finally:
            if gone is False:
                gone = take_away()
            silent = gone is False or gone and early
            if silent and not placed and not (self.folder / marker).exists():   # an earlier frame may have marked it
                self.unmarked += 1
                LOG.error("part=%d token=%s has two frames and nothing says so: it may be confirmed with one of them",
                          armed.part, armed.token)
        return placed or gone is not False

    def untimed(self, armed):
        """The frame may belong to the token but its exposure time cannot be verified: recheck."""
        if self._occupied(armed):
            self.ambiguous(armed)
            return False
        suffix = "codeuntimed" if self.code_only else "untimed"
        return self._place(armed, f"{armed.token}.{suffix}", "capture time not verified\n")


    def unattributed(self, armed, jpeg, run=READ):
        """Keep a photo that is not, or not certainly, of the armed part. The gateway inspects it apart, in the run its
        name carries: that of the part, else ``run``, else the present one. Without a run nobody sends it."""
        folder = self.folder / "unattributed"
        folder.mkdir(parents=True, exist_ok=True)
        run = armed.run if armed else self.run() if run is READ else run
        name = with_run(f"{armed.token if armed else 'none'}-{time.monotonic_ns()}.jpg", run)
        temporary = folder / f".{name}.tmp"
        temporary.write_bytes(jpeg)
        replace_file(temporary, folder / name)   # when it fails the temporary file is the only copy: it stays


def _number(error):
    return f"{type(error).__name__} {getattr(error, 'winerror', None) or getattr(error, 'errno', None) or error}"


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
    `creep` seconds per second, and only with frames that are within `agree` seconds of it:
    enough for oscillator drift and for a camera that counts frames at a nominal rate slightly
    off its real one (30 against 29.97 frames per second is 0.1 %). A frame further behind never
    moves the floor: it is dated by its camera time, however long that lasts. Only after a pause
    without any frame could drift explain such a delay as well as a queue: then the mapping
    starts again, untrusted.

    The floor is only an upper bound on the delay until frames confirm it: the first frame's
    lag is all the clock knows, and that frame may itself have waited in a queue, which would
    date older frames as newer. The mapping is therefore trusted once `settled` frames had a
    lag within `agree` seconds of the floor, and trust starts again whenever the floor drops by
    more than `agree` (the earlier floor included queueing), in one step or over a few seconds as a
    backlog drains frame by frame, or camera time goes backwards (the
    camera or the stream restarted).
    """

    def __init__(self, creep=5e-3, settled=5, agree=.02):
        self.creep, self.settled, self.agree = creep, settled, agree
        self.reset()

    def reset(self):
        self.floor = self.last_device = self.last_arrival = self.fresh_at = None
        self.steady_from = None   # (floor, arrival) that a draining backlog is measured from
        self.seen = self.waiting = 0
        self.since = float("inf")

    def captured(self, frame):
        if frame.device_seconds is None:
            return frame.arrived
        if self.last_device is not None and frame.device_seconds < self.last_device:
            self.reset()
        pause = 0.0 if self.last_arrival is None else max(0.0, frame.arrived - self.last_arrival)
        self.last_device, self.last_arrival = frame.device_seconds, frame.arrived
        lag = frame.arrived - frame.device_seconds
        if self.floor is not None and lag - self.floor > self.agree:
            if lag - self.floor > self.agree + self.creep * pause:
                self.waiting += 1
                return frame.device_seconds + self.floor
            self.reset()
            self.last_device, self.last_arrival = frame.device_seconds, frame.arrived
        if self.floor is None:
            self.floor = lag
        else:
            if lag < self.floor - self.agree:
                self.seen, self.since = 0, float("inf")
            self.floor = min(self.floor + self.creep * pause, lag)
        self.fresh_at, self.waiting = frame.arrived, 0
        if self.steady_from is None:
            self.steady_from = self.floor, frame.arrived
        before, at = self.steady_from
        if before - self.floor > self.agree + self.creep * (frame.arrived - at):
            self.seen, self.since = 0, float("inf")
            self.steady_from = self.floor, frame.arrived
        elif frame.arrived - at > 3.0:
            self.steady_from = self.floor, frame.arrived
        self.seen += 1
        if self.seen == self.settled:
            self.since = frame.arrived
        return frame.device_seconds + self.floor

    def behind(self, now, frames=5, seconds=3.0):
        """Every recent frame waited in a queue: this source will not catch up by itself.

        Only for triggered cameras. A free-running stream delayed by a busy computer is dated correctly
        as it is; opened again, it would take the delay of that moment for the path's own.
        """
        return self.waiting >= frames and now - self.fresh_at >= seconds

    def trusted_since(self):
        return self.since

    def trusted(self):
        return self.since < float("inf")


class Connection:
    """The latest a frame of this connection can be, for a free-running stream.

    Its first frame left the camera, or the relay the camera sends to, after the connection was opened, so it was on
    the way for `first arrival - opened` at the most. What it spent there before is unknown here: `settle` covers it. A later frame was as late as the first one plus what its lag (arrival - camera time) had grown
    since. That bound uses no measured or assumed delay and holds for a constant one, which no comparison of
    times can show. `captured` gives the earliest moment a frame can have been taken. A frame without a camera
    time could have fallen behind unseen: nothing is known of it.

    A camera whose oscillator is slow against this host looks ever later. The bound stays right and gets wider
    with the floor of the clock (`slack`), until the stream is opened again.
    """

    def __init__(self, opened):
        self.opened = opened
        self.first = self.lowest = self.last = None   # arrival of the first frame, smallest lag, last camera time
        self.restarted = False   # camera time ran backwards: the bound is as wide as the connection is old

    def slack(self, floor):
        """How much later than the truth a frame that did not wait anywhere may look."""
        return float("inf") if self.first is None else self.first - self.opened + max(0.0, (floor or 0) - self.lowest)

    def captured(self, frame):
        made = frame.device_seconds
        if made is None or frame.arrived < self.opened:
            return float("-inf")
        if self.last is not None and made < self.last:
            self.first, self.restarted = None, True
        self.last = made
        lag = frame.arrived - made
        if self.first is None:
            self.first, self.lowest = frame.arrived, lag
        self.lowest = min(self.lowest, lag)
        return made + self.lowest - (self.first - self.opened)


def _jpeg(frame):
    return frame.jpeg if frame.jpeg is not None else to_jpeg(frame.pixel_format, frame.data, frame.width, frame.height)


class Collector:
    def __init__(self, source, spool, *, trigger, settle=None, stall=None, mirror_folder=None, status_file=None,
                 config_dir=None, reconnect_seconds=1.0, check_seconds=1.0, retrigger=.5, lost_after=2.0, first_frame=8.0):
        if trigger not in ("hardware", "software", "free"):
            raise ValueError("trigger must be hardware, software or free")
        if trigger == "free" and settle is None:
            raise ValueError(SETTLE_REQUIRED)
        self.source, self.spool, self.trigger = source, spool, trigger
        spool.trigger = trigger
        self.settle = settle   # `stall` of earlier configurations is taken and not used any more, see Connection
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
        self.timestamps = None  # the last frame carried a camera timestamp
        self.fired = 0          # software triggers since the camera was opened
        self.first = 0          # how many of them were fired before the current part's
        self.answered = 0       # frames that can be answers to them
        self.stale = False      # an earlier software trigger may still be answered during this part
        self.owed = 0           # triggered parts that closed without their frame, which may still arrive
        self.restart = None     # why the camera has to be opened again after this frame
        self.clock = Clock()
        self.connection = Connection(time.monotonic())
        self.slack, self.reopened = float("inf"), False   # the smallest of any connection; opened again for it
        self.run_id, self.run_since = None, time.monotonic()   # of the photos without a part
        self.current = None
        self.delivered = False
        self.triggered_at = None
        self.last_trigger = 0.0
        self.next_open = 0.0
        self.last_frame = time.monotonic()
        self.last_checked = time.monotonic()
        self.counts = {"frames": 0, "delivered": 0, "ambiguous": 0, "no_part": 0, "too_early": 0,
                       "unsteady": 0, "reconnects": 0, "late_parts": 0, "retriggers": 0, "extra": 0, "untimed": 0, "unattributed": 0,
                       "not_kept": 0}   # photos without a part that did not get into unattributed/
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
        # timestamps: whether the last frame carried the camera's own time (None before the first frame);
        # clockVerified: whether the camera clock check passed since the camera was opened, and no triggered
        # part closed without its frame since then: the next frame could be that one (_verified).
        # photoAfterSeconds: free run only, how long after its registration a part's photo is taken at the latest while
        # the stream runs steadily; None as long as this connection shows nothing (Connection.slack).
        after = self.settle + self.connection.slack(self.clock.floor) if self.trigger == "free" else float("inf")
        data = {"camera": self.camera, "kind": getattr(self.source, "kind", "?"), "trigger": self.trigger,
                "lastError": self.last_error, "updatedAt": time.time(), "timestamps": self.timestamps,
                "clockVerified": self.clock.trusted() and not self.owed,
                "photoAfterSeconds": round(after, 3) if after < float("inf") else None,
                "ambiguous_unmarked": self.spool.unmarked, **self.counts}
        temporary = self.status_file.with_suffix(".tmp")
        try:
            self.status_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.status_file)
        except OSError as error:
            # A persistent failure is reported once, not once a second; a later recovery and a new
            # failure are reported again. Without the file the doctor cannot see the collector.
            if not self.status_failing:
                try:
                    display = os.path.relpath(self.status_file, self.config_dir)
                except ValueError:  # Windows drives can differ
                    display = self.status_file.name
                LOG.warning("collector status file %s not written (%s); the doctor cannot follow this collector",
                            display, type(error).__name__)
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

    def _open(self):
        opened = time.monotonic()
        try:
            self.source.open()
        except Exception as error:  # producer missing, camera absent, stream refused
            self.last_error = f"{type(error).__name__}: {error}"
            self.source.close()
            self.next_open = time.monotonic() + self.reconnect_seconds
            return False
        self.camera = "up"
        self.frames_since_open = self.fired = self.first = self.answered = self.owed = 0
        self.last_frame = self.last_checked = time.monotonic()
        self.clock.reset()
        self.connection = Connection(opened)
        LOG.info("camera open kind=%s trigger=%s", getattr(self.source, "kind", "?"), self.trigger)
        return True

    def _switch(self, armed):
        if self.current is not None and not self.delivered:
            self.counts["late_parts"] += 1
            LOG.warning("part=%d token=%s closed without a frame", self.current.part, self.current.token)
            self.owed += self.trigger == "hardware" or self.triggered_at is not None
        self.current, self.delivered, self.triggered_at, self.stale = armed, False, None, False

    def _eligible(self, captured, earliest):
        armed = self.current
        if self.trigger == "software":
            return self.triggered_at is not None and captured >= self.triggered_at
        if self.trigger == "hardware":
            return captured >= armed.armed_at
        # Free run: the frame must be from after arming plus `settle`, by a mapping that was already trusted
        # when the part was armed and also when it was as late as a frame of this connection can be.
        return min(captured, earliest) >= armed.armed_at + self.settle and self.clock.trusted_since() <= armed.armed_at

    def _hopeless(self, armed):
        """No frame of this connection can be shown in time to be of this part: the part is told so at once."""
        slack = self.connection.slack(self.clock.floor)
        self.slack = min(self.slack, slack)
        late = armed.armed_at + self.settle + slack > armed.deadline_at
        if not late and self.clock.trusted_since() <= armed.armed_at:
            return
        self.delivered = self.spool.untimed(armed)
        self.counts["untimed"] += self.delivered
        LOG.warning("part=%d token=%s this connection cannot show in time that a photo is of this part: recheck",
                    armed.part, armed.token)
        # A stream that took long to begin does better when it is opened again, unless it never has.
        if late and (not self.reopened or slack > self.slack + self.settle):
            self.reopened, self.restart = True, "this connection shows too late when a photo was taken"

    def _verified(self, timed):
        """The eligible frame's exposure time is proven to be after the part was armed.

        Eligibility compares a time that is never earlier than the real exposure: the arrival
        time, or the camera time plus the smallest delay seen. Only a verified clock makes it
        exact enough to tell this part's frame from a late frame of an earlier trigger, and not even that
        one while a frame is missing: a constant delay never shows in it.
        """
        if self.trigger == "free":
            return True
        return not self.owed and (timed and self.clock.trusted() or self.trigger == "software" and not self.stale)

    def _apart(self, frame, armed, captured=float("-inf")):
        """A triggered camera made this exposure for some part, though it is not known which: a defect in it
        must still be found. A free-running camera's frames between parts show nothing in particular."""
        if self.trigger == "free" or self.spool.code_only:
            return
        try:
            # A frame from before this run, or that may be, belongs to no run anybody can name.
            self.spool.unattributed(armed, _jpeg(frame), self.run_id if captured > self.run_since + self.clock.agree else None)
            self.counts["unattributed"] += 1
        except (OSError, ValueError) as error:
            self.counts["not_kept"] += 1
            LOG.warning("photo without a part not kept: %s (%s)",
                        Path(getattr(error, "filename", None) or "").name or "no file", _number(error))

    def _handle(self, frame):
        self.counts["frames"] += 1
        self.frames_since_open += 1
        self.last_frame = frame.arrived
        captured = self.clock.captured(frame)
        earliest = self.connection.captured(frame)
        if (frame.device_seconds is not None) != self.timestamps:
            self.timestamps = frame.device_seconds is not None
            if not self.timestamps and self.trigger == "hardware":
                LOG.warning("hardware-triggered frames carry no camera timestamp: every part is a recheck")
        armed = self.current
        timed = frame.device_seconds is not None
        early = armed is not None and not self._eligible(captured, earliest)
        # A frame from before this part's first trigger can only answer an earlier part's trigger, and a
        # frame nobody asked for answers none.
        self.answered = min(self.answered + 1, max(self.first, self.answered) if early else self.fired)
        if armed is None or frame.arrived > armed.deadline_at:
            self.counts["no_part"] += 1
            self.owed = max(0, self.owed - 1)
            self._apart(frame, armed, captured)
            return
        if self.delivered:
            if self.trigger == "hardware" and captured >= armed.armed_at:
                # The PLC fired the camera twice for one part number: which frame is the part is unknown.
                self.counts["ambiguous"] += 1
                LOG.warning("part=%d token=%s second frame: ambiguous", armed.part, armed.token)
                try:
                    self.spool.ambiguous(armed)
                finally:
                    self._apart(frame, armed)
            else:
                # Software trigger: the collector fired every frame after arming, all of this part.
                # Free run: later frames are expected and not needed.
                self.counts["extra"] += 1
                self._apart(frame, armed)
            return
        if early:
            key = "unsteady" if self.trigger == "free" and captured >= armed.armed_at + self.settle else "too_early"
            self.counts[key] += 1
            self.owed = max(0, self.owed - 1)
            self._apart(frame, None, captured)
            if self.trigger == "free":
                self._hopeless(armed)
            return
        if not self._verified(timed):
            if self.owed:
                self.restart = "a frame is missing"
            # Possibly this part's frame, possibly a late one from an earlier trigger: recheck.
            self.delivered = True
            self.counts["untimed"] += 1
            self.spool.untimed(armed)
            LOG.warning("part=%d token=%s camera clock check not passed: recheck", armed.part, armed.token)
            self._apart(frame, armed)
            return
        # One exposure per part: this frame is the part's even if it cannot be decoded or stored,
        # and any further one is a second frame. A software-triggered or free-running camera makes
        # further frames of the same part, so there the next one may still be used.
        self.delivered = self.trigger == "hardware"
        jpeg = _jpeg(frame)
        if self.spool.deliver(armed, jpeg):
            self.delivered = True
            self.counts["delivered"] += 1
            LOG.info("part=%d token=%s frame delivered lag=%.3f", armed.part, armed.token, time.monotonic() - armed.armed_at)
            if self.mirror_folder:
                try:
                    mirror(self.mirror_folder, armed, jpeg)
                except OSError as error:
                    LOG.warning("watched folder copy failed: %s", error)
        else:   # the part closed meanwhile, or it already has a photo
            self._apart(frame, armed)

    def step(self, wait=.005):
        armed, run = self.spool.armed(), self.spool.run()
        if run != self.run_id:
            self.run_id, self.run_since = run, time.monotonic()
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
                    # Every trigger yields at most one frame. Fewer frames than triggers so far
                    # means a frame of an earlier part may still arrive after this trigger.
                    self.stale = self.fired > self.answered or not self.frames_since_open
                    self.first = self.fired
                    self.fired += 1
                    self.source.trigger()
                elif self.retrigger and now - self.last_trigger >= self.retrigger:
                    # No frame yet (a lost packet or trigger): fire again. The part is still held
                    # and armed, so any frame captured after the first trigger is this part's.
                    self.counts["retriggers"] += 1
                    self.fired += 1
                    self.source.trigger()
                    self.last_trigger = now
                if self.last_trigger < self.triggered_at:
                    self.last_trigger = self.triggered_at
            frame = self.source.next(wait)
            if frame is not None:
                self._handle(frame)
                self.last_checked = frame.arrived
                if self.trigger != "free" and self.clock.behind(frame.arrived):
                    raise CameraLost("frames keep arriving late")
                if self.trigger == "free" and self.current is None and (self.connection.restarted or self.clock.floor is not None
                        and self.connection.slack(self.clock.floor) - self.connection.slack(0) > self.settle):
                    self.restart = "this connection no longer shows closely enough when a photo was taken"
                if self.owed and not self.clock.trusted():
                    self.restart = "a frame is missing and the camera clock is not verified"
                if self.restart:
                    # A path that stays one frame behind delays every frame by the same time: no check of
                    # times finds it. Opening the camera again drops what is on the way.
                    reason, self.restart = self.restart, None
                    raise CameraLost(reason)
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
        try:
            while not stop.is_set():
                self.step()
        finally:
            self.source.close()
        self.camera = "down"
        self.write_status(force=True)


# --------------------------------------------------------------------------- configuration

TRIGGERS = ("hardware", "software", "free")


def load(path):
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))
    spool = raw.get("spool")
    if not spool or not Path(spool).is_absolute():
        raise ValueError("spool must be the gateway's absolute spool folder")
    mode = raw.get("part_code")
    if mode not in (None, "photo", "camera", "both") or (mode in ("camera", "both")) != ("code_camera" in raw):
        raise ValueError("부품 코드 방식과 코드 카메라 설정을 확인하십시오.")
    _validate_camera(raw.get("camera") or {})
    if "code_camera" in raw:
        if not isinstance(raw["code_camera"], dict):
            raise ValueError("코드 카메라 설정을 확인하십시오.")
        raw["code_camera"].setdefault("password_env", "MODU_CODE_CAMERA_PASSWORD")
        _validate_camera(raw["code_camera"])
    return raw


def _validate_camera(camera):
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
    if trigger == "free" and not camera.get("settle_s"):
        raise ValueError(SETTLE_REQUIRED)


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
    if WINDOWS:
        if not camera.get("device"):
            raise ValueError("UVC requires a DirectShow video device name")
        if camera.get("input_format"):
            options += ["-pixel_format", camera["input_format"]]
        return FfmpegSource("video=" + camera["device"], ffmpeg=ffmpeg, input_format="dshow", input_options=options)
    if camera.get("input_format"):
        options += ["-input_format", camera["input_format"]]
    return FfmpegSource(camera.get("device", "/dev/video0"), ffmpeg=ffmpeg, input_format="v4l2", input_options=options)


def _collector(path, raw, code_only=False):
    camera = raw["code_camera" if code_only else "camera"]
    spool = Spool(raw["spool"], raw.get("part_code"), code_only=code_only)
    status = raw.get("status_file")
    if code_only and status:
        status = str(Path(status).with_suffix(".code.json"))
    return Collector(open_source(camera), spool,
                     trigger=camera.get("trigger", "hardware" if camera["kind"] == "genicam" else "free"),
                     settle=camera.get("settle_s"),
                     retrigger=camera.get("retrigger_s", .5), lost_after=camera.get("lost_s", 2.0),
                     first_frame=camera.get("first_frame_s", 8.0),
                     mirror_folder=None if code_only else raw.get("mirror_folder") or None,
                     status_file=status, config_dir=Path(path).resolve().parent)


def _code_loop(path, raw, stop):
    # Discovery itself can fail (e.g. ONVIF). Keep inspecting on the main camera.
    while not stop.is_set():
        try:
            _collector(path, raw, True).run(stop)
        except Exception as error:
            LOG.warning("code camera unavailable (%s)", type(error).__name__)
            stop.wait(1)


def main(path, stop=None, raw=None):
    if raw is None:
        raw = load(path)
    collector = _collector(path, raw)
    if stop is None:
        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        signal.signal(signal.SIGINT, lambda *_: stop.set())
    worker = None
    if "code_camera" in raw:
        worker = threading.Thread(target=_code_loop, args=(path, raw, stop), daemon=True)
        worker.start()
    try:
        collector.run(stop)
    finally:
        if worker:
            stop.set()
            worker.join(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = parser.parse_args().config
    if WINDOWS:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gateway"))
        from line_platform import require_collector_site
        require_collector_site(path.absolute().parent)
    main(path)
