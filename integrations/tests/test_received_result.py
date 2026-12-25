"""Command words 7 and 8 (handshake.py, receipts.py): what the PLC says it took is compared, stored and never guessed.

The specification is finding D1 of docs/rebuild/crosscheck-line-pass-design-2026-12-22.md and its rows 20 to 22. No pass
goes out in this release: where a test needs one, ``passed`` stands in for the evidence no camera gives.
"""
import asyncio
from dataclasses import replace
import gc
import json
import re
import sqlite3
import threading
import time

import pytest

import doctor
import gateway
from handshake import NONE, RESULT_TAKEN, Command, Reader
from linesim import MODES, InferenceStub, free_port, plc_end
from modu_line import Client
import mqtt_output
import receipts
from receipts import Receipts
from test_handshake import serving, stop
from test_review_claude_line_2026_12_22 import MANUAL, ManualLadder
from test_review_mqtt_code_2026_12_19 import Link, config, cycle, passed, rows, settings, until

REJECT, RECHECK = "불합격", "재검"


def wait(predicate, seconds=8):
    end = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < end, "did not happen"
        time.sleep(.01)


class Inspect:
    """An inspector with a receipts file, as gateway.Inspector has: `verdicts` by part number, a recheck otherwise."""

    def __init__(self, folder, verdicts=None, report=None, run=None, seconds=0):
        self.verdicts, self.seconds = verdicts or {}, seconds
        self.receipts = Receipts(folder, report, run)
        self.receipts.startup()
        self.asked, self.settled_, self.refused_ = [], [], []

    def __call__(self, part):
        self.asked.append(part.key)
        time.sleep(self.seconds)
        return replace(passed(part.seq), verdict=self.verdicts.get(part.seq, RECHECK))

    def settled(self, part):
        self.settled_.append(part.token)

    def refused(self, part, reason):
        self.refused_.append((part.token, reason))


class Holding(Link):
    """A PLC that holds what it took until "waiting" carries its own occurrence (word 14), and checks on every frame that
    this occurrence stands in "waiting" only when what it took of it is on disk."""

    folder = given = None

    async def read(self):
        self.given = await super().read()
        return self.given

    async def write(self, words):
        await super().write(words)
        if words[15] == 0 and words[14] and words[16] == words[17]:
            assert [self.given[0], *self.given[2:4], self.given[7]] in [
                [row["part"], row["session"], row["occurrence"], row["received"]] for row in table(self.folder)], words

    @property
    def released(self):
        return self.words[13:16] == [self.session, self.occurrence, 0] and self.occurrence > 0


def table(folder):
    db = sqlite3.connect(folder / receipts.FILE)
    db.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in db.execute("select * from parts order by id")]
    finally:
        db.close()


# ------------------------------------------------------------------ the comparison


@pytest.mark.parametrize("written,received,kind", [
    ([], 1, "as_pass"), ([3], 1, "as_pass"), ([2], 1, "as_pass"), ([3, 2], 1, "as_pass"),
    ([], 2, "other"), ([3], 2, "other"), ([2], 2, None), ([3, 2], 2, None),
    ([], 3, None), ([3], 3, None), ([2], 3, None), ([3, 2], 3, None),
    ([1, 3], 1, None), ([1, 3], 3, None), ([1, 3], 2, "other")])   # the last three: a later release
def test_what_the_plc_may_have_chosen(written, received, kind):
    assert receipts.kind(written, received) == kind


@pytest.mark.parametrize("verdict,received,kind", [
    (REJECT, 1, "as_pass"), (RECHECK, 1, "as_pass"), (RECHECK, 2, "other"), (REJECT, 2, None), (RECHECK, 3, None)])
def test_a_wrong_received_result_is_kept_and_the_answers_go_on(tmp_path, verdict, received, kind):
    inspect, health = Inspect(tmp_path, {7: verdict, 8: REJECT}), gateway.Health(None, "modbus-server")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, health=health)
        try:
            await cycle(link, 7)
            session, occurrence, written = link.session, link.occurrence, link.words[2]
            link.take(received)
            await until(lambda: health.data["lastReceived"] == received)
            await cycle(link, 8)
            assert link.words[2] == 2   # the next reject still goes out
            return session, occurrence, written
        finally:
            await stop(task)

    session, occurrence, written = asyncio.run(run())
    first = table(tmp_path)[0]
    assert (first["part"], first["session"], first["occurrence"], first["written"], first["received"], first["kind"]) == (
        7, session, occurrence, f"[{written}]", received, kind)
    assert (inspect.receipts.different, inspect.receipts.as_pass) == (kind is not None, kind == "as_pass")
    assert not inspect.refused_ or {r for _, r in inspect.refused_} == {"plc_not_accepted"}


def test_the_manager_is_told_once_per_kind_until_somebody_acknowledges(tmp_path, monkeypatch):
    monkeypatch.setattr(Receipts, "REPORT", .02)
    status, told = [404], []

    def report(message):
        told.append(message)
        return status[0]

    store = Receipts(tmp_path, report)
    store.startup()

    def part(number, received, run=None):
        target = gateway.Part(number, f"t-{number}", 0, (number, 1, number))
        target.written = [3]
        store.end(target, received)
        wait(store.stored)

    part(1, 2)
    wait(lambda: len(told) >= 3)   # a server that does not know the call is asked again
    status[0] = 200
    wait(lambda: any(row["reported"] for row in table(tmp_path)))
    told.clear()
    part(2, 2)
    part(3, 1)                     # the dangerous kind is told although the other one is open
    part(4, 1)
    wait(lambda: told)
    time.sleep(.2)
    [message] = told
    assert message["message"] == ("PLC가 불합격 또는 재검으로 보낸 부품 3을(를) 합격으로 처리했습니다. 해당 부품을 찾아 확인하고 PLC 프로그램과 "
                                  "배선을 점검하십시오.")
    assert {k: message[k] for k in ("requestKey", "part", "session", "occurrence", "written", "received", "kind")} == dict(
        requestKey="t-3", part=3, session=1, occurrence=3, written=[3], received=1, kind="as_pass")
    assert receipts.differences(tmp_path) == dict(count=4, told=True, passed=[4, 3], last=message["message"].replace("부품 3을", "부품 4을"))
    assert receipts.acknowledge(tmp_path) == 4 and receipts.differences(tmp_path)["count"] == 0
    part(5, 2)
    wait(lambda: len(told) == 2)
    assert told[1]["part"] == 5 and told[1]["message"] == ("PLC가 받은 결과(2)가 보낸 결과(3)와 다릅니다. PLC 프로그램과 배선을 "
                                                             "점검하십시오.")


def test_a_commissioning_run_tells_nobody(tmp_path):
    told = []
    inspect = Inspect(tmp_path, report=lambda message: told.append(message) or 200, run="0" * 16)
    target = gateway.Part(1, "t", 0, (1, 1, 1))
    assert inspect.receipts.end(target, 1) == "as_pass"
    wait(inspect.receipts.stored)
    time.sleep(.1)
    assert not told and receipts.differences(tmp_path)["count"] == 0 and table(tmp_path)[0]["run"] == "0" * 16


def test_the_report_reaches_the_server_with_the_line_key(tmp_path):
    stub = InferenceStub().start()
    stub.differences = []
    try:
        inspector = gateway.Inspector(Client(stub.url, "fixture"), gateway.SpoolFrames(tmp_path))
        inspector.receipts.startup()
        inspector.receipts.end(gateway.Part(9, "token", 0, (9, 4, 5)), 1)
        wait(lambda: stub.differences)
        assert (stub.differences[0]["part"], stub.differences[0]["kind"]) == (9, "as_pass")
        with pytest.raises(ValueError):
            Client(stub.url, "fixture").received_different({"part": 1})
    finally:
        stub.stop()


# ------------------------------------------------------------------ row 20: seen late, or in another session


@pytest.mark.parametrize("after", ["deadline", "heartbeat"])
@pytest.mark.parametrize("received", [1, 3])
def test_what_was_taken_before_the_deadline_is_read_after_it(tmp_path, received, after):
    """The gateway has withdrawn the pass and shows a recheck when phase 3 becomes visible."""
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "modbus-server")
    inspect = Inspect(tmp_path, {1: "합격"})

    class Late(Link):
        hidden = None   # the words the gateway goes on reading

        async def read(self):
            words = await super().read()
            return words if self.hidden is None else (*self.hidden[:1], self.hidden[1] if after == "heartbeat" else words[1],
                                                      *self.hidden[2:])

    async def run():
        link = Late()
        task = await serving(tmp_path, link, inspect, box=box, health=health, deadline=2 if after == "deadline" else 4)
        try:
            await cycle(link, 1)
            assert link.words[2] == 1
            link.hidden = await Link.read(link)
            link.take(received)
            await until(lambda: link.words[2] == 3 and rows(box))   # recheck, for the line and for the MES
            assert health.data["passes"] == 0 and health.data["lastReceived"] is None and not inspect.refused_
            link.hidden = None
            await until(lambda: health.data["lastReceived"] == received)
            await until(lambda: len(rows(box)) == (2 if received == 1 else 1))
            await until(inspect.receipts.stored)
        finally:
            await stop(task)

    asyncio.run(run())
    messages = [m["verdict"] for _, m in rows(box)]
    if received == 1:
        assert len(inspect.settled_) == 1 and not inspect.refused_ and messages[-1] == "합격"
        assert (health.data["passes"], health.data["rechecks"], health.data["late"]) == (1, 0, 0)
    else:
        assert [r for _, r in inspect.refused_] == ["deadline_passed" if after == "deadline" else "plc_not_accepted"]
        assert not inspect.settled_ and "합격" not in messages and health.data["passes"] == 0
    assert table(tmp_path)[0]["kind"] is None   # one and three were both possible


def test_a_new_session_reports_nothing_and_an_earlier_reply_stays(tmp_path):
    inspect, health = Inspect(tmp_path, {1: "합격", 2: "합격"}), gateway.Health(None, "modbus-server")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        try:
            await cycle(link, 1)
            link.take()
            await until(lambda: health.data["lastReceived"] == 1)
            await cycle(link, 2)
            link.session, link.occurrence, link.seq = link.session + 1000, 0, 0   # taken or not: the PLC no longer knows
            await until(lambda: health.data["receivedUnknown"] == 1)
            await until(inspect.receipts.stored)   # counted at once, on disk a moment later
        finally:
            await stop(task)

    asyncio.run(run())
    first, second = table(tmp_path)
    assert (first["received"], first["unknown"]) == (1, None)
    assert (second["received"], second["unknown"]) == (None, "plc_restart") and not inspect.refused_


def test_a_stored_reply_is_never_replaced(tmp_path):
    store = Receipts(tmp_path)
    part = gateway.Part(1, "t", 0, (1, 1, 1))
    for received, unknown in ((2, None), (None, "restart"), (3, None)):
        part.written = [2]
        store.end(part, received, unknown)
    store.show(part)
    wait(lambda: store.stored() and store.writer is None)
    [row] = table(tmp_path)
    assert (row["received"], row["unknown"]) == (2, None)


# ------------------------------------------------------------------ everything that is no evidence


@pytest.mark.parametrize("change,why", [
    (dict(phase=0), "step_0"), (dict(received=0), "value_0"), (dict(received=4), "value_4"), (dict(seq=2), "other_number"),
    (dict(occurrence=9), "next_part"), (dict(session=9999), "plc_restart"), (dict(program=2), "program_changed")])
def test_everything_else_is_unknown(tmp_path, change, why):
    """The part has one row, and that says unknown. Where the PLC's words name another occurrence or program, they are a
    result it holds that belongs to no open part: the gateway stores it as a row of its own before it lets the PLC go
    on (manual, 6.2), with what the PLC says and nothing of the part."""
    inspect, health = Inspect(tmp_path, {1: "합격"}), gateway.Health(None, "modbus-server")
    held = why in ("next_part", "plc_restart", "program_changed")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        try:
            await cycle(link, 1)
            link.take()
            words = Command(*await Link.read(link))._replace(**change)
            link.command = words._replace(begin=words.begin + 1, complete=words.complete + 1)
            after = 0
            for beat in range(1000):
                link.command = link.command._replace(heartbeat=beat)
                after += bool(health.data["receivedUnknown"])
                if after > 40 and len(table(tmp_path)) == 1 + held:
                    break
                await asyncio.sleep(.005)
            assert health.data["receivedUnknown"] == 1
            await until(inspect.receipts.stored)
            return words
        finally:
            await stop(task)

    words = asyncio.run(run())
    row, *others = table(tmp_path)
    assert (row["received"], row["unknown"]) == (None, why)
    assert [{name: other[name] for name in ("part", "session", "occurrence", "program", "received", "unknown", "decision", "written")}
            for other in others] == [dict(
                part=1, session=words.session, occurrence=words.occurrence, program=words.program, received=1, unknown=None,
                decision=None, written="[1]" if why == "program_changed" else "[]")] * held   # what this occurrence was offered
    assert not others or "-held-" in others[0]["token"]
    assert not inspect.refused_ and len(inspect.settled_) == 1   # no word to the server that it was not delivered


@pytest.mark.parametrize("gone", ["marks", "heartbeat"])
def test_a_change_without_marks_and_a_dead_plc_say_nothing_yet(tmp_path, gone):
    """Neither is phase 0. When the PLC's words are whole again, they are read."""
    inspect, health = Inspect(tmp_path, {1: REJECT}), gateway.Health(None, "modbus-server")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        try:
            await cycle(link, 1)
            words = Command(*await Link.read(link))
            for beat in range(80):
                if gone == "marks":     # phase 0 and received 1, but the marks stand still
                    link.command = words._replace(heartbeat=1000 + beat, phase=0, received=1)
                else:
                    link.command = words
                await asyncio.sleep(.01)
            assert health.data["lastReceived"] is None and health.data["receivedUnknown"] == 0
            link.command = None
            link.take(2)
            link.taken, link.received = link.occurrence, 2
            await until(lambda: health.data["lastReceived"] == 2)
            await until(inspect.receipts.stored)
        finally:
            await stop(task)

    asyncio.run(run())
    assert table(tmp_path)[0]["received"] == 2


# ------------------------------------------------------------------ row 21: the gateway starts again anywhere


@pytest.mark.parametrize("answer", ["합격", REJECT, RECHECK])
@pytest.mark.parametrize("point", ["photographing", "result written", "taken unseen", "read", "stored", "answered"])
def test_a_restart_at_any_point_reads_the_plc_or_leaves_it_open(tmp_path, monkeypatch, point, answer):
    """A new process: nothing is left but the file. The PLC holds phase 3 and what it took until it is told to wait."""
    code = {"합격": 1, REJECT: 2, RECHECK: 3}[answer]
    first = Inspect(tmp_path, {1: answer}, seconds=.4 if point == "photographing" else 0)
    store = first.receipts._store
    if point == "read":   # the process ends between reading the words and storing them
        monkeypatch.setattr(first.receipts, "_store", lambda batch: store([r for r in batch if r[7] is None and r[8] is None]))
    link = Link()

    async def before():
        health = gateway.Health(None, "modbus-server")
        task = await serving(tmp_path, link, first, health=health, deadline=5)
        await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
        link.seq = 1
        await until(lambda: link.words[:2] == [1, 1])
        if point != "photographing":
            await until(lambda: link.words[:3] == [1, 0, code])
        if point in ("read", "stored", "answered"):
            link.take()
            await until(lambda: health.data["lastReceived"] == code)
        if point in ("stored", "answered"):
            await until(first.receipts.stored)
        if point == "answered":
            await until(lambda: link.words[15] == 0)
        await stop(task)

    asyncio.run(before())
    wait(lambda: first.receipts.writer is None)
    if point == "taken unseen":
        link.taken, link.received = link.occurrence, code
    second, health = Inspect(tmp_path), gateway.Health(None, "modbus-server")
    held = 2 if answer == REJECT else 3
    link.words = []

    async def after():
        if point == "taken unseen":
            link.command = [0] * 9     # a gateway that is the server starts with empty words
        task = await serving(tmp_path, link, second, health=health, deadline=5)
        try:
            await asyncio.sleep(.1 if link.command else 0)
            assert not health.data["receivedUnknown"]
            link.command = None
            if point in ("photographing", "result written"):   # still raised: the reject on record, else an unarmed recheck
                await until(lambda: link.words[:3] == [1, 0, held] and link.words[15] == 2)
                link.take()
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            await until(second.receipts.stored)
            await cycle(link, 2)      # the line goes on
        finally:
            await stop(task)

    asyncio.run(after())
    wait(lambda: second.receipts.writer is None)
    row = table(tmp_path)[0]
    taken = held if point in ("photographing", "result written") else code
    assert (row["part"], row["received"], row["unknown"], row["kind"]) == (1, taken, None, None)
    assert len(second.asked) == 1
    if point != "photographing":   # there the PLC was never shown a pass: only then this is known without its word
        assert not any(r == "restart" for _, r in first.refused_ + second.refused_)
    if answer == "합격" and point == "result written":
        assert second.receipts.fate(row["token"]) == "refused" and [t for t, _ in second.refused_][:1] == [row["token"]]


def test_an_open_pass_waits_for_the_plc_and_is_not_reported_at_start(tmp_path):
    """What the server is told about stored passes a run left behind follows the received result."""
    store, told = Receipts(tmp_path), []
    ends = {"never": (None, None), "open": (None, None), "taken": (1, None), "refused": (3, None), "unknown": (None, "step_0")}
    passes = gateway.Undelivered(tmp_path, lambda *_: 200)
    for number, (name, (received, unknown)) in enumerate(ends.items(), 1):
        part = gateway.Part(number, name, 0, (number, 1, number))
        part.written = [3] if name == "never" else [1]
        store.show(part)
        if received or unknown:
            store.end(part, received, unknown)
        passes.hold(name, f"{number:032x}")
    wait(lambda: store.stored() and store.writer is None)
    assert {name: store.fate(name) for name in ends} == {name: name for name in ends}
    again = gateway.Undelivered(tmp_path, lambda token, decision, reason: told.append((token, reason)) or 200)
    again.startup(store.fate)
    wait(lambda: len(told) == 2 and [p.stem for p in (tmp_path / "undelivered").glob("*.json")] == ["open"])
    assert sorted(told) == [("never", "restart"), ("refused", "restart")] and list(again.open) == ["open"]


def test_the_inspector_asks_what_became_of_a_pass_before_it_reports_one(tmp_path):
    """Its own start, with a server client: a pass whose fate the PLC still has to tell is not reported."""
    told = []

    class Server:
        def not_delivered(self, token, decision_id, reason):
            told.append(token)
            return 200

    first = gateway.Inspector(Server(), gateway.SpoolFrames(tmp_path))
    part = gateway.Part(1, "open", 0, (1, 1, 1))
    part.written = [1]
    first.receipts.show(part).result(5)
    for name in ("open", "never"):
        first.undelivered.hold(name, "0" * 32)
    second = gateway.Inspector(Server(), gateway.SpoolFrames(tmp_path))
    second.startup()
    try:
        wait(lambda: told and list(second.undelivered.open) == ["open"])
        time.sleep(.1)
        assert told == ["never"] and list(second.undelivered.open) == ["open"]
    finally:
        second.apart.stop.set()


# ------------------------------------------------------------------ stored before "waiting"


@pytest.mark.parametrize("lost", ["heartbeat", "link", "gateway"])
def test_waiting_carries_the_occurrence_only_when_the_outcome_is_stored(tmp_path, lost):
    """The gateway shows "waiting" for other reasons too. A PLC that took it for "stored" would lose its outcome."""
    answer = RECHECK if lost == "heartbeat" else REJECT   # a reject stays in the status words while the PLC still asks

    class Frozen(Holding):
        frozen, broken = None, False

        async def read(self):
            if self.broken:
                self.broken = False
                raise ConnectionError
            words = await super().read()
            return words if self.frozen is None else (words[0], self.frozen, *words[2:])

    async def run():
        link, memory = Frozen(), {}
        link.folder = tmp_path
        inspect = Inspect(tmp_path, {1: answer})
        task = await serving(tmp_path, link, inspect, memory=memory, deadline=6)
        try:
            await cycle(link, 1)
            if lost == "heartbeat":
                link.frozen = link.beat           # it still asks for the part, only its clock stands
            else:
                link.broken = True
                await asyncio.gather(task, return_exceptions=True)
                if lost == "gateway":
                    await until(lambda: inspect.receipts.writer is None)
                    inspect, memory = Inspect(tmp_path), {}
                link.seq, link.number = 0, 1      # the PLC no longer asks and has not answered yet
                task = await serving(tmp_path, link, inspect, memory=memory, deadline=6)
            await until(lambda: link.words[15] == 0 and link.words[16] == link.words[17] and link.words[13] == link.session)
            assert link.words[14] == 0 and table(tmp_path)[0]["received"] is None
            if lost == "heartbeat":
                await asyncio.sleep(.1)
                assert link.words[14] == 0
                link.give_up()                    # its own timer ends: phase 3 with a recheck
                await until(lambda: link.released)
                assert [row["received"] for row in table(tmp_path)] == [3]
        finally:
            await stop(task)

    asyncio.run(run())


@pytest.mark.parametrize("received,kind", [(1, "as_pass"), (2, None), (3, None)])
@pytest.mark.parametrize("known", ["no file", "ended as unknown", "changed after it was stored"])
def test_a_held_result_without_an_open_part_is_stored_and_released(tmp_path, known, received, kind):
    """Else a PLC that keeps the rule would wait for ever. A stored end is never replaced: this is a row of its own."""
    async def run():
        link, health = Holding(), gateway.Health(None, "modbus-server")
        link.folder = tmp_path
        inspect = Inspect(tmp_path, {1: REJECT, 2: REJECT})
        if known == "no file":
            link.occurrence, link.number, link.taken, link.received = 7, 1, 7, received
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        try:
            if known != "no file":
                await cycle(link, 1)
                link.take(0 if known == "ended as unknown" else 3 if received != 3 else 2)
                if known == "ended as unknown":
                    await until(lambda: health.data["receivedUnknown"] == 1 and link.words[15] == 0)
                    assert link.words[14] == 0 and link.words[4] == gateway.E_SYNC   # no result: it is not released
                else:
                    await until(lambda: link.released)
                link.received = received
            await until(lambda: any(row["received"] == received for row in table(tmp_path)))
            await until(lambda: link.words[13:16] == [link.session, link.occurrence, 0] and link.words[4] == 0)
            await cycle(link, 2)
            assert link.words[2] == 2
        finally:
            await stop(task)
        return inspect

    inspect = asyncio.run(run())
    rows_ = table(tmp_path)
    row = rows_[0 if known == "no file" else 1]
    assert (row["part"], row["received"], row["kind"], row["written"]) == (1, received, kind, "[]" if known == "no file" else "[2]")
    assert len(rows_) == (2 if known == "no file" else 3) and not any("held" in t for t, _ in inspect.refused_)


@pytest.mark.parametrize("change", [dict(received=0), dict(received=4), dict(seq=2)])
def test_a_plc_that_holds_nonsense_is_not_released(tmp_path, change):
    async def run():
        link, health = Link(), gateway.Health(None, "modbus-server")
        task = await serving(tmp_path, link, Inspect(tmp_path, {1: REJECT}), health=health, deadline=5)
        try:
            await cycle(link, 1)
            link.take()
            words = Command(*await Link.read(link))._replace(**change)
            for beat in range(60):
                link.command = words._replace(begin=words.begin + 1, complete=words.complete + 1, heartbeat=beat)
                await asyncio.sleep(.01)
            assert link.words[13:16] == [link.session, 0, 0] and link.words[4] == gateway.E_SYNC
        finally:
            await stop(task)

    asyncio.run(run())
    assert [row["received"] for row in table(tmp_path)] == [None]


def test_the_ladder_of_the_manual_goes_on_only_after_stored():
    """Waiting without the own occurrence holds the ladder with everything it took; waiting with it lets it go on."""
    plc = ManualLadder()
    plc.vars["PhotoReady"] = True
    beat = iter(range(1, 1000))

    def scan(frame, occurrence=None, phase=0, times=3):
        for _ in range(times):
            shown = plc.vars["Occurrence"] if occurrence is None else occurrence
            state = plc.scan([*frame[:3], next(beat), frame[4], *[0] * 8, plc.vars["Session"], shown, phase, 1, 1])
        return state

    scan([0, 0, 3, 0, 0])
    assert plc.vars["Phase"] == 1
    scan([1, 1, 3, 0, 0], phase=1)
    scan([1, 0, 2, 0, 0], phase=2)
    held = plc.command[0], *plc.command[2:]
    assert held[3] == 3 and held[6] == 2
    scan([0, 0, 3, 0, 0], occurrence=0, times=50)
    assert (plc.command[0], *plc.command[2:]) == held
    scan([0, 0, 3, 0, 0], times=1)
    assert plc.vars["Phase"] == 1 and plc.vars["Part"] == 2


@pytest.mark.parametrize("change", ["test begins", "test ends"])
@pytest.mark.parametrize("moment", ["requested", "photographed"])
def test_the_ladder_ends_the_part_when_its_program_number_changes(change, moment):
    plc = ManualLadder()
    test = dict(TestSwitch=True, InfeedCut=True)
    beat = iter(range(1, 1000))

    def scan(frame, phase=0, occurrence=None):
        shown = plc.vars["Occurrence"] if occurrence is None else occurrence
        return plc.scan([*frame[:3], next(beat), frame[4], *[0] * 8, plc.vars["Session"], shown, phase, 1, 1])

    before, after = (1, 2) if change == "test begins" else (2, 1)
    if change == "test ends":
        plc.vars.update(test)
        scan([0, 0, 3, 0, 0])
        scan([0, 0, 3, 0, 0])
    plc.vars["PhotoReady"] = True
    while plc.vars["Phase"] != 1:
        scan([0, 0, 3, 0, 0])
    assert plc.command[8] == before
    if moment == "photographed":
        scan([plc.vars["Part"], 1, 3, 0, 0], phase=1)
        assert plc.vars["Phase"] == 2
    session = plc.vars["Session"]
    plc.vars.update(test if change == "test begins" else dict(InfeedCut=False))   # somebody opens the infeed again
    state = scan([plc.vars["Part"], 0, 2, 0, 0], phase=2)
    assert state["Eject"] == 0 and plc.command[4] == 3 and plc.command[7:] == (3, before)   # still under its own number
    for _ in range(5):
        scan([0, 0, 3, 0, 0], occurrence=0)
    assert plc.command[2] == session and plc.command[8] == before   # not stored yet
    scan([0, 0, 3, 0, 0])
    assert (plc.command[0], plc.command[2], plc.command[3], plc.command[4], plc.command[7], plc.command[8]) == (
        0, session + 1, 0, 0, 0, after)


@pytest.mark.parametrize("switch,cut,number", [(False, False, 1), (True, False, 1), (False, True, 1), (True, True, 2)])
def test_the_test_number_needs_the_switch_and_the_cut_infeed(switch, cut, number):
    plc = ManualLadder()
    plc.vars.update(TestSwitch=switch, InfeedCut=cut)
    for beat in range(1, 4):
        plc.scan([0, 0, 3, beat, 0])
    assert plc.command[8] == number


def test_a_reject_whose_last_check_fails_is_one_reject_and_nothing_else(tmp_path, caplog):
    """The spool cannot be read when the part closes. The PLC, the state file and its counters all say reject, once."""
    inspect, health = Inspect(tmp_path, {7: REJECT}), gateway.Health(None, "modbus-server")

    def confirm(part):
        raise PermissionError("not readable")

    inspect.confirm = confirm
    caplog.set_level("INFO", "modu.gateway")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        try:
            await cycle(link, 7)
            assert link.words[2] == 2 and link.words[4] == 0
            await until(lambda: health.data["lastResult"] == 2)
        finally:
            await stop(task)
        assert not any(words[0] == 7 and words[1] == 0 and words[2] != 2 for _, words in link.writes)

    asyncio.run(run())
    assert [health.data[name] for name in ("parts", "rejects", "rechecks", "late", "lastError")] == [1, 1, 0, 0, 0]
    closed = [entry.getMessage() for entry in caplog.records if " result=" in entry.getMessage() or "late reject" in entry.getMessage()]
    assert len(closed) == 1 and "result=2 error=0" in closed[0], closed   # not a recheck first that was put right later


def test_a_reject_goes_out_only_when_it_is_on_disk(tmp_path, monkeypatch):
    """The disk takes no writes for a while, within the deadline. No frame carries the reject before its record does."""
    inspect, full = Inspect(tmp_path, {7: REJECT}), [False]
    record = inspect.receipts._record

    def refusing(results):
        if full[0]:
            raise sqlite3.OperationalError("database or disk is full")
        record(results)

    def on_disk():
        db = sqlite3.connect(tmp_path / receipts.FILE)
        try:
            return [verdict for (verdict,) in db.execute("select verdict from results")]
        finally:
            db.close()

    class Watching(Link):
        async def write(self, words):
            assert words[2] != 2 or on_disk() == [REJECT]
            await super().write(words)

    monkeypatch.setattr(inspect.receipts, "_record", refusing)
    inspect.seconds = .1

    async def run():
        link = Watching()
        task = await serving(tmp_path, link, inspect, deadline=5)
        try:
            link.take()
            link.seq = 0
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 7
            await until(lambda: link.words[:2] == [7, 1] and on_disk() == [None])
            full[0] = True
            await until(lambda: inspect.asked)
            await asyncio.sleep(.5)
            assert link.words[:3] == [7, 1, 3]    # judged, and still in work
            full[0] = False
            await until(lambda: link.words[:3] == [7, 0, 2])
        finally:
            await stop(task)

    asyncio.run(run())


@pytest.mark.parametrize("slow,deadline,result", [("the part", .5, 3), ("the pass", .5, 3), (None, 5, 1)],
                         ids=["the part", "the pass", "in time"])
def test_a_store_that_takes_longer_than_the_part_has_gives_a_recheck(tmp_path, monkeypatch, slow, deadline, result):
    """The part's record is on disk before its photo is asked for, the pass before the PLC can see it. A disk that needs
    longer than the part has turns a good part into a recheck, also when the store is done afterwards."""
    inspect = Inspect(tmp_path, {7: "합격"})
    record, store, took = inspect.receipts._record, inspect.receipts._store, []

    def late(write, rows, this):
        if this:
            time.sleep(1.2)
            took.append(slow)
        write(rows)

    monkeypatch.setattr(inspect.receipts, "_record", lambda rows: late(record, rows, slow == "the part" and rows and not took))
    monkeypatch.setattr(inspect.receipts, "_store", lambda rows: late(
        store, rows, slow == "the pass" and any(1 in json.loads(row[6]) for row in rows) and not took))

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, deadline=deadline)
        try:
            link.take()
            link.seq = 0
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 7
            await until(lambda: link.words[:2] == [7, 0] and link.words[15] == 2)
            assert link.words[2] == result and (link.words[4] == 0) == (result == 1)
            await until(lambda: inspect.receipts.writer is None)
            await asyncio.sleep(.1)     # the PLC still holds the trigger, and the store is done
            assert link.words[:3] == [7, 0, result]
        finally:
            await stop(task)
        assert took == [slow] * (slow is not None) and len(inspect.asked) == (slow != "the part")
        assert any(words[:3] == [7, 0, 1] for _, words in link.writes) == (result == 1)

    asyncio.run(run())


def test_the_part_the_disk_took_only_the_result_of_is_still_the_one_the_plc_holds(tmp_path):
    """The disk fails between the two tables: part 2 has its reject on record and no row of what was shown. The next
    process finds that part still raised and answers its reject, not a recheck."""
    link, first = Link(), Receipts(tmp_path)
    link.seq, link.seq = 1, 2
    old, held = [gateway.Part(n, f"t-{n}", 0, (n, link.session, n)) for n in (1, 2)]
    first.register(old)
    first.end(old, 3)
    first.decide(first.register(held), replace(passed(2), verdict=REJECT))   # and no first.show(held)
    wait(lambda: first.writer is None)
    assert [(row["part"], row["received"]) for row in table(tmp_path)] == [(1, 3)]
    second = Inspect(tmp_path)
    assert second.receipts.last == (link.session, link.occurrence)

    async def after():
        task = await serving(tmp_path, link, second, deadline=5)
        try:
            await until(lambda: link.words[:2] == [2, 0] and link.words[15] == 2)
            assert link.words[2] == 2 and not any(words[:3] == [2, 0, 3] and words[15] == 2 for _, words in link.writes)
            link.take()
            await until(lambda: link.words[13:16] == [link.session, link.occurrence, 0])
        finally:
            await stop(task)

    asyncio.run(after())
    wait(lambda: second.receipts.writer is None)
    assert [(row["part"], row["received"], row["unknown"]) for row in table(tmp_path)] == [(1, 3, None), (2, 2, None)]


@pytest.mark.parametrize("refused", [.3, 9], ids=["for a while", "past the deadline"])
def test_no_photo_is_asked_for_before_the_part_is_registered_on_disk(tmp_path, monkeypatch, refused):
    """Else a process that ends there leaves a photo, and a reject at the server, of a part nobody has a record of."""
    monkeypatch.setattr(Receipts, "RETRY", .02)
    inspect, armed, until_then = Inspect(tmp_path, {7: REJECT}), [], [None]
    record = inspect.receipts._record

    def refusing(results):
        if until_then[0] is not None and time.monotonic() < until_then[0]:
            raise sqlite3.OperationalError("database or disk is full")
        record(results)

    monkeypatch.setattr(inspect.receipts, "_record", refusing)
    inspect.arm = lambda part: armed.append((part.armed_at, part.record.stored.done()))   # a photo from before that is not its own

    async def run():
        link = Holding()       # meanwhile "waiting" does not carry the number of the part before
        link.folder = tmp_path
        task = await serving(tmp_path, link, inspect, deadline=3)
        try:
            await cycle(link, 1)
            link.take()
            await until(lambda: link.released and link.words[4] == 0)
            armed.clear()
            until_then[0] = time.monotonic() + refused
            link.seq = 7
            await until(lambda: link.words[:2] == [7, 0] and link.words[15] == 2)
            assert (link.words[2], link.words[4]) == ((2, 0) if refused < 1 else (3, 3))
            assert (7, 1) in [tuple(words[:2]) for _, words in link.writes] or refused > 1
        finally:
            until_then[0] = 0
            await stop(task)

    asyncio.run(run())
    assert [done for _, done in armed] == ([True] if refused < 1 else [])
    assert not armed or armed[0][0] >= until_then[0]
    assert len(inspect.asked) == 1 + len(armed)


def test_a_record_read_while_its_change_waits_for_the_disk_is_that_same_record(tmp_path, monkeypatch):
    """Else the older copy in the file is written back over it: a reject that was told would wait for ever."""
    monkeypatch.setattr(Receipts, "RETRY", .02)
    store, reject = Receipts(tmp_path), replace(passed(0), verdict=REJECT)
    record = store.photo("apart-x", "photo", 0, reject)
    wait(lambda: store.fresh() == [record])
    write, full = store._record, [True]

    def refusing(results):
        if full[0]:
            raise sqlite3.OperationalError("database or disk is full")
        write(results)

    monkeypatch.setattr(store, "_record", refusing)
    assert store.untold() == [record]
    store.told("photo", True)
    store.photo("apart-x", "photo", 0, replace(reject, reasons=["again"]))      # the photo is inspected once more
    full[0] = False
    wait(lambda: store.writer is None)
    again = Receipts(tmp_path)
    again.startup()
    assert again.rejects == [] and again.find("apart-x").told == 1


def test_one_thread_stores_everything_in_order_and_ends_with_the_records(tmp_path, monkeypatch):
    """The PLC cycle hands over what is to be stored and starts no thread for it: on a busy processor a start can stand."""
    store = Receipts(tmp_path)
    seen, write = [], (store._record, store._store)
    monkeypatch.setattr(store, "_record", lambda rows: (seen.extend((threading.get_ident(), row[0], row[7]) for row in rows),
                                                        write[0](rows)))
    monkeypatch.setattr(store, "_store", lambda rows: (seen.extend((threading.get_ident(), row[0], row[7]) for row in rows),
                                                       write[1](rows)))
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", lambda self: pytest.fail("a thread was started"))
        for n in range(1, 31):
            part = gateway.Part(n, f"t-{n}", 0, (n, 1, n))
            store.register(part)
            store.decide(part.record, replace(passed(n), verdict=RECHECK))
            store.end(part, 3)
            if n % 3 == 0:     # with a pause and without one: the thread also sleeps in between
                wait(lambda: store.writer is None)
    assert {ident for ident, *_ in seen} == {store.thread.ident}
    for n in range(1, 31):     # the part, its result, what the PLC took
        assert [what for _, token, what in seen if token == f"t-{n}"][-3:] == [None, RECHECK, 3]
    assert [row["part"] for row in table(tmp_path)] == list(range(1, 31))
    thread = store.thread
    monkeypatch.undo()
    del store, write, part
    gc.collect()
    thread.join(5)
    assert not thread.is_alive()


def test_nobody_is_told_of_a_reject_before_it_is_on_disk(tmp_path, monkeypatch):
    """The PLC gets it at the deadline all the same. The notification has no deadline."""
    monkeypatch.setattr(Receipts, "RETRY", .02)
    store, full = Receipts(tmp_path), [False]
    write = store._record

    def refusing(results):
        if full[0]:
            raise sqlite3.OperationalError("database or disk is full")
        write(results)

    monkeypatch.setattr(store, "_record", refusing)
    record = store.register(gateway.Part(1, "a", 0, (1, 3, 40)))
    wait(lambda: store.writer is None)
    full[0] = True
    store.decide(record, replace(passed(1), verdict=REJECT))
    store.give_out(record)
    assert store.fresh() == [record] and store.untold() == []
    full[0] = False
    wait(lambda: store.writer is None)
    assert store.untold() == [record]


def test_an_orderly_stop_waits_for_the_disk_and_then_tells_of_the_reject(tmp_path, monkeypatch):
    inspect, box = Inspect(tmp_path, {7: REJECT}), mqtt_output.Outbox(settings(tmp_path))
    record, slow = inspect.receipts._record, [0]

    def writing(results):
        time.sleep(slow[0])
        record(results)

    def confirm(part):
        slow[0] = .3 if part.seq == 7 else 0
        return part.seq != 7      # a second photo: written into the record of the reject once more

    monkeypatch.setattr(inspect.receipts, "_record", writing)
    inspect.confirm = confirm

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, box=box)
        try:
            await cycle(link, 1)
            link.take()
            await until(lambda: link.words[15] == 0 and link.words[4] == 0)
            link.seq = 7
            await until(lambda: link.words[:2] == [7, 0] and link.words[15] == 2)
            assert link.words[2] == 2
        finally:
            await stop(task)

    asyncio.run(run())
    wait(lambda: any(message["verdict"] == REJECT for _, message in rows(box)), 1)


def test_a_part_left_open_before_the_last_registered_one_is_not_opened_again(tmp_path):
    first = Receipts(tmp_path)
    old, new = gateway.Part(1, "a", 0, (1, 3, 40)), gateway.Part(2, "b", 0, (2, 3, 41))
    first.register(old)
    first.show(old)
    first.register(new)       # and the process ends before the row of what was shown
    wait(lambda: first.writer is None)
    again = Receipts(tmp_path)
    again.startup()
    assert again.opened is None and again.last == (3, 41)
    assert again.known(new.key).token == "b" and again.known(old.key) is None
    assert [(row["token"], row["unknown"]) for row in table(tmp_path)] == [("a", "restart")]


def test_no_waiting_and_no_next_part_before_the_receipt_is_stored(tmp_path, monkeypatch):
    monkeypatch.setattr(Receipts, "RETRY", .02)
    inspect, health = Inspect(tmp_path, {1: REJECT}), gateway.Health(None, "modbus-server")
    store, full = inspect.receipts._store, [False]

    def disk(batch):
        if full[0]:
            raise sqlite3.OperationalError("database or disk is full")
        store(batch)

    monkeypatch.setattr(inspect.receipts, "_store", disk)

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        try:
            await cycle(link, 1)
            await until(lambda: inspect.receipts.writer is None)
            full[0] = True
            link.take()
            await until(lambda: health.data["receiptsFailed"] == "OperationalError")
            await asyncio.sleep(.1)
            assert link.words[15] != 0 and link.words[:3] == [1, 0, 2]      # not "waiting"
            full[0] = False
            await until(lambda: link.words[13:16] == [link.session, link.occurrence, 0] and link.words[4] == 0)
            assert table(tmp_path)[0]["received"] == 2 and health.data["receiptsFailed"] is None
        finally:
            await stop(task)

    asyncio.run(run())


def test_a_damaged_file_is_set_aside(tmp_path):
    (tmp_path / receipts.FILE).write_bytes(b"not a database" * 100)
    store = Receipts(tmp_path)
    store.startup()
    store.end(gateway.Part(1, "t", 0, (1, 1, 1)), 3)
    wait(lambda: store.stored() and store.writer is None)
    assert len(table(tmp_path)) == 1 and len(list(tmp_path.glob("receipts.sqlite3.damaged-*"))) == 1


def test_the_part_before_a_restart_is_not_inspected_again(tmp_path):
    first = Receipts(tmp_path)
    part = gateway.Part(5, "t", 0, (5, 3, 40))
    first.end(part, 3)
    wait(lambda: first.stored() and first.writer is None)
    again = Receipts(tmp_path)
    again.startup()
    assert again.last == (3, 40)


# ------------------------------------------------------------------ the words on the wire


@pytest.mark.parametrize("mode", MODES)
def test_the_two_words_are_never_seen_before_their_marks(tmp_path, mode):
    """The PLC changes its block in the order of the manual, one word after the other, each with a transfer of its own.
    Whatever moment the gateway reads at, it gets the block before or the block after."""
    async def run():
        end = await plc_end(mode).start()
        host, port = end.gateway_endpoint()
        cfg = gateway.Config(mode, host, port, "https://localhost", spool=str(tmp_path), **getattr(end, "gateway_settings", dict)())
        old, new = [7, 0, 3, 9, 2, 4, 4, 0, 1], [7, 0, 3, 9, 3, 5, 5, 2, 1]
        async with gateway.open_link(cfg) as link:
            read = Reader(link.read)
            async with asyncio.timeout(20):
                while True:   # server modes: until the PLC is connected and its first block has arrived
                    try:
                        await end.write(*old)
                        if list(await read()) == old:
                            break
                    except (ConnectionError, OSError, TimeoutError):
                        pass
                    await asyncio.sleep(.02)
                words, task = old.copy(), None
                for at in (5, 4, 7, 6):   # begin mark, phase, received result, complete mark
                    words[at] = new[at]
                    await end.write(*words)
                    if task is None:
                        await asyncio.sleep(.05)
                        task = asyncio.create_task(read())
                    if at == 6:
                        await asyncio.wait([task], timeout=10)
                    await asyncio.sleep(.05)
                    assert task.done() == (at == 6), (at, task)
                assert list(await task) == new
        await end.stop()

    asyncio.run(run())


def test_a_received_result_that_arrives_after_its_marks_is_unknown_not_a_result(tmp_path):
    """What the push modes cannot rule out: the block came in two transfers, words 7 and 8 last. The PLC cleared
    word 7 with the request, so what is seen is 0; the late word is a change without marks."""
    inspect, health = Inspect(tmp_path, {1: REJECT}), gateway.Health(None, "modbus-server")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        try:
            await cycle(link, 1)
            link.take()
            words = Command(*await Link.read(link))
            for beat in range(60):
                link.command = words._replace(heartbeat=500 + beat, received=0 if beat < 30 else 2)
                await asyncio.sleep(.01)
            await until(lambda: health.data["marksMissing"])
        finally:
            await stop(task)

    asyncio.run(run())
    [row] = table(tmp_path)
    assert (row["received"], row["unknown"]) == (None, "value_0")


def test_words_seven_and_eight_need_new_marks_too():
    blocks = [[1, 0, 1, 1, 3, 7, 7, 2, 1], [1, 0, 1, 1, 3, 7, 7, 1, 1]]

    async def run():
        at = [0]

        async def read():
            return blocks[at[0]]

        reader = Reader(read)
        assert (await reader()).phase == RESULT_TAKEN
        at[0] = 1
        served = await reader()
        assert (served.phase, reader.unmarked) == (NONE, True)

    asyncio.run(run())


# ------------------------------------------------------------------ the program of the manual


@pytest.mark.parametrize("wrong", [None, "Decided := 1;"])
def test_the_manuals_program_reports_what_decided_the_ejection(tmp_path, monkeypatch, wrong):
    """The real gateway loop and the manual's own text. A program that decides pass on a reject is found at once."""
    inspect, health = Inspect(tmp_path, {1: REJECT, 2: RECHECK}), gateway.Health(None, "modbus-server")
    text = MANUAL.read_text(encoding="utf-8")
    if wrong == "Decided := 1;":
        assert text.count("Result = 2 THEN Decided := 2;") == 1
        text = text.replace("Result = 2 THEN Decided := 2;", "Result = 2 THEN Decided := 1;")

    class Text:
        def read_text(self, encoding):
            return text

    monkeypatch.setattr("test_review_claude_line_2026_12_22.MANUAL", Text())
    ejected, held = {}, []

    async def run():
        link = Link()
        plc = ManualLadder()
        task = await serving(tmp_path, link, inspect, health=health, deadline=5)
        plc.vars["PhotoReady"] = True
        try:
            for _ in range(2000):
                state = plc.scan(link.words or gateway.INITIAL)
                link.command = plc.command
                if state["Step"] == 2:
                    ejected[state["Part"]] = state["Eject"]
                if state["Step"] == 0 and state["Phase"] == 3:
                    held.append((state["CmdPart"], state["CmdPhase"], state["CmdReceived"], state["Eject"]))
                if len(table(tmp_path)) > 2:
                    break
                await asyncio.sleep(.002)
        finally:
            await stop(task)

    asyncio.run(run())
    first, second = table(tmp_path)[:2]
    if wrong == "Decided := 1;":
        assert ejected[1] == 1 and (first["received"], first["kind"]) == (1, "as_pass")
    else:
        assert ejected[1] == 2 and (first["received"], first["kind"]) == (2, None)
    assert ejected[2] == 0 and (second["received"], second["kind"], second["program"]) == (3, None, 1)
    # Part number, phase and decision stay while the ejection output is back at recheck.
    assert (1, 3, first["received"], 0) in held and (2, 3, 3, 0) in held


# ------------------------------------------------------------------ the check command


def test_the_doctor_fails_until_the_difference_is_acknowledged(tmp_path, capsys):
    store = Receipts(tmp_path)
    part = gateway.Part(41, "t", 0, (41, 1, 1))
    part.written = [2]
    store.end(part, 1)
    wait(lambda: store.stored() and store.writer is None)
    from types import SimpleNamespace
    cfg = SimpleNamespace(spool=str(tmp_path), image=None, status_file=None, mode="modbus-server", host="127.0.0.1", port=free_port(),
                          opcua_certificate=None, opcua_key=None, opcua_trust=None)
    ctx = SimpleNamespace(config=cfg, now=time.time)
    status, detail = doctor.plc_check(ctx)
    assert status == "fail" and "부품 41을(를) 합격으로 처리했습니다" in detail and "1건의 번호: 41" in detail
    assert "서버에 아직 알리지 못했습니다" in detail and "--received-checked" in detail
    assert receipts.acknowledge(doctor.photo_folder(cfg)) == 1
    assert doctor.received(cfg) is None


def test_the_manual_and_the_program_name_the_same_words():
    text = MANUAL.read_text(encoding="utf-8")
    assert re.search(r"\| 7 \| 받은 결과 \|", text) and re.search(r"\| 8 \| 프로그램 번호 \|", text)
    assert "CmdReceived := Decided;" in text and "CmdReceived := Eject" not in text


def test_the_thread_of_the_records_survives_an_error_outside_a_store(tmp_path, monkeypatch, caplog):
    """The system had no thread left for the report: the error is named, and the next part is stored."""
    monkeypatch.setattr(Receipts, "RETRY", .02)
    store = Receipts(tmp_path)

    def none_left():
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(store, "_report_due", none_left)
    first, second = (gateway.Part(seq, f"t-{seq}", time.monotonic() + 5, (seq, 1, seq)) for seq in (1, 2))
    for part in (first, second):
        part.written = [3]
    assert store.end(first, 1) == "as_pass"   # a difference, which is reported
    wait(lambda: store.failed == "RuntimeError")
    wait(lambda: any("goes on after an error (RuntimeError" in r.getMessage() for r in caplog.records))   # written after that
    assert store.thread.is_alive()
    store.end(second, 3)
    wait(store.stored)
    wait(lambda: store.failed is None)
    assert [(row["part"], row["received"]) for row in table(tmp_path)] == [(1, 1), (2, 3)]
