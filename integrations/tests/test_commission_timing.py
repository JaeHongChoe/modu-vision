"""A slow disk or an uneven camera delay on the line PC during a commissioning run.

Neither says anything about the parts or the wiring. A run on a sound station does not fail by them, no photo
that could not be dated and no late notification counts as a trial, and a run that does fail names the reason.
The stations are those of test_commission.py: the real gateway process, the real collector, a real broker.
"""
import asyncio
import json
import os
import re
import signal
import sqlite3
import threading
import time

import pytest

import commission
import test_commission
from test_commission import setup
from test_mqtt_output import broker  # noqa: F401  (pytest fixture)

FIRST_JUDGED = commission.CLOCK_TRIGGER + 5   # the fifth camera clock cycle: the last one before part 1


on_posix = pytest.mark.skipif(os.name == "nt", reason="stops the gateway's process with a signal")


@on_posix
def test_a_gateway_that_stood_past_the_part_is_named_in_the_record(tmp_path, monkeypatch):
    """As on a line PC that stands: the gateway gets no time from the photo of part 2 on until the tool has given the part
    up. The part fails, as before, and the record names the stand and no other reason."""
    started, stopped = [], []
    start = test_commission.GatewayProcess.start

    def noted(self, *args):
        started.append(self)
        return start(self, *args)
    monkeypatch.setattr(test_commission.GatewayProcess, "start", noted)

    def stop(camera, part):
        if part == 2 and not stopped:
            process = started[-1].process
            stopped.append(process)
            process.send_signal(signal.SIGSTOP)
            threading.Timer(6.8, process.send_signal, (signal.SIGCONT,)).start()
    before_photo(monkeypatch, stop)

    async def run():
        async with setup(tmp_path / "station", "modbus-client") as (station, _, _, _):
            return await station.run(tmp_path / "report")
    report = asyncio.run(run())
    detail = report.parts[1].detail
    log = (tmp_path / "station" / "gateway.log").read_text(encoding="utf-8", errors="replace")
    assert stopped and not report.passed and report.parts[1].status == "fail" and report.restore.status == "pass", (detail, log)
    assert re.search(r"게이트웨이의 PLC 주기가 6\.\d초 동안 멈춰 있었습니다", detail) and "디스크" not in detail, (detail, log)


def hold_records(folder):
    """A disk that does not take the record of part 2 in time: the file is locked from the moment the end of part 1 is
    stored until the gateway has closed part 2."""
    def closed():
        try:
            return json.loads((folder.parent / "gateway.json").read_text(encoding="utf-8")).get("lastPart") == 2
        except (OSError, ValueError):
            return False

    def hold():
        db = sqlite3.connect(folder / "receipts.sqlite3", isolation_level=None, timeout=5)
        try:
            end = time.monotonic() + 20
            while not db.execute("select 1 from parts where part=1 and received is not null").fetchone():
                if time.monotonic() > end:
                    return
                time.sleep(.01)
            db.execute("begin exclusive")
            while not closed() and time.monotonic() < end:
                time.sleep(.01)
            db.execute("commit")
        finally:
            db.close()
    threading.Thread(target=hold, daemon=True).start()


def test_a_run_whose_part_the_disk_made_late_is_made_again_and_says_why(tmp_path, broker, monkeypatch):
    done = []

    def slow(camera, part):
        if part == 1 and not done:
            done.append(part)
            hold_records(camera.spool)
    before_photo(monkeypatch, slow)
    with pytest.warns(UserWarning, match=r"^commissioning made again: WAITED FOR THE DISK 4\.\d\d s of the 4\.\d\d s of part 2$") as told:
        test_commission.test_commission_with_broker(tmp_path, broker)
    assert done and len([w for w in told if "made again" in str(w.message)]) == 1
    text = (tmp_path / "report" / "commission.md").read_text(encoding="utf-8")
    assert "기준 부품 2 · 불합격 | 실패 | 부품이 시간 안에 끝나지 못했습니다. 마지막 부품은 4." in text and "디스크 저장에" in text, text


def armed_part(camera):
    try:
        return json.loads((camera.spool / "armed.json").read_text(encoding="utf-8")).get("part")
    except (OSError, ValueError):
        return None


def before_photo(monkeypatch, action):
    """Call action(camera, part) when the PLC fires the camera, before the photo is there."""
    shoot = test_commission.Camera.shoot

    def fired(self):
        action(self, armed_part(self))
        shoot(self)
    monkeypatch.setattr(test_commission.Camera, "shoot", fired)


def hold_outbox(path, seconds):
    """What a disk that takes this long to write does: nothing is stored in the outbox meanwhile."""
    held = threading.Event()

    def hold():
        db = sqlite3.connect(path, isolation_level=None, timeout=5)
        try:
            db.execute("BEGIN EXCLUSIVE")
            held.set()
            time.sleep(seconds)
            db.execute("COMMIT")
        finally:
            held.set()
            db.close()
    threading.Thread(target=hold, daemon=True).start()
    held.wait(5)


def commissioned(tmp_path, broker):
    """The report, its text, the triggers the PLC showed and what the broker got."""
    async def run():
        async with broker.running():
            async with setup(tmp_path / "station", "modbus-client", broker.config) as (station, plc, _, _):
                report = await station.run(tmp_path / "report")
                return report, [seq for seq, _ in plc.seen if seq]
    report, seen = asyncio.run(run())
    text = (tmp_path / "report" / "commission.md").read_text(encoding="utf-8")
    log = (tmp_path / "station" / "gateway.log").read_text(encoding="utf-8", errors="replace")
    notices = "\n".join(f"broker {at} trigger={m['trigger']} late={m['late']}"
                        for at, m in zip(broker.arrived, broker.messages))
    return report, f"{text}\n{notices}\n{log}", seen


def test_a_notification_held_up_before_part_1_does_not_fail_the_run(tmp_path, broker, monkeypatch):
    """The two chance failures on Windows: the notification of the last camera clock cycle was stored more than
    a second late, and the one of part 1 stood behind it."""
    done = []

    def slow(camera, part):
        if part == FIRST_JUDGED and not done:
            done.append(part)
            hold_outbox(broker.config["outbox"], 1.6)
    before_photo(monkeypatch, slow)
    report, text, seen = commissioned(tmp_path, broker)
    assert done and report.passed, text
    late = {m["trigger"]: m["late"] for m in broker.messages}
    assert late[FIRST_JUDGED] is True and late[1] is False, text
    assert seen.count(1) == 1 and "다시 촬영" not in text, text


def test_a_late_notification_of_a_part_is_never_counted_and_the_part_is_photographed_again(
        tmp_path, broker, monkeypatch):
    done = []

    def slow(camera, part):
        if part == 1 and not done:
            done.append(part)
            hold_outbox(broker.config["outbox"], 1.6)
    before_photo(monkeypatch, slow)
    report, text, seen = commissioned(tmp_path, broker)
    assert done and report.passed, text
    assert [m["late"] for m in broker.messages if m["trigger"] == 1] == [True, False], text
    assert seen.count(1) == 2, text
    # Never in silence: how late it was, and that the outbox's store was slow.
    assert re.search(r"지연 알림\(발행까지 [1-9]\.\d\d초 · 대기열 저장 [1-9]\.\d\d초\)으로 다시 촬영", report.parts[0].detail), text


def test_notifications_that_stay_late_fail_the_run_with_their_reason(tmp_path, broker, monkeypatch):
    before_photo(monkeypatch, lambda camera, part: part == 1 and hold_outbox(broker.config["outbox"], 1.6))
    report, text, seen = commissioned(tmp_path, broker)
    assert not report.passed and report.mqtt.status == "fail" and report.restore.status == "pass", text
    assert re.search(r"PLC 결과와 같지만 늦게 발행되어 지연 알림\(late=true\)이 되었습니다\(발행까지 [1-9]\.\d\d초 · 대기열 저장 "
                     r"[1-9]\.\d\d초 · 허용 1초\)", report.mqtt.detail), text
    assert seen.count(1) == commission.ATTEMPTS, text


def test_a_part_whose_photo_cannot_be_dated_is_photographed_again(tmp_path, broker, monkeypatch):
    """The photo of part 2 arrives 30 ms sooner than any before it: the delay known so far held a wait, so the
    camera clock check starts over and the part is a recheck."""
    from test_collector import LAG, ScriptedSource
    shot, offset = ScriptedSource.shot, [.03]

    def sooner(camera, part):
        if part == 2:
            offset[0] = 0.0
    before_photo(monkeypatch, sooner)
    monkeypatch.setattr(ScriptedSource, "shot",
                        lambda self, arrived, **kw: shot(self, arrived, **{"lag": LAG + offset[0], **kw}))
    report, text, seen = commissioned(tmp_path, broker)
    assert report.passed, text
    assert seen.count(2) == 2 and "카메라 시각 확인이 풀려 다시 촬영" in report.parts[1].detail, text
    answers = [(m["verdict"], m["reasons"]) for m in broker.messages if m["trigger"] == 2]
    assert answers[0] == ("재검", ["camera_clock_unverified"]) and answers[1][0] == "불합격", text


def test_a_camera_clock_that_never_holds_is_named_in_the_record(tmp_path, broker, monkeypatch):
    """Every photo of part 2 comes sooner than all before it: the part is never judged, and the record says why."""
    from test_collector import LAG, ScriptedSource
    shot, offset = ScriptedSource.shot, [.2]

    def sooner(camera, part):
        if part == 2:
            offset[0] -= .03
    before_photo(monkeypatch, sooner)
    monkeypatch.setattr(ScriptedSource, "shot",
                        lambda self, arrived, **kw: shot(self, arrived, **{"lag": LAG + offset[0], **kw}))
    report, text, seen = commissioned(tmp_path, broker)
    assert not report.passed and report.parts[1].status == "fail" and report.restore.status == "pass", text
    assert "카메라 시각 확인이 풀려" in report.parts[1].detail, text
    assert "camera_clock_unverified" in report.parts[1].detail, text
    assert seen.count(2) == commission.ATTEMPTS, text
