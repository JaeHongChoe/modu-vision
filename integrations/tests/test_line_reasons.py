"""The sentence of the commissioning record for every reason of a recheck."""
import asyncio
from pathlib import Path
import re

import pytest

import commission
from gateway import ACCEPTANCE, ANSWER, CAPTURE, NO_PHOTO
from test_commission import setup

ROOT = Path(__file__).resolve().parents[2]


def test_the_record_has_a_sentence_for_every_reason_of_the_gateway_and_the_client():
    gateway = (ROOT / "integrations/gateway/gateway.py").read_text(encoding="utf-8")
    client = (ROOT / "integrations/python/modu_line/__init__.py").read_text(encoding="utf-8")
    part_code = (ROOT / "integrations/collector/part_code.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'Refused\("(\w+)"', gateway)) | set(re.findall(r'(?:RECHECK|NOT_READY), "(\w+)"', gateway))
    codes |= set(re.findall(r'return None, "(\w+)"', gateway)) | set(re.findall(r'"reason", "(\w+)"', gateway))
    codes |= set(re.findall(r'Decision\.review\("(\w+)"', client)) | set(re.findall(r'problem = "(\w+)"', client))
    codes |= set(re.findall(r'"재검", \["(\w+)"\]', client))
    codes |= set(re.findall(r'"(code_\w+)"', part_code))
    codes |= {CAPTURE, ANSWER, ACCEPTANCE, NO_PHOTO}
    assert {"deadline", "second_frame", "camera_clock_unverified", "inspection_error", "server_unavailable",
            "code_conflict", "plc_sync", "not_armed"} <= codes
    # Refused before a request leaves the gateway: the photo's name or file, never met with a spool.
    assert codes - {"capture_", "invalid_filename", "image_unavailable"} <= set(commission.REASONS)
    assert len(set(commission.REASONS.values())) == len(commission.REASONS)


@pytest.mark.parametrize("reasons, says", [
    (["inspection_error", "server_unavailable"], "연결하지 못했거나"), (["inspection_error", "http_401"], "HTTP 401"),
    (["inspection_error"], "게이트웨이 로그"), (["code_unreadable", "capture_unproven", "OK"], "부품 코드를 읽지 못했습니다"),
    (["code_unreadable", "OK"], "부품 코드를 읽지 못했습니다"),
    (["low_confidence"], "사유 코드 low_confidence"), (["<b>/path"], "사유 코드 없음"), ([], "사유 코드 없음")])
def test_the_most_exact_reason_is_named(reasons, says):
    assert says in commission.why(reasons)


@pytest.mark.parametrize("answer, says", [
    (dict(status=401), "HTTP 401"),
    (dict(status=503), "연결하지 못했거나"),
    (dict(recheck="inference_busy"), "다른 사진을 판정하고 있어"),
    (dict(recheck="low_confidence"), "사유 코드 low_confidence"),
    (dict(mode="slow", delay=6), "부품 기한 안에"),
])
def test_a_failed_reference_part_is_recorded_with_its_reason(answer, says, tmp_path):
    async def run():
        async with setup(tmp_path / "station", "modbus-client") as (station, _, stub, _):
            def place(seq, expected):
                for name, value in answer.items():
                    setattr(stub, name, value)
            station.prepare = place
            report = await station.run(tmp_path / "report")
            return report, (tmp_path / "report" / "commission.md").read_text(encoding="utf-8")
    report, text = asyncio.run(run())
    assert not report.passed and report.parts[0].status == "fail" and report.restore.status == "pass", text
    assert says in report.parts[0].detail and "상태 워드 1 / 0 / 3 /" in report.parts[0].detail, text
    assert report.mqtt.status == "skip", text
