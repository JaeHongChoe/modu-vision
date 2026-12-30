"""What stands on a photo with an action in its history that nobody can read (``photo_history.action``): the same picture
elsewhere, an agreement, the count and the filter, what can be read at all, what the page and the assistant offer."""

# ruff: noqa: F811  (fixtures)
from __future__ import annotations

import contextlib
import copy
import csv
import io
import json
import sqlite3
import threading

import pytest

from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import (
    calibration, carried, decision_records, doubted_values, field_evidence, history_entries, inspection, inspection_evidence, pass_releases, photo_history, read_form, store, verdicts,
)
from backend.api.v2.decision_reasons import reason_message
from backend.api.v2.errors import ApiV2Error
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.photo_shown import look
from backend.tests.test_carried_decisions import ledger, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import REJECT, REVIEW
from backend.tests.test_crosscheck_verdict import decide, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_earlier_forms_2026_12_24 import differed, entries
from backend.tests.test_earlier_records_2026_12_24 import FILES, corpus, inspected, is_line
from backend.tests.test_history_entries_2026_12_24 import key as plant_key, settles
from backend.tests.test_record_recovery_2026_12_23 import stored
from backend.tests.test_rejected_picture_elsewhere_2026_12_25 import after_a_start
from backend.tests.test_secondcheck_undo_2026_12_24 import UNMATCHED, Unread, at_once, kept_actions, listed, set_action, undo_photo, written_again
from backend.tests.test_settled_agreement_2026_12_23 import plant, says  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

FIRST = "firsthand"   # who inspects besides the two of ``reviewers``


# ------------------------------------------------------------------ the same picture in another inspection

def said_against(case, word, damaged=True):
    """Another person's word against the pass, which leaves no reject in the row, and its action cannot be read any more."""
    if word == "reject":
        percent(case.api, case.base, 100)
        shown = listed(case.other, case.run)[1]["decisionRevision"]   # 0: this person is not told of the pass
        decide(case.other, case.run, case.summary, 1, "NG", shown, override=True).raise_for_status()
        percent(case.api, case.base, 0)
    else:
        case.other.delete(case.run + "/photos/1/decision", params=dict(
            revision=1, policyRevision=case.summary["policyRevision"])).raise_for_status()
    assert json.loads(kept_actions(case.project, case.run, 1)[2])["kind"] == verdicts.DISAGREE
    assert listed(case.api, case.run)[1]["decision"] is None
    if damaged:
        set_action(case.project, case.run, 1, 2, "{")


def shown_word(row):
    """What a listed photo says, before the background wrote it as a re-check (``carried.unreadable_action``) and after."""
    return row["decision"] or row["verdict"]


def another(case, name):
    """The same picture in another inspection."""
    here = copy.copy(case)
    here.run = upload(case.api, case.base, [name])
    here.summary = terminal(case.api, here.run)
    return here


def passed_there(case):
    here = another(case, "copy.png")
    revision = listed(case.api, here.run)[1]["decisionRevision"]
    decide(case.api, here.run, here.summary, 1, "OK", revision, visibleMs=600).raise_for_status()
    return here


def held_by_the_word(here):
    """재검 in the list, the record, the notice to the line and the live copy, for what was said about the same picture."""
    assert carried.idle(30)
    row, record = listed(here.api, here.run)[1], ledger(here.api, here.base)[here.id]
    assert "OK" not in (row["verdict"], row["decision"]) and verdicts.CONFLICT in (row["reasonCode"], row["returnedFor"]), row
    assert record["verdict"] == REVIEW and verdicts.CONFLICT in json.dumps(record), record
    assert exits.notice(here) == REVIEW and exits.live_folder(here) == REVIEW


@pytest.mark.parametrize("passed", ["a person before the start", "a person after the start", "the model after a person"])
@pytest.mark.parametrize("word", ["reject", "undo"])
def test_a_word_against_a_pass_keeps_its_weight_when_its_action_cannot_be_read(reviewers, monkeypatch, word, passed):
    case = exits.Case(reviewers, monkeypatch).by_person()
    said_against(case, word)
    if passed == "a person before the start":
        here = passed_there(case)
        exits.compared_again(case)
    else:
        exits.compared_again(case)
        here = passed_there(case)
        if passed == "the model after a person":
            exits.stand._STORED_EVALUATION_PASSES["on"] = True
            stand_in(monkeypatch, model_pass)
            here = another(case, "third.png")
            assert exits.summary_count(here) == exits.pass_filter(here) == REVIEW
    held_by_the_word(here)


@pytest.mark.parametrize("damaged", [False, True])
@pytest.mark.parametrize("count", [exits.summary_count, exits.pass_filter])
def test_the_count_there_follows_the_word(reviewers, monkeypatch, count, damaged):
    """A pass that a person gives after the word is a re-check in the count of that inspection too, with a damaged action and
    without one (``held_now``)."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    said_against(case, "undo", damaged=damaged)
    exits.compared_again(case)
    assert count(passed_there(case)) == REVIEW


def test_a_reject_of_the_unreadable_photo_is_what_ends_it_there_and_weighs_on(reviewers, monkeypatch):
    case = exits.Case(reviewers, monkeypatch).by_person()
    said_against(case, "undo")
    exits.compared_again(case)
    row = listed(case.api, case.run)[1]
    decide(case.api, case.run, case.summary, 1, "NG", row["decisionRevision"]).raise_for_status()
    exits.compared_again(case)
    assert listed(case.api, case.run)[1]["decision"] == "NG"
    held_by_the_word(passed_there(case))


@pytest.mark.parametrize("damaged", ["the pass", "the word against it"])
def test_the_weight_is_read_from_the_record_when_the_inspection_is_gone(reviewers, monkeypatch, damaged):
    """No file and no row of the index: what the ledger holds is read (``record_recovery.word_in``)."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    if damaged == "the pass":
        set_action(case.project, case.run, 1, 1, "{")
    else:
        said_against(case, "reject")
    exits.compared_again(case)
    record = written_again(case)
    assert record["verdict"] == REVIEW and UNMATCHED in record["reasons"], record["reasons"]
    (case.root / "run.sqlite").rename(case.root / "gone")
    with decision_records.connection(store.v2_dir(case.project)) as db:
        for table in ("photo_decisions", "photo_disputes"):
            db.execute(f"delete from mes.{table} where run=?", (run_id(case.run),))
    exits.compared_again(case)
    held_by_the_word(passed_there(case))


@pytest.mark.parametrize("passed", ["before the start", "after the start"])
def test_a_pass_on_the_copy_of_a_decision_nobody_can_read_is_held(reviewers, monkeypatch, passed):
    """An earlier version took the pass over to the same picture; the action of the original is damaged, and a person passes
    the copy. The first answer ends what was taken over, the second is a pass of their own."""
    case = exits.Case(reviewers, monkeypatch).repeated()
    original = listed(case.api, case.run)[1]["decisionSourceRun"]
    set_action(case.project, "/" + original, 1, 1, "{")
    if passed == "after the start":
        exits.compared_again(case)
    for _ in range(2):
        row = listed(case.api, case.run)[1]
        assert "OK" not in (row["verdict"], row["decision"]), row
        decide(case.api, case.run, case.summary, 1, "OK", row["decisionRevision"], override=True, visibleMs=600).raise_for_status()
    if passed == "before the start":
        exits.compared_again(case)
    assert json.loads(kept_actions(case.project, case.run, 1)[max(kept_actions(case.project, case.run, 1))])["kind"] == "decide"
    held_by_the_word(case)


# ------------------------------------------------------------------ the second person

def second_check(case, blind=False):
    """The check is on; answers of the second person from the photo they took."""
    case.api.put(case.base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=blind)).raise_for_status()
    look(case.other, case.run, 1)
    return lambda action, revision=1, **more: case.other.post(case.base + "/review/actions", json=dict(
        item=f"second/inspection/{case.id}/{revision}", action=action, **more))


def refused_and_unchanged(case, *answers):
    """Every answer is refused with the one reason; the history, the agreements, the record and the notice stay."""
    stored = lambda: (kept_actions(case.project, case.run, 1), store.metadata(case.project)[0].get("reviewResults"),  # noqa: E731
                      ledger(case.api, case.base)[case.id]["verdict"], exits.notice(case))
    assert carried.idle(30)
    with case.monkeypatch.context() as patch:
        at_once(patch)
        before = stored()
        assert before[2:] == (REVIEW, REVIEW)
        for ask in answers:
            answer = ask()
            assert (answer.status_code, answer.json()["code"]) == (409, UNMATCHED), answer.text
            assert stored() == before


def rejected_by_the_second(case):
    row = listed(case.other, case.run)[1]
    decide(case.other, case.run, case.summary, 1, "NG", row["decisionRevision"], visibleMs=600).raise_for_status()
    assert listed(case.api, case.run)[1]["decision"] == "NG"
    assert ledger(case.api, case.base)[case.id]["verdict"] == exits.notice(case) == REJECT


@pytest.mark.parametrize("taken", ["before", "after"])
def test_a_second_person_who_is_shown_the_first_opinion_stores_only_a_reject(reviewers, monkeypatch, taken):
    """Whether they took the photo before its action was damaged or after it."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    at_once(monkeypatch)
    act = second_check(case)
    if taken == "before":
        act("claim").raise_for_status()
    set_action(case.project, case.run, 1, 1, "{")
    if taken == "after":
        act("claim").raise_for_status()
    refused_and_unchanged(case, lambda: act("agree", visibleMs=600), lambda: act("decide", verdict="OK", visibleMs=600),
                          lambda: act("disagree", note="긁힘이 보입니다.", visibleMs=600))
    exits.compared_again(case)   # the photo waits for a decision now, and no longer for a second person
    kept = kept_actions(case.project, case.run, 1)
    late = act("agree", visibleMs=600)
    assert (late.status_code, late.json()["code"]) == (404, "not_found") and kept_actions(case.project, case.run, 1) == kept, late.text
    rejected_by_the_second(case)


def test_a_second_person_who_is_not_shown_it_stores_only_a_reject(reviewers, monkeypatch):
    """They decide the photo like any other one: their pass would be the agreement."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    second_check(case, blind=True)
    set_action(case.project, case.run, 1, 1, "{")
    revision = listed(case.other, case.run)[1]["decisionRevision"]
    refused_and_unchanged(case, lambda: decide(case.other, case.run, case.summary, 1, "OK", revision, visibleMs=600))
    rejected_by_the_second(case)


def test_the_second_person_can_agree_with_a_reject_of_such_a_photo(reviewers, monkeypatch):
    """It stores no pass."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    set_action(case.project, case.run, 1, 1, "{")
    decide(case.api, case.run, case.summary, 1, "NG", 1).raise_for_status()
    act = second_check(case)
    act("claim", 2).raise_for_status()
    act("agree", 2, visibleMs=600).raise_for_status()
    assert listed(case.api, case.run)[1]["decision"] == "NG" and ledger(case.api, case.base)[case.id]["verdict"] == REJECT


# ------------------------------------------------------------------ the count and the filter before a start

def only_the_base_damaged(reviewers, monkeypatch, check):
    """A pass of the model; the entry of the photo before anybody acted on it is there and cannot be read."""
    case = exits.Case(reviewers, monkeypatch).automatic()
    percent(case.api, case.base, check)
    with inspection.connection(case.root) as db:
        db.execute(photo_history.ACTIONS)
        db.execute("insert or replace into decision_actions values(1,0,'{')")
        db.commit()
    assert listed(case.api, case.run)[1]["verdict"] == "REVIEW"
    return case


@pytest.mark.parametrize("check", [0, 100])
def test_the_count_follows_the_list_when_only_the_first_entry_cannot_be_read(reviewers, monkeypatch, check):
    case = only_the_base_damaged(reviewers, monkeypatch, check)
    for reader in (case.api, case.other):
        counts = reader.get(case.run).raise_for_status().json()["counts"]
        assert (counts.get("OK", 0), counts.get("REVIEW", 0)) == (0, 1), counts


@pytest.mark.parametrize("check", [0, 100])
def test_the_filter_follows_the_list_when_only_the_first_entry_cannot_be_read(reviewers, monkeypatch, check):
    case = only_the_base_damaged(reviewers, monkeypatch, check)
    for reader in (case.api, case.other):
        found = {verdict: [row["id"] for row in reader.get(case.run + "/photos", params=dict(verdict=verdict, current=True))
                           .raise_for_status().json()["items"]] for verdict in ("OK", "NG", "REVIEW")}
        assert found == dict(OK=[], NG=[], REVIEW=[1])


# ------------------------------------------------------------------ what can be read

DEEP = "[" * 100_000
BODIES = {
    "NaN": '{"kind": "decide", "verdict": "OK", "seq": NaN}',
    "infinity": '{"kind": "decide", "verdict": "OK", "seq": -Infinity}',
    "kind twice": '{"kind": "decide", "verdict": "OK", "kind": "disagree"}',
    "a name twice inside": '{"kind": "decide", "verdict": "OK", "more": {"a": 1, "a": 2}}',
    "unknown kind": '{"kind": "estimate", "verdict": "OK"}',
    "the kind of row 0": '{"kind": "base", "known": true, "verdict": "REVIEW"}',
    "kind no word": '{"kind": ["decide"], "verdict": "OK"}',
    "a list": '[{"kind": "decide", "verdict": "OK"}]',
    "deep": DEEP,
    "empty": "",
    "bytes": b'{"kind": "decide", "verdict": "OK"}',
}


@pytest.mark.parametrize("name", BODIES)
def test_the_list_and_the_ledger_agree_on_what_cannot_be_read(reviewers, monkeypatch, name):
    """At once in the inspection, and in the record after a start: a re-check, whatever is wrong with the action."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    set_action(case.project, case.run, 1, 1, BODIES[name])
    with inspection.connection(case.root) as db:
        assert photo_history.unreadable(db) == photo_history.unreadable(db, [1]) == {1}
        assert [said for _, revision, said in photo_history.read_actions(db) if revision] == [None]
    assert shown_word(listed(case.api, case.run)[1]) == "REVIEW" and exits.summary_count(case) == REVIEW
    exits.compared_again(case)
    row = listed(case.api, case.run)[1]
    assert (row["verdict"], row["decision"], row["returnedFor"]) == ("REVIEW", None, UNMATCHED), row
    assert ledger(case.api, case.base)[case.id]["verdict"] == REVIEW


def test_text_that_is_no_text_cannot_be_read(reviewers, monkeypatch):
    case = exits.Case(reviewers, monkeypatch).by_person()
    with inspection.connection(case.root) as db:
        db.execute("""update decision_actions set body=cast(x'7b226b696e64223a22646563696465222c2261223a22ff227d' as text)
                      where pid=1 and revision=1""")
        db.commit()
    assert listed(case.api, case.run)[1]["decision"] == "REVIEW"


PASSED = ("decision", None, "OK")   # the row of a first decision
LEFT = dict(verdict="REVIEW")      # what an earlier version left


def acted(said, row=PASSED, revision=1, **beside):
    """Is this action read beside that row?"""
    found = photo_history.action(json.dumps(said).encode(), revision, row, **beside)
    assert found in (None, said)
    return found is not None


def test_one_definition_says_what_can_be_read():
    kinds = {kind for kinds in history_entries.KINDS.values() for kind in kinds}
    assert photo_history.KINDS == kinds and photo_history.BASE not in kinds
    beside = dict(decide=(dict(verdict="OK"), PASSED), disagree=(dict(verdict="OK", via="second"), ("decision", "OK", None)),
                  settle=(dict(verdict="OK"), ("settlement", None, "OK")), undo=({}, ("undo", "OK", None)),
                  legacy=(dict(state=LEFT), ("undo", None, None)), **{"return": ({}, ("undo", "OK", None))})
    assert beside.keys() == kinds - {"carried"}
    for kind, (says, row) in beside.items():
        body = dict(kind=kind, note="그대로", **says)
        assert acted(body, row) and not acted(body, row, 0) and not acted(body, None)   # None: the history has no such row
    base = dict(kind="base", known=True)
    assert acted(base, None, 0) and not acted(base)
    assert [name for name, body in BODIES.items() if name != "bytes" and photo_history.action(body.encode(), 1, PASSED) is not None] == []
    assert photo_history.action(None, 1, PASSED) is None


def test_what_an_action_says_can_stand_beside_its_row():
    """The row of a repeat stands beside a row 0 that names what is repeated, or before the action it was written for, and it
    is the first one."""
    repeat, source = dict(kind="carried"), dict(kind="base", source=dict(sourceRun="a" * 32, sourcePhotoId=1))
    for base, revision, followed, read in ((source, 1, False, True), (source, 2, False, False), (source, 2, True, False),
                                           (dict(kind="base", source=None), 1, False, False), (None, 1, False, False),
                                           (None, 1, True, True), (None, 2, True, False)):
        assert acted(repeat, PASSED, revision, base=base, followed=followed) == read
        assert not acted(dict(repeat, verdict="OK"), PASSED, revision, base=base, followed=followed)   # it says no verdict of its own


SECOND, UNDONE, GOOD = ("disagree", "second"), ("disagree", "undo"), ("disagree", "decide")
EVERY_TEXT = [dict(kind=kind, verdict=verdict) for kind in ("decide", "settle") for verdict in ("OK", "NG", None)] + [
    dict(kind=kind) for kind in ("undo", "return", "carried", "legacy")] + [dict(kind="legacy", state={})] + [
    dict(kind=kind, via=via, verdict=verdict, opinion=opinion) for kind, via in (SECOND, UNDONE, GOOD, ("disagree", None))
    for verdict in ("OK", "NG") for opinion in ("OK", "NG", None)]


def word_of(said):
    return (said["kind"], said.get("via")) if said["kind"] == "disagree" else said["kind"]


@pytest.mark.parametrize("event, before, after, kinds", [
    ("decision", None, None, {"decide"}), ("decision", None, "OK", {"decide"}), ("decision", None, "NG", {"decide"}),
    ("decision", "OK", None, {"decide", SECOND}), ("decision", "NG", None, {"decide", SECOND}),
    ("decision", "OK", "NG", {"decide"}), ("decision", "OK", "OK", {"decide"}),
    ("disagreement", None, None, {GOOD, UNDONE}), ("disagreement", None, "OK", {GOOD}), ("disagreement", "OK", None, {GOOD, UNDONE}),
    ("disagreement", "OK", "OK", set()),
    ("settlement", None, None, {"settle"}), ("settlement", None, "OK", {"settle"}), ("settlement", "NG", None, {"settle"}),
    ("settlement", "NG", "NG", {"settle"}),
    ("undo", None, None, {"undo", "return", UNDONE}), ("undo", "OK", None, {"undo", "return", UNDONE}),
    ("undo", None, "NG", {"undo"}), ("undo", "NG", "NG", {"undo"}),
    ("another event", None, "OK", set()), (None, None, "OK", set())])
def test_an_action_has_a_form_that_its_own_row_can_have(event, before, after, kinds):
    """And it says what the row says: the word that stands, or the one that stood."""
    read = [said for said in EVERY_TEXT if acted(said, (event, before, after), 2)]
    assert {word_of(said) for said in read} == kinds
    for said in read:
        verdict, word = said.get("verdict"), word_of(said)
        if word in ("decide", "settle"):
            assert verdict == after if after else verdict
        if word == "decide" and not after:
            assert verdict != before
        if word in (SECOND, UNDONE) and before:
            assert verdict == before
        if word == GOOD:
            assert said["opinion"] == after if after else said["opinion"]
        if word == SECOND:
            assert said["opinion"] != verdict   # what they think is another word than the one they dispute, if they said it
        if word == UNDONE:
            assert said["opinion"] is None
    # What an earlier version left: beside any row of a photo it acted on first, which has no row 0; with one, a start took it
    # from the ledger, and never as a decision.
    left = dict(kind="legacy", state=dict(LEFT, decision=after))
    assert acted(left, (event, before, after), 2)
    for model in ("REVIEW", "OK"):
        assert acted(left, (event, before, after), 2, base=dict(kind="base", verdict=model)) == (event != "decision" and model == "REVIEW")
    assert not acted(dict(kind="legacy", state=dict(LEFT, decision="scratch")), (event, before, after), 2, base=dict(kind="base", verdict="REVIEW"))


def test_a_confirmed_repeat_that_a_region_holds_is_read():
    """It repeats the word that stood, which no other decision does that left none, and says what it confirms."""
    row, said = ("decision", "OK", None), dict(kind="decide", verdict="OK")
    assert acted(dict(said, confirms=dict(sourceRun="a" * 32, sourcePhotoId=1)), row, 2) and not acted(said, row, 2)


@pytest.mark.parametrize("target, read", [(1, True), (2, False), (3, False), (0, False), (-1, False), ("region@7", True), (None, True)])
def test_an_action_is_about_an_earlier_one(target, read):
    assert acted(dict(kind="undo", target=target), ("undo", "OK", None), 2) == read
    assert acted(dict(kind="disagree", via="undo", verdict="OK", target=target), ("disagreement", "OK", None), 2) == read


@pytest.mark.parametrize("modes, read", [(["sorting"], True), (["inspection"], False), (["inspection", "sorting"], True), ([], True), (None, True)], ids=str)
def test_only_an_inspection_that_sorts_names_a_class(modes, read):
    """The second one had a model that sorts before it was replaced; the last two do not say what they are."""
    with sqlite3.connect(":memory:") as db:
        db.execute(photo_history.HISTORY)
        db.execute(photo_history.ACTIONS)
        if modes is not None:
            db.execute("create table run(spec text)")
            db.execute("create table watch_models(previous_spec text)")
            for table, mode in zip(("run", "watch_models"), modes):
                db.execute(f"insert into {table} values(?)", (json.dumps(dict(mode=mode)),))
        db.execute("insert into decisions values(1,1,'decision',null,'OK','a',?)", (at(1),))
        said = dict(kind="decide", verdict="OK", sorting=True)
        db.execute("insert into decision_actions values(1,1,?)", (json.dumps(said),))
        assert [found for _, _, found in photo_history.read_actions(db)] == [said if read else None]
        db.execute("update decision_actions set body=json_set(body,'$.sorting',json('false'))")
        assert [found["sorting"] for _, _, found in photo_history.read_actions(db)] == [False]


def at(minute):
    return f"2026-12-17T09:{minute:02}:00+00:00"


# A second person's other opinion that an earlier version kept beside the inspection alone: A 합격, B's answer, and A's own
# reject before a start enters the answer. The entry names the decision that was answered, not the one that stands by then.
ANSWERED_FIRST = [("decision", None, "OK", "a", at(1)), ("decision", "OK", "NG", "a", at(9)), ("decision", "NG", None, "b", at(5))]


@pytest.mark.parametrize("change, target, verdict, read", [
    ({}, 1, "OK", True),
    ({}, 1, "scratch", False),       # not the word of that decision
    ({}, 2, "OK", False), ({}, 2, "NG", True),       # the one that stood: a disagreement like any other
    ({}, 3, "OK", False), ({}, 0, "OK", False), ({}, None, "OK", False), ({}, "region@1", "OK", False),
    ({2: at(9)}, 1, "OK", False), ({2: at(11)}, 1, "OK", False),   # given after the reject, so it was about the reject
    ({2: at(0)}, 1, "OK", False),    # before the decision it answers
    ({1: at(3), 3: ("decision", "NG", "OK", "a", at(9))}, 1, "OK", False),   # after the next decision, though before the last one
    ({1: None}, 1, "OK", False), ({2: "x"}, 1, "OK", False), ({1: "2026-12-17T09:09:00"}, 1, "OK", False),
], ids=str)
def test_the_answer_that_a_start_enters_names_the_decision_it_was_about(change, target, verdict, read):
    with sqlite3.connect(":memory:") as db:
        db.execute(photo_history.HISTORY)
        db.execute(photo_history.ACTIONS)
        rows = [(*row[:4], change.get(index, row[4])) for index, row in enumerate(ANSWERED_FIRST)]
        if 3 in change:   # one more decision before the answer was entered
            rows.insert(2, change[3])
        db.executemany("insert into decisions values(1,?,?,?,?,?,?)", [(number, *row) for number, row in enumerate(rows, 1)])
        said = dict(kind="disagree", via="second", verdict=verdict, target=target, seq=1)
        db.execute("insert into decision_actions values(1,?,?)", (len(rows), json.dumps(said)))
        assert [found for _, _, found in photo_history.read_actions(db)] == [said if read else None]


@pytest.mark.parametrize("name", FILES)
def test_whatever_a_start_enters_for_the_earlier_records_can_be_read(name):
    """And everything that stands beside it. 19 of them name another word than the one that stands by then."""
    unread = []
    for record in corpus(name):
        if is_line(record) or not record.get("agreements"):
            continue
        after, entered, _, _ = after_a_start(record)
        if entered:
            with contextlib.closing(inspected(after)) as db:
                unread += [(record["told"], revision) for _, revision, said in photo_history.read_actions(db) if said is None]
    assert not unread


@pytest.mark.parametrize("check", [0, 100])
def test_an_answer_entered_after_the_first_person_changed_their_mind(plant, check):
    """At a start of this version: the photo is a re-check that people can still end, and the next start enters nothing."""
    run, said = differed(plant, "OK")
    says(plant.first, run, "NG", override=True).raise_for_status()
    percent(plant.manager, plant.base, check)
    _restart(plant.project, upgrade=True, service=True)
    kinds = entries(plant, run)
    assert kinds == [("decision", "decide", said["firstReviewer"])] * 2 + [("decision", "disagree", said["who"])]
    entry = stored(plant.project, plant_key(run))["overrideHistory"][-1]
    assert (entry["previous"], entry["act"]["verdict"], entry["act"]["target"]) == ("NG", "OK", 1)
    row = listed(plant.manager, run)[1]
    assert (row["verdict"], row.get("rejectOnly", False), row["settlement"]["toSettle"]) == ("REVIEW", False, True)
    _restart(plant.project, upgrade=True)
    assert entries(plant, run) == kinds
    settles(plant, run)   # stored; two people rejected, so it is no pass yet
    assert listed(plant.manager, run)[1]["verdict"] == "REVIEW"


@pytest.mark.parametrize("seq", ["x", 1.5, True, None, -1, 2 ** 63, [1], {}])
def test_an_order_number_that_is_none_cannot_be_read(seq):
    said = dict(kind="decide", verdict="OK")
    assert not acted(dict(said, seq=seq))
    for number in (0, 7, 2 ** 63 - 1):
        assert acted(dict(said, seq=number))
    assert acted(said)   # an earlier version wrote none


@pytest.mark.parametrize("name, wrong, right", [
    ("target", ([], [1], {"a": 1}, 1.5, True), (None, "region@12")),   # a rejected region; which row: ``test_an_action_is_about_an_earlier_one``
    ("verdict", ([], ["OK"], {"a": 1}, 5, 2 ** 70, True), ("OK", "scratch", None)),
    ("state", ([], [1], 5, 1.5, True, "x"), ({}, {"decision": "OK"}, None)),
])
def test_what_the_index_calculates_with_has_its_type(name, wrong, right):
    whole = [(dict(kind="base"), None, 0), (dict(kind="undo"), ("undo", "OK", None), 2), (dict(kind="legacy", state=LEFT), PASSED, 1),
             (dict(kind="decide", verdict="OK"), PASSED, 1)]
    for said, row, revision in whole:
        for value in wrong:
            assert not acted(dict(said, **{name: value}), row, revision), value
        for value in right:
            if name == "verdict" and said["kind"] == "decide":
                row = ("decision", None, value)
                assert acted(dict(said, verdict=value), row) == (value is not None)   # a decision without a word says nothing
            elif not (name == "state" and said["kind"] == "legacy" and not value):   # as ``legacy`` without its state
                assert acted(dict(said, **{name: value}), row, revision), value


WORD = dict(decision="NG", disputedDecision="NG", reviewer="admin", reviewedAt="2026-01-01T00:00:00+00:00", returnedFor="decision_undone",
            sourceRun="a" * 32, sourcePhotoId=1)


@pytest.mark.parametrize("name", WORD)
@pytest.mark.parametrize("where", ["row 0", "source", "state", "confirms"])
def test_the_word_that_an_action_names_has_its_types(where, name):
    """Beside row 0, in what an earlier version left, and in what a repeat or its confirmation names."""
    def read(value):
        said = {**WORD, name: value}
        whole = dict(state=dict(kind="legacy"), confirms=dict(kind="decide", verdict="OK")).get(where, dict(kind="base"))
        body = dict(whole, **(said if where == "row 0" else {where: said}))
        return acted(body, revision=0 if whole["kind"] == "base" else 1)
    assert read(WORD[name]) and read(None)
    for wrong in ([], [1], {}, {"a": 1}, 1.5, 2 ** 70, True, *(("x", -1) if name == "sourcePhotoId" else (5,))):
        assert not read(wrong), wrong


@pytest.mark.parametrize("where", ["source", "confirms", "state"])
def test_what_names_a_word_is_an_object(where):
    for wrong in ([], [1], 5, 1.5, True, "x"):
        assert not acted({"kind": "base", where: wrong}, None, 0)


# What a row can hold that says something else than the row: those of ``AT_ONCE`` cannot be read.
AT_ONCE = ("decide, the verdict no word", "the order number no number", "undo with a target that is a list", "legacy with a state that is a text",
           "undo on the row of a decision", "return on the row of a decision", "settle on the row of a decision",
           "disagree on the row of a decision", "carried without a source", "decide without a verdict", "decide with another verdict",
           "legacy without a state")
CONTENT = {
    "decide without a verdict": dict(kind="decide", seq=1),
    "decide with another verdict": dict(kind="decide", verdict="NG", seq=1),
    "decide, the verdict no word": dict(kind="decide", verdict=5, seq=1),
    "undo on the row of a decision": dict(kind="undo", target=1, seq=1),
    "return on the row of a decision": dict(kind="return", reason="source_changed", seq=1),
    "settle on the row of a decision": dict(kind="settle", verdict="OK", seq=1),
    "disagree on the row of a decision": dict(kind="disagree", verdict="OK", via="second", seq=1),
    "carried without a source": dict(kind="carried", seq=1),
    "legacy without a state": dict(kind="legacy", seq=1),
    "the order number no number": dict(kind="decide", verdict="OK", seq="x"),
    # More that held the index back, found by a wrong type in each field of each kind.
    "undo with a target that is a list": dict(kind="undo", target=[1], seq=1),
    "legacy with a state that is a text": dict(kind="legacy", state="x"),
}


# Values inside others that held the index of the whole inspection back; none of these actions can be read.
STATE = dict(needsReview=True, verdict="REVIEW")
NESTED = {
    "disputedDecision an object": dict(kind="legacy", seq=1, state=dict(STATE, disputedDecision={"a": 1})),
    "disputedDecision a list": dict(kind="legacy", seq=1, state=dict(STATE, disputedDecision=[1])),
    "reviewedAt an object": dict(kind="legacy", seq=1, state=dict(WORD, disputedDecision=None, reviewedAt={"a": 1})),
    "sourcePhotoId a list": dict(kind="legacy", seq=1, state=dict(WORD, disputedDecision=None, sourcePhotoId=[1])),
    "sourceRun an object": dict(kind="legacy", seq=1, state=dict(WORD, disputedDecision=None, sourceRun={"a": 1})),
    "returnedFor a list": dict(kind="legacy", seq=1, state=dict(STATE, disputedDecision="NG", returnedFor=[1])),
    "decision a huge number": dict(kind="legacy", seq=1, state=dict(STATE, disputedDecision="NG", decision=2 ** 70)),
    "a confirmation of a text": dict(kind="decide", verdict="OK", seq=1, confirms="x"),
    "a confirmation of a list": dict(kind="decide", verdict="OK", seq=1, confirms=dict(sourceRun=[1], sourcePhotoId=1)),
}


@pytest.mark.parametrize("contents, unread", [(CONTENT, AT_ONCE), (NESTED, tuple(NESTED))], ids=["content", "nested"])
def test_no_content_of_an_action_keeps_the_inspection_from_being_indexed(reviewers, monkeypatch, contents, unread):
    """All kinds side by side, and one photo without damage: after a full comparison none of the others is a pass at any
    exit. One order number that is no number held the index of the whole inspection back before."""
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import png

    api, _, base, project = reviewers
    files = [("files", (f"{n}.png", png(dot=n), "image/png")) for n in range(1, len(contents) + 2)]
    run = base + "/inspections/" + api.post(base + "/models/model/inspections/upload", files=files).raise_for_status().json()["id"]
    summary = terminal(api, run)
    whole = len(files)
    for pid in range(1, whole + 1):
        decide(api, run, summary, pid, "OK", 0, visibleMs=600).raise_for_status()
    for pid, said in enumerate(contents.values(), 1):
        set_action(project, run, pid, 1, json.dumps(said))
    assert {[*contents][pid - 1] for pid, row in listed(api, run).items() if pid < whole and shown_word(row) == "REVIEW"} == {*unread}   # at once
    case = exits.Case(reviewers, monkeypatch)
    case.run = run
    exits.compared_again(case)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select run from mes.unread_runs").fetchall() == []
    rows, records = listed(api, run), ledger(api, base)
    words = {pid: row["decision"] or row["verdict"] for pid, row in rows.items()}
    expected = {pid: "OK" if pid == whole else "REVIEW" for pid in rows}
    assert words == expected, words
    assert {pid: records[f"{run_id(run)}-{pid}"]["verdict"] for pid in rows} == {pid: exits.WORDS[word] for pid, word in expected.items()}
    counts = api.get(run).raise_for_status().json()["counts"]
    assert (counts.get("OK"), counts.get("NG"), counts.get("REVIEW")) == (1, None, whole - 1), counts
    passes = lambda url, **query: api.get(url, params=query).raise_for_status().json()["items"]  # noqa: E731
    assert [row["id"] for row in passes(run + "/photos", verdict="OK", current=True)] == [whole]
    assert [row["decisionId"] for row in passes(base + "/decision-search", verdict="합격")] == [f"{run_id(run)}-{whole}"]
    assert {rows[[*contents].index(name) + 1]["returnedFor"] for name in unread} == {UNMATCHED}


# ------------------------------------------------------------------ damage that says another valid action goes past nobody

SAYS = {
    "an undo of itself": dict(kind="undo", target=1, seq=1),
    "a return": dict(kind="return", reason="source_changed", seq=1),
    "a disagreement": dict(kind="disagree", verdict="OK", via="second", seq=1),
    "a settlement": dict(kind="settle", verdict="OK", seq=1),
    "a repeat": dict(kind="carried", seq=1),
}


def waiting_pass(reviewers, monkeypatch, model):
    if model == "good":
        exits.stand._STORED_EVALUATION_PASSES["on"] = True
        stand_in(monkeypatch, model_pass)
    case = exits.Case(reviewers, monkeypatch).by_person() if model == "re-check" else exits.Case(reviewers, monkeypatch)
    if model == "good":
        case.run = upload(case.api, case.base, ["part.png"])
        case.summary = terminal(case.api, case.run)
        decide(case.api, case.run, case.summary, 1, "OK", 0, override=True, visibleMs=600).raise_for_status()
    percent(case.api, case.base, 100)
    return case


def stays_a_re_check(case):
    """In its own inspection, the copies and the record, at once and after a comparison."""
    case.state = "it waits for its second person"
    here = (exits.photo_list, exits.photo_rows, exits.inspection_file, exits.report, exits.sorted_folder, exits.live_folder,
            exits.summary_count, exits.pass_filter, exits.notice, exits.followed_copy)
    for started in (False, True):
        found = {}
        with case.monkeypatch.context() as patch:
            at_once(patch)
            for exit in here:
                case.expected = (exits.REVIEW, exits.REVIEW, UNMATCHED if exit is exits.report and not started else None)
                word = exit(case)
                found[exit.__name__] = word[0] if isinstance(word, tuple) else word
        assert found == dict.fromkeys(found, exits.REVIEW), started
        exits.compared_again(case)
    assert ledger(case.api, case.base)[case.id]["verdict"] == REVIEW
    assert listed(case.api, case.run)[1]["returnedFor"] == UNMATCHED


@pytest.mark.parametrize("model", ["re-check", "good"])
@pytest.mark.parametrize("said", SAYS)
def test_a_pass_that_waits_is_no_pass_when_its_action_says_something_else(reviewers, monkeypatch, said, model):
    """Nobody confirmed it. The check left out every row that an undo named, and every repeat: the photo was a pass in its
    own inspection (R303)."""
    case = waiting_pass(reviewers, monkeypatch, model)
    set_action(case.project, case.run, 1, 1, json.dumps(SAYS[said]))
    stays_a_re_check(case)


@pytest.mark.parametrize("model", ["re-check", "good"])
def test_a_pass_that_waits_is_no_pass_when_an_action_without_a_row_says_an_undo(reviewers, monkeypatch, model):
    """No row of the history says what was done there. The action was read as the undo that it says, and the pass that it
    names was left out of the check: nobody confirmed it."""
    case = waiting_pass(reviewers, monkeypatch, model)
    with inspection.connection(case.root) as db:
        mark = db.execute("select mark from change_mark").fetchone()[0]
        db.execute("insert into decision_actions(pid,revision,body) values(1,2,?)", (json.dumps(dict(kind="undo", target=1, seq=2)),))
        db.execute("update change_mark set mark=?", (mark,))
    stays_a_re_check(case)


def test_a_repeat_of_an_earlier_version_is_read_as_before(reviewers, monkeypatch):
    """Its first row is written with the next action, beside what it repeats, and an undo brings it back."""
    case = exits.Case(reviewers, monkeypatch).repeated()
    decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    acts = kept_actions(case.project, case.run, 1)
    assert json.loads(acts[1]) == dict(kind="carried")
    with inspection.connection(case.root) as db:
        assert photo_history.unreadable(db) == set()
        read = {revision: said for _, revision, said in photo_history.read_actions(db)}
        assert read[0]["source"]["sourceRun"] and read[1] == dict(kind="carried")
        # A start brings the history back from the ledger; what it repeated is not in the inspection any more.
        for table in ("decisions", "decision_actions"):
            db.execute(f"delete from {table}")
        db.execute("update photos set decision=null,reviewer=null,reviewedAt=null")
        db.commit()
    exits.compared_again(case)
    assert json.loads(kept_actions(case.project, case.run, 1)[1])["kind"] == "carried"
    with inspection.connection(case.root) as db:
        assert photo_history.unreadable(db) == set()
    assert not listed(case.api, case.run)[1].get("rejectOnly")


def test_a_repeat_whose_region_was_answered_is_read(reviewers, monkeypatch):
    """Its row is the only one then: an answer to a region has a history of its own."""
    found = lambda name: dict(held_pass(name), boxes=[dict(x=0, y=0, w=2, h=3, confidence=.4)])  # noqa: E731
    stand_in(monkeypatch, found)
    case = exits.Case(reviewers, monkeypatch)
    for repeats in (False, True):
        case.run = upload(case.api, case.base, ["part.png"])
        case.summary = terminal(case.api, case.run)
        if not repeats:
            decide(case.api, case.run, case.summary, 1, "NG", 0).raise_for_status()
    assert listed(case.api, case.run)[1]["decisionSourceRun"]
    exits.answer_region(case, case.api, "dismiss")
    with inspection.connection(case.root) as db:
        assert [said["kind"] for _, _, said in photo_history.read_actions(db)] == ["base", "carried"]
        assert photo_history.unreadable(db) == set()


def test_what_can_be_read_of_a_photo_does_not_depend_on_the_photo_before_it(reviewers, monkeypatch):
    """The first photo repeats another one and has only its row 0 left; the pass of the second waits, and its action says a
    repeat beside no row 0. Asked together the second was read as a repeat of what the first one names, and it was a pass in
    the count, the filter and the file; asked alone it was none."""
    case = exits.Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.run = upload(case.api, case.base, ["a.png", "b.png", "c.png"])
    case.summary = terminal(case.api, case.run)
    for pid in (1, 2):
        decide(case.api, case.run, case.summary, pid, "OK", 0, override=True, visibleMs=700).raise_for_status()
    set_action(case.project, case.run, 1, 0, json.dumps(dict(kind="base", decision="NG", source=dict(sourceRun="a" * 32, sourcePhotoId=1))))
    set_action(case.project, case.run, 2, 1, json.dumps(dict(kind="carried")))
    with inspection.connection(case.root) as db:
        mark = db.execute("select mark from change_mark").fetchone()[0]
        db.execute("delete from decision_actions where (pid,revision) in (values (1,1),(2,0))")
        db.execute("update change_mark set mark=?", (mark,))

    def second_photo():
        with inspection.connection(case.root) as db:
            for pids in (None, [2], [1, 2], [2, 3]):
                assert 2 in photo_history.unreadable(db, pids), pids
        for url in ("/photos", "/photos?after=1&limit=1"):   # with the first one, and alone
            row, = [row for row in case.api.get(case.run + url).raise_for_status().json()["items"] if row["id"] == 2]
            assert "OK" not in (row["verdict"], row["decision"]) and row["rejectOnly"] is True, (url, row)
        assert case.api.get(case.run).json()["counts"].get("OK", 0) == 0
        assert case.api.get(case.run + "/photos?verdict=OK&current=true").json()["items"] == []
        lines = csv.DictReader(io.StringIO(case.api.get(case.run + "/results.csv").content.decode("utf-8-sig")))
        assert [line["현재 판정"] for line in lines if line["번호"] == "2"] == [REVIEW]
        assert ledger(case.api, case.base)[run_id(case.run) + "-2"]["verdict"] == REVIEW
        again = decide(case.api, case.run, case.summary, 2, "OK", listed(case.api, case.run)[2]["decisionRevision"], override=True, visibleMs=700)
        assert again.status_code == 409, again.text

    second_photo()
    exits.compared_again(case)
    second_photo()


# Who (A and B inspect, M manages) does what; the row that then says a repeat; what M does after it.
WRITTEN_OVER = {
    "an objection, settled": ("A:OK B:NG M:settle", 2, ""),
    "an objection, then settled over it": ("A:OK B:NG M:NG", 2, "M:settle"),
    "an objection, settled, then passed over it": ("A:OK B:NG M:settle", 2, "M:OK"),
    "a reject, before a pass that was taken back": ("A:NG B:OK B:undo", 1, ""),
}


def in_every_place(case):
    """What each place says of the photo, without what it says of the reasons."""
    items = lambda url, **ask: case.api.get(url, params=ask).raise_for_status().json()["items"]  # noqa: E731
    lines = lambda url: csv.DictReader(io.StringIO(case.api.get(url).raise_for_status().content.decode("utf-8-sig")))  # noqa: E731
    found = {name: exits.WORDS[row["decision"] or row["verdict"]] for name in ("photos", "rows") for row in items(f"{case.run}/{name}")}
    found["result file"], = [line["현재 판정"] for line in lines(case.run + "/results.csv")]
    found["record file"], = [line["판정"] for line in lines(case.base + "/decisions?format=csv") if line["판정 번호"] == case.id]
    found["record"] = ledger(case.api, case.base)[case.id]["verdict"]
    exported = map(json.loads, case.api.get(case.base + "/decisions?format=jsonl").raise_for_status().text.splitlines())
    found["export"], = [row["verdict"] for row in exported if row["decisionId"] == case.id]
    found["search"], = [word for word in (exits.PASS, REVIEW, REJECT)
                        if case.id in {row["decisionId"] for row in items(case.base + "/decision-search", verdict=word)}]
    table, = [table for table in made_report(case) if table.name == "사진별 판정"]
    found["report"] = dict(zip(table.columns, table.rows[0]))["현재 판정"]
    counts = case.api.get(case.run).raise_for_status().json()["counts"]
    found["count"], = [exits.WORDS[word] for word, count in counts.items() if count and word in exits.WORDS]
    found["filter"], = [exits.WORDS[word] for word in ("OK", "REVIEW", "NG") if items(case.run + "/photos", verdict=word, current=True)]
    return found | {exit.__name__: exit(case) for exit in exits.HANDING_OUT}


def made_report(case):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from backend.api.v2 import report_tables

    request = SimpleNamespace(state=SimpleNamespace(), headers={}, app=None, query_params={})
    case.monkeypatch.setattr(report_tables, "report_person", lambda request: lambda value: value)
    case.monkeypatch.setattr(report_tables, "display_zone", lambda request: timezone.utc)
    return report_tables.make_inspection(request, case.project, case.root, datetime.now(timezone.utc))


def three_people(reviewers, monkeypatch, model=None, check=100):
    """A photo and what does one step on it (``A:OK``, ``B:undo``, ``M:settle``, ``A:confirm`` its region). Returns the answer
    of the step."""
    if model is not None:
        exits.stand._STORED_EVALUATION_PASSES["on"] = model is model_pass
        stand_in(monkeypatch, model)
    case = exits.Case(reviewers, monkeypatch)
    percent(case.api, case.base, check)
    people = dict(A=exits._person(case, FIRST, "inspector"), B=case.other, M=case.api)
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)

    def act(step):
        who, what = step.split(":")
        look(people[who], case.run, 1)
        # Each sends the number of their own row, as the page does: one who may be the second person is not told of a pass.
        now = dict(revision=listed(people[who], case.run)[1]["decisionRevision"], policyRevision=case.summary["policyRevision"])
        if what == "undo":
            return people[who].delete(case.run + "/photos/1/decision", params=now)
        if what == "confirm":
            return exits.answer_region(case, people[who], "confirm")
        if what == "settle":
            return people[who].post(case.run + "/photos/1/settlement", json=dict(now, decision="OK", reason="checked"))
        return decide(people[who], case.run, case.summary, 1, what, now["revision"], override=True, visibleMs=700)

    return case, act


@pytest.mark.parametrize("name", WRITTEN_OVER)
def test_a_repeat_written_over_another_action_opens_no_pass(reviewers, monkeypatch, name):
    """The objection disappeared from the history with its action, and the photo was a pass in all fourteen places, at once
    or after a comparison; whole, it is a re-check, and the last one a reject."""
    before, row, then = WRITTEN_OVER[name]
    case, act = three_people(reviewers, monkeypatch)
    for step in before.split():
        act(step).raise_for_status()
    set_action(case.project, case.run, 1, row, json.dumps(dict(kind="carried")))
    said = in_every_place(case)
    assert len(said) == 14 and set(said.values()) <= {REVIEW, REJECT}, said
    for step in then.split():
        answer = act(step)
        assert answer.status_code == 409 and answer.json()["code"] != "revision_conflict", answer.text
        assert set(in_every_place(case).values()) <= {REVIEW, REJECT}
    exits.compared_again(case)
    said = in_every_place(case)
    assert len(said) == 14 and set(said.values()) <= {REVIEW, REJECT}, said


@pytest.fixture(params=[True, False], ids=["", "any form"])
def by_form(request, monkeypatch):
    """These two cases ask what the count says beside a text that is read. Every text that led there has a form that its row
    cannot have, and an entry in the record that contradicts it, so they run a second time with both unknown: whoever finds
    another one finds the record asked."""
    if not request.param:
        monkeypatch.setattr(photo_history, "_belongs", lambda *a: True)
        monkeypatch.setattr(doubted_values, "differing", lambda *a: [])
    return request.param


@pytest.mark.parametrize("said", ["decide", "settle"])
def test_the_count_and_the_filter_ask_the_record_of_a_pass_that_no_row_confirms(reviewers, monkeypatch, said, by_form):
    """An objection, and over its action a valid good. After a comparison the photo holds a good that no row of its history
    gives: nobody could be asked to confirm it, and the count and the filter said a pass while the record cannot be matched
    and every other place said so."""
    case, act = three_people(reviewers, monkeypatch)
    for step in ("A:OK", "B:NG"):
        act(step).raise_for_status()
    set_action(case.project, case.run, 1, 2, json.dumps(dict(kind=said, verdict="OK", seq=3)))
    for compared in (False, True):
        if compared:
            exits.compared_again(case)
            row = listed(case.api, case.run)[1]
            assert (row.get("secondCheck"), row["returnedFor" if by_form else "reasonCode"]) == (None if by_form else "unmatched", UNMATCHED)
            assert row.get("recordedVerdict") == (None if by_form else "OK") and bool(row.get("rejectOnly")) == by_form
        found = in_every_place(case)
        assert len(found) == 14 and found == dict.fromkeys(found, REVIEW), compared
        head = case.api.get(case.run).raise_for_status().json()
        assert head["counts"] == {"REVIEW": 1} and head["reviewCount"] == 1
    act("M:NG").raise_for_status()   # it ends with a new decision, like any other that cannot be matched
    assert listed(case.api, case.run)[1]["decision"] == "NG" and case.api.get(case.run).json()["counts"] == {"NG": 1}


@pytest.mark.parametrize("said", [dict(kind="return", reason="source_changed", seq=1), dict(kind="decide", verdict="OK", seq=1)],
                         ids=["return", "decide"])
def test_a_settled_pass_that_waits_is_none_when_its_settlement_says_something_else(reviewers, monkeypatch, said, by_form):
    """The history names no settlement any more, so nobody was asked about the pass, and the inspection, its files and its
    copies said a pass at once. The record knows that it waits for one more person."""
    case, act = three_people(reviewers, monkeypatch)
    for step in ("M:NG", "A:undo", "M:settle"):
        act(step).raise_for_status()
    assert set(in_every_place(case).values()) == {REVIEW}
    set_action(case.project, case.run, 1, 3, json.dumps(said))
    for _ in range(2):
        found = in_every_place(case)
        assert len(found) == 14 and found == dict.fromkeys(found, REVIEW)
        exits.compared_again(case)


# ------------------------------------------------------------------ the form of an action

LEFT_NOTHING, GOOD_AGAIN = dict(kind="legacy", state=None), dict(kind="decide", verdict="OK")
# Every class of histories in which one text over an action made the photo a pass: what people do, the row, the text, the
# model's word and the check. Whole, none of them is a pass.
CLASSES = {
    "a decision": ("B:NG", 1, LEFT_NOTHING, model_pass, 100),
    "a decision that was taken back": ("B:NG B:undo", 1, LEFT_NOTHING, model_pass, 100),
    "a reject before a pass that was taken back": ("B:NG A:OK A:undo", 1, LEFT_NOTHING, model_pass, 100),
    "an objection that was taken back": ("B:NG A:OK A:undo", 2, LEFT_NOTHING, model_pass, 100),
    "the first of two rejects, one taken back": ("A:NG M:NG M:undo", 1, LEFT_NOTHING, model_pass, 100),
    "a reject over another that was taken back": ("A:NG M:NG M:undo", 2, LEFT_NOTHING, model_pass, 100),
    "an objection that a manager settled": ("A:OK B:NG M:settle", 2, GOOD_AGAIN, None, 100),
    "a disputed reject that a manager settled, no check": ("B:NG A:undo M:settle", 1, LEFT_NOTHING, None, 0),
    # The model's own pass, which only the record held: the count and the filter follow no such stop.
    "an objection beside the model's pass": ("B:NG A:OK", 2, LEFT_NOTHING, model_pass, 100),
    "an undo beside the model's pass": ("B:NG B:undo", 2, LEFT_NOTHING, model_pass, 100),
}


# One word of the second person's objection, changed: who thinks what, how it was said, whether it names a class, and which
# action it takes back.
ONE_WORD = {
    "what they think": ("A:OK B:NG M:settle", 2, dict(opinion="OK"), 100),
    "how it was said": ("A:OK B:undo M:settle", 2, dict(via="decide"), 0),
    "a class": ("A:OK B:NG M:settle", 2, dict(sorting=True), 100),
    "what is taken back": ("A:NG B:OK B:undo", 3, dict(target=4), 100),
}


@pytest.mark.parametrize("name", ONE_WORD)
def test_one_changed_word_of_an_objection_makes_no_pass(reviewers, monkeypatch, name):
    before, row, change, check = ONE_WORD[name]
    case, act = three_people(reviewers, monkeypatch, check=check)
    for step in before.split():
        act(step).raise_for_status()
    set_action(case.project, case.run, 1, row, json.dumps(json.loads(kept_actions(case.project, case.run, 1)[row]) | change))
    for compared in (False, True):
        if compared:
            exits.compared_again(case)
        found = in_every_place(case)
        assert len(found) == 14 and exits.PASS not in found.values(), found
    assert listed(case.api, case.run)[1]["rejectOnly"]


@pytest.mark.parametrize("numbered", [True, False], ids=["with the row's order number", "without it"])
@pytest.mark.parametrize("name", CLASSES)
def test_no_text_over_an_action_makes_a_pass(reviewers, monkeypatch, name, numbered):
    steps, row, text, model, check = CLASSES[name]
    case, act = three_people(reviewers, monkeypatch, model, check)
    for step in steps.split():
        act(step).raise_for_status()
    assert exits.PASS not in in_every_place(case).values()
    own = json.loads(kept_actions(case.project, case.run, 1)[row])["seq"]
    set_action(case.project, case.run, 1, row, json.dumps(dict(text, seq=own) if numbered else text))
    for compared in (False, True):
        if compared:
            exits.compared_again(case)
        found = in_every_place(case)
        assert len(found) == 14 and set(found.values()) <= {REVIEW, REJECT}, (compared, found)
        assert found["photos"] == found["count"] == found["filter"], (compared, found)


@pytest.mark.parametrize("steps, word, form", [
    ("A:OK B:NG M:settle A:OK", "OK", ("disagreement", None, "OK", "OK")),   # the good that the settlement still waited for
    ("A:OK B:NG A:NG A:OK", None, ("disagreement", "NG", None, "OK")),       # given over B's word against the first pass
    ("A:NG A:confirm A:OK", None, ("decision", "NG", None, "OK")),           # the region that A confirmed holds it
    ("A:confirm A:OK", None, ("decision", None, None, "OK")),
])
def test_an_action_of_a_rarer_form_is_read(reviewers, monkeypatch, steps, word, form):
    """This version writes them. Refused, the photo would lose its pass, or take nothing but a reject."""
    region = lambda name: dict(held_pass(name), boxes=[dict(x=0, y=0, w=2, h=3, confidence=.4)])  # noqa: E731
    case, act = three_people(reviewers, monkeypatch, region if "confirm" in steps else None)
    for step in steps.split():
        answer = act(step)
        assert isinstance(answer, dict) or answer.status_code == 200, answer.text
    for compared in (False, True):
        if compared:
            exits.compared_again(case)
        with inspection.connection(case.root) as db:
            row, = db.execute("select event,previous,decision from decisions order by revision desc limit 1")
            last = [said for _, _, said in photo_history.read_actions(db)][-1]
            assert (*row, last["verdict"]) == form and photo_history.unreadable(db) == set()
        found = in_every_place(case)
        assert found == dict.fromkeys(found, exits.WORDS[word or "REVIEW"]), found
        assert not listed(case.api, case.run)[1].get("rejectOnly")


PEOPLE = ("A", "B", "M")
STEPS = [(who, what) for who in PEOPLE for what in ("OK", "NG", "undo", "not OK", "not NG", "confirm", "dismiss")] + [
    ("M", "settle OK"), ("M", "settle NG"), ("server", "return")]
GOOD_ROW = ("disagree", "decide")
# Longer beginnings, and a rarer form that comes of each: the event, whether a word stood before and after, and the action.
BEGUN = {(): ("decision", 0, 0, "decide"),
         (("A", "OK"), ("B", "not OK"), ("M", "settle OK")): ("disagreement", 0, 1, GOOD_ROW),
         (("A", "OK"), ("B", "not OK"), ("A", "NG")): ("disagreement", 1, 0, GOOD_ROW),
         (("A", "OK"), ("A", "confirm"), ("B", "OK")): ("decision", 1, 0, "decide")}


def one_more(db, spec, who, what, place):
    """The next action on photo 1, by the functions the routes use. False: it is refused, or there is nothing to do."""
    at = f"2026-01-01T00:00:{place:02}+00:00"
    history = lambda: photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1), spec)  # noqa: E731
    stood, by = db.execute("select decision,reviewer from photos where id=1").fetchone()
    top = db.execute("select coalesce(max(revision),0) from decisions where pid=1").fetchone()[0]
    known = history()
    if what in ("confirm", "dismiss", "return"):
        known.keep_base()
        if what == "return":
            known.append(top + 1, "undo", known.derive()["decision"], None, who, at, dict(kind="return", reason="source_changed", seq=place))
        else:
            inspection_evidence.region_schema(db)
            db.execute("insert into region_decisions(pid,evidenceHash,decision,actor,at,place) values(1,'e',?,?,?,?)",
                       (what, who, at, json.dumps(dict(after=top, seq=place))))
        out = history().derive()
    else:
        word = what.split()[-1] if what != "undo" else None
        told = dict(settlement="checked") if what.startswith("settle") else dict(
            disagreement=True, opinion="NG" if word == "OK" else "OK") if what.startswith("not") else {}
        if told.get("disagreement") and (stood != word or by == who):
            return False
        try:
            known, _, meta, out = inspection.photo_action(db, {}, "r", 1, spec, False, who, decision=None if "opinion" in told else word,
                                                          revision=top + 1, previous=stood, at=at, seq=place, **told)
        except ApiV2Error:
            return False
        event = ("settlement" if "settlement" in told else "decision" if "opinion" in told
                 else "disagreement" if meta["kind"] == verdicts.DISAGREE else "undo" if word is None else "decision")
        known.keep_base()
        known.append(top + 1, event, stood, out["decision"], who, at, meta)
    photo_history.write(db, 1, out, inspection_evidence.read(db, 1))
    return True


@pytest.mark.parametrize("begun", BEGUN, ids=len)
@pytest.mark.parametrize("model", [held_pass, model_pass], ids=["re-check", "good"])
def test_whatever_people_do_can_be_read(reviewers, monkeypatch, model, begun):
    """Every order of three actions of three people and the server, with a region and a settlement, and of two after a longer
    beginning: no action that this version writes is refused."""
    case, _ = three_people(reviewers, monkeypatch, model)
    monkeypatch.setattr(carried, "repeat_withdrawn", lambda *a: False)
    monkeypatch.setattr(store, "metadata", lambda project, state=store.metadata(case.project)[0]: (state, 0))
    with sqlite3.connect(":memory:", isolation_level=None) as db, inspection.connection(case.root) as file:
        file.backup(db)
        db.row_factory = sqlite3.Row
        photo_history.schema(db)
        spec, seen = json.loads(db.execute("select spec from run").fetchone()[0]), set()

        def walk(done, more):
            for step in STEPS if more else ():
                db.execute("savepoint step")
                if one_more(db, spec, *step, len(done) + 1):
                    assert photo_history.unreadable(db) == set(), [*done, step]
                    seen.update((*row, (kind, via) if kind == "disagree" else kind) for *row, kind, via in db.execute(
                        """select d.event,d.previous is not null,d.decision is not null,json_extract(a.body,'$.kind'),json_extract(a.body,'$.via')
                           from decisions d join decision_actions a using(pid,revision)"""))
                    walk([*done, step], more - 1)
                db.execute("rollback to step")
                db.execute("release step")

        db.execute("begin")
        for place, step in enumerate(begun, 1):
            assert one_more(db, spec, *step, place), step
        walk([*begun], 2 if begun else 3)
    assert BEGUN[begun] in seen


# ------------------------------------------------------------------ the change mark of an inspection moves with its actions

def started_again(case):
    """An ordinary start. Returns the inspections that it read again."""
    read, reread = [], carried._reread
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(carried, "_reread", lambda project, root, state: read.append(root.name) or reread(project, root, state))
        carried._built.clear()
        case.api.get(case.base + "/operations-status").raise_for_status()
        assert carried.idle(30)
    return read


def marks(case):
    """``(the mark of the inspection, the mark that the ledger noted)``."""
    with decision_records.connection(store.v2_dir(case.project)) as db:
        noted = db.execute("select mark from mes.carry_runs where run=?", (run_id(case.run),)).fetchone()[0]
    return carried._mark(case.root), noted


def as_an_earlier_version_left_it(case):
    with inspection.connection(case.root) as db:
        for event in ("insert", "update", "delete"):
            db.execute(f"drop trigger mark_actions_{event}")
        db.commit()


def test_the_ledger_follows_the_mark_of_every_decision_the_product_records(reviewers, monkeypatch):
    """The mark moves with the action inside the one transaction, and the ledger notes it there: a start reads nothing."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    seen = [marks(case)]
    for act in (lambda: undo_photo(case.api, case, 1), lambda: decide(case.other, case.run, case.summary, 1, "NG", 2),
                lambda: decide(case.api, case.run, case.summary, 1, "OK", 3, override=True, visibleMs=600)):
        act().raise_for_status()
        seen.append(marks(case))
    assert all(now and now == noted for now, noted in seen) and len(set(seen)) == len(seen), seen
    assert started_again(case) == []


def test_an_action_changed_through_the_database_is_found_at_an_ordinary_start(reviewers, monkeypatch):
    case = exits.Case(reviewers, monkeypatch).by_person()
    set_action(case.project, case.run, 1, 1, json.dumps(CONTENT["decide without a verdict"]), damage=False)
    assert started_again(case) == [run_id(case.run)]
    assert listed(case.api, case.run)[1]["decision"] is None and ledger(case.api, case.base)[case.id]["verdict"] == REVIEW
    assert started_again(case) == []


def test_an_inspection_of_an_earlier_version_is_not_read_for_the_new_marks(reviewers, monkeypatch):
    """It gets them with its next decision. Some of them without the others say that something else was at the file."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    as_an_earlier_version_left_it(case)
    assert started_again(case) == []
    undo_photo(case.api, case, 1).raise_for_status()
    with inspection.connection(case.root) as db:
        assert db.execute("select count(*) from sqlite_master where name like 'mark_actions_%'").fetchone()[0] == 3
        assert started_again(case) == []
        db.execute("drop trigger mark_actions_update")
        db.commit()
    assert started_again(case) == [run_id(case.run)] and started_again(case) == []


def test_a_mark_of_a_later_version_does_not_make_the_inspection_unread(reviewers, monkeypatch):
    """Its own triggers are asked for by name: one more says nothing against them, and one that is missing is missed."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    with inspection.connection(case.root) as db:
        db.execute("create trigger mark_later_insert after insert on decisions begin select 1; end")
        db.commit()
    assert started_again(case) == [] and started_again(case) == []
    with inspection.connection(case.root) as db:
        db.execute("drop trigger mark_photos_delete")
        db.commit()
    assert started_again(case) == [run_id(case.run)] and started_again(case) == []


def updated(case, folder, monkeypatch):
    """The first start of a version with another index."""
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.carry_index set version=?", (carried.VERSION - 1,))
    assert started_again(case) == [run_id(case.run)]
    return case


def restored(case, folder, monkeypatch):
    """A backup of the damaged data, restored to a new folder and started there, with the commands of the product."""
    from fastapi.testclient import TestClient

    from backend.team_restore import backup, restore
    from backend.team_server import make_app
    from backend.tests.test_team_server import ORIGIN, login

    home = store.v2_dir(case.project).parent
    data = home.parents[1]
    backup(data, folder / "backup.tar.gz")
    restore(folder / "restored", folder / "backup.tar.gz")
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(folder / "restored" / "state"))
    for name in ("_dirty", "_built", "_checking", "_stale", "_open"):   # another process
        getattr(carried, name).clear()
    there = copy.copy(case)
    there.api = TestClient(make_app(folder / "restored", data / "dist", ORIGIN), base_url=ORIGIN)
    there.api.headers.update(login(there.api, "admin"))
    there.project = dict(case.project, project_dir=str(folder / "restored" / home.relative_to(data)))
    there.api.get(case.base + "/operations-status").raise_for_status()
    assert carried.idle(30)
    return there


@pytest.mark.parametrize("read_again", [updated, restored])
@pytest.mark.parametrize("body", ["{", json.dumps(CONTENT["decide without a verdict"])], ids=["no JSON", "no form"])
def test_a_damaged_file_is_found_when_the_inspection_is_read_again_in_full(reviewers, monkeypatch, tmp_path_factory, body, read_again):
    """The limit that the manual names (``limits.md``): damage of the file moves no mark, so an ordinary start leaves the
    record as it is. An action nobody can read is a re-check in its inspection and in the list of decisions all the same."""
    # Where an installation keeps its jobs: in the folder that is backed up.
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(store.v2_dir(reviewers[3]).parents[2] / "state"))
    case = exits.Case(reviewers, monkeypatch).by_person()
    set_action(case.project, case.run, 1, 1, body)
    assert started_again(case) == [] and stored(case.project, case.id)["verdict"] == exits.PASS
    with monkeypatch.context() as patch:   # nobody but the reading in full
        patch.setattr(carried, "unreadable_action", lambda *given: None)
        assert ledger(case.api, case.base)[case.id]["verdict"] == REVIEW
        assert listed(case.api, case.run)[1]["decision"] == "REVIEW"
    case = read_again(case, tmp_path_factory.mktemp("elsewhere"), monkeypatch)
    assert listed(case.api, case.run)[1]["decision"] is None and ledger(case.api, case.base)[case.id]["verdict"] == REVIEW


def test_an_ordinary_history_has_no_action_that_cannot_be_read(reviewers, monkeypatch):
    """Every kind of act the routes store on a photo and on its regions is read."""
    case = exits.Case(reviewers, monkeypatch).by_person_with_region()
    exits.region_taken_back(case)
    revision = listed(case.api, case.run)[1]["decisionRevision"]
    decide(case.api, case.run, case.summary, 1, "NG", revision, override=True).raise_for_status()
    undo_photo(case.api, case, 1).raise_for_status()
    exits.compared_again(case)
    with inspection.connection(case.root) as db:
        read = {revision: said["kind"] for _, revision, said in photo_history.read_actions(db)}
        assert photo_history.unreadable(db) == set()
    assert (read[0], set(read.values())) == ("base", {"base", "decide", "undo"}), read


def test_a_disagreement_with_a_rejected_region_can_be_read(reviewers, monkeypatch):
    """What it disagrees with is a region and no revision: its target is a text (``region@<number>``)."""
    case = exits.Case(reviewers, monkeypatch).by_person_with_region()
    exits.answer_region(case, case.other, "confirm")
    revision = listed(case.api, case.run)[1]["decisionRevision"]
    decide(case.api, case.run, case.summary, 1, "OK", revision, override=True, visibleMs=600).raise_for_status()
    with inspection.connection(case.root) as db:
        targets = [said.get("target") for _, _, said in photo_history.read_actions(db)]
        assert photo_history.unreadable(db) == set() and any(str(target).startswith("region@") for target in targets), targets
    assert not listed(case.api, case.run)[1].get("rejectOnly")


# ------------------------------------------------------------------ what the page and the assistant offer

@pytest.mark.parametrize("check", [0, 100])
def test_the_page_is_told_that_only_a_reject_is_stored(reviewers, monkeypatch, check):
    """Before the first comparison and after it, before the reject and after it, for whoever reads."""
    api, other, base, project = reviewers
    percent(api, base, check)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    for pid in (1, 2):
        decide(api, run, summary, pid, "OK", 0, visibleMs=600).raise_for_status()
    set_action(project, run, 1, 1, "{")
    case = exits.Case(reviewers, monkeypatch)
    case.run = run

    def told():
        for reader in (api, other):
            rows = listed(reader, run)
            assert {pid: row.get("rejectOnly", False) for pid, row in rows.items()} == {1: True, 2: False}
            assert rows[1]["undoRecords"] is None
        return rows[1]

    told()
    exits.compared_again(case)
    row = told()
    assert row["reasonMessage"] == reason_message(UNMATCHED) and "불합격만 저장할 수 있습니다" in row["reasonMessage"]
    decide(other, run, summary, 1, "NG", row["decisionRevision"], visibleMs=600).raise_for_status()
    told()


def test_a_photo_of_a_sorting_inspection_takes_a_new_class(reviewers, monkeypatch):
    """It has no pass, so ``rejectOnly`` is not said there."""
    api, other, base, project = reviewers
    save_good_label(api, base, None).raise_for_status()   # no label means good here
    stand_in(monkeypatch, lambda name: dict(prediction="OK", confidence=.99, verdict=None))
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    assert summary["mode"] == "sorting"
    decide(api, run, summary, 1, "OK", listed(api, run)[1]["decisionRevision"], override=True).raise_for_status()
    set_action(project, run, 1, 1, "{")
    assert not listed(api, run)[1].get("rejectOnly")


@pytest.mark.parametrize("who", ["admin", "member"])
@pytest.mark.parametrize("started", [False, True])
def test_the_assistant_makes_no_card_for_what_is_refused(reviewers, monkeypatch, started, who):
    """A pass and both undos ("undo" of an own decision, "disagreement" with somebody else's): the tool answers with the
    reason of the route. A reject gets its card."""
    from fastapi import HTTPException

    case = exits.Case(reviewers, monkeypatch).by_person_with_region()
    set_action(case.project, case.run, 1, 1, "{")
    if started:
        exits.compared_again(case)
    row = listed(case.api, case.run)[1]
    revision, region = row["decisionRevision"], row["regionDecisions"][0]["evidenceHash"]
    refused = {
        "pass": ("review_inspection", dict(decision="OK", override=True, closureReason=None)),
        "undo": ("undo_inspection", {}),
        "region": ("review_region", dict(index=0, evidenceHash=region, decision="confirm")),
    }
    said = case.api.post(case.run + "/photos/1/decision", json=dict(
        decision="OK", revision=revision, policyRevision=case.summary["policyRevision"], override=True)).json()
    assert said["code"] == UNMATCHED
    for name, (tool, more) in refused.items():
        with pytest.raises(HTTPException) as answer:
            exits.approval_card(case, tool, revision, who=who, **more)
        assert (answer.value.status_code, answer.value.detail) == (409, said["message"]), name
    card = exits.approval_card(case, "review_inspection", revision, who=who, decision="NG", override=True, closureReason=None)
    assert card["photoName"] == "part.png"


# ------------------------------------------------------------------ what still reads the ledger before a start

def trends_confirmed(case):
    exits.trends(case.api, case.base)
    return case.api.get(case.base + "/operation-trends?days=2").raise_for_status().json()["hold"]["confirmedPass"]


def calibration_confirmed(case):
    with decision_records.connection(store.v2_dir(case.project)) as db:
        rows, _ = calibration.confirmed_rows(db, "model", {"good"}, store.metadata(case.project)[0])
    return sum(row["truth"] == "OK" for row in rows)


def evidence_confirmed(case):
    """The photo as one of a sample of the pass rule: only a designated good-only model draws one."""
    config = field_evidence.config("model") if callable(getattr(field_evidence, "config", None)) else dict(modelId="model", percent=100)
    key = json.dumps(["model"])
    case.record(lambda row: row.update(fieldAssignment=dict(
        config=config, key=key, stream="held", bundle="b", group=None, excluded=False, wouldPass=True)))
    with decision_records.connection(store.v2_dir(case.project)) as db:
        return field_evidence.summarize(field_evidence.assignments(db, key))["confirmedGood"]


def met(case):
    """Somebody meets the photo at one exit, and the background compares it. The project goes on answering meanwhile."""
    listed(case.api, case.run)
    assert carried.ready(case.project) and carried.idle(30) and carried.ready(case.project)


@pytest.mark.parametrize("confirmed", [trends_confirmed, calibration_confirmed, evidence_confirmed])
@pytest.mark.parametrize("damaged", [False, True])
def test_a_pass_nobody_can_read_is_confirmed_by_nobody_in_what_the_ledger_counts(reviewers, monkeypatch, damaged, confirmed):
    """R187. A sum opens no inspection. It follows the ledger, which is right from the comparison on that the first reader
    of the photo asks for (before that the sum can count the pass it was: the limit in ``pass_stops``)."""
    case = Unread(reviewers, monkeypatch).made("newest", "off") if damaged else exits.Case(reviewers, monkeypatch).by_person()
    met(case)
    assert confirmed(case) == (0 if damaged else 1)


def results_file(case):
    """The file alone: the background can have written the photo before its row is."""
    assert case.api.get(case.run + "/results.csv").raise_for_status()


def owed(case):
    return (case.root / carried.OWED).exists()


@contextlib.contextmanager
def first_read(monkeypatch):
    """Keep the original pass for the whole response, even if the exit reads the record more than once.
    After the comparison the stored verdict is itself a re-check and there is no earlier pass to show."""
    assert carried.idle(30)
    started, resume = threading.Event(), threading.Event()
    compare = carried._as_it_reads

    def later(*args):
        started.set()
        assert resume.wait(60)
        compare(*args)

    with monkeypatch.context() as patch:
        patch.setattr(carried, "_as_it_reads", later)
        try:
            yield
            assert started.wait(30)
        finally:
            resume.set()
            assert carried.idle(30)


@pytest.mark.parametrize("exit", [exits.photo_list, exits.decision_list, exits.decision_file, exits.notice, exits.followed_copy,
                                  results_file, exits.report])
def test_whoever_meets_the_photo_first_names_its_inspection_once(reviewers, monkeypatch, exit):
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    assert not owed(case) and stored(case.project, case.id)["verdict"] == exits.PASS
    asked, name = [], carried._name
    monkeypatch.setattr(carried, "_name", lambda *given: asked.append(given[1]) or name(*given))
    case.expected = (exits.REVIEW, exits.REVIEW, UNMATCHED)
    with first_read(monkeypatch):
        exit(case)
        assert carried.ready(case.project)
    assert carried.ready(case.project)
    record = stored(case.project, case.id)
    assert (record["verdict"], record["humanVerdict"]) == (REVIEW, None) and UNMATCHED in record["reasons"], record
    assert not owed(case) and asked == [run_id(case.run)]
    met(case)
    assert asked == [run_id(case.run)] and trends_confirmed(case) == 0


def test_delivery_first_tells_the_whole_recheck_once(reviewers, monkeypatch):
    """Shipped release. Do not let the comparison overtake the first delivery."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    receiver = case.receiver
    with first_read(monkeypatch):
        exits.notice(case)
        assert not receiver.sent and receiver.queued()
    for _ in range(3):
        receiver.deliver(due=True)
    messages = [n for n in receiver.sent if n.get("decisionId") == case.id]
    assert [(n["verdict"], n["reasons"]) for n in messages] == [(REVIEW, ["changed_evidence", UNMATCHED])]
    assert not receiver.queued()
    row = listed(case.api, case.run)[1]
    decide(case.api, case.run, case.summary, 1, "NG", row["decisionRevision"]).raise_for_status()
    receiver.deliver()
    assert receiver.verdicts(case.run) == [REVIEW, REJECT]
    assert receiver.sent[-1]["noticeRevision"] > messages[0]["noticeRevision"]


def test_the_original_notice_survives_a_failed_comparison(reviewers, monkeypatch):
    """Shipped release. Nobody can rewrite the record, but the receiver still needs the re-check."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")

    def fails(*args):
        raise ValueError("cannot write this inspection")

    monkeypatch.setattr(carried, "_as_it_reads", fails)
    exits.notice(case)
    assert carried.idle(30) and owed(case)
    case.receiver.deliver(due=True)
    assert case.receiver.verdicts(case.run) == [REVIEW]
    assert UNMATCHED in case.receiver.sent[0]["reasons"] and not case.receiver.queued()


def another_process(case):
    for name in ("_built", "_named", "_put_off", "_found", "_behind", "_inspection_only"):
        getattr(carried, name).clear()


def test_a_restart_forgets_no_finding_that_was_not_compared_yet(reviewers, monkeypatch):
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    with monkeypatch.context() as stopped, inspection.connection(case.root) as db:
        stopped.setattr(carried, "_name", lambda *given: None)   # the server stops before the background gets to it
        assert photo_history.unreadable(db, [1]) == {1}
    assert owed(case) and stored(case.project, case.id)["verdict"] == exits.PASS
    another_process(case)
    assert started_again(case) == [run_id(case.run)]
    assert not owed(case) and stored(case.project, case.id)["verdict"] == REVIEW
    assert started_again(case) == []


@pytest.mark.parametrize("question", [read_form.reading, pass_releases.asking], ids=["reading", "asking"])
def test_a_question_of_the_assistant_leaves_no_mark(reviewers, monkeypatch, question):
    """The mark is a file in the project. The next reader of a page leaves it."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    asked, before = [], sorted(path.name for path in case.root.iterdir())
    monkeypatch.setattr(carried, "_name", lambda *given: asked.append(given[1]))
    with inspection.connection(case.root) as db:
        with question():
            assert photo_history.unreadable(db, [1]) == {1}
        assert not owed(case) and asked == [] and sorted(path.name for path in case.root.iterdir()) == before
        assert photo_history.unreadable(db, [1]) == {1}
    assert owed(case) and asked == [run_id(case.run)]


def test_a_finding_stays_owed_while_the_inspection_cannot_be_read_again(reviewers, monkeypatch):
    """And it is not asked for again in every request meanwhile."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")

    def fails(*given):
        raise ValueError("this file cannot be written")

    with monkeypatch.context() as patch:
        patch.setattr(carried, "_as_it_reads", fails)
        met(case)
        assert owed(case)
        asked = []
        patch.setattr(carried, "_name", lambda *given: asked.append(given))
        case.expected = (exits.REVIEW, exits.REVIEW, UNMATCHED)
        listed(case.api, case.run)
        assert asked == [] and exits.decision_list(case)[0] == exits.REVIEW
    another_process(case)
    assert started_again(case) == [run_id(case.run)] and not owed(case)


def test_a_reject_and_a_class_name_no_inspection(reviewers, monkeypatch):
    """Nothing is wrong in the sums there: a reject stays one, and a class is no pass."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    met(case)
    row = listed(case.api, case.run)[1]
    decide(case.api, case.run, case.summary, 1, "NG", row["decisionRevision"]).raise_for_status()
    listed(case.api, case.run)
    assert not owed(case) and not carried._named


def test_a_file_in_use_is_compared_later(reviewers, monkeypatch):
    import sqlite3

    case = Unread(reviewers, monkeypatch).made("newest", "off")
    with monkeypatch.context() as patch:
        def busy(*given):
            raise sqlite3.OperationalError("database is locked")
        patch.setattr(carried, "_as_it_reads", busy)
        met(case)
    key = carried._key(case.project)
    assert owed(case) and carried._put_off[key] == {run_id(case.run): {1}}
    for run, pids in carried._put_off.pop(key).items():   # as a round of the loop does (``carried.follow_up``)
        carried._name(key, run, pids)
    assert carried.idle(30) and not owed(case) and stored(case.project, case.id)["verdict"] == REVIEW


def test_a_sum_opens_no_inspection_for_the_question(reviewers, monkeypatch):
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    monkeypatch.setattr(photo_history, "unreadable", lambda *given: pytest.fail("a sum read the history of a photo"))
    monkeypatch.setattr(photo_history, "damaged", lambda *given: pytest.fail("a sum read the history of a photo"))
    assert trends_confirmed(case) == 1   # THE LIMIT: nobody has met the photo yet
