"""Commissioning-only I/O. The PLC alone owns the production trigger and heartbeat."""
import asyncio
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
import json
import queue
import struct
import subprocess
import threading
import time

import line_platform
from mqtt_output import LATE_SECONDS

# Separate request[2] and readback[24] in the supplier's isolated test program.
# Never accept operator-specified write addresses.
PERMIT = 0xC105
READS = 50   # attempts to read a whole block
READBACK = 6 + line_platform.STATUS_WORDS   # permit, scan, trigger, heartbeat, unsafe, status image, scan again
AREAS = {
    "melsec-3e": ("D1000", "D1002"),
    "melsec-3e-ascii": ("D1000", "D1002"),
    "xgt-fenet": ("%DB2000", "%DB2004"),
    "ethernet-ip": ("TestRequest", "TestReadback"),
}


class CheckFailed(Exception):
    """Only static, site-neutral text can be used here."""


class LateNotice(CheckFailed):
    """The notification says what the PLC received, but it was published late: the MES must not apply it."""

    def __init__(self, last=None):
        # ``last``: what the gateway's status file says about this notification (mqtt.last).
        last = last or {}
        published, stored = last.get("published"), last.get("stored")
        if published is None:
            self.cause = "발행까지 걸린 시간 확인 안 됨"
        elif stored is not None and stored >= max(LATE_SECONDS / 2, published / 2):
            self.cause = f"발행까지 {published:.2f}초 · 대기열 저장 {stored:.2f}초"
        elif last.get("behind"):
            self.cause = f"발행까지 {published:.2f}초 · 앞선 알림이 대기열에 남아 있음"
        else:
            self.cause = f"발행까지 {published:.2f}초 · 브로커 연결 또는 전송 지연"
        super().__init__(f"MQTT 알림의 내용은 PLC 결과와 같지만 늦게 발행되어 지연 알림(late=true)이 되었습니다({self.cause}"
                         f" · 허용 {LATE_SECONDS:g}초). "
                         + ("알림 대기열을 저장하는 라인 PC의 디스크가 느립니다. 디스크 상태와 백신 검사 대상을 확인하십시오."
                            if "대기열 저장" in self.cause else "브로커 연결과 라인 PC의 디스크를 확인하십시오."))


@dataclass(frozen=True)
class Snapshot:
    scan: int
    trigger: int
    heartbeat: int
    unsafe: int
    words: list[int]

    @classmethod
    def parse(cls, values):
        if (len(values) != READBACK or any(type(w) is not int or not 0 <= w <= 65535 for w in values)
                or values[0] != PERMIT):
            raise CheckFailed("PLC 시운전 허가 또는 읽기 영역을 확인하십시오.")
        return cls(*values[1:5], values[5:-1])


def require_separate_block(config):
    """A non-default production mapping must not intersect the commissioning block."""
    from families import DEFAULTS
    if config.mode not in DEFAULTS:
        return
    for field, size in (("command", line_platform.COMMAND_WORDS), ("status", line_platform.STATUS_WORDS)):
        address = getattr(config, field) or DEFAULTS[config.mode][field]
        if config.mode.startswith("melsec"):
            import melsec
            device, start = melsec.parse_device(address)
            overlaps = device == "D" and start < 1002 + READBACK and start + size > 1000
        elif config.mode == "xgt-fenet":
            import xgt
            device, _, start = xgt.parse_address(address)
            overlaps = device == "D" and start < 2004 + 2 * READBACK and start + size * 2 > 2000
        else:
            tag = address.split("[")[0].strip().lower()
            overlaps = tag in ("testrequest", "testreadback")
        if overlaps:
            raise CheckFailed("시운전 영역이 기존 PLC 명령 또는 상태와 겹칩니다.")


class Fixture:
    def __init__(self, link, mode):
        self.link, self.mode = link, mode

    async def _block(self):
        if self.mode == "modbus-client":
            reply = await self.link.read_holding_registers(1002, count=READBACK, device_id=1)
            if reply.isError():
                raise ConnectionError
            data = reply.registers
        elif self.mode.startswith("melsec"):
            import melsec
            binary = self.link.binary
            raw = await self.link._exchange(melsec.read_words(*self.link.command, READBACK, binary=binary))
            data = melsec.decode_words(raw, READBACK, binary)
        elif self.mode == "xgt-fenet":
            import xgt
            raw, = await self.link._exchange(lambda n: xgt.continuous_read(n, self.link.command, 2 * READBACK),
                                             xgt.READ_ACK, xgt.CONTINUOUS, 1)
            data = list(struct.unpack(f"<{READBACK}H", raw))
        else:
            import enip
            raw = await self.link.request(enip.read_tag(self.link.command, READBACK), enip.READ_TAG)
            kind, *data = struct.unpack(f"<{1 + READBACK}H", raw)
            if kind != enip.TYPES["INT"][0]:
                raise ConnectionError
        return data

    async def read(self):
        """A whole readback: the scan number at both ends is the same, so no scan was copied over it."""
        for _ in range(READS):
            data = await self._block()
            if len(data) != READBACK or data[1] == data[-1]:
                return Snapshot.parse(data)
            await asyncio.sleep(.002)
        raise CheckFailed("PLC 시운전 읽기 영역을 한 스캔에 복사하는지 확인하십시오.")

    async def request(self, seq, operation):
        if self.mode == "modbus-client":
            reply = await self.link.write_registers(1000, [seq, operation], device_id=1)
            if reply.isError():
                raise ConnectionError
        elif self.mode == "xgt-fenet":
            import xgt
            data = struct.pack("<2H", seq, operation)
            await self.link._exchange(lambda n: xgt.continuous_write(n, self.link.status, data),
                                      xgt.WRITE_ACK, xgt.CONTINUOUS, 1)
        else:
            await self.link.write([seq, operation])


@asynccontextmanager
async def fixture(mode, host, port, route=None):
    if mode == "modbus-client":
        from pymodbus.client import AsyncModbusTcpClient
        client = AsyncModbusTcpClient(host, port=port, timeout=1, retries=0, reconnect_delay=0)
        try:
            if not await client.connect():
                raise ConnectionError
            yield Fixture(client, mode)
        finally:
            client.close()
    else:
        from families import open_family
        request, readback = AREAS[mode]
        async with open_family(mode, host, port, command=readback, status=request, route=route) as link:
            yield Fixture(link, mode)


SERVICE_WAIT = 60                       # seconds one service state change may take
SERVICE_LIMIT = 2 * SERVICE_WAIT + 30   # the whole control command: a stop and a start, with margin
COMMISSIONING_ENV = "MODU_LINE_COMMISSIONING"

# Each step waits for a pending change to finish before acting, so recovery never sends Start-Service to a
# service in StartPending (or Stop-Service to one in StopPending).
_SETTLE = ("$s = Get-Service -Name $env:MODU_SERVICE; "
           "if ($s.Status -eq 'StartPending') { $s.WaitForStatus('Running', $wait) } "
           "elseif ($s.Status -eq 'StopPending') { $s.WaitForStatus('Stopped', $wait) }; $s.Refresh(); ")
_STOP = ("if ($s.Status -ne 'Stopped') { $s.Stop(); $s.WaitForStatus('Stopped', $wait) }; $s.Refresh(); ")
# The run id is a start argument of this start only: the recovery actions and later starts carry none.
_START = ("if ($s.Status -ne 'Running') { if ($env:MODU_RUN) { $s.Start([string[]]@('--commissioning', $env:MODU_RUN)) } "
          "else { $s.Start() }; $s.WaitForStatus('Running', $wait) }; ")


def service(role, action, commissioning=None):
    """Operate only the two installed services, never commands supplied by a site file.

    ``commissioning`` (gateway start or restart only) starts the gateway in commissioning mode for that run.
    A restart without it brings the gateway back to production."""
    if commissioning is not None and (role != "gateway" or action == "stop"):
        raise ValueError("commissioning mode is a gateway start argument")
    if line_platform.WINDOWS:
        steps = {"stop": _SETTLE + _STOP, "start": _SETTLE + _START, "restart": _SETTLE + _STOP + _START}[action]
        script = f"$wait = [TimeSpan]::FromSeconds({SERVICE_WAIT}); " + steps + "ConvertTo-Json $true"
        line_platform._powershell(script, timeout=SERVICE_LIMIT, MODU_SERVICE=line_platform.SERVICES[role],
                                  MODU_RUN=commissioning or "")
        return
    name = "modu-line.service" if role == "gateway" else "modu-collector.service"

    def systemctl(*args):
        subprocess.run(["systemctl", "--user", *args], capture_output=True, timeout=SERVICE_LIMIT, check=True)
    if role == "gateway":
        # systemd passes the manager's environment to a start; it is removed right after, so any later
        # restart (manual, on failure, at boot) starts in production.
        systemctl("unset-environment", COMMISSIONING_ENV)
        if commissioning:
            systemctl("set-environment", f"{COMMISSIONING_ENV}={commissioning}")
    try:
        systemctl(action, name)
    finally:
        if role == "gateway" and commissioning:
            systemctl("unset-environment", COMMISSIONING_ENV)


class Subscription:
    """Match live MQTT delivery to actual PLC decision words; no payload goes into the report.

    The commissioning topic must carry every trial; the production topic must carry none of them."""

    def __init__(self, run, topic):
        self.run, self.topic = run, topic
        self.ready = threading.Event()
        self.inbox = queue.Queue(maxsize=128)
        self.production = set()   # decision IDs seen on the production topic during the run
        self.lock = threading.Lock()
        self.last = 0

    def subscribed(self, client, userdata, mid, codes, properties):
        if len(codes) == 2 and all(code.value == 1 for code in codes):
            self.ready.set()

    def receive(self, client, userdata, message):
        if message.topic == self.topic:
            try:
                decision = json.loads(message.payload).get("decisionId")
            except (ValueError, AttributeError):
                decision = None
            with self.lock:
                self.production.add(decision)
            return
        if not self.inbox.full():
            self.inbox.put_nowait(message)

    def leaked(self, decisions):
        """Trial decisions that reached the production topic."""
        with self.lock:
            return self.production & set(decisions)

    def verify(self, decision, trigger, verdict, unreadable):
        until = time.monotonic() + 8
        while time.monotonic() < until:
            try:
                msg = self.inbox.get(timeout=max(0, until - time.monotonic()))
            except queue.Empty:
                break
            data = json.loads(msg.payload)
            if data.get("decisionId") != decision:
                continue
            seq = data.get("sequence")
            wrong = [name for name, differs in (
                ("시운전 표시", data.get("commissioning") is not True),
                ("실행 번호", data.get("run") != self.run),
                ("QoS", msg.qos != 1),
                ("보관 표시", bool(msg.retain)),
                ("트리거 번호", data.get("trigger") != trigger),
                ("판정", data.get("verdict") != verdict),
                ("순번", type(seq) is not int or seq <= self.last),
                ("코드 판독 실패 사유", unreadable and "code_unreadable" not in data.get("reasons", [])),
                ("지연 표시", type(data.get("late")) is not bool)) if differs]
            if wrong:
                raise CheckFailed(f"MQTT 알림이 PLC 결과 또는 발행 조건과 다릅니다. 다른 항목: {', '.join(wrong)}")
            self.last = seq
            if data["late"]:
                raise LateNotice
            return
        raise CheckFailed("해당 판정의 MQTT 알림을 받지 못했습니다.")


@contextmanager
def subscribe(ctx, run):
    from mqtt_output import commissioning_topic, connection
    settings = ctx.config.mqtt
    with connection(settings, ctx.mqtt_password) as client:
        observed = Subscription(run, settings["topic"])
        client.on_subscribe = observed.subscribed
        client.on_message = observed.receive
        client.loop_start()
        try:
            client.subscribe([(commissioning_topic(settings["topic"]), 1), (settings["topic"], 1)])
            if not observed.ready.wait(8):
                raise CheckFailed("MQTT 주제의 구독 권한을 확인하십시오.")
            yield observed
        finally:
            client.loop_stop()
