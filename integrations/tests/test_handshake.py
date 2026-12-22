"""The handshake between PLC and gateway (handshake.py): torn blocks, used numbers, phases and acknowledgement."""
import asyncio
from dataclasses import replace
import random
import time

import pytest

import gateway
from handshake import NONE, Command, Reader, Writer
from line_platform import IDLE_FRAME
import mqtt_output
from test_review_mqtt_code_2026_12_19 import Link, config, cycle, passed, rows, settings, until


# ------------------------------------------------------------------ whole blocks only


def telegram(memory, words, rng):
    """The words of one telegram arrive one by one, in any order."""
    for at in rng.sample(range(len(words)), len(words)):
        memory[at] = words[at]
        yield


def test_a_reader_never_returns_a_mixture_of_two_commands():
    """The PLC changes its words in any order between the two marks, the reader reads them in any order, and both
    run at the same time. Whatever comes back was one command of the PLC."""
    rng = random.Random(7)
    memory = [0] * 9
    shown = {tuple(memory)}

    def plc():
        mark = 0
        while True:
            mark = mark % 65535 + 1
            words = [rng.randrange(1, 4), 0, rng.randrange(1, 3), rng.randrange(1, 9), rng.randrange(4)]
            more = [rng.randrange(4), rng.randrange(1, 3)]   # received result, program number
            memory[5] = mark
            yield
            yield from telegram(memory, [*words, mark, memory[6], *more], rng)
            shown.add((*words, mark, mark, *more))
            memory[6] = mark
            for _ in range(rng.randrange(60)):
                yield

    program = plc()

    async def read():
        block = [0] * 9
        for at in rng.sample(range(9), 9):
            for _ in range(rng.randrange(3)):
                next(program)
            block[at] = memory[at]
        return block

    async def run():
        reader = Reader(read)
        reader.PAUSE = 0
        seen = set()
        for _ in range(4000):
            seen.add(tuple(await reader(certain=rng.random() < .3)))
        return seen

    seen = asyncio.run(run())
    assert len(seen) > 300 and seen <= shown


def test_equal_marks_in_one_read_are_not_enough():
    """7, 5, 7: the marks of a read agree although its words are from two commands."""
    old, torn, new = [1, 0, 1, 1, 1, 7, 7, 0, 1], [2, 0, 1, 1, 1, 7, 7, 0, 1], [2, 0, 1, 2, 1, 8, 8, 0, 1]
    blocks = [old, torn, new, new, new, new]

    async def read():
        return blocks.pop(0) if len(blocks) > 1 else blocks[0]

    async def run():
        reader = Reader(read)
        reader.PAUSE = 0
        return await reader()

    assert asyncio.run(run()) == Command(*new)


def test_a_status_block_is_whole_or_its_marks_differ():
    """The PLC may look at any moment while the telegrams of one change arrive, word by word."""
    rng = random.Random(3)
    memory = IDLE_FRAME.copy()
    shown = {tuple(memory)}

    async def write(words):
        words = list(words)
        for _ in telegram(memory, words, rng):
            if memory[16] == memory[17]:
                assert (*memory[:3], *memory[4:]) in {(*w[:3], *w[4:]) for w in shown | {tuple(words)}}, memory
        shown.add(tuple(words))

    async def run():
        writer = Writer(write, 65530)   # passes the end of the mark's range
        for tick in range(400):
            frame = [rng.randrange(3), rng.randrange(2), rng.randrange(1, 4), tick, 0, *[rng.randrange(9)] * 8, 1,
                     rng.randrange(1, 5), rng.randrange(3), 0, 0]
            await writer(frame if rng.random() < .7 else [*writer.shown[:3], tick, *writer.shown[4:]])

    asyncio.run(run())


def test_words_that_change_without_their_marks_are_not_served():
    words = [[0, 1, 1, 1, 0, 4, 4, 0, 1], [5, 2, 1, 2, 1, 4, 4, 0, 1], [5, 3, 1, 2, 1, 5, 5, 0, 1]]
    at = [0]

    async def read():
        return words[at[0]]

    async def run():
        reader = Reader(read)
        await reader()
        at[0] = 1
        served = await reader()
        assert (served.phase, reader.unmarked) == (NONE, True)
        at[0] = 2                       # the program does it right from now on
        served = await reader()
        assert (served.phase, reader.unmarked) == (1, False)

    asyncio.run(run())


# ------------------------------------------------------------------ one occurrence, one answer


async def serving(tmp_path, link, inspect, *, box=None, health=None, memory=None, **timing):
    return asyncio.create_task(gateway.serve(link, config(tmp_path, None, **timing), inspect, publisher=box, health=health,
                                             memory=memory))


async def stop(task):
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("session,occurrence,starts", [
    (4, 9, False), (4, 8, False), (4, 10, True), (5, 1, True), (5, 9, True), (4, 0, False)])
def test_only_a_new_occurrence_starts_a_part(tmp_path, session, occurrence, starts):
    """Occurrence 9 of session 4 was answered. The part number is the same every time and decides nothing."""
    asked = []

    def inspect(part):
        asked.append(part.key)
        return replace(passed(part.seq), verdict="재검")

    async def run():
        link, beat, mark = Link(), 0, 0
        task = await serving(tmp_path, link, inspect)

        async def show(*words, until_words):
            nonlocal beat, mark
            mark += 1
            for _ in range(400):
                beat += 1
                link.command = 7 if words[2] else 0, beat, *words, mark, mark, 3 if words[2] == 3 else 0, 1
                await asyncio.sleep(.005)
                if until_words(link.words):
                    return list(link.words)
            raise AssertionError(link.words)

        try:
            await show(4, 8, 0, until_words=lambda w: w[:2] == [0, 0] and w[4] == 0)
            await show(4, 9, 1, until_words=lambda w: w[13:16] == [4, 9, 1])
            await show(4, 9, 2, until_words=lambda w: w[13:16] == [4, 9, 2])
            await show(4, 9, 3, until_words=lambda w: w[13:16] == [4, 9, 0] and w[4] == 0)
            words = await show(session, occurrence, 1, until_words=lambda w: w[0] == 7)
            assert words[13:15] == [session, occurrence]
            assert (words[15], words[4]) == ((1, 0) if starts else (2, gateway.E_UNARMED))
        finally:
            await stop(task)

    asyncio.run(run())
    assert asked == [(7, 4, 9)] + [(7, session, occurrence)] * starts


def test_ready_is_taken_before_the_result_is_shown(tmp_path):
    """The model answers at once and the PLC is slow: it must see "ready" first, else it never photographs."""

    class Slow(Link):
        takes = False

        @property
        def phase(self):
            return 1 if self.seq and not self.takes else super().phase

    async def run():
        link = Slow()
        task = await serving(tmp_path, link, lambda part: replace(passed(part.seq), verdict="불합격"), deadline=5)
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            await until(lambda: link.words[15] == 1)
            await asyncio.sleep(.2)
            assert link.words[:3] == [1, 1, 3] and link.words[15] == 1
            link.takes = True
            await until(lambda: link.words[15] == 2)
            assert link.words[:3] == [1, 0, 2]
        finally:
            await stop(task)

    asyncio.run(run())


@pytest.mark.parametrize("verdict", ["합격", "불합격", "재검"])
@pytest.mark.parametrize("end", ["deadline", "next part", "step 0", "plc restart", "own timer"])
def test_only_the_received_result_says_what_the_plc_took(tmp_path, verdict, end):
    """Silence, another part and a restart leave it unknown: nothing is reported as not delivered. A PLC that gave up
    says so with received result 3, and only then a pass is known not to have been taken."""
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "modbus-server")
    refused, settled = [], []

    class Inspect:
        def __call__(self, part):
            return replace(passed(part.seq), verdict=verdict)

        def settled(self, part):
            settled.append(part.seq)

        def refused(self, part, reason):
            refused.append((part.seq, reason))

    async def run():
        link = Link()
        task = await serving(tmp_path, link, Inspect(), box=box, health=health)
        try:
            await cycle(link, 1)
            code = {"합격": 1, "불합격": 2, "재검": 3}[verdict]
            assert link.words[2] == code and health.data["lastReceived"] is None and not settled
            if verdict != "합격":
                refused.clear()   # asked for every decision that is no pass; does nothing without a stored one
            if end == "next part":
                link.seq = 2
            elif end == "step 0":
                link.seq = 0
            elif end == "plc restart":
                link.session += 1
                link.occurrence = 0
                link.seq = 0
            elif end == "own timer":
                link.give_up()
            if end == "deadline":
                # A reject stays for the part that is still held; a pass does not. What the PLC took is still open.
                await until(lambda: link.words[2] == (2 if verdict == "불합격" else 3))
                await asyncio.sleep(.1)
                assert health.data["lastReceived"] is None and health.data["receivedUnknown"] == 0
            elif end == "own timer":
                await until(lambda: health.data["lastReceived"] == 3)
                assert health.data["receivedUnknown"] == 0
                assert health.data["rejectsAsRecheck"] == (verdict == "불합격")
            else:
                await until(lambda: health.data["receivedUnknown"] == 1)
            await until(lambda: len(rows(box)) >= 1)
        finally:
            await stop(task)

    asyncio.run(run())
    first = [m for _, m in rows(box) if m["trigger"] == 1]
    if verdict == "합격":
        assert [r for r in refused if r[0] == 1] == ([(1, "plc_not_accepted")] if end == "own timer" else [])
        assert settled == ([] if end in ("deadline", "own timer") else [1])
        assert [m["verdict"] for m in first] == ["재검" if end == "deadline" else "준비 안 됨"]
    else:
        assert not [r for r in refused if r[0] == 1] and not settled
        assert [(m["verdict"], m["decisionId"]) for m in first] == [(verdict, f"{1:032x}")]


@pytest.mark.parametrize("next_part", [False, True])
def test_a_late_reject_is_delivered_for_its_own_occurrence_only(tmp_path, next_part):
    """The server answers a reject after the deadline. The PLC gets it while it still holds that part, and never
    in place of the next part's result; the notification has it either way."""
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "modbus-server")

    def inspect(part):
        if part.seq == 1:
            time.sleep(.7)
            return replace(passed(1), verdict="불합격")
        return replace(passed(part.seq), verdict="재검")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, box=box, health=health, deadline=.3)
        try:
            await cycle(link, 1)
            assert link.words[2:5:2] == [3, gateway.E_DEADLINE]
            if next_part:
                await cycle(link, 2)
                link.take()
            await until(lambda: health.data["rejects"] == 1)
            await until(lambda: len(rows(box)) == 2 + next_part)
            if not next_part:
                assert link.words[:3] == [1, 0, 2] and link.words[5:13] == gateway.decision_words(f"{1:032x}")
        finally:
            await stop(task)
        assert not any(words[2] == 2 for _, words in link.writes if words[0] != 1 and words[0])

    asyncio.run(run())
    first = [m for _, m in rows(box) if m["trigger"] == 1]
    assert [(m["verdict"], m["reasons"][:1]) for m in first] == [("재검", ["deadline"]), ("불합격", [])]
    assert len({m["cycle"] for m in first}) == 1


@pytest.mark.parametrize("held", [True, False])
def test_a_reject_is_written_again_after_a_lost_connection(tmp_path, held):
    memory, asked = {}, []

    def inspect(part):
        asked.append(part.key)
        return replace(passed(part.seq), verdict="불합격")

    async def run():
        link = Link()
        task = await serving(tmp_path, link, inspect, memory=memory)
        await cycle(link, 1)
        assert link.words[2] == 2
        await stop(task)
        assert link.words == gateway.INITIAL
        if not held:
            link.seq = 0
        task = await serving(tmp_path, link, inspect, memory=memory)
        try:
            if held:
                await until(lambda: link.words[:2] == [1, 0])
                assert link.words[2:3] + link.words[4:13] == [2, 0, *gateway.decision_words(f"{1:032x}")]
            else:
                await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
                link.seq = 1    # the same number, another part
                await until(lambda: link.words[:2] == [1, 0])
        finally:
            await stop(task)
        return link

    link = asyncio.run(run())
    assert len(asked) == (1 if held else 2), link.words
