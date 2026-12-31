"""R220 for the same picture wherever it is: while the reject of a second person counts on a photo, no photo of that picture is
a pass, whoever gave it. The first person rejects X, the second agrees, the first changes their mind: X is a re-check, and its
row in the ledger's index says the first person's good alone (``carried.second_rejects`` asks the question X's own verdict asks)."""
import json
import shutil
import sqlite3
from collections import Counter
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    carried,
    decision_records,
    inspection,
    line_inference,
    opinions,
    pass_stops,
    read_form,
    record_recovery,
    review_claims,
    store,
    verdicts,
)
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_join_recheck_4_2026_12_24 import write
from backend.tests.test_crosscheck_verdict import stand_in, stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers, undo  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
from backend.tests.test_earlier_records_2026_12_24 import FILES, PASS, REJECT, REVIEW, corpus, inspected, is_line, photo_now, state_of
from backend.tests.test_join_fixes_2026_12_23 import third_manager
from backend.tests.test_record_recovery_2026_12_23 import damage_live, lose, stored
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
    person = getattr(people, who)
    # Each person sends the number they are shown: a possible second one is not told how often the photo was decided (R195).
    revision = person.get(run + "/photos").raise_for_status().json()["items"][0]["decisionRevision"]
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


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.usefixtures("opened_release")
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


# ------------------------------------------------------------------ X in a trial inspection (R293)

def in_a_trial(people):
    """Another inspection of the same picture, with a model that is not the operating one."""
    def operating(model):
        with store.transaction(people.project) as state:
            state["activeModelId"] = model

    operating("other")
    run = picture(people)
    operating("model")
    assert people.first.get(run).raise_for_status().json()["trial"] is True
    return run


def every_exit(people, run):
    """Also what the results file says, with the reason in its column."""
    word, reason = verdict(people, run)
    assert exits._csv(people.case, run + "/results.csv", ("번호", "1"))["현재 판정"] == word
    return word, reason


@pytest.mark.parametrize("check, expected", ((0, verdicts.CONFLICT), (100, pass_stops.SECOND_PERSON)))
def test_a_reject_agreed_in_a_trial_holds_x_itself_at_every_exit(people, check, expected):
    x = rejected_by_the_second(people, in_a_trial(people))
    percent(people.first, people.base, check)
    word, reason = every_exit(people, x)
    counted = people.first.get(x).raise_for_status().json()["counts"]
    assert (word, reason, counted) == (REVIEW, expected, dict(REVIEW=1))


@pytest.mark.parametrize("who", ("first", "second", "the model"))
def test_a_reject_agreed_in_a_trial_holds_the_picture_in_the_field(people, who):
    x = rejected_by_the_second(people, in_a_trial(people))
    percent(people.first, people.base, 0)
    if who == "the model":
        model_passes(people)
    y = picture(people)
    if who != "the model":
        says(people, who, y, OK)
    assert every_exit(people, y)[0] == REVIEW
    if who == "the model":
        return   # (it was judged under the hold: a person looks at it)
    settle(people.third, x, people.third.get(x).json(), OK, shows(people, x)["decisionRevision"]).raise_for_status()
    assert carried.idle(30)
    assert every_exit(people, x)[0] == PASS and every_exit(people, y) == (PASS, None)


@pytest.mark.parametrize("check, word", ((0, PASS), (100, REVIEW)))
def test_a_pass_of_one_person_in_a_trial(people, check, word):
    """Nobody said anything against it: it is what it was, and with the check on its second person is missing at every exit."""
    percent(people.first, people.base, check)
    x = in_a_trial(people)
    says(people, "first", x, OK)
    assert every_exit(people, x)[0] == word


def test_a_list_asks_each_photo_of_the_picture_once(people):
    """P7. A camera that repeats one picture: every photo of the page asks about all the others."""
    rejected_by_the_second(people)   # so an answer is kept in the project
    percent(people.first, people.base, 0)
    names = [("files", (f"part-{place}.png", png(dot=9), "image/png")) for place in range(5)]
    sent = people.first.post(people.base + "/models/model/inspections/upload", files=names).raise_for_status().json()
    run, asked, whole = people.base + "/inspections/" + sent["id"], Counter(), carried.second_rejects
    summary = exits.terminal(people.first, run)
    for pid in range(1, 6):
        stand.decide(people.first, run, summary, pid, OK, 0, visibleMs=600).raise_for_status()

    def counted(db, item, state):
        asked[item["run"], item["pid"]] += 1
        return whole(db, item, state)

    people.monkeypatch.setattr(carried, "second_rejects", counted)
    shown = people.first.get(run + "/photos").raise_for_status().json()["items"]
    assert [row["decision"] for row in shown] == [OK] * 5
    assert asked == {(run_id(run), pid): 1 for pid in range(1, 6)}


def test_a_project_and_its_restored_copy_do_not_share_an_index(people, tmp_path):
    """Both were saved as often, keep as many answers, and the first and the last answer are the same ones. The copy has an
    answer about another photo where the project has the one about X."""
    percent(people.first, people.base, 100)
    runs = [people.base + "/inspections/" + people.first.post(
        people.base + "/models/model/inspections/upload", files=[("files", (f"{dot}.png", png(dot=dot), "image/png"))],
    ).raise_for_status().json()["id"] for dot in range(3)]
    for run, words in zip(runs, ((OK, OK), (NG, NG, OK), (OK, OK))):
        exits.terminal(people.first, run)
        says(people, "first", run, words[0])
        second_person(people.second, people.base, run, words[1])
        if words[2:]:
            says(people, "first", run, words[2])
    percent(people.first, people.base, 0)
    copy = dict(people.project, project_dir=str(tmp_path / "copy"))
    shutil.copytree(store.v2_dir(people.project), store.v2_dir(copy))
    for project, name in ((people.project, run_id(runs[1])), (copy, "another")):   # each is saved once more
        with sqlite3.connect(store.v2_dir(project) / "catalog.sqlite") as db:
            body, = db.execute("select body from meta").fetchone()
            db.execute("update meta set body=?", (body.replace(f"second/inspection/{run_id(runs[1])}-1/", f"second/inspection/{name}-1/"),))
        db.close()
    here, there = (store.metadata(project)[0] for project in (people.project, copy))
    assert here["stateRevision"] == there["stateRevision"] and len(here["reviewResults"]) == len(there["reviewResults"]) == 3
    assert [[*state["reviewResults"]][place] for state in (here,) for place in (0, 2)] == [[*there["reviewResults"]][place] for place in (0, 2)]
    for _ in range(2):   # the copy is asked first, and then the project
        assert review_claims.answered_photos(there) == sorted([run_id(runs[0]) + "-1", "another-1", run_id(runs[2]) + "-1"])
        assert exits.today(people.first, people.base) == dict(inspected=3, passed=2, failed=0, waiting=1)
        there = store.metadata(copy)[0]
    assert [shows(people, run)["decision"] for run in runs] == [OK, "REVIEW", OK]


def test_a_page_of_an_earlier_version_without_the_identity_of_its_pictures(people):
    """The same memory where the picture of a photo has to be read from the photo itself: two of them on one page ask about X, whose
    record is read once, and each is told the reason that holds it."""
    percent(people.first, people.base, 0)
    names = [("files", (f"part-{place}.png", png(dot=0), "image/png")) for place in range(2)]
    sent = people.first.post(people.base + "/models/model/inspections/upload", files=names).raise_for_status().json()
    run, asked, whole = people.base + "/inspections/" + sent["id"], Counter(), carried.second_rejects
    summary = exits.terminal(people.first, run)
    for pid in (1, 2):
        stand.decide(people.first, run, summary, pid, OK, 0, visibleMs=600).raise_for_status()
    root = inspection.home(people.project) / run_id(run)
    with inspection.connection(root) as db:
        db.execute("update evidence set details=json_set(details,'$.pixels',null)")
        db.commit()
    with decision_records.connection(store.v2_dir(people.project)) as db:
        db.execute("update mes.photo_decisions set pixels=null where run=?", (run_id(run),))
        db.execute("update mes.decisions set body=json_remove(body,'$.pixels') where id in (?,?)", [f"{run_id(run)}-{pid}" for pid in (1, 2)])
    exits.followed(SimpleNamespace(project=people.project, root=root, run=run))
    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)

    def counted(db, item, state):
        asked[item["run"], item["pid"]] += 1
        return whole(db, item, state)

    people.monkeypatch.setattr(carried, "second_rejects", counted)
    shown = people.first.get(run + "/photos").raise_for_status().json()["items"]
    assert [(row["decision"], row["reasonCode"]) for row in shown] == [("REVIEW", verdicts.CONFLICT)] * 2
    assert asked == {(run_id(x), 1): 1}


# ------------------------------------------------------------------ X whose record nobody can read (R294)

def first_entry(change):
    return lambda row: dict(row, overrideHistory=[change(row["overrideHistory"][0]), *row["overrideHistory"][1:]])


UNREAD = {
    "a trailing comma": None,
    "the row is lost": None,
    "the history is empty": lambda row: dict(row, overrideHistory=[]),
    "the history is a number": lambda row: dict(row, overrideHistory=7),
    "the reject has no time": first_entry(lambda entry: {key: value for key, value in entry.items() if key != "at"}),
    "the reject is no entry": first_entry(lambda entry: "?"),
}


def damage(people, run, how):
    identifier = run_id(run) + "-1"
    if how == "a trailing comma":
        return damage_live(people.project, identifier)
    if UNREAD[how]:
        return write(people.project, run, UNREAD[how](stored(people.project, identifier)))
    with decision_records.connection(store.v2_dir(people.project)) as db:
        assert db.execute("delete from mes.decisions where id=?", (identifier,)).rowcount == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("how", UNREAD)
def test_x_with_a_record_nobody_can_read_holds_the_picture(people, how):
    """The model's pass of the picture from before and a person's from after it, before and after the next start."""
    model_passes(people)
    by_model = picture(people)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(people.monkeypatch, exits.held_pass)
    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    stand._STORED_EVALUATION_PASSES["on"] = True
    y = picture(people)
    damage(people, x, how)
    says(people, "first", y, OK)
    assert [every_exit(people, run) for run in (y, by_model)] == [(REVIEW, verdicts.CONFLICT)] * 2
    _restart(people.project, service=True)
    assert [every_exit(people, run)[0] for run in (x, y, by_model)] == [REVIEW] * 3


@pytest.mark.parametrize("how", UNREAD)
def test_two_people_who_passed_x_hold_nothing_with_such_a_record(people, how):
    """The other side: the kept answer agrees with a pass, so nobody said a word against the picture."""
    percent(people.first, people.base, 100)
    x = picture(people)
    says(people, "first", x, OK)
    second_person(people.second, people.base, x, OK)
    percent(people.first, people.base, 0)
    y = picture(people)
    damage(people, x, how)
    says(people, "first", y, OK)
    assert every_exit(people, y) == (PASS, None)


def test_what_the_catalogue_says_alone():
    """Every answer of the earlier records as if the record were lost: an agreement with a pass holds nothing, also in the form
    that a version had for a trial; everything else does, and so does an agreement that nobody can match with its photo."""
    asked = Counter()
    for name in FILES:
        for record in corpus(name):
            if is_line(record):
                continue
            state, run = state_of(record), record["ledger"]["decisionId"].rpartition("-")[0]
            for key, check in state["reviewResults"].items():
                if not key.startswith(f"second/inspection/{run}-1/"):
                    continue
                alone = dict(state, reviewResults={key: check})
                good = (check["action"], check["decision"]) == ("agree", "OK")
                assert review_claims.answered_against(alone, run, 1) is not good, (name, record["told"])
                assert not review_claims.answered_against(alone, run, 11)
                alone["reviewResults"] = {key: dict(check, photoId="7")}
                assert review_claims.answered_against(alone, run, 1)
                asked[good] += 1
    assert asked[True] and asked[False]


# ------------------------------------------------------------------ X whose record is read, and whose kept answer nobody can match with it (half of R304)

REJECT_OF = {
    "nobody's reject": None,   # how a start writes down who nobody could read
    "the reject of somebody else": "another",
}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("check", (0, 100))
@pytest.mark.parametrize("how", REJECT_OF)
def test_x_with_an_answer_that_nobody_can_match_holds_the_picture_once_somebody_passed_it(people, how, check):
    """The half of R304 for an X that somebody passed since. The history of X is read, and its reject has lost its author: the
    second person's agreement cannot be matched with it, so nobody can say that no second reject stands against the part. X
    is a re-check for that, and so is a pass of the same picture, a person's and the model's,
    until X is settled."""
    model_passes(people)
    by_model = picture(people)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(people.monkeypatch, exits.held_pass)
    x = rejected_by_the_second(people)
    stand._STORED_EVALUATION_PASSES["on"] = True
    write(people.project, x, first_entry(lambda entry: dict(entry, actor=REJECT_OF[how]))(stored(people.project, run_id(x) + "-1")))
    with sqlite3.connect(receipt(people.project, x)) as db:   # the inspection says the same
        assert db.execute("update decisions set actor=? where revision=1", (REJECT_OF[how],)).rowcount == 1
    db.close()
    percent(people.first, people.base, check)
    y = picture(people)
    says(people, "first", y, OK)
    if check:
        second_person(people.third, people.base, y, OK)
    assert every_exit(people, x) == (REVIEW, pass_stops.SECOND_PERSON)
    assert every_exit(people, y) == (REVIEW, verdicts.CONFLICT) and every_exit(people, by_model)[0] == REVIEW
    # Nobody can take that reject back: a settlement ends it, and with it what X says about the picture.
    settle(people.third, x, people.third.get(x).json(), OK, shows(people, x)["decisionRevision"]).raise_for_status()
    assert carried.idle(30)
    assert [every_exit(people, run)[0] for run in (x, y, by_model)] == [PASS] * 3


# ------------------------------------------------------------------ another picture under the name of X (R281)

def under_the_same_name(people, dot):
    """What the photo of a camera that writes this name again says, which the model alone judges."""
    sent = people.first.post(people.base + "/models/model/inspections/upload",
                             files=[("files", ("part.png", png(dot=dot), "image/png"))])
    run = people.base + "/inspections/" + sent.raise_for_status().json()["id"]
    exits.terminal(people.first, run)
    return every_exit(people, run)[0]


def agreed_and_passed_again(people):
    return rejected_by_the_second(people)


def ordinary(people):
    """The rule as it was: a person's reject, with which another person disagrees."""
    percent(people.first, people.base, 0)
    x = picture(people)
    says(people, "first", x, NG)
    says(people, "second", x, OK)
    return x


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("held_between", (False, True))
@pytest.mark.parametrize("rejected", (agreed_and_passed_again, ordinary))
def test_the_rule_by_name_asks_the_question_of_the_picture(people, rejected, held_between):
    x = rejected(people)
    percent(people.first, people.base, 0)
    model_passes(people)
    with decision_records.connection(store.v2_dir(people.project)) as db:
        assert line_inference.contradicted(people.project, db, png(dot=7), "part.png")   # a line asks the same
    if held_between:
        assert under_the_same_name(people, 7) == REVIEW
        percent(people.first, people.base, 100)
        assert under_the_same_name(people, 8) == REVIEW
        percent(people.first, people.base, 0)
    settle(people.third, x, people.third.get(x).json(), OK, shows(people, x)["decisionRevision"]).raise_for_status()
    assert carried.idle(30)
    # Held once, a photo of the name keeps the next one with a person, after either reject.
    assert under_the_same_name(people, 9) == (REVIEW if held_between else PASS)


def test_a_later_word_about_the_name_or_the_picture_goes_before(people):
    x = rejected_by_the_second(people)
    percent(people.first, people.base, 0)
    model_passes(people)
    assert under_the_same_name(people, 7) == REVIEW
    run = people.first.get(people.base + "/inspections").json()["items"][0]["id"]
    says(people, "first", people.base + "/inspections/" + run, OK)
    with decision_records.connection(store.v2_dir(people.project)) as db:
        state = store.metadata(people.project)[0]
        asked = lambda dot, name: carried.standing(db, line_inference._pixels(png(dot=dot)), name, trial=False, sorting=False,  # noqa: E731
                                                   state=state)["kind"]
        assert asked(8, "part.png") is None and asked(0, "part.png") == asked(0, None) == "conflict"
        assert asked(8, "other.png") is None
    assert verdict(people, x)[0] == REVIEW


# ------------------------------------------------------------------ a different opinion that the first versions wrote as an undo (R295)

def told_by_this_version(people, word, again):
    percent(people.first, people.base, 100)
    x = picture(people)
    says(people, "first", x, word)
    second_person(people.second, people.base, x, dict(OK=NG, NG=OK)[word])
    if again:
        says(people, "first", x, OK)
    percent(people.first, people.base, 0)
    return x


def told_by_the_first_versions(people, word, again, answered=True):
    """The rows as those versions left them, in the inspection and in the ledger: the answer beside the photo, an undo of its
    author that does not say what it was, and the photo as that undo or the good after it left it. Then a start.
    ``answered`` off: the catalogue does not keep the answer."""
    percent(people.first, people.base, 100)
    x = picture(people)
    says(people, "first", x, word)
    second_person(people.second, people.base, x, word)
    percent(people.first, people.base, 0)
    identifier = run_id(x) + "-1"
    with store.transaction(people.project) as state:
        (item, answer), = state["reviewResults"].items()
        answer = {key: value for key, value in answer.items() if key in review_claims.EARLIER_ANSWERS[1]}
        state["reviewResults"] = {item: dict(answer, action="disagree")} if answered else {}
    assert review_claims.earlier_answer(answer)
    row = stored(people.project, identifier)
    first, = ({key: value for key, value in entry.items() if key not in ("act", "stands")} for entry in row["overrideHistory"])
    rows = [first, dict(first, revision=2, event="undo", previous=word, decision=None, actor=answer["who"], at=answer["at"])]
    if again:
        rows.append(dict(first, revision=3, previous=None, decision=OK, at=answer["at"]))
    rows = [{key: value for key, value in entry.items() if key != "visibleMs"} for entry in rows]
    stands = rows[-1]["decision"]
    with inspection.connection(inspection.home(people.project) / run_id(x)) as db:
        db.execute("delete from decision_actions")
        db.executemany("insert or replace into decisions(pid,revision,event,previous,decision,actor,at) values(1,?,?,?,?,?,?)",
                       [[entry[key] for key in ("revision", "event", "previous", "decision", "actor", "at")] for entry in rows])
        db.execute("update photos set decision=?,reviewer=?,reviewedAt=?", (stands, stands and first["actor"], stands and first["at"]))
        db.commit()
    write(people.project, x, dict(row, overrideHistory=rows, humanVerdict=stands, verdict=PASS if stands else REVIEW))
    _restart(people.project, upgrade=True, service=True)
    return x


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("word, again", ((OK, False), (OK, True), (NG, False)), ids=("a pass", "a pass, given again", "a reject"))
@pytest.mark.parametrize("told", (told_by_this_version, told_by_the_first_versions))
def test_a_different_opinion_holds_the_picture_whoever_wrote_it(people, told, word, again):
    model_passes(people)
    by_model = picture(people)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(people.monkeypatch, exits.held_pass)
    x = told(people, word, again)
    stand._STORED_EVALUATION_PASSES["on"] = True
    y = picture(people)
    says(people, "first", y, OK)
    assert [every_exit(people, run) for run in (y, by_model)] == [(REVIEW, verdicts.CONFLICT)] * 2
    assert every_exit(people, x)[0] == REVIEW and shows(people, x)["settlement"]["toSettle"] is True
    kinds = [entry.get("act") for entry in stored(people.project, run_id(x) + "-1")["overrideHistory"]]
    _restart(people.project, upgrade=True, service=True)
    assert [entry.get("act") for entry in stored(people.project, run_id(x) + "-1")["overrideHistory"]] == kinds   # said once
    if word == OK:   # its author ends it, and gives both back
        says(people, "second", x, OK)
        says(people, "first", x, OK)
        assert [every_exit(people, run)[0] for run in (x, y, by_model)] == [PASS] * 3


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("word", (OK, NG), ids=("a pass", "a reject"))
def test_a_dispute_of_the_first_versions_without_its_answer_holds_the_picture(people, word):
    """R300: nothing says any more what the undo of the other person was, and nothing is entered. The photo that waits since then
    holds its picture as one does whose decision was taken back, until a person decides it again."""
    model_passes(people)
    by_model = picture(people)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(people.monkeypatch, exits.held_pass)
    x = told_by_the_first_versions(people, word, False, answered=False)
    before = shows(people, x)
    assert len(stored(people.project, run_id(x) + "-1")["overrideHistory"]) == 2   # nothing entered
    stand._STORED_EVALUATION_PASSES["on"] = True
    y = picture(people)
    says(people, "first", y, OK)
    assert [every_exit(people, run)[0] for run in (x, y, by_model)] == [REVIEW] * 3
    _restart(people.project, upgrade=True, service=True)
    assert shows(people, x) == before and [every_exit(people, run)[0] for run in (y, by_model)] == [REVIEW] * 2
    says(people, "second", x, OK)
    says(people, "first", x, OK)
    if word == NG:   # as after any reject another person disagreed with: the pass that was held comes back to its person
        assert every_exit(people, y)[0] == REVIEW
        says(people, "first", y, OK)
    assert [every_exit(people, run)[0] for run in (x, y, by_model)] == [PASS] * 3


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("check", (0, 100))
def test_an_agreed_reject_that_the_first_person_took_back_holds_the_picture(people, check):
    """R301: nobody passed X. The first person took their reject back, the photo is at its model's re-check, and the reject of
    the one who agreed still counts."""
    model_passes(people)
    by_model = picture(people)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(people.monkeypatch, exits.held_pass)
    x = taken_back(people, NG)
    stand._STORED_EVALUATION_PASSES["on"] = True
    percent(people.first, people.base, check)
    y = picture(people)
    says(people, "first", y, OK)
    if check:   # its second person agrees with the pass, and it waits all the same
        assert every_exit(people, y) == (REVIEW, "second_check_pending")
        second_person(people.second, people.base, y, OK)
    before = shows(people, x)
    assert (before["decision"], before["verdict"], before["needsReview"]) == (None, "REVIEW", False)
    for _ in range(2):
        assert [every_exit(people, run) for run in (y, by_model)] == [(REVIEW, verdicts.CONFLICT)] * 2
        _restart(people.project, upgrade=True, service=True)
        assert shows(people, x) == before
    says(people, "first", x, OK)
    assert every_exit(people, y)[0] == REVIEW   # their own mind only (R220)
    says(people, "second", x, OK)
    if check == 0:
        assert [every_exit(people, run)[0] for run in (x, y, by_model)] == [PASS] * 3


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("index", ("the index knows it", "the index lost it too"))
@pytest.mark.parametrize("check", (0, 100))
def test_an_agreed_reject_taken_back_holds_the_picture_without_its_inspection(people, check, index):
    """R301 at its third place: the file of the inspection is gone, and the ledger's record speaks for the photo
    (``record_recovery.without_photo``)."""
    model_passes(people)
    by_model = picture(people)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(people.monkeypatch, exits.held_pass)
    x = taken_back(people, NG)
    stand._STORED_EVALUATION_PASSES["on"] = True
    file = receipt(people.project, x)
    file.rename(file.with_name("saved.sqlite"))
    if index == "the index lost it too":
        lose(people.project, run_id(x) + "-1", row=False, index=True)
    _restart(people.project, upgrade=True, service=True)
    percent(people.first, people.base, check)
    y = picture(people)
    says(people, "first", y, OK)
    if check:
        second_person(people.second, people.base, y, OK)
    assert [every_exit(people, run) for run in (y, by_model)] == [(REVIEW, verdicts.CONFLICT)] * 2
    file.with_name("saved.sqlite").rename(file)
    _restart(people.project, upgrade=True, service=True)
    assert shows(people, x)["decision"] is None and every_exit(people, y) == (REVIEW, verdicts.CONFLICT)


def test_a_reject_taken_back_with_which_the_second_person_disagreed_gets_nothing_new(people, monkeypatch):
    """The other side of R301. That disagreement is a dispute in the history, which holds the picture as before; the agreement
    with a reject that R301 asks for is not there."""
    percent(people.first, people.base, 100)
    said, asked = [], carried.agreed_left
    monkeypatch.setattr(carried, "agreed_left", lambda *args: said.append(asked(*args)) or said[-1])
    x = taken_back(people, NG, answer=OK)
    with decision_records.connection(store.v2_dir(people.project)) as db:
        rows = db.execute("select decision from mes.photo_decisions where run=?", (run_id(x),)).fetchall()
        assert [tuple(row) for row in rows] == [(NG,)] and db.execute("select count(*) from mes.photo_disputes").fetchone()[0] == 1
    percent(people.first, people.base, 0)
    y = picture(people)
    says(people, "first", y, OK)
    for _ in range(2):
        assert shows(people, x)["disputedDecision"] == NG and every_exit(people, y) == (REVIEW, verdicts.CONFLICT)
        _restart(people.project, upgrade=True, service=True)
    assert not any(said)


def taken_back(people, word, answer=None):
    """The first person decides X, the second answers (agrees, unless ``answer`` says otherwise), the first undoes their own."""
    percent(people.first, people.base, 100)
    x = picture(people)
    says(people, "first", x, word)
    second_person(people.second, people.base, x, answer or word)
    undo(people.first, x, people.first.get(x).raise_for_status().json(), shows(people, x)["decisionRevision"]).raise_for_status()
    assert carried.idle(30)
    return x


def after_a_start(record):
    """The photo of an earlier version with what a start enters (``carried.enter_differences``): the record then, whether
    something was entered, and its rows in the index."""
    from contextlib import closing

    from backend.api.v2 import inspection_evidence, photo_history

    spec, run = record["inspection"]["run"], record["ledger"]["decisionId"].rpartition("-")[0]
    with closing(inspected(record)) as db:
        db.execute("attach ':memory:' as mes")
        db.execute("create table mes.carry_index(id,next)")
        db.execute("insert into mes.carry_index values(1,7)")
        db.execute("create table main.run(spec)")
        db.execute("insert into main.run values(?)", (json.dumps(spec),))
        photo_history.schema(db)
        entered = carried.enter_differences(db, run, state_of(record), {1})
        history = photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1) or {}, spec)
        details = inspection_evidence.read(db, 1) or {}
        rows, _, _ = carried.index_rows(run, 1, "part.png", dict(details, pixels="p"), history.derive(), spec.get("trial"))
        db.row_factory = sqlite3.Row
        tables = {name: [dict(row) for row in db.execute(f"select * from main.{name}")] for name, in db.execute(
            "select name from main.sqlite_master where type='table' and name!='run'").fetchall()}
        again = carried.enter_differences(db, run, state_of(record), {1})
    return dict(record, inspection=dict(tables, run=spec)), entered, rows, again


# ------------------------------------------------------------------ the earlier records

@pytest.mark.parametrize("check", ("as it was then", 0, 100))
def test_the_pictures_of_the_corpus_that_hold_a_pass_elsewhere(check, tmp_path):
    """Each photo of an earlier version as X, and a photo of the same picture that people passed: it is held where X itself is
    held for the reject of its second person, 84 of them, and by no other photo whose people said good."""
    held = 0
    with decision_records.preview_connection(tmp_path) as db, read_form.unsealed(db):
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


def test_what_a_start_enters_for_the_corpus():
    """What was entered as an undo, by the decision disputed and what the photo said before: the 241 re-checks with a defect
    opinion of a second person among them. No photo's own verdict changes by it (R299). The record and the inspection say the
    same of each, and no start enters it twice."""
    undone, none = Counter(), Counter()
    for name in FILES:
        for record in corpus(name):
            row, state = record["ledger"], state_of(record)
            if is_line(record) or not state["reviewResults"]:
                continue
            after, entered, rows, again = after_a_start(record)
            assert opinions.not_entered(row, state) is entered and not again, (name, record["told"])
            before, now = photo_now(record)[0], photo_now(after)[0]
            assert (now, len(rows)) == (REVIEW, 1) if entered else now == before, (name, record["told"])
            if entered and not opinions.different(opinions._photo_events(row), row["runId"], row["rowId"], state, row.get("trial")):
                undone[rows[0][4], before] += record["count"]
            elif entered:
                none[rows[0][4], before] += record["count"]
    assert undone == {(OK, REVIEW): 241, (NG, REVIEW): 159}
    assert none == {(OK, REVIEW): 216, (OK, REJECT): 19, (NG, REVIEW): 25, (NG, REJECT): 115}   # R116, as before


def test_the_rows_a_rebuild_adds_for_the_corpus(tmp_path):
    """R300, R301: the photos of the earlier versions that wait with a defect opinion that counts, of the history or of a second
    person's agreement with a reject. Each had no row, gets the one of a held photo, and a pass of the same picture is held for
    it. No other photo's rows change."""
    from contextlib import closing

    from backend.api.v2 import inspection_evidence, photo_history

    added, beside, agreed = Counter(), Counter(), Counter()
    with decision_records.preview_connection(tmp_path) as index, read_form.unsealed(index):
        def held(own, disputes, state):
            index.execute("delete from mes.photo_decisions")
            index.execute("delete from mes.photo_disputes")
            index.executemany("insert into mes.photo_decisions values(?,?,?,?,?,?,?,?,?)", [(*row[:2], "picture", *row[3:]) for row in own])
            index.executemany("insert into mes.photo_disputes values(?,?)", disputes)
            return verdicts.against_pass(carried.standing(index, "picture", None, trial=False, sorting=False, catalogue=state))

        for name in FILES:
            for record in corpus(name):
                if is_line(record):
                    continue
                record, _, _, _ = after_a_start(record)
                spec, run, state = record["inspection"]["run"], record["ledger"]["decisionId"].rpartition("-")[0], state_of(record)
                with closing(inspected(record)) as db:
                    db.execute("create table main.run(spec)")
                    db.execute("insert into main.run values(?)", (json.dumps(spec),))
                    details = inspection_evidence.read(db, 1) or {}
                    history = photo_history.History(db, 1, photo_history.row_of(db, 1), details, spec)
                    out = history.derive()
                    now = [list(rows) for rows in carried._scan(db, run, state)[:3]]
                before = [list(rows) for rows in carried.index_rows(run, 1, history.row["name"], details, dict(out, earlierDefect=False),
                                                                    bool(spec.get("trial")))]
                if now == before:
                    continue
                (row,), disputes, copies = now
                assert before == [[], [], []] and (row[4], disputes, copies) == (carried.HELD_WORD, [(run, 1)], []), (name, record["told"])
                word = photo_now(record)[0]
                assert word != PASS and out["decision"] is None, (name, record["told"])
                (added if out["earlierDefect"] else agreed)[word] += record["count"]
                beside[held(*before[:2], state), held(*now[:2], state), row[6]] += record["count"]
    assert added == {REVIEW: 2428, REJECT: 637} and agreed == {REVIEW: 21, REJECT: 4}
    assert beside == {(False, True, 0): 3090}


def test_the_ledger_alone_holds_the_picture_for_an_agreed_reject(tmp_path):
    """R301 where the inspection and the index are lost: 136 photos of the corpus get the row of a held photo from their record and
    the kept agreement, with which every one of them is a re-check or a reject. Without the settings they get what they got."""
    held = Counter()
    with decision_records.preview_connection(tmp_path) as db, read_form.unsealed(db):
        for name in FILES:
            for record in corpus(name):
                row, state = record["ledger"], state_of(record)
                if is_line(record):
                    continue
                db.execute("delete from mes.decisions")
                db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (row["decisionId"], row["time"], json.dumps(row)))
                run = row["decisionId"].rpartition("-")[0]
                before, now = (record_recovery.without_photo(db, tmp_path / run, (), None, known)[:2] for known in ({}, state))
                if now != before:
                    (own,), disputes = now
                    assert before == ([], []) and (own[4], disputes) == (carried.HELD_WORD, [own[:2]]), (name, record["told"])
                    assert opinions.agreed_reject_counts(row, state) and photo_now(record)[0] != PASS, (name, record["told"])
                    held[row.get("humanVerdict")] += record["count"]
    assert held == {OK: 84, None: 52}
