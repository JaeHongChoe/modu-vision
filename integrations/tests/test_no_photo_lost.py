"""A photo that no part can claim is inspected apart, and the only copy of one is never deleted. A pass the server
stored that never became one on the line is reported until the server confirms it. Simulated camera and server."""
import asyncio
from contextlib import closing
from dataclasses import replace
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

import collector
import gateway
from line_platform import run_of, with_run
from linesim import InferenceStub
from modu_line import Client, Decision
import mqtt_output
from proven_gateway import proven  # noqa: F401 (stand-in for capture evidence)
import receipts
import refusals
from test_collector import on_windows, Reader
from test_crosscheck_line_2026_12_22 import camera_at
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
    monkeypatch.setattr(gateway.Unattributed, "PACE", .01)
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
        (tmp_path / "run-0-9.source").write_text('{"token": "run-0-9", "run": "production"}', encoding="utf-8")
    inspect = inspector()

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, deadline=3), inspect, health=health, publisher=box))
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
    # The photo is moved away after its result is told, by a thread of the inspector.
    wait(lambda: not list((tmp_path / "unattributed").iterdir()) and inspect.waiting()["unattributed"] == 0)


@on_windows
@pytest.mark.parametrize("stays, armed_first", [(False, False), (True, False), (True, True)],
                         ids=["let go", "held", "held, after armed.json was refused"])
def test_a_photo_another_program_holds_costs_that_part_only(tmp_path, server, inspector, proven, monkeypatch, stays, armed_first):
    """The virus scanner or a backup reads the photo of part 1 at the moment it gets its name. The model passes
    everything, and a stand-in proves every photo: whatever is no pass here is none because of the reader. The gateway
    may have found armed.json open as well a moment before, as it does when the collector reads it: it tries again."""
    camera, source = camera_at(tmp_path, delay=.004)
    inspect, health, results = inspector(), gateway.Health(None, "modbus-server"), []
    reader = Reader(monkeypatch, tmp_path, stays, armed_first)
    end = threading.Event()
    worker = threading.Thread(target=camera.run, args=(end,), daemon=True)

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, deadline=3), inspect, health=health))
        worker.start()
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            for part in (1, 2):
                link.seq = part
                await until(lambda: link.words[:2] == [part, 1])
                source.shot(time.monotonic() + .02, jpeg=frame(part, "pass"))
                await until(lambda: link.words[:2] == [part, 0] and link.words[2])
                results.append(link.words[2])
                assert worker.is_alive()
                link.take()
                link.seq = 0
                await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            await until(lambda: len([r for r in server.records if r["frame_part"] == "1"]) == 1)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    try:
        asyncio.run(run())
    finally:
        reader.close()
        end.set()
        worker.join(5)
    assert reader.refused and results == ([3, 1] if stays else [1, 1]), (reader.refused, reader.others, results)
    assert not armed_first or reader.others[0] == ".armed.json.tmp"
    [record] = [r for r in server.records if r["frame_part"] == "1"]
    apart = [path for path in reader.renamed if path.parent.name == "unattributed" and run_of(path.name)]
    if stays:   # nobody can say any more that it is of part 1: inspected apart, in its run
        assert record["part"] is None and [run_of(path.name) for path in apart] == ["production"]
    else:
        assert record["part"] == "1" and not apart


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
    kept = tmp_path / "unattributed" / with_run("aaaaaaaa-1-4.jpg", "production")
    wait(kept.exists)
    time.sleep(.2)
    assert kept.read_bytes() == frame(4) and inspect.waiting()["unattributed"] == 1
    inspect.apart.stop.set()
    inspect = inspector(gateway.SpoolFrames(tmp_path, keep=0))
    server.mode = "ok"
    found = []
    # Asked again at growing intervals (up to 10 minutes on a line). How soon is no promise, so a slow machine gets time.
    wait(lambda: found.extend(inspect.unattributed_rejects()) or found, 30)
    trigger, name, decision = found[0]
    assert (trigger, name, decision.verdict) == (4, "aaaaaaaa-1-4", "불합격")
    wait(lambda: not kept.exists())
    # It is asked for again as the photo of that part, with the key of its first request (R9).
    assert [(r["key"], r["part"], r["capture"]) for r in server.records] == [("aaaaaaaa-1-4", "4", "unproven")]


class SlowDisk:
    """The disk takes no row with this verdict until `free` is set. The part's own row, before the photo is asked for,
    has none yet."""

    def __init__(self, monkeypatch, inspect, verdict):
        self.free, record = threading.Event(), inspect.receipts._record

        def held(rows):
            if any(verdict in row for row in rows):
                self.free.wait(20)
            return record(rows)
        monkeypatch.setattr(inspect.receipts, "_record", held)


def at_the_deadline(tmp_path, server, inspect, disk, want, before, then=None):
    """Part 1 of 3 s (2.7 s without the margin for the way to the PLC): the server answers ``before`` seconds before its
    end. What the PLC is shown for it, the words it stands at, the status and the notifications, all after ``then``."""
    server.mode = "slow"
    spool, health, shown = collector.Spool(tmp_path), gateway.Health(None, "modbus-server"), {}
    box = mqtt_output.Outbox(settings(tmp_path))

    class Shown(Link):
        async def write(self, words):
            await super().write(words)
            if self.phase != 3 and words[15] == 2 and words[16] == words[17]:     # not taken yet: a pass stands no longer
                results = shown.setdefault(words[14], [])
                if results[-1:] != [(words[2], words[4])]:
                    results.append((words[2], words[4]))

    async def run():
        link = Shown()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, deadline=3, watchdog=5), inspect, health=health,
                                                 publisher=box))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            await until(lambda: link.words[:2] == [1, 1])
            armed = spool.armed()
            server.delay = armed.deadline_at - before - time.monotonic()    # however long all this took until now
            assert spool.deliver(armed, frame(1, want))
            if then:
                await then(link, spool, armed, health)
            else:
                await until(lambda: health.data["parts"] == 1)
                await asyncio.sleep(2.5)     # the inspection thread waits for the disk twice, a second each
                disk.free.set()
                await asyncio.to_thread(inspect.receipts.newest.wait, 10)
                await asyncio.sleep(.2)
            return list(link.words), dict(health.data), [message for _, message in rows(box)]
        finally:
            disk.free.set()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return shown, *asyncio.run(run())


def late_waits(monkeypatch, seconds):
    """The inspection thread goes on so much later after each wait for the record of a reject."""
    wait_for = receipts.Result.wait

    def late(self, limit):
        try:
            return wait_for(self, limit)
        finally:
            if self.rejected:
                time.sleep(seconds)
    monkeypatch.setattr(receipts.Result, "wait", late)


def answers(server):
    """Key and decision of each photo, in order. The photo of a reject the disk took too late is sent again."""
    return list(dict.fromkeys((r["key"], r["decision"]) for r in server.records))


def on_record(folder):
    with closing(sqlite3.connect(folder / receipts.FILE)) as db:
        return [(token, verdict, json.loads(decision)) for token, verdict, decision in
                db.execute("select token, verdict, decision from results order by id")]


@pytest.mark.parametrize("before", [.5, 1.25])
def test_a_reject_the_disk_has_not_taken_by_the_deadline_is_a_reject_for_the_plc(tmp_path, server, inspector, monkeypatch, before):
    """The server answered in time. The PLC never reads a recheck for this part, not even for a moment, and the reject is
    told once. With 1.25 s the inspection thread gives up on the disk just at the deadline: here it is a little later than
    the cycle, as it now and then is by chance."""
    inspect = inspector()
    disk = SlowDisk(monkeypatch, inspect, "불합격")
    late_waits(monkeypatch, .1)
    shown, words, info, told = at_the_deadline(tmp_path, server, inspect, disk, "reject", before)
    [(key, answer)] = answers(server)
    assert shown == {1: [(2, 0)]} and words[5:13] == gateway.decision_words(answer), (shown, words)
    assert (info["lastResult"], info["lastError"], info["parts"], info["late"]) == (2, 0, 1, 0), info
    assert [(m["partId"], m["verdict"], m["decisionId"]) for m in told] == [("1", "불합격", answer)], told
    [(token, verdict, decision)] = on_record(tmp_path)
    assert (token, verdict, decision["decision_id"]) == (key, "불합격", answer)


@pytest.mark.parametrize("before", [.5, 1.25])
def test_a_pass_the_disk_has_not_taken_by_the_deadline_is_a_recheck_for_the_plc(
        tmp_path, server, inspector, proven, monkeypatch, before):
    """The difference between the two verdicts: nobody can show later that this part passed, so the PLC never reads it."""
    inspect = inspector()
    disk = SlowDisk(monkeypatch, inspect, "합격")
    shown, words, info, told = at_the_deadline(tmp_path, server, inspect, disk, "pass", before)
    assert server.records[0]["verdict"] == "합격"
    assert shown == {1: [(3, 3)]} and (words[2], words[4]) == (3, 3) and (info["lastResult"], info["late"]) == (3, 1), (shown, info)
    assert [m["verdict"] for m in told] == ["재검"], told


@pytest.mark.parametrize("second", [False, True], ids=["one photo", "a second one"])
def test_the_inspection_that_still_waits_for_the_disk_changes_nothing_after_the_deadline(
        tmp_path, server, inspector, proven, monkeypatch, second):
    """Its part is finished and the next one is on: no second record, none of its words in the next part, and the disk
    gets the reject as the PLC read it, with the second photo that only the last check found."""
    inspect = inspector()
    disk = SlowDisk(monkeypatch, inspect, "불합격")
    late_waits(monkeypatch, .6)

    async def then(link, spool, armed, health):
        if second:
            await until(lambda: inspect.receipts.newest.rejected)
            spool.ambiguous(armed)
        await until(lambda: health.data["parts"] == 1)
        assert (link.words[2], link.words[4]) == (2, 0)
        server.mode = "ok"
        link.take()
        link.seq = 0
        await asyncio.sleep(.3)
        assert link.words[15] == 2      # no "waiting", and so no next part, before the disk has the reject
        disk.free.set()
        await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
        link.seq = 2
        await until(lambda: link.words[:2] == [2, 1])
        await asyncio.sleep(1.4)        # the thread of part 1 comes back in this time
        assert not inspect.apart.working - {spool.armed().token}
        assert spool.deliver(spool.armed(), frame(2, "pass"))
        await until(lambda: health.data["parts"] == 2)
        link.take()                     # a pass is told when the PLC has taken it
        await until(lambda: health.data["lastReceived"] == 1)
        await asyncio.sleep(.3)
    shown, words, info, told = at_the_deadline(tmp_path, server, inspect, disk, "reject", .9, then)
    first, next_one = answers(server)
    assert shown == {1: [(2, 0)], 2: [(1, 0)]} and words[5:13] == gateway.decision_words(next_one[1]), shown
    assert [(m["partId"], m["verdict"], m["decisionId"]) for m in told] == [
        ("1", "불합격", first[1]), ("2", "합격", next_one[1])], told
    kept = on_record(tmp_path)
    assert [(token, verdict, decision["decision_id"]) for token, verdict, decision in kept] == [
        (first[0], "불합격", first[1]), (next_one[0], "합격", next_one[1])], kept
    assert ("second_frame" in kept[0][2]["reasons"]) == ("second_frame" in told[0]["reasons"]) == second, (kept, told)


@pytest.mark.parametrize("want", ["reject", "review", "pass"])
def test_an_inspection_that_ends_after_its_part_leaves_the_record_as_the_line_was_told(
        tmp_path, server, inspector, proven, monkeypatch, want):
    """The server has answered. The thread stands from its look at the markers until the part is closed. The second photo
    of the reject comes meanwhile: only the last check of the PLC cycle finds it."""
    inspect = inspector()
    disk, look, looked = SlowDisk(monkeypatch, inspect, "none"), inspect._marked, threading.Event()

    def stands(part, *answer):
        found, end = look(part, *answer), time.monotonic() + 10
        looked.set()
        while not part.released and time.monotonic() < end:
            time.sleep(.01)
        time.sleep(.2)
        return found
    monkeypatch.setattr(inspect, "_marked", stands)

    async def then(link, spool, armed, health):
        await until(looked.is_set)
        if want == "reject":
            spool.ambiguous(armed)
        await until(lambda: health.data["parts"] == 1)
        await until(lambda: not inspect.apart.working)   # the thread is back
        await asyncio.sleep(.5)
    shown, _, info, told = at_the_deadline(tmp_path, server, inspect, disk, want, .9, then)
    [(token, verdict, decision)] = on_record(tmp_path)
    [message] = told
    assert shown == {1: [(2, 0) if want == "reject" else (3, 3)]} and info["parts"] == 1, (shown, info)
    assert message["verdict"] == verdict == ("불합격" if want == "reject" else "재검"), (message, verdict, decision)
    assert message["reasons"] == decision["reasons"], (message, decision)
    assert decision["reasons"][0] == ("second_frame" if want == "reject" else "deadline"), decision


def test_a_pass_that_is_taken_back_after_its_part_was_closed_is_a_recheck_on_record_too(
        tmp_path, server, inspector, proven, monkeypatch):
    """The PLC does not take it before the deadline. That comes from the line, not from an inspection that ends late."""
    inspect = inspector()

    async def then(link, spool, armed, health):
        await until(lambda: health.data["lastError"] == 3)
        assert health.data["parts"] == 1
        await asyncio.sleep(.5)
    shown, _, _, told = at_the_deadline(tmp_path, server, inspect, SlowDisk(monkeypatch, inspect, "none"), "pass", .9, then)
    [(_, verdict, decision)] = on_record(tmp_path)
    assert shown == {1: [(1, 0), (3, 3)]} and [m["verdict"] for m in told] == ["재검"], (shown, told)
    assert (verdict, decision["reasons"]) == ("재검", ["deadline"]), decision


def test_the_photo_of_a_reject_that_is_not_on_disk_stays_until_a_process_can_record_it(tmp_path, server, inspector, monkeypatch):
    """The disk takes no writes until after the deadline. The reject stands in this process only, so its photo may not
    count as dealt with: the next process asks with the same key and puts the reject on record."""
    monkeypatch.setattr(gateway, "RECORD", .1)
    inspect = inspector()
    part = gateway.Part(4, "aaaaaaaa-1-4", time.monotonic() + .4, (4, 1, 1))
    assert inspect.receipts.register(part).wait(5)
    inspect.arm(part)
    assert collector.Spool(tmp_path).deliver(collector.Spool(tmp_path).armed(), frame(4))
    monkeypatch.setattr(inspect.receipts, "_record", lambda results: (_ for _ in ()).throw(sqlite3.OperationalError("full")))
    assert inspect(part).verdict == "불합격"
    inspect.apart.stop.set()
    assert not (tmp_path / "inspected").exists() and [path.name for path in (tmp_path / "unattributed").iterdir()] == [
        with_run("aaaaaaaa-1-4.jpg", "production")]
    inspect = inspector()
    wait(lambda: inspect.receipts.find("aaaaaaaa-1-4").rejected)
    assert {r["key"] for r in server.records} == {"aaaaaaaa-1-4"} and len({r["decision"] for r in server.records}) == 1


def test_a_photo_the_full_disk_kept_from_being_put_aside_is_inspected_without_another_part(tmp_path, server, inspector, monkeypatch):
    """The closing of the part fails, and no other part comes: the photo may not lie where nobody looks."""
    inspect = inspector()
    part = gateway.Part(4, "aaaaaaaa-1-4", time.monotonic() + .3)
    inspect.arm(part)
    assert collector.Spool(tmp_path).deliver(collector.Spool(tmp_path).armed(), frame(4))
    monkeypatch.setattr(inspect.frames, "take", lambda part: (_ for _ in ()).throw(PermissionError("marker not readable")))
    with pytest.raises(PermissionError):
        inspect(part)
    publish, full = inspect.frames._publish, [True]

    def refusing(payload):
        if full[0]:
            raise OSError("no space left on device")
        publish(payload)

    monkeypatch.setattr(inspect.frames, "_publish", refusing)
    with pytest.raises(OSError):
        inspect.close(part)
    time.sleep(.1)
    assert (tmp_path / "aaaaaaaa-1-4.jpg").exists() and not server.records
    full[0] = False
    wait(lambda: server.records)
    assert [(r["key"], r["part"], r["verdict"]) for r in server.records] == [("aaaaaaaa-1-4", "4", "불합격")]
    assert collector.Spool(tmp_path).armed() is None


def test_a_crash_while_the_server_judges_leaves_the_photo_for_the_next_run(tmp_path, server, inspector):
    """Nothing is left of the process but its files. One photo is of a part on record; of the other one nobody
    knows more than its name, so it is not even known in which run it was written."""
    before = gateway.Receipts(tmp_path)
    assert before.register(gateway.Part(8, "aaaaaaaa-3-8", 0, (8, 1, 3))).wait(5)
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "aaaaaaaa-3-8.jpg").write_bytes(frame(8))
    (tmp_path / "taken" / "bbbbbbbb-1-9.jpg").write_bytes(frame(9))
    inspect = inspector()
    wait(lambda: server.records)
    wait(lambda: inspect.waiting()["unattributed"] == 0)
    assert [(r["key"], r["frame_part"]) for r in server.records] == [("aaaaaaaa-3-8", "8")]
    assert [path.name for path in (tmp_path / "held").iterdir()] == ["bbbbbbbb-1-9.jpg"]


def test_a_part_is_one_request_and_a_photo_the_server_refuses_for_it_is_inspected_apart(tmp_path, quick):
    """The server has the answer for the part, for another photo: this one cannot be told to be of it."""
    server = Answers(409, "idempotency_conflict")
    inspect = gateway.Inspector(server, gateway.SpoolFrames(tmp_path))
    inspect.receipts.register(gateway.Part(8, "aaaaaaaa-3-8", 0, (8, 1, 3)))
    lay(tmp_path, "aaaaaaaa-3-8.jpg", frame(8))
    inspect.apart.once()
    server.status = 200
    inspect.apart.once()
    data = "apart-" + hashlib.sha256(b"extra-aaaaaaaa-3-8.jpg\0" + frame(8)).hexdigest()
    assert [key for key, _ in server.asked] == ["aaaaaaaa-3-8", data]
    assert inspect.unattributed_rejects()[0][:2] == (8, "extra-aaaaaaaa-3-8")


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
    assert passes.waiting() + len(passes.aside) == 40 and len(asked) <= (time.monotonic() - began) / .2 + 1
    wait(lambda: len(list((tmp_path / "undelivered").glob("*.json"))) == 40, 30)
    answer["status"] = 200
    wait(lambda: not passes.waiting(), 30)   # the time between two calls has grown until now
    assert list(passes.aside) == ["part-0"] and asked.count("part-0") == 1   # 409: put aside, not asked again


def test_a_pass_the_plc_took_is_not_reported_and_one_left_open_by_a_crash_is(tmp_path, server):
    client = Client(server.url, "fixture", retries=0)
    server.old = True
    first = gateway.Undelivered(tmp_path, client.not_delivered)
    for part in (1, 2):
        decision = client.inspect_bytes(frame(part, "pass"), "1.jpg", request_id=f"run-1-{part}", part_id=str(part))
        first.hold(f"run-1-{part}", decision.decision_id)
    first.settled("run-1-1")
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


# ------------------------------------------------------------------ what the server refuses


class Answers:
    """A server that answers every request with `status` (and `code`), and counts them."""

    def __init__(self, status=422, code=None):
        self.status, self.code, self.asked, self.reported = status, code, [], []

    def inspect_bytes(self, data, name, *, request_id, part_id=None, **_):
        self.asked.append((request_id, data))
        if self.status == 200:
            return replace(passed(1), verdict="불합격", decision_id=hashlib.md5(data).hexdigest(), part_id=part_id)
        reason = f"http_{self.status}" if self.status < 429 else "server_unavailable"
        return replace(Decision.review(reason), refusal=self.code)

    def not_delivered(self, token, decision_id, reason):
        self.reported.append(token)
        return self.status


@pytest.fixture
def quick(monkeypatch):
    for name, value in (("LOOK", .01), ("RETRY", .02), ("PACE", .005)):
        monkeypatch.setattr(gateway.Unattributed, name, value)
    for name, value in (("LOOK", .01), ("RETRY", .02)):
        monkeypatch.setattr(gateway.Undelivered, name, value)


@pytest.fixture
def run(tmp_path, quick):
    made = []

    def start(client):
        made.append(gateway.Inspector(client, gateway.SpoolFrames(tmp_path)))
        made[-1].startup()
        return made[-1]

    yield start
    for item in made:
        item.apart.stop.set()


def lay(folder, name, data, run="production"):
    (folder / "unattributed").mkdir(exist_ok=True)
    waiting(folder, name, run).write_bytes(data)


def waiting(folder, name, run="production"):
    return folder / "unattributed" / with_run(name, run)


@pytest.mark.parametrize("name", ["상부 12.jpg", "카메라 " + "가" * 55 + " 7.jpg", "a b" * 60 + ".jpg"])
def test_any_file_name_gives_a_key_the_server_takes(tmp_path, run, name):
    server = Answers(200)
    lay(tmp_path, name, frame(1))
    inspect = run(server)
    wait(lambda: server.asked)
    assert re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", server.asked[0][0])
    wait(lambda: (tmp_path / "inspected" / name).exists())
    assert inspect.unattributed_rejects()[0][1] == name[:-4]


def test_a_photo_named_as_long_as_a_folder_can_hold_stops_nothing(tmp_path, quick):
    """Put aside it would get a prefix and no longer fit: the gateway would not start, nor close the part."""
    template = str(tmp_path / ("가" * 80 + "{trigger}.jpg"))
    first = gateway.TemplateFrames(template, 5).path(12)
    first.write_bytes(frame(1))
    gateway.Unattributed(tmp_path, object()).separate()   # the production gateway that ran before
    server = Answers(200)
    inspect = gateway.Inspector(server, gateway.TemplateFrames(template, 5))
    inspect.startup()
    try:
        wait(lambda: server.asked)
        assert server.asked[0][1] == frame(1)
        first.write_bytes(frame(2))
        inspect.discard(12)
        wait(lambda: len(server.asked) == 2)
        wait(lambda: len(list((tmp_path / "inspected").iterdir())) == 2)
        # In bytes, as Linux counts them; macOS counts characters.
        assert all(len(os.fsencode(path.name)) <= 255 for path in (tmp_path / "inspected").iterdir())
    finally:
        inspect.apart.stop.set()


def test_a_new_photo_under_a_used_name_never_gets_the_earlier_answer(tmp_path, run):
    server = Answers(200)
    inspect = run(server)
    for part in (1, 2):
        lay(tmp_path, "cam 1.jpg", frame(part))
        wait(lambda: len(server.asked) == part and inspect.waiting()["unattributed"] == 0)
    assert len({key for key, _ in server.asked}) == 2
    assert [data for _, data in server.asked] == [frame(1), frame(2)]


def test_a_waiting_photo_is_never_overwritten_by_one_of_the_same_name(tmp_path):
    frames = gateway.SpoolFrames(tmp_path)
    lay(tmp_path, "run-1-1.jpg", frame(1))
    (tmp_path / "run-1-1.jpg").write_bytes(frame(2))
    (tmp_path / "run-1-1.source").write_text('{"run": "production"}', encoding="utf-8")
    frames.startup()
    assert {path.read_bytes() for path in (tmp_path / "unattributed").iterdir()} == {frame(1), frame(2)}


@pytest.mark.parametrize("status,code", [(409, "idempotency_conflict"), (422, None), (413, "too_large"), (400, None)])
def test_a_refused_photo_is_put_aside_counted_and_sent_again_by_hand(tmp_path, run, status, code):
    server = Answers(status, code)
    lay(tmp_path, "a 1.jpg", frame(1))
    inspect = run(server)
    wait(lambda: inspect.waiting()["refusedPhotos"] == 1 and inspect.waiting()["unattributed"] == 0)
    time.sleep(.2)   # and nothing is sent again
    shown = inspect.waiting()
    assert len(server.asked) == 1 and shown["unattributed"] == 0 and shown["sendingStopped"] is None
    assert shown["refusedReason"] == " ".join(filter(None, (f"http_{status}", code)))
    assert waiting(tmp_path, "a 1.jpg").read_bytes() == frame(1)
    # The next run knows it, and another photo is not held up.
    inspect.apart.stop.set()
    server = Answers(200)
    lay(tmp_path, "b 1.jpg", frame(2))
    inspect = run(server)
    wait(lambda: server.asked)
    time.sleep(.1)
    assert [data for _, data in server.asked] == [frame(2)] and inspect.waiting()["refusedPhotos"] == 1
    assert refusals.send_again(tmp_path) == 1
    wait(lambda: len(server.asked) == 2)
    assert server.asked[1][1] == frame(1)
    wait(lambda: inspect.waiting()["refusedPhotos"] == 0 and not list((tmp_path / "unattributed").iterdir()))


def test_a_refused_photo_that_is_replaced_or_removed_is_forgotten(tmp_path, run):
    server = Answers(422)
    lay(tmp_path, "a.jpg", frame(1))
    inspect = run(server)
    wait(lambda: inspect.waiting()["refusedPhotos"] == 1)
    server.status = 200
    lay(tmp_path, "a.jpg", frame(2) + b"longer")
    wait(lambda: len(server.asked) == 2)
    wait(lambda: inspect.waiting()["refusedPhotos"] == 0)


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_key_stops_the_sending_and_moves_no_photo(tmp_path, run, status):
    server = Answers(status)
    for number in range(5):
        lay(tmp_path, f"{number}.jpg", frame(number))
    inspect = run(server)
    wait(lambda: inspect.waiting()["sendingStopped"] == f"http_{status}")
    inspect.undelivered.hold("run-1-1", "0" * 32)
    inspect.undelivered.refused("run-1-1", "restart")
    time.sleep(.2)
    shown = inspect.waiting()
    assert len(server.asked) == 1 and not server.reported
    assert (shown["unattributed"], shown["undelivered"], shown["refusedPhotos"], shown["refusedReports"]) == (5, 1, 0, 0)
    assert len(list((tmp_path / "unattributed").iterdir())) == 5 and not (tmp_path / "refused").exists()
    # A part of the line is answered again: the key is good.
    server.status = 200
    part = gateway.Part(9, "run-1-9", time.monotonic() + 2)
    inspect.arm(part)
    (tmp_path / "run-1-9.jpg").write_bytes(frame(9))
    inspect(part)
    inspect.close(part)
    wait(lambda: inspect.waiting()["unattributed"] == 0 and server.reported)


def test_a_part_whose_key_is_refused_gets_no_pass_and_says_so_at_once(tmp_path, quick):
    inspect = gateway.Inspector(Answers(401), gateway.SpoolFrames(tmp_path))   # nothing is sent apart yet
    part = gateway.Part(9, "run-1-9", time.monotonic() + 2)
    inspect.arm(part)
    (tmp_path / "run-1-9.jpg").write_bytes(frame(9, "pass"))
    decision = inspect(part)
    assert decision.verdict == "재검" and inspect.waiting()["sendingStopped"] == "http_401"
    assert waiting(tmp_path, "run-1-9.jpg").exists()


def test_a_state_of_the_project_puts_no_photo_aside(tmp_path, run):
    server = Answers(409, "model_not_designated")
    lay(tmp_path, "a.jpg", frame(1))
    inspect = run(server)
    wait(lambda: len(server.asked) >= 2)
    assert inspect.waiting()["refusedPhotos"] == 0 and inspect.waiting()["sendingDelayed"] == "http_409"
    server.status = 200
    wait(lambda: inspect.waiting()["unattributed"] == 0)


@pytest.mark.parametrize("status", [409, 422])
def test_a_refused_report_is_put_aside_and_sent_again_by_hand(tmp_path, quick, status):
    server = Answers(status)
    passes = gateway.Undelivered(tmp_path, server.not_delivered)
    passes.hold("run-1-1", "0" * 32)
    passes.refused("run-1-1", "restart")
    wait(lambda: passes.refusals.summary()["refusedReports"] == 1 and not passes.waiting())
    time.sleep(.15)   # and nothing is sent again
    assert server.reported == ["run-1-1"] and not passes.waiting()
    again = gateway.Undelivered(tmp_path, server.not_delivered)   # the next run
    again.startup()
    wait(lambda: not again.waiting())
    time.sleep(.15)
    assert server.reported == ["run-1-1"] and not again.waiting()
    server.status = 200
    refusals.send_again(tmp_path)
    wait(lambda: not list((tmp_path / "undelivered").iterdir()))
    assert set(server.reported[1:]) == {"run-1-1"}


def test_photos_of_production_and_of_a_commissioning_run_never_mix(tmp_path, quick, monkeypatch):
    """The server records a request of a run apart: a production reject would be lost there, a trial photo would
    stand among the parts."""
    sent = []

    def restart(commissioning, status=200):
        server = Answers(status)
        server.commissioning = commissioning
        inspect = gateway.Inspector(server, gateway.SpoolFrames(tmp_path))
        inspect.startup()
        try:
            if status == 200:
                wait(lambda: inspect.waiting()["unattributed"] == 0)
            time.sleep(.1)
        finally:
            inspect.apart.stop.set()
            time.sleep(.05)
        if status == 200:
            sent.extend((commissioning, data) for _, data in server.asked)

    run, other = "a" * 16, "b" * 16
    lay(tmp_path, "line 1.jpg", frame(1))             # waits while the server is away
    (tmp_path / "x-1-2.jpg").write_bytes(frame(2))    # left by the production gateway
    (tmp_path / "x-1-2.source").write_text('{"run": "production"}', encoding="utf-8")
    lay(tmp_path, "unknown.jpg", frame(7), None)      # nobody can say in which run it was written: never sent
    restart(None, 503)
    restart(run, 503)
    lay(tmp_path, "trial.jpg", frame(3), run)
    restart(run)                                      # the restart trial of the same run: its photo is still wanted
    assert sent == [(run, frame(3))]
    lay(tmp_path, "trial.jpg", frame(4), run)
    restart(other)                                    # another run, then production: not the photo of the first one
    lay(tmp_path, "line 1.jpg", frame(5), other)
    restart(None)
    assert sorted(sent[1:], key=lambda entry: entry[1]) == [(None, frame(1)), (None, frame(2))]
    assert {path.read_bytes() for path in (tmp_path / "inspected").iterdir()} == {frame(n) for n in range(1, 6)}
    # Interrupted after the photos were sorted and before the mode was noted: nothing is given up.
    lay(tmp_path, "line 6.jpg", frame(6))
    monkeypatch.setattr(gateway, "replace_file", lambda source, target, real=gateway.replace_file: (
        (_ for _ in ()).throw(OSError("stopped")) if str(target).endswith("commissioning.json") else real(source, target)))
    with pytest.raises(OSError, match="stopped"):
        restart(run)
    monkeypatch.undo()
    monkeypatch.setattr(gateway.Unattributed, "LOOK", .01)
    restart(None)
    assert sent[-1] == (None, frame(6)) and [path.read_bytes() for path in (tmp_path / "held").iterdir()] == [frame(7)]




@pytest.mark.parametrize("beside", [None, "{", '{"token": "run-1-1"}', '{"run": "yesterday"}'], ids=["missing", "damaged", "no run", "no such run"])
@pytest.mark.parametrize("now", [None, "a" * 16], ids=["production", "trial"])
def test_a_photo_whose_run_cannot_be_read_waits_for_a_person(tmp_path, quick, now, beside):
    """A collector delivered it to an earlier gateway. Neither the present run nor production is guessed."""
    (tmp_path / "run-1-1.jpg").write_bytes(frame(1))
    if beside:
        (tmp_path / "run-1-1.source").write_text(beside, encoding="utf-8")
    server = Answers()
    server.commissioning = now
    inspect = gateway.Inspector(server, gateway.SpoolFrames(tmp_path))
    inspect.frames.startup()
    inspect.apart.left_over()
    inspect.apart.once()
    assert not server.asked and [path.name for path in (tmp_path / "held").iterdir()] == ["run-1-1.jpg"]


@pytest.mark.parametrize("before,sent", [("production", True), ("a" * 16, False), (None, False)])
def test_photos_the_camera_software_left_belong_to_the_run_before(tmp_path, quick, before, sent):
    """They cannot say it themselves. Without the word of the gateway before, or after a commissioning run, they are
    not photos of production."""
    if before:
        gateway.Unattributed(tmp_path, SimpleNamespace(commissioning=None if before == "production" else before)).separate()
    (tmp_path / "12.jpg").write_bytes(frame(12))
    inspect = gateway.Inspector(Answers(200), gateway.TemplateFrames(str(tmp_path / "{trigger}.jpg"), 5))
    inspect.startup()
    place = tmp_path / ("inspected" if before else "held")
    try:
        wait(lambda: place.is_dir() and len(list(place.iterdir())) == 1)
        time.sleep(.2)   # and nothing more is sent
        assert len(inspect.client.asked) == sent
        assert len(list(place.iterdir())) == 1
    finally:
        inspect.apart.stop.set()


def test_photos_that_fail_leave_the_requests_of_the_minute_to_the_parts(tmp_path, monkeypatch):
    """120 requests a minute for the key. Before, every waiting photo was sent in every round."""
    now, pauses = [0.0], []

    class Clock:
        """The pauses of the sending thread, without waiting."""
        def __init__(self, end):
            self.end = end

        def wait(self, seconds):
            pauses.append(seconds)
            now[0] += seconds
            return self.is_set()

        def is_set(self):
            return now[0] >= self.end

    for number in range(200):
        lay(tmp_path, f"{number:03}.jpg", frame(number))
    for status, most in ((503, 5), (200, 21)):
        now[0], server = 0.0, Answers(status)
        apart = gateway.Unattributed(tmp_path, server)
        apart.stop = Clock(60)
        apart._run()
        assert 3 <= len(server.asked) <= most, (status, len(server.asked))
        if status == 503:   # another photo each time: one that always fails holds up nobody
            assert len({key for key, _ in server.asked}) == len(server.asked)
