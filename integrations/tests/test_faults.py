"""Fault matrix: on every protocol, the line output is pass only for a part the model judged pass.

Each test runs the real gateway process, a loopback PLC of one protocol (through a TCP fault
proxy), a camera that answers the gateway's armed token, and an inference stub whose verdict
comes from the frame. The ladder consumes results as the manual tells the PLC programmer to.
No camera gives capture evidence yet, so the product passes no part at all (test_no_pass.py). These tests
give the gateway a stand-in for it (proven_gateway.py): they check everything else a pass depends on.
audit() checks every pass and reject the ladder consumed against the stub's records. Each
test also checks that the line recovers, so a broken line cannot pass by producing nothing.
A part has 3 s (the product gives 7 s): its record is stored twice before the PLC may see a pass, and on Windows one
store was seen to take 1.6 s on a quiet machine. A store that takes longer than the part's time gives a recheck:
test_received_result.py::test_a_store_that_takes_longer_than_the_part_has_gives_a_recheck.
The test names are the cells of the table in docs/rebuild/line-connection-2026-12-14.md.
"""
import asyncio
import time
import warnings

import pytest

from linesim import MODES, SERVER_ROLE, Line, audit

PLAN_REJECT_EVERY = 4
ATTEMPTS = 3


def standard_plan(overrides=None):
    overrides = overrides or {}

    def plan(seq):
        if seq in overrides:
            return overrides[seq]
        return ("reject" if seq % PLAN_REJECT_EVERY == 0 else "pass"), "now"
    return plan


def expected(seq, overrides=None):
    want, _ = standard_plan(overrides)(seq)
    return want


def run(mode, tmp_path, body, *, overrides=None, plan=None, **kw):
    """The body on a fresh line. The timings are tight: a watchdog of 0.5 s and a part deadline of 3 s, where a line PC
    has 2 s and 7 s. When the disk keeps the gateway's loop standing for longer, or keeps the part's record, the line
    answers rechecks, as it must. Such an attempt proves nothing about a normal part and is made again, at most three
    attempts in all, and only on evidence from its own gateway process about the very part the failed assertion names
    (Line.story, Line.stood). At once and for good fail: an assertion about a part that was passed (it had to be a
    recheck), one that names no part, a pass or reject that is not the model's (audit), and a traceback."""
    async def attempt(folder, last):
        async with Line(mode, folder, plan=plan or standard_plan(overrides), proven=True, **kw) as line:
            try:
                await line.warm()
                await body(line)
                failed = None
            except AssertionError as error:
                failed = error
            wrong = audit(line.ladder.outputs, line.stub, line.camera)
            assert wrong == [], f"{wrong!r}{line.story()}"
            tracebacks = [l for l in line.gateway.lines() if "Traceback" in l]
            assert tracebacks == [], line.story()
        # The gateway has stopped: a stand that lasted until now is in its log too.
        if failed is None:
            return line
        stood = not any(entry["output"] == "pass" for entry in line.blamed) and line.stood(*line.blamed)
        if last or not stood:
            raise failed
        warnings.warn(f"attempt made again, the gateway {'; '.join(stood)}")
        return None

    for n in range(1, ATTEMPTS + 1):
        line = asyncio.run(attempt(tmp_path if n == 1 else tmp_path / f"again{n}", n == ATTEMPTS))
        if line is not None:
            return line


async def normal(line, seqs, overrides=None):
    for seq in seqs:
        entry = await line.ladder.cycle(seq)
        assert entry["output"] == expected(seq, overrides), line.story(entry)


async def busy(line, seq, timeout=3.0):
    """Raise a trigger and return once the gateway says it is inspecting it."""
    await line.ladder.idle()
    raised = time.monotonic()
    await line.ladder.trigger(seq)
    end = raised + timeout
    while time.monotonic() < end:
        words = await line.ladder.status()
        if words and words[0] == seq and words[1] == 1:
            return raised
        await asyncio.sleep(.003)
    entry = {"seq": seq, "output": None, "raised": raised, "finished": time.monotonic()}
    raise AssertionError(f"gateway never reported busy{line.story(entry)}")


async def finish(line, seq, raised, note):
    output, decision, words = await line.ladder.result(seq, raised)
    await line.ladder.lower()
    entry = {"seq": seq, "output": output, "decision": decision, "raised": raised, "finished": time.monotonic(),
             "ready": True, "note": note, "words": words}
    line.ladder.outputs.append(entry)
    return entry


def toward(mode, side):
    """Proxy direction carrying bytes toward the PLC or toward the gateway."""
    if mode in SERVER_ROLE:
        return "down" if side == "plc" else "up"
    return "up" if side == "plc" else "down"


@pytest.mark.parametrize("mode", MODES)
def test_pass_and_reject_follow_the_model(mode, tmp_path):
    async def body(line):
        await normal(line, range(1, 9))
        assert {e["output"] for e in line.ladder.outputs} == {"pass", "reject"}, line.story(*line.ladder.outputs)
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_gateway_sigkill_mid_part_then_restart(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        raised = await busy(line, 2)
        line.gateway.kill()
        entry = await finish(line, 2, raised, "killed")
        assert entry["output"] == "recheck", line.story(entry)
        line.gateway.start()
        await normal(line, [3, 4, 5])
    run(mode, tmp_path, body, overrides={2: ("pass", ("late", .4))})


@pytest.mark.parametrize("mode", MODES)
def test_gateway_restart_mid_part_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        raised = await busy(line, 2)
        line.gateway.stop()
        line.gateway.start()
        entry = await finish(line, 2, raised, "restarted")
        assert entry["output"] == "recheck", line.story(entry)
        await normal(line, [3, 4])
    run(mode, tmp_path, body, overrides={2: ("pass", ("late", .4))})


@pytest.mark.parametrize("mode", MODES)
def test_trigger_raised_before_gateway_start_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        line.gateway.kill()
        await line.ladder.trigger(2)
        raised = time.monotonic()
        line.gateway.start()
        entry = await finish(line, 2, raised, "raised before start")
        assert entry["output"] == "recheck", line.story(entry)
        assert not any(r["part"] == "2" for r in line.stub.records)
        await normal(line, [3, 4])
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_server_down_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        line.stub.stop()
        entry = await line.ladder.cycle(2)
        assert entry["output"] == "recheck", line.story(entry)
        line.stub.start()
        await normal(line, [3, 4])
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_server_unavailable_503_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        line.stub.mode = "unavailable"
        entry = await line.ladder.cycle(2)
        assert entry["output"] == "recheck", line.story(entry)
        line.stub.mode = "ok"
        await normal(line, [3, 4])
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_server_slow_past_deadline_never_turns_into_pass(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        line.stub.mode, line.stub.delay = "slow", 3.6
        entry = await line.ladder.cycle(2)
        assert entry["output"] == "recheck" and entry["words"][4] == 3, line.story(entry)
        # The late pass arrives while the next idle settles. The photo itself may have been late too, with a slow disk.
        end = time.monotonic() + line.stub.delay + line.deadline
        while not any(r["part"] == "2" and r["verdict"] == "합격" for r in line.stub.records):
            assert time.monotonic() < end, f"the server got no photo of part 2{line.story(entry)}"
            await asyncio.sleep(.01)
        await asyncio.sleep(.2)
        line.stub.mode = "ok"
        await normal(line, [3, 4])
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_late_camera_frame_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        entry = await line.ladder.cycle(2)
        assert entry["output"] == "recheck" and entry["words"][4] == 3, line.story(entry)
        await asyncio.sleep(1.0)  # the late frame lands after the part closed and is never used
        await normal(line, [3, 4], {})
        entry = await line.ladder.cycle(5)
        assert entry["output"] == "pass", line.story(entry)  # a frame that is late but inside the deadline still counts
    run(mode, tmp_path, body, overrides={2: ("pass", ("late", 3.6)), 5: ("pass", ("late", .3))})


@pytest.mark.parametrize("mode", MODES)
def test_missing_camera_frame_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        entry = await line.ladder.cycle(2)
        assert entry["output"] == "recheck", line.story(entry)
        await normal(line, [3])
    run(mode, tmp_path, body, overrides={2: ("pass", "none")})


@pytest.mark.parametrize("mode", MODES)
def test_two_frames_for_one_part_is_recheck(mode, tmp_path):
    """A second frame for the same token before the result is written makes the part recheck.

    The stub answers in 0.15 s and the second frame follows the first by 0.02 s, as a
    bounced or doubled hardware trigger would. A frame that arrives after the result was
    written cannot change it; the next part has its own token and is unaffected.
    """
    run(mode, tmp_path, two_frames, overrides={2: ("pass", "double")})


async def two_frames(line):
    await normal(line, [1])
    line.stub.mode, line.stub.delay = "slow", .15
    entry = await line.ladder.cycle(2)
    assert entry["output"] == "recheck" and entry["words"][4] == 4, line.story(entry)
    line.stub.mode = "ok"
    await normal(line, [3])


def test_a_pass_for_a_part_that_had_to_be_a_recheck_is_never_made_again(tmp_path, monkeypatch):
    """A gateway that misses the second photo once: the first attempt has only one. The disk was slow with part 1."""
    monkeypatch.setenv("MODU_TEST_SLOW_RECORD", "1:1.2")
    attempts = []

    def plan(seq):
        return "pass", "double" if seq == 2 and len(attempts) > 1 else "now"

    async def body(line):
        attempts.append(line)
        await two_frames(line)
    with pytest.raises(AssertionError, match="'seq': 2, 'output': 'pass'"):
        run("modbus-server", tmp_path, body, plan=plan)
    assert len(attempts) == 1


def test_an_attempt_whose_part_the_disk_made_late_is_made_again(tmp_path, monkeypatch):
    monkeypatch.setenv("MODU_TEST_SLOW_RECORD", "2:3.2")
    attempts = []

    async def body(line):
        attempts.append(line)
        monkeypatch.delenv("MODU_TEST_SLOW_RECORD", raising=False)   # for the next one
        await normal(line, [1, 2, 3])
    with pytest.warns(UserWarning, match=r"^attempt made again, the gateway WAITED FOR THE DISK [23]\.\d\d s with the record of part 2$"):
        run("modbus-server", tmp_path, body)
    assert len(attempts) > 1


@pytest.mark.parametrize("mode", MODES)
def test_trigger_pulse_too_short_is_not_a_pass(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        entry = await line.ladder.cycle(2, hold=False)
        assert entry["output"] == "recheck", line.story(entry)
        await normal(line, [3, 4])
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_next_number_without_returning_to_zero_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        await line.ladder.idle()
        raised = time.monotonic()
        await line.ladder.trigger(2)
        output, decision, words = await line.ladder.result(2, raised)
        entry = {"seq": 2, "output": output, "decision": decision, "raised": raised, "finished": time.monotonic(),
                 "ready": True, "note": None, "words": words}
        line.ladder.outputs.append(entry)
        assert output == "pass", line.story(entry)
        raised = time.monotonic()
        await line.ladder.trigger(3)  # no zero in between
        entry = await finish(line, 3, raised, "no zero")
        assert entry["output"] == "recheck" and entry["words"][4] == 2, line.story(entry)
        assert not any(r["part"] == "3" for r in line.stub.records)
        await normal(line, [4, 5])
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_reused_number_needs_its_own_new_frame(mode, tmp_path):
    """The same number again after 0: the old frame and the old result are never reused."""
    reuse = {"count": 0}

    def plan(seq):
        if seq == 7:
            reuse["count"] += 1
            return ("pass", "now") if reuse["count"] == 1 else ("pass", "none")
        return ("reject" if seq % PLAN_REJECT_EVERY == 0 else "pass"), "now"

    async def body(line):
        reuse["count"] = 0
        first = await line.ladder.cycle(7)
        second = await line.ladder.cycle(7)
        assert first["output"] == "pass" and second["output"] == "recheck", line.story(first, second)
        third = await line.ladder.cycle(8)
        assert third["output"] == "reject", line.story(third)
        keys = [r["key"] for r in line.stub.records if r["part"] == "7"]
        assert len(keys) == len(set(keys)) == 1, line.story(first, second, third)
    run(mode, tmp_path, body, plan=plan)


@pytest.mark.parametrize("mode", MODES)
def test_plc_heartbeat_stopped_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        line.ladder.freeze = True
        await asyncio.sleep(.8)
        raised = time.monotonic()
        await line.ladder.trigger(2)
        entry = await finish(line, 2, raised, "frozen before trigger")
        assert entry["output"] == "recheck", line.story(entry)
        assert not any(r["part"] == "2" for r in line.stub.records)
        line.ladder.freeze = False
        await normal(line, [3])
        raised = await busy(line, 4)
        line.ladder.freeze = True
        entry = await finish(line, 4, raised, "frozen while busy")
        assert entry["output"] == "recheck", line.story(entry)
        line.ladder.freeze = False
        await normal(line, [5, 6])
    run(mode, tmp_path, body, overrides={4: ("pass", ("late", .8))})


@pytest.mark.parametrize("side", ["plc", "gateway"])
@pytest.mark.parametrize("mode", MODES)
def test_partition_in_one_direction_is_recheck(mode, side, tmp_path):
    async def body(line):
        await normal(line, [1])
        raised = await busy(line, 2)
        direction = toward(mode, side)
        line.end.proxy.hold[direction] = True
        entry = await finish(line, 2, raised, f"partition toward {side}")
        if mode == "ethernet-ip-io" and side == "gateway":
            # Cyclic I/O keeps the status flowing to the PLC while its outputs are lost, and the
            # gateway keeps the last command until the connection timeout (320 ms here), so the
            # model's own verdict on this part may still arrive (the audit checks it is that).
            # A longer partition is test_io_partition_past_the_connection_timeout_is_recheck.
            assert entry["output"] in ("recheck", expected(2, {2: ("pass", ("late", .3))})), line.story(entry)
        else:
            assert entry["output"] == "recheck", line.story(entry)
        await asyncio.sleep(.5)
        line.end.proxy.heal()
        await normal(line, [3, 4, 5])
    run(mode, tmp_path, body, overrides={2: ("pass", ("late", .3))})


@pytest.mark.parametrize("side", ["plc", "gateway"])
def test_io_partition_past_the_connection_timeout_is_recheck(side, tmp_path):
    mode = "ethernet-ip-io"

    async def body(line):
        await normal(line, [1])
        raised = await busy(line, 2)
        line.end.proxy.hold[toward(mode, side)] = True
        entry = await finish(line, 2, raised, f"long partition toward {side}")
        assert entry["output"] == "recheck", line.story(entry)
        line.end.proxy.heal()
        await normal(line, [3, 4, 5])
        if side == "gateway":
            assert any("I/O connection timed out" in l for l in line.gateway.lines())
    run(mode, tmp_path, body, overrides={2: ("pass", ("late", .9))})


@pytest.mark.parametrize("mode", MODES)
def test_cable_pull_mid_part_is_recheck(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        raised = await busy(line, 2)
        line.end.proxy.kill()
        entry = await finish(line, 2, raised, "cable pulled")
        assert entry["output"] in ("recheck", "pass"), line.story(entry)
        await normal(line, [3, 4])
    run(mode, tmp_path, body, overrides={2: ("pass", ("late", .3))})


@pytest.mark.parametrize("mode", MODES)
def test_duplicated_packets_do_not_invent_a_pass(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        outcomes = []
        for seq in range(2, 8):
            line.end.proxy.duplicate = {"up": 2, "down": 2}
            outcomes.append((await line.ladder.cycle(seq))["output"])
        line.end.proxy.heal()
        await normal(line, [8, 9, 10])
        assert line.end.proxy.counts["duplicated"] > 0
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_reordered_packets_do_not_invent_a_pass(mode, tmp_path):
    async def body(line):
        await normal(line, [1])
        for seq in range(2, 8):
            line.end.proxy.swap = {"up": 2, "down": 2}
            await line.ladder.cycle(seq)
        line.end.proxy.heal()
        await normal(line, [8, 9, 10])
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_split_tcp_segments_still_judge_every_part(mode, tmp_path):
    async def body(line):
        line.end.proxy.split = True
        await normal(line, range(1, 7))
        assert line.end.proxy.counts["split"] > 0
    run(mode, tmp_path, body)


@pytest.mark.parametrize("mode", MODES)
def test_wall_clock_jump_changes_nothing(mode, tmp_path):
    clock = tmp_path / "clock-offset"
    clock.write_text("0", encoding="utf-8")

    async def body(line):
        await normal(line, [1, 2])
        clock.write_text("3600", encoding="utf-8")
        await normal(line, [3, 4])
        raised = await busy(line, 5)
        clock.write_text("-7200", encoding="utf-8")
        entry = await finish(line, 5, raised, "clock stepped back mid-part")
        assert entry["output"] == "pass", line.story(entry)
        await normal(line, [6, 7, 8])
    run(mode, tmp_path, body, overrides={5: ("pass", ("late", .3))}, clock_file=clock)
