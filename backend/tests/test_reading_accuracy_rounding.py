"""The printed accuracy of text reading never says 100.0% while an error is left (the page follows the same rule)."""
import pytest

from backend.api.v2 import report_cover as rc


@pytest.mark.parametrize("ratio, text", [
    (1999 / 2000, "99.9% 초과"), (1, "100.0%"), (1.0, "100.0%"), (.9994, "99.9%"),
    (1 / 3000, "0.1% 미만"), (0, "0.0%"), (.875, "87.5%"), (None, "미측정"),
])
def test_ratio_is_guarded_in_the_figure_and_in_the_chart(ratio, text):
    assert rc.fmt_pct(ratio) == text
    value = None if ratio is None else ratio * 100
    chart = rc.paired("문자 정확도", "정확도 (%)", [("전체", value, value)], "%", "학습")
    assert [bar.text for bar in chart.bars] == [text, text]


def test_measures_that_are_not_ratios_keep_their_digits():
    chart = rc.paired("PSNR", "PSNR (dB)", [("시험", 99.99, 23.4506)], " dB", "복원", digits=2)
    assert [bar.text for bar in chart.bars] == ["99.99 dB", "23.45 dB"]


def test_report_page_of_a_reader_with_one_error_left(monkeypatch):
    from backend.api.v2 import display_names
    monkeypatch.setattr(display_names, "model_reference", lambda *a, **k: "리더")
    after = dict(characterAccuracy=1999 / 2000, wholeStringAccuracy=1999 / 2000, crops=2000, edits=1)
    cover = rc.measure_cover(
        project=dict(name="문자", task="text_reading"), model_id="m", entry={}, generated="2026-12-24 10:00",
        document="RPT-R", person=lambda a: a, zone=None, current={}, title="모델 결과 보고서",
        result={"metrics": {"before": {"all": dict(after, characterAccuracy=.5, wholeStringAccuracy=.25)},
                            "after": {"all": after}}})
    page = rc.html(cover)
    assert "99.9% 초과" in page
    assert "100.0%" not in page
