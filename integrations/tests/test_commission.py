"""Exercise the installed commissioning sequence, including independent PLC-side readback."""
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import threading
import time

import pytest

import collector
import commission
import commission_io as io
from commission_report import Report, summary
from iec import Program
from linesim import MODES, GatewayProcess, InferenceStub, SpoolCamera, free_port, plc_end, toml_value
from test_collector import ScriptedSource
from test_doctor import secret_permissions
from test_mqtt_output import broker
from test_part_code import photo

LOOPBACK = socket.gethostbyname("localhost")
PROGRAM = Path(io.__file__).with_name("commission.st")
KNOWN = ["합격", "불합격", "재검"]


class Camera(SpoolCamera):
    """A hardware-triggered camera: the ladder's camera pulse makes one frame for the armed token, which the
    tested hardware-source simulator and the real code decoder then handle. No pulse, no frame."""

    def __init__(self, folder):
        super().__init__(folder / "spool")
        self.source = ScriptedSource()
        self.collector = collector.Collector(self.source, collector.Spool(self.spool, "photo"),
                                             trigger="hardware", status_file=folder / "camera.json")
        self.reader = threading.Thread(target=self.collector.run, args=(self.stop_event,), daemon=True)

    def start(self):
        # A collector that has just started: its camera clock is verified only by the kit's trigger cycles.
        super().start()
        self.reader.start()
        return self

    def stop(self):
        super().stop()
        self.reader.join(5)
        assert not self.reader.is_alive()

    def _run(self):
        self.stop_event.wait()

    def shoot(self):
        if self.stop_event.is_set():
            return
        try:
            armed = json.loads((self.spool / "armed.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if armed.get("token"):
            self._write(armed["token"], armed["part"], None)

    def _write(self, token, seq, want):
        value = {2: "reject", 3: "review"}.get(seq, "pass")
        jpeg = photo(f"private-part-{seq}") if seq <= len(KNOWN) else photo()
        jpeg += f"modu-test part={seq} token={token} want={value}".encode()
        self.source.shot(time.monotonic(), jpeg=jpeg)


class Ladder:
    """The supplier's program itself (commission.st, run by iec.Program) between the production end and the
    test block, with a camera on its pulse."""

    def __init__(self, end, corrupt=None):
        self.end = end
        self.corrupt = corrupt
        self.seen, self.results = [], set()   # requests, and result words the PLC read
        self.camera = None
        self.mode = end.mode if end.mode in io.AREAS else "modbus-client"
        self.plc = Program(PROGRAM.read_text(encoding="utf-8"))
        self.plc.vars.update(MaintenanceKey=True, MotionInhibited=True, ProductionOff=True)

    async def start(self):
        if self.mode == "modbus-client":
            from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
            from pymodbus.server import ModbusTcpServer
            self.port = free_port()
            self.device = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1001, [0] * (2 + io.READBACK)))
            self.server = ModbusTcpServer(ModbusServerContext(devices={1: self.device}, single=False),
                                          address=(LOOPBACK, self.port))
            await self.server.serve_forever(background=True)
        else:
            self.server = self.end.server
            self.port = self.server.port
            if self.mode == "ethernet-ip":
                from enip import Tag
                self.server.plc.tags.update(TestRequest=Tag("INT", 2), TestReadback=Tag("INT", io.READBACK))
            request, reply = io.AREAS[self.mode]
            self.request = self.server._area(request, 2)
            self.reply = self.server._area(reply, io.READBACK)
        self.task = asyncio.create_task(self.scan())

    async def stop(self):
        self.stopping = True
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        if self.mode == "modbus-client":
            await self.server.shutdown()

    async def scan(self):
        self.stopping = False
        previous = None
        words = [0, 0, 3, 0, 1] + [0] * 13
        while not self.stopping:
            seq, op = (self.device.getValues(3, 1000, 2) if self.mode == "modbus-client"
                       else self.server._get(self.request))
            if seq != previous:
                previous = seq
                self.seen.append((seq, op))
            if self.corrupt == "pass" and op == 2 and words[1] == 1:
                words = [*words[:2], 1, *words[3:]]
            self.plc.vars.update(TestRequest=[seq, op], Status=words)
            state = self.plc.run(time.monotonic())
            if state["CameraPulse"] and self.camera is not None:
                self.camera.shoot()
            command = list(state["Command"])
            if self.corrupt and "-" in self.corrupt and command[4] == 3 and command[0] == {"reject": 2, "recheck": 3}[self.corrupt[:-2]]:
                command[7] = int(self.corrupt[-1])   # written from another variable than the one that decided
            snapshot = list(state["TestReadback"])
            if self.corrupt == "tag" and snapshot[2] == 1 and snapshot[5:7] == [1, 0]:
                snapshot[7] = 2
            if self.mode == "modbus-client":
                self.device.setValues(3, 1002, snapshot)
            else:
                self.server._set(self.reply, snapshot)
            try:
                await self.end.write(*command)
                words = list(await self.end.read())
                self.results.add(words[2])
            except Exception:
                # A PLC holds its last input image while its gateway reboots.
                pass
            await asyncio.sleep(.01)


@asynccontextmanager
async def setup(folder, mode, mqtt=None, corrupt=None):
    folder.mkdir()
    end = await plc_end(mode).start()
    plc = Ladder(end, corrupt)
    stub = InferenceStub(tls_dir=folder / "tls").start()
    camera = Camera(folder).start()
    plc.camera = camera
    host, port = end.gateway_endpoint()
    settings = dict(mode=mode, host=host, port=port, poll=.02, deadline=5, watchdog=.65,
                    inference_url=stub.url, certificate=stub.ca, part_code="photo", spool=folder / "spool",
                    status_file=folder / "gateway.json", **getattr(end, "gateway_settings", dict)())
    process = GatewayProcess(folder, settings)
    if mqtt:
        with process.config.open("a", encoding="utf-8") as stream:
            stream.write("[mqtt]\n" + "".join(f"{k} = {toml_value(v)}\n" for k, v in mqtt.items()))
    (folder / "fixture.cti").touch()
    (folder / "camera.toml").write_text(f"""spool = '{folder / "spool"}'
status_file = '{folder / "camera.json"}'
part_code = "photo"
[camera]
kind = "genicam"
producer = '{folder / "fixture.cti"}'
trigger = "hardware"
""", encoding="utf-8")
    key = folder / "key.env"
    key.write_text("MODU_LINE_KEY=loopback-test-key\n" + (
        f'MODU_LINE_MQTT_PASSWORD={os.environ["MODU_LINE_MQTT_PASSWORD"]}\n' if mqtt else ""), encoding="utf-8")
    secret_permissions(key, 0o600)
    await plc.start()
    (folder / "commission.toml").write_text(
        f'mode = "{plc.mode}"\nhost = "{LOOPBACK}"\nport = {plc.port}\n', encoding="utf-8")
    actions = []

    def service(role, action, commissioning=None):
        nonlocal camera
        actions.append((role, action))
        if role == "gateway":
            process.stop()
            process.start(commissioning)
        elif action == "stop":
            camera.stop()
        else:
            camera = plc.camera = Camera(folder).start()

    run = commission.Run(folder, KNOWN, prepare=lambda *_: None, service=service, simulated=True)
    process.start()
    try:
        async with asyncio.timeout(35):
            while True:
                info = commission.doctor._status_file(folder / "gateway.json", time.time) or {}
                if info.get("live"):
                    break
                await asyncio.sleep(.05)
        yield run, plc, stub, actions
    finally:
        await plc.stop()
        await asyncio.to_thread(process.stop)
        camera.stop()
        await end.stop()
        stub.stop()


async def exercise(tmp_path, mode, mqtt=None, output=None):
    async with setup(tmp_path / "station", mode, mqtt) as (run, plc, stub, actions):
        folder = output or tmp_path / "report"
        report = await run.run(folder)
        md = (folder / "commission.md").read_text(encoding="utf-8")
        page = (folder / "commission.html").read_text(encoding="utf-8")
        assert report.passed, md
        # Camera clock cycles: five after the collector started before the run, five after it started again
        # for the restart trial, and six after that trial, whose part got no photo: the first photo is not
        # taken for its own part and opens the camera again. They are not trials. A machine that hands a photo over unevenly needs more of
        # them, and a part may be photographed again; the record counts and names both.
        clock = [seq for seq, _ in plc.seen if seq > commission.CLOCK_TRIGGER]
        assert clock == list(range(commission.CLOCK_TRIGGER + 1, commission.CLOCK_TRIGGER + 1 + len(clock))), md
        first, heartbeat, restart, code = (plc.seen.index(entry) for entry in ((1, 1), (4, 2), (5, 3), (6, 4)))
        for part, least in ((plc.seen[:first], 5), (plc.seen[heartbeat:restart], 5), (plc.seen[restart:code], 6)):
            assert sum(seq > commission.CLOCK_TRIGGER for seq, _ in part) >= least, (plc.seen, md)
        raised = [entry for entry in plc.seen if 0 < entry[0] <= commission.CLOCK_TRIGGER]
        assert list(dict.fromkeys(raised)) == [(1, 1), (2, 1), (3, 1), (4, 2), (5, 3), (6, 4)], (plc.seen, md)
        assert plc.seen[0] == plc.seen[-1] == (0, 0) and all(
            0 in (a[0], b[0]) for a, b in zip(plc.seen, plc.seen[1:])), plc.seen
        again = {seq: step.detail.count("다시 촬영") for seq, step in enumerate([*report.parts, None, None, report.code], 1)
                 if step}
        assert all(raised.count((seq, 4 if seq == 6 else 1)) == 1 + n for seq, n in again.items()), (plc.seen, md)
        assert report.clock_cycles == len(clock) and f"| 카메라 시각 확인 | {len(clock)}회 |" in md
        # Into commissioning mode, the heartbeat trial without a camera, the restart trial with the camera
        # running, back to production.
        assert actions == [("gateway", "restart"), ("collector", "stop"), ("collector", "start"),
                           ("gateway", "restart"), ("gateway", "restart")]
        records = [r for r in stub.records if int(r["frame_part"]) <= commission.CLOCK_TRIGGER]
        assert list(dict.fromkeys(r["part"] for r in records)) == [f"private-part-{i}" for i in (1, 2, 3)] + [None], md
        # Every trial was a commissioning request inside the open window, which is closed again.
        assert {r["commissioning"] for r in stub.records} == {run.run_id} and stub.window is None
        assert stub.windows[0] == (run.run_id, 120) and stub.windows[-1] == (run.run_id, 0)
        status = commission.doctor._status_file(tmp_path / "station" / "gateway.json", time.time) or {}
        assert status.get("commissioning") is None
        assert records[-1]["model"] == "합격" and report.code.status == "pass"
        # The good part reached the PLC as a recheck, and nothing was passed anywhere.
        assert "이 버전은 합격을 내보내지 않으므로 합격 대신 재검" in md
        assert {r["verdict"] for r in stub.records} == {"불합격", "재검"}
        assert plc.results - {0} == {2, 3}   # 0 is memory the gateway had not written yet
        assert report.mqtt.status == ("pass" if mqtt else "skip")
        assert all(step.elapsed > 0 for step in report.parts)
        for text in (md, page):
            for value in (mode, "모의 장치", "입회자", "95백분위수", "최대", "재검", "SHA-256", "결정 ID와 결과·오류 워드 일치",
                          "시험하지 않은 항목", "정상 운전 프로그램", "상태 워드", "모델 test · 모델 버전 v1 · 판정 기준 v2",
                          "카메라 작동 중 재검사 없음", "gateway/mqtt_output.py", "modu_line/__init__.py"):
                assert value in text
            assert "태그" not in text and "판정 ID" not in text
            for private in ("private-part-", LOOPBACK, "loopback-test-key", str(tmp_path),
                            *(r["decision"] for r in stub.records)):
                assert private not in text
        assert "@page" in page and "<script" not in page


@pytest.mark.parametrize("mode", MODES)
def test_commission_each_family(mode, tmp_path):
    asyncio.run(exercise(tmp_path, mode))


def test_commission_with_broker(tmp_path, broker):
    async def verify():
        async with broker.running():
            path = os.environ.get("MODU_COMMISSION_SAMPLE")
            await exercise(tmp_path, "modbus-client", broker.config, Path(path) if path else None)
    try:
        asyncio.run(verify())
    except AssertionError as error:
        # The report names no field of a notification: show what the broker got and why the gateway lost it.
        log = (tmp_path / "station" / "gateway.log").read_text(encoding="utf-8", errors="replace").splitlines()
        error.add_note("\n".join([
            *(f"broker {at} trigger={m['trigger']} sequence={m['sequence']} late={m['late']} waiting={rows}"
              for at, m, (*_, rows) in zip(broker.arrived, broker.messages, broker.received)),
            *(line for line in log if "MQTT" in line or "TRACE" in line or " result=" in line or "commissioning mode" in line)]))
        raise


@pytest.mark.parametrize("corrupt", ["tag", "pass", "reject-1", "reject-3", "recheck-1", "recheck-2"])
def test_plc_disagreement_or_unsafe_result_fails_and_restores(tmp_path, corrupt):
    async def verify():
        async with setup(tmp_path / "station", "modbus-client", corrupt=corrupt) as (run, plc, _, actions):
            report = await run.run(tmp_path / "report")
            assert not report.passed and report.restore.status == "pass"
            assert plc.seen[-1] == (0, 0)
            if "-" in corrupt:
                # The program hands on another result than the one it was given: caught on the part it happens on.
                part = report.parts[["pass", "reject", "recheck"].index(corrupt.split("-")[0])]
                assert part.status == "fail" and f"받은 결과 {corrupt[-1]}" in part.detail, part.detail
            elif corrupt == "pass":
                assert report.loss.status == "fail" and actions[-1] == ("collector", "start")
            else:
                # Into commissioning mode and back; no trial service action.
                assert report.parts[0].status == "fail" and actions == [("gateway", "restart")] * 2
    asyncio.run(verify())


def test_doctor_failure_never_starts_and_still_produces_both_reports(tmp_path):
    run = commission.Run(tmp_path, KNOWN, service=lambda *_: pytest.fail("service called"))
    folder = tmp_path / "report"
    result = asyncio.run(run.run(folder))
    assert not result.passed and result.doctor.status == "fail"
    assert all(step.status == "pending" for step in result.parts)
    for ext in ("md", "html"):
        text = (folder / f"commission.{ext}").read_text(encoding="utf-8")
        assert "실패" in text and "미실시" in text and str(tmp_path) not in text
    with pytest.raises(FileExistsError):
        asyncio.run(run.run(folder))


def test_statistics_and_interlock():
    assert "중앙값 10.5 ms" in summary(list(range(1, 21)))
    assert "95백분위수 19.0 ms" in summary(list(range(1, 21)))
    with pytest.raises(io.CheckFailed):
        io.Snapshot.parse([0] * io.READBACK)
    assert not Report(KNOWN).passed


@pytest.mark.parametrize("mode,address", [("melsec-3e", "D990"), ("melsec-3e-ascii", "D1025"),
                                         ("xgt-fenet", "%DB1990"), ("ethernet-ip", "TestRequest")])
def test_commission_block_must_not_overlap_the_line(mode, address):
    from types import SimpleNamespace
    with pytest.raises(io.CheckFailed):
        io.require_separate_block(SimpleNamespace(mode=mode, command=None, status=address))


def test_restart_targets_only_installed_service(monkeypatch):
    calls = []
    monkeypatch.setattr(io.line_platform, "WINDOWS", True)
    monkeypatch.setattr(io.line_platform, "_powershell", lambda script, **kw: calls.append((script, kw)))
    io.service("gateway", "restart", "0123456789abcdef")
    script, kw = calls[0]
    assert kw["MODU_SERVICE"] == "ModuLine" and kw["MODU_RUN"] == "0123456789abcdef"
    # The run id is an argument of this start only; nothing is written to the service configuration.
    assert "--commissioning" in script and "sc.exe" not in script and "Set-ItemProperty" not in script
    # The control command outlives every wait it asks for, and a pending start is waited for, never restarted.
    assert kw["timeout"] > 2 * io.SERVICE_WAIT and "StartPending" in script
    io.service("gateway", "start")
    assert calls[-1][1]["MODU_RUN"] == "" and "'StartPending') { $s.WaitForStatus('Running'" in calls[-1][0]
    with pytest.raises(ValueError):
        io.service("collector", "start", "0123456789abcdef")
    monkeypatch.setattr(io.line_platform, "WINDOWS", False)
    monkeypatch.setattr(io.subprocess, "run", lambda args, **kwargs: calls.append(args))
    io.service("collector", "stop")
    assert calls[-1] == ["systemctl", "--user", "stop", "modu-collector.service"]
    io.service("gateway", "restart", "0123456789abcdef")
    # Set for this start only, then removed so a later restart is in production.
    assert calls[-4:] == [["systemctl", "--user", "unset-environment", "MODU_LINE_COMMISSIONING"],
                          ["systemctl", "--user", "set-environment", "MODU_LINE_COMMISSIONING=0123456789abcdef"],
                          ["systemctl", "--user", "restart", "modu-line.service"],
                          ["systemctl", "--user", "unset-environment", "MODU_LINE_COMMISSIONING"]]


@pytest.mark.parametrize("verified_after", [3, None])
def test_camera_clock_cycles_stop_when_verified_and_fail_after_eight(monkeypatch, verified_after):
    from types import SimpleNamespace
    run = object.__new__(commission.Run)
    run.ctx = SimpleNamespace(camera={"camera": {"kind": "genicam", "trigger": "hardware"}, "status_file": "camera.json"},
                              config=SimpleNamespace(deadline=1))
    run.report = Report(["합격"])
    run.commissioning, run.restoring, run.clock_cycles, run.clock_decisions = True, False, 0, set()
    requests = []

    async def nothing(*args, **kwargs):
        return None

    async def trigger(seq, operation):
        requests.append((seq, operation))

    async def wait(match, timeout=15):
        return SimpleNamespace(trigger=requests[-1][0], words=[requests[-1][0], 0, 3, 0, 0] + [0] * 8)

    run.idle, run.trigger, run.wait = nothing, trigger, wait
    run.collector_status = lambda key: {"updatedAt": time.time() + 1, "clockVerified": verified_after is not None and len(requests) >= verified_after}
    if verified_after:
        asyncio.run(run.verify_camera_clock())
        assert requests == [(commission.CLOCK_TRIGGER + i, 1) for i in (1, 2, 3)] and run.report.clock_cycles == 3
    else:
        with pytest.raises(commission.CheckFailed, match="8회 뒤에도 카메라 시각"):
            asyncio.run(run.verify_camera_clock())
        assert len(requests) == commission.CLOCK_CYCLES == 8 and not run.clock_decisions


@pytest.mark.parametrize("trigger", ["hardware", "software", "free"])
@pytest.mark.parametrize("reasons,taken,problem", [
    (["capture_unproven", "OK"], 3, None), (["line_pass_not_released"], 3, None),
    (["low_confidence"], 3, "capture_unproven"), ([], 3, "capture_unproven"),
    (["capture_unproven"], "unknown", "수신 확인"), (["capture_unproven"], 1, "받은 결과.1.가"), (["capture_unproven"], 2, "받은 결과.2.가")])
def test_a_good_reference_part_is_a_recheck_whatever_the_camera(monkeypatch, trigger, reasons, taken, problem):
    from types import SimpleNamespace
    run = object.__new__(commission.Run)
    run.ctx = SimpleNamespace(camera={"camera": {"kind": "genicam", "trigger": trigger}, "status_file": "camera.json"},
                              config=SimpleNamespace(deadline=5, part_code=None))
    run.collector_status = lambda key: {"updatedAt": time.time() + 1, "clockVerified": True}
    run.report, run.prepare, run.seen, run.observer = Report(["합격"]), lambda *_: None, set(), None
    answer = SimpleNamespace(trigger=1, words=[1, 0, 3, 0, 0] + [7] * 8)

    async def idle():
        return SimpleNamespace(words=[0] * 13)

    async def trigger(seq, operation):
        return time.monotonic()

    async def wait(match, timeout=15):
        return answer

    async def agrees(seq, frame, decision=None, since=0):
        return {"codeUnreadable": False, "lastReasons": reasons, "lastDecisionId": "0007" * 8}

    run.idle, run.trigger, run.wait, run.gateway_agrees = idle, trigger, wait, agrees
    run.health = lambda: {"lastPart": 1, "lastReceived": taken}
    step = run.report.parts[0]
    if problem is None:
        asyncio.run(run.inspect(1, step, "합격"))
        assert step.status == "pass" and "합격 대신 재검" in step.detail
    else:
        with pytest.raises(commission.CheckFailed, match=problem):
            asyncio.run(run.inspect(1, step, "합격"))
        assert step.status == "fail"
