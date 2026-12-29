"""R239: a second person's answer that nobody can read holds the pass of its photo, with the two-person check on or off.

The catalogue keeps what the second person answered. With the check on, an answer that cannot be matched with its decision leaves
the photo a re-check. Switched off, the answer was left out, and the photo was a pass although the word may have been against
it. The reading with the check off is the reading with the check on, row by row: the cases are records that earlier versions
really wrote, each with one thing in the kept answer damaged, and two made here through the routes of this version."""
from collections import Counter
from contextlib import closing
from copy import deepcopy

import pytest

from backend.api.v2 import (
    carried, decision_records, field_evidence, field_reviews, inspection_evidence, opinions, pass_stops, photo_history, record_recovery,
    review_claims, store, stored_values, verdicts,
)
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_history_entries_2026_12_24 as stories
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_earlier_records_2026_12_24 import FILES, PASS, REVIEW, corpus, inspected, is_line, photo_now, state_of
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import damage_live, key as key_of, stored
from backend.tests.test_crosscheck_join_recheck_4_2026_12_24 import write
from backend.tests.test_settled_agreement_2026_12_23 import everything_answers, plant, says  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent, second_person

OFF, ON = 0, 100
PENDING, UNMATCHED = pass_stops.SECOND_PERSON, record_recovery.UNMATCHED


def put(**changes):
    return lambda answer: dict(answer, **changes)


def without(name):
    return lambda answer: {key: value for key, value in answer.items() if key != name}


DAMAGE = {
    "nobody's name": put(who=" "),
    "no name": without("who"),
    "the first person's name": lambda answer: dict(answer, who=answer["firstReviewer"]),
    "an unknown action": put(action="maybe"),
    "another kind": put(kind="first"),
    "another source": put(source="photo"),
    "another identifier": put(id="second/x"),
    "another item": put(item="second/x"),
    "another inspection": put(run="another"),
    "another photo": put(photoId="7"),
    "the other decision": lambda answer: dict(answer, decision=dict(OK="NG", NG="OK")[answer["decision"]]),
    "another first person": put(firstReviewer="somebody"),
    "before the decision": put(at="2020-01-01T00:00:00+00:00"),
    "a time without its zone": put(at="2030-01-01T00:00:00"),
    "no time": put(at="soon"),
    "no object": lambda answer: "answer",
    "nothing": lambda answer: None,
}
# An answer without a verdict of its own that has a form no version wrote (for the records of the versions that wrote none).
FORMS = {"one more field": put(more=1), "the form of a trial inspection": put(trial=True)}


def events_of(record):
    """What the inspection holds of the photo: also of the few whose row in the ledger was lost (``record_damaged``)."""
    spec = record["inspection"]["run"]
    with closing(inspected(record)) as db:
        return photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1) or {}, spec).actions()


def with_check(state, check):
    return dict(state, secondCheckPercent=check)


def kept(record):
    """The second person's answers to the decisions of this photo, as ``opinions`` finds them."""
    row, state = record["ledger"], state_of(record)
    return list(opinions._kept(opinions._photo_events(row), row.get("runId"), row.get("rowId"), state["reviewResults"]))


def passes(action, said):
    """One pass of a person for each version and each way it came about, whose kept answer is ``action`` to a decision that
    said ``said``: ``(name, record, the key of the answer)``."""
    seen = set()
    for name in FILES:
        for record in corpus(name):
            row = record["ledger"]
            if is_line(record) or row.get("trial") or row.get("sorting") or row.get("humanVerdict") != "OK" or row["verdict"] != PASS:
                continue
            for _, event, answer, key, _ in kept(record):
                told = name, "; ".join(record["told"])
                if (answer["action"], event["verdict"]) == (action, said) and told not in seen:
                    seen.add(told)
                    yield name, record, key


DISAGREED = list(passes("disagree", "OK"))   # beside the history alone, as the versions before 2026-12-20 kept it
AGREED = list(passes("agree", "NG"))         # and then the first person says good


def damaged(record, key, how):
    state = deepcopy(state_of(record))
    state["reviewResults"][key] = how(state["reviewResults"][key])
    return state


def reading(record, state):
    """What the record of the ledger says, everywhere it is read: its verdict, the reason, and whether it is asked again."""
    row = deepcopy(record["ledger"])
    return (decision_records.show_verdict(deepcopy(row), state)["verdict"], decision_records.pass_held(row, state),
            decision_records.needs_second_check(row, state))


# ------------------------------------------------------------------ the rows of the table, on records of the earlier versions

def test_the_corpus_has_both_columns():
    assert DISAGREED and AGREED
    assert "2026-12-17-released" in {name for name, *_ in DISAGREED} & {name for name, *_ in AGREED}


def settled(record):
    """A manager ended the dispute since. Where two people stand behind the pass it is one with the check on as well; the rows of
    one version do not say that they do (``test_second_reject_holds``), and wait then."""
    return any(entry.get("event") == "settlement" for entry in record["ledger"]["overrideHistory"])


def entered(record, key):
    """Did the version write the different opinion into the history as well, in whatever form (the first ones as an undo)? It is
    read there, and what its author said is known."""
    who = state_of(record)["reviewResults"][key]["who"]
    return any(entry["actor"] == who for entry in record["ledger"]["overrideHistory"][int(key.rpartition("/")[2]):])


@pytest.mark.parametrize("how", DAMAGE)
def test_a_disagreement_with_a_pass_that_nobody_can_read(how):
    found, passed = Counter(), 0
    for name, record, key in DISAGREED:
        state = damaged(record, key, DAMAGE[how])
        off, on = (reading(record, with_check(state, check)) for check in (OFF, ON))
        assert off == on, (name, record["told"])
        if settled(record):
            assert off == reading(record, with_check(state_of(record), ON)), (name, record["told"])
            passed += off == (PASS, None, False)
            continue
        assert off[0] == REVIEW and off[2], (name, record["told"])
        found[off[1][0]] += 1
    assert passed and found[UNMATCHED] and not found.keys() - {UNMATCHED, PENDING, verdicts.CONFLICT}


@pytest.mark.parametrize("how", FORMS)
def test_a_disagreement_in_a_form_that_no_version_wrote(how):
    asked = 0
    for name, record, key in DISAGREED:
        if "verdict" in state_of(record)["reviewResults"][key] or entered(record, key):
            continue
        state = damaged(record, key, FORMS[how])
        off, on = (reading(record, with_check(state, check)) for check in (OFF, ON))
        assert off == on == (REVIEW, [PENDING], True), (name, record["told"])
        asked += 1
    assert asked


@pytest.mark.parametrize("how", DAMAGE)
def test_an_agreement_with_a_reject_that_nobody_can_read(how):
    """The first person took their own reject back and says good: somebody stood behind that reject, or may have."""
    for name, record, key in AGREED:
        state = damaged(record, key, DAMAGE[how])
        off, on = (reading(record, with_check(state, check)) for check in (OFF, ON))
        assert off == on == (REVIEW, [PENDING], True), (name, record["told"])


@pytest.mark.parametrize("how", FORMS)
def test_an_agreement_with_a_reject_in_a_form_that_no_version_wrote(how):
    asked = 0
    for name, record, key in AGREED:
        if "verdict" in state_of(record)["reviewResults"][key]:
            continue
        state = damaged(record, key, FORMS[how])
        off, on = (reading(record, with_check(state, check)) for check in (OFF, ON))
        assert off == on == (REVIEW, [PENDING], True), (name, record["told"])
        asked += 1
    assert asked


@pytest.mark.parametrize("column", (DISAGREED, AGREED), ids=("disagreed", "agreed"))
def test_every_other_question_about_the_record_says_the_same(column):
    """Evidence for automatic passes, the same picture elsewhere, the photos that wait."""
    counted = 0
    for name, record, key in column:
        row = deepcopy(record["ledger"])
        for how in DAMAGE.values():
            off, on = (with_check(damaged(record, key, how), check) for check in (OFF, ON))
            assert key.split("/")[2] in review_claims.answered_photos(off)
            assert decision_records.unmatched(row, off) == decision_records.unmatched(row, on), name
            if field_evidence.countable(assignment := field_evidence.assigned(row)) and not settled(record):
                assert field_reviews._check(row, off) == field_reviews._check(row, on) == (assignment["key"], None), name
                counted += 1
    assert counted


# ------------------------------------------------------------------ and nothing else changes

def test_every_answer_of_the_corpus_is_read_and_no_photo_changes():
    """2,398 answers against passing, all accepted: no photo of the corpus has an answer that says nothing."""
    against = Counter()
    for name in FILES:
        for record in corpus(name):
            if is_line(record):
                continue
            row, state = record["ledger"], state_of(record)
            run, trial, events = row["decisionId"].rpartition("-")[0], record["inspection"]["run"].get("trial"), events_of(record)
            assert not list(opinions._unclear(events, run, 1, state, trial)), name
            for check in (state["secondCheckPercent"], OFF, ON):
                assert decision_records.unclear_answer(row, with_check(state, check)) is None, name
            for _, event, answer, _, _ in opinions._kept(events, run, 1, state["reviewResults"]):
                if (event["verdict"], answer["action"]) in (("NG", "agree"), ("OK", "disagree")):
                    against[answer["action"]] += record["count"]
    assert against == dict(agree=1034, disagree=1364) and sum(against.values()) == 2398


def test_an_agreement_about_a_real_trial_is_known():
    """In the form that the versions until 2026-12-19 gave it. It proves nothing toward a pass, and a trial hands none out."""
    asked = 0
    for name, record, key in AGREED:
        if state_of(record)["reviewResults"][key].keys() != review_claims.EARLIER_ANSWERS[1]:
            continue
        state = with_check(damaged(record, key, FORMS["the form of a trial inspection"]), OFF)
        assert decision_records.unclear_answer(dict(record["ledger"], trial=True), state) is None, name
        assert decision_records.unclear_answer(record["ledger"], state) == PENDING, name
        state["reviewResults"][key]["who"] = " "
        assert decision_records.unclear_answer(dict(record["ledger"], trial=True), state) == PENDING, name
        asked += 1
    assert asked


def test_with_the_check_on_nothing_new_is_asked(monkeypatch):
    """The check that is on asks itself: the new question is none of its conditions, for every damaged row as well."""
    cases = [(record, with_check(damaged(record, key, how), ON)) for _, record, key in DISAGREED + AGREED for how in DAMAGE.values()]
    before = [reading(record, state) for record, state in cases]
    monkeypatch.setattr(decision_records, "unclear_answer", lambda row, state: None)
    assert before == [reading(record, state) for record, state in cases]


# ------------------------------------------------------------------ made here

MADE = {
    "an agreement with the pass": (("OK", "OK"), UNMATCHED),
    "an agreement with a reject, then the first person says good": (("NG", "NG", "OK"), PENDING),
}


@pytest.fixture(params=MADE)
def case(request, reviewers, monkeypatch):  # noqa: F811
    """The answer is damaged while the check is on. (``case.says``: what the photo is held for.)"""
    said, reason = MADE[request.param]
    case = exits.Case(reviewers, monkeypatch)
    percent(case.api, case.base, ON)
    case.run = exits.upload(case.api, case.base, ["part.png"])
    case.summary = exits.terminal(case.api, case.run)
    stand.decide(case.api, case.run, case.summary, 1, said[0], 0, visibleMs=600).raise_for_status()
    second_person(case.other, case.base, case.run, said[1])
    if said[2:]:
        stand.decide(case.api, case.run, case.summary, 1, said[2], 1, override=True, visibleMs=600).raise_for_status()
    with store.transaction(case.project) as state:
        key, = state["reviewResults"]
        state["reviewResults"][key]["who"] = " "
    case.says, case.state, case.expected = reason, request.param, (REVIEW, REVIEW, None)
    monkeypatch.setitem(exits.ITS_OWN_REASON, case.state, reason)
    return case


def photo(case, person=None):
    row, = (person or case.api).get(case.run + "/photos").raise_for_status().json()["items"]
    return row


def test_every_exit_and_every_count_says_the_same_after_the_check_is_switched_off(case):
    on = {exit.__name__: exit(case)[0] for exit in (exits.decision_list, exits.search, exits.exported, exits.decision_file)}
    percent(case.api, case.base, OFF)
    off = {exit.__name__: exit(case)[0] for exit in (exits.decision_list, exits.search, exits.exported, exits.decision_file)}
    assert on == off == dict.fromkeys(on, REVIEW)
    assert {exit.__name__: exit(case) for exit in exits.HANDING_OUT} == {exit.__name__: REVIEW for exit in exits.HANDING_OUT}
    assert {count.__name__: count(case) for count in exits.COUNTS} == {count.__name__: REVIEW for count in exits.COUNTS}
    assert exits.today(case.api, case.base) == dict(inspected=1, passed=0, failed=0, waiting=1)
    row = photo(case)
    assert row["decision"] == "REVIEW" and row["reasonCode"] == case.says and row["settledPassAsks"] is True


def asked(person, case):
    return [row.get("reason") for row in person.get(case.base + "/review").raise_for_status().json()["items"]
            if str(row["id"]).endswith(case.id) and row["kind"] == "inspection"]


def test_it_ends_with_a_new_decision_and_a_second_person_who_says_good(case):
    """As with the check on: one more good of one person is not enough, a second person's is."""
    percent(case.api, case.base, OFF)
    assert asked(case.other, case) == [case.says]
    assert asked(case.api, case) == ([case.says] if case.says == UNMATCHED else [])
    revision = photo(case)["decisionRevision"]
    if case.says == UNMATCHED:
        stand.decide(case.api, case.run, case.summary, 1, "OK", revision, visibleMs=600).raise_for_status()
        assert photo(case)["decision"] == "REVIEW" and exits.summary_count(case) == REVIEW
        assert asked(case.other, case) == [PENDING] and asked(case.api, case) == []
        revision += 1
    stand.decide(case.other, case.run, case.summary, 1, "OK", revision, visibleMs=600).raise_for_status()
    assert photo(case)["decision"] == "OK" and exits.summary_count(case) == PASS and exits.day_count(case) == PASS
    assert asked(case.other, case) == asked(case.api, case) == []


def test_the_same_picture_elsewhere_is_told_the_same(case):
    run, _, pid = case.id.rpartition("-")

    def waits():
        with decision_records.connection(store.v2_dir(case.project)) as db:
            state = store.metadata(case.project)[0]
            pixels = db.execute("select pixels from mes.photo_decisions where run=? and pid=?", (run, pid)).fetchone()[0]
            word = carried.standing(db, pixels, None, trial=False, sorting=False, state=state, catalogue=state)
            return carried.unconfirmed(db, state, run, pid), word["kind"], bool(word.get("waiting"))

    on = waits()
    percent(case.api, case.base, OFF)
    assert waits() == on == (True, "conflict", True)


# ------------------------------------------------------------------ how far it reaches, and records of another form

@pytest.mark.parametrize("check", (OFF, ON))
def test_an_agreement_that_matches_its_decision_is_a_pass_with_one_confirmed_good(plant, check):  # noqa: F811
    """The other side of the rule: the second person's kept answer names the first person of the history."""
    stories.counts_as_evidence(plant)
    percent(plant.manager, plant.base, ON)
    run = stories.inspected(plant, ("first", "OK"), ("second", "OK"))
    answer, = store.metadata(plant.project)[0]["reviewResults"].values()
    assert (answer["action"], answer["firstReviewer"]) == ("agree", stored(plant.project, key_of(run))["overrideHistory"][-1]["actor"])
    percent(plant.manager, plant.base, check)
    assert stories.seen(plant, run)[3:] == stories.ALONE[0]
    assert stories.confirmed(plant, run) == 1


def answers_and_holds(plant, run, good):
    """With the check off and on: every list answers, the damaged photo is a re-check, and the one beside it is still a pass."""
    for check in (OFF, ON, OFF):
        percent(plant.manager, plant.base, check)
        assert everything_answers(plant, summed=False) == check
        said = [plant.manager.get(one + "/photos").raise_for_status().json()["items"][0]["decision"] for one in (run, good)]
        assert said == ["REVIEW", "OK"], (check, said)


def two_answered(plant):
    percent(plant.manager, plant.base, ON)
    return [stories.inspected(plant, ("first", "OK"), ("second", "OK")) for _ in range(2)]


def in_the_work_list(plant, run):
    return [row for row in plant.second.get(plant.base + "/review").raise_for_status().json()["items"] if str(row["id"]).endswith(key_of(run))]


def test_a_row_that_only_sqlite_can_read_stops_no_list(plant):  # noqa: F811
    """A trailing comma, in the row of a photo with a second person's answer: the work list read the whole record as JSON and
    failed for the project. The photo is a re-check for whoever asks first; that starts the comparison, which writes the row
    again from the inspection, where both people's words are whole."""
    run, good = two_answered(plant)
    percent(plant.manager, plant.base, OFF)
    damage_live(plant.project, key_of(run))
    first = plant.manager.get(run + "/photos").raise_for_status().json()["items"][0]
    assert (first["decision"], first["handoutStop"]["code"]) == ("REVIEW", "record_behind")
    assert everything_answers(plant) == OFF
    assert [stories.seen(plant, one)[3:5] for one in (run, good)] == [(PASS, "OK")] * 2


def test_a_history_that_is_a_number_stops_no_reading(plant):  # noqa: F811
    """In the record of a photo with a second person's answer. Nobody can read such a history: the photo waits for a person."""
    run, good = two_answered(plant)
    row = dict(stored(plant.project, key_of(run)), overrideHistory=7)
    write(plant.project, run, row)
    state = with_check(store.metadata(plant.project)[0], OFF)
    assert not decision_records.reject_agreed(row, state) and decision_records.show_verdict(dict(row), state)["verdict"] == REVIEW
    answers_and_holds(plant, run, good)
    assert in_the_work_list(plant, run) and not in_the_work_list(plant, good)


# ------------------------------------------------------------------ one damaged value takes the work list from nobody (R296)

ODD_VALUES = [dict(regionDecisions=7), dict(regionDecisions="text"), dict(name=7), dict(name=["part.png"]), dict(name={}, regionDecisions=7)]
ONE_STORY = {
    "an agreed reject, passed again": (("first", "NG"), ("second", "NG")),
    "two people passed it": (("first", "OK"), ("second", "OK")),
    "nobody has said anything": (),
}


@pytest.mark.parametrize("story", ONE_STORY)
def test_one_odd_value_takes_the_work_list_from_nobody(plant, story):  # noqa: F811
    percent(plant.manager, plant.base, ON)
    run, good = stories.inspected(plant, *ONE_STORY[story]), stories.inspected(plant, ("first", "OK"), ("second", "OK"))
    if "again" in story:
        says(plant.first, run, "OK", override=True).raise_for_status()
    whole = stored(plant.project, key_of(run))
    for odd in ODD_VALUES:
        write(plant.project, run, dict(whole, **odd))
        for check in (OFF, ON):
            percent(plant.manager, plant.base, check)
            for person in (plant.manager, plant.first, plant.second):
                for path in ("/review", "/review?summary=true"):
                    answer = person.get(plant.base + path)
                    assert answer.status_code == 200, (odd, check, path, answer.text)
            row, = in_the_work_list(plant, run)
            assert row.get("photoName") == (None if "name" in odd else whole["name"]), (odd, check, row)
            said = [plant.manager.get(one + "/photos").raise_for_status().json()["items"][0] for one in (run, good)]
            assert [one["decision"] or one["verdict"] for one in said] == ["REVIEW", "OK"], (odd, check)
            if ONE_STORY[story]:
                assert row["reason"] == said[0]["reasonCode"] == UNMATCHED, (odd, check, row)
            assert not in_the_work_list(plant, good)


@pytest.mark.parametrize("check", (OFF, ON))
@pytest.mark.parametrize("odd, reason", [(dict(regionDecisions=7), UNMATCHED), (dict(policy="damaged"), stored_values.UNREADABLE)],
                         ids=["in its history", "elsewhere in the record"])
def test_a_pass_whose_record_cannot_be_read_is_decided_anew_where_it_waits(plant, odd, reason, check):  # noqa: F811
    """R408. The page of the photo offers the decision that the work list asks for, and the server takes it. A record that
    cannot be read had been named before the record that cannot be matched, and the page left the photo without buttons."""
    run, good = two_answered(plant)
    percent(plant.manager, plant.base, check)
    write(plant.project, run, dict(stored(plant.project, key_of(run)), **odd))
    waits, sound = (plant.manager.get(one + "/photos").raise_for_status().json()["items"][0] for one in (run, good))
    assert (waits["decision"], waits["reasonCode"], waits.get("settledPassAsks")) == ("REVIEW", reason, True)
    assert sound["decision"] == "OK" and not sound.get("settledPassAsks")
    assert [row["reason"] for row in in_the_work_list(plant, run)] == [reason] * (reason == UNMATCHED)
    says(plant.first, run, "NG").raise_for_status()
    now = plant.first.get(run + "/photos").raise_for_status().json()["items"][0]
    assert now["decision"] == "NG" and stored(plant.project, key_of(run))["verdict"] == "불합격"
    assert not in_the_work_list(plant, run) and not in_the_work_list(plant, good)


# ------------------------------------------------------------------ an answer about a decision that the history does not have (R297)

def elsewhere(record, key, number=90):
    """The same answer under a number that the history of its photo does not have."""
    state = deepcopy(state_of(record))
    moved = f"{key.rpartition('/')[0]}/{number}"
    state["reviewResults"][moved] = dict(state["reviewResults"].pop(key), id=moved, item=moved)
    return state


def test_an_answer_about_a_decision_that_is_not_there_holds_as_with_the_check_on():
    """Whatever it says, also an agreement with a pass, and whether its time can be read or not."""
    found = Counter()
    for action, said in (("disagree", "OK"), ("agree", "NG"), ("agree", "OK")):
        for name, record, key in passes(action, said):
            for how in (lambda answer: answer, DAMAGE["no time"], DAMAGE["no object"], DAMAGE["a time without its zone"]):
                state = elsewhere(record, key)
                state["reviewResults"] = {one: how(answer) if one.endswith("/90") else answer for one, answer in state["reviewResults"].items()}
                off, on = (reading(record, with_check(state, check)) for check in (OFF, ON))
                assert off == on, (name, record["told"], off, on)
            found[action, said, off[0]] += 1
    assert found["disagree", "OK", REVIEW] and found["agree", "NG", REVIEW] and found["agree", "OK", REVIEW], found


def test_the_photos_of_the_corpus_with_such_an_answer():
    """142 of them, and none is a pass, with the check off or on: nothing changes for a record that a version wrote."""
    counted = 0
    for name in FILES:
        for record in corpus(name):
            row, state = record["ledger"], state_of(record)
            run, _, pid = row["decisionId"].rpartition("-")
            if is_line(record) or not (keys := review_claims.answers_about(state, run, pid)):
                continue
            known = {key for *_, key, _ in opinions._kept(opinions._photo_events(row), run, pid, state["reviewResults"])}
            if set(keys) - known:
                counted += record["count"]
                assert all(photo_now(dict(record, check=check))[0] != PASS for check in (OFF, ON)), (name, record["told"])
    assert counted == 142


@pytest.mark.parametrize("answer", ("agree", "disagree"))
def test_such_an_answer_holds_everywhere_and_ends_with_two_goods(plant, answer):  # noqa: F811
    percent(plant.manager, plant.base, ON)
    run, good = two_answered(plant)
    with store.transaction(plant.project) as state:
        key, = (one for one in state["reviewResults"] if key_of(run) in one)
        moved = f"{key.rpartition('/')[0]}/90"
        state["reviewResults"][moved] = dict(state["reviewResults"].pop(key), id=moved, item=moved, action=answer)
    answers_and_holds(plant, run, good)
    percent(plant.manager, plant.base, OFF)
    row, = plant.manager.get(run + "/photos").raise_for_status().json()["items"]
    assert row["reasonCode"] == PENDING and in_the_work_list(plant, run) and not in_the_work_list(plant, good)
    assert plant.manager.get(run).raise_for_status().json()["counts"].get("OK", 0) == 0
    says(plant.second, run, "OK").raise_for_status()
    row, = plant.manager.get(run + "/photos").raise_for_status().json()["items"]
    assert row["decision"] == "REVIEW"   # one good after it, as with every answer that nobody can match
    says(plant.first, run, "OK").raise_for_status()
    row, = plant.manager.get(run + "/photos").raise_for_status().json()["items"]
    assert row["decision"] == "OK" and not in_the_work_list(plant, run)


def test_a_store_of_answers_is_sorted_by_photo_once_and_again_when_it_grows():
    state = dict(reviewResults={"second/inspection/a-b-1/1": {}, "second/photo/1/1": {}, "second/inspection/a-b-12/2": 7})
    assert review_claims.answers_about(state, "a-b", 1) == ["second/inspection/a-b-1/1"]
    assert review_claims.answered_photos(state) == ["a-b-1", "a-b-12"] and review_claims.answers_about(state, "a", 1) == ()
    state["reviewResults"]["second/inspection/a-b-1/3"] = None
    assert review_claims.answers_about(state, "a-b", 1) == ["second/inspection/a-b-1/1", "second/inspection/a-b-1/3"]
    for odd in ({}, None, dict(reviewResults=None), dict(reviewResults=[1]), dict(reviewResults={})):
        assert review_claims.answered_photos(odd) == [] and review_claims.answers_about(odd, "a-b", 1) == ()
