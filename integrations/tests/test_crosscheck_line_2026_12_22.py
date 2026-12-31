"""Line PC cross-check. A setup failure must never count as a reproduced finding."""
import asyncio
from dataclasses import replace
import errno
import json
import os
from pathlib import Path
import shutil
import struct
import threading
import time
from types import SimpleNamespace

import pytest

import collector
import doctor
import enip_io
import gateway
import mqtt_output
import protocols
from linesim import read_status
from modu_line import Client
from test_collector import EPOCH, ScriptedSource, arm, disarm
from test_crosscheck_line_2026_12_20 import (begin, finish, lower, require,
                                            result, running, server)  # noqa: F401
from test_part_code import photo
from test_review_claude_line_2026_12_22 import ManualLadder
from test_review_mqtt_code_2026_12_19 import Link, config, cycle, passed, rows, settings, until


def camera_at(folder, count=5, delay=.15, mode="hardware"):
    source = ScriptedSource()
    camera = collector.Collector(source, collector.Spool(folder), trigger=mode, retrigger=0)
    camera.step(0)
    for n in range(count):
        source.shot(time.monotonic() - 2 + n * .1, lag=delay)
        camera.step(0)
    assert camera.clock.trusted() == (count >= 5)
    return camera, source


@pytest.fixture(params=[True, False], ids=["server-passes", "server-rechecks"])
def either(request, server):
    """A server that knows nothing of `capture` stores and answers a pass for an unproven photo. A later one lowers it
    to a recheck. The line may not depend on either."""
    server.old = request.param
    return server


# X1: a trusted constant camera delay is added to the exposure time
@pytest.mark.parametrize("count", [4, 5], ids=["fifth-is-overdue", "verified"])
def test_hardware_photo_of_closed_part(tmp_path, count):
    camera, source = camera_at(tmp_path, count)
    arm(tmp_path, 1, "a", deadline=.08)
    camera.step(0)
    # Last exposure of A, 60 ms before B, delivered 90 ms into B.
    time.sleep(.09)
    at = arm(tmp_path, 2, "b")
    camera.step(0)
    assert camera.owed
    source.shot(at + .09, lag=.15, label="A")
    time.sleep(.1)
    camera.step(0)
    assert not source.queue
    require(not (tmp_path / "b.jpg").exists(), (count, camera.clock.trusted(), camera.counts))


# X2: a new collector forgets the outstanding software trigger
def test_software_restart_during_exposure(tmp_path):
    camera, source = camera_at(tmp_path, 0, mode="software")
    arm(tmp_path, 1, "a")
    camera.step(0)
    assert len(source.triggers) == 1
    disarm(tmp_path)
    source.close()
    # The old camera response reaches the new receiver only after its initial drain.
    replacement = collector.Collector(source, collector.Spool(tmp_path), trigger="software")
    arm(tmp_path, 2, "b")
    replacement.step(0)
    assert len(source.triggers) == 2
    source.add(time.monotonic(), label="A")
    replacement.step(0)
    require(not (tmp_path / "b.jpg").exists(), replacement.counts)


# X2: even a proven pre-trigger frame pays the outstanding software debt
def test_software_old_frame_while_waiting(tmp_path):
    camera, source = camera_at(tmp_path, mode="software")
    arm(tmp_path, 1, "a")
    camera.step(0)
    now = time.monotonic()
    source.add(now, device=now - 1 - EPOCH, label="previous")
    camera.step(0)
    assert camera.counts["too_early"] == 1 and not (tmp_path / "a.jpg").exists()
    arm(tmp_path, 2, "b")
    camera.step(0)
    source.add(time.monotonic(), label="A")
    camera.step(0)
    require(not (tmp_path / "b.jpg").exists(), (camera.fired, camera.first, camera.counts))


def test_clock_reset_and_stale_collector_after_gateway_restart(tmp_path):
    camera, source = camera_at(tmp_path)
    frames = gateway.SpoolFrames(tmp_path)
    frames.arm(gateway.Part(1, "run1", time.monotonic() + 2))
    old = camera.spool.armed()
    frames.startup()
    frames.arm(gateway.Part(1, "run2", time.monotonic() + 2))
    assert not camera.spool.deliver(old, b"old")
    source.add(time.monotonic(), device=.001, label="after-reboot")
    camera.step(0)
    assert not camera.clock.trusted()
    assert (tmp_path / "run2.untimed").exists() and not list(tmp_path.glob("*.jpg"))


# X3: the gateway confirms the first frame while the second marker cannot be installed
@pytest.mark.parametrize("failure", [errno.ENOSPC, errno.EROFS, None], ids=["full", "read-only", "writing"])
def test_duplicate_before_marker_lock(tmp_path, monkeypatch, failure):
    camera, source = camera_at(tmp_path, delay=.004)
    frames = gateway.SpoolFrames(tmp_path)
    part = gateway.Part(1, "same", time.monotonic() + 3)
    frames.arm(part)
    time.sleep(.01)
    source.shot(time.monotonic(), label="first")
    camera.step(0)
    assert frames.take(part)[0] == b"frame-first"
    confirmed = []
    original = Path.write_text

    def write(path, *args, **kwargs):
        if path.name == ".same.ambiguous.tmp":
            if failure:
                raise OSError(failure, "marker unavailable")
            # Interleave the other process at the actual boundary before the lock.
            confirmed.append(frames.confirm(part))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", write)
    source.shot(time.monotonic(), label="second")
    if failure:
        with pytest.raises(OSError) as error:
            camera.step(0)
        assert error.value.errno == failure
        confirmed.append(frames.confirm(part))  # disk recovered before the gateway withdrew
    else:
        camera.step(0)
    assert len(confirmed) == 1
    require(not confirmed[0], (failure, camera.counts))


# X4: file modification after registration is not evidence of exposure after registration
@pytest.mark.parametrize("event", ["late-copy", "fast-camera-clock", "late-original"])
def test_reused_number_file_after_registration(tmp_path, either, event):
    """What the PLC gets. A file that was there at registration is put aside, so that part ends without a photo."""
    folder = tmp_path / "사진 폴더"
    folder.mkdir()
    original = tmp_path / "old.jpg"
    original.write_bytes(photo("old"))
    frames = gateway.TemplateFrames(str(folder / "{trigger}.jpg"), 2)
    frames.startup()
    path = frames.path(1)
    if event == "fast-camera-clock":
        shutil.copy2(original, path)
        future = time.time() + 2
        os.utime(path, (future, future))
    before = time.time_ns()

    async def run():
        inspect = gateway.Inspector(Client(either.url, "fixture"), frames)
        async with running(config(tmp_path, None, deadline=2, watchdog=2), inspect) as link:
            await begin(link, 1)
            await asyncio.sleep(.03)
            # As the manual asks of the camera software: written under another name, then given its own at once. The gateway
            # looks every 5 ms and takes what has the name; a file opened there and filled later it takes empty.
            beside = tmp_path / "being written.jpg"
            if event == "late-copy":
                shutil.copyfile(original, beside)
            if event == "late-original":
                beside.write_bytes(original.read_bytes())
            if event != "fast-camera-clock":
                os.replace(beside, path)
            return await result(link)

    code = asyncio.run(run())
    require(code != 1, (event, code))
    assert code == 3 and len(either.records) == (event != "fast-camera-clock")
    # Looked at here and not in the cycle: the gateway moves the file as soon as it has taken it.
    if event != "fast-camera-clock":
        assert any(file.stat().st_mtime_ns > before for file in tmp_path.rglob("*.jpg"))


def test_file_rule_preserved_and_coarse_timestamps(tmp_path):
    old, copy = tmp_path / "one", tmp_path / "two"
    old.write_bytes(b"old")
    tick = int(time.time()) // 2 * 2
    os.utime(old, (tick - 2, tick - 2))
    shutil.copy2(old, copy)
    assert copy.stat().st_mtime < tick
    os.utime(copy, (tick, tick))
    assert not copy.stat().st_mtime > tick  # tie must fail closed


# X5: even explicit settle allows a free-run photo to pass
@pytest.mark.parametrize("code_only", [False, True], ids=["inspection", "code-camera"])
def test_free_camera_pass(tmp_path, either, code_only):
    mode = "camera" if code_only else None
    frames = gateway.SpoolFrames(tmp_path, part_code=mode)
    spool = collector.Spool(tmp_path, mode, code_only=code_only)
    source = ScriptedSource()
    camera = collector.Collector(source, spool, trigger="free", settle=.03)
    camera.step(0)
    data = photo("X")
    now = time.monotonic()
    for i in range(10):
        source.shot(now - 1 + .1 * i, lag=.4)
        camera.step(0)
    assert camera.clock.trusted()

    async def run():
        inspect = gateway.Inspector(Client(either.url, "fixture"), frames)
        async with running(config(tmp_path, None, deadline=2, part_code=mode), inspect) as link:
            await begin(link, 1)
            await asyncio.sleep(.05)
            at = time.monotonic()
            assert at - .4 < spool.armed().armed_at
            source.shot(at, lag=.4, jpeg=data)
            camera.step(0)
            if code_only:
                assert collector.Spool(tmp_path, mode).deliver(spool.armed(), data)
            return await result(link)

    code = asyncio.run(run())
    require(code != 1, (code_only, code))


# X5: startup accepts free-running sources without an explicit settling interval
@pytest.mark.parametrize("kind", ["rtsp", "onvif", "uvc", "genicam"])
def test_free_requires_settle(tmp_path, kind):
    path = tmp_path / "camera.toml"
    path.write_text(f"spool='{tmp_path}'\n[camera]\nkind='{kind}'\ntrigger='free'\n", encoding="utf-8-sig")
    try:
        collector.load(path)
    except ValueError:
        return
    require(False, kind)


def ready_plc():
    plc = ManualLadder()
    plc.vars["PhotoReady"] = True
    assert plc.scan([0, 0, 3, 10, 0])["Trig"] == 1
    return plc


# X6: the part timer is longer than the gateway deadline, and a pass stays readable
@pytest.mark.parametrize("transport", ["modbus", "implicit"])
def test_first_plc_read_after_deadline(tmp_path, monkeypatch, transport):
    cfg = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path))
    now = [100.]
    monkeypatch.setattr(gateway, "time", SimpleNamespace(monotonic=lambda: now[0], time=time.time))
    local = protocols.LocalModbus() if transport == "modbus" else enip_io.Adapter()

    class Cached(Link):
        def __init__(self):
            super().__init__()
            self.plc = ready_plc()
            self.scans = 0

        async def write(self, words):
            await local.write(words)
            await super().write(words)
            if words[:2] == [1, 1]:
                self.plc.scan(words, .25)
                self.scans += 1
                now[0] += .25
                if self.scans == 26:  # last busy read at 6.25, answer at 6.5
                    release.set()

    release = threading.Event()

    def inspect(part):
        assert release.wait(5)
        return passed(1)

    async def run():
        async with running(cfg, inspect, link=Cached()) as link:
            try:
                await begin(link, 1)
                assert await result(link) == 1  # observer sees publication, PLC has not fetched it
                assert cfg.deadline - .5 <= now[0] - 100 < cfg.deadline
                now[0] = 100 + cfg.deadline + .5
                n = len(link.writes)
                await until(lambda: len(link.writes) >= n + 2)
                plc = link.plc
                assert plc.vars["Step"] == 1
            finally:
                release.set()
            if transport == "modbus":
                frame = local.device.getValues(4, 0, len(protocols.INITIAL))
            else:
                frame = list(struct.unpack(f"<{len(protocols.INITIAL)}H", local.status))
            return frame, plc.scan(frame, 1.25)["Eject"]

    frame, eject = asyncio.run(run())
    require(eject != 1, (cfg.deadline, frame, eject))


# X7: the example PLC accepts a delayed frame from a previous run
def test_delayed_pass_after_both_restart(tmp_path):
    cfg = config(tmp_path, None)
    tokens = []

    def inspect(part):
        tokens.append(part.token)
        return passed(1)

    async def run():
        async with running(cfg, inspect) as link:
            await cycle(link, 1)
            old = link.words.copy()
            assert old[:3] == [1, 0, 1]
        async with running(cfg, lambda part: replace(inspect(part), verdict="불합격")) as link:
            plc = ManualLadder()
            plc.vars["PhotoReady"] = True
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = plc.scan(link.words)["Trig"]
            assert link.seq == 1
            await until(lambda: link.words[:2] == [1, 1])
            plc.scan(link.words)
            assert await result(link) == 2
            return plc.scan(old)["Eject"]

    eject = asyncio.run(run())
    assert len(tokens) == 2 and tokens[0] != tokens[1]
    require(eject != 1, (eject, [len(token.split("-")[0]) for token in tokens]))


# X7: the command has no occurrence counter for changes between reads
def test_3_5_3_between_gateway_reads(tmp_path):
    inspected = []

    class Changes(Link):
        changed = False

        async def write(self, words):
            await super().write(words)
            if words[:2] == [3, 1] and not self.changed:
                self.changed = True
                self.seq = 5  # a different physical part replaces the first
                self.seq = 3  # the controller restarts its counter before either side polls

    def inspect(part):
        inspected.append(part.seq)
        return passed(1, "3")

    async def run():
        async with running(config(tmp_path, None), inspect, link=Changes()) as link:
            await cycle(link, 3)
            assert link.changed and inspected == [3]
            return link.words[2]

    code = asyncio.run(run())
    require(code != 1, code)


# X8: an accepted pass remains high on the following Step=0 scan
def test_ladder_scan_immediately_after_handoff():
    plc = ready_plc()
    assert plc.scan([1, 1, 3, 11, 0])["Eject"] == 0
    assert plc.scan([1, 0, 1, 12, 0])["Step"] == 2 and plc.vars["Eject"] == 1
    state = plc.scan([1, 0, 1, 12, 0])
    # The number stays until the gateway says that it stored what this occurrence took (manual, 6.2).
    assert state["Step"] == 0 and state["Trig"] == state["CmdPart"] == 1
    assert (state["CmdPhase"], state["CmdReceived"]) == (3, 1)
    require(state["Eject"] == 0, (state["Step"], state["Eject"]))
    # Then it goes, and nothing of the pass comes back with the next part.
    occurrence = state["Occurrence"]
    state = plc.scan([0, 0, 3, 13, 0])
    assert (state["Step"], state["Trig"], state["Occurrence"], state["CmdPhase"], state["CmdReceived"]) == (1, 2, occurrence + 1, 1, 0)
    require(state["Eject"] == 0, (state["Step"], state["Eject"]))


# X9: changing the command without idle is treated as acceptance of the last pass
@pytest.mark.parametrize("seq", [0, 2], ids=["plc-reboot", "skipped-idle"])
def test_unread_pass_when_plc_moves_on(tmp_path, seq):
    box = mqtt_output.Outbox(settings(tmp_path))

    async def run():
        async with running(config(tmp_path, box.settings), lambda part: passed(1), box) as link:
            await cycle(link, 1)
            assert link.words[2] == 1
            link.seq, link.beat = seq, 0
            await until(lambda: link.words[:2] == [seq, 0])

    asyncio.run(run())
    first = [m for _, m in rows(box) if m["trigger"] == 1]
    require(not first or first[-1]["verdict"] != "합격", first)


# X10: a known reject loses both verdict and decision ID on failed PLC delivery
@pytest.mark.parametrize("event", ["write", "duplicate", "deadline"])
def test_preserve_reject_on_failed_handoff(tmp_path, event):
    box = mqtt_output.Outbox(settings(tmp_path))
    reject = replace(passed(1, "1"), verdict="불합격")
    evaluated = threading.Event()

    class RejectLink(Link):
        async def write(self, words):
            if event == "write" and words[2] == 2:
                raise ConnectionError("no reply")
            await super().write(words)

    class Inspect:
        def __call__(self, part):
            evaluated.set()
            return reject

        def confirm(self, part):
            if event == "deadline":
                time.sleep(max(0, part.remaining()) + .02)
            return event != "duplicate"

    async def run():
        link = RejectLink()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, box.settings), Inspect(), publisher=box))
        try:
            await begin(link, 1)
            if event == "write":
                with pytest.raises(ConnectionError):
                    await asyncio.wait_for(task, 2)
            else:
                await result(link)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            finish(box)

    asyncio.run(run())
    messages = [m for _, m in rows(box)]
    assert evaluated.is_set()
    require(any(m["verdict"] == "불합격" and m["decisionId"] == reject.decision_id for m in messages), messages)


# X11: a stale model is shown beside the next unjudged part
def test_status_after_repeated_number(tmp_path):
    health = gateway.Health(tmp_path / "상태 파일.json", "modbus-server")
    seen = []

    def inspect(part):
        seen.append(part.token)
        if len(seen) == 2:
            raise ValueError("no frame")
        return passed(1)

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None), inspect, health=health))
        try:
            await cycle(link, 65535)
            assert link.words[2] == 1
            await cycle(link, 65535)
            assert link.words[2] == 3 and link.words[5:13] == [0] * 8
            health.flush(force=True)
            assert health.file.wait(10)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    state = read_status(health.path)
    assert state["lastDecisionId"] is None and state["lastResult"] == 3
    require(not state.get("lastModel"), state.get("lastModel"))


# X12: the SDK trusts an answer from another named model
def test_wrong_model_echo(tmp_path, either):
    url = either.url.replace("/operating/", "/selected/")
    # The check of the model itself: a photo nobody calls unproven, an answer that is a pass but for the model.
    direct = Client(url, "fixture").inspect_bytes(photo("A"), request_id="direct-1", part_id="1")
    assert either.records.pop()["verdict"] == "합격"
    require((direct.verdict, direct.reasons, direct.model_id) == ("재검", ["model_unverified"], "test"), direct)
    named = Client(either.url.replace("/operating/", "/test/"), "fixture").inspect_bytes(photo("A"), request_id="direct-2", part_id="1")
    assert named.verdict == "합격" and either.records.pop()["verdict"] == "합격"   # and only the model
    frames = gateway.SpoolFrames(tmp_path)
    part = gateway.Part(1, "run-1-1", time.monotonic() + 2)
    frames.arm(part)
    spool = collector.Spool(tmp_path)
    assert spool.deliver(spool.armed(), photo("A"))
    decision = gateway.Inspector(Client(url, "fixture"), frames)(part)
    assert either.records[0]["part"] == "1"
    require(decision.verdict != "합격", decision.model_id)


# X13: a single late code is read before release but not put on the recheck
def test_code_between_notice_and_release(tmp_path, server):
    box = mqtt_output.Outbox(settings(tmp_path))
    camera = collector.Spool(tmp_path, "camera", code_only=True)
    observed = []
    code = photo("X")

    class Frames(gateway.SpoolFrames):
        def seen_code(self, part):
            snapshot = super().seen_code(part)
            observed.append(snapshot)
            if len(observed) == 1:
                assert camera.deliver(camera.armed(), code)
            return snapshot

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), Frames(tmp_path, part_code="camera"))
        async with running(config(tmp_path, box.settings, part_code="camera", deadline=2), inspect, box) as link:
            await begin(link, 1)
            await lower(link)  # PLC gives up, inspection camera silent

    asyncio.run(run())
    assert observed == [None, "X"]
    message, = [m for _, m in rows(box)]
    require(message["partId"] == "X", message)


def start_offline(opts):
    # Begin the same accounting as service startup, without any broker connection.
    box = mqtt_output.Outbox(opts)
    box._begin()
    return box


def end_offline(box):
    finish(box)
    box._end(stored=True)


# X14: restart on a new recipient ignores the previous queue's unreported loss
@pytest.mark.parametrize("event", ["crash", "failed-store"])
def test_change_recipient_with_loss(tmp_path, event, monkeypatch):
    first = settings(tmp_path)
    box = start_offline(first)
    if event == "failed-store":
        def fail(*args):
            raise OSError(errno.ENOSPC, "outbox full")

        monkeypatch.setattr(box, "record", fail)
        box.submit(1, replace(passed(1), verdict="불합격"), None)
        end_offline(box)
        assert box.status()["lost"] == 1
    assert not rows(box)
    next_box = start_offline(dict(first, topic="other"))
    next_box.submit(2, passed(2), None)
    end_offline(next_box)
    assert next_box.stream != box.stream
    require(rows(next_box)[0][1]["missed"] > 0, rows(next_box))


# X14: replacing one pending row by a different reject hides it on the next switch
def test_change_recipient_equal_pending_count(tmp_path):
    a = settings(tmp_path)
    b = dict(a, topic="other")
    previous = start_offline(a)
    previous.submit(1, passed(1), None)
    end_offline(previous)
    current = start_offline(b)
    current.submit(2, passed(2), None)
    end_offline(current)
    assert rows(current)[0][1]["missed"] == 1
    previous = start_offline(a)
    previous._ack(rows(previous)[0][0])
    previous.submit(3, replace(passed(3), verdict="불합격"), None)
    end_offline(previous)
    current = start_offline(b)
    current.submit(4, passed(4), None)
    end_offline(current)
    assert current.status()["otherRecipients"] == 1 and rows(previous)[0][1]["trigger"] == 3
    require(rows(current)[-1][1]["missed"] > 0, rows(current)[-1])


# X15: a queued pass is still published when a later withdrawal is already stored
def test_reconnect_with_withdrawn_pass(tmp_path):
    opts = settings(tmp_path)
    box = mqtt_output.Outbox(opts)
    box.record(1, passed(1), None, "cycle")
    box.record(1, replace(passed(1), verdict="준비 안 됨", reasons=["plc_sync"]), None, "cycle")
    sent = []
    restarted = mqtt_output.Outbox(opts)

    def publish(topic, body, **kwargs):
        sent.append(json.loads(body))
        if sent[-1]["verdict"] != "합격":
            restarted.stop.set()
        return SimpleNamespace(is_published=lambda: True)

    restarted._drain(SimpleNamespace(publish=publish))
    assert sent and all(m["late"] for m in sent)
    require(all(m["verdict"] != "합격" for m in sent), [(m["late"], m["verdict"]) for m in sent])


# X16: separate socket reads can exceed the SDK's whole-call timeout
def test_response_in_two_chunks():
    from hashlib import sha256
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Slow(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            payload = json.dumps(dict(verdict="합격", decisionId="1" * 32, reasons=[], regions=[],
                                      photoHash=sha256(b"photo").hexdigest())).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            for chunk in (payload[:1], payload[1:]):
                time.sleep(1)
                try:
                    self.wfile.write(chunk)
                except OSError:
                    break

    with ThreadingHTTPServer(("localhost", 0), Slow) as listener:
        worker = threading.Thread(target=listener.serve_forever, args=(.01,))
        worker.start()
        try:
            client = Client(f"http://localhost:{listener.server_port}/infer", "fixture", timeout=1.5, retries=0)
            start = time.monotonic()
            answer = client.inspect_bytes(b"photo")
            elapsed = time.monotonic() - start
        finally:
            listener.shutdown()
            worker.join()
    assert answer.verdict != "합격"
    require(elapsed < 1.9,   # two chunks one second apart are 2 s
            (answer.verdict, elapsed))


# X5: doctor accepts a code camera with no explicit settling interval
def test_doctor_free_code_camera_without_settle(tmp_path):
    site = tmp_path / "site.toml"
    cam = tmp_path / "camera.toml"
    shared = f"spool='{tmp_path}'\npart_code='camera'\n"
    site.write_text(shared + "mode='modbus-server'\nhost='localhost'\nport=1502\n"
                    "inference_url='https://localhost'\n", encoding="utf-8")
    cam.write_text(shared + "[camera]\nkind='genicam'\n[code_camera]\nkind='uvc'\n", encoding="utf-8-sig")
    status, detail = doctor.config_check(doctor.Context(site, cam, tmp_path / "unused"))
    require(status == "fail", detail)


# X22: an inspection never acknowledged by the server loses the only image on close
def test_server_unreachable_no_retained_evidence(tmp_path, server):
    cfg = config(tmp_path, None, keep_frames=0, deadline=2)
    server.mode = "unavailable"
    data = photo("X")

    async def run():
        inspector = gateway.Inspector(Client(server.url, "fixture", retries=0), gateway.frames_for(cfg))
        spool = collector.Spool(tmp_path)
        async with running(cfg, inspector) as link:
            await begin(link, 1)
            assert spool.deliver(spool.armed(), data)
            assert await result(link) == 3

    asyncio.run(run())
    assert not server.records
    require(any(p.read_bytes() == data for p in tmp_path.rglob("*.jpg")), "no copy after HTTP 503")


# X23: a withdrawal precedes the request and never reaches the inspection server
def test_closed_while_frame_read_is_pending(tmp_path, either, monkeypatch):
    """The part itself asks for nothing any more. Its photo is asked for once, apart from the PLC, and is no pass."""
    monkeypatch.setattr(gateway.Unattributed, "LOOK", .01)
    monkeypatch.setattr(gateway.Unattributed, "PACE", .01)
    server = either
    box = mqtt_output.Outbox(settings(tmp_path))
    paused, resume = threading.Event(), threading.Event()

    class Delayed(gateway.SpoolFrames):
        def take(self, part):
            taken = super().take(part)
            paused.set()
            assert resume.wait(5)
            return taken

    async def run():
        inspect = gateway.Inspector(Client(server.url, "fixture"), Delayed(tmp_path))
        async with running(config(tmp_path, box.settings, deadline=4), inspect, box) as link:
            try:
                await begin(link, 1)
                spool = collector.Spool(tmp_path)
                assert spool.deliver(spool.armed(), photo("X"))
                await until(paused.is_set)
                link.seq = 0
                await until(lambda: len(rows(box)) > 0)
                assert not server.records
                assert rows(box)[0][1]["reasons"] == ["plc_sync"]
            finally:
                resume.set()
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            await until(lambda: (tmp_path / "unattributed").is_dir() and any((tmp_path / "unattributed").glob("*.jpg")))
            require(not server.records, server.records)      # the inspection has ended and sent nothing
            inspect.startup()
            try:
                await until(lambda: any((tmp_path / "inspected").glob("*.jpg")))
                await until(lambda: inspect.undelivered.waiting() == 0)
                await asyncio.sleep(.2)
            finally:
                inspect.apart.stop.set()
            assert not any(w[2] == 1 for _, w in link.writes)

    asyncio.run(run())
    record, = server.records
    assert (record["part"], record["capture"], record["verdict"]) == ("1", "unproven", "합격" if server.old else "재검")
    require(record["final"] != "합격", (record["part"], record["final"]))
    assert not any(message["verdict"] == "합격" for _, message in rows(box))


def test_restart_with_held_trigger_never_arms(tmp_path):
    link = Link()
    link.seq = 1
    invoked = []

    async def run():
        async with running(config(tmp_path, None), lambda p: invoked.append(p), link=link):
            await until(lambda: len(link.writes) > 3)
            assert link.words[:3] == [1, 0, 3] and link.words[5:13] == [0] * 8
            assert not invoked

    asyncio.run(run())


# X1: a late exposure of A passes an unphotographed B through the gateway
def test_hardware_previous_exposure_passes_an_unphotographed_part(tmp_path, either):
    from hashlib import sha256

    camera, source = camera_at(tmp_path, delay=.42)
    old = photo("A")
    inspect = gateway.Inspector(Client(either.url, "fixture"), gateway.SpoolFrames(tmp_path))
    inspect.receipts.path = None   # the pace is the case: the records, which it does not look at, wait for no disk

    async def run():
        async with running(config(tmp_path, None, deadline=.75), inspect) as link:
            await begin(link, 1)
            camera.step(0)
            a = camera.spool.armed()
            assert await result(link) == 3
            await begin(link, 2)
            camera.step(0)
            b = camera.spool.armed()
            arrived = time.monotonic()
            assert a.armed_at < arrived - .42 < a.deadline_at < b.armed_at <= arrived
            # Only A was exposed. There is no other input from server camera or server.
            source.shot(arrived, lag=.42, jpeg=old)
            camera.step(0)
            return await result(link)

    code = asyncio.run(run())
    if code == 1:
        record, = either.records
        assert record["part"] == "2" and record["photo"] == sha256(old).hexdigest()
    require(code != 1, (code, len(either.records)))
