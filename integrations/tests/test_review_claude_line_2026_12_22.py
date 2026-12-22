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
from pathlib import Path
import re
import sqlite3
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

import collector
import gateway
import mqtt_output
from modu_line import Client
from sources import Frame
from test_collector import EPOCH, ScriptedSource, arm, disarm, run_for
from test_crosscheck_line_2026_12_20 import begin, finding, finish, require, result, running, server  # noqa: F401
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


def test_late_exposure_after_a_line_pause(tmp_path, server):  # noqa: F811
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
        async with running(config(tmp_path, None, deadline=.4), inspect) as link:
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


def test_camera_that_stays_one_photo_behind(tmp_path, server):  # noqa: F811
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


@finding("RL4: photo-path mode takes any photo that carries the number, however old")
@pytest.mark.parametrize("kind", ["late-file", "http-after-restart"])
def test_photo_path_mode_reuses_an_old_photo(tmp_path, server, kind):  # noqa: F811
    old, other = photo("OLD"), photo("OTHER")
    root = tmp_path / "photos"
    root.mkdir()
    published = {}

    class PhotoServer(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            data = published.get(self.path)
            self.send_response(200 if data else 404)
            self.send_header("Content-Length", str(len(data or b"")))
            self.end_headers()
            self.wfile.write(data or b"")

    with ThreadingHTTPServer(("localhost", 0), PhotoServer) as http:
        threading.Thread(target=http.serve_forever, args=(.02,), daemon=True).start()
        image = (str(root / "{trigger}.jpg") if kind == "late-file"
                 else f"http://localhost:{http.server_port}/{{trigger}}.jpg")
        cfg = gateway.Config("modbus-server", "localhost", 1502, server.url, image=image, deadline=.3, poll=.01)

        def started():
            frames = gateway.TemplateFrames(cfg.image, cfg.deadline)
            frames.startup()
            return gateway.Inspector(Client(server.url, "fixture"), frames)

        async def run():
            if kind == "late-file":
                async with running(cfg, started()) as link:
                    await cycle(link, 7)
                    assert link.words[2] == 3        # no photo within the deadline
                    (root / "8.jpg").write_bytes(other)
                    await cycle(link, 8)
                    assert link.words[2] == 1
                    (root / "7.jpg").write_bytes(old)   # appears only now, after its part was closed
                    await cycle(link, 7)             # another part with the same number, not photographed
                    return link.words[2]
            published["/7.jpg"] = old
            async with running(cfg, started()) as link:
                await cycle(link, 7)
                assert link.words[2] == 1
            async with running(cfg, started()) as link:   # the gateway and the PLC counter start again
                await cycle(link, 7)
                return link.words[2]

        try:
            code = asyncio.run(run())
        finally:
            http.shutdown()
    require(code != 1, [(r["part"], r["photo"] == sha256(old).hexdigest()) for r in server.records])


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


@finding("RL16: free run hands over a photo made before the part when settle is shorter than the stream's own delay")
def test_free_run_with_a_constant_delay_longer_than_settle(tmp_path):
    """A healthy stream that always arrives 0.4 s after the exposure, with the default settle time."""
    source = Camera()
    camera = collector.Collector(source, collector.Spool(tmp_path), trigger="free")
    camera.step()
    now = time.monotonic()

    def frame(arrived):
        source.add(arrived, device=arrived - .4 - EPOCH, label=f"{arrived - .4:.6f}")

    for i in range(50):
        frame(now - 5 + i / 10)
    consume(camera, source)
    assert camera.clock.trusted()
    armed_at = arm(tmp_path, 1, "run-1-1", deadline=2)
    while time.monotonic() < armed_at + 1 and not (tmp_path / "run-1-1.jpg").exists():
        frame(time.monotonic())
        camera.step(wait=0)
        time.sleep(.03)
    made = float((tmp_path / "run-1-1.jpg").read_bytes().decode().split("-", 1)[1])
    require(made >= armed_at, round(made - armed_at, 3))


# ------------------------------------------------------------------ what the MES holds afterwards


@pytest.mark.parametrize("failure", ["no-inspection-photo", "two-photos"])
def test_recheck_names_the_code_a_camera_already_read(tmp_path, server, failure):  # noqa: F811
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
        async with running(config(tmp_path, box.settings, part_code=mode, deadline=.8), inspect, box) as link:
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
            return self.seq, self.beat
        return await super().read()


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
        await until(lambda: len(rows(box)) == 1)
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
    assert messages[0]["verdict"] == "합격" and len({m["cycle"] for m in messages}) == 1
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
        link.seq = 0
        await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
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
    start = ladder[ladder.index("0: (*"):ladder.index("1: (*")]
    assert "Trig := Part;" in start and "Eject := 1;" in ladder
    require("Eject := 0;" in start, start)


class Timer:
    """An on-delay timer (TON) on the ladder's own clock."""

    def __init__(self, plc):
        self.plc, self.Q, self.since = plc, False, None

    def __call__(self, IN, PT=0.0):
        if not IN:
            self.Q, self.since = False, None
            return
        self.since = self.plc.now if self.since is None else self.since
        self.Q = self.plc.now - self.since >= PT


class ManualLadder:
    """Runs the sample program of the manual itself, statement by statement, not a copy of it."""

    STATUS = "Reply", "Busy", "Result", "GwBeat", "Err"

    def __init__(self):
        text = MANUAL.read_text(encoding="utf-8")
        source = next(b for b in re.findall(r"```text\n(.*?)```", text, re.S) if "CASE Step OF" in b)
        source = re.sub(r"\(\*.*?\*\)", "", source, flags=re.S)
        source = re.sub(r"T#(\d+)MS", lambda m: str(int(m[1]) / 1000), source)
        source = re.sub(r"T#(\d+)S", r"\1.0", source)
        self.code = compile("\n".join(self.translate(source)), "manual ladder", "exec")
        self.now = 0.0
        self.vars = dict.fromkeys((*self.STATUS, "Trig", "PlcBeat", "LastGwBeat", "Step", "Part", "Eject"), 0)
        self.vars.update(GwAlive=False, PhotoReady=False,
                         **{name: Timer(self) for name in ("BeatTimer", "GwWatch", "PartTimer")})

    @staticmethod
    def translate(source):
        def expression(text):
            text = re.sub(r"(?<![:<>=!])=(?!=)", "==", text.replace("<>", "!="))
            return re.sub(r"\b(AND|OR|NOT|TRUE|FALSE|MOD)\b", lambda m: dict(
                AND="and", OR="or", NOT="not", TRUE="True", FALSE="False", MOD="%")[m[1]], text).strip()

        indent, selector, tokens = 0, None, re.compile(
            r"\s*(?:(CASE)\s+(\w+)\s+OF|(END_CASE|END_IF)\s*;|(ELSIF|IF)\s+(.*?)\s+THEN\b|(ELSE)\b|(\d+)\s*:(?!=)"
            r"|(\w+)\s*:=\s*(.*?);|(\w+)\((.*?)\)\s*;)", re.S)
        at, first = 0, True
        while source[at:].strip():
            m = tokens.match(source, at)
            assert m, f"not understood: {source[at:at + 60]!r}"
            at = m.end()
            pad = "    " * indent
            if m[1]:
                selector, first = m[2], True
                yield f"{pad}_case = {m[2]}"
            elif m[3] == "END_CASE":
                indent -= 1
            elif m[3]:
                indent -= 1
            elif m[4]:
                yield (pad if m[4] == "IF" else pad[4:]) + ("if " if m[4] == "IF" else "elif ") + expression(m[5]) + ":"
                indent += m[4] == "IF"
            elif m[6]:
                yield pad[4:] + "else:"
            elif m[7]:
                yield (pad if first else pad[4:]) + f"{'if' if first else 'elif'} _case == {m[7]}:"
                indent += first
                first = False
            elif m[8]:
                yield f"{pad}{m[8]} = {expression(m[9])}"
            else:
                arguments = (a.partition(":=") for a in m[11].split(","))
                yield f"{pad}{m[10]}({', '.join(f'{k.strip()}={expression(v)}' for k, _, v in arguments)})"

    def scan(self, words, seconds=.01):
        self.now += seconds
        self.vars.update(zip(self.STATUS, words))
        exec(self.code, {}, self.vars)
        self.vars["PlcBeat"] %= 65536
        return self.vars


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
        plc, link, passes = ManualLadder(), Link(), []

        def inspect(part):
            time.sleep(.6 if part.seq == 4 else .02)
            return passed(part.seq)

        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, poll=.01), inspect))
        plc.vars["PhotoReady"] = True

        async def scan_until(ready):
            limit = time.monotonic() + 3
            while time.monotonic() < limit:
                state = plc.scan(link.words or [0] * 13)
                link.seq = state["Trig"]
                if state["Step"] == 2 and state["Eject"] == 1:
                    passes.append(state["Part"])
                if ready(state):
                    return
                await asyncio.sleep(.002)
            raise AssertionError(f"ladder did not get there: {plc.vars}")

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
            frozen = list(link.words)   # nothing writes any more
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
            assert link.words[5:] == gateway.decision_words(f"{1:032x}")
            if failure == "not-armed":
                link.seq = 2
                await until(lambda: link.words[:2] == [2, 0])
            else:
                await cycle(link, 2)
            assert link.words[2] == 3 and link.words[4] != 0
            return link.words[5:]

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


def test_request_carries_the_remaining_time_of_the_part(tmp_path):
    with answering([None, 0]) as (url, seen):
        frames = gateway.TemplateFrames(str(tmp_path / "{trigger}.jpg"), 2)
        part = gateway.Part(7, "run-1-7", time.monotonic() + 1)
        (tmp_path / "7.jpg").write_bytes(b"photo")
        time.sleep(.3)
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
