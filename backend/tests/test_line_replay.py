"""The replay tool: sends at the pattern's moments, and never reports an answer without a verdict as throughput."""
import json
import threading
import time
from types import SimpleNamespace

import pytest


@pytest.fixture
def bench(monkeypatch):
    import sys
    monkeypatch.setattr(sys, "path", sys.path.copy())
    from scripts.rebuild import measure_inspection_throughput
    monkeypatch.syspath_prepend(str(measure_inspection_throughput.HERE))
    return measure_inspection_throughput


VERDICT = dict(verdict="불합격", policyVersion="v", reasons=["NG"])
BUSY = dict(verdict="재검", policyVersion=None, reasons=["inference_busy"])


def one_at_a_time(seconds):
    slot = threading.Lock()

    def send(index):
        if not slot.acquire(blocking=False):
            return 200, BUSY
        try:
            time.sleep(seconds)
            return 200, VERDICT
        finally:
            slot.release()
    return send


def test_replay_sends_on_time_and_separates_overlaps(bench):
    offsets = bench.synthetic_arrivals(12, .4, burst=2)
    assert offsets[:4] == [0, 0, .4, .4]
    rows, late = bench.play(one_at_a_time(.15), offsets, 5)
    out = bench.response_report(rows, late)
    # An early busy answer does not pull the next arrival forward, and a slow one does not push it back.
    assert [row["at"] for row in sorted(rows, key=lambda r: r["at"])] == pytest.approx(offsets, abs=.15)
    assert (out["requests"], out["judged"], out["busy"]) == (12, 6, 6)
    assert out["medianMs"] >= 150 and out["p95Ms"] is None and out["resent"] is None
    assert not {"waiting", "slot"} & set(out)  # what a wait would have done is not guessed


def test_no_answer_and_refusals_are_failures(bench):
    def send(index):
        if index == 0:
            raise ConnectionError
        return (429, {}) if index == 1 else (401, dict(message="라인 키를 확인하십시오."))

    out = bench.response_report(*bench.play(send, [0, 0, 0], 5))
    # A 429 does not say whether the key was over its limit: counted by itself, the limit is not measured.
    assert (out["judged"], out["limited"], out["refused429"], out["failed"], out["maxMs"]) == (0, None, 1, 2, None)
    assert out["busy"] == 0


def test_printed_table_names_what_was_not_measured(bench, capsys):
    bench.print_response(bench.response_report(*bench.play(lambda i: (200, BUSY), [0, 0], 5)))
    text = capsys.readouterr().out
    assert "| 제시간에 판정(요청 기한 안) | 0/2 (0.0%) |" in text and "| 서버가 바빠 재검 | 2/2 (100.0%) |" in text
    assert "| 응답 시간 중앙값(판정한 요청만) | 표본 부족 |" in text
    assert "| 재전송 | 측정 안 함" in text and "추정" not in text


def test_a_rate_is_rounded_for_reading_only_and_an_incomplete_pattern_has_none(bench, capsys):
    assert [bench.share(*pair) for pair in ((2000, 2001), (1, 2001), (0, 5), (5, 5), (1, 3))] == [
        "99.9%", "0.1% 미만", "0.0%", "100.0%", "33.3%"]
    rows = [bench.line_row(i, .1, 5, 200, VERDICT) for i in range(3)]
    out = bench.response_report(rows, 0, ["아직 기록 중: a ~ b"])
    bench.print_response(out)
    text = capsys.readouterr().out
    assert out["requests"] is None and "%" not in text and "| 제시간에 판정(요청 기한 안) | 3건 |" in text
    assert "완전하지 않아" in text and "- 아직 기록 중: a ~ b" in text


def test_a_pace_just_over_the_limit_is_not_printed_as_the_limit(bench, capsys):
    rows = [bench.line_row(i * .4999, .1, 5, 200, VERDICT) for i in range(100)]
    bench.print_response(bench.response_report(rows, 0))
    assert "499.9 ms가 이어지면 1분에 120.1건" in capsys.readouterr().out
    rows = [bench.line_row(i * .5, .1, 5, 200, VERDICT) for i in range(100)]
    bench.print_response(bench.response_report(rows, 0))
    assert "주의" not in capsys.readouterr().out


def test_recorded_arrivals_from_the_screens_file_and_plain_lists(bench, tmp_path):
    path = tmp_path / "arrivals.csv"
    head = "접수 시각(Asia/Seoul),라인,라인 키 번호,결과,응답 시간(ms),요청 기한(초),가정한 기한(초),판정 시간(ms),구분,실패 사유,빠졌을 수 있는 구간\n"
    line = "2026-12-22T09:00:{}+09:00,라인,k,{},1,5,,,{},,\n"
    path.write_text(head + line.format("00.000", "판정 완료", "운영") + line.format("00.500", "재전송", "운영")
                    + line.format("01.500", "서버가 바빠 재검", "운영") + line.format("02.000", "제시간에 판정", "시운전")
                    + line.format("31.500", "판정 완료", "운영") + ",,,아직 기록 중,,,,,,,a ~ b\n", encoding="utf-8-sig")
    assert bench.missing_arrivals(path) == ["아직 기록 중: a ~ b"]
    assert bench.recorded_arrivals(path) == pytest.approx([0, 1.5, 31.5])
    assert bench.recorded_arrivals(path, max_gap=5) == pytest.approx([0, 1.5, 6.5])
    assert bench.recorded_arrivals(path, count=2) == pytest.approx([0, 1.5])
    path.write_text("10\n10.25\n12\n", encoding="utf-8")
    assert bench.missing_arrivals(path) == []
    assert bench.recorded_arrivals(path) == pytest.approx([0, .25, 2])
    path.write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError):
        bench.recorded_arrivals(path)


def test_line_path_reports_judged_requests_only(bench, tmp_path, capsys):
    answers = iter([VERDICT] * 3 + [BUSY] * 9)

    def post(*_, **__):
        return SimpleNamespace(status_code=200, headers={"content-type": "application/json"}, json=lambda: next(answers))

    warm = SimpleNamespace(status_code=200, text="")
    requests = SimpleNamespace(post=lambda *_, **__: warm, Session=lambda: SimpleNamespace(headers={}, post=post))
    measure = bench.Measure(SimpleNamespace(base="", requests=requests), {"t": dict(project="p", key="")}, [b""],
                            SimpleNamespace(line=12))
    out = measure.line("t", 1)
    assert (out["latency"]["n"], out["outcomes"]["judged"], out["outcomes"]["busy"]) == (3, 3, 9)
    assert "requestsPerMinute" not in out
    # The report: a path without one judged request shows 0 per minute, not its number of instant answers.
    run = dict(scenario="line", task="t", concurrency=1, requests=12, judgedPerMinute=0.0, stages={}, loadBefore=[1],
               latency=bench.stats([]), reasons={"inference_busy": 12}, outcomes=dict(requests=12, judged=0, busy=12))
    gateway = dict(scenario="gateway", task="t", concurrency=2, parts=12, partsPerMinute=999, stages={}, loadBefore=[1],
                   latency=bench.stats([.001] * 12), outcomes=dict(requests=12, judged=5, busy=7))
    result = tmp_path / "result.json"
    result.write_text(json.dumps(dict(label="run", runs=[run, gateway])), encoding="utf-8")
    bench.report(SimpleNamespace(inputs=[result]))
    text = capsys.readouterr().out
    assert "999" not in text and "12/12" in text and "7/12" in text
