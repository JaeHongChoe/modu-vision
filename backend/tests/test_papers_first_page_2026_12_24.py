"""The first page of a signed paper says only what is true and names what its figures are of (S332-S343)."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import openpyxl
import pytest

from backend.api.v2 import inspection, pass_stops, report_files, report_first_page, report_tables
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    allow_exception, decide, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

TAKEN_BACK = "판정한 뒤의 변경으로 합격"
SENT_BACK = "사람이 다시 확인해야 하는 사진이"


def report(api, project, run):
    root = inspection.home(project) / run_id(run)
    return report_tables.make_inspection(SimpleNamespace(app=api.app), project, root, datetime.now(timezone.utc))


def said(tables, words):
    return [note for note in tables.cover.notes if words in note]


def photos(tables):
    """{photo number: row} of ‘사진별 판정’."""
    table, = [t for t in tables if t.name == "사진별 판정"]
    return {row[0]: dict(zip(table.columns, row)) for row in table.rows}


def written(tables, tmp_path):
    """The two files of the report: the first page of the HTML and the cells of the first sheet of the workbook."""
    report_files.write_html(tmp_path / "report.html", "현장 검사 보고서", tables)
    report_files.write_xlsx(tmp_path / "report.xlsx", tables)
    sheet = openpyxl.load_workbook(tmp_path / "report.xlsx", read_only=True).worksheets[0]
    cells = [str(cell) for row in sheet.iter_rows(values_only=True) for cell in row if cell is not None]
    return (tmp_path / "report.html").read_text(encoding="utf-8"), cells


def second_check(api, base, percent):
    api.put(base + "/review/settings", json={"secondCheckPercent": percent}).raise_for_status()


def undo_at(api, run, summary, pid, revision):
    api.delete(f"{run}/photos/{pid}/decision",
               params=dict(revision=revision, policyRevision=summary["policyRevision"])).raise_for_status()


def disputed_and_rejected(api, other, base):
    """An earlier inspection of three pictures: two people disagree on the first, and the rejects of the two others
    wait for a second person."""
    earlier = upload(api, base, ["old-1.png", "old-2.png", "old-3.png"])
    summary = terminal(api, earlier)
    second_check(api, base, 100)
    for pid in (1, 2, 3):
        decide(other, earlier, summary, pid, "NG", 0).raise_for_status()
    decide(api, earlier, summary, 1, "OK", 1, override=True).raise_for_status()


# ------------------------------------------------------------------------------------------------ S333


def test_photos_an_earlier_inspection_sends_back_are_no_passes_taken_back(reviewers, monkeypatch, tmp_path):  # noqa: F811
    api, other, base, project = reviewers
    disputed_and_rejected(api, other, base)
    stand_in(monkeypatch, model_pass)
    allow_exception(api, base)
    run = upload(api, base, [f"new-{n}.png" for n in range(1, 7)])
    terminal(api, run)
    tables = report(api, project, run)
    rows = photos(tables)
    assert [rows[n]["현재 판정"] for n in range(1, 7)] == ["재검"] * 3 + ["합격"] * 3, rows
    assert said(tables, TAKEN_BACK) == []
    sentence, = said(tables, SENT_BACK)
    assert " 3장 있습니다" in sentence and "합격" not in sentence and "이유 열" in sentence
    assert all(rows[n][pass_stops.HEADING] for n in (1, 2, 3)) and not any(rows[n][pass_stops.HEADING] for n in (4, 5, 6))
    now = next(bar for bar in tables.cover.charts[0].bars if bar.label == "현재 판정")
    assert next(value for name, value, _ in now.segments if name == "합격") == 3
    page, cells = written(tables, tmp_path)
    assert TAKEN_BACK not in page and not any(TAKEN_BACK in cell for cell in cells)
    assert sentence in page and any(sentence in cell for cell in cells)


def test_a_pass_that_waits_since_the_check_was_switched_on_is_taken_back(reviewers, tmp_path):  # noqa: F811
    api, _, base, project = reviewers
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    assert said(report(api, project, run), TAKEN_BACK) == []
    second_check(api, base, 100)
    tables = report(api, project, run)
    sentence, = said(tables, TAKEN_BACK)
    assert "합격 1장을" in sentence and said(tables, SENT_BACK) == []
    row = photos(tables)[1]
    assert (row["현재 판정"], row[pass_stops.RECORDED_HEADING], row["처리 상태"]) == ("재검", "합격", "두 사람 확인 대기")
    page, cells = written(tables, tmp_path)
    assert sentence in page and any(sentence in cell for cell in cells) and pass_stops.RECORDED_HEADING in page
    second_check(api, base, 0)
    assert said(report(api, project, run), TAKEN_BACK) == []


def test_a_pass_that_has_only_waited_for_its_second_person_was_never_taken_back(reviewers):  # noqa: F811
    api, _, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["a.png"])
    decide(api, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    tables = report(api, project, run)
    assert photos(tables)[1]["처리 상태"] == "두 사람 확인 대기"
    assert said(tables, TAKEN_BACK) == said(tables, SENT_BACK) == []


def test_both_kinds_in_one_inspection_are_two_sentences_with_two_numbers(reviewers, monkeypatch, tmp_path):  # noqa: F811
    api, other, base, project = reviewers
    disputed_and_rejected(api, other, base)
    second_check(api, base, 0)
    run = upload(api, base, [f"new-{n}.png" for n in range(1, 6)])
    summary = terminal(api, run)
    for pid in (4, 5):
        decide(api, run, summary, pid, "OK", 0).raise_for_status()
    undo_at(api, run, summary, 4, 1)
    decide(other, run, summary, 5, "NG", 1, override=True).raise_for_status()
    decide(api, run, summary, 5, "OK", 2, override=True).raise_for_status()
    tables = report(api, project, run)
    rows = photos(tables)
    assert {rows[n]["현재 판정"] for n in rows} == {"재검"}, rows
    taken, = said(tables, TAKEN_BACK)
    sent, = said(tables, SENT_BACK)
    assert "합격 2장을" in taken and " 3장 있습니다" in sent and "합격" not in sent
    assert not any("5장" in note for note in tables.cover.notes if TAKEN_BACK in note or SENT_BACK in note)
    assert [rows[n][pass_stops.RECORDED_HEADING] for n in (4, 5)] == ["합격", "합격"]
    assert all(rows[n][pass_stops.HEADING] for n in rows), rows
    page, cells = written(tables, tmp_path)
    for sentence in (taken, sent):
        assert sentence in page and any(sentence in cell for cell in cells)


@pytest.mark.parametrize("changes, now, span, off", [
    ([], 0, ("10:00", None), True),
    ([], 100, ("10:00", None), False),
    ([("11:00", 0, 100)], 100, ("10:00", None), True),
    ([("09:00", 0, 100)], 100, ("10:00", None), False),
    ([("11:00", 100, 0), ("12:00", 0, 100)], 100, ("10:00", None), True),
    ([("11:00", 100, 0), ("12:00", 0, 100)], 100, ("10:00", "10:30"), False),
    ([("11:00", 100, 0)], 0, ("10:00", "10:30"), False),
    ([("11:00", 100, 0)], 0, ("10:00", None), True),
])
def test_when_the_two_person_check_was_off(changes, now, span, off):
    at = lambda clock: clock and f"2026-12-24T{clock}:00+00:00"  # noqa: E731
    state = dict(secondCheckPercent=now, accessHistory=[
        dict(event="second_check_percent", at=at(when), previous=before, current=after) for when, before, after in changes])
    assert report_first_page.check_was_off(state, *map(at, span)) is off


def test_no_sentence_without_a_photo():
    assert report_first_page.taken_back_notes(None) == report_first_page.taken_back_notes(dict(taken_back=0, sent_back=0)) == []
