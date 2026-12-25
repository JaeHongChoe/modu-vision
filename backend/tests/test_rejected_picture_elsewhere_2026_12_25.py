"""R220 for the same picture wherever it is: while the reject of a second person counts on a photo, no photo of that picture is
a pass, whoever gave it. The first person rejects X, the second agrees, the first changes their mind: X is a re-check, and its
row in the ledger's index says the first person's good alone (``carried.second_rejects`` asks the question X's own verdict asks)."""
import json
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records, verdicts
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import stand_in, stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_earlier_records_2026_12_24 import FILES, PASS, REVIEW, corpus, is_line, state_of
from backend.tests.test_join_fixes_2026_12_23 import third_manager
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_settlement_2026_12_20 import settle
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent, second_person

NG, OK = "NG", "OK"


@pytest.fixture
def people(reviewers, team, monkeypatch):  # noqa: F811
    api, other, base, project = reviewers
    third = third_manager(team[0], api, base)
    try:
        yield SimpleNamespace(first=api, second=other, third=third, base=base, project=project, monkeypatch=monkeypatch,
                              case=exits.Case(reviewers, monkeypatch))
    finally:
        third.close()


def shows(people, run):
    return people.first.get(run + "/photos").raise_for_status().json()["items"][0]


def says(people, who, run, word):
    revision = shows(people, run)["decisionRevision"]
    person = getattr(people, who)
    stand.decide(person, run, person.get(run).raise_for_status().json(), 1, word, revision, override=True,
                 visibleMs=600).raise_for_status()
    assert carried.idle(30)


def picture(people):
    """Another inspection of the same picture."""
    run = exits.upload(people.first, people.base, ["part.png"])
    exits.terminal(people.first, run)
    return run


def rejected_by_the_second(people, run=None):
    percent(people.first, people.base, 100)
    run = run or picture(people)
    says(people, "first", run, NG)
    second_person(people.second, people.base, run, NG)
    says(people, "first", run, OK)
    return run


def verdict(people, run):
    """The photo, its record, the results file and what is handed out."""
    case = people.case
    case.run, case.summary = run, people.first.get(run).raise_for_status().json()
    row = shows(people, run)
    record, = [row for row in people.first.get(people.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
               if row["decisionId"] == run_id(run) + "-1"]
    word = {OK: PASS, "REVIEW": REVIEW, None: exits.WORDS[row["verdict"]]}[row["decision"]]
    if row["needsReview"]:
        word = REVIEW
    said = {word, record["verdict"], exits.sorted_folder(case), exits.live_folder(case)}
    assert len(said) == 1, (word, record["verdict"])
    return word, row.get("reasonCode") if word == REVIEW else None


def model_passes(people):
    stand._STORED_EVALUATION_PASSES["on"] = True
    stand_in(people.monkeypatch, exits.model_pass)


# ------------------------------------------------------------------ the four rows of the examiner

@pytest.mark.parametrize("who", ("first", "second"))
def test_a_persons_pass_of_the_same_picture_with_the_check_off(people, who):
    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    y = picture(people)
    says(people, who, y, OK)
    assert verdict(people, x)[0] == REVIEW
    assert verdict(people, y) == (REVIEW, verdicts.CONFLICT)


def test_the_models_pass_of_the_same_picture(people):
    rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    model_passes(people)
    assert verdict(people, picture(people))[0] == REVIEW


def test_a_pass_of_two_people_with_the_check_on(people):
    rejected_by_the_second(people)
    y = picture(people)
    says(people, "first", y, OK)
    second_person(people.third, people.base, y, OK)
    assert verdict(people, y) == (REVIEW, verdicts.CONFLICT)


# ------------------------------------------------------------------ the other side, and the end

@pytest.mark.parametrize("check", (0, 100))
def test_a_pass_that_only_waits_for_its_second_person_holds_nothing_more(people, check):
    percent(people.first, people.base, 100)
    says(people, "first", picture(people), OK)
    y = picture(people)
    says(people, "first", y, OK)
    second_person(people.third, people.base, y, OK)
    percent(people.first, people.base, check)
    assert verdict(people, y) == (PASS, None)


def test_a_model_pass_from_before_is_held_and_given_back(people):
    """The pass was there first. It follows X at every step, and is one again when a third person settles X."""
    model_passes(people)
    y = picture(people)
    assert verdict(people, y) == (PASS, None)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(people.monkeypatch, exits.held_pass)
    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    stand._STORED_EVALUATION_PASSES["on"] = True
    assert verdict(people, y) == (REVIEW, verdicts.CONFLICT)
    settle(people.third, x, people.third.get(x).json(), OK, shows(people, x)["decisionRevision"]).raise_for_status()
    assert carried.idle(30)
    assert verdict(people, x)[0] == PASS and verdict(people, y) == (PASS, None)


@pytest.mark.parametrize("ending", ("a third person settles", "the second person says good", "a third person says good"))
def test_a_persons_pass_follows_the_end(people, ending):
    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    y = picture(people)
    says(people, "first", y, OK)
    assert verdict(people, y) == (REVIEW, verdicts.CONFLICT)
    if ending == "a third person settles":
        settle(people.third, x, people.third.get(x).json(), OK, shows(people, x)["decisionRevision"]).raise_for_status()
        assert carried.idle(30)
    else:
        says(people, ending.split()[1] if "second" in ending else "third", x, OK)
    assert verdict(people, x)[0] == PASS and verdict(people, y) == (PASS, None)


def test_a_deleted_inspection_says_what_it_said(people):
    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    y = picture(people)
    says(people, "first", y, OK)
    people.first.post(x + "/archive").raise_for_status()
    people.first.delete(x).raise_for_status()
    assert verdict(people, y) == (REVIEW, carried.DELETED_REJECT)


def test_a_line_record_of_the_same_picture(people):
    """From an inspection to the line. (The other way there is nothing: a second person's word on a line record is an entry
    of its own history, and no answer beside it.)"""
    from backend.tests.test_line_dispute_2026_12_24 import Line

    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    line = Line(SimpleNamespace(manager=people.first, first=people.first, second=people.second, base=people.base,
                                project=people.project, monkeypatch=people.monkeypatch))
    line.tell(("first", OK))

    def record():
        row, = [row for row in people.first.get(people.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
                if row["decisionId"] == line.id]
        return row["verdict"], row["reasons"][:1]

    assert record() == (REVIEW, [verdicts.CONFLICT])
    says(people, "second", x, OK)
    assert record()[0] == PASS


# ------------------------------------------------------------------ the earlier records

@pytest.mark.parametrize("check", ("as it was then", 0, 100))
def test_the_pictures_of_the_corpus_that_hold_a_pass_elsewhere(check, tmp_path):
    """Each photo of an earlier version as X, and a photo of the same picture that people passed: it is held where X itself is
    held for the reject of its second person, 84 of them, and by no other photo whose people said good."""
    held = 0
    with decision_records.preview_connection(tmp_path) as db:
        for name in FILES:
            for record in corpus(name):
                row = record["ledger"]
                if is_line(record) or row.get("humanVerdict") != OK or row.get("trial") or row.get("sorting"):
                    continue
                state = state_of(record) if check == "as it was then" else dict(state_of(record), secondCheckPercent=check)
                run, _, pid = row["decisionId"].rpartition("-")
                db.execute("delete from mes.photo_decisions")
                db.execute("delete from mes.decisions")
                db.execute("insert into mes.photo_decisions values(?,?,'picture','part.png','OK',1,0,0,null)", (run, int(pid)))
                db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (row["decisionId"], row["time"], json.dumps(row)))
                word, tried = (carried.standing(db, "picture", None, trial=trial, sorting=False, catalogue=state) for trial in (False, True))
                assert verdicts.against_pass(tried) == verdicts.against_pass(word)   # a trial inspection hears it too, as any reject
                if verdicts.against_pass(word):
                    assert decision_records.reject_agreed(row, state), (name, record["told"])
                    held += record["count"]
    assert held == 84
