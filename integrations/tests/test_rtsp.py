"""RTSP cameras through a real RTSP server on loopback: frames must belong to the part they are delivered for.

MediaMTX (MIT) serves the stream on loopback with every other protocol switched off. The
publisher (rtsp_publisher.py) encodes the repository's sample photos with a separately
installed LGPL build of FFmpeg: H.264 through OpenH264 (BSD-2-Clause) or MJPEG. Each frame
carries its index as blocks along the top edge, and the publisher logs the monotonic time it
made each frame. The collector reads the stream with the same ffmpeg program (FFmpeg's own
H.264 and MJPEG decoders in libavcodec, LGPL) and delivers frames to the spool.

These tests assert two rules. Every delivered frame was made after its part was armed: an earlier one would show
the previous part. And no part photographed by such a free-running camera is ever passed: the model here passes
everything; the gateway's own code takes each delivered frame from the spool and must answer recheck with the
reason `capture_unproven`. Both are checked while the stream runs steadily,
while the publisher stalls, while the network between collector and server is cut or reset, and while the
RTSP server is killed and restarted. The tests also check that parts are served again after each fault and
that no frame is delivered for two parts.

The delay of the stream changes from one connection to the next and can be longer than `settle` (RL16). The collector
gives a frame to a part only when it can show for the present connection that the frame was made late enough
(collector.Connection), so the first rule holds whatever the delay is. The delays are printed as information.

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
from gateway import Inspector, Part, Refused, SpoolFrames
from linesim import FaultProxy
from modu_line import Decision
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


class PassingModel:
    """The line server with a model that passes every photo. It ignores the reason the gateway sends."""

    def __init__(self):
        self.photo = None

    def inspect_bytes(self, data, name, *, part_id=None, **_):
        self.photo = data
        return Decision("합격", ["OK"], [], "ab" * 16, part_id)


class Line:
    """Runs the gateway's own handshake, photo intake and answer for one part after another."""

    def __init__(self, folder):
        self.spool = Spool(Path(folder) / "spool")
        self.model = PassingModel()
        self.gateway = Inspector(self.model, SpoolFrames(self.spool.folder))
        self.gateway.frames.startup()
        self.parts = []
        self.run_id = os.urandom(4).hex()

    def part(self, hold=2.5):
        seq = len(self.parts) + 1
        part = Part(seq, f"{self.run_id}-{seq}-{seq}", time.monotonic() + hold)
        self.model.photo = decision = None
        self.gateway.arm(part)
        try:
            decision = self.gateway(part)
        except Refused:
            pass  # no frame in time, or none that can be shown to be of this part: the gateway answers recheck
        ambiguous = self.gateway.frames.ambiguous(part)
        self.gateway.close(part)
        jpeg = self.model.photo
        record = {"seq": seq, "armed_at": part.armed_at, "jpeg": jpeg, "ambiguous": ambiguous, "decision": decision,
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
    """Every delivered frame was made at or after its part was armed, no part was passed, and no frame went to two
    parts. The delays are measured, not asserted."""
    made = publisher.made()
    delivered = [p for p in line.parts if p["jpeg"] is not None]
    for part in delivered:
        assert part["index"] is not None, f"part {part['seq']}: frame without a readable index"
        assert part["index"] in made, f"part {part['seq']}: frame {part['index']} was never published"
        assert made[part["index"]] >= part["armed_at"], (
            f"part {part['seq']}: frame {part['index']} was made {part['armed_at'] - made[part['index']]:.3f} s "
            "before the part was armed")
        assert not part["ambiguous"]
        assert part["decision"].verdict == "재검", f"part {part['seq']} was passed on a free-running camera"
        assert part["decision"].reasons == ["capture_unproven", "OK"]
    indices = [p["index"] for p in delivered]
    assert indices == sorted(set(indices)), "a frame was delivered for two parts or out of order"
    latency = [arrived - made[index] for arrived, index in source.seen if index in made]
    unreadable = sum(1 for _, index in source.seen if index is None)
    return {"delivered": len(delivered), "parts": len(line.parts), "frames": len(source.seen),
            "unreadable": unreadable, "latency_p50": statistics.median(latency) if latency else None,
            "latency_max": max(latency) if latency else None}


CODECS = ["h264", "mjpeg"]


@pytest.mark.parametrize("rig", CODECS, indirect=True)
def test_steady_stream_serves_every_part_and_passes_none(rig):
    line, collector, source = start_collector(rig, rig["server"].url())
    for _ in range(30):
        line.part(hold=6)   # near the default deadline: opening an H.264 stream takes seconds, and every part waits as long
        time.sleep(.15)
    result = audit(line, rig["publisher"], source)
    print("rtsp steady", rig["codec"], result, collector.counts)
    assert result["delivered"] == 30
    assert result["unreadable"] == 0


@pytest.mark.parametrize("rig", CODECS, indirect=True)
def test_stream_delay_is_recorded_for_several_connections(rig, record_property):
    """Information only: the time from making a frame to its arrival, for each of three connections. It is
    printed and stored in the test report. Nothing is asserted about its size."""
    line, collector, source = start_collector(rig, rig["server"].url())
    connections = []
    for n in range(3):
        if n:
            reconnects = collector.counts["reconnects"]
            source.close()   # the collector finds the stream gone and connects again
            end = time.monotonic() + 20
            while time.monotonic() < end and not (collector.counts["reconnects"] > reconnects and collector.camera == "up"
                                                  and collector.frames_since_open >= FPS):
                time.sleep(.02)
            assert collector.counts["reconnects"] > reconnects and collector.frames_since_open >= FPS
        first = len(source.seen)
        end = time.monotonic() + 10
        while time.monotonic() < end and len(source.seen) < first + 2 * FPS:
            time.sleep(.02)
        made = rig["publisher"].made()
        delays = [arrived - made[index] for arrived, index in source.seen[first:] if index in made]
        assert delays, "no frame arrived"
        connections.append({"smallest": round(min(delays), 3), "median": round(statistics.median(delays), 3),
                            "largest": round(max(delays), 3)})
    record_property("stream_delay_seconds", json.dumps(connections))
    print("rtsp stream delay", rig["codec"], connections)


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
        # A part that a slowly opened stream cannot serve in time has the collector open it again. The faults have to
        # hit a connection that stays, else nothing on it can be late.
        for _ in range(12):
            reconnects = collector.counts["reconnects"]
            line.part()
            if line.part(hold=6)["jpeg"] is not None and collector.counts["reconnects"] == reconnects:
                break
        else:
            pytest.fail("no connection stayed and served a part")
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
            # While a new connection cannot show the time of a photo, a part is answered at once: ten of them can be
            # over before it can. So the return is bounded by the time ten parts may take, and every fault has to end in it.
            healed, served = time.monotonic(), []
            while len(served) < 10 or not all(served[-4:]):
                assert time.monotonic() < healed + 50, f"no parts served again after {fault} {seconds}: {served}"
                served.append(line.part(hold=5)["jpeg"] is not None)
                time.sleep(.1)
            print("rtsp back", rig["codec"], fault, seconds, len(served), round(time.monotonic() - healed, 1))
        loop.run(proxy.stop())
    result = audit(line, rig["publisher"], source)
    print("rtsp partition", rig["codec"], result, collector.counts)
    assert collector.counts["reconnects"] > reconnects
    assert result["latency_max"] > .6  # the short hold really delivered frames late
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
