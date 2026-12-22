"""A photo that no part can claim is inspected apart, and the only copy of one is never deleted. A pass the server
stored that never became one on the line is reported until the server confirms it. Simulated camera and server."""
import asyncio
from dataclasses import replace
import time

import pytest

import collector
import gateway
from linesim import InferenceStub
from modu_line import Client
import mqtt_output
from test_review_mqtt_code_2026_12_19 import Link, config, passed, rows, settings, until


def frame(part, want="reject", token="x"):
    return b"\xff\xd8" + f"modu-test part={part} token={token} want={want}".encode() + b"\xff\xd9"


def wait(ready, seconds=5):
    limit = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < limit, "not in time"
        time.sleep(.005)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(gateway.Unattributed, "LOOK", .01)
    monkeypatch.setattr(gateway.Unattributed, "RETRY", .05)
    monkeypatch.setattr(gateway.Undelivered, "RETRY", .05)
    stub = InferenceStub().start()
    try:
        yield stub
    finally:
        stub.stop()


@pytest.fixture
def inspector(tmp_path, server):
    made = []

    def make(frames=None):
        made.append(gateway.Inspector(Client(server.url, "fixture", retries=0), frames or gateway.SpoolFrames(tmp_path)))
        made[-1].startup()
        return made[-1]

    yield make
    for item in made:
        item.apart.stop.set()


# ------------------------------------------------------------------ photos


@pytest.mark.parametrize("case", ["second", "untimed", "no part", "too late", "before the start"])
def test_a_photo_no_part_can_claim_is_inspected_and_its_reject_is_told(tmp_path, server, inspector, case):
    """Each of these photos shows a defective part, though nobody can say which one."""
    stray, own = frame(9), frame(1, "review")
    spool = collector.Spool(tmp_path, trigger="hardware")
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "modbus-server")
    if case == "before the start":
        (tmp_path / "run-0-9.jpg").write_bytes(stray)
    inspect = inspector()

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, deadline=.6), inspect, health=health, publisher=box))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            if case == "no part":
                spool.unattributed(None, stray)
            link.seq = 1
            await until(lambda: link.words[:2] == [1, 1])
            armed = spool.armed()
            if case == "untimed":
                spool.untimed(armed)
                spool.unattributed(armed, stray)
            elif case != "too late":
                assert spool.deliver(armed, own)
                if case == "second":
                    spool.ambiguous(armed)
                    spool.unattributed(armed, stray)
            await until(lambda: link.words[:2] == [1, 0])
            assert link.words[2] == 3
            if case == "too late":
                assert not spool.deliver(armed, stray)   # withdrawn: the collector then keeps it apart
                spool.unattributed(armed, stray)
            link.take()
            link.seq = 0
            await until(lambda: health.data["unattributedRejects"] == 1)
            await until(lambda: len(rows(box)) == 2)
            await asyncio.sleep(.1)
            assert not any(w[2] == 2 for _, w in link.writes)    # it never stands for a part
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    apart = [r for r in server.records if r["frame_part"] == "9"]
    assert [(r["part"], r["verdict"], r["capture"], r["key"][:6]) for r in apart] == [(None, "불합격", "unproven", "apart-")]
    message = next(m for _, m in rows(box) if m["verdict"] == "불합격")
    assert (message["partId"], message["reasons"][0], message["decisionId"]) == (None, "unattributed_photo", apart[0]["decision"])
    assert "run-0-9" in message["cycle"] if case == "before the start" else message["cycle"]
    assert not list((tmp_path / "unattributed").iterdir()) and inspect.waiting()["unattributed"] == 0


def test_a_photo_the_server_never_got_is_kept_and_inspected_later(tmp_path, server, inspector):
    """keep_frames is 0 and the server is down: the only copy stays until the server has it, over a restart too."""
    inspect = inspector(gateway.SpoolFrames(tmp_path, keep=0))
    server.mode = "unavailable"
    part = gateway.Part(4, "aaaaaaaa-1-4", time.monotonic() + .5)
    inspect.arm(part)
    assert collector.Spool(tmp_path).deliver(collector.Spool(tmp_path).armed(), frame(4))
    decision = inspect(part)
    inspect.close(part)
    assert decision.verdict == "재검" and not decision.decision_id
    kept = tmp_path / "unattributed" / "aaaaaaaa-1-4.jpg"
    wait(kept.exists)
    time.sleep(.2)
    assert kept.read_bytes() == frame(4) and inspect.waiting()["unattributed"] == 1
    inspect.apart.stop.set()
    inspect = inspector(gateway.SpoolFrames(tmp_path, keep=0))
    server.mode = "ok"
    found = []
    wait(lambda: found.extend(inspect.unattributed_rejects()) or found)
    trigger, name, decision = found[0]
    assert (trigger, name, decision.verdict) == (4, "aaaaaaaa-1-4", "불합격")
    assert not kept.exists()


def test_a_crash_while_the_server_judges_leaves_the_photo_for_the_next_run(tmp_path, server, inspector):
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "aaaaaaaa-3-8.jpg").write_bytes(frame(8))
    inspect = inspector()
    wait(lambda: server.records)
    assert server.records[0]["key"] == "apart-aaaaaaaa-3-8"
    wait(lambda: inspect.waiting()["unattributed"] == 0)


def test_no_photo_apart_is_sent_while_a_part_is_inspected(tmp_path, server, inspector):
    """The server judges one photo at a time: a part never waits for one that nobody waits for."""
    inspect = inspector()
    part = gateway.Part(1, "run-1-1", time.monotonic() + 2)
    inspect.arm(part)
    collector.Spool(tmp_path).unattributed(None, frame(9))
    time.sleep(.2)
    assert not server.records
    inspect.close(part)
    wait(lambda: server.records)


@pytest.mark.parametrize("fault", ["close", "confirm", "ambiguous"])
def test_a_reject_survives_a_fault_after_the_answer(tmp_path, fault):
    """gateway.finish: the server's reject is known; nothing that breaks afterwards takes it away."""
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "modbus-server")

    class Inspect:
        def __call__(self, part):
            return replace(passed(part.seq), verdict="불합격")

        def confirm(self, part):
            if fault == "confirm":
                raise gateway.Refused("inspection_error", "spool lock not obtained")
            return fault != "ambiguous"

        def close(self, part):
            if fault == "close":
                raise PermissionError("folder locked")

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None), Inspect(), health=health, publisher=box))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            await until(lambda: any(m["verdict"] == "불합격" for _, m in rows(box)))
            if fault != "close":   # there the link starts again, and the reject is written again (memory)
                assert link.words[2:3] + link.words[4:13] == [2, 0, *gateway.decision_words(f"{1:032x}")]
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    messages = [m for _, m in rows(box) if m["verdict"] == "불합격"]
    assert [(m["decisionId"], m["reasons"]) for m in messages] == [(f"{1:032x}", ["second_frame"] if fault == "ambiguous" else [])]
    assert (health.data["lastResult"], health.data["lastDecisionId"], health.data["rejects"]) == (2, f"{1:032x}", 1)


# ------------------------------------------------------------------ passes that were none on the line


def reports(server):
    return [(r["requestKey"], r["reason"]) for r in server.reports]


def test_a_pass_that_was_not_delivered_is_reported_until_the_server_confirms(tmp_path, server):
    client = Client(server.url, "fixture", retries=0)
    server.old = True
    decision = client.inspect_bytes(frame(1, "pass"), "1.jpg", request_id="run-1-1", part_id="1")
    open_passes = gateway.Undelivered(tmp_path, client.not_delivered)
    open_passes.hold("run-1-1", decision.decision_id)
    assert (tmp_path / "undelivered" / "run-1-1.json").exists()
    server.mode = "unavailable"
    open_passes.refused("run-1-1", "plc_not_accepted")
    wait(lambda: len(server.reports) >= 3)
    assert open_passes.waiting() == 1 and server.records[0]["final"] == "합격"
    server.mode = "ok"
    wait(lambda: not open_passes.waiting())
    assert set(reports(server)) == {("run-1-1", "plc_not_accepted")} and server.records[0]["final"] == "재검"
    wait(lambda: not list((tmp_path / "undelivered").iterdir()))


def test_a_server_without_the_call_is_not_flooded_and_one_refusal_holds_up_nobody(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway.Undelivered, "RETRY", .2)
    answer, asked = {"status": 404}, []

    def report(token, decision_id, reason):
        asked.append(token)
        return 409 if token == "part-0" else answer["status"]

    passes = gateway.Undelivered(tmp_path, report)
    began = time.monotonic()
    for part in range(40):
        passes.hold(f"part-{part}", f"{part:032x}")
        passes.refused(f"part-{part}", "capture_unproven")
    time.sleep(.5)
    # Every one of them is kept, and the calls do not grow with their number.
    assert passes.waiting() == 40 and len(asked) <= (time.monotonic() - began) / .2 + 1
    wait(lambda: len(list((tmp_path / "undelivered").glob("*.json"))) == 40)
    answer["status"] = 200
    wait(lambda: passes.waiting() == 1)
    assert list(passes.due) == ["part-0"]


def test_a_pass_the_plc_took_is_not_reported_and_one_left_open_by_a_crash_is(tmp_path, server):
    client = Client(server.url, "fixture", retries=0)
    server.old = True
    first = gateway.Undelivered(tmp_path, client.not_delivered)
    for part in (1, 2):
        decision = client.inspect_bytes(frame(part, "pass"), "1.jpg", request_id=f"run-1-{part}", part_id=str(part))
        first.hold(f"run-1-{part}", decision.decision_id)
    first.accepted("run-1-1")
    wait(lambda: [p.name for p in (tmp_path / "undelivered").iterdir()] == ["run-1-2.json"])
    second = gateway.Undelivered(tmp_path, client.not_delivered)    # the first one ended without a word on part 2
    (tmp_path / "undelivered" / "torn.json").write_text("{", encoding="utf-8")
    second.startup()
    wait(lambda: server.reports and not second.waiting())
    assert reports(server) == [("run-1-2", "restart")]
    assert [r["final"] for r in server.records] == ["합격", "재검"]


def test_markers_are_pruned_and_photos_in_the_same_folder_are_not(tmp_path):
    folder = tmp_path / "discarded"
    folder.mkdir()
    for i in range(6):
        (folder / f"{i}.ambiguous").write_text("x")
        (folder / f"{i}.jpg").write_bytes(b"photo of an earlier version")
    gateway.prune(folder, 2)
    assert len(list(folder.glob("*.jpg"))) == 6 and len(list(folder.glob("*.ambiguous"))) == 2
