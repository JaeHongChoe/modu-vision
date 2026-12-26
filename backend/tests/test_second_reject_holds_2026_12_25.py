"""R220: no photo is a pass while a defect opinion counts, with the two-person check on or off (``verdicts`` rule 12).

A second person who agrees with a reject holds that defect opinion too, and the catalogue alone keeps it. When the first
person then changes their mind the photo waits for its second person, as long as the check is on. Switched off, it was a pass
at every exit, on one good against one reject. The cases are the records that earlier versions really wrote, and one made here
through the routes of this version."""
import json
from collections import Counter
from contextlib import closing

import pytest

from backend.api.v2 import decision_records, field_reviews, inspection_evidence, opinions, photo_history, store, verdicts
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_answer_of_the_model_2026_12_25 import counted
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_earlier_records_2026_12_24 import FILES, PASS, REVIEW, corpus, inspected, is_line, photo_now, state_of
from backend.tests.test_settled_agreement_2026_12_23 import inspected as inspected_by, plant, says  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent, second_person

THEN, OFF, ON = "as it was then", 0, 100


def with_check(record, check):
    return record if check == THEN else dict(record, check=check)


def inspection_says(record):
    """Does a defect opinion count, by what the inspection and the catalogue hold?"""
    spec = record["inspection"]["run"]
    with closing(inspected(record)) as db:
        history = photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1) or {}, spec)
        run = record["ledger"]["decisionId"].rpartition("-")[0]
        events = opinions.with_agreements(history.actions(), run, 1, state_of(record), spec.get("trial"))
    return opinions.read(opinions.from_fold(events)).defect_counts


def ledger_says(record):
    return opinions.defect_opinion_stands(record["ledger"], state_of(record))


# ------------------------------------------------------------------ the records of the earlier versions

@pytest.mark.parametrize("check", (THEN, OFF, ON))
@pytest.mark.parametrize("name", FILES)
def test_no_photo_of_the_corpus_is_a_pass_while_a_defect_opinion_counts(name, check):
    found = Counter()
    for record in corpus(name):
        if not is_line(record) and photo_now(now := with_check(record, check))[0] == PASS and inspection_says(now):
            found["; ".join(record["told"])] += record["count"]
    assert not found


def test_the_history_that_was_a_pass_with_the_check_off():
    """In fourteen versions: first rejects, second agrees with that, first takes their own reject back and says good."""
    found, told = Counter(), Counter()
    for name in FILES:
        for record in corpus(name):
            off = with_check(record, OFF)
            if is_line(record) or not decision_records.reject_agreed(record["ledger"], state_of(off)):
                continue
            assert inspection_says(record) and record["check"], name
            assert [photo_now(with_check(record, check))[0] for check in (THEN, OFF, ON)] == [REVIEW] * 3, name
            assert decision_records.pass_held(record["ledger"], state_of(off)) == [verdicts.CONFLICT]
            found[name] += record["count"]
            told["; ".join(record["told"])] += record["count"]
    assert set(found.values()) == {6} and len(found) == 14
    # (The two names of one answer: the later versions ask the second person for a verdict of their own, not for a yes or no.)
    assert told == {"first NG; second agree; first OK": 48, "first NG; second disagree; first OK": 36}


# What the version of 2026-12-22 that brought the settlement left out of its ledger rows: how a statement was made and what
# it says of the part (``via``, ``opinion``), and what an undo took back. Its inspections hold all of it.
SHORT_ROWS = {
    "first NG; second OK; manager settle": 15,                                                # rule 2: second and the manager
    "first NG; second OK; manager settle; manager undo; manager settle": 9,                  # the same two
    "first OK; second NG; (manager settle-NG refused); first OK; manager settle": 9,         # first and the manager
    "first NG; second undo; third OK; manager settle": 9,                                    # third and the manager
    "repeats another; second OK; (the original: first undo); second OK": 8,                  # rule 5: nobody rejected
}


def test_a_ledger_row_that_leaves_out_what_was_said_reads_as_a_defect_opinion_that_nobody_holds():
    """Fifty passes of that one version are right by the written rules, and its rows cannot show it: read alone they say that a
    defect opinion counts. That is the safe side, and it is no word of a person: whoever names a reason to somebody
    asks the inspection."""
    found = Counter()
    for name in FILES:
        for record in corpus(name):
            if not is_line(record) and photo_now(record)[0] == PASS and ledger_says(record):
                assert name == "2026-12-22-settlement" and not record["check"] and not inspection_says(record)
                assert not decision_records.reject_agreed(record["ledger"], state_of(record))
                found["; ".join(record["told"])] += record["count"]
    assert found == SHORT_ROWS


# ------------------------------------------------------------------ one made here

@pytest.fixture
def case(reviewers, monkeypatch):  # noqa: F811
    """The first person rejects, the second agrees with that, the first changes their mind; then the check is switched off."""
    case = exits.Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.run = exits.upload(case.api, case.base, ["part.png"])
    case.summary = exits.terminal(case.api, case.run)
    stand.decide(case.api, case.run, case.summary, 1, "NG", 0).raise_for_status()
    second_person(case.other, case.base, case.run, "NG")
    stand.decide(case.api, case.run, case.summary, 1, "OK", 1, override=True, visibleMs=600).raise_for_status()
    case.state, case.expected = "a second person's reject counts", (REVIEW, REVIEW, None)
    monkeypatch.setitem(exits.ITS_OWN_REASON, case.state, verdicts.CONFLICT)
    percent(case.api, case.base, 0)
    return case


LEDGER = (exits.decision_list, exits.search, exits.exported, exits.decision_file, exits.assistant_records)
PHOTO = (exits.photo_list, exits.photo_rows, exits.inspection_file, exits.report, exits.assistant_photos)


def test_every_exit_holds_it_and_says_why(case, monkeypatch):
    """The record gives the reason as its own, the photo as what stops its pass."""
    assert {exit.__name__: exit(case) for exit in LEDGER} == {exit.__name__: (REVIEW, None) for exit in LEDGER}
    case.expected = (REVIEW, REVIEW, verdicts.CONFLICT)
    monkeypatch.delitem(exits.ITS_OWN_REASON, case.state)
    assert {exit.__name__: exit(case) for exit in PHOTO} == {exit.__name__: (REVIEW, verdicts.CONFLICT) for exit in PHOTO}
    assert {exit.__name__: exit(case) for exit in exits.HANDING_OUT} == {exit.__name__: REVIEW for exit in exits.HANDING_OUT}


@pytest.mark.parametrize("count", exits.COUNTS)
def test_every_count_and_filter_holds_it(count, case):
    assert count(case) == REVIEW


def test_the_totals_of_the_day_hold_it(case):
    assert exits.today(case.api, case.base) == dict(inspected=1, passed=0, failed=0, waiting=1)


def asked(person, case):
    return [(row["kind"], row["reason"]) for row in person.get(case.base + "/review").raise_for_status().json()["items"]
            if str(row["id"]).endswith(case.id)]


def test_it_waits_for_somebody_else_than_the_one_whose_good_it_is(case):
    assert asked(case.other, case) == [("inspection", verdicts.CONFLICT)] and asked(case.api, case) == []


def test_it_ends_when_the_second_person_says_good_and_not_when_the_first_says_it_again(case):
    def says(person, revision):
        row, = person.get(case.run + "/photos").raise_for_status().json()["items"]
        assert row["settledPassAsks"] is True and row["decisionRevision"] == revision
        stand.decide(person, case.run, case.summary, 1, "OK", revision, visibleMs=600).raise_for_status()
        row, = person.get(case.run + "/photos").raise_for_status().json()["items"]
        return row["decision"]

    assert says(case.api, 2) == "REVIEW"
    assert says(case.other, 3) == "OK"
    assert exits.summary_count(case) == PASS and asked(case.other, case) == []


def test_it_is_no_evidence_for_automatic_passes(plant):  # noqa: F811
    """A verified good needs a good that counts: with the check on nothing is counted of it, and nothing is with the check off."""
    percent(plant.manager, plant.base, 100)
    run = inspected_by(plant, ("first", "NG"))
    second_person(plant.second, plant.base, run, "NG")
    says(plant.first, run, "OK", override=True).raise_for_status()
    identifier = run_id(run) + "-1"

    def kept(*, first_time=False):
        state = store.metadata(plant.project)[0]
        with decision_records.connection(plant.directory) as db:
            if first_time:   # as a version left it that counted this record with the check off
                db.execute("delete from mes.field_checks")
                db.execute("update mes.field_review_state set version='off'")
                db.commit()
            field_reviews.ensure_current(db, plant.project, state)
            db.commit()
            row = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
            assert row["verdict"] == PASS and decision_records.needs_second_check(row, state)
            waits = db.execute("select agreed_at from mes.field_checks where check_id=?", (identifier,)).fetchall()
        return waits, counted(plant.project, row)["confirmedGood"]

    assert kept() == ([(None,)], 0)
    percent(plant.manager, plant.base, 0)
    assert kept() == ([(None,)], 0) == kept(first_time=True)
    says(plant.second, run, "OK").raise_for_status()
    row, = plant.manager.get(run + "/photos").raise_for_status().json()["items"]
    assert row["decision"] == "OK"
