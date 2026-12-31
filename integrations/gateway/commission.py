"""Witnessed, isolated commissioning of the installed gateway and collector. See the commissioning manual."""
import argparse
import asyncio
from contextlib import ExitStack
from pathlib import Path
import re
import secrets
import sys
import time
import tomllib

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":  # Installed Windows entry point runs with -I.
    sys.path[:0] = [str(HERE), str(HERE.parent / "collector")]

import commission_io as io
from commission_io import CheckFailed, LateNotice
from modu_line import PASS_WITHHELD, Client
from commission_report import Report, RESULTS, digest
import doctor
import line_platform

LABELS = {"config": "설정", "key-file": "키 파일", "certificate": "인증서", "line-key": "라인 키",
          "clock": "시각", "plc": "PLC", "camera": "카메라", "spool": "스풀", "part-code": "부품 코드",
          "mqtt-tls": "MQTT 전송 보호", "mqtt": "MQTT 연결", "services": "서비스"}
VERDICTS = {1: "합격", 2: "불합격", 3: "재검"}
E_SYNC, E_UNARMED = 1, 2
# The server's commissioning window: opened for this long and renewed well before it ends.
WINDOW_SECONDS = 120
RENEW_SECONDS = 30
# A triggered camera's clock is verified after five frames that agree on the delay (collector.Clock).
# Camera clock cycles use trigger numbers above the trials' and never count as reference parts.
CLOCK_CYCLES = 8
CLOCK_TRIGGER = 60000
STATUS_WAIT = 10  # the gateway and the collector write their status files about once a second
LAST_WORD = 2   # for what the gateway says of a part that got no answer in time
NOTICES_WAIT = 45  # broker log-in after a restart, and everything that still waits in the outbox
# A reference part is photographed again when its answer says nothing about the part or the wiring: a recheck
# because the camera clock check has to start over, or a notification the outbox could not publish in time.
ATTEMPTS = 3
CLOCK_LOST = "camera_clock_unverified"
# Reasons that a stop of the gateway's cycle in a file operation of the spool can cause: the part ran out of time (the
# photo or the answer may have come too late as well), a heartbeat stood, or the cycle ended and found the trigger still
# raised when it started again.
SPOOL_REASONS = {"deadline", "no_photo", "plc_sync", "withdrawn", "inspection_error", "not_armed"}


def elapsed(start):
    return (time.monotonic() - start) * 1000


# One sentence for each reason in the gateway's status file (lastReasons), then for the reasons of the line client
# and of the inspection server that a commissioning run can meet. Any other server reason is named by its code.
REASONS = {
    CLOCK_LOST: "카메라 시각 확인이 풀려 이 부품을 검사하지 못하고 재검으로 처리했습니다"
                f"(사유 {CLOCK_LOST}). 사진 전달 지연이 20 ms 넘게 흔들리는지, 카메라가 다시 연결되었는지 확인하십시오.",
    "deadline": "부품 기한 안에 판정을 마치지 못했습니다. 검사 서버의 응답 시간과 부품 기한을 확인하십시오.",
    "no_photo": "부품 기한 안에 카메라 사진이 들어오지 않았습니다. 카메라 트리거 배선, 수집기 상태와 사진 전송 시간을 확인하십시오.",
    "withdrawn": "검사가 끝나기 전에 PLC가 이 부품의 트리거를 내렸습니다. PLC의 부품 타이머와 트리거 유지 조건을 확인하십시오.",
    "plc_unconfirmed": "결과를 쓰기 직전에 PLC가 이 부품을 유지하고 있다는 확인이 없었습니다. PLC 프로그램의 단계와 발생 번호를 확인하십시오.",
    "capture_unproven": "모델은 합격으로 판정했으나 이 버전은 합격을 내보내지 않으므로 재검으로 낮췄습니다.",
    "model_unverified": "합격 응답의 모델이 주소에 지정한 모델과 다릅니다. 검사 서버의 운영 모델과 주소를 확인하십시오.",
    "answer_incomplete": "합격 응답에 모델이나 판정 기준이 없습니다. 검사 서버의 버전을 확인하십시오.",
    "answer_unconfirmed": "합격 응답이 이 부품, 모델과 판정 기준을 모두 확인하지 못했습니다. 검사 서버와 게이트웨이의 버전을 확인하십시오.",
    "second_frame": "한 부품에 사진이 두 장 들어왔습니다. 카메라 트리거 신호가 한 번만 나가는지 확인하십시오.",
    "code_unreadable": "부품 코드를 읽지 못했습니다. 코드가 가려지지 않았는지와 초점, 조명을 확인하십시오.",
    "code_conflict": "한 부품에서 서로 다른 부품 코드를 읽었습니다. 촬영 범위에 다른 부품의 코드가 없는지 확인하십시오.",
    "code_configuration": "게이트웨이와 수집기의 부품 코드 설정이 다릅니다. 두 설정 파일의 part_code를 같은 값으로 맞추십시오.",
    "part_unverified": "합격 응답의 부품 번호가 보낸 번호와 다릅니다. 검사 서버의 주소와 버전을 확인하십시오.",
    "not_armed": "대기 확인 없이 트리거가 올라왔습니다. PLC 시운전 프로그램의 트리거 순서를 확인하십시오.",
    "plc_sync": "검사 중에 PLC 연결 또는 하트비트가 끊겼습니다. PLC 통신 상태를 확인하십시오.",
    "inspection_error": "사진을 읽지 못했거나 검사 요청을 마치지 못했습니다. 게이트웨이 로그의 원인 문장을 확인하십시오.",
    "server_unavailable": "검사 서버에 연결하지 못했거나 서버가 요청을 처리하지 못했습니다. 서버 상태와 네트워크를 확인하십시오.",
    "invalid_response": "검사 서버의 응답을 검증하지 못했습니다. 검사 서버의 주소와 버전을 확인하십시오.",
    "commissioning_unconfirmed": "검사 서버가 이 판정을 시운전 기록으로 확인하지 않았습니다. 게이트웨이와 검사 서버의 버전을 확인하십시오.",
    "commissioning_closed": "서버의 시운전 기간이 닫혀 재검으로 답했습니다. 시운전을 새로 시작하십시오.",
    "inference_busy": "검사 서버가 다른 사진을 판정하고 있어 이 부품을 판정하지 않고 재검으로 답했습니다. 다른 라인과 검사가 "
                      "멈춘 뒤 다시 시험하십시오.",
    "no_completion_signal": "모델은 합격으로 보았으나 사진 파일의 저장이 끝났는지 확인할 수 없어 재검으로 답했습니다. "
                            "사람이 부품과 사진을 확인하십시오.",
    "timeout": "검사 서버가 제한 시간 안에 판정하지 못해 재검으로 답했습니다. 모델의 처리 시간과 서버 부하를 확인하십시오.",
}


def why(reasons):
    """The sentence for a recheck, from what the gateway's status file says about it."""
    known = [str(reason) for reason in reasons or ()]
    # The client's reason, when there is one, is more exact than inspection_error.
    for reason in sorted(known, key=lambda reason: reason == "inspection_error"):
        if reason in REASONS:
            return REASONS[reason]
        if re.fullmatch(r"http_\d{3}", reason):
            return (f"검사 서버가 요청을 거절했습니다(HTTP {reason[5:]}). 라인 키, 검사 서버 주소와 사진 형식을 "
                    "확인하십시오.")
    code = next((reason for reason in known if re.fullmatch(r"[A-Za-z0-9_]{1,60}", reason)), None)
    return (f"검사 서버가 재검으로 답했습니다(사유 코드 {code or '없음'}). 서버 결정 기록의 사유를 확인하십시오.")


class ClockLost(CheckFailed):
    """The camera clock check has to start over: this part's photo could not be dated."""


def words(values):
    return "상태 워드 " + " / ".join(str(values[i]) for i in (0, 1, 2, 4))


def model_text(info):
    model = info.get("lastModel") or {}
    return (f"모델 {model.get('id') or '없음'} · 모델 버전 {model.get('version') or '없음'}"
            f" · 판정 기준 {model.get('policy') or '없음'}")


def camera_keys(camera):
    return ["camera"] + (["code_camera"] if "code_camera" in camera else [])


def triggered(camera):
    """The camera sections whose frames need a verified camera clock: hardware and software triggers."""
    return [key for key in camera_keys(camera)
            if camera[key].get("trigger", "hardware" if camera[key]["kind"] == "genicam" else "free") != "free"]


def free_running(camera):
    return len(triggered(camera)) < len(camera_keys(camera))


def prompt(seq, expected):
    print(f"{seq}회 · {expected} 부품을 놓고 Enter 키를 누르십시오. 중단하려면 q를 입력하십시오.")
    if input().strip():
        raise CheckFailed("작업자가 중단했습니다.")


def station_config(path):
    if line_platform.WINDOWS:
        line_platform.require_config(path)
    values = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    if (values.keys() - {"mode", "host", "port", "route"}
            or values.get("mode") not in (*io.AREAS, "modbus-client")
            or not isinstance(values.get("host"), str) or not values["host"].strip()
            or type(values.get("port")) is not int or not 0 < values["port"] <= 65535):
        raise CheckFailed("시운전 전용 PLC 연결 설정을 확인하십시오.")
    return values


class Run:
    def __init__(self, config_dir, expected, *, prepare=prompt, service=io.service, simulated=False):
        self.folder = Path(config_dir)
        self.ctx = doctor.Context(self.folder / "site.toml", self.folder / "camera.toml", self.folder / "key.env")
        self.station = self.folder / "commission.toml"
        self.report = Report(expected, simulated)
        self.prepare, self.service = prepare, service
        self.simulated = simulated
        self.seen = set()
        self.observer = None
        self.mqtt_ms = 0
        self.requested = False
        self.stopped = False
        # One run id binds the server window, the gateway's commissioning mode and every notification.
        self.run_id = secrets.token_hex(8)
        self.client = None
        self.window_open = False
        self.window_error = None
        self.commissioning = False   # the gateway may be in commissioning mode
        self.clock_cycles = 0        # camera clock cycles run so far (trigger numbers CLOCK_TRIGGER + n)
        self.clock_decisions = set()
        self.restoring = False       # no trigger cycles while services and the gateway are put back

    def preflight(self):
        start = time.monotonic()
        if line_platform.WINDOWS:
            line_platform.require_cold_boot()
        checks, failed = doctor.run(self.ctx, services=line_platform.WINDOWS and not self.simulated)
        self.report.checks = [(LABELS[name], RESULTS[state]) for name, state, _ in checks]
        if failed or any(state == "skip" for name, state, _ in checks if name in ("camera", "plc", "spool")):
            raise CheckFailed("점검 명령에서 실패하거나 확인하지 못한 항목을 먼저 해결하십시오.")
        cfg = self.ctx.config
        if not cfg.spool or not cfg.status_file or not self.ctx.camera.get("status_file"):
            raise CheckFailed("스풀과 두 서비스의 상태 파일을 설정하십시오.")
        if cfg.deadline <= cfg.watchdog + 2 * cfg.poll:
            raise CheckFailed("부품 기한 안에 하트비트 중단을 확인할 수 없습니다.")
        self.endpoint = station_config(self.station)
        io.require_separate_block(cfg)
        self.report.describe(self.ctx, self.station, self.endpoint["mode"], self.run_id)
        if not cfg.mqtt:
            self.report.mqtt.finish("설정하지 않음", status="skip")
        self.report.doctor.finish("세부 점검 내역 참조", elapsed(start))

    def explain(self, info):
        """Why the last part was a recheck. A stop of the gateway in the spool's files is named before the rest."""
        reasons = info.get("lastReasons") or []
        if not SPOOL_REASONS & set(reasons):
            return why(reasons)
        stood = doctor.spool_trouble(info, self.ctx.config)
        if stood:
            return f"{stood} {why(reasons)}"
        took = doctor.time_trouble(info, self.ctx.config)
        # Then the line PC took the time, not the inspection server or the camera.
        return f"부품이 시간 안에 끝나지 못했습니다. {took}" if took else why(reasons)

    def health(self):
        return doctor._status_file(self.ctx.config.status_file, time.time) or {}

    def collector_status(self, key):
        path = Path(self.ctx.camera["status_file"])
        return doctor._status_file(path.with_suffix(".code.json") if key == "code_camera" else path, time.time) or {}

    async def camera_ready(self):
        # A free-running collector must re-establish a steady capture clock after restart.
        camera = self.ctx.camera
        keys = camera_keys(camera)
        async with asyncio.timeout(45):
            for key in keys:
                path = Path(camera["status_file"])
                if key == "code_camera":
                    path = path.with_suffix(".code.json")
                settings = camera[key]
                free = settings.get("trigger", "hardware" if settings["kind"] == "genicam" else "free") == "free"
                while True:
                    status = doctor._status_file(path, time.time) or {}
                    if status.get("camera") == "up" and (not free or status.get("frames", 0) >= 8):
                        break
                    await asyncio.sleep(.1)
        if self.commissioning and not self.restoring:
            await self.verify_camera_clock()

    async def verify_camera_clock(self):
        """After a collector start, and after a part without a photo, a triggered camera's first frames are rechecks
        until its clock is verified (camera_clock_unverified). Trigger cycles with whatever part is in place verify it before any trial.
        They run only in commissioning mode, so their results reach only the commissioning topic."""
        keys = triggered(self.ctx.camera)
        if not keys:
            return
        cfg = self.ctx.config

        for cycle in range(CLOCK_CYCLES + 1):
            # What the collector wrote before this moment says nothing about the last photo.
            since = time.time()
            states = [await self.written(lambda: self.collector_status(key), since) for key in keys]
            if all(state.get("clockVerified") for state in states):
                return
            if cycle == CLOCK_CYCLES:
                break
            self.clock_cycles += 1
            self.report.clock_cycles = self.clock_cycles
            seq = CLOCK_TRIGGER + self.clock_cycles
            await self.idle()
            await self.trigger(seq, 1)
            frame = await self.wait(lambda s: s.trigger == seq and s.words[:2] == [seq, 0], cfg.deadline + 1)
            if any(frame.words[5:13]):
                # A cycle whose photo the server judged: it must also stay off the production topic.
                self.clock_decisions.add("".join(f"{word:04x}" for word in frame.words[5:13]))
            await self.idle()
        raise CheckFailed(f"트리거 {CLOCK_CYCLES}회 뒤에도 카메라 시각을 확인하지 못했습니다. 카메라 타임스탬프 설정과 "
                          "카메라와 PC 사이의 네트워크 지연을 확인하십시오.")

    @staticmethod
    async def written(read, since, match=lambda status: True, timeout=STATUS_WAIT):
        """A status file its service wrote after ``since`` (time.time()) and that satisfies ``match``."""
        try:
            async with asyncio.timeout(timeout):
                while True:
                    status = read()
                    if status.get("updatedAt", 0) > since and match(status):
                        return status
                    await asyncio.sleep(.05)
        except TimeoutError:
            raise CheckFailed("서비스 상태 파일이 갱신되지 않습니다. 게이트웨이와 수집기를 확인하십시오.") from None

    async def notices_settled(self):
        """Nothing stands before the next notification: behind another one, or without a broker connection, the
        gateway marks it late whatever the part."""
        if not self.observer:
            return
        waiting, active = time.monotonic(), self.report.active
        self.report.active = self.report.mqtt
        try:
            await self.written(self.health, time.time(), lambda info: (info.get("mqtt") or {}).get("connected")
                               and info["mqtt"].get("settled"), NOTICES_WAIT)
        except CheckFailed:
            raise CheckFailed("게이트웨이가 앞선 MQTT 알림을 모두 보내지 못했습니다. 브로커 연결과 라인 PC의 디스크를 "
                              "확인하십시오.") from None
        self.report.active = active
        self.mqtt_ms += elapsed(waiting)

    async def wait(self, match, timeout=15):
        """The first frame that matches. The time is looked at between two reads: one that is cut short leaves its answer on
        the connection, and the next exchange, for instance the one that lowers the trigger, takes it for its own."""
        until = time.monotonic() + timeout
        while True:
            if self.window_error:
                raise CheckFailed("서버의 시운전 기간을 연장하지 못했습니다.")
            frame = await self.plc.read()
            if frame.unsafe:
                raise CheckFailed(f"PLC가 금지된 결과를 감지했습니다. {words(frame.words)}")
            if match(frame):
                return frame
            if time.monotonic() >= until:
                raise TimeoutError
            await asyncio.sleep(.005)

    async def idle(self):
        if self.requested:
            await self.plc.request(0, 0)
            self.requested = False

        def ready(frame):
            w = frame.words
            return frame.trigger == 0 and w[:3] == [0, 0, 3] and w[4] == 0

        first = await self.wait(ready, 30)
        return await self.wait(lambda s: ready(s) and s.scan != first.scan and s.heartbeat != first.heartbeat
                               and s.words[3] != first.words[3])

    async def trigger(self, seq, operation):
        # Claim the request only after observing the independent physical permit.
        before = await self.plc.read()
        if before.trigger or before.unsafe or before.words[:3] != [0, 0, 3] or before.words[4]:
            raise CheckFailed("PLC가 대기 상태가 아닙니다.")
        self.requested = True
        start = time.monotonic()
        await self.plc.request(seq, operation)
        return start

    async def gateway_agrees(self, seq, frame, decision=None):
        """The gateway's own record of this trigger must equal, word for word, what the PLC received. The same part
        number may have been photographed before: the PLC's occurrence number tells the two apart."""
        occurrence = frame.words[14]
        async with asyncio.timeout(5):
            while True:
                info = self.health()
                if (info.get("lastPart") == seq and occurrence in (0, info.get("lastOccurrence"))
                        and (decision is None or info.get("lastDecisionId") == decision)):
                    break
                await asyncio.sleep(.05)
        if (info.get("lastResult"), info.get("lastError")) != (frame.words[2], frame.words[4]):
            raise CheckFailed(f"PLC가 받은 결과·오류 워드가 게이트웨이 기록과 다릅니다. {words(frame.words)} · "
                              f"게이트웨이 {info.get('lastResult')} / {info.get('lastError')}")
        return info

    async def last_word(self, seq, earlier):
        """What the gateway says of this part, whose time is over here, or None. ``earlier`` is the occurrence before it.
        A gateway that stood closes the part when it goes on, a moment after this side has given up."""
        until = time.monotonic() + LAST_WORD
        while True:
            info = self.health()
            if info.get("lastPart") == seq and info.get("lastOccurrence") != earlier and info.get("lastReasons"):
                return info
            if time.monotonic() >= until:
                return None
            await asyncio.sleep(.05)

    async def received(self, seq):
        """What the PLC program says it took for this trigger: only then does the result count as delivered."""
        until = time.monotonic() + 5
        while time.monotonic() < until:
            info = self.health()
            if info.get("lastPart") == seq and info.get("lastReceived") is not None:
                self.report.program(info.get("plcProgram"))
                return info["lastReceived"]
            await asyncio.sleep(.05)
        return "unknown"

    async def enter_commissioning(self):
        """Restart the gateway into commissioning mode for this run and confirm it."""
        instance = self.health().get("instance")
        self.commissioning = True
        await asyncio.to_thread(self.service, "gateway", "restart", self.run_id)
        async with asyncio.timeout(45):
            while True:
                info = self.health()
                if (info.get("instance") not in (None, instance) and info.get("connected")
                        and info.get("commissioning") == self.run_id):
                    return
                await asyncio.sleep(.05)

    async def leave_commissioning(self):
        """Restart the gateway in production and confirm it left commissioning mode."""
        instance = self.health().get("instance")
        await asyncio.to_thread(self.service, "gateway", "restart")
        async with asyncio.timeout(45):
            while True:
                info = self.health()
                if (info.get("instance") not in (None, instance) and info.get("connected")
                        and info.get("commissioning") is None):
                    self.commissioning = False
                    return
                await asyncio.sleep(.05)

    async def renew(self):
        try:
            while True:
                await asyncio.sleep(RENEW_SECONDS)
                await asyncio.to_thread(self.client.commissioning_window, self.run_id, WINDOW_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.window_error = type(error).__name__

    async def inspect(self, seq, step, expected, *, unreadable=False):
        report = self.report
        report.active = step
        if unreadable and not self.ctx.config.part_code:
            raise CheckFailed("부품 코드 판독이 꺼져 있어 확인할 수 없습니다.")
        await asyncio.to_thread(self.prepare, seq, "코드를 가린" if unreadable else expected)
        again = []
        for attempt in range(1, ATTEMPTS + 1):
            report.active = step
            # The operator may have taken minutes: the check holds now, or trigger cycles make it hold.
            await self.verify_camera_clock()
            await self.notices_settled()
            try:
                await self.trial(seq, step, expected, unreadable, again)
                return
            except (ClockLost, LateNotice) as reason:
                again.append("카메라 시각 확인이 풀려" if isinstance(reason, ClockLost) else
                             f"지연 알림({reason.cause})으로")
                if attempt == ATTEMPTS:
                    raise
                report.repeats += 1
                await self.idle()

    async def trial(self, seq, step, expected, unreadable, again):
        """One photo of the part in place. ``again``: why the earlier photos of this part did not count."""
        report = self.report
        before = await self.idle()
        earlier = self.health().get("lastOccurrence")
        start = await self.trigger(seq, 4 if unreadable else 1)
        try:
            frame = await self.wait(lambda s: s.trigger == seq and s.words[:2] == [seq, 0],
                                    self.ctx.config.deadline + 1)
        except TimeoutError:
            info = await self.last_word(seq, earlier)
            if info is None:
                raise
            # The gateway gave the part up without an answer for it, or too late: a heartbeat or its cycle stood.
            sentence = self.explain(info)
            step.finish(sentence, elapsed(start), "fail")
            raise CheckFailed(sentence) from None
        duration = elapsed(start)
        w = frame.words
        decision = "".join(f"{word:04x}" for word in w[5:13])
        actual = VERDICTS.get(w[2], "알 수 없음")
        repeated = "".join(f" · {cause} 다시 촬영" for cause in again)
        detail = f"{actual} · {words(w)}"
        # No camera shows for which trigger it made a photo, so no part is passed: a good part is a recheck
        # with that reason, here as in production.
        held = expected == "합격"
        answer = "재검" if held else expected

        def refuse(sentence, kind=CheckFailed):
            step.finish(f"{sentence} · {detail}{repeated}", duration, "fail")
            raise kind(sentence)

        # Match the result word, the error word and all eight decision words to the running gateway.
        try:
            info = await self.gateway_agrees(seq, frame)
        except CheckFailed as problem:
            step.finish(str(problem), duration, "fail")
            raise
        except TimeoutError:
            refuse("게이트웨이 상태 파일에서 이 부품의 기록을 찾지 못했습니다. 게이트웨이 서비스와 상태 파일을 확인하십시오.")
        reasons = info.get("lastReasons") or []
        if w[2] == 3 and CLOCK_LOST in reasons:
            if not w[4]:  # judged, with an undated photo of the code camera
                self.clock_decisions.add(decision)
            refuse(REASONS[CLOCK_LOST], ClockLost)
        if w[4]:
            refuse(self.explain(info))
        if not any(w[5:13]) or w[5:13] == before.words[5:13] or decision in self.seen:
            refuse("결정 ID가 비어 있거나 앞선 부품의 것과 같습니다. PLC 상태 영역의 연결을 확인하십시오.")
        if info.get("lastDecisionId") != decision:
            refuse("PLC가 받은 결정 ID가 게이트웨이 기록과 다릅니다. PLC 상태 영역의 연결을 확인하십시오.")
        self.seen.add(decision)
        if actual != answer:
            refuse(self.explain(info) if actual == "재검" else
                   f"판정이 예상과 다릅니다(예상 {expected}). 기준 부품과 모델의 판정 기준을 확인하십시오.")
        if duration > self.ctx.config.deadline * 1000:
            refuse("결과가 부품 기한보다 늦게 도착했습니다. PLC 스캔 시간과 통신 지연을 확인하십시오.")
        if info.get("codeUnreadable") is not unreadable:
            refuse("코드를 가린 부품의 재검 사유가 코드 판독 실패가 아닙니다. 코드가 완전히 가려졌는지 확인하십시오."
                   if unreadable else REASONS["code_unreadable"])
        if held:
            if (reasons or [None])[0] not in PASS_WITHHELD:
                refuse("모델이 합격으로 판정한 재검이 아닙니다(첫 사유가 capture_unproven 또는 line_pass_not_released여야 "
                       f"합니다). {self.explain(info)}")
            detail += " · 이 버전은 합격을 내보내지 않으므로 합격 대신 재검"
        received = await self.received(seq)
        if received != w[2]:
            detail += f" · 받은 결과 {'미확인' if received == 'unknown' else received}"
            refuse("게이트웨이가 PLC의 결과 수신 확인(단계 3과 받은 결과)을 받지 못했습니다." if received == "unknown" else
                   f"PLC 프로그램이 받은 결과({received})가 게이트웨이가 보낸 결과({w[2]})와 다릅니다. 결과를 "
                   "배출기에 넘기는 변수와 배선을 확인하십시오.")
        step.finish(f"{detail} · 결정 ID와 결과·오류 워드 일치 · 받은 결과 {received} · {model_text(info)}{repeated}", duration)
        await self.idle()
        if self.observer:
            report.active = report.mqtt
            waiting = time.monotonic()
            try:
                await asyncio.to_thread(self.observer.verify, decision, seq, answer, unreadable)
            except LateNotice:
                # A late notification is never taken for agreement: say how late it was and what was slow.
                def sent(info):
                    last = (info.get("mqtt") or {}).get("last") or {}
                    return last.get("trigger") == seq and last.get("stored") is not None
                info = await self.written(self.health, time.time(), sent)
                raise LateNotice(info["mqtt"]["last"]) from None
            self.mqtt_ms += elapsed(waiting)

    async def interrupt(self, seq, restart):
        step = self.report.restart if restart else self.report.loss
        self.report.active = step
        await self.idle()
        if not self.health().get("instance"):
            raise CheckFailed("실행 중인 게이트웨이 버전을 확인하십시오.")
        free = free_running(self.ctx.camera)
        if restart and free:
            # A free-running camera would answer the held part before the restart; it restarts with the gateway.
            self.stopped = True
            await asyncio.to_thread(self.service, "collector", "stop")
        earlier = self.health().get("lastOccurrence")
        start = await self.trigger(seq, 3 if restart else 2)
        try:
            busy = await self.wait(lambda s: s.trigger == seq and s.words[:2] == [seq, 1],
                                   self.ctx.config.deadline)
        except TimeoutError:
            info = await self.last_word(seq, earlier) or {}
            took = doctor.spool_trouble(info, self.ctx.config) or doctor.time_trouble(info, self.ctx.config)
            if not took and not restart and (await self.plc.read()).words[4] == E_SYNC:
                # The gateway may not even have begun the part: then its status says nothing of it.
                took = (f"게이트웨이가 PLC 하트비트 감시 시간({self.ctx.config.watchdog:g}초) 안에 이 상태를 알리지 못했습니다. 이 항목은 "
                        "트리거와 함께 PLC 하트비트를 멈춥니다. 라인 PC의 부하와 디스크 상태, PLC 통신 상태를 확인하십시오.")
            raise CheckFailed("검사 중 상태(준비 1)가 되지 않아 이 항목을 시험하지 못했습니다. "
                              + (took or "게이트웨이는 부품을 디스크에 기록한 뒤에만 이 상태를 알립니다. 라인 PC의 디스크 상태와 스풀 "
                                           "폴더의 백신 검사 설정을 확인하십시오.")) from None
        if restart:
            await self.enter_commissioning()
            if free:
                await self.resume_camera()
            # The camera runs and the PLC may photograph a re-inspection of the held trigger from now on.
            await self.plc.request(seq, 5)

        # The test ladder holds the part across the interruption. A timeout, empty
        # read, or the old busy frame is never evidence of a safe answer.
        def finished(frame):
            w = frame.words
            if frame.trigger != seq or w[2] == 1:
                raise CheckFailed(f"트리거 유지 또는 합격 차단 실패 · {words(w)}")
            if not restart and frame.heartbeat != busy.heartbeat:
                raise CheckFailed("PLC 하트비트가 멈추지 않았습니다.")
            return w[1:3] == [0, 3] and ((w[0] == 0 and w[4] == E_SYNC)
                                        or (restart and w[0] == seq and w[4] == E_UNARMED))

        safe = await self.wait(finished, self.ctx.config.watchdog + 10)
        safe = await self.wait(lambda s: finished(s) and s.words[3] != safe.words[3])
        if restart:
            # Watch a full part deadline with the camera running: the held trigger must not be inspected again.
            until = time.monotonic() + self.ctx.config.deadline + 1
            while time.monotonic() < until:
                frame = await self.wait(lambda s: True)
                if not finished(frame):
                    raise CheckFailed(f"재시작한 게이트웨이가 유지된 트리거를 다시 검사했습니다 · {words(frame.words)}")
                safe = frame
                await asyncio.sleep(.02)
        await self.gateway_agrees(seq, safe)
        observed = "준비 안 됨" if safe.words[4] == E_SYNC else "재검"
        camera = " · 카메라 작동 중 재검사 없음" if restart else ""
        step.finish(f"검사 중 확인 후 {observed} · {words(safe.words)} · 결과·오류 워드 일치{camera}",
                    elapsed(start))
        await self.idle()

    async def exercise(self):
        r = self.report
        r.active = r.ready
        start = time.monotonic()
        await self.camera_ready()
        await self.idle()
        if self.health().get("mode") != self.ctx.config.mode:
            raise CheckFailed("게이트웨이 상태와 설정이 다릅니다.")
        r.ready.finish("PLC 스캔과 양쪽 하트비트 확인", elapsed(start))
        n = len(r.parts)
        for i, (step, expected) in enumerate(zip(r.parts, r.expected), 1):
            await self.inspect(i, step, expected)
        # No image may finish either interruption trial before the fault is induced.
        r.active = r.loss
        await self.idle()
        self.stopped = True
        await asyncio.to_thread(self.service, "collector", "stop")
        await self.interrupt(n + 1, False)
        # The camera runs through the restart trial, so a held trigger could really be re-inspected.
        await self.resume_camera()
        await self.interrupt(n + 2, True)
        r.active = r.code
        # The part of the restart trial was never photographed. The collector does not take the next photo for the
        # next part's, opens the camera again and starts its clock check over.
        await self.idle()
        await self.verify_camera_clock()
        await self.inspect(n + 3, r.code, "재검", unreadable=True)
        if self.observer:
            leaked = self.observer.leaked(self.seen | self.clock_decisions)
            if leaked:
                r.active = r.mqtt
                raise CheckFailed("시운전 결과가 운영 주제로 발행되었습니다.")
            r.mqtt.finish(f"시운전 주제에서 PLC와 {n + 1}건 일치 · 운영 주제 발행 없음 · QoS 1 · 구독 및 대조 시간",
                          self.mqtt_ms)

    async def resume_camera(self):
        await asyncio.to_thread(self.service, "collector", "start")
        self.stopped = False
        await self.camera_ready()

    async def restore(self):
        # Attempt each recovery independently, including on cancellation.
        self.restoring = True
        start = time.monotonic()
        failed = False
        if self.requested:
            try:
                await self.plc.request(0, 0)
                self.requested = False
                # While lowering after a recorded trip, the PLC can still
                # show the latched fault for the rest of its current scan.
                async with asyncio.timeout(3):
                    while (await self.plc.read()).trigger:
                        await asyncio.sleep(.01)
            except Exception:
                failed = True
        if self.commissioning:
            try:
                await self.leave_commissioning()
            except Exception:
                failed = True
        if self.stopped:
            try:
                await self.resume_camera()
            except Exception:
                failed = True
        try:
            await self.idle()
            await self.camera_ready()
            for path in (self.ctx.site_path, self.ctx.camera_path, self.station):
                if digest(path) != self.report.hashes[path.name]:
                    failed = True
        except Exception:
            failed = True
        if failed:
            self.report.restore.finish("트리거, 서비스, 게이트웨이 운영 모드와 설정을 현장에서 확인하십시오.",
                                       elapsed(start), "fail")
        else:
            self.report.restore.finish("트리거 0 · 대기 확인 · 게이트웨이 운영 모드 복귀 · 설정 유지", elapsed(start))

    async def close_window(self):
        if not self.window_open:
            return True
        try:
            await asyncio.to_thread(self.client.commissioning_window, self.run_id, 0)
            self.window_open = False
            return True
        except Exception:
            return False

    async def run(self, folder):
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        report = self.report
        try:
            await asyncio.to_thread(self.preflight)
            renewal = None
            try:
                with ExitStack() as stack:
                    report.active = report.window
                    start = time.monotonic()
                    cfg = self.ctx.config
                    self.client = Client(cfg.inference_url, self.ctx.key, cfg.certificate, timeout=10, retries=0)
                    await asyncio.to_thread(self.client.commissioning_window, self.run_id, WINDOW_SECONDS)
                    self.window_open = True
                    renewal = asyncio.create_task(self.renew())
                    if cfg.mqtt:
                        report.active = report.mqtt
                        mqtt_start = time.monotonic()
                        self.observer = await asyncio.to_thread(stack.enter_context, io.subscribe(self.ctx, self.run_id))
                        self.mqtt_ms = elapsed(mqtt_start)
                        report.active = report.window
                    async with io.fixture(**self.endpoint) as self.plc:
                        try:
                            await self.enter_commissioning()
                            report.window.finish(f"서버 시운전 기간 열림 · 게이트웨이 시운전 모드 · 실행 번호 {self.run_id}",
                                                 elapsed(start))
                            report.active = report.ready
                            await self.exercise()
                        finally:
                            await self.restore()
            finally:
                if renewal is not None:
                    renewal.cancel()
                    await asyncio.gather(renewal, return_exceptions=True)
                if not await self.close_window():
                    report.restore.finish("서버의 시운전 기간을 닫지 못했습니다. 기간이 끝날 때까지 기다리십시오.",
                                          status="fail")
        except (Exception, asyncio.CancelledError) as problem:
            detail = str(problem) if isinstance(problem, CheckFailed) else "연결, 시간 제한 또는 서비스 상태를 확인하십시오."
            if report.active.status != "fail":
                report.active.finish(detail, status="fail")
        finally:
            report.write(folder)
        return report


def main():
    parser = argparse.ArgumentParser(description="격리된 설비에서 PLC와 카메라를 시운전합니다.")
    parser.add_argument("--expected", required=True, help="투입 순서대로 합격,불합격,재검 중 하나씩 쉼표로 구분")
    parser.add_argument("--output", type=Path, required=True, help="기록을 저장할 새 폴더")
    parser.add_argument("--isolated", action="store_true", help="생산과 배출을 차단하고 서비스 재시작을 허용합니다.")
    args = parser.parse_args()
    expected = [value.strip() for value in args.expected.split(",")]
    if not args.isolated or len(expected) > 65532 or not all(v in VERDICTS.values() for v in expected):
        parser.error("생산과 배출을 차단한 뒤 --isolated와 기준 부품 판정을 지정하십시오.")
    run = Run(line_platform.config_dir(), expected)
    try:
        report = asyncio.run(run.run(args.output))
    except OSError:
        parser.error("기록을 저장할 새 폴더와 쓰기 권한을 확인하십시오.")
    print("시운전 통과" if report.passed else "시운전 실패 · 기록을 확인하십시오.")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
