"""Independent review of the MQTT result output and the part-code identity (2026-12-19).

Every test here describes a defect found in review. They were strict xfails against the reviewed
code (f0cd0bd2f) and are now regression tests for the fixes; the bodies are unchanged.
See docs/rebuild/review-mqtt-code-2026-12-19.md for the evidence, severity and fixes.
"""
import asyncio
from contextlib import closing, suppress
import json
from pathlib import Path
import socket
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

import gateway
from linesim import PlcLink as Link
from modu_line import Decision
import mqtt_output

INTEGRATIONS = Path(__file__).resolve().parents[1]
PAYLOAD_KEYS = {"partId", "trigger", "decisionId", "verdict", "reasons", "modelId", "modelVersion",
                "policyVersion", "time", "sequence", "late"}


def outside(tmp_path):
    """A state folder beside tmp_path: tests use tmp_path as the spool, and the outbox never shares it."""
    state = tmp_path.with_name(tmp_path.name + "-state")
    state.mkdir(exist_ok=True)
    return state


def settings(tmp_path, name="outbox.sqlite"):
    # No broker is contacted: only the local queue is used.
    return dict(host=socket.gethostbyname("localhost"), username="fixture", topic="test/result", port=8883,
                outbox=str(outside(tmp_path) / name))


def passed(i, part="X"):
    """A pass with the facts an inspector vouches for (gateway.missing_fact)."""
    return gateway.Judged("합격", [], [], f"{i:032x}", part, "model", "v1", "criterion", "2026-01-01T00:00:00Z", part,
                          capture="test exposure", answer="test answer")


def rows(box):
    # Patient: the gateway's own limit is short, and its writer may keep the file for longer on a slow disk.
    with closing(sqlite3.connect(box.path, timeout=10)) as db:
        return [(sequence, json.loads(payload)) for sequence, payload in
                db.execute("SELECT sequence, payload FROM pending ORDER BY sequence")]


async def until(predicate, seconds=10):
    async with asyncio.timeout(seconds):
        while not predicate():
            await asyncio.sleep(.005)


async def cycle(link, trigger):
    link.take()
    link.seq = 0
    await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
    link.seq = trigger
    await until(lambda: link.words[:2] == [trigger, 0] and link.words[2] in (1, 2, 3))


def config(tmp_path, box_settings, **timing):
    # 3 s for a part: its record goes to the disk twice, which took up to 1.6 s on a hosted Windows machine.
    values = dict(poll=.01, watchdog=.5, deadline=3) | timing
    return gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path),
                          mqtt=box_settings, **values)


# ---------------------------------------------------------------------------------------- major


def test_rm1_outbox_write_never_stalls_the_plc_cycle(tmp_path):
    """serve() awaits publisher.record (SQLite, synchronous=FULL, busy timeout) before the next
    PLC read and status write. A stalled disk, a virus scanner or a concurrent doctor run holds
    the PLC frame and its tick for as long as the write takes."""

    class StalledDisk(mqtt_output.Outbox):
        def record(self, *args):
            time.sleep(1.0)  # one slow fsync of the journal on a busy or failing disk
            return super().record(*args)

    async def exercise():
        link = Link()
        box = StalledDisk(settings(tmp_path))
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, box.settings),
                                                 lambda part: passed(part.seq), publisher=box))
        try:
            await cycle(link, 1)
            answered = time.monotonic()
            await asyncio.sleep(1.2)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        # From the frame that carried the result, through the notification write, onwards.
        start = max(t for t, _ in link.writes if t < answered)
        times = [start] + [t for t, _ in link.writes if t >= answered]
        gaps = [b - a for a, b in zip(times, times[1:])]
        # With poll 0.01 s the gateway writes a frame every few milliseconds; the PLC must keep
        # seeing the tick move whatever the notification queue is doing.
        assert gaps and max(gaps) < .3, f"status frames stopped for {max(gaps):.2f} s"

    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["inspection_error", "deadline", "second_frame"])
def test_rm2_every_line_verdict_is_notified(tmp_path, failure):
    """Part X passes once (message: pass X). The same identity is inspected again and the line
    gets a recheck from a failure path. No message and no sequence gap is produced, so the
    latest message an MES holds for X is still the earlier pass."""

    class Inspect:
        def __init__(self):
            self.second = None

        def __call__(self, part):
            part.identity = "X"  # as the inspector does once it has read the part's code
            if part.seq == 1:
                return passed(1)
            if failure == "inspection_error":
                raise ValueError("the pass does not name this part")
            if failure == "deadline":
                time.sleep(.6)
            return passed(2)

        def confirm(self, part):
            return not (failure == "second_frame" and part.seq == 2)

    async def exercise():
        link = Link()
        box = mqtt_output.Outbox(settings(tmp_path))
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, box.settings, deadline=.3),
                                                 Inspect(), publisher=box))
        try:
            await cycle(link, 1)
            await until(lambda: len(rows(box)) == 1)
            await cycle(link, 2)
            assert link.words[2] == 3, "the line got a recheck for the second inspection"
            await asyncio.sleep(.3)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        messages = [payload for _, payload in rows(box)]
        assert [m["trigger"] for m in messages] == [1, 2]
        assert messages[-1]["verdict"] == "재검"
        # The recheck names the same part as the earlier pass, so under the manual's rule (latest
        # sequence per part) the MES no longer holds a pass for X.
        latest = {}
        for message in messages:
            latest[message["partId"]] = message["verdict"]
        assert latest == {"X": "재검"}, messages

    asyncio.run(exercise())


# ---------------------------------------------------------------------------------------- minor


def _sent(box):
    """Run the real drain loop once against a client that acknowledges immediately."""
    sent = []

    class Acknowledging:
        def publish(self, topic, payload, qos, retain):
            sent.append(json.loads(payload))
            box.stop.set()
            return SimpleNamespace(is_published=lambda: True)

        def loop(self, timeout):
            return 0

    box._drain(Acknowledging())
    return sent[0]


def test_rm3_recreated_outbox_is_a_distinguishable_stream(tmp_path):
    """The manual tells the MES to apply a repeated (topic, sequence) once. After the outbox file is
    deleted or restored from a backup, sequence starts again at 1 and nothing in the message tells
    the MES that this is a new stream, so it discards new verdicts as duplicates."""
    path = settings(tmp_path)
    first = mqtt_output.Outbox(path)
    first.record(1, passed(1, "A"), None)
    old = _sent(first)
    Path(path["outbox"]).unlink()
    second = mqtt_output.Outbox(path)
    second.record(9, Decision("불합격", ["scratch"], [], f"{9:032x}", "X", "model", "v1", "criterion",
                              "2026-01-02T00:00:00Z", "X"), None)
    new = _sent(second)
    assert old["sequence"] == new["sequence"] == 1
    assert any(key not in PAYLOAD_KEYS and old[key] != new[key] for key in new), \
        "no stream identifier distinguishes the recreated queue"


def test_rm4_busy_outbox_does_not_lose_the_notification(tmp_path):
    """record() uses a 0.1 s busy timeout. Another writer (the doctor's Outbox() while the service
    runs, a backup tool) holding the file for 0.3 s makes record() raise; serve() only logs it.
    The sequence is allocated at insert, so the MES sees no gap for the lost verdict."""
    box = mqtt_output.Outbox(settings(tmp_path))
    other = sqlite3.connect(box.path, isolation_level=None, check_same_thread=False)
    other.execute("BEGIN EXCLUSIVE")
    release = threading.Timer(.3, lambda: other.execute("COMMIT"))
    release.start()
    try:
        box.record(1, passed(1), None)
    finally:
        release.join()
        other.close()
    assert [payload["trigger"] for _, payload in rows(box)] == [1]


def test_rm5_unreadable_code_keeps_a_reject(tmp_path):
    """Without a readable code the line must not get a pass, but a reject the model returned for
    the photo is stronger than a recheck and must reach the PLC as a reject (code 2)."""
    from test_part_code import deliver, photo

    frames = gateway.SpoolFrames(tmp_path, part_code="photo")
    part = gateway.Part(7, "review-7", time.monotonic() + 5)
    frames.arm(part)
    deliver(tmp_path, "photo", photo())  # no code in view

    class Endpoint:
        def inspect_bytes(self, jpeg, name, *, request_id, part_id, **_):
            return Decision("불합격", ["scratch"], [], "ad" * 16, None, "model", "v1", "criterion")

    try:
        answer = gateway.Inspector(Endpoint(), frames)(part)
    finally:
        frames.close(part)
    assert answer.verdict == "불합격" and "code_unreadable" in answer.reasons


def test_rm6_zxing_bundled_licences_recorded():
    """Both zxing-cpp 3.0.0 wheels contain pybind11 (BSD-3-Clause) in the extension module, and the
    Linux module also contains libzint/libzueci code (BSD-3-Clause); the wheels ship only the
    Apache-2.0 LICENSE. The dependency record lists Apache-2.0 only."""
    text = (INTEGRATIONS / "DEPENDENCIES.md").read_text(encoding="utf-8") + \
        (INTEGRATIONS / "windows/WHEEL-NOTICES.md").read_text(encoding="utf-8")
    assert "pybind11" in text


def test_rm7_test_broker_pinned_with_hashes():
    """test_mqtt_output.py skips its broker tests without amqtt. amqtt is not in the hash-pinned
    Windows test lock, so TLS, authentication, reconnect and PUBACK loss are never run on Windows."""
    lock = (INTEGRATIONS / "tests/constraints-windows-py313.txt").read_text(encoding="utf-8")
    assert any(line.startswith("amqtt==") and "--hash=sha256:" in line for line in lock.splitlines())
