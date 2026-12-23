"""RTSP cameras through a real RTSP server on loopback: frames must belong to the part they are delivered for.

MediaMTX (MIT) serves the stream on loopback with every other protocol switched off. The
publisher (rtsp_publisher.py) encodes the repository's sample photos with a separately
installed LGPL build of FFmpeg: H.264 through OpenH264 (BSD-2-Clause) or MJPEG. Each frame
carries its index as blocks along the top edge, and the publisher logs the monotonic time it
made each frame. The collector reads the stream with the same ffmpeg program (FFmpeg's own
H.264 and MJPEG decoders in libavcodec, LGPL) and delivers frames to the spool.

For every delivered frame the test decodes the index and checks that the frame was made at
or after the moment its part was armed: a frame from before arming would show the previous
part. That is checked while the stream runs steadily, while the publisher stalls, while the
network between collector and server is cut or reset, and while the RTSP server is killed
and restarted.

The tests run when MODU_MEDIAMTX names the mediamtx program and MODU_FFMPEG an ffmpeg with
the libopenh264 encoder.
"""
import asyncio
import json
import os
from pathlib import Path
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time

import numpy as np
from PIL import Image
import pytest

from collector import Collector, Spool
from linesim import FaultProxy
from rtsp_publisher import read_stamp
from sources import FfmpegSource

MEDIAMTX = os.environ.get("MODU_MEDIAMTX")
FFMPEG = os.environ.get("MODU_FFMPEG")
pytestmark = pytest.mark.skipif(not (MEDIAMTX and FFMPEG), reason="set MODU_MEDIAMTX and MODU_FFMPEG")
FPS = 15
SETTLE = .3
PUBLISHER = Path(__file__).with_name("rtsp_publisher.py")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_port(port, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            socket.create_connection(("127.0.0.1", port), .2).close()
            return
        except OSError:
            time.sleep(.05)
    raise AssertionError(f"nothing listening on {port}")


class RtspServer:
    """MediaMTX on loopback: RTSP over TCP only, no API, metrics, HLS, WebRTC, RTMP, SRT or playback."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.port = free_port()
        self.process = None
        self.config = self.folder / "mediamtx.yml"
        self.config.write_text(
            "logLevel: warn\nlogDestinations: [stdout]\nreadTimeout: 10s\nwriteTimeout: 10s\n"
            "api: false\nmetrics: false\npprof: false\nplayback: false\n"
            "rtsp: true\nrtspTransports: [tcp]\nrtspEncryption: \"no\"\n"
            f"rtspAddress: 127.0.0.1:{self.port}\n"
            "rtmp: false\nhls: false\nwebrtc: false\nsrt: false\nmoq: false\n"
            "paths:\n  cam:\n    source: publisher\n", encoding="utf-8")

    def start(self):
        log = (self.folder / "mediamtx.log").open("ab")
        self.process = subprocess.Popen([MEDIAMTX, str(self.config)], cwd=self.folder, stdout=log, stderr=log)
        wait_port(self.port)

    def kill(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(5)

    def url(self, port=None):
        return f"rtsp://127.0.0.1:{port or self.port}/cam"


class Publisher:
    def __init__(self, folder, url, codec):
        self.log = Path(folder) / f"published-{codec}.txt"
        self.process = subprocess.Popen([sys.executable, str(PUBLISHER), FFMPEG, url, codec, str(FPS), str(self.log)],
                                        start_new_session=True)

    def made(self):
        times = {}
        try:
            for line in self.log.read_text(encoding="utf-8").splitlines():
                index, at = line.split()
                times[int(index)] = float(at)
        except FileNotFoundError:
            pass
        return times

    def pause(self):
        os.kill(self.process.pid, signal.SIGSTOP)

    def resume(self):
        os.kill(self.process.pid, signal.SIGCONT)

    def stop(self):
        try:
            os.killpg(self.process.pid, signal.SIGCONT)
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait(5)


class Recording:
    """Wraps the source and reads the index of every frame the collector sees, with its arrival time."""

    def __init__(self, source):
        self.source = source
        self.kind = source.kind
        self.seen = []

    def __getattr__(self, name):
        return getattr(self.source, name)

    def next(self, timeout):
        frame = self.source.next(timeout)
        if frame is not None:
            self.seen.append((frame.arrived, index_of(frame.jpeg)))
        return frame


def index_of(jpeg):
    from io import BytesIO
    return read_stamp(np.asarray(Image.open(BytesIO(jpeg)).convert("RGB")))


class Background:
    def __enter__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        return self

    def run(self, coroutine, timeout=10):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)

    def call(self, function, *args):
        self.loop.call_soon_threadsafe(function, *args)

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()


class Line:
    """Plays the gateway's side of the spool handshake and keeps what happened to every part."""

    def __init__(self, folder):
        self.folder = Path(folder) / "spool"
        self.folder.mkdir()
        self.spool = Spool(self.folder)
        self.parts = []
        self.run_id = os.urandom(4).hex()
        self._publish({"part": 0, "token": None})

    def _publish(self, payload):
        temporary = self.folder / ".armed.json.tmp"
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(temporary, self.folder / "armed.json")

    def part(self, hold=2.5):
        seq = len(self.parts) + 1
        token = f"{self.run_id}-{seq}-{seq}"
        armed_at = time.monotonic()
        self._publish({"part": seq, "token": token, "armedAt": armed_at, "deadlineAt": armed_at + hold})
        frame = self.folder / f"{token}.jpg"
        while time.monotonic() < armed_at + hold and not frame.exists():
            time.sleep(.01)
        self._publish({"part": 0, "token": None})
        jpeg = frame.read_bytes() if frame.exists() else None
        frame.unlink(missing_ok=True)
        ambiguous = (self.folder / f"{token}.ambiguous").exists()
        record = {"seq": seq, "armed_at": armed_at, "jpeg": jpeg, "ambiguous": ambiguous,
                  "index": index_of(jpeg) if jpeg else None, "closed_at": time.monotonic()}
        self.parts.append(record)
        return record


@pytest.fixture
def rig(tmp_path, request):
    codec = request.param
    server = RtspServer(tmp_path)
    server.start()
    publisher = Publisher(tmp_path, server.url(), codec)
    stop = threading.Event()
    things = {"server": server, "publisher": publisher, "stop": stop, "codec": codec, "tmp": tmp_path}
    yield things
    stop.set()
    if "thread" in things:
        things["thread"].join(10)
    publisher.stop()
    server.kill()


def start_collector(rig, url):
    source = Recording(FfmpegSource(url, ffmpeg=FFMPEG, stall_seconds=2.0))
    line = Line(rig["tmp"])
    collector = Collector(source, line.spool, trigger="free", settle=SETTLE, stall=.5, reconnect_seconds=.5,
                          lost_after=2.0)
    thread = threading.Thread(target=collector.run, args=(rig["stop"],), daemon=True)
    thread.start()
    rig["thread"] = thread
    end = time.monotonic() + 20
    while time.monotonic() < end and collector.counts["frames"] < 2 * FPS:
        time.sleep(.05)
    assert collector.counts["frames"] >= 2 * FPS, f"stream never came up: {source.errors[-300:]!r}"
    return line, collector, source


def audit(line, publisher, source):
    """Every delivered frame was made at or after its part was armed, and no frame went to two parts."""
    made = publisher.made()
    delivered = [p for p in line.parts if p["jpeg"] is not None]
    for part in delivered:
        assert part["index"] is not None, f"part {part['seq']}: frame without a readable index"
        assert part["index"] in made, f"part {part['seq']}: frame {part['index']} was never published"
        assert made[part["index"]] >= part["armed_at"], (
            f"part {part['seq']}: frame {part['index']} was made {part['armed_at'] - made[part['index']]:.3f} s "
            "before the part was armed")
        assert not part["ambiguous"]
    indices = [p["index"] for p in delivered]
    assert indices == sorted(set(indices)), "a frame was delivered for two parts or out of order"
    latency = [arrived - made[index] for arrived, index in source.seen if index in made]
    unreadable = sum(1 for _, index in source.seen if index is None)
    # What taking the first frame to arrive `settle` after arming would have done: count the
    # parts it would have given a frame made before the part was armed.
    naive_wrong = 0
    for part in line.parts:
        first = next((index for arrived, index in source.seen
                      if part["armed_at"] + SETTLE <= arrived <= part["closed_at"] and index in made), None)
        if first is not None and made[first] < part["armed_at"]:
            naive_wrong += 1
    return {"delivered": len(delivered), "parts": len(line.parts), "frames": len(source.seen),
            "unreadable": unreadable, "latency_p50": statistics.median(latency) if latency else None,
            "latency_max": max(latency) if latency else None, "naive_wrong": naive_wrong}


CODECS = ["h264", "mjpeg"]


@pytest.mark.parametrize("rig", CODECS, indirect=True)
def test_every_part_gets_a_frame_made_after_it_was_armed(rig):
    line, collector, source = start_collector(rig, rig["server"].url())
    for _ in range(30):
        line.part()
        time.sleep(.15)
    result = audit(line, rig["publisher"], source)
    print("rtsp steady", rig["codec"], result, collector.counts)
    assert result["delivered"] == 30
    assert result["unreadable"] == 0
    # The settle time must cover the whole path from making a frame to receiving it.
    assert result["latency_max"] < SETTLE


@pytest.mark.parametrize("rig", CODECS, indirect=True)
def test_publisher_stall_never_hands_an_old_frame_to_a_new_part(rig):
    line, collector, source = start_collector(rig, rig["server"].url())
    publisher = rig["publisher"]
    for stall in (.8, 3.0):
        line.part()
        publisher.pause()
        timer = threading.Timer(stall, publisher.resume)
        timer.start()
        line.part(hold=stall + 1.5)  # armed during the stall, closes after the stream returns
        timer.join()
        for _ in range(8):
            line.part(hold=4)
            time.sleep(.1)
    result = audit(line, publisher, source)
    print("rtsp stall", rig["codec"], result, collector.counts)
    # Parts armed after the stream came back are served again.
    assert all(p["jpeg"] is not None for p in line.parts[-4:])
    assert collector.counts["unsteady"] + collector.counts["reconnects"] > 0


@pytest.mark.parametrize("rig", CODECS, indirect=True)
def test_network_cut_and_reset_between_camera_and_collector(rig):
    with Background() as loop:
        proxy = loop.run(FaultProxy(rig["server"].port).start())
        line, collector, source = start_collector(rig, rig["server"].url(proxy.port))
        reconnects = collector.counts["reconnects"]
        # A short one-way hold (TCP keeps the frames and delivers them late, in a burst), longer
        # one-way and two-way partitions (the reader gives up and reconnects), and a reset.
        for fault, seconds in (("down", 1.0), ("down", 2.5), ("both", 2.5), ("reset", 0)):
            line.part()
            if fault == "reset":
                loop.call(proxy.kill)
            else:
                loop.call(setattr, proxy, "hold", {"up": fault == "both", "down": True})
            healer = threading.Timer(seconds, loop.call, args=(proxy.heal,))
            healer.start()
            line.part(hold=seconds + 1.5)  # armed during the fault, still armed when it heals
            healer.join()
            for _ in range(10):
                line.part(hold=5)
                time.sleep(.1)
        loop.run(proxy.stop())
    result = audit(line, rig["publisher"], source)
    print("rtsp partition", rig["codec"], result, collector.counts)
    assert collector.counts["reconnects"] > reconnects
    # The short hold really delivered frames late; arrival time alone would have handed an old
    # frame to a newer part, the frame timestamps did not.
    assert result["latency_max"] > .6
    assert result["naive_wrong"] > 0
    assert all(p["jpeg"] is not None for p in line.parts[-4:])


@pytest.mark.parametrize("rig", CODECS, indirect=True)
def test_rtsp_server_killed_and_restarted(rig):
    line, collector, source = start_collector(rig, rig["server"].url())
    server = rig["server"]
    for _ in range(2):
        line.part()
        server.kill()
        line.part(hold=1)
        time.sleep(1)
        server.start()
        for _ in range(12):
            line.part(hold=5)
            time.sleep(.1)
    result = audit(line, rig["publisher"], source)
    print("rtsp restart", rig["codec"], result, collector.counts)
    assert collector.counts["reconnects"] >= 2
    assert all(p["jpeg"] is not None for p in line.parts[-4:])
