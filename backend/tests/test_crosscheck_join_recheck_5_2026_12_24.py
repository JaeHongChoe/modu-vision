"""Compare what is kept, what is read and what is counted, including older histories."""
import json
import sqlite3
import time
from copy import deepcopy

import pytest

from backend.api.v2 import carried, decision_records, field_evidence, history_entries, store
from backend.tests import test_history_entries_2026_12_24 as cases
from backend.tests import test_history_entries_line_2026_12_24 as line_cases
from backend.tests.photo_shown import keep_line_photo
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import ledger, run_id
from backend.tests.test_crosscheck_join_recheck_4_2026_12_24 import PASS, agreed, views, write
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, line, reviewers  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import answer, book, key, stored
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unreadable_evidence_2026_12_23 import inspect


def test_what_a_recount_takes_for_a_confirmed_good(plant, monkeypatch):
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *args: (set(), set(), True))
    run = agreed(plant)
    row = stored(plant.project, key(run))
    rule = row["fieldAssignment"]["key"]
    assert not row["fieldAssignment"]["excluded"]
    with book(plant.project) as db:
        assert field_evidence._recount(db, rule, None)["confirmedGood"] == 1
    row["overrideHistory"][-1]["revision"] = -1
    write(plant.project, run, row)
    percent(plant.manager, plant.base, 0)
    seen = views(plant, run)
    assert seen[3:5] == ("재검", "REVIEW")
    with book(plant.project) as db:
        kept = field_evidence.read(db, rule)["confirmedGood"]
        again = field_evidence._recount(db, rule, None)["confirmedGood"]
    check(kept == again == 0, (kept, again))


def test_assignment_recount_on_a_change_of_settings(plant):
    run = agreed(plant)
    row = stored(plant.project, key(run))
    assert type(row["fieldAssignment"]["approximate"]) is bool
    row["fieldAssignment"]["approximate"] = []
    write(plant.project, run, row)
    try:
        result = plant.manager.put(plant.base + "/review/settings", json=dict(secondCheckPercent=0)).status_code
    except TypeError as exc:
        result = str(exc)
    check(result == 200, result)


def test_a_later_record_missing_from_the_ledger(reviewers):
    api, other, base, project = reviewers
    first, _ = inspect(api, base, ("part.png", 90))
    answer(other, first, "NG").raise_for_status()
    second, _ = inspect(api, base, ("other.png", 150))
    answer(api, second, "OK").raise_for_status()
    state = store.metadata(project)[0]
    with book(project) as db:
        pixels, = db.execute("select pixels from mes.photo_decisions where run=?", (run_id(second),)).fetchone()

        def word():
            return carried.standing(db, pixels, "part.png", trial=False, sorting=False, state=state)["kind"]

        assert word() != "reject"
        assert db.execute("delete from mes.decisions where id=?", (key(second),)).rowcount == 1
        seen = word()
    check(seen == "reject", seen)


def test_a_full_record_with_a_summary_flag(plant):
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))
    row = stored(plant.project, key(run))
    row["overrideHistory"][0]["revision"] = 2
    assert not history_entries.legible(row)
    assert history_entries.legible(dict(row, **{history_entries.LAST_ONLY: True}))
    row["lastEntryOnly"] = True
    assert not history_entries.legible(row)
    write(plant.project, run, row)
    seen = views(plant, run)
    check(seen[0] == seen[1] and seen[3:5] == ("재검", "REVIEW"), seen)


@pytest.mark.parametrize("reader", ["ledger", "queue"])
def test_both_summary_readers_keep_the_position_of_the_last_decision(plant, monkeypatch, reader):
    """The last entry has revision 2, even when the query reads only that one entry."""
    from types import SimpleNamespace
    from backend.api.v2 import review_queue

    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "NG"), ("first", "OK"))
    row = stored(plant.project, key(run))
    latest = row["overrideHistory"][-1]
    assert latest["revision"] == 2
    state = dict(store.metadata(plant.project)[0], secondCheckPercent=100)
    legible = history_entries.legible
    readings = []

    def observe(record):
        result = legible(record)
        if record.get("overrideHistory") == [latest]:
            readings.append(result)
        return result

    monkeypatch.setattr(history_entries, "legible", observe)
    if reader == "ledger":
        decision_records.unconfirmed_pass(row["source"], run_id(run), key(run), None, None, latest, "OK", state)
    else:
        request = SimpleNamespace(state=SimpleNamespace())
        list(review_queue.entries(plant.project, state, request, only_inspection=True))
    assert readings and all(readings)


def test_assignment_keys_the_product_writes(plant):
    run = agreed(plant)
    assignment = stored(plant.project, key(run))["fieldAssignment"]
    missing = sorted(set(assignment).difference(cases.FIRST, cases.SINCE))
    check(not missing, missing)


@pytest.mark.usefixtures("opened_release")
def test_line_keys_the_product_writes(reviewers, line):
    api, _, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    api.put(url, json=dict(revision=0, verdict="OK", visibleMs=700, partChecked=True, note="checked")).raise_for_status()
    event, = stored(project, line_cases.LINE)["overrideHistory"]
    assert event["visibleMs"] == 700
    missing = sorted(set(event).difference(line_cases.ENTRY))
    check(not missing, missing)


@pytest.mark.usefixtures("opened_release")
def test_line_kinds_the_generated_cases_reach(reviewers, line):
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    # (Set-up changed by the author of the repair: a settlement and a start are no ``line_action``, so the stories say their
    # entries themselves, and the generated test compares each history with them.)
    generated = {kind for _, _, kinds in line_cases.STORIES.values() for _, kind in kinds}
    line_cases.act_on(other, url, 0, "NG")
    line_cases.act_on(api, url, 1, "OK")
    api.put(url.rsplit("/", 1)[0] + "/settlement", json=dict(revision=2, verdict="OK", reason="checked")).raise_for_status()
    events = stored(project, line_cases.LINE)["overrideHistory"]
    kinds = {entry["act"]["kind"] for entry in events}
    assert kinds >= {"settle", "disagree"}
    check(kinds <= generated, sorted(kinds - generated))


@pytest.mark.usefixtures("opened_release")
def test_agreement_without_a_time_on_a_line(reviewers, line):
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 100)
    keep_line_photo(project, line_cases.LINE, png(dot=0))
    for index, (who, verdict) in enumerate(((api, "OK"), (api, None), (api, "OK"), (other, "OK"))):
        line_cases.act_on(who, url, index, verdict)
    original = stored(project, line_cases.LINE)
    assert ledger(api, base)[line_cases.LINE]["verdict"] == "합격"
    results = []
    for index in (-2, -1):
        for field in ("actor", "at"):
            row = deepcopy(original)
            row["overrideHistory"][index][field] = None
            with book(project) as db:
                db.execute("update mes.decisions set body=? where id=?", (json.dumps(row), line_cases.LINE))
                current = carried.derive_line(db, deepcopy(row))[0]["verdict"]
            results.append((ledger(api, base)[line_cases.LINE]["verdict"], current))
    check(results == [("재검", "재검")] * 4, results)


def test_a_settlement_while_the_objection_is_still_current(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "NG"), ("manager", "settle"))
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "재검"
    _restart(plant.project, upgrade=True, service=True)
    before = ledger(plant.manager, plant.base)[key(run)]["verdict"]
    says(plant.first, run, "OK").raise_for_status()
    after = ledger(plant.manager, plant.base)[key(run)]["verdict"]
    check((before, after) == ("재검", "합격"), (before, after))


def test_photo_as_written_by_the_published_version(plant):
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))
    row = stored(plant.project, key(run))
    with sqlite3.connect(plant.directory / "inspections" / run_id(run) / "run.sqlite") as db:
        db.row_factory = sqlite3.Row
        row["overrideHistory"] = [dict(r) for r in db.execute("select * from decisions where pid=1 order by revision")]
    assert len(row["overrideHistory"]) == 1 and "act" not in row["overrideHistory"][0]
    write(plant.project, run, row)
    result = views(plant, run)
    check(result == PASS, result)


def test_query_on_one_hundred_thousand_rows():
    event = dict(pid=1, actor="1", at="2026-12-01T00:00:00+00:00", previous=None, decision="OK", event="decision")
    sample = dict(config=dict(modelId="1"), key='["1"]', stream="held", bundle="b", group=None, excluded=False, wouldPass=True)
    with sqlite3.connect(":memory:") as db:
        history_entries.register(db)
        db.execute("create table decisions(body text)")
        for length in (0, 1, 3):
            history = [dict(event, revision=i + 1) for i in range(length)]
            row = dict(rowId=1, verdict="합격", humanVerdict="OK" if length else None,
                       overrideHistory=history, fieldAssignment=sample)
            db.execute("delete from decisions")
            db.executemany("insert into decisions values (?)", [(json.dumps(row, ensure_ascii=False),)] * 100_000)
            started = time.perf_counter()
            odd, = db.execute(f"select count(*) from decisions where {decision_records.ILLEGIBLE}").fetchone()
            print("query", length, round(time.perf_counter() - started, 3))
            assert odd == 0


@pytest.mark.usefixtures("opened_release")
def test_line_reject_written_by_recovery(reviewers, line):
    from backend.tests.test_record_recovery_2026_12_23 import damage

    api, other, base, project = reviewers
    url, send = line
    other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    damage(project, line_cases.LINE)
    _restart(project, service=True)
    record = stored(project, line_cases.LINE)
    entry, = record["overrideHistory"]
    assert entry["actor"] is None and entry["decision"] == "NG"
    visible = ledger(api, base)[line_cases.LINE]["verdict"]
    resent = send().raise_for_status().json()["verdict"]
    response = api.put(url, json=dict(revision=1, verdict="OK", partChecked=True, note="checked"))
    after = ledger(api, base)[line_cases.LINE]["verdict"]
    seen = (history_entries.of_line(entry, 1), record["verdict"], visible, resent, response.status_code, after)
    check(visible == "불합격" and "합격" not in (resent, after), seen)


def test_settlement_before_the_ledger_kept_acts(plant):
    runs, _ = cases.settled(plant)
    run, = runs
    percent(plant.manager, plant.base, 100)
    row = stored(plant.project, key(run))
    assert views(plant, run) == PASS
    last = row["overrideHistory"][-1]
    assert last["event"] == "settlement" and last["act"]["kind"] == "settle"
    for entry in row["overrideHistory"]:
        entry.pop("act")
    write(plant.project, run, row)
    seen = views(plant, run)
    assert seen[3:5] == ("재검", "REVIEW")  # the second opinion cannot be proved
    percent(plant.manager, plant.base, 0)
    assert views(plant, run) == PASS


def test_the_saved_examples_of_pre_action_histories():
    from backend.tests.test_verdict_enumeration import LEGACY_LINES, REAL_LEGACY_PHOTOS, _line_item, _old_at

    for kind, (history, _) in REAL_LEGACY_PHOTOS.items():
        entries = [dict(pid=1, revision=rev, event=event, previous=before, decision=after, actor=author, at=_old_at(rev))
                   for rev, event, before, after, author in history]
        assert history_entries.whole(dict(rowId=1, overrideHistory=entries), words=True), kind
    for kind in LEGACY_LINES:
        rows = _line_item(kind)["overrideHistory"]
        readable = all(history_entries.of_line(row, i) for i, row in enumerate(rows, 1))
        assert readable == (kind != "legacy_unreadable"), kind


def test_older_line_undo_as_a_disagreement():
    entry = dict(actor="1", at="2026-12-19T00:00:00+00:00", revision=2, event="undo",
                 decision=None, previous="NG", act=dict(kind="disagree", via="undo", target=1, verdict="NG"))
    assert history_entries.of_line(entry, 2)


@pytest.mark.usefixtures("opened_release")
def test_same_name_after_an_earlier_good_is_held(reviewers, monkeypatch):
    from backend.tests.test_crosscheck_verdict import allow_exception, model_pass, stand_in
    from backend.tests.test_unreadable_evidence_2026_12_23 import words

    api, other, base, project = reviewers
    first, _ = inspect(api, base, ("part.png", 90))
    answer(other, first, "NG").raise_for_status()
    second, _ = inspect(api, base, ("other.png", 150))
    answer(api, second, "OK").raise_for_status()
    stand_in(monkeypatch, model_pass)
    allow_exception(api, base).raise_for_status()
    with book(project) as db:
        assert db.execute("delete from mes.decisions where id=?", (key(second),)).rowcount == 1
    current, _ = inspect(api, base, ("part.png", 150), ("unrelated.png", 216))
    seen = words(api, base, current)
    check(seen == ["재검", "합격"], seen)


def test_photo_undo_as_a_disagreement_before_the_name_changed(plant):
    """5b70b5e1f kept 'undo' in decisions and 'disagree' in decision_actions for the other person's undo."""
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "NG"))
    cases.undone(plant.second, run)
    record = stored(plant.project, key(run))
    last = record["overrideHistory"][-1]
    assert (last["event"], last["act"]["kind"], last["act"]["via"]) == ("disagreement", "disagree", "undo")
    with sqlite3.connect(plant.directory / "inspections" / run_id(run) / "run.sqlite") as db:
        assert db.execute("update decisions set event='undo' where pid=1 and revision=2").rowcount == 1
        db.row_factory = sqlite3.Row
        record["overrideHistory"] = [dict(r) for r in db.execute("select * from decisions where pid=1 order by revision")]
    write(plant.project, run, record)
    _restart(plant.project, upgrade=True, service=True)
    says(plant.first, run, "OK", override=True).raise_for_status()
    record = stored(plant.project, key(run))
    assert record["humanVerdict"] == "OK" and record["overrideHistory"][-1]["decision"] == "OK"
    seen = views(plant, run)
    check(seen == PASS, seen)
