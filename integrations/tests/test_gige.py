"""GenICam through Harvesters and the Aravis GenTL producer, against Aravis's fake GigE camera.

Aravis 0.9.3 was built from its release tarball into the development folder with
-Dgentl-producer=true (no system packages). Its fake GigE Vision camera listens on loopback.
Harvesters loads ProducerAravis-0.10.cti from that folder at run time; nothing of Aravis is
in this tree. The tests run when MODU_GENTL_PRODUCER names the .cti and MODU_FAKE_GV names
the arv-fake-gv-camera program (with LD_LIBRARY_PATH pointing at the built library).

Nothing repeats a packet the fake camera loses (it has no packet resend), so the tests keep
the transport free of loss instead: FakeCamera makes every frame a few packets long, and only
one test process on the machine runs a camera at a time (the GigE control port is fixed).
Tests wait for frames, not for a time in which frames should have come.

The fake camera has no trigger input line, so hardware triggering is covered by the
collector's scripted-source tests; everything else runs here against the real stack.
"""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time

import pytest

PRODUCER = os.environ.get("MODU_GENTL_PRODUCER")
FAKE = os.environ.get("MODU_FAKE_GV")
pytestmark = pytest.mark.skipif(not (PRODUCER and FAKE), reason="set MODU_GENTL_PRODUCER and MODU_FAKE_GV")
SERIAL = f"MODU{os.getpid()}"       # never another test process's camera
CONTROL = ("127.0.0.1", 3956)       # GigE Vision fixes the control port
SIDE = 64                           # pixels
FRAME_WAIT = 60                     # upper bound only; every wait ends with the frame it waits for


class FakeCamera:
    """The fake camera with a small picture, one per machine at a time.

    The receiver's socket buffer is limited by the system (net.core.rmem_max, 208 KiB on a stock
    Linux). At the camera's own 512 x 512 pixels one Mono8 frame just about fills it and a
    Mono16 frame is twice its size, so a receiver thread that a busy machine runs a little late
    loses packets and with them the frame. A 64 x 64 frame is 3 to 11 packets and always fits.
    """

    def __init__(self):
        self.process = self.claim = None

    def _claim_port(self):
        """Wait until no other test process has a camera: two would share port, picture and trigger."""
        if self.claim is None:
            claim = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            wait_until(lambda: _bound(claim, "\0modu-fake-gige-camera"), 600, "another test process keeps its fake camera")
            self.claim = claim

        def free():
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                return _bound(probe, CONTROL)
        wait_until(free, 600, "the GigE control port stays in use")

    def _small_picture(self, seconds):
        """Width and Height through GigE Vision register writes, before anyone controls the camera."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
            control.settimeout(.5)
            control.connect(CONTROL)
            for number, register in enumerate((0x100, 0x104), 1):
                write = struct.pack(">BBHHHII", 0x42, 1, 0x82, 8, number, register, SIDE)

                def acknowledged():
                    try:
                        control.send(write)
                        return control.recv(64)[:8] == struct.pack(">HHHH", 0, 0x83, 4, number)
                    except OSError:                  # not listening yet, or no answer yet
                        return False
                wait_until(acknowledged, seconds, "the fake camera takes no register write")

    def start(self, wait=True):
        self._claim_port()
        self.process = subprocess.Popen([FAKE, "-i", "127.0.0.1", "-s", SERIAL],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait:
            # A collector already looking for the camera may take control first; then the picture stays large.
            with contextlib.suppress(AssertionError):
                self._small_picture(2)
            return self
        self._small_picture(60)
        deadline = time.monotonic() + 60
        from sources import GenicamSource
        while time.monotonic() < deadline:
            try:
                if any(d["serial"] == SERIAL for d in GenicamSource(PRODUCER).discover()):
                    return self
            except Exception:
                pass
            time.sleep(.2)
        raise AssertionError("fake camera never appeared")

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(5)

    def close(self):
        self.stop()
        if self.claim is not None:
            self.claim.close()
            self.claim = None


def _bound(sock, address):
    try:
        sock.bind(address)
        return True
    except OSError:
        return False


def wait_until(condition, seconds, failure):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, failure
        time.sleep(.02)


@pytest.fixture
def camera():
    fake = FakeCamera()
    try:
        yield fake.start()
    finally:
        fake.close()


def source(**kw):
    from sources import GenicamSource
    return GenicamSource(PRODUCER, serial=SERIAL, **kw)


def frames_within(src, seconds):
    out = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        frame = src.next(.05)
        if frame is not None:
            out.append(frame)
    return out


def next_frame(src):
    end = time.monotonic() + FRAME_WAIT
    while time.monotonic() < end:
        frame = src.next(.05)
        if frame is not None:
            return frame
    raise AssertionError(f"no frame in {FRAME_WAIT} s")


def five_in_a_second(src):
    """Frames up to the first five in a row that the camera took within one second of its own clock."""
    got = []
    end = time.monotonic() + FRAME_WAIT
    while time.monotonic() < end:
        got.append(next_frame(src))
        if len(got) >= 5 and got[-1].device_seconds - got[-5].device_seconds <= 1.0:
            return got
    raise AssertionError(f"{len(got)} frames, never five within a second")


def test_discovery_names_the_fake_camera(camera):
    devices = source().discover()
    mine = [d for d in devices if d["serial"] == SERIAL]
    assert len(mine) == 1
    assert mine[0]["vendor"] == "Aravis" and "Fake" in mine[0]["model"]


@pytest.mark.parametrize("pixel_format", ["Mono8", "Mono16", "BayerRG8", "BayerGR8", "RGB8"])
def test_exposure_gain_and_pixel_format_are_applied(camera, pixel_format):
    from pixels import to_jpeg
    src = source(exposure_us=2000, gain_db=3, pixel_format=pixel_format, trigger="free")
    src.open()
    try:
        settings = src.settings()
        assert settings["PixelFormat"] == pixel_format
        assert settings["ExposureTimeAbs"] == pytest.approx(2000)
        assert settings["GainRaw"] == 3
        assert settings["TriggerMode"] == "Off"
        next_frame(src)
        frame = next_frame(src)
        assert frame.pixel_format == pixel_format
        assert (frame.width, frame.height) == (settings["Width"], settings["Height"])
        assert frame.device_seconds is not None
        jpeg = to_jpeg(frame.pixel_format, frame.data, frame.width, frame.height)
        assert jpeg[:2] == b"\xff\xd8"
    finally:
        src.close()


def test_software_trigger_gives_exactly_one_frame_per_trigger(camera):
    src = source(trigger="software", pixel_format="Mono8")
    src.open()
    try:
        assert src.settings()["TriggerSource"] == "Software"
        src.drain()
        assert frames_within(src, .6) == []          # nothing without a trigger
        stamps = []
        for _ in range(3):
            src.trigger()
            stamps.append(next_frame(src).device_seconds)
            extra = frames_within(src, .8)
            assert extra == [], len(extra)           # one frame per trigger, never a second
        assert stamps == sorted(stamps) and len(set(stamps)) == 3
    finally:
        src.close()


def test_free_run_stream_stop_and_restart(camera):
    src = source(trigger="free", pixel_format="Mono8")
    src.open()
    try:
        first = five_in_a_second(src)
    finally:
        src.close()                                 # stream stop
    src.open()                                      # start again on the same camera
    try:
        again = five_in_a_second(src)
        assert again[0].device_seconds > first[-1].device_seconds
    finally:
        src.close()


def arm(spool, part, token, deadline):
    now = time.monotonic()
    (spool / ".a.tmp").write_text(json.dumps({"part": part, "token": token, "armedAt": now, "deadlineAt": now + deadline}), encoding="utf-8")
    (spool / ".a.tmp").replace(spool / "armed.json")
    return now


def test_camera_restart_mid_part_never_attaches_an_old_frame(camera, tmp_path):
    """The camera dies with a part armed and comes back. A part armed while it is down gets nothing. The first
    photo after the camera was opened may answer a trigger of an earlier program: it is no part's photo and is
    kept apart. The part after it gets its own."""
    from collector import Collector, Spool
    spool = tmp_path / "spool"
    spool.mkdir()
    (spool / "armed.json").write_text(json.dumps({"part": 0, "token": None}), encoding="utf-8")
    collector = Collector(source(trigger="software", pixel_format="Mono8"), Spool(spool), trigger="software",
                          reconnect_seconds=.3, check_seconds=.3)
    stop = threading.Event()
    worker = threading.Thread(target=collector.run, args=(stop,), daemon=True)
    worker.start()
    try:
        deadline = time.monotonic() + 15
        while collector.camera != "up" and time.monotonic() < deadline:
            time.sleep(.05)
        assert collector.camera == "up"
        def photo_of(part, token, seconds):
            """How the part's photo ended: "jpg" (its own), "untimed" (kept apart) or None."""
            arm(spool, part, token, seconds)
            until = time.monotonic() + seconds - 1
            while time.monotonic() < until:
                for end in ("jpg", "untimed"):
                    if (spool / f"{token}.{end}").exists():
                        return end
                time.sleep(.02)

        def until_own(name):
            """Parts one after the other until one gets its own photo. The fake camera loses frames on a busy
            computer, and the part after a lost one is not certain of its photo either."""
            ends = []
            while "jpg" not in ends and len(ends) < 8:
                ends.append(photo_of(1, f"{name}-{len(ends)}", 5))
            assert ends[-1] == "jpg", (ends, collector.counts, collector.last_error)
            return ends

        ends = until_own("run-1")
        assert ends[0] != "jpg"                     # the first photo after the camera was opened
        apart = set((spool / "unattributed").glob("*.jpg"))
        assert len(apart) >= ends.count("untimed") >= 1

        camera.stop()                               # camera gone; part 2 armed meanwhile
        arm(spool, 2, "run-2-2", 1.0)
        time.sleep(1.4)
        assert not (spool / "run-2-2.jpg").exists()

        arm(spool, 3, "run-3-3", 12)                # armed while still down, camera returns mid-part
        time.sleep(.5)
        restarted = time.monotonic()
        camera.start(wait=False)
        deadline = time.monotonic() + 11
        while not (spool / "run-3-3.untimed").exists() and time.monotonic() < deadline:
            time.sleep(.05)
        assert (spool / "run-3-3.untimed").exists(), (collector.counts, collector.last_error)
        assert not (spool / "run-3-3.jpg").exists()
        own = spool / f"run-4-{len(until_own('run-4')) - 1}.jpg"
        since = time.time() - (time.monotonic() - restarted)
        later = set((spool / "unattributed").glob("*.jpg")) - apart
        assert later and all(path.stat().st_mtime > since for path in [*later, own])
        assert collector.counts["reconnects"] >= 1
        assert not list(spool.glob("*.ambiguous"))
    finally:
        stop.set()
        worker.join(5)


def test_whole_line_with_the_real_collector(camera, tmp_path):
    """Gateway process, MC 3E simulator, collector process with the fake camera, inference stub."""
    from linesim import GatewayProcess, InferenceStub, Ladder, decision_of, plc_end

    async def body():
        stub = InferenceStub().start()
        stub.default_want = "pass"
        end = await plc_end("melsec-3e").start()
        spool = tmp_path / "spool"
        spool.mkdir()
        host, port = end.gateway_endpoint()
        gateway = GatewayProcess(tmp_path / "gateway", {
            "mode": "melsec-3e", "host": host, "port": port, "inference_url": stub.url, "spool": str(spool),
            "poll": .01, "watchdog": .5, "deadline": 3.0}).start()
        config = tmp_path / "camera.toml"
        config.write_text(f'spool = "{spool}"\nstatus_file = "{tmp_path}/collector.json"\n[camera]\nkind = "genicam"\n'
                          f'producer = "{PRODUCER}"\nserial = "{SERIAL}"\ntrigger = "software"\npixel_format = "BayerRG8"\n'
                          'exposure_us = 1000\n', encoding="utf-8")
        collector = subprocess.Popen([sys.executable, str(Path(__file__).resolve().parents[1] / "collector" / "collector.py"),
                                      str(config)], stdout=open(tmp_path / "collector.log", "w", encoding="utf-8"), stderr=subprocess.STDOUT)
        ladder = Ladder(end, part_deadline=4.0)
        try:
            async with ladder:
                assert await ladder.idle(20)
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    try:
                        if json.loads((tmp_path / "collector.json").read_text(encoding="utf-8"))["camera"] == "up":
                            break
                    except (OSError, ValueError, KeyError):
                        pass
                    await asyncio.sleep(.1)
                outputs = [await ladder.cycle(n) for n in range(1, 21)]
        finally:
            collector.terminate()
            collector.wait(10)
            gateway.stop()
            await end.stop()
            stub.stop()
        return outputs, stub.records, gateway.lines(), (tmp_path / "collector.log").read_text(encoding="utf-8").splitlines()

    outputs, records, log, collector_log = asyncio.run(body())
    # No part passes. A photo that is not certain to be the part's is inspected apart: the first one after the camera
    # was opened, and one after a lost frame. The fake camera loses frames on a busy computer, so the collector's log
    # says which parts these are.
    assert [o["output"] for o in outputs] == ["recheck"] * 20, [o["output"] for o in outputs]
    assert all(r["is_jpeg"] and r["model"] == "합격" and r["capture"] == "unproven" for r in records)
    apart = [r for r in records if r["part"] is None]
    records = [r for r in records if r["part"] is not None]
    assert all(r["key"].startswith("apart-") for r in apart)
    assert len(records) >= 5 and len({r["key"] for r in records}) == len(records)
    without = {int(line.split("part=")[1].split()[0]) for line in collector_log
               if "closed without a frame" in line or "camera clock check not passed" in line}
    assert 1 in without
    assert sorted([int(r["part"]) for r in records] + list(without)) == list(range(1, 21))
    # The fake camera renders the same picture on every trigger, so the photo cannot tell frames
    # apart; the collector's log says which token each delivered frame was captured for.
    delivered = [line.split("token=")[1].split()[0] for line in collector_log if "frame delivered" in line]
    assert sorted(delivered) == sorted(r["key"] for r in records)
    by_decision = {r["decision"]: r for r in records}
    for entry in outputs:
        if entry["seq"] in without:
            assert entry["words"][4] != 0 and not any(entry["words"][5:13]), entry
            continue
        assert by_decision[decision_of(entry["words"])]["part"] == str(entry["seq"])
    assert not any("Traceback" in line for line in log)
