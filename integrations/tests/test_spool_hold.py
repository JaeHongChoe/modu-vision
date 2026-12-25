"""A disk that keeps a file operation of the spool stops the gateway's PLC cycle: the gateway keeps the longest such
stop of the last part, and the commissioning record and the check command name it. The PLC is told what it was told
before."""
import asyncio
from contextlib import suppress
from dataclasses import replace
import json
import logging
import os
import threading
from types import SimpleNamespace
import time

import pytest

import commission
import commission_io
import doctor
import gateway
import receipts
from gateway import REJECT
from linesim import Line, PlcLink, lock_file_in_use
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
        ctx = SimpleNamespace(config=config, now=time.time)
        return json.loads(status_file.read_text(encoding="utf-8")), doctor.plc_check(ctx)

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
    assert state == "warn" and "스풀 파일 작업에 0.6초" in detail, detail
    assert any("part=1 " in r.getMessage() and f"hold={info['spool']['hold']:.3f}" in r.getMessage() for r in caplog.records)
    station = SimpleNamespace(ctx=SimpleNamespace(config=config))
    sentence = commission.Run.explain(station, info)
    assert sentence.index("스풀 파일 작업에 0.6초") < sentence.index("부품 기한 안에"), sentence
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


def test_a_reject_the_disk_took_too_late_leaves_the_reason_of_the_recheck(tmp_path, monkeypatch):
    """The deadline comes while the inspection thread hands the reject to the disk: the PLC is told recheck. The status
    says why, though the reject on record has no reason of its own."""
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
            await until(lambda: health.data["lastPart"] == 1)
            return dict(health.data)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    info = asyncio.run(run())
    assert (info["lastResult"], info["lastError"], info["lastOccurrence"]) == (3, gateway.E_DEADLINE, 1), info
    assert info["lastReasons"] == ["deadline"] and "부품 기한 안에" in commission.why(info["lastReasons"]), info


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
                                               "게이트웨이는 판정 결과를 저장한 뒤에만 PLC에 내보냅니다."),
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
    info = json.loads(status_file.read_text(encoding="utf-8"))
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

    def slow(self, rows):
        calls.append(rows)
        if len(calls) == call:
            time.sleep(.6)
        return store(self, rows)
    monkeypatch.setattr(receipts.Receipts, "_record", slow)
    caplog.set_level(logging.INFO, "modu.gateway")
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(tmp_path / "spool"),
                            poll=.01, watchdog=2, deadline=5)
    health = gateway.Health(None, config.mode)

    async def run():
        link = PlcLink()
        task = asyncio.create_task(gateway.serve(link, config, lambda part: verdict(part.seq), health=health))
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


@pytest.mark.parametrize("stores, excused", [("0.444+0.310", False), ("0.600+0.399", False), ("0.600+0.400", True)])
def test_an_attempt_is_repeated_only_for_a_store_that_can_have_made_the_part_late(tmp_path, stores, excused):
    line = Line("modbus-server", tmp_path, deadline=3.0)
    line.gateway = SimpleNamespace(lines=lambda: [f"INFO part=1 token=t result=3 error=3 seconds=2.9 hold=0.001 stores={stores}"])
    assert line.stood() == (["WAITED FOR THE DISK 1.00 s with the record of part 1"] if excused else [])
