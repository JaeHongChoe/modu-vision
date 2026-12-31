"""Second reading of the line-PC result path after the L1 to L15 fixes (2026-12-22).

Each finding has a reproduction that fails only at its named safety condition. The evidence,
the severity and what a person on the line would see are in
docs/rebuild/review-claude-line-2026-12-22.md. Everything here is simulated: scripted camera
frames, an in-process PLC link and a local answer server.
"""
import asyncio
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

import collector
import gateway
from iec import Program, Timer
import mqtt_output
from modu_line import Client
from sources import Frame
from proven_gateway import proven  # noqa: F401 (stand-in for capture evidence)
from test_collector import EPOCH, ScriptedSource, arm, disarm, run_for
from test_crosscheck_line_2026_12_20 import begin, finish, require, result, running, server  # noqa: F401
from test_part_code import deliver, photo
from test_review_mqtt_code_2026_12_19 import Link, config, cycle, passed, rows, settings, until

MANUAL = Path(__file__).resolve().parents[2] / "docs" / "manual" / "line-connection.md"


class Camera(ScriptedSource):
    """Opening a camera again starts a new stream: whatever waited in the old one is gone."""

    def open(self):
        super().open()
        self.queue.clear()


def consume(camera, source):
    while source.queue:
        camera.step(wait=0)


# ------------------------------------------------------------------ which exposure is this part's


def test_late_exposure_after_a_line_pause(tmp_path, server, proven):  # noqa: F811
    """The line stood still for half an hour. The first photo afterwards is delayed past its part's
    deadline and arrives while the next part is held. The clock had been verified before the pause."""
    source = Camera()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="hardware")
    camera.step()
    source.warm(time.monotonic() - 1800)
    consume(camera, source)
    assert camera.clock.trusted()
    old = photo("OLD")

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), gateway.SpoolFrames(tmp_path))
        # Room for the store of the part's record, which comes before the photo is asked for.
        async with running(config(tmp_path, None, deadline=3), inspect) as link:
            await begin(link, 1)
            camera.step()
            exposure = time.monotonic()
            assert await result(link) == 3
            await begin(link, 2)
            source.queue.append(Frame(arrived=time.monotonic(), device_seconds=exposure - EPOCH,
                                      pixel_format="JPEG", jpeg=old))
            camera.step()
            return await result(link)

    code = asyncio.run(run())
    require(code != 1, [(r["part"], r["photo"] == sha256(old).hexdigest()) for r in server.records])


def test_stream_that_stays_behind_is_never_taken_as_current(tmp_path):
    """A free-running stream stalls for a second and stays that far behind, as a full receive buffer does.
    Six minutes later a part is armed: the photo it gets must have been taken after that."""
    source = Camera()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="free", settle=.2,
                                 reconnect_seconds=.02, lost_after=0)
    camera.step()
    now = time.monotonic()

    def frame(arrived):
        # The backlog lasts until the stream is opened again. Camera time never runs backwards.
        if now - 370 < arrived <= now - 369:
            return
        lag = 1.05 if source.opens == 1 and arrived > now - 370 else .05
        source.add(arrived, device=arrived - lag - EPOCH, label=f"{arrived - lag:.6f}")

    at = now - 380
    while at < now:
        frame(at)
        camera.step(wait=0)
        at += .25
    armed_at = arm(tmp_path, 1, "run-1-1", deadline=2)
    until_at = time.monotonic() + .6
    while time.monotonic() < until_at:
        frame(time.monotonic())
        camera.step(wait=0)
        time.sleep(.02)
    photos = list(tmp_path.glob("run-1-1.jpg"))
    made = float(photos[0].read_bytes().decode().split("-", 1)[1]) if photos else None
    require(made is None or made >= armed_at, made and made - armed_at)


def test_camera_that_stays_one_photo_behind(tmp_path, server, proven):  # noqa: F811
    """After a start the camera path hands over each photo only when the next one is taken. At a steady
    pace every photo is late by the same time, which is all the clock check asks for."""
    source = Camera()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="hardware", reconnect_seconds=.01)
    camera.step()
    photos = {n: photo(f"PART-{n}") for n in range(1, 9)}
    takt = .5
    codes = {}

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), gateway.SpoolFrames(tmp_path))
        # The pace is the case, and the clock check knows limits in seconds, so the parts cannot be given more time.
        # Their records, which the case does not look at, wait for no disk instead.
        inspect.receipts.path = None
        async with running(config(tmp_path, None, deadline=.3), inspect) as link:
            start = time.monotonic()
            held = None   # (part, exposure) waiting in the camera path, and the opening it belongs to
            for n in photos:
                await asyncio.sleep(max(0, start + n * takt - time.monotonic()))
                await begin(link, n)
                camera.step()
                exposure = start + n * takt + .12
                await asyncio.sleep(max(0, exposure + .004 - time.monotonic()))
                if held and held[2] == source.opens:
                    source.queue.append(Frame(arrived=exposure + .004, device_seconds=held[1] - EPOCH,
                                              pixel_format="JPEG", jpeg=photos[held[0]]))
                held = n, exposure, source.opens
                camera.step()
                codes[n] = await result(link)

    asyncio.run(run())
    taken = {r["part"]: next(n for n, data in photos.items() if sha256(data).hexdigest() == r["photo"])
             for r in server.records}
    assert codes[1] == 3
    require(1 not in codes.values(), (codes, taken))


def test_unrequested_photo_does_not_settle_an_unanswered_trigger(tmp_path):
    disarm(tmp_path)
    source = ScriptedSource()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="software")
    camera.step()
    source.add(time.monotonic(), label="left over from the previous session")
    run_for(camera, .01)
    assert camera.counts["no_part"] == 1
    arm(tmp_path, 1, "run-1-1", deadline=.05)
    run_for(camera, .06)
    arm(tmp_path, 2, "run-1-2", deadline=.5)
    run_for(camera, .01)
    assert len(source.triggers) == 2
    source.add(time.monotonic(), label="of-part-1")   # the answer to the first trigger, no camera time
    run_for(camera, .05)
    taken = tmp_path / "run-1-2.jpg"
    require(not taken.exists(), taken.exists() and taken.read_bytes())


def test_unanswered_software_trigger_makes_an_undated_photo_a_recheck(tmp_path):
    """The rule RL3 slips past. No earlier test covered it."""
    disarm(tmp_path)
    source = ScriptedSource()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="software")
    camera.step()
    arm(tmp_path, 1, "run-1-1", deadline=.05)
    run_for(camera, .06)
    arm(tmp_path, 2, "run-1-2", deadline=.5)
    run_for(camera, .01)
    source.add(time.monotonic(), label="of-part-1")
    run_for(camera, .05)
    assert not (tmp_path / "run-1-2.jpg").exists()


def test_photo_path_mode_reuses_an_old_photo(tmp_path, server):  # noqa: F811
    """RL4. Part 7 gets no photo in time; its photo is saved after the part closed and is still there when
    the number 7 comes again. That one is not the new part's: it is inspected apart, and a defect in it is found."""
    old, other = b"\xff\xd8 modu-test part=7 token=late want=reject \xff\xd9", photo("OTHER")
    assert server.FRAME.search(old)
    root = tmp_path / "photos"
    root.mkdir()
    cfg = gateway.Config("modbus-server", "localhost", 1502, server.url, image=str(root / "{trigger}.jpg"),
                         deadline=2, poll=.01)
    inspect = gateway.Inspector(Client(server.url, "fixture"), gateway.TemplateFrames(cfg.image, cfg.deadline))
    inspect.apart.LOOK = .02
    inspect.startup()
    health, box = gateway.Health(None, cfg.mode), mqtt_output.Outbox(settings(tmp_path))

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, cfg, inspect, health=health, publisher=box))
        try:
            await cycle(link, 7)
            assert link.words[2] == 3        # no photo within the deadline
            await begin(link, 8)
            (root / "8.jpg").write_bytes(other)
            assert await result(link) == 3   # a photo file shows nothing about when it was exposed
            assert health.data["lastReasons"] == ["capture_unproven"] and link.words[4] == 0
            (root / "7.jpg").write_bytes(old)
            await cycle(link, 7)             # another part with the same number, not photographed
            assert (link.words[2], link.words[4]) == (3, 3)
            link.seq = 0
            await until(lambda: health.data["unattributedRejects"] == 1)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            inspect.apart.stop.set()

    asyncio.run(run())
    finish(box)
    assert [(m["trigger"], m["verdict"], m["reasons"][0]) for _, m in rows(box)] == [
        (7, "재검", "no_photo"), (8, "재검", "capture_unproven"), (7, "재검", "no_photo"), (0, "불합격", "unattributed_photo")]
    assert rows(box)[-1][1]["partId"] is None and rows(box)[-1][1]["decisionId"] == server.records[-1]["decision"]
    # The part never took the old photo: the server got it under its own key and without a part number.
    assert [(r["part"], r["key"].startswith("apart-")) for r in server.records] == [("8", False), (None, True)]


def test_a_photo_address_no_longer_starts_a_gateway(tmp_path):
    """RL4, the HTTP half: the camera server went on serving a photo of the same number after a restart."""
    site = tmp_path / "site.toml"
    site.write_text('mode = "modbus-server"\nhost = "localhost"\nport = 1502\ninference_url = "https://localhost"\n'
                    'image = "http://localhost/{trigger}.jpg"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="카메라 수집기와 spool"):
        gateway.load(site)


@pytest.mark.parametrize("model", ["합격", "불합격", "재검"])
@pytest.mark.parametrize("times", ["now", "an hour ago", "in an hour"])
def test_a_photo_file_never_passes_a_part(tmp_path, times, model):
    """No time of a file and no way of saving it is evidence. A pass of a server that ignores the request's
    `capture` is lowered here and reported back; a reject stands."""
    sent, reports = [], []

    class Ignoring:
        def inspect_bytes(self, data, name, **kw):
            sent.append(kw["capture"])
            return replace(passed(1, "7"), verdict=model, stored=model)

        def not_delivered(self, *report):
            reports.append(report)
            return 200

    inspect = gateway.Inspector(Ignoring(), gateway.TemplateFrames(str(tmp_path / "{trigger}.jpg"), 2))
    part = gateway.Part(7, "run-1-7", time.monotonic() + 2)
    inspect.arm(part)
    final = tmp_path / "7.jpg"
    final.write_bytes(b"photo")
    at = time.time() + {"now": 0, "an hour ago": -3600, "in an hour": 3600}[times]
    os.utime(final, (at, at))
    decision = inspect(part)
    inspect.close(part)
    assert decision.verdict == ("불합격" if model == "불합격" else "재검")
    assert ("capture_unproven" in decision.reasons) == (model == "합격")   # a reject and a recheck keep their own reasons
    assert sent == ["unproven"] and (tmp_path / "inspected" / "run-1-7.jpg").exists() and not final.exists()
    limit = time.monotonic() + 2
    while model == "합격" and not reports and time.monotonic() < limit:
        time.sleep(.01)
    assert reports == ([("run-1-7", decision.decision_id, "capture_unproven")] if model == "합격" else [])


def test_unreadable_first_photo_still_counts_as_the_first(tmp_path):
    disarm(tmp_path)
    source = ScriptedSource()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="hardware")
    camera.step()
    source.warm(time.monotonic() - .1)
    run_for(camera, .02)
    at = arm(tmp_path, 7, "run-1-7")
    source.queue.append(Frame(arrived=at + .02, device_seconds=at + .016 - EPOCH, pixel_format="Mono8",
                              data=b"short", width=64, height=64))
    source.shot(at + .06, label="second")
    run_for(camera, .15)
    assert "ValueError" in (camera.last_error or "")
    require((tmp_path / "run-1-7.ambiguous").exists() or not (tmp_path / "run-1-7.jpg").exists(),
            sorted(p.name for p in tmp_path.iterdir()))


def test_free_run_with_a_constant_delay_longer_than_settle(tmp_path, server):  # noqa: F811
    """RL16. A healthy stream that always arrives 0.4 s after the exposure, with a settle time of 0.2 s. The
    collector still hands over a scene from before the part, because it cannot measure that delay. The rule is
    that the gateway never passes it, whatever the model says."""
    source = Camera()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="free", settle=.2)
    camera.step()
    now = time.monotonic()

    def frame(arrived):
        source.add(arrived, device=arrived - .4 - EPOCH, label=f"{arrived - .4:.6f}")

    for i in range(50):
        frame(now - 5 + i / 10)
    consume(camera, source)
    assert camera.clock.trusted()
    inspect = gateway.Inspector(Client(server.url, "fixture"), gateway.SpoolFrames(tmp_path))
    part = gateway.Part(1, "run-1-1", time.monotonic() + 2)
    inspect.arm(part)
    for i in range(30):
        frame(part.armed_at + i * .03)      # the stream goes on, however late the collector looks at it
    while part.remaining() > 1 and not (tmp_path / "run-1-1.jpg").exists():
        camera.step(wait=.002)
    made = float((tmp_path / "run-1-1.jpg").read_bytes().decode().split("-", 1)[1])
    assert made < part.armed_at      # the known limit: the frame is older than the part
    decision = inspect(part)
    assert (decision.verdict, decision.reasons) == ("재검", ["capture_unproven"])
    assert (server.records[0]["verdict"], server.records[0]["capture"]) == ("재검", "unproven")


@pytest.mark.parametrize("model", ["합격", "불합격", "재검"])
@pytest.mark.parametrize("trigger", ["hardware", "software", "free", None])
def test_no_camera_passes_a_part(tmp_path, trigger, model):
    """The gateway keeps the rule by itself: this server ignores what the request says about the capture."""
    class Ignoring:
        def inspect_bytes(self, data, name, capture=None, **kw):
            return replace(passed(1, "1"), verdict=model, reasons=["model"])

    frames = gateway.SpoolFrames(tmp_path)
    inspect = gateway.Inspector(Ignoring(), frames)
    part = gateway.Part(1, "run-1-1", time.monotonic() + 1)
    inspect.arm(part)
    if trigger is None:     # a collector of an earlier version, still running after an update
        (tmp_path / "run-1-1.jpg").write_bytes(b"photo")
    else:
        spool = collector.Spool(tmp_path, trigger=trigger)
        assert spool.deliver(spool.armed(), b"photo")
    decision = inspect(part)
    assert (decision.verdict, decision.reasons) == ("불합격" if model == "불합격" else "재검", ["capture_unproven", "model"] if model == "합격" else ["model"])
    inspect.close(part)
    assert not (tmp_path / "run-1-1.source").exists()


@pytest.mark.parametrize("mode", ["camera", "both"])
def test_a_free_running_code_camera_cannot_pass_a_part(tmp_path, server, mode):  # noqa: F811
    """The code decides which part the pass is recorded for, and that camera may still see the part before."""
    frames = gateway.SpoolFrames(tmp_path, part_code=mode, code_wait=.05)
    inspect = gateway.Inspector(Client(server.url, "fixture"), frames)
    part = gateway.Part(1, "run-1-1", time.monotonic() + 3)
    inspect.arm(part)
    for code_only, trigger in ((True, "free"), (False, "hardware")):
        spool = collector.Spool(tmp_path, mode, code_only=code_only, trigger=trigger)
        assert spool.deliver(spool.armed(), photo("A"))
    decision = inspect(part)
    assert (decision.verdict, decision.reasons, decision.part_id) == ("재검", ["capture_unproven"], "A")


# ------------------------------------------------------------------ what the MES holds afterwards


@pytest.mark.parametrize("failure", ["no-inspection-photo", "two-photos"])
def test_recheck_names_the_code_a_camera_already_read(tmp_path, server, proven, failure):  # noqa: F811
    mode = "camera" if failure == "no-inspection-photo" else "photo"
    box = mqtt_output.Outbox(settings(tmp_path))

    class Frames(gateway.SpoolFrames):
        def arm(self, part):
            super().arm(part)
            if failure == "two-photos" and part.seq == 2:
                spool = collector.Spool(tmp_path, mode)
                assert spool.deliver(spool.armed(), photo("X"))
                assert not spool.deliver(spool.armed(), photo("X"))

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), Frames(tmp_path, part_code=mode))
        async with running(config(tmp_path, box.settings, part_code=mode, deadline=3), inspect, box) as link:
            await begin(link, 1)
            if mode == "camera":
                deliver(tmp_path, mode, photo("X"), True)
            deliver(tmp_path, mode, photo("X"))
            assert await result(link) == 1
            link.seq = 0
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 2
            if mode == "camera":
                await until(lambda: link.words[:2] == [2, 1])
                deliver(tmp_path, mode, photo("X"), True)   # the inspection camera stays silent
            assert await result(link) == 3
            link.seq = 0
            await until(lambda: link.words[0] == 0)

    asyncio.run(run())
    messages = [m for _, m in rows(box)]
    assert [m["trigger"] for m in messages] == [1, 2] and messages[0]["partId"] == "X"
    latest = {m["partId"]: m["verdict"] for m in messages}
    require(latest["X"] != "합격", messages[1])


@pytest.mark.parametrize("ending", ["stopped", "killed", "unavailable"])
def test_loss_is_announced_after_a_restart(tmp_path, monkeypatch, ending):
    """Part X passed. Its later reject could not be stored, and the gateway then started again: the
    first message afterwards must tell the MES that something is missing."""
    monkeypatch.setenv("MODU_LINE_MQTT_PASSWORD", "fixture")
    monkeypatch.setattr(mqtt_output, "connection", lambda *a: (_ for _ in ()).throw(ConnectionError()))
    monkeypatch.setattr(mqtt_output, "BUSY_SECONDS", .05)
    opts = settings(tmp_path)
    reject = replace(passed(2, "X"), verdict="불합격")
    with mqtt_output.Outbox(opts) as box:
        box.submit(1, passed(1, "X"), None)

    lock = sqlite3.connect(opts["outbox"], isolation_level=None)

    def lose(publisher):
        publisher.submit(2, reject, None)
        limit = time.monotonic() + 10
        while not publisher.status()["lost"] and time.monotonic() < limit:
            time.sleep(.01)
        assert publisher.status()["lost"] == 1

    if ending == "unavailable":
        async def links(cfg, power, inspector, publisher, commissioning=None):
            assert isinstance(publisher, mqtt_output.Unavailable)
            lose(publisher)
            await asyncio.sleep(.1)

        monkeypatch.setenv("MODU_LINE_KEY", "fixture")
        monkeypatch.setattr(gateway, "_run_links", links)
        lock.execute("BEGIN EXCLUSIVE")
        asyncio.run(gateway.main(config(tmp_path, opts)))
        lock.execute("COMMIT")
    else:
        box = mqtt_output.Outbox(opts)
        box.__enter__()
        lock.execute("BEGIN EXCLUSIVE")
        lose(box)
        lock.execute("COMMIT")
        if ending == "stopped":
            box.__exit__()
        else:
            box.stop.set()
    lock.close()

    with mqtt_output.Outbox(opts) as box:
        box.submit(3, passed(3, "Y"), None)
        box.submit(4, passed(4, "Z"), None)
    stored = [m for _, m in rows(box)]
    assert [m["trigger"] for m in stored] == [1, 3, 4]
    require([m["missed"] for m in stored] == [0, 1, 0], [(m["trigger"], m["missed"]) for m in stored])


class Held(Link):
    """A PLC whose heartbeat or connection can stop while it still holds the trigger."""

    frozen = broken = False

    async def read(self):
        if self.broken:
            raise ConnectionError("cable pulled")
        if self.frozen:
            return self.last
        self.last = await super().read()
        return self.last


@pytest.mark.parametrize("failure", ["heartbeat", "link", "gateway-stop"])
def test_pass_the_plc_never_took_is_withdrawn(tmp_path, failure):
    """In the server modes writing a result only fills the gateway's own words. The PLC stops before it
    reads them, and sends the part to recheck by its own timer."""
    box = mqtt_output.Outbox(settings(tmp_path))
    link = Held()

    async def run():
        cfg = config(tmp_path, box.settings, watchdog=.2)
        task = asyncio.create_task(gateway.serve(link, cfg, lambda part: passed(part.seq, str(part.seq)),
                                                 publisher=box))
        await begin(link, 1)
        assert await result(link) == 1
        assert not rows(box)      # not a pass for the MES before the PLC took it
        if failure == "heartbeat":
            link.frozen = True
            await until(lambda: link.words[:1] == [0])
            await asyncio.sleep(.1)
        elif failure == "link":
            link.broken = True
        if failure != "link":
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    finish(box)
    messages = [m for _, m in rows(box)]
    assert messages and len({m["cycle"] for m in messages}) == 1
    require(messages[-1]["verdict"] != "합격", messages)


def test_pass_the_plc_released_stays_a_pass(tmp_path):
    """The counterpart of RL7: a lowered trigger ends the part, whatever happens to the PLC later."""
    box = mqtt_output.Outbox(settings(tmp_path))
    link = Held()

    async def run():
        cfg = config(tmp_path, box.settings, watchdog=.2)
        task = asyncio.create_task(gateway.serve(link, cfg, lambda part: passed(part.seq, str(part.seq)),
                                                 publisher=box))
        await cycle(link, 1)
        link.take()
        await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
        link.seq = 0
        link.frozen = True
        await until(lambda: link.words[4] == 1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    finish(box)
    assert [m["verdict"] for _, m in rows(box)] == ["합격"]


# ------------------------------------------------------------------ what the PLC reads


def test_sample_ladder_starts_every_part_as_a_recheck():
    text = MANUAL.read_text(encoding="utf-8")
    ladder = next(block for block in re.findall(r"```text\n(.*?)```", text, re.S) if "CASE Step OF" in block)
    before = ladder[:ladder.index("CASE Step OF")]
    assert "Trig := Part;" in ladder and "Eject := Decided;" in ladder and "Decided := 1;" in ladder
    require("Eject := 0;" in before, before)   # every scan, whatever the step


class ManualLadder(Program):
    """Runs the sample program of the manual itself, statement by statement, not a copy of it."""

    STATUS = "Reply", "Busy", "Result", "GwBeat", "Err"
    ECHO = "ReplySession", "ReplyOccurrence", "ReplyPhase", "ReplyBegin", "ReplyEnd"   # status words 13 to 17
    COMMAND = "CmdPart", "PlcBeat", "CmdSession", "CmdOccurrence", "CmdPhase", "CmdBegin", "CmdEnd", "CmdReceived", "CmdProgram"

    def __init__(self):
        text = MANUAL.read_text(encoding="utf-8")
        super().__init__(next(b for b in re.findall(r"```text\n(.*?)```", text, re.S) if "CASE Step OF" in b))
        self.vars.update(dict.fromkeys((*self.STATUS, *self.ECHO, *self.COMMAND, "Trig", "LastGwBeat", "Step", "Part",
                                        "Eject", "Occurrence", "Phase", "Decided"), 0))
        # Retained over a PLC start, which counts it up. In step with the `Link` started just before.
        self.vars.update(Session=Link.session - 1, FirstScan=True)
        self.vars.update(GwAlive=False, PhotoReady=False, TestSwitch=False, InfeedCut=False,
                         **{name: Timer(self) for name in ("BeatTimer", "GwWatch", "PartTimer")})
        self.scan([0, 0, 3, 0, 1])   # the PLC has just started and knows of no gateway yet

    def scan(self, words, seconds=.01):
        """One scan. A frame of five words stands for a whole one that answers the current occurrence."""
        self.vars.update(zip(self.STATUS, words))
        phase = 1 if words[1] else 2 if words[0] else 0
        self.vars.update(zip(self.ECHO, words[13:] if len(words) > 5 else (
            self.vars["Session"], self.vars["Occurrence"], phase, 1, 1)))
        self.run(self.now + seconds)
        self.vars["FirstScan"] = False
        self.vars["PlcBeat"] %= 65536
        return self.vars

    @property
    def command(self):
        """The words this program shows the gateway."""
        return tuple(self.vars[name] for name in self.COMMAND)


class LadderLink(Link):
    """The link with the manual's program behind it: every read of the gateway is one scan, with the time that really
    passed. The program's heartbeat therefore stands as long as its own timer says, however slowly the machine runs.

    A scan counts for at most one period of the heartbeat: a machine that stood still lets the program go on where it was,
    and does not let it see a gateway that had no turn either as one that died. The program runs only while the case waits
    in ``scan_until``; the words of that scan are kept in ``at``."""

    def __init__(self, slow=0):
        super().__init__()
        self.plc, self.slow, self.last = ManualLadder(), slow, time.monotonic()
        self.look, self.ready, self.at = lambda state: None, None, None
        self.wanted, self.reached = asyncio.Event(), asyncio.Event()

    async def read(self):
        await self.wanted.wait()
        time.sleep(self.slow)   # the whole machine stands, the gateway with it
        now = time.monotonic()
        state = self.plc.scan(self.words or gateway.INITIAL, min(now - self.last, .25))
        self.last, self.command = now, self.plc.command
        self.look(state)
        if self.ready(state):
            self.at = list(self.words)
            self.wanted.clear()
            self.reached.set()
        return await super().read()

    async def scan_until(self, ready, seconds=40):
        self.ready = ready
        self.reached.clear()
        self.wanted.set()
        try:
            async with asyncio.timeout(seconds):
                await self.reached.wait()
        except TimeoutError:
            raise AssertionError(f"ladder did not get there: {self.plc.vars}") from None


def test_manual_ladder_interpreter_follows_every_result(tmp_path):
    """The interpreter itself: pass, reject and recheck answers reach the output as the manual says."""
    plc, seen = ManualLadder(), {}
    plc.vars["PhotoReady"] = True
    beat = 0
    for part, answer in ((1, 1), (2, 2), (3, 3)):
        for frame in ([0, 0, 3, 0, 0], [part, 1, 3, 0, 0], [part, 0, answer, 0, 0]):
            for _ in range(5):
                beat += 1
                state = plc.scan(frame[:3] + [beat] + frame[4:])
                if state["Step"] == 2:
                    seen[state["Part"]] = state["Eject"]
    assert seen == {1: 1, 2: 2, 3: 0}


@pytest.mark.parametrize("died", [
    "idle", "idle-next-part-later", "after-pass", "busy", "after-pass-and-plc-restart"])
def test_manual_ladder_after_the_gateway_died(tmp_path, died):
    """The gateway PC loses power and its last words stay in the PLC. Parts keep coming: none of them
    may meet a pass on the output. The gateway loop is the real one, the ladder is the manual's text."""

    async def run():
        link, passes = LadderLink(), []
        plc, scan_until = link.plc, link.scan_until

        def inspect(part):
            time.sleep(.6 if part.seq == 4 else .02)
            return passed(part.seq)

        def look(state):
            if state["Step"] == 2 and state["Eject"] == 1:
                passes.append(state["Part"])

        link.look = look
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, poll=.01), inspect))
        plc.vars["PhotoReady"] = True
        try:
            # The ladder may raise its first part before the gateway is ready: that one is a recheck.
            if died == "busy":
                await scan_until(lambda s: link.words[:2] == [4, 1] and s["Trig"] == 4)
                assert 3 in passes
            else:
                await scan_until(lambda s: link.words[1:3] == [0, 1] and link.words[0] == s["Part"])
                if died.startswith("idle"):
                    plc.vars["PhotoReady"] = False   # no part is waiting yet
                    await scan_until(lambda s: link.words[:2] == [0, 0] and s["Step"] == 0 and passes)
                    plc.vars["PhotoReady"] = died == "idle"
            frozen = link.at   # nothing writes any more
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if died.endswith("restart"):
            plc = ManualLadder()
            plc.vars["PhotoReady"] = True
        waited = []
        for i in range(3000):   # thirty seconds, frozen words
            if i == 1000:
                plc.vars["PhotoReady"] = True
            waited.append(dict(plc.scan(frozen)))
        return frozen, waited

    frozen, waited = asyncio.run(run())
    # The result of the part that was answered may still be handed over in the first scans.
    late = [i for i, state in enumerate(waited) if state["Eject"] == 1 and i > 5]
    require(not late, (frozen[:5], len(late), {k: waited[-1][k] for k in ("Step", "Part", "Eject", "GwAlive")}))


def test_change_of_mqtt_recipient_keeps_notifying(tmp_path, monkeypatch):
    """The broker address changes and the queue file setting stays. The old queue still holds a reject."""
    monkeypatch.setenv("MODU_LINE_MQTT_PASSWORD", "fixture")
    monkeypatch.setenv("MODU_LINE_KEY", "fixture")
    published = []

    @contextmanager
    def broker(opts, password):
        class Peer:
            def loop(self, timeout):
                time.sleep(.005)
                return 0

            def publish(self, topic, body, qos, retain):
                published.append((opts["host"], json.loads(body)))
                return SimpleNamespace(is_published=lambda: True)

        if opts["host"] == "localhost":
            raise ConnectionError("the old broker is gone")
        yield Peer()

    monkeypatch.setattr(mqtt_output, "connection", broker)
    old = dict(settings(tmp_path), host="localhost")
    with mqtt_output.Outbox(old) as box:
        box.submit(1, replace(passed(1, "X"), verdict="불합격"), None)
    states = []

    async def links(cfg, power, inspector, publisher, commissioning=None):
        for n in (2, 3):
            publisher.submit(n, passed(n, str(n)), publisher.epoch)
        limit = time.monotonic() + 1.5
        while len(published) < 2 and time.monotonic() < limit:
            await asyncio.sleep(.01)
        states.append(publisher.status())

    monkeypatch.setattr(gateway, "_run_links", links)
    asyncio.run(gateway.main(config(tmp_path, dict(old, host="127.0.0.1"))))
    require([m["trigger"] for _, m in published] == [2, 3], (published, states))
    # Nothing meant for the old recipient went to the new one, and both sides can see what is left over.
    assert {host for host, _ in published} == {"127.0.0.1"}
    assert [m["missed"] for _, m in published] == [1, 0] and states[0]["otherRecipients"] == 1
    with mqtt_output.Outbox(old) as box:
        assert [m["trigger"] for _, m in rows(box)] == [1]


@pytest.mark.parametrize("failure", ["deadline", "not-armed", "inspection-error"])
def test_recheck_frame_has_no_foreign_decision_id(tmp_path, failure):
    def inspect(part):
        if part.seq == 1:
            return passed(1)
        if failure == "deadline":
            time.sleep(.5)
        raise ValueError("no photo")

    async def run():
        async with running(config(tmp_path, None, deadline=.2), inspect) as link:
            await cycle(link, 1)
            assert link.words[5:13] == gateway.decision_words(f"{1:032x}")
            if failure == "not-armed":
                link.seq = 2
                await until(lambda: link.words[:2] == [2, 0])
            else:
                await cycle(link, 2)
            assert link.words[2] == 3 and link.words[4] != 0
            return link.words[5:13]

    words = asyncio.run(run())
    require(words == [0] * 8, words)


# ------------------------------------------------------------------ deadlines and the numbers the PLC sees


def test_pass_written_past_the_deadline_is_a_late_recheck(tmp_path):
    """The verdict is ready in time, the PLC network is slow, and the write ends after the deadline."""
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "melsec-3e")
    ended = []

    class Slow(Link):
        async def write(self, words):
            if words[2] == 1:
                await asyncio.sleep(.4)
                ended.append(time.monotonic())
            await super().write(words)

    link = Slow()

    def inspect(part):
        time.sleep(.2)
        return passed(part.seq)

    async def run():
        cfg = config(tmp_path, box.settings, deadline=.4, watchdog=1)
        task = asyncio.create_task(gateway.serve(link, cfg, inspect, health=health, publisher=box))
        await begin(link, 1)
        armed = time.monotonic()
        await asyncio.wait([task], timeout=.8)
        delivered = [t - armed for t in ended]
        link.seq = 0
        await asyncio.sleep(.1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return delivered

    delivered = asyncio.run(run())
    finish(box)
    messages = [m for _, m in rows(box)]
    require(not delivered and messages[-1]["verdict"] != "합격" and health.data["passes"] == 0,
            (delivered, [m["verdict"] for m in messages], health.data["passes"]))
    assert messages[-1]["reasons"] == ["deadline"] and len(messages) == 1
    assert (health.data["late"], health.data["rechecks"], health.data["lastResult"]) == (1, 1, 3)


@contextmanager
def answering(delays, verdict="합격"):
    """An inspection server that waits before each answer; records what each request carried."""
    seen = []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            data = body.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
            seen.append((time.monotonic(), parse_qs(urlsplit(self.path).query).get("remainingMs", [None])[0], self.headers["Idempotency-Key"]))
            wait = delays[min(len(seen), len(delays)) - 1]
            if wait is None:   # the reply is lost at once
                self.close_connection = True
                return
            time.sleep(wait)
            answer = json.dumps(dict(verdict=verdict, decisionId="ab" * 16, reasons=[], regions=[],
                                     photoHash=sha256(data).hexdigest())).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)
            except OSError:
                pass

    with ThreadingHTTPServer(("localhost", 0), Endpoint) as http:
        threading.Thread(target=http.serve_forever, args=(.02,), daemon=True).start()
        try:
            yield f"http://localhost:{http.server_port}/infer", seen
        finally:
            http.shutdown()


def test_retry_keeps_the_first_deadline():
    with answering([5, 0]) as (url, seen):
        start = time.monotonic()
        decision = Client(url, "fixture", timeout=.5).inspect_bytes(b"photo", request_id="one")
        took = time.monotonic() - start
    require(took < .7 and decision.verdict != "합격", (round(took, 2), decision.verdict, len(seen)))


def _behind_a_silent_address(monkeypatch):
    """The name of the server has two addresses from now on, and the first one does not answer: ``localhost`` on Windows,
    where a refused connection takes two seconds."""
    class Socket(socket.socket):
        def connect(self, address):
            if address[0] == "192.0.2.1":
                time.sleep(self.gettimeout())
                raise TimeoutError
            super().connect(address)

    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *args, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, port)) for address in ("192.0.2.1", "127.0.0.1")])
    monkeypatch.setattr(socket, "socket", Socket)


@pytest.mark.parametrize("wait,verdict", [(0, "불합격"), (5, "재검")])
def test_an_address_that_does_not_answer_takes_no_more_than_the_time_of_the_call(monkeypatch, wait, verdict):
    """The second address is still asked in time, and the server hears how much is left."""
    with answering([wait], "불합격") as (url, seen):
        _behind_a_silent_address(monkeypatch)
        start = time.monotonic()
        decision = Client(url, "fixture", timeout=1, retries=0).inspect_bytes(b"photo", request_id="one")
        took = time.monotonic() - start
    require(took < 1.3 and decision.verdict == verdict, (round(took, 2), decision.verdict, decision.reasons))
    require(len(seen) == 1 and int(seen[0][1]) <= 500, seen)


def test_an_answer_that_trickles_in_behind_a_silent_address_is_cut_at_the_end_of_the_call(monkeypatch):
    """Every byte starts a socket's own time limit again, so only the end of the whole call can end this one. The call took
    nine times its limit while the connection was not part of it."""
    class Trickle(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", "40")
            self.end_headers()
            try:
                for _ in range(40):
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(.1)
            except OSError:
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Trickle) as http:
        threading.Thread(target=http.serve_forever, args=(.02,), daemon=True).start()
        try:
            _behind_a_silent_address(monkeypatch)
            start = time.monotonic()
            decision = Client(f"http://localhost:{http.server_port}/infer", "fixture", timeout=.45).inspect_bytes(b"photo")
            took = time.monotonic() - start
        finally:
            http.shutdown()
    require(took < .7 and decision.verdict == "재검", (round(took, 2), decision.verdict, decision.reasons))


def test_request_carries_the_remaining_time_of_the_part(tmp_path):
    with answering([None, 0]) as (url, seen):
        frames = gateway.TemplateFrames(str(tmp_path / "{trigger}.jpg"), 2)
        part = gateway.Part(7, "run-1-7", time.monotonic() + 1)
        frames.arm(part)
        time.sleep(.3)
        (tmp_path / "7.jpg").write_bytes(b"photo")
        gateway.Inspector(Client(url, "fixture", timeout=5), frames)(part)
    require(all(ms is not None for _, ms, _ in seen), seen)
    left = [int(ms) for _, ms, _ in seen]
    assert len(seen) == 2 and seen[0][2] == seen[1][2] == "run-1-7"
    assert 0 < left[1] < left[0] <= 700


@pytest.mark.parametrize("failure", ["deadline", "not-armed"])
def test_status_file_never_pairs_a_part_with_another_decision(tmp_path, failure):
    health = gateway.Health(None, "melsec-3e")

    def inspect(part):
        if part.seq == 2:
            time.sleep(.5)
        return passed(part.seq)

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, deadline=.2), inspect, health=health))
        await cycle(link, 1)
        assert health.data["lastPart"] == 1 and health.data["lastDecisionId"] == f"{1:032x}"
        if failure == "not-armed":
            link.seq = 2
            await until(lambda: link.words[:2] == [2, 0])
        else:
            await cycle(link, 2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    assert health.data["lastPart"] == 2
    require(health.data["lastDecisionId"] is None, health.data["lastDecisionId"])


def test_manual_ladder_enforces_its_own_deadline():
    """A pass is taken once, and only before the part's own timer ends in the PLC: never in the scan in
    which it ends, and never later."""
    for late, expected in ((-5, 1), (0, 0), (1, 0), (50, 0)):
        plc = ManualLadder()
        plc.vars["PhotoReady"] = True
        taken = []
        for beat in range(1000):
            state = plc.vars
            started = state["PartTimer"].since if state["Step"] == 1 else None
            due = started is not None and (plc.now - started) * 64 + 1 >= 512 + late
            frame = [1, 0 if due else 1, 1 if due else 3, beat, 0] if state["Step"] == 1 else [0, 0, 3, beat, 0]
            before = state["Step"]
            state = plc.scan(frame, 1 / 64)   # exact in binary: eight seconds are 512 scans
            if before == 1 and state["Step"] == 2:
                plc.vars["PhotoReady"] = False
                taken.append(state["Eject"])
            elif state["Step"] != 0:
                assert state["Eject"] == 0
        assert taken == [expected] and plc.vars["Eject"] == 0, late
