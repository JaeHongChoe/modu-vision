"""A disk that keeps a file operation of the spool stops the gateway's PLC cycle: the gateway keeps the longest such
stop of the last part, and the commissioning record and the check command name it. The PLC is told what it was told
before."""
import asyncio
from contextlib import suppress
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
from linesim import PlcLink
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
