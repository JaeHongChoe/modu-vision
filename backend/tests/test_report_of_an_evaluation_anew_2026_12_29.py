"""R470: a model that only sorts into kinds rejects nothing and can miss no defect. The report of an evaluation under
today's labels gives its right answers instead of a figure that such a model never has."""
from datetime import datetime, timezone

import pytest

from backend.api.v2 import display_names, report_tables as tables
from backend.tests.test_api_v2_report_cover import PROJECT, named  # noqa: F401

SORTED = dict(total=1200, wrong=3, missed=None, falseRejects=None, review=5)
JUDGED = dict(total=1200, wrong=3, goods=700, defects=500, missed=2, falseRejects=4, review=5)


@pytest.mark.parametrize("scores,said", [
    (SORTED, [("시험 사진", 1200), ("정답과 같게 분류한 사진", 1197), ("재검 예상", 5)]),
    (JUDGED, [("시험 사진", 1200), ("불량 사진", 500), ("정답과 같게 분류한 사진", 1197), ("놓친 불량", 2), ("과검출", 4),
              ("사람이 확인할 사진", 5)]),
    (dict(JUDGED, missed=None), [("시험 사진", 1200), ("불량 사진", 500), ("정답과 같게 분류한 사진", 1197), ("놓친 불량", "미측정"),
                                 ("과검출", 4), ("사람이 확인할 사진", 5)]),
    (dict(total=1200, missed=1, review=5), [("시험 사진", 1200), ("놓친 불량", 1), ("재검 예상", 5)]),
], ids=("kinds only", "good and defects", "misses not measured", "right answers not measured"))
def test_the_report_names_what_the_model_was_asked(named, monkeypatch, scores, said):  # noqa: F811
    fresh = dict(id="e", evaluatedAt="2026-12-29T00:00:00+00:00", evaluated=1200, originalTotal=1200, metrics=scores)
    result = dict(split="test", total=1200, currentEvaluation=fresh)
    monkeypatch.setattr(tables, "model_rows", lambda *a: (result, {}, {}, {}, [], True))
    monkeypatch.setattr(tables, "report_person", lambda _: lambda actor: actor)
    monkeypatch.setattr(tables, "display_zone", lambda _: timezone.utc)
    monkeypatch.setattr(tables, "model_reference", display_names.model_reference)
    monkeypatch.setattr(tables.store, "metadata", lambda _: ({}, None))
    report = tables.make_model(None, dict(PROJECT, task="classification"), "m1", datetime.now(timezone.utc))
    rows = [tuple(row) for row in report[0].rows]
    start = [row[0] for row in rows].index("현재 기준으로 다시 평가")
    assert rows[start + 1:start + 1 + len(said)] == said and "놓친 불량" not in dict(rows[start + 1 + len(said):])
    assert [(kpi.label, kpi.value) for kpi in report.cover.kpis] == [
        (name, value if value == "미측정" else f"{value}장") for name, value in said
        if name != "정답과 같게 분류한 사진" or "불량 사진" not in dict(said)]   # five on the first page
    assert "재평가 0장" not in str(report.cover)
