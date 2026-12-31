"""A disk that keeps a file operation of the spool stops the gateway's PLC cycle: the gateway keeps the longest such
stop of the last part, and the commissioning record and the check command name it. The PLC is told what it was told
before."""
import asyncio
from contextlib import ExitStack, nullcontext, suppress
from dataclasses import replace
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from types import SimpleNamespace
import time

import pytest

import commission
import commission_io
import doctor
import gateway
import receipts
import refusals
from gateway import REJECT
from linesim import Line, PlcLink, lock_file_in_use, read_status, shared_for_reading
from test_mqtt_output import answer, until, verdict


@pytest.mark.parametrize("step", ["arm", "confirm", "close"])
def test_the_longest_stop_of_the_last_part_is_kept_and_named(tmp_path, caplog, step):
    class Disk:
        """The spool's three steps on the cycle; one of them takes longer than part 1 may."""

        def __init__(self):
            for name in ("arm", "confirm", "close"):
                setattr(self, name, lambda part, name=name: self.write(name, part))

        def write(self, name, part):
            if name == step and part.seq == 1:
                time.sleep(.6)
            return True

        def __call__(self, part):
            return verdict(part.seq)

    status_file = tmp_path / "gateway.json"
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"), poll=.01,
                            watchdog=.5, deadline=.5, status_file=str(status_file))
    health = gateway.Health(str(status_file), config.mode)
    health.update(connected=True)
    caplog.set_level(logging.INFO, "modu.gateway")

    def check():
        health.flush(force=True)
        assert health.file.wait(10)
        ctx = SimpleNamespace(config=config, now=time.time)
        return read_status(status_file), doctor.plc_check(ctx)

    async def run():
        link = PlcLink()
        task = asyncio.create_task(gateway.serve(link, config, Disk(), health=health))
        try:
            await answer(link, 1)
            await until(lambda: health.data["lastPart"] == 1 and health.data["heartbeatAge"] < .2)
            slow = [link.words[2], link.words[4]], *check()
            await answer(link, 2)
            await until(lambda: health.data["lastPart"] == 2)
            return slow, ([link.words[2], link.words[4]], *check())
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    (told, info, (state, detail)), (told_2, info_2, (state_2, detail_2)) = asyncio.run(run())
    assert told == [3, gateway.E_DEADLINE] and info["lastReasons"][0] == "deadline" and .6 <= info["spool"]["hold"] < 5, info
    stop = f"스풀 파일 작업에 {info['spool']['hold']:.1f}초"   # 0.6 s, and what a slow machine adds
    assert state == "warn" and stop in detail, detail
    assert any("part=1 " in r.getMessage() and f"hold={info['spool']['hold']:.3f}" in r.getMessage() for r in caplog.records)
    station = SimpleNamespace(ctx=SimpleNamespace(config=config))
    sentence = commission.Run.explain(station, info)
    assert sentence.index(stop) < sentence.index("부품 기한 안에"), sentence
    # The next part has its own number.
    assert told_2 == [1, 0] and info_2["spool"]["hold"] < .25 and state_2 == "pass", (info_2, detail_2)
    assert "스풀" not in commission.Run.explain(station, dict(info_2, lastReasons=["deadline"]))


@pytest.mark.parametrize("reasons, named", [(["plc_sync"], True), (["inspection_error"], True), (["second_frame"], False),
                                            (["low_confidence"], False)])
def test_only_a_part_that_ran_out_of_time_blames_the_disk(reasons, named):
    station = SimpleNamespace(ctx=SimpleNamespace(config=SimpleNamespace(watchdog=2, deadline=7)))
    sentence = commission.Run.explain(station, dict(lastPart=4, spool=dict(part=4, hold=2.25), lastReasons=reasons))
    assert ("스풀 파일 작업에 2.2초" in sentence) is named and commission.why(reasons) in sentence


@pytest.mark.parametrize("last, cause", [
    (dict(published=1.62, stored=1.58, behind=False), "발행까지 1.62초 · 대기열 저장 1.58초"),
    (dict(published=.4, stored=.1, behind=True), "발행까지 0.40초 · 앞선 알림이 대기열에 남아 있음"),
    (dict(published=3.1, stored=.02, behind=False), "발행까지 3.10초 · 브로커 연결 또는 전송 지연"),
    (None, "발행까지 걸린 시간 확인 안 됨")])
def test_a_late_notification_names_its_seconds_and_the_slow_place(last, cause):
    notice = commission_io.LateNotice(last)
    assert notice.cause == cause and cause in str(notice) and "늦게 발행되어" in str(notice)
    assert ("대기열을 저장하는 라인 PC의 디스크가 느립니다" in str(notice)) is ("대기열 저장" in cause)


class Held:
    """Another program has armed.json open from the start of one step of the gateway's cycle, for ``seconds``."""

    def __init__(self, folder, step, seconds, native, monkeypatch):
        self.frames = gateway.SpoolFrames(folder)
        self.frames.startup()
        self.step, self.seconds, self.native = step, seconds, native
        self.free_at = 0.0
        if not native:
            replace = os.replace

            def refuse(source, target):
                if time.monotonic() < self.free_at and str(target).endswith("armed.json"):
                    error = PermissionError(13, "Access is denied", str(source), None, str(target))
                    error.winerror = 5
                    raise error
                replace(source, target)
            monkeypatch.setattr(os, "replace", refuse)

    def do(self, name, part):
        if name == self.step and part.seq == 1:
            self.free_at = time.monotonic() + self.seconds
            if self.native:
                reader = (self.frames.folder / "armed.json").open("rb")
                threading.Timer(self.seconds, reader.close).start()
        return getattr(self.frames, name)(part)

    def arm(self, part):
        self.do("arm", part)

    def confirm(self, part):
        return self.do("confirm", part)

    def close(self, part):
        self.do("close", part)

    def __call__(self, part):
        return verdict(part.seq)


NATIVE = pytest.param(True, marks=pytest.mark.skipif(os.name != "nt", reason="a file in use blocks a replace on Windows only"))


def part_1(tmp_path, monkeypatch, step, seconds, native):
    """The words after part 1, the status, and the exception that ended the cycle, if one did."""
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=5)
    held = Held(tmp_path / "spool", step, seconds, native, monkeypatch)
    health = gateway.Health(None, config.mode)

    async def run():
        link = PlcLink()
        task = asyncio.create_task(gateway.serve(link, config, held, health=health))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            await until(lambda: task.done() or link.words[:2] == [1, 0] and health.data["lastPart"] == 1)
            return list(link.words), dict(health.data), task.exception() if task.done() else None
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError, PermissionError):
                await task
    words, info, error = asyncio.run(run())
    station = SimpleNamespace(ctx=SimpleNamespace(config=config))
    return words, info, error, lambda: commission.Run.explain(station, info)


@pytest.mark.parametrize("native", [False, NATIVE])
@pytest.mark.parametrize("step", ["arm", "confirm"])
def test_a_reader_that_has_the_request_open_for_a_moment_costs_no_part(tmp_path, monkeypatch, step, native):
    words, info, error, _ = part_1(tmp_path, monkeypatch, step, .03, native)
    assert error is None and words[:3] == [1, 0, 1] and words[4] == 0 and any(words[5:13]), (words, info)
    assert info["spool"]["error"] is None and .025 <= info["spool"]["hold"] < 2, info


@pytest.mark.parametrize("native", [False, NATIVE])
def test_a_request_held_longer_than_the_limit_at_the_confirmation_is_a_recheck(tmp_path, monkeypatch, native):
    words, info, error, explain = part_1(tmp_path, monkeypatch, "confirm", 1, native)
    assert error is None and words[:3] == [1, 0, 3] and words[4] == gateway.E_FAILED and not any(words[5:13]), (words, info)
    assert info["spool"]["error"] == "armed.json WinError 5" and .1 <= info["spool"]["hold"] < 1, info
    assert "스풀 파일을 바꾸지 못했습니다(armed.json WinError 5)" in explain() and "쓰기 권한" in explain(), explain()


@pytest.mark.parametrize("native", [False, NATIVE])
def test_a_request_held_longer_than_the_limit_at_the_arming_leaves_the_line_not_ready(
        tmp_path, monkeypatch, native, caplog):
    words, info, error, explain = part_1(tmp_path, monkeypatch, "arm", 1, native)
    assert isinstance(error, PermissionError) and words == gateway.INITIAL, (words, info)
    assert info["spool"]["error"] == "armed.json WinError 5" and info["lastReasons"] == ["plc_sync"], info
    assert "armed.json WinError 5" in explain() and "쓰기 권한" in explain(), explain()
    assert any("part=1 spool file not changed" in r.getMessage() and "armed.json WinError 5" in r.getMessage()
               for r in caplog.records)


@pytest.mark.parametrize("native", [False, NATIVE])
def test_a_lock_file_in_use_costs_the_part_of_that_moment_and_no_other(tmp_path, monkeypatch, native):
    """Another program has .spool.lock open and shares only reading: the lock is not obtained, the gateway goes on."""
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=5)
    frames = gateway.SpoolFrames(tmp_path / "spool")
    frames.startup()

    class Line:
        arm, close = frames.arm, frames.close

        def confirm(self, part):
            if part.seq > 1:
                return frames.confirm(part)
            with lock_file_in_use(frames.folder, native, monkeypatch):
                return frames.confirm(part)

        def __call__(self, part):
            return verdict(part.seq)
    health = gateway.Health(None, config.mode)

    async def run():
        link, told = PlcLink(), []
        task = asyncio.create_task(gateway.serve(link, config, Line(), health=health))
        try:
            for seq in (1, 2):
                await answer(link, seq)
                await until(lambda: health.data["lastPart"] == seq)
                told.append(([link.words[2], link.words[4]], any(link.words[5:13]), health.data["lastReasons"]))
            assert not task.done()
            return told
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    first, second = asyncio.run(run())
    assert first[:2] == ([3, gateway.E_FAILED], False) and "inspection_error" in first[2], first
    assert second[:2] == ([1, 0], True), second


@pytest.mark.parametrize("ends", ["deadline", "gives up"])
def test_a_reject_the_disk_has_not_taken_when_the_part_ends(tmp_path, monkeypatch, ends):
    """The part ends while the inspection thread hands the reject to the disk. At the deadline the PLC is told reject. A PLC
    that gives the part up before that gets no result: the status says why, though the reject on record has no reason of
    its own."""
    save, store = receipts.Receipts._save, receipts.Receipts._record

    def slow_hand_over(self, record):
        save(self, record)
        if record.rejected and threading.current_thread() is not threading.main_thread():
            time.sleep(1.5)

    def slow_store(self, rows):
        if any(REJECT in row for row in rows):
            time.sleep(3)   # until then the reject may not go out
        return store(self, rows)
    monkeypatch.setattr(receipts.Receipts, "_save", slow_hand_over)
    monkeypatch.setattr(receipts.Receipts, "_record", slow_store)
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=1)
    health = gateway.Health(None, config.mode)

    async def run():
        link = PlcLink()
        task = asyncio.create_task(gateway.serve(link, config, lambda part: replace(verdict(part.seq), verdict=REJECT, reasons=[]),
                                                 health=health))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            if ends == "gives up":
                await until(lambda: link.words[:2] == [1, 1])
                await asyncio.sleep(.3)
                link.seq = 0
            await until(lambda: health.data["lastPart"] == 1)
            return dict(health.data)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    info = asyncio.run(run())
    if ends == "deadline":
        assert (info["lastResult"], info["lastError"], info["lastOccurrence"]) == (2, 0, 1) and not info["lastReasons"], info
    else:
        assert (info["lastResult"], info["lastError"], info["lastOccurrence"]) == (3, gateway.E_SYNC, 1), info
        assert info["lastReasons"] == ["plc_sync"], info


def test_the_record_of_an_earlier_photo_of_the_same_part_number_is_not_taken_for_this_one():
    """The part was photographed again: until the gateway's status is about this occurrence, the tool waits."""
    run = object.__new__(commission.Run)
    old = dict(lastPart=2, lastOccurrence=7, lastResult=2, lastError=0, lastDecisionId="old")
    reads = [old, old, dict(old, lastOccurrence=8, lastDecisionId="new")]
    run.health = lambda: reads.pop(0)
    frame = SimpleNamespace(words=[2, 0, 2, 0, 0] + [7] * 8 + [1, 8, 2, 5, 5])
    assert asyncio.run(run.gateway_agrees(2, frame))["lastDecisionId"] == "new" and not reads


@pytest.mark.parametrize("stores, sentence", [
    (dict(record=2.6, result=1.4, seconds=4.7), "4.7초 가운데 4.0초를 라인 PC의 디스크 저장에 썼습니다(부품 기록 2.6초 · 판정 결과 1.4초). "
                                                "게이트웨이는 부품 기록을 저장한 뒤에만 사진을 요청합니다."),
    (dict(record=.1, result=5.2, seconds=6.9), "6.9초 가운데 5.3초를 라인 PC의 디스크 저장에 썼습니다(부품 기록 0.1초 · 판정 결과 5.2초). "
                                               "게이트웨이는 판정 결과의 저장을 부품의 기한까지 기다립니다. 기한이 되면 불합격은 저장 전이라도 "
                                               "PLC에 내보내고, 그 밖의 판정은 재검이 됩니다."),
    (dict(record=1.6, result=1.6, seconds=6.9), None),   # the smaller part of the part's time
    (dict(record=.03, result=.02, seconds=.06), None)])   # the larger part of nothing
def test_a_disk_that_took_the_part_s_time_is_named_and_not_the_server(tmp_path, stores, sentence):
    status_file = tmp_path / "gateway.json"
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            watchdog=2, deadline=7, status_file=str(status_file))
    health = gateway.Health(str(status_file), config.mode)
    health.update(connected=True, live=True, heartbeatAge=.1, lastPart=4, lastError=3, lastReasons=["deadline"],
                  stores=dict(stores, part=4))
    health.flush(force=True)
    assert health.file.wait(10)
    info = read_status(status_file)
    station = SimpleNamespace(ctx=SimpleNamespace(config=config))
    told = commission.Run.explain(station, info)
    state, detail = doctor.plc_check(SimpleNamespace(config=config, now=time.time))
    if sentence:
        assert sentence in told and sentence in detail and state == "warn" and "검사 서버" not in told + detail, (told, detail)
    else:
        assert told == commission.why(["deadline"]) and state == "pass", (told, detail)
    # A part of an earlier number, or one that was judged, blames nothing.
    assert "디스크 저장" not in commission.Run.explain(station, dict(info, lastPart=5))
    assert commission.Run.explain(station, dict(info, lastReasons=["low_confidence"])) == commission.why(["low_confidence"])


@pytest.mark.parametrize("which, call", [("record", 1), ("result", 2)])
def test_the_status_keeps_how_long_the_last_part_waited_for_its_record(tmp_path, monkeypatch, caplog, which, call):
    store, calls = receipts.Receipts._record, []
    own = receipts.Receipts(None)   # the gateway of an earlier test in this process may still be storing

    def slow(self, rows):
        if self is own:
            calls.append(rows)
        if self is own and len(calls) == call:
            time.sleep(.6)
        return store(self, rows)
    monkeypatch.setattr(receipts.Receipts, "_record", slow)
    caplog.set_level(logging.INFO, "modu.gateway")
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=5)
    health = gateway.Health(None, config.mode)

    async def run():
        link = PlcLink()
        task = asyncio.create_task(gateway.serve(link, config, lambda part: verdict(part.seq), health=health,
                                                 memory=dict(receipts=own)))
        try:
            await answer(link, 1)
            await until(lambda: health.data["lastPart"] == 1)
            return dict(health.data["stores"])
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    stores = asyncio.run(run())
    other = {"record": "result", "result": "record"}[which]
    assert stores["part"] == 1 and .55 <= stores[which] <= stores["seconds"] and stores[other] < .55, stores
    line = next(r.getMessage() for r in caplog.records if "part=1 " in r.getMessage() and " stores=" in r.getMessage())
    assert f"stores={stores['record']:.3f}+{stores['result']:.3f}" in line


def standing_cycle(tmp_path, monkeypatch, store=.1, stand=1.2):
    """One part whose record takes ``store`` seconds to get to the disk. The cycle stands from then on for ``stand``
    seconds, in no file, before it looks again. What the gateway says of the part, and its log line."""
    real, begun, stood = receipts.Receipts._record, threading.Event(), []
    own = receipts.Receipts(None)   # the gateway of an earlier test in this process may still be storing

    def slow(self, rows):
        if self is own and not begun.is_set():
            begun.set()
            time.sleep(store)
        return real(self, rows)
    monkeypatch.setattr(receipts.Receipts, "_record", slow)
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=5)
    health = gateway.Health(None, config.mode)

    class Link(PlcLink):
        async def read(self):
            if begun.is_set() and not stood:
                stood.append(True)
                time.sleep(stand)
            return await super().read()

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config, lambda part: verdict(part.seq), health=health,
                                                 memory=dict(receipts=own)))
        try:
            await answer(link, 1)
            await until(lambda: health.data["lastPart"] == 1)
            return dict(health.data)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    info = asyncio.run(run())
    assert stood
    return info, config


def test_a_cycle_that_stands_is_not_written_as_time_of_the_disk(tmp_path, monkeypatch, caplog):
    """The records of this gateway are in memory: no slow disk of the machine can make them longer."""
    caplog.set_level(logging.INFO, "modu.gateway")
    info, config = standing_cycle(tmp_path, monkeypatch)
    stores = info["stores"]
    assert .1 <= stores["record"] < .6 and stores["result"] < .6 and stores["seconds"] >= 1.2, info
    line = next(r.getMessage() for r in caplog.records if " stores=" in r.getMessage())
    assert f"stores={stores['record']:.3f}+{stores['result']:.3f}" in line, line
    # What it was is said as well, and by its own name.
    assert info["cycle"]["seconds"] >= 1.2 and f" cycle={info['cycle']['seconds']:.3f} " in line, line
    told = commission.Run.explain(SimpleNamespace(ctx=SimpleNamespace(config=config)), dict(info, lastReasons=["deadline"]))
    assert told.startswith("부품이 시간 안에 끝나지 못했습니다. 마지막 부품에서 게이트웨이의 PLC 주기가 ") and "라인 PC의 부하" in told, told
    assert "디스크" not in told and "검사 서버" not in told, told


def test_a_short_turn_of_the_cycle_or_one_of_an_earlier_part_is_no_reason():
    config = SimpleNamespace(watchdog=2, deadline=7)
    assert doctor.time_trouble(dict(lastPart=4, cycle=dict(part=4, seconds=.9)), config) is None
    assert doctor.time_trouble(dict(lastPart=5, cycle=dict(part=4, seconds=3)), config) is None
    both = doctor.time_trouble(dict(lastPart=4, cycle=dict(part=4, seconds=1.5),
                                    stores=dict(part=4, record=5, result=0, seconds=6.3)), config)
    assert "PLC 주기가 1.5초" in both and "6.3초 가운데 5.0초를 라인 PC의 디스크 저장에" in both, both


def test_the_tool_waits_a_moment_for_what_the_gateway_says_of_a_part_that_got_no_answer(monkeypatch):
    run, begun = object.__new__(commission.Run), time.monotonic()
    old = dict(lastPart=2, lastOccurrence=7, lastReasons=["capture_unproven"])
    new = dict(old, lastOccurrence=8, lastReasons=["deadline"])
    run.health = lambda: new if time.monotonic() - begun > .3 else old
    assert asyncio.run(run.last_word(2, 7)) == new
    monkeypatch.setattr(commission, "LAST_WORD", .2)
    assert asyncio.run(run.last_word(2, 8)) is None and asyncio.run(run.last_word(3, 7)) is None


def test_the_status_of_a_part_is_handed_over_in_the_turn_that_closes_it(tmp_path, monkeypatch):
    """Not up to a second later: the commissioning tool waits 2 s for it, and the gateway may just have stood."""
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=5)
    health, handed = gateway.Health(None, config.mode), []
    monkeypatch.setattr(health, "flush", lambda force=False: handed.append((health.data["lastPart"], force)))

    async def run():
        link = PlcLink()
        task = asyncio.create_task(gateway.serve(link, config, lambda part: verdict(part.seq), health=health))
        try:
            for seq in (1, 2, 3):
                await answer(link, seq)
                await until(lambda: health.data["lastPart"] == seq and handed[-1][0] == seq)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    asyncio.run(run())
    for seq in (1, 2, 3):
        told = [force for part, force in handed if part == seq]
        assert told[0] and not any(told[1:]), (seq, told)   # once, and then once a second as before


@pytest.mark.parametrize("stores, excused", [("0.444+0.310", False), ("0.600+0.399", False), ("0.600+0.400", True)])
def test_an_attempt_is_repeated_only_for_a_store_that_can_have_made_the_part_late(tmp_path, stores, excused):
    line = Line("modbus-server", tmp_path, deadline=3.0)
    line.gateway = SimpleNamespace(lines=lambda: [f"INFO part=1 token=t result=3 error=3 seconds=2.9 hold=0.001 stores={stores}"])
    part = dict(seq=1, raised=10.0, finished=13.0)
    assert line.stood(part) == (["WAITED FOR THE DISK 1.00 s with the record of part 1"] if excused else [])
    assert line.stood() == line.stood(dict(part, seq=2)) == line.stood(dict(part, seq=11)) == []   # nothing about the part that failed


def test_a_stand_in_a_file_excuses_only_the_part_it_met(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent / "holdwatch"))
    import holdwatch
    line, said = Line("modbus-server", tmp_path), []
    line.gateway = SimpleNamespace(lines=lambda: said)
    monkeypatch.setattr(asyncio.events.Handle, "_run", asyncio.events.Handle._run)   # `watch` puts its own there
    holdwatch.watch(said.append)

    def write_text():   # the witness goes by the names on the stack
        time.sleep(.6)

    async def cycle():
        write_text()
    begun = time.monotonic()
    asyncio.run(cycle())
    ended = time.monotonic()
    assert line.stood(dict(seq=1, raised=begun + .2, finished=ended)) == said != []
    before, after = dict(seq=1, raised=begun - 2, finished=begun - .01), dict(seq=2, raised=ended + .01, finished=ended + 1)
    assert line.stood(before) == line.stood(after) == []   # the witness writes whole milliseconds


def standing(monkeypatch, status_file, native):
    """The status file cannot be written from the next status on, until the returned function is called: another
    program has it open for real, or the write stands on the disk."""
    if native:
        held = ExitStack()
        held.enter_context(shared_for_reading(status_file))
        return held.close   # a second call does nothing
    free, write = threading.Event(), gateway._write_status

    def stand(path, text):
        free.wait(30)
        write(path, text)
    monkeypatch.setattr(gateway, "_write_status", stand)
    return free.set


@pytest.mark.parametrize("native", [False, NATIVE])
def test_a_status_file_that_cannot_be_written_holds_neither_the_cycle_nor_a_part(tmp_path, monkeypatch, caplog, native):
    """For 3 s, longer than the watchdog and than the time of a part."""
    status_file = tmp_path / "state" / "gateway.json"
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=1.5, deadline=2.5, status_file=str(status_file))
    health = gateway.Health(str(status_file), config.mode)
    health.flush(force=True)
    assert health.file.wait(10)
    before = read_status(status_file)

    async def run():
        link = PlcLink()
        release, begun = standing(monkeypatch, status_file, native), time.monotonic()
        task = asyncio.create_task(gateway.serve(link, config, lambda part: verdict(part.seq), health=health))
        told = []
        try:
            seq = 0
            while time.monotonic() - begun < 3:
                seq += 1
                await answer(link, seq)
                told.append(link.words[2:3] + link.words[4:5])
                await until(lambda: health.data["lastPart"] == seq)
                assert health.data["stores"]["record"] + health.data["stores"]["result"] < 1.5, health.data["stores"]
                await asyncio.sleep(.2)
            during = read_status(status_file, now=lambda: before["updatedAt"])   # as old as the test wants it
            release()
            await until(lambda: read_status(status_file)["lastPart"] == seq)
        finally:
            release()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        return told, during, [at for at, _ in link.writes]
    told, during, writes = asyncio.run(run())
    assert len(told) >= 3 and all(words == [1, 0] for words in told), told
    longest = max(later - earlier for earlier, later in zip(writes, writes[1:]))
    assert longest < config.watchdog, longest
    assert during == before   # and its own time says how old it is
    failures = [record for record in caplog.records if "status file not written" in record.getMessage()]
    assert len(failures) == native, failures   # one line for one failure that lasts


def test_the_stores_of_a_part_keep_their_order_while_a_status_write_stands(tmp_path, monkeypatch):
    status_file, order = tmp_path / "gateway.json", []
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=5, status_file=str(status_file))
    health = gateway.Health(str(status_file), config.mode)
    record, show = receipts.Receipts._record, receipts.Receipts._store
    # The gateway of an earlier test in this process may still be storing: only the records of this one count.
    own = receipts.Receipts(None)
    receipts.Receipts(None).photo("other", "other", 9, verdict(9))

    def results(self, rows):
        time.sleep(.05)
        record(self, rows)
        if self is own:
            order.extend("result stored" if row[8] else "record stored" for row in rows)

    def shown(self, rows):
        time.sleep(.05)
        show(self, rows)
        if self is own:
            order.extend("pass stored" for row in rows if 1 in json.loads(row[6]) and row[7] is None)
    monkeypatch.setattr(receipts.Receipts, "_record", results)
    monkeypatch.setattr(receipts.Receipts, "_store", shown)
    release = standing(monkeypatch, status_file, False)

    class Frames:
        def arm(self, part):
            order.append("photo asked for")

        def __call__(self, part):
            return verdict(part.seq)

    class Link(PlcLink):
        async def write(self, words):
            if words[2] == 1 and "pass shown" not in order:
                order.append("pass shown")
            await super().write(words)

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config, Frames(), health=health, memory=dict(receipts=own)))
        try:
            await answer(link, 1)
            return link.words[2]
        finally:
            release()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    assert asyncio.run(run()) == 1
    assert order[:order.index("pass shown") + 1] == [
        "record stored", "photo asked for", "result stored", "pass stored", "pass shown"], order


@pytest.mark.parametrize("age, named", [(2, None), (9, "9초 전"), (600, "10분 전"), (7200 * 2, "4시간 전")])
def test_the_check_command_says_how_old_the_status_is(tmp_path, monkeypatch, age, named):
    status_file = tmp_path / "gateway.json"
    config = SimpleNamespace(status_file=str(status_file))
    status_file.write_text(json.dumps({"updatedAt": 1000.0}), encoding="utf-8")
    monkeypatch.setattr(doctor, "_without_status", lambda config: ("pass", "시작 전 확인은 통과했습니다."))
    monkeypatch.setattr(doctor.line_platform, "service_runs", lambda service: False)
    said = doctor._old_status(config.status_file, lambda: 1000.0 + age)
    if named is None:
        assert said is None
        return
    assert f"상태 파일이 {named}의 것이어서" in said
    state, detail = doctor.plc_check(SimpleNamespace(config=config, now=lambda: 1000.0 + age))
    assert state == "pass" and detail == f"{said} 시작 전 확인은 통과했습니다."
    monkeypatch.setattr(doctor, "_without_status", lambda config: ("fail", "포트를 이미 사용 중입니다."))
    assert doctor.plc_check(SimpleNamespace(config=config, now=lambda: 1000.0 + age))[0] == "fail"


@pytest.mark.parametrize("native", [False, NATIVE])
def test_a_log_file_that_cannot_be_written_does_not_hold_the_cycle(tmp_path, monkeypatch, caplog, native):
    """For 3 s: another program has the full log open, so that it cannot be renamed, or the write stands on the disk."""
    path, release = tmp_path / "gateway.log", threading.Event()

    class Log(RotatingFileHandler):
        def emit(self, record):
            if not native:
                release.wait(30)
            super().emit(record)
    log = Log(path, maxBytes=300 if native else 0, backupCount=4, encoding="utf-8")
    lines = gateway.LogQueue([log])
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [*root.handlers, lines])
    caplog.set_level(logging.INFO, "modu.gateway")
    logging.getLogger("modu.gateway").info("the first line %s", "." * 300)
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=1.5, deadline=2.5, status_file=str(tmp_path / "gateway.json"))
    health = gateway.Health(config.status_file, config.mode)

    async def run():
        link, seq, begun = PlcLink(), 0, time.monotonic()
        task = asyncio.create_task(gateway.serve(link, config, lambda part: verdict(part.seq), health=health))
        try:
            while time.monotonic() - begun < 3:
                seq += 1
                await answer(link, seq)
                assert link.words[2] == 1 and link.words[4] == 0, link.words
                await until(lambda: health.data["lastPart"] == seq)
                await asyncio.sleep(.2)
            return seq, [at for at, _ in link.writes]
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    try:
        if native:
            lines.flush()   # the first line is written: the next one has to rename the file
        with path.open("rb") if native else nullcontext():
            last, writes = asyncio.run(run())
            if native:
                lines.flush()
                assert not path.with_name("gateway.log.1").exists()   # the file was held indeed
    finally:
        release.set()
    longest = max(later - earlier for earlier, later in zip(writes, writes[1:]))
    assert last >= 3 and longest < config.watchdog, (last, longest)
    assert health.data["logDropped"] == 0 and lines.dropped == 0
    logging.getLogger("modu.gateway").info("the last line")
    lines.flush()
    text = path.read_text(encoding="utf-8")
    log.close()
    assert "the last line" in text
    if not native:   # nothing is lost, and the order is kept
        parts = [int(line.split("part=")[1].split()[0]) for line in text.splitlines() if " result=" in line]
        assert parts == list(range(1, last + 1)), text


def test_a_full_log_queue_drops_lines_counts_them_and_never_waits(monkeypatch, tmp_path):
    free, written = threading.Event(), []

    class Stands(logging.Handler):
        def emit(self, record):
            free.wait(30)
            written.append(record.getMessage())
    monkeypatch.setattr(gateway.LogQueue, "LINES", 5)
    log = gateway.LogQueue([Stands()])
    logger = logging.Logger("test")
    logger.addHandler(log)
    begun = time.monotonic()
    for number in range(50):
        logger.info("%d", number)
    assert time.monotonic() - begun < 1
    assert 44 <= log.dropped <= 45, log.dropped   # five wait, one may be in the hands of the thread
    health = gateway.Health(str(tmp_path / "gateway.json"), "modbus-server")
    monkeypatch.setattr(logging.getLogger(), "handlers", [log])
    health.flush(force=True)
    assert health.data["logDropped"] == log.dropped
    free.set()
    log.flush()
    assert len(written) == 50 - log.dropped and written == sorted(written, key=int), written


STOP = """
import logging, sys, time
from logging.handlers import RotatingFileHandler
import gateway

class Slow(RotatingFileHandler):
    def emit(self, record):
        time.sleep(.002)
        super().emit(record)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                    handlers=[Slow(sys.argv[1], maxBytes=5_000_000, backupCount=4, encoding="utf-8")])
gateway.configure_logging()
for number in range(400):
    gateway.LOG.info("part=%d 한글", number)
class UaError(Exception): pass
try:
    raise UaError("broken chunk")
except UaError:
    gateway.LOG.exception("connection lost")
try:
    raise ValueError("a fault")
except ValueError:
    gateway.LOG.exception("last")
"""


def test_every_line_is_in_the_log_after_a_normal_stop_in_its_order_and_its_format(tmp_path):
    path = tmp_path / "gateway.log"
    subprocess.run([sys.executable, "-c", STOP, str(path)], check=True, timeout=60,
                   env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
    lines = path.read_text(encoding="utf-8").splitlines()
    form = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} "
    assert [re.fullmatch(form + r"INFO part=(\d+) 한글", line)[1] for line in lines[:400]] == [str(n) for n in range(400)]
    assert re.fullmatch(form + "WARNING connection lost: UaError: broken chunk", lines[400]), lines[400]
    assert re.fullmatch(form + "ERROR last", lines[401]) and lines[402].startswith("Traceback") and lines[-1] == "ValueError: a fault"


def test_the_status_is_told_while_a_refusal_file_stands_on_the_disk(tmp_path, monkeypatch):
    known = refusals.Refusals(tmp_path)
    (tmp_path / "refused").mkdir()
    (tmp_path / "refused" / "1.json").write_text(
        json.dumps(dict(kind="photo", name="a.jpg", reason="http_422", at="2026-12-25")), encoding="utf-8")
    reading, free, read_text = threading.Event(), threading.Event(), gateway.Path.read_text

    def stand(self, *args, **kw):
        if self.name == "1.json":
            reading.set()
            free.wait(30)
        return read_text(self, *args, **kw)
    monkeypatch.setattr(gateway.Path, "read_text", stand)
    look = threading.Thread(target=known.look, daemon=True)
    look.start()
    try:
        assert reading.wait(10)
        told = []
        asked = threading.Thread(target=lambda: told.append(known.summary()), daemon=True)
        asked.start()
        asked.join(5)
        assert told and told[0]["refusedPhotos"] == 0
    finally:
        free.set()
    look.join(10)
    assert known.summary()["refusedPhotos"] == 1 and "1" in known
