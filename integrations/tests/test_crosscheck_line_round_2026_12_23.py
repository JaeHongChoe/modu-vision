"""Cold restarts, ordering and photo origin. Only simulated devices and in-process receivers."""
import asyncio
from contextlib import nullcontext
import json
import threading
import time
from types import SimpleNamespace

import pytest

import collector
import gateway
import mqtt_output
from modu_line import Decision
from test_crosscheck_line_2026_12_20 import begin, finish
from test_handshake import serving, stop
from test_no_photo_lost import Answers, frame, wait
from test_received_result import Inspect, table
from test_review_mqtt_code_2026_12_19 import Link, cycle, rows, settings, until


class Finding(AssertionError):
    pass


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Finding, reason=reason)


REJECT = "불합격"
REVIEW = "재검"


def decision(part, result=REJECT):
    return Decision(result, [], [], f"{part:032x}", str(part), echoed_part_id=str(part))


def test_restart_before_plc_write(tmp_path):
    class Disconnect(Link):
        broken = True

        async def write(self, words):
            if self.broken and words[2] == 2:
                raise ConnectionError("PLC offline")
            await super().write(words)

    async def run():
        link = Disconnect()
        inspector = Inspect(tmp_path, {7: REJECT})
        task = await serving(tmp_path, link, inspector)
        await begin(link, 7)
        with pytest.raises(ConnectionError, match="PLC offline"):
            await asyncio.wait_for(task, 5)
        await until(lambda: inspector.receipts.writer is None)
        row, = table(tmp_path)
        assert row["part"] == 7 and json.loads(row["written"]) == [2] and row["received"] is None
        link.broken = False
        task = await serving(tmp_path, link, Inspect(tmp_path))
        try:
            await until(lambda: link.words[13:16] == [link.session, link.occurrence, 2]
                        and link.words[16] == link.words[17])
            return link.words.copy()
        finally:
            await stop(task)

    words = asyncio.run(run())
    if words[:3] != [7, 0, 2] or words[5:13] != gateway.decision_words(f"{7:032x}"):
        raise Finding(words)


def test_late_first_reject_cannot_displace_second(tmp_path):
    release = threading.Event()
    box = mqtt_output.Outbox(settings(tmp_path))

    def inspect(part):
        if part.seq == 1:
            assert release.wait(8)
        return decision(part.seq)

    async def run():
        link, memory = Link(), {}
        task = await serving(tmp_path, link, inspect, box=box, deadline=.25, memory=memory)
        try:
            await cycle(link, 1)
            assert link.words[2] == 3
            await cycle(link, 2)
            assert link.words[:3] == [2, 0, 2]
            release.set()
            await until(lambda: any(m["trigger"] == 1 and m["verdict"] == REJECT for _, m in rows(box)))
        finally:
            release.set()
            await stop(task)
            finish(box)
        task = await serving(tmp_path, link, inspect, memory=memory)
        try:
            await until(lambda: link.words[:2] == [2, 0] and link.words[16] == link.words[17])
            return link.words.copy()
        finally:
            await stop(task)

    words = asyncio.run(run())
    if words[2] != 2 or words[5:13] != gateway.decision_words(f"{2:032x}"):
        raise Finding(words)


def test_spool_read_after_reject(tmp_path, monkeypatch):
    server = Answers(200)
    frames = gateway.SpoolFrames(tmp_path)
    inspect = gateway.Inspector(server, frames)
    box = mqtt_output.Outbox(settings(tmp_path))
    original = type(tmp_path).stat

    def stat(path, *args, **kwargs):
        if server.asked and path.suffix == ".ambiguous":
            raise PermissionError("marker unavailable")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(type(tmp_path), "stat", stat)

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, box=box, deadline=2)
        try:
            await begin(link, 7)
            spool = collector.Spool(tmp_path)
            assert spool.deliver(spool.armed(), frame(7))
            await until(lambda: link.words[:2] == [7, 0] and rows(box))
            return link.words.copy()
        finally:
            await stop(task)
            finish(box)

    words = asyncio.run(run())
    assert server.asked and list((tmp_path / "inspected").glob("*.jpg"))
    messages = [m["verdict"] for _, m in rows(box)]
    if words[2] != 2 or messages[0] != REJECT:
        raise Finding((words, messages))


def test_full_queue_keeps_reject(tmp_path, monkeypatch):
    started, release = threading.Event(), threading.Event()

    class SlowDisk(mqtt_output.Outbox):
        def record(self, *args):
            started.set()
            assert release.wait(8)
            return super().record(*args)

    monkeypatch.setattr(mqtt_output, "QUEUE_LIMIT", 1)
    box = SlowDisk(settings(tmp_path))
    try:
        box.submit(1, decision(1, REVIEW), None)
        assert started.wait(5)
        box.submit(2, decision(2, REVIEW), None)
        box.submit(3, decision(3), None)
    finally:
        release.set()
        finish(box)
    kept = [(m["trigger"], m["verdict"]) for _, m in rows(box)]
    assert kept
    if (3, REJECT) not in kept:
        raise Finding((kept, box.status()["lost"]))


def test_reject_goes_first(tmp_path, monkeypatch):
    sent = []

    class Receiver:
        def publish(self, topic, payload, **kwargs):
            sent.append(json.loads(payload))
            return SimpleNamespace(is_published=lambda: True)

        def loop(self, timeout):
            time.sleep(.01)
            return 0

    monkeypatch.setenv("MODU_LINE_MQTT_PASSWORD", "fixture")
    monkeypatch.setattr(mqtt_output, "connection", lambda *_: nullcontext(Receiver()))
    box = mqtt_output.Outbox(settings(tmp_path))
    box.record(4, decision(4, REVIEW), None, "cycle-4")
    box.record(4, decision(4), None, "cycle-4")
    assert len(rows(box)) >= 1
    with box:
        wait(lambda: sent and not rows(box))
    if sent[0]["verdict"] != REJECT:
        raise Finding([m["verdict"] for m in sent])


def test_server_returns_while_same_part_is_held(tmp_path):
    client = Answers(503)
    inspect = gateway.Inspector(client, gateway.SpoolFrames(tmp_path))
    box = mqtt_output.Outbox(settings(tmp_path))

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, box=box, deadline=2)
        try:
            await begin(link, 8)
            spool = collector.Spool(tmp_path)
            assert spool.deliver(spool.armed(), frame(8))
            await until(lambda: link.words[:2] == [8, 0] and rows(box))
            assert link.words[2] == 3
            client.status = 200
            inspect.apart.PACE = 0
            await asyncio.to_thread(inspect.apart.once)
            await until(lambda: any(m["verdict"] == REJECT for _, m in rows(box)))
            return link.words.copy()
        finally:
            await stop(task)
            finish(box)

    words = asyncio.run(run())
    first, reject = [m for _, m in rows(box) if m["trigger"] == 8]
    assert first["cycle"] == reject["cycle"] and reject["verdict"] == REJECT
    if reject["partId"] != "8" or words[2] != 2:
        raise Finding((reject["partId"], words[2]))


@pytest.mark.parametrize("trial_first", [False, True])
def test_late_photo_keeps_its_run(tmp_path, trial_first):
    run = "a" * 16
    before, after = Answers(200), Answers(200)
    before.commissioning, after.commissioning = (run, None) if trial_first else (None, run)
    first = gateway.Inspector(before, gateway.SpoolFrames(tmp_path))
    first.apart.separate()
    part = gateway.Part(4, "aaaaaaaa-1-4", time.monotonic() + 1)
    first.arm(part)
    spool = collector.Spool(tmp_path, trigger="hardware")
    armed = spool.armed()
    assert armed and armed.token == part.token
    first.close(part)
    second = gateway.Inspector(after, gateway.SpoolFrames(tmp_path))
    second.apart.separate()
    spool.unattributed(armed, frame(4))
    second.apart.PACE = 0
    second.apart.once()
    if after.asked:
        raise Finding((before.commissioning, after.commissioning))


def test_damaged_marker_does_not_promote_trial_photo(tmp_path):
    trial, production = Answers(200), Answers(200)
    trial.commissioning = "b" * 16
    first = gateway.Inspector(trial, gateway.SpoolFrames(tmp_path))
    first.apart.separate()
    collector.Spool(tmp_path).unattributed(None, frame(4))
    marker = tmp_path / "commissioning.json"
    assert json.loads(marker.read_text())["run"] == trial.commissioning
    marker.write_text("{")
    second = gateway.Inspector(production, gateway.SpoolFrames(tmp_path))
    second.apart.PACE = 0
    second.apart.separate()
    second.apart.once()
    if production.asked:
        raise Finding("trial photo in production")
