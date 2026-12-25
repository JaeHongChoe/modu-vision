"""GenICam through Harvesters and the Aravis GenTL producer, against Aravis's fake GigE camera.

Aravis 0.9.3 was built from its release tarball into the development folder with
-Dgentl-producer=true (no system packages). Its fake GigE Vision camera listens on loopback.
Harvesters loads ProducerAravis-0.10.cti from that folder at run time; nothing of Aravis is
in this tree. The tests run when MODU_GENTL_PRODUCER names the .cti and MODU_FAKE_GV names
the arv-fake-gv-camera program (with LD_LIBRARY_PATH pointing at the built library).

The fake camera has no trigger input line, so hardware triggering is covered by the
collector's scripted-source tests; everything else runs here against the real stack.
"""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

PRODUCER = os.environ.get("MODU_GENTL_PRODUCER")
FAKE = os.environ.get("MODU_FAKE_GV")
pytestmark = pytest.mark.skipif(not (PRODUCER and FAKE), reason="set MODU_GENTL_PRODUCER and MODU_FAKE_GV")
SERIAL = "MODUFAKE1"


class FakeCamera:
    def __init__(self):
        self.process = None

    def start(self, wait=True):
        self.process = subprocess.Popen([FAKE, "-i", "127.0.0.1", "-s", SERIAL],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait:
            return self
        deadline = time.monotonic() + 15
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


@pytest.fixture
def camera():
    fake = FakeCamera().start()
    yield fake
    fake.stop()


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
        got = frames_within(src, 3)[:2]
        assert got, "no frame in free run"
        frame = got[-1]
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
            got = frames_within(src, .8)
            assert len(got) == 1, len(got)
            stamps.append(got[0].device_seconds)
        assert stamps == sorted(stamps) and len(set(stamps)) == 3
    finally:
        src.close()


def test_free_run_stream_stop_and_restart(camera):
    src = source(trigger="free", pixel_format="Mono8")
    src.open()
    first = frames_within(src, 1.0)
    src.close()                                     # stream stop
    assert len(first) >= 5
    src.open()                                      # start again on the same camera
    try:
        again = frames_within(src, 1.0)
        assert len(again) >= 5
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
