"""Independent review of the line commissioning kit (2026-12-19).

Each test reproduces one finding of docs/rebuild/review-commission-2026-12-19.md. They were strict
expected failures until the findings were fixed; they now guard the fixes. The commissioning runs use the same simulated station
as test_commission.py (real gateway process, real collector code, test ladder, inference stub).
"""
import asyncio
from pathlib import Path
import time

import pytest

import commission_io as io
import test_commission
from test_commission import KNOWN, setup
from test_mqtt_output import broker, until  # noqa: F401  (pytest fixture)

ROOT = Path(__file__).resolve().parents[2]
# Every key a production notification carries (mqtt_output payload plus stream, sequence, late, missed).
PRODUCTION_KEYS = {"partId", "trigger", "cycle", "decisionId", "verdict", "reasons", "modelId", "modelVersion",
                   "policyVersion", "time", "stream", "sequence", "late", "missed"}


def wrongly_passing_reject_reference(monkeypatch):
    """The model passes the second reference part, which the quality owner prepared as a reject."""
    def write(self, token, seq, want):
        value = {3: "review"}.get(seq, "pass")
        jpeg = test_commission.photo(f"private-part-{seq}") if seq <= len(KNOWN) else test_commission.photo()
        jpeg += f"modu-test part={seq} token={token} want={value}".encode()
        self.source.shot(time.monotonic(), jpeg=jpeg)  # stamped by the camera, as test_commission.Camera
    monkeypatch.setattr(test_commission.Camera, "_write", write)


@pytest.fixture(scope="module")
def record(tmp_path_factory):
    """One complete, passing simulated commissioning run."""
    tmp = tmp_path_factory.mktemp("record")

    async def run():
        async with setup(tmp / "station", "modbus-client") as (station, plc, stub, actions):
            report = await station.run(tmp / "report")
            return report, (tmp / "report" / "commission.md").read_text(encoding="utf-8"), list(actions)
    report, md, actions = asyncio.run(run())
    assert report.passed, md
    return report, md, actions


def test_rc1_commissioning_notifications_are_distinguishable_from_production(tmp_path, broker, monkeypatch):
    """A failed commissioning run must not leave an ordinary message for a reject reference part on the MES
    topic: for one part number only the latest message counts. No pass is on any topic."""
    wrongly_passing_reject_reference(monkeypatch)

    async def verify():
        async with broker.running():
            async with setup(tmp_path / "station", "modbus-client", broker.config) as (run, plc, stub, _):
                report = await run.run(tmp_path / "report")
                assert not report.passed and report.parts[1].status == "fail"
                await until(lambda: any(m.get("partId") == "private-part-2" for m in broker.messages))
        assert "합격" not in {message["verdict"] for message in broker.messages}
        for message, (topic, *_) in zip(broker.messages, broker.received):
            if message.get("partId") == "private-part-2" and message["reasons"][0] == "capture_unproven":
                assert set(message) - PRODUCTION_KEYS and topic != broker.config["topic"], message
                return
        pytest.fail("no notification for the reject reference part")
    asyncio.run(verify())


def test_rc2_wrong_readback_verdict_cannot_hide_a_wrong_pass(tmp_path, monkeypatch):
    """The model passes the reject reference part, so the gateway writes a recheck, but the readback shows a reject
    (for example a mis-mapped result word). The decision ID matches; the result word must be compared too."""
    wrongly_passing_reject_reference(monkeypatch)
    parse = io.Snapshot.parse.__func__

    def misread(cls, values):
        values = list(values)
        if values[2] == 2 and values[5:8] == [2, 0, 3]:
            values[7] = 2  # the readback copy shows a reject where the status image holds a recheck
        return parse(cls, values)
    monkeypatch.setattr(io.Snapshot, "parse", classmethod(misread))

    async def verify():
        async with setup(tmp_path / "station", "modbus-client") as (run, plc, stub, _):
            report = await run.run(tmp_path / "report")
            assert [(r["model"], r["verdict"]) for r in stub.records if r["frame_part"] == "2"] == [("합격", "재검")]
            assert report.parts[1].status == "fail" and not report.passed
    asyncio.run(verify())


def test_rc3_record_lists_what_was_not_tested(record):
    _, md, _ = record
    assert "시험하지 않은 항목" in md
    # The trials drive the reference program, not the production sequence that acts on the result.
    assert "정상 운전 프로그램" in md


def test_rc4_record_names_the_model_and_the_code_that_gates_a_pass(record):
    report, md, _ = record
    assert any("모델" in line and "v1" in line and "v2" in line for line in md.splitlines()), md
    # The SDK echo check and the notification and part-code modules decide whether a pass is written.
    # Named by folder: the collector and the SDK both have an __init__.py.
    assert {"modu_line/__init__.py", "gateway/mqtt_output.py", "collector/part_code.py"} <= set(report.hashes)


def test_rc5_restart_trial_has_a_camera_that_could_deliver(record):
    """The restart trial claims the restarted gateway gives no pass to the held part. With the collector
    stopped no photo can exist, so even a gateway that inspects the held trigger cannot fail the trial."""
    _, _, actions = record
    running, trials = True, False
    for role, action in actions:
        if role == "collector":
            running = action != "stop"
            trials = True
        elif action == "restart" and trials:  # the first restart only enters commissioning mode
            assert running, actions
            return
    pytest.fail("no restart trial")


def test_rc6_windows_service_control_waits_as_long_as_it_asks(monkeypatch):
    """The script waits up to 60 s for the service; the PowerShell process is killed after 15 s."""
    from types import SimpleNamespace
    calls = []
    monkeypatch.setattr(io.line_platform, "WINDOWS", True)
    monkeypatch.setenv("SystemRoot", "C:\\Windows")
    monkeypatch.setattr(io.line_platform.subprocess, "run",
                        lambda args, **kwargs: calls.append(kwargs) or SimpleNamespace(stdout="true"))
    io.service("gateway", "restart")
    assert calls[0]["timeout"] >= 60


def test_rc7_manual_names_the_decision_identifier_once():
    text = (ROOT / "docs" / "manual" / "commissioning.md").read_text(encoding="utf-8")
    assert not ("결정 ID" in text and "판정 ID" in text)
