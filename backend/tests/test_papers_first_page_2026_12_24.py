"""The first page of a signed paper says only what is true and names what its figures are of (S332-S343)."""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    access, decision_records, inspection, inspection_counts, inspection_evidence, pass_stops, photo_history, report_cover,
    report_evaluation,
    report_files, report_first_page, report_tables, store, verdicts,
)
from backend.api.v2.decision_reasons import reason_message
from backend.tests.test_api_v2 import create, imported, relabel, server, train  # noqa: F401
from backend.tests.test_api_v2 import photos as photos_of
from backend.tests.test_api_v2_reports import files
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    allow_exception, decide, disagree, held_pass, model_pass, project_of, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers, undo  # noqa: F401
from backend.tests.test_evaluation_sheets import item  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_settlement_2026_12_20 import settle
from backend.tests.test_waiting_pass_outputs_2026_12_22 import second_person

TAKEN_BACK = "판정한 뒤의 변경으로 합격"
SENT_BACK = "사람이 다시 확인해야 하는 사진이"
WITHDRAWN = "판정 결과를 더 이상 쓰지 않아 원본을 다시 확인해야 하는 사진이"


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
    cover = page[page.index('<section class="cover"'):page.index('<main class="detail"')]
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


@pytest.mark.usefixtures("opened_release")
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
    # Everybody may read a report. The two whose earlier rejects wait for a second person read in it like photos whose
    # earlier inspection nobody decided (R308): the sentence is about the one on which two people differ.
    assert " 1장 있습니다" in sentence and "합격" not in sentence and "이유 열" in sentence
    assert all(rows[n][pass_stops.HEADING] for n in (1, 2, 3)) and not any(rows[n][pass_stops.HEADING] for n in (4, 5, 6))
    # A re-check that had been a pass and gives no reason would say that somebody was first.
    assert {(rows[n][pass_stops.HEADING], rows[n].get(pass_stops.RECORDED_HEADING)) for n in (2, 3)} == {
        (reason_message("inherited_review"), None)}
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


def test_unreadable_actions_do_not_break_the_report_or_turn_into_legacy_passes(reviewers):  # noqa: F811
    from backend.tests.test_secondcheck_undo_2026_12_24 import set_action

    api, _, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["first.png", "second.png", "third.png"])
    summary = terminal(api, run)
    for pid in (1, 2, 3):
        decide(api, run, summary, pid, "OK", 0).raise_for_status()
    set_action(project, run, 1, 1, "{")
    set_action(project, run, 2, 1, json.dumps(dict(verdict="OK")))
    set_action(project, run, 3, 0, "{")
    tables = report(api, project, run)
    assert [row["현재 판정"] for row in photos(tables).values()] == ["재검"] * 3
    assert said(tables, TAKEN_BACK) == []


def test_a_pass_whose_agreement_was_taken_back_was_a_pass_until_then(reviewers, tmp_path):  # noqa: F811
    """Two people passed photo 1 and the second one took the word back. Photo 2 has only waited for its second person."""
    api, other, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    for pid in (1, 2):
        decide(api, run, summary, pid, "OK", 0).raise_for_status()
    second_person(other, base, run)
    tables = report(api, project, run)
    assert photos(tables)[1]["현재 판정"] == "합격" and said(tables, TAKEN_BACK) == []
    undo(other, run, other.get(run).raise_for_status().json(), 1).raise_for_status()
    tables = report(api, project, run)
    sentence, = said(tables, TAKEN_BACK)
    assert "합격 1장을" in sentence and said(tables, SENT_BACK) == []
    rows = photos(tables)
    assert [(rows[n]["현재 판정"], rows[n]["처리 상태"]) for n in (1, 2)] == [("재검", "두 사람 확인 대기")] * 2
    assert rows[1][pass_stops.RECORDED_HEADING] == "합격"
    page, cells = written(tables, tmp_path)
    assert sentence in page and any(sentence in cell for cell in cells)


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
    assert reasons[4] == reason_message("decision_undone") and reasons[5] == reason_message("opinions_differ"), reasons
    assert reasons[1] and "합격" not in reasons[1], reasons
    page, cells = written(tables, tmp_path)
    for sentence in (taken, sent):
        assert sentence in page and any(sentence in cell for cell in cells)


def test_passes_whose_model_was_stopped_have_a_sentence_and_a_number_of_their_own(reviewers, monkeypatch, tmp_path):  # noqa: F811
    """The result itself is not used any more: neither a pass taken back nor a photo sent back by a person's word."""
    api, other, base, project = reviewers
    stand_in(monkeypatch, model_pass)
    allow_exception(api, base)
    run = upload(api, base, ["a.png", "b.png", "c.png", "d.png", "e.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 5, "NG", 0, override=True).raise_for_status()
    assert said(report(api, project, run), WITHDRAWN) == []
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        decided = dict(db.execute("select id,decision from photos"))
        for pid in (1, 2, 3, 5):   # as the check after an upgrade does (``inspection_counts._check_old_models``)
            inspection_counts._hold(db, pid, decided[pid], False, modelInputIssue=True)
        inspection_counts._hold(db, 4, decided[4], False, inputIssue="multiple_frames")
    tables = report(api, project, run)
    rows = photos(tables)
    stopped, refused = report_first_page.MODEL_STOPPED, report_first_page.INPUT_REFUSED
    assert [rows[n]["처리 상태"] for n in (1, 2, 3, 4)] == [stopped] * 3 + [refused], rows
    assert rows[5]["현재 판정"] == "불합격"   # a person's reject stands
    sentence, = said(tables, WITHDRAWN)
    assert f" 4장 있습니다({stopped} 3장, {refused} 1장)." in sentence and "처리 상태 열" in sentence
    assert said(tables, TAKEN_BACK) == said(tables, SENT_BACK) == []
    page, cells = written(tables, tmp_path)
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
def test_when_one_person_was_enough(changes, now, span, off):
    at = lambda clock: clock and f"2026-12-24T{clock}:00+00:00"  # noqa: E731
    state = dict(secondCheckPercent=now, accessHistory=[
        dict(event="second_check_percent", at=at(when), previous=before, current=after) for when, before, after in changes])
    assert report_first_page.one_person_was_enough(state, *map(at, span)) is off


def cut_record(at, *changes):
    """A record of the project's access that was cut at its limit: its first entry is of ``at``."""
    changes = [dict(event="second_check_percent", at=when, previous=before, current=after) for when, before, after in changes]
    return [dict(event="assign", at=at)] * (access.HISTORY_LIMIT - len(changes)) + changes


def test_a_setting_that_cannot_be_known_is_neither_on_nor_off():
    at = lambda clock: f"2026-12-24T{clock}:00+00:00"  # noqa: E731
    enough = report_first_page.one_person_was_enough
    state = dict(secondCheckPercent=100, accessHistory=cut_record(at("12:00"), (at("13:00"), 0, 100)))
    assert enough(state, at("10:00"), at("11:00")) is None
    assert enough(state, at("10:00")) is True   # off from 12:00 to 13:00 at least
    assert enough(state, at("14:00")) is False
    assert enough(dict(secondCheckPercent=100, accessHistory=cut_record(at("12:00"))), at("10:00")) is None
    assert enough(dict(secondCheckPercent=100, accessHistory=cut_record("no time")), at("14:00")) is None
    # A time that cannot be read: of the pass, of what came after it, of the change of the setting.
    switched = lambda when: dict(secondCheckPercent=100, accessHistory=[  # noqa: E731
        dict(event="second_check_percent", at=when, previous=0, current=100)])
    assert enough(switched(at("12:00")), "no time") is enough(switched(at("12:00")), None) is None
    assert enough(switched(at("12:00")), at("10:00"), "no time") is None
    assert enough(switched("no time"), at("10:00")) is None
    # The setting was the same all along: no time is needed.
    assert enough(dict(secondCheckPercent=100), "no time") is False
    assert enough(dict(secondCheckPercent=0), "no time", at("11:00")) is True


CANNOT_TELL = "당시 합격이었는지 확인할 수 없는 재검 사진이"


@pytest.mark.parametrize("unknown", ["cut record", "time of the pass", "time of the setting"])
def test_a_pass_nobody_can_say_of_whether_it_stood_has_a_line_of_its_own(reviewers, unknown, tmp_path):  # noqa: F811
    """This version recorded the passes. Photos 1 and 2 are known to have stood, of 3 to 5 nobody can say."""
    api, _, base, project = reviewers
    run = upload(api, base, [f"{n}.png" for n in range(1, 7)])
    summary = terminal(api, run)
    for pid in range(1, 6):
        decide(api, run, summary, pid, "OK", 0).raise_for_status()
    for pid in (1, 2):   # passes of the released version stood whatever the setting was
        as_released(project, run, pid)
    second_check(api, base, 100)
    tables = report(api, project, run)
    assert "합격 5장을" in said(tables, TAKEN_BACK)[0] and said(tables, CANNOT_TELL) == []
    later = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
    if unknown == "cut record":
        with store.transaction(project) as state:
            state["accessHistory"] = cut_record(later)
    elif unknown == "time of the setting":
        with store.transaction(project) as state:
            for entry in state["accessHistory"]:
                if entry["event"] == "second_check_percent":
                    entry["at"] = "no time"
    else:
        with inspection.connection(inspection.home(project) / run_id(run)) as db:
            db.execute("update decisions set at='no time' where pid in (3,4,5)")
    tables = report(api, project, run)
    rows = photos(tables)
    assert "합격 2장을" in said(tables, TAKEN_BACK)[0] and said(tables, SENT_BACK) == []
    sentence, = said(tables, CANNOT_TELL)
    marked = [pid for pid, row in rows.items() if row.get(pass_stops.RECORDED_HEADING) == report_first_page.UNTOLD]
    assert marked == [3, 4, 5]
    assert sentence.endswith(f"{CANNOT_TELL} 3장 있습니다(당시 판정 ‘합격 여부 확인 불가’). 이 사진은 위의 합격 수에 넣지 않았습니다.")
    assert {rows[pid]["현재 판정"] for pid in marked} == {"재검"}
    assert tables.cover.notes.index(sentence) == tables.cover.notes.index(said(tables, TAKEN_BACK)[0]) + 1
    page, cells = written(tables, tmp_path)
    assert sentence in page and any(sentence in cell for cell in cells)


def test_a_pass_nobody_can_say_of_is_not_counted_among_the_photos_sent_back(reviewers):  # noqa: F811
    """Taken back by hand afterwards: it stands in the line of its own only, and that line names no sentence above it."""
    api, _, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    undo_at(api, run, summary, 1, 1)
    assert said(report(api, project, run), CANNOT_TELL) == []   # the record is whole: it had only waited
    with store.transaction(project) as state:
        state["accessHistory"] = cut_record((datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat())
    tables = report(api, project, run)
    sentence, = said(tables, CANNOT_TELL)
    assert " 1장 있습니다" in sentence and "위의" not in sentence
    assert said(tables, TAKEN_BACK) == said(tables, SENT_BACK) == []
    row = photos(tables)[1]
    assert row[pass_stops.RECORDED_HEADING] == report_first_page.UNTOLD
    assert row[pass_stops.HEADING] == reason_message("decision_undone")


def as_released(project, run, pid, *rows):
    """The history of a photo as the released version of 2026-12-17 wrote it: rows without an action beside them.
    ``rows``: (event, previous, decision, actor, at)."""
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        photo_history.schema(db)
        db.execute("delete from decision_actions where pid=?", (pid,))
        if rows:
            db.execute("delete from decisions where pid=?", (pid,))
            for revision, (event, previous, decision, actor, at) in enumerate(rows, 1):
                db.execute("insert into decisions values(?,?,?,?,?,?,?)", (pid, revision, event, previous, decision, actor, at))
            _, _, decision, actor, at = rows[-1]
            db.execute("update photos set decision=?,reviewer=?,reviewedAt=? where id=?",
                       (decision, actor if decision else None, at if decision else None, pid))


@pytest.mark.parametrize("share", [1, 30, 99, 100])
def test_every_pass_of_the_released_version_stood_and_is_taken_back(reviewers, share):  # noqa: F811
    """In the release of 2026-12-17 the second check held no pass back, at any setting: its papers said 합격 and the file
    went to the pass folder. A pass this version recorded under the same setting waited from the start."""
    api, _, base, project = reviewers
    run = upload(api, base, [f"{n}.png" for n in range(1, 7)])
    summary = terminal(api, run)
    second_check(api, base, 100)
    for pid in range(1, 7):
        decide(api, run, summary, pid, "OK", 0).raise_for_status()
    with store.transaction(project) as state:
        state["secondCheckPercent"] = share
        state["accessHistory"] = [e for e in state["accessHistory"] if e["event"] != "second_check_percent"]
    assert said(report(api, project, run), TAKEN_BACK) == []   # this version recorded them: they waited from the start
    for pid in range(1, 6):
        as_released(project, run, pid)
    tables = report(api, project, run)
    sentence, = said(tables, TAKEN_BACK)
    assert "합격 5장을" in sentence, sentence
    rows = photos(tables)
    assert {rows[pid].get(pass_stops.RECORDED_HEADING) for pid in range(1, 6)} == {"합격"}
    assert {rows[pid]["처리 상태"] for pid in rows} == {"두 사람 확인 대기"}


@pytest.mark.parametrize("action", ["none", "frozen", "unverified"])
def test_a_pass_of_the_released_version_stood_until_the_next_row(reviewers, action):  # noqa: F811
    """However this version keeps the row of the earlier one, the pass counts, also when something came after it."""
    api, other, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    as_released(project, run, 1)
    # That version wrote no act in the ledger either. Leaving a current act opposite a frozen row
    # would be two conflicting histories, which the next write must refuse.
    with decision_records.connection(store.v2_dir(project)) as book:
        assert book.execute("update mes.decisions set body=json_remove(body,'$.overrideHistory[0].act') where id=?",
                            (run_id(run) + "-1",)).rowcount == 1
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        # A frozen action keeps the whole earlier result, including who spoke and when.
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        recorded = photo_history.stored(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1), spec)
        meta = dict(frozen=dict(kind=verdicts.LEGACY, state=recorded),
                    unverified=dict(kind=verdicts.DECIDE, verdict="OK", unverified=True)).get(action)
        if meta:
            db.execute("insert into decision_actions values(1,1,?)", (json.dumps(meta),))
    assert "합격 1장을" in said(report(api, project, run), TAKEN_BACK)[0]
    shown, = (row["decisionRevision"] for row in other.get(run + "/photos").json()["items"])   # they may not know of the first
    decide(other, run, summary, 1, "NG", shown, override=True).raise_for_status()   # the next row, by this version
    decide(api, run, summary, 1, "OK", 2, override=True).raise_for_status()
    tables = report(api, project, run)
    assert photos(tables)[1]["현재 판정"] == "재검" and "합격 1장을" in said(tables, TAKEN_BACK)[0]


def test_a_pass_the_released_version_took_over_from_another_inspection_is_not_counted(reviewers):  # noqa: F811
    """That version wrote it as the first decision, with the time of the other inspection, and an undo of it cleared the
    mark of where it came from."""
    api, _, base, project = reviewers
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    for pid in (1, 2):
        decide(api, run, summary, pid, "OK", 0).raise_for_status()
        undo_at(api, run, summary, pid, 1)
    now = datetime.now(timezone.utc)
    before, here, after = (now - timedelta(days=1)).isoformat(), now.isoformat(), (now + timedelta(seconds=1)).isoformat()
    as_released(project, run, 1, ("decision", None, "OK", "inspector", before), ("undo", "OK", None, "inspector", after))
    as_released(project, run, 2, ("decision", None, "OK", "inspector", here), ("undo", "OK", None, "inspector", after))
    tables = report(api, project, run)
    assert [photos(tables)[pid]["현재 판정"] for pid in (1, 2)] == ["재검", "재검"]
    assert "합격 1장을" in said(tables, TAKEN_BACK)[0]   # the second photo; its pass was given in this inspection


def test_a_pass_an_earlier_version_left_without_a_history_is_taken_back(reviewers):  # noqa: F811
    api, _, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["a.png"])
    decide(api, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    assert said(report(api, project, run), TAKEN_BACK) == []
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        db.execute("delete from decisions")
        db.execute("delete from decision_actions")
    tables = report(api, project, run)
    assert photos(tables)[1]["현재 판정"] == "재검"
    assert "합격 1장을" in said(tables, TAKEN_BACK)[0]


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
    behind = whole[whole.index('<main class="detail"'):]
    return first_page(tmp_path / "model.html"), first_sheet(tmp_path / "model.xlsx"), behind


def photos_of_test(api, pid):
    return [p for p in photos_of(api, pid)["items"] if p["split"] == "test"]


def test_the_first_page_of_a_model_report_says_that_its_figures_are_of_the_training_time(server, tmp_path, monkeypatch):  # noqa: F811
    _, api = server
    pid = create(api, "학습 당시 수치")
    imported(api, pid, per_label=20)
    model = train(api, pid)["modelId"]

    page, cells, behind = model_report(server, pid, model, tmp_path)
    tiles = ("놓친 불량", "사람이 확인할 사진", "과검출", "평가 사진")
    values = {name: cells[cells.index(name) + 1] for name in tiles}
    for words in ("학습 당시 이름표", "학습 후", "다시 평가한 결과"):
        assert words not in page and not any(words in cell for cell in cells)

    # One label corrected on a photo the figures are of, and not evaluated again.
    tested = photos_of_test(api, pid)
    corrected = tested[0]
    relabel(api, pid, corrected, "OK" if corrected["label"] == "NG" else "NG").raise_for_status()
    page, cells, corrected_behind = model_report(server, pid, model, tmp_path)
    again_needed, reason = "다시 평가 필요", "평가한 뒤 사진 1장의 이름표가 바뀌었습니다."
    sentence = "학습 후 사진 1장의 이름표나 파일이 바뀌었습니다. 평가 사진 가운데 바뀌었거나 삭제된 사진은 1장입니다."
    never = "이 모델을 현재 기준으로 다시 평가하지 않았습니다."
    for text in (f"저장된 평가: {reason} 다시 평가하십시오.", sentence, never):
        assert text in page and text in cells
    # No figure stands as one of now. The figures of then are in a table that says so, with the values they had.
    assert {name: cells[cells.index(name) + 1] for name in ("놓친 불량", "사람이 확인할 사진", "과검출")} == dict.fromkeys(
        ("놓친 불량", "사람이 확인할 사진", "과검출"), f"{again_needed} ({reason})")
    rows_of = lambda text: dict(re.findall(r"<tr><td>([^<]*)</td><td>([^<]*)</td></tr>", text))  # noqa: E731
    then = rows_of(corrected_behind.split("이전 평가 기록 · 현재 검사 성능 아님", 1)[1])
    assert f"{then['평가 사진']}장" == values["평가 사진"].split()[0] == f"{len(photos_of_test(api, pid))}장"
    assert f"{then['놓친 불량']}장" == values["놓친 불량"].split()[0] and then["사용 제한"] == reason
    assert then["놓친 불량"] == rows_of(behind)["놓친 불량"] and "사진별 결과" not in corrected_behind

    # Evaluated again with the labels of now: its own figures are the ones of the report.
    again = api.post(f"/api/v2/projects/{pid}/models/{model}/evaluations")
    assert again.status_code == 201, again.text
    report_, scores = again.json(), again.json()["metrics"]
    known = lambda key: "미측정" if scores[key] is None else f"{scores[key]}장"  # noqa: E731
    assert report_["evaluated"] == report_["originalTotal"] == len(tested)
    from backend.api.v2 import inspection_region
    # The training decides whether that evaluation misses a defect. No sentence calls its figures those of then either way.
    miss = dict(regionHold="inspection_region_missed", regionEvaluation=dict(evaluated=6, originalTotal=6, missed=1))
    for held in (None, miss, {}):
        with monkeypatch.context() as patched:
            if held is not None:
                patched.setattr(inspection_region, "pass_context", lambda *a, **k: dict(held))
            page, cells, _ = model_report(server, pid, model, tmp_path)
        line, = [cell for cell in cells if "현재 기준으로 다시 평가했습니다. 이 평가는 자동 합격의 근거로 쓰지 않습니다." in cell]
        day = line.split("에 현재", 1)[0]
        assert {name: cells[cells.index(name) + 1] for name in ("시험 사진", "불량 사진", "놓친 불량", "과검출")} == {
            "시험 사진": f"{len(tested)}장 ({day})",
            "불량 사진": f"{known('defects')} ({day})", "과검출": f"{known('falseRejects')} ({day})",
            "놓친 불량": f"{known('missed')} ({day})"}
        # What goes to a person has one name on both sides, and its parts stand beside the date.
        from backend.api.v2 import review_counts
        work = review_counts.evaluation_work(scores, held=True)
        name, number, parts = review_counts.work_figure(work)
        assert number == scores["review"]
        assert cells[cells.index(name) + 1] == f"{known('review')} ({f'{parts} · ' if parts else ''}{day})"
        assert line in page and sentence in cells
        for text in (reason, never, again_needed, "학습 당시 이름표"):
            assert text not in page and not any(text in cell for cell in cells)

    # Corrected once more after that evaluation: it is not of the labels of now either.
    relabel(api, pid, dict(id=tested[1]["id"]), "OK" if tested[1]["label"] == "NG" else "NG").raise_for_status()
    page, cells, _ = model_report(server, pid, model, tmp_path)
    assert "평가한 뒤 사진 2장의 이름표가 바뀌었습니다." in page and "학습 후 사진 2장의 이름표나 파일이 바뀌었습니다." in page
    assert cells[cells.index("놓친 불량") + 1] == f"{again_needed} (평가한 뒤 사진 2장의 이름표가 바뀌었습니다.)"
    assert "이 평가 뒤에 시험 사진 1장이 다시 바뀌었습니다." in page


def test_a_recorded_miss_is_not_a_photo_edit_after_reevaluation(monkeypatch):
    from backend.api.v2 import model_manifests

    photo = dict(label="defect", sha256="one", split="test")
    state = dict(photos={"one": dict(photo, recordedMiss=dict(reason=None, count=1))})
    monkeypatch.setattr(model_manifests, "read", lambda *_: {"state": state})
    entry = dict(evaluations=[dict(manifestDigest="test", evaluatedAt=1, originalTotal=1, evaluated=1,
                                   metrics=dict(total=1, missed=1, falseRejects=0, review=1))])

    def detail(live):
        return report_first_page._evaluated_again(dict(task="anomaly"), entry, {"one": live}, timezone.utc)[1]

    assert "불량 사진 1장 중 놓친 불량 1장" in detail(photo)
    assert "다시 바뀌었습니다" not in detail(photo)
    for changed in (dict(photo, label="good"), dict(photo, sha256="two")):
        assert "시험 사진 1장이 다시 바뀌었습니다" in detail(changed)


def test_added_photos_alone_do_not_make_the_figures_wrong(server, tmp_path):  # noqa: F811
    _, api = server
    pid = create(api, "추가한 사진")
    imported(api, pid, per_label=20, offset=300)
    model = train(api, pid)["modelId"]
    imported(api, pid, per_label=1, offset=900)
    page, _, _ = model_report(server, pid, model, tmp_path)
    assert "학습 후 사진 2장이 추가되었습니다. 이 보고서의 평가 수치는 학습 당시 이름표로 낸 값입니다." in page
    assert "평가에 쓴 사진의 이름표와 파일은 바뀌지 않았습니다." in page and "수치가 아닙니다" not in page


UNKNOWN = "학습 후 사진이나 이름표가 바뀌었는지 확인할 수 없습니다."


def test_a_model_whose_training_kept_no_record_says_that_a_change_cannot_be_told(server, tmp_path):  # noqa: F811
    """‘미측정’ of the tables is said on the first page too: a figure without a mark and a word reads as current."""
    app, api = server
    pid = create(api, "학습 기록 없음")
    imported(api, pid, per_label=20, offset=2100)
    model = train(api, pid)["modelId"]
    page, cells, _ = model_report(server, pid, model, tmp_path)
    assert UNKNOWN not in page and not any(UNKNOWN in cell for cell in cells)
    url = f"/api/v2/projects/{pid}/models/{model}"
    api.get(url + "/results").raise_for_status()   # the stored result is what an earlier version left
    with store.edit_job(project_of(app, pid), model) as entry:
        entry.pop("manifestDigest")
    page, cells, behind = model_report(server, pid, model, tmp_path)
    sentence, = [cell for cell in cells if UNKNOWN in cell]
    assert sentence == report_first_page.unknown_sentence() and sentence in page and cells.count("학습 후 변경") == 1
    assert "미측정" in behind[behind.index("데이터 변경"):][:80]


def test_the_page_of_a_deleted_model_says_that_a_change_cannot_be_told(server, tmp_path):  # noqa: F811
    _, api = server
    pid = create(api, "삭제한 모델")
    imported(api, pid, per_label=20, offset=2400)
    model = train(api, pid)["modelId"]
    url = f"/api/v2/projects/{pid}/models/{model}"
    api.get(url + "/results").raise_for_status()
    api.delete(url).raise_for_status()
    page, cells, _ = model_report(server, pid, model, tmp_path)
    assert "확인 및 승인" not in page and all("성명·서명·일자" not in cell for cell in cells)
    assert UNKNOWN in page and any(UNKNOWN in cell for cell in cells)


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
    unknown = report_first_page.unknown_sentence(True)
    assert report_cover.clip(unknown) == unknown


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
    assert dict(tables.cover.facts)[named] == "1장 (사진 번호 1) · 한 사람 이상이 불합격으로 판정했습니다."
    page, cells = written(tables, tmp_path)
    assert named in page and "1장 (사진 번호 1)" in page and named in cells and any("1장 (사진 번호 1)" in cell for cell in cells)


@pytest.mark.parametrize("first, then", [("OK", "NG"), ("NG", "OK")])
def test_a_good_and_a_defect_opinion_are_a_disagreement_in_whatever_order_they_came(reviewers, first, then, tmp_path):  # noqa: F811
    """One person passes and another rejects on the review page, or the other way round; nobody settles it."""
    api, other, base, project = reviewers
    run = upload(api, base, ["a.png", "b.png", "c.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, first, 0).raise_for_status()
    decide(other, run, summary, 1, then, 1, override=True).raise_for_status()
    decide(api, run, summary, 2, "OK", 0).raise_for_status()   # one person changes their own mind: no disagreement
    decide(api, run, summary, 2, "NG", 1, override=True).raise_for_status()
    decide(api, run, summary, 3, "NG", 0).raise_for_status()   # two people say the same
    decide(other, run, summary, 3, "NG", 1, override=True).raise_for_status()
    tables = report(api, project, run)
    assert dict(tables.cover.facts)["의견이 달랐던 사진"] == "1장 · 이 가운데 담당자가 이견을 정리한 사진 0장", changed(tables)
    page, cells = written(tables, tmp_path)
    assert "의견이 달랐던 사진" in cells and "의견이 달랐던 사진" in page


DISPUTED = "의견이 달랐던 사진"


@pytest.mark.parametrize("story, disputed", [
    # One person undid and decided again, or one took theirs back and another decided: nobody disagreed.
    ((("OK", "inspector"), (None, "inspector"), ("OK", "inspector")), False),
    ((("NG", "inspector"), (None, "inspector"), ("OK", "inspector")), False),
    ((("OK", "inspector"), (None, "inspector"), ("NG", "inspector")), False),
    ((("OK", "inspector"), (None, "inspector"), ("OK", "lead")), False),
    # Two people said the opposite of each other, also when the first of them had undone something before.
    ((("OK", "inspector"), ("NG", "lead")), True),
    ((("NG", "inspector"), ("OK", "lead")), True),
    ((("OK", "inspector"), (None, "inspector"), ("NG", "inspector"), ("OK", "lead")), True),
])
@pytest.mark.parametrize("frozen", [False, True])
def test_who_undid_and_decided_again_in_the_released_version_disagreed_with_nobody(reviewers, story, disputed, frozen):  # noqa: F811
    """The rows as the released version wrote them, without actions; ``frozen``: this version has already kept what they
    left (``photo_history.keep_frozen``)."""
    api, _, base, project = reviewers
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    start, rows, before = datetime.now(timezone.utc), [], None
    for place, (decision, who) in enumerate(story):
        rows.append(("decision" if decision else "undo", before, decision, who, (start + timedelta(seconds=place)).isoformat()))
        before = decision
    as_released(project, run, 1, *rows)
    if frozen:
        with inspection.connection(inspection.home(project) / run_id(run)) as db:
            spec = json.loads(db.execute("select spec from run").fetchone()[0])
            history = photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1) or {}, spec)
            assert history.keep_frozen() is any(decision is None for decision, _ in story)
    line = dict(report(api, project, run).cover.facts).get(DISPUTED)
    assert line == ("1장 · 이 가운데 담당자가 이견을 정리한 사진 0장" if disputed else None)


def test_an_answer_of_the_second_check_list_shows_the_verdict_it_disagrees_with(reviewers):  # noqa: F811
    api, other, base, project = reviewers
    second_check(api, base, 100)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    # Only the manager sees the second-check list for a blind pass. An inspector sees an ordinary re-check.
    decide(other, run, summary, 1, "OK", 0).raise_for_status()
    disagree(api, base, vote="NG")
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


def test_what_was_inspected_outside_the_period_is_counted_in_records(item):  # noqa: F811
    """The same picture inspected twice is two records, and one of them waits for a person."""
    from backend.api.v2.operation_time import server_zone

    twice = hashlib.sha256(b"twice").hexdigest()
    item.add("NG", photoHash=twice)
    item.add(None, photoHash=twice)
    item.clock += timedelta(days=2)
    day = (item.clock + timedelta(minutes=10)).astimezone(server_zone()).date().isoformat()
    item.add("OK")
    made = item.create(firstDay=day, lastDay=datetime.now(server_zone()).date().isoformat())
    assert (made["selection"]["outsideRecords"], made["selection"]["outsideUnconfirmed"]) == (2, 1)
    page, _, sheets = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    # The page of the evaluation sheet says the same sentence (SheetFigures.test.tsx).
    for text in (html.unescape(page), str(sheets)):
        assert "고른 기간 밖에 같은 모델과 기준의 검사 기록 2건이 있습니다(사람 확인 전 1건)." in text
        assert "검사 기록 2건 (사람 확인 전 1건)" in text and "검사한 사진 2장" not in text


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


@pytest.mark.usefixtures("opened_release")
def test_the_evaluation_sheet_says_how_many_good_photos_are_of_a_deleted_inspection(item):  # noqa: F811
    run = "c" * 32
    for number in (1, 2):
        item.add("OK", runId=run, decisionId=f"{run}-{number}", source="run", rowId=number)
    # Keep real line records beside the deleted inspection. A fictitious other inspection with no file
    # would itself put the passes on hold. The line also has one picture of the deleted inspection.
    item.add("OK")
    twice = hashlib.sha256(b"twice").hexdigest()
    item.add("OK", runId=run, decisionId=f"{run}-4", photoHash=twice, source="run", rowId=4)
    item.add("OK", photoHash=twice)
    item.add(None, count=2)
    assert item.preview()["photos"]["goodInDeletedRuns"] == 0
    item.deleted_run(run)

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


def test_unmeasured_cover_keeps_photo_changes_without_claiming_evaluation_figures():
    cover = report_cover.Cover(title="", document="", generated="", facts=[], basis_status="", basis=[], charts=[],
                               kpis=[report_cover.Kpi("놓친 불량", "미측정", ""), report_cover.Kpi("평가 사진", "8장", "")])
    since = dict(changed=True, word="있음", change=dict(count=1, added=0, removed=0, edited=1, splitOnly=0),
                 evaluated=1, again=("다시 평가한 결과", "이 모델을 현재 기준으로 다시 평가하지 않았습니다."))
    report_first_page.of_training_time(cover, since)
    facts = dict(cover.facts)
    assert "사진 1장의 이름표나 파일이 바뀌었습니다." in facts["학습 후 변경"]
    assert "평가 사진 가운데 바뀌었거나 삭제된 사진은 1장" in facts["학습 후 변경"]
    assert "평가 수치" not in facts["학습 후 변경"]
    assert facts["다시 평가한 결과"] == since["again"][1]
    assert [k.label for k in cover.kpis] == ["놓친 불량", "평가 사진"]
