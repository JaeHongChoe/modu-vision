"""The first page of a signed paper says only what is true and names what its figures are of (S332-S343)."""
from __future__ import annotations

import hashlib
import html
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import inspection, pass_stops, report_cover, report_evaluation, report_files, report_first_page, report_tables, store
from backend.api.v2.decision_reasons import reason_message
from backend.tests.test_api_v2 import create, imported, relabel, server, train  # noqa: F401
from backend.tests.test_api_v2 import photos as photos_of
from backend.tests.test_api_v2_reports import files
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    allow_exception, decide, disagree, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_evaluation_sheets import item  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_settlement_2026_12_20 import settle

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


def first_sheet(path):
    """The cells of the workbook's first sheet."""
    with zipfile.ZipFile(path) as book:
        sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
    return [text for text in sheet.itertext() if text.strip()]


def first_page(path):
    """The words of the HTML report's first page."""
    page = path.read_text(encoding="utf-8")
    cover = page[page.index('<section class="cover"'):page.index('<section class="sign"')]
    return html.unescape(re.sub(r"<[^>]+>", " ", cover))


def written(tables, tmp_path):
    """What the two files of the report say on their first page."""
    report_files.write_html(tmp_path / "report.html", "현장 검사 보고서", tables)
    report_files.write_xlsx(tmp_path / "report.xlsx", tables)
    return first_page(tmp_path / "report.html"), first_sheet(tmp_path / "report.xlsx")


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
    assert not row.get(pass_stops.HEADING)   # the state of the row is the reason; the column is for stops
    page, cells = written(tables, tmp_path)
    assert sentence in page and any(sentence in cell for cell in cells)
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
    # The two standing rejects of the earlier inspection are repeated; its dispute sends photo 1 back to a person.
    assert [rows[n]["현재 판정"] for n in range(1, 6)] == ["재검", "불합격", "불합격", "재검", "재검"], rows
    taken, = said(tables, TAKEN_BACK)
    sent, = said(tables, SENT_BACK)
    assert "합격 2장을" in taken and " 1장 있습니다" in sent and "합격" not in sent
    assert not any("3장" in note for note in tables.cover.notes if TAKEN_BACK in note or SENT_BACK in note)
    assert [rows[n][pass_stops.RECORDED_HEADING] for n in (4, 5)] == ["합격", "합격"]
    reasons = {n: rows[n][pass_stops.HEADING] for n in (1, 4, 5)}
    assert reasons[4] == reason_message("decision_undone") and reasons[5] == report_first_page.DISPUTED_HERE, reasons
    assert reasons[1] and "합격" not in reasons[1], reasons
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


# ------------------------------------------------------------------------------------------- S332, S321


def model_report(server_, pid, model, tmp_path):
    """The model report as a person downloads it."""
    app, api = server_
    sent = api.post(f"/api/v2/projects/{pid}/models/{model}/reports")
    assert sent.status_code == 202, sent.text
    url = f"/api/v2/projects/{pid}/report-jobs/{sent.json()['id']}"
    for _ in range(600):
        state = api.get(url).json()
        if state["state"] not in ("accepted", "running"):
            break
        time.sleep(.05)
    assert state["state"] == "completed", state
    for kind in ("html", "xlsx"):
        (tmp_path / f"model.{kind}").write_bytes(api.get(state["downloadUrls"][kind]).raise_for_status().content)
    whole = (tmp_path / "model.html").read_text(encoding="utf-8")
    behind = whole[whole.index("</section>", whole.index('<section class="sign"')):]
    return first_page(tmp_path / "model.html"), first_sheet(tmp_path / "model.xlsx"), behind


def test_the_first_page_of_a_model_report_says_that_its_figures_are_of_the_training_time(server, tmp_path):  # noqa: F811
    _, api = server
    pid = create(api, "학습 당시 수치")
    imported(api, pid, per_label=20)
    model = train(api, pid)["modelId"]

    page, cells, behind = model_report(server, pid, model, tmp_path)
    for words in ("학습 당시 이름표", "학습 후", "다시 평가한 결과"):
        assert words not in page and not any(words in cell for cell in cells)

    # One label corrected on a photo the figures are of, and not evaluated again.
    tested = [p for p in photos_of(api, pid)["items"] if p["split"] == "test"]
    corrected = tested[0]
    relabel(api, pid, corrected, "OK" if corrected["label"] == "NG" else "NG").raise_for_status()
    page, cells, corrected_behind = model_report(server, pid, model, tmp_path)
    sentence = ("학습 후 사진 1장의 이름표나 파일이 바뀌었습니다. 이 보고서의 평가 수치는 학습 당시 이름표로 낸 값이며 "
                "현재 이름표의 수치가 아닙니다. 평가 사진 가운데 바뀌었거나 삭제된 사진은 1장입니다.")
    never = "이 모델을 현재 이름표로 다시 평가하지 않았습니다."
    for text in (sentence, never):
        assert text in page and text in cells
    for name in ("놓친 불량", "평가 재검률", "과검출", "평가 사진"):
        assert f"학습 당시 이름표 · {name}" in page and f"학습 당시 이름표 · {name}" in cells
    rows_of = lambda text: re.findall(r"<tr>.*?</tr>", text.split("사진별", 1)[-1], re.S)  # noqa: E731
    assert rows_of(behind) and rows_of(corrected_behind) == rows_of(behind)   # the frozen rows stay

    # Evaluated again with the labels of now: its own figures stand beside those of then.
    again = api.post(f"/api/v2/projects/{pid}/models/{model}/evaluations")
    assert again.status_code == 201, again.text
    report_, scores = again.json(), again.json()["metrics"]
    page, cells, _ = model_report(server, pid, model, tmp_path)
    if scores["missed"]:   # the training decides: the first tile is then the figure of this evaluation
        assert "재평가 · 놓친 불량" in cells
        sentence = sentence.replace("이 보고서의 평가 수치는", "재평가를 뺀 평가 수치는")
    assert sentence in page and never not in page
    line, = [cell for cell in cells if f"시험 사진 {report_['originalTotal']}장 중 {report_['evaluated']}장 사용" in cell]
    defects = sum((corrected["id"] == p["id"]) != (p["label"] == "NG") for p in tested)
    known = lambda key: "미측정" if scores[key] is None else f"{scores[key]}장"  # noqa: E731
    assert f"불량 사진 {defects}장 중 놓친 불량 {known('missed')} · 과검출 {known('falseRejects')}" in line, (line, scores)
    assert line in page and line.startswith("마지막 평가 ") and "다시 평가한 결과" in cells and "다시 바뀌었습니다" not in line

    # Corrected once more after that evaluation: it is not of the labels of now either.
    relabel(api, pid, dict(id=tested[1]["id"]), "OK" if tested[1]["label"] == "NG" else "NG").raise_for_status()
    page, _, _ = model_report(server, pid, model, tmp_path)
    assert "학습 후 사진 2장의 이름표나 파일이 바뀌었습니다." in page
    assert "이 평가 뒤에 시험 사진 1장이 다시 바뀌었습니다." in page


def test_added_photos_alone_do_not_make_the_figures_wrong(server, tmp_path):  # noqa: F811
    _, api = server
    pid = create(api, "추가한 사진")
    imported(api, pid, per_label=20, offset=300)
    model = train(api, pid)["modelId"]
    imported(api, pid, per_label=1, offset=900)
    page, _, _ = model_report(server, pid, model, tmp_path)
    assert "학습 후 사진 2장이 추가되었습니다. 이 보고서의 평가 수치는 학습 당시 이름표로 낸 값입니다." in page
    assert "평가에 쓴 사진의 이름표와 파일은 바뀌지 않았습니다." in page and "수치가 아닙니다" not in page


@pytest.mark.parametrize("change, words", [
    (dict(added=3, removed=0, edited=0, splitOnly=0), "사진 3장이 추가되었습니다."),
    (dict(added=0, removed=3, edited=0, splitOnly=0), "사진 3장이 삭제되었습니다."),
    (dict(added=0, removed=0, edited=3, splitOnly=3), "사진 3장의 학습·평가 배정만 바뀌었습니다."),
    (dict(added=0, removed=0, edited=3, splitOnly=None), "사진 3장의 학습 자료가 바뀌었습니다."),
    (dict(added=0, removed=0, edited=3, splitOnly=0), "사진 3장의 이름표나 파일이 바뀌었습니다."),
    (dict(added=1, removed=1, edited=3, splitOnly=1),
     "사진 5장이 바뀌었습니다(추가 1장 · 삭제 1장 · 이름표나 파일 변경 2장 · 학습·평가 배정만 변경 1장)."),
])
def test_the_change_is_said_in_the_words_of_the_result_page(change, words):
    """The same list stands in web/src/screens/access/TrainingTimeNote.test.tsx."""
    count = change["added"] + change["removed"] + change["edited"]
    assert report_first_page.photo_changes(dict(change, count=count)) == words


def test_a_figure_of_the_later_evaluation_is_not_called_one_of_the_training_time():
    """A later evaluation that missed defects puts its own figure in the first tile (``재평가``)."""
    since = dict(changed=True, change=dict(count=1, added=0, removed=0, edited=1, splitOnly=0), evaluated=1, again=None)
    cover = report_cover.Cover(title="", document="", generated="", facts=[], basis_status="", basis=[], charts=[], notes=[], kpis=[
        report_cover.Kpi("재평가 · 놓친 불량", "4장", ""), report_cover.Kpi("과검출", "0장", "")])
    report_first_page.of_training_time(cover, since)
    assert [kpi.label for kpi in cover.kpis] == ["재평가 · 놓친 불량", "학습 당시 이름표 · 과검출"]
    (_, sentence), = cover.facts
    assert "이 보고서의 평가 수치" not in sentence
    assert "재평가를 뺀 평가 수치는 학습 당시 이름표로 낸 값이며 현재 이름표의 수치가 아닙니다." in sentence
    many = dict(since, change=dict(count=49_380, added=12_345, removed=12_345, edited=24_690, splitOnly=12_345), evaluated=12_345)
    longest = report_first_page.change_sentence(many, True)
    assert report_cover.clip(longest) == longest   # the first page shows it whole


# ------------------------------------------------------------------------------------------------ S337


def changed(tables):
    """[row] of ‘판정 변경 이력’."""
    table, = [t for t in tables if t.name == "판정 변경 이력"]
    return [dict(zip(table.columns, row, strict=True)) for row in table.rows]


def test_a_settlement_and_a_dispute_are_told_with_their_verdicts_and_the_leads_reason(reviewers, tmp_path):  # noqa: F811
    """The day of the walk: a pass given over a reject on the review page is a dispute, and no answer of the list."""
    api, other, base, project = reviewers
    run = upload(api, base, ["a.png", "b.png", "c.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    decide(api, run, summary, 1, "OK", 1, override=True).raise_for_status()
    settle(api, run, summary, "OK", 2, reason="얼룩을 닦은 뒤 다시 보았습니다.").raise_for_status()

    tables = report(api, project, run)
    rows = changed(tables)
    assert [(r["동작"], r["이전 판정"], r["변경 판정"], r["사유"]) for r in rows] == [
        ("판정", "—", "불합격", None),
        ("다른 의견", "불합격", "합격 의견", None),
        ("이견 정리", "불합격 · 합격 의견", "합격 (불합격 의견이 남아 재검)", "얼룩을 닦은 뒤 다시 보았습니다."),
    ], rows
    facts = dict(tables.cover.facts)
    assert facts["의견이 달랐던 사진"] == "1장 · 이 가운데 담당자가 이견을 정리한 사진 1장"
    assert report_first_page.SETTLED_AS_PASS not in facts   # it waits, it did not end as a pass
    assert report_first_page.SECOND_ANSWERS not in facts   # nobody answered in the list: that line counts other things

    # The author of the reject takes it back, and the lead passes the photo again: the settlement ended as a pass.
    undo_at(other, run, summary, 1, 3)
    decide(api, run, summary, 1, "OK", 4).raise_for_status()
    tables = report(api, project, run)
    assert photos(tables)[1]["현재 판정"] == "합격"
    named = report_first_page.SETTLED_AS_PASS
    assert dict(tables.cover.facts)[named] == "1장 (사진 번호 1) · 한 사람은 불합격으로 판정했습니다."
    page, cells = written(tables, tmp_path)
    assert named in page and "1장 (사진 번호 1)" in page and named in cells and any("1장 (사진 번호 1)" in cell for cell in cells)


def test_an_answer_of_the_second_check_list_shows_the_verdict_it_disagrees_with(reviewers):  # noqa: F811
    api, other, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    disagree(other, base, vote="NG")
    decide(api, run, summary, 2, "NG", 0).raise_for_status()
    disagree(other, base, vote="OK")
    settle(api, run, summary, "NG", 2, pid=2).raise_for_status()

    tables = report(api, project, run)
    rows = changed(tables)
    told = {(r["사진 번호"], r["차수"]): (r["동작"], r["이전 판정"], r["변경 판정"]) for r in rows}
    assert told[1, 2] == ("다른 의견", "합격", "불합격 의견"), rows
    assert told[2, 2] == ("다른 의견", "불합격", "합격 의견"), rows
    assert told[2, 3] == ("이견 정리", "불합격 · 합격 의견", "불합격"), rows
    facts = dict(tables.cover.facts)
    assert facts["의견이 달랐던 사진"] == "2장 · 이 가운데 담당자가 이견을 정리한 사진 1장"
    assert facts[report_first_page.SECOND_ANSWERS].startswith("동의 0건 · 다른 의견 2건")
    assert report_first_page.SETTLED_AS_PASS not in facts


# ------------------------------------------------------------------------------------------------ S340


def zone_named(page, cells, zone, *names):
    """Every named time of the first page ends with the zone, in both files."""
    for name in names:
        value = cells[cells.index(name) + 1]
        assert value.endswith(f"({zone})"), (name, value)
        assert value in page, (name, value)


def test_the_times_of_every_first_page_name_the_zone_the_tables_name(reviewers, tmp_path):  # noqa: F811
    api, _, base, project = reviewers
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    tables = report(api, project, run)
    info = next(table for table in tables if any(row[0] == "시각 표시 시간대" for row in table.rows))
    zone = dict(row[:2] for row in info.rows)["시각 표시 시간대"]
    page, cells = written(tables, tmp_path)
    zone_named(page, cells, zone, "생성 시각", "기간")


def test_the_times_of_a_model_report_name_the_zone(server, tmp_path):  # noqa: F811
    from backend.api.v2.display_names import shown_zone, zone_label

    _, api = server
    pid = create(api, "시간대")
    imported(api, pid, per_label=20, offset=1200)
    page, cells, _ = model_report(server, pid, train(api, pid)["modelId"], tmp_path)
    zone_named(page, cells, zone_label(shown_zone(None)), "생성 시각", "기간")


# ------------------------------------------------------------------------------------------------ S338


def test_the_evaluation_sheet_counts_photos_and_inspection_records_apart():
    sheet = SimpleNamespace(photos=SimpleNamespace(total=30), selection=SimpleNamespace(records=54), load=SimpleNamespace(waiting=32))
    assert report_evaluation.waiting_text(sheet) == "서로 다른 사진 30장 중 · 검사 기록 54건 중 확인 대기 32건"


# ------------------------------------------------------------------------------------------------ S342


# The same list stands in web/src/screens/operation/SheetFigures.test.tsx: page and paper round alike.
DURATIONS = [(0, "0초"), (.04, "0초"), (.05, "0.1초"), (.25, "0.3초"), (4.5, "4.5초"), (59.94, "59.9초"), (59.95, "1분 0초"),
             (60.5, "1분 1초"), (62.5, "1분 3초"), (63.5, "1분 4초"), (3599.4, "59분 59초"), (3599.5, "1시간 0분"),
             (3725, "1시간 2분"), (None, "미측정")]
HOURS = [(0, "0시간"), (.25, "0.3시간"), (.35, "0.4시간"), (2, "2시간"), (8.04, "8시간"), (1234.56, "1,234.6시간"), (None, "미측정")]


def test_a_duration_is_rounded_half_up():
    assert [report_evaluation.duration(value) for value, _ in DURATIONS] == [text for _, text in DURATIONS]
    assert [report_evaluation.hours_text(value) for value, _ in HOURS] == [text for _, text in HOURS]


# ------------------------------------------------------------------------------------------------ S341


def test_the_evaluation_sheet_says_how_many_good_photos_are_of_a_deleted_inspection(item):  # noqa: F811
    run, kept = "c" * 32, "d" * 32
    decided = lambda pid: dict(source="run", rowId=pid, overrideHistory=[  # noqa: E731
        dict(pid=pid, revision=1, event="decision", decision="OK", actor="inspector", at=item.clock.isoformat())])
    for number, folder in ((1, run), (2, run), (3, kept)):
        item.add("OK", runId=folder, decisionId=f"{folder}-{number}", **decided(number))
    # One picture of the deleted inspection was inspected in another one too: it can still be opened there.
    twice = hashlib.sha256(b"twice").hexdigest()
    for number, folder in ((4, run), (5, kept)):
        item.add("OK", runId=folder, decisionId=f"{folder}-{number}", photoHash=twice, **decided(number))
    item.add(None, count=2)
    assert item.preview()["photos"]["goodInDeletedRuns"] == 0
    with store.transaction(item.project) as state:
        state.setdefault("archivedInspections", {})[run] = dict(deletedAt=datetime.now(timezone.utc).isoformat())

    made = item.create()
    assert made["photos"]["good"] == 4 and made["photos"]["goodInDeletedRuns"] == 2
    page, _, sheets = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    text = html.unescape(re.sub(r"<[^>]+>", " ", page if isinstance(page, str) else page.decode()))
    assert re.search(r"생성 시각\s+\d{4}-\d\d-\d\d \d\d:\d\d \(UTC\)", text)   # S340
    assert "서로 다른 사진 6장 중 · 검사 기록 7건 중 확인 대기 2건" in text
    assert "재검률 100.0% · 판정한 검사 기록 7건 중" in text
    deleted = "양품으로 확인 4장 가운데 2장은 삭제한 검사에만 기록이 있어 검사 화면에서 다시 열 수 없습니다."
    assert text.count(deleted) == 2   # the first page and ‘사진 구분’
    assert deleted in str(sheets)
    old = report_evaluation.deleted_text(SimpleNamespace(good=4, goodInDeletedRuns=None))
    assert old == ""   # a sheet made before it was counted says nothing about it
