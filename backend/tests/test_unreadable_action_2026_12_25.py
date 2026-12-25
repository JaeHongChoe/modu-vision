"""What stands on a photo with an action in its history that nobody can read (``photo_history.action``): the same picture
elsewhere, an agreement, the count and the filter, what can be read at all, what the page and the assistant offer."""

# ruff: noqa: F811  (fixtures)
from __future__ import annotations

import copy
import json

import pytest

from backend.api.v2 import calibration, carried, decision_records, field_evidence, history_entries, inspection, photo_history, store, verdicts
from backend.api.v2.decision_reasons import reason_message
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.photo_shown import look
from backend.tests.test_carried_decisions import ledger, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import REJECT, REVIEW
from backend.tests.test_crosscheck_verdict import decide, model_pass, stand_in, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_secondcheck_undo_2026_12_24 import UNMATCHED, Unread, kept_actions, listed, set_action, undo_photo, written_again
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


# ------------------------------------------------------------------ the same picture in another inspection

def said_against(case, word, damaged=True):
    """Another person's word against the pass, which leaves no reject in the row, and its action cannot be read any more."""
    if word == "reject":
        percent(case.api, case.base, 100)
        decide(case.other, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
        percent(case.api, case.base, 0)
    else:
        case.other.delete(case.run + "/photos/1/decision", params=dict(
            revision=1, policyRevision=case.summary["policyRevision"])).raise_for_status()
    assert json.loads(kept_actions(case.project, case.run, 1)[2])["kind"] == verdicts.DISAGREE
    assert listed(case.api, case.run)[1]["decision"] is None
    if damaged:
        set_action(case.project, case.run, 1, 2, "{")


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
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=exits.OPEN)
def test_the_count_there_follows_the_word(reviewers, monkeypatch, count, damaged):
    """A pass that a person gives after the word keeps its place in the count of that inspection, with a damaged action and
    without one: the open point of every stop (``exits.OPEN``)."""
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
    act = second_check(case)
    if taken == "before":
        act("claim").raise_for_status()
    set_action(case.project, case.run, 1, 1, "{")
    if taken == "after":
        act("claim").raise_for_status()
    refused_and_unchanged(case, lambda: act("agree", visibleMs=600), lambda: act("decide", verdict="OK", visibleMs=600),
                          lambda: act("disagree", note="긁힘이 보입니다.", visibleMs=600))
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
    assert listed(case.api, case.run)[1]["decision"] == "REVIEW" and exits.summary_count(case) == REVIEW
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


def test_one_definition_says_what_can_be_read():
    kinds = {kind for kinds in history_entries.KINDS.values() for kind in kinds}
    assert photo_history.KINDS == kinds and photo_history.BASE not in kinds
    for kind in kinds:
        body = json.dumps(dict(kind=kind, note="그대로")).encode()
        assert photo_history.action(body, 1) == dict(kind=kind, note="그대로")
        assert photo_history.action(body, 0) is None
    base = json.dumps(dict(kind="base", known=True)).encode()
    assert photo_history.action(base, 0) == dict(kind="base", known=True) and photo_history.action(base, 1) is None
    assert [name for name, body in BODIES.items() if name != "bytes" and photo_history.action(body.encode(), 1) is not None] == []
    assert photo_history.action(None, 1) is None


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
    api.patch(base, json=dict(normalLabel=None)).raise_for_status()   # no label means good here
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


R187 = pytest.mark.xfail(strict=True, raises=AssertionError, reason="R187")


@pytest.mark.parametrize("confirmed", [trends_confirmed, calibration_confirmed, evidence_confirmed])
@pytest.mark.parametrize("damaged", [False, pytest.param(True, marks=R187)])
def test_a_pass_nobody_can_read_is_confirmed_by_nobody_in_what_the_ledger_counts(reviewers, monkeypatch, damaged, confirmed):
    """As the other marks of R187: the record in the ledger is whole until a start and says what people decided."""
    case = Unread(reviewers, monkeypatch).made("newest", "off") if damaged else exits.Case(reviewers, monkeypatch).by_person()
    assert confirmed(case) == (0 if damaged else 1)
