"""What earlier versions stored in a form of their own, taken by name: exactly the form their writer gave it, with the
conservative reading (``docs/rebuild/verdictout-report-2026-12-23.md``, section 24). Anything else stays refused."""
from copy import deepcopy
import json

import pytest

from backend.api.v2 import decision_records, history_entries, inspection, opinions, pass_stops, review_claims, store, verdicts
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import ABSENT, VALUES, key, second_says, settles, undone
from backend.tests.test_record_recovery_2026_12_23 import stored
from backend.tests.test_review_verdict_fixes_2026_12_18 import closing_connection
from backend.tests.test_settled_agreement_2026_12_23 import PASS, REJECT, REVIEW, checked_at, inspected, plant, says, verdict  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

SINCE = ("verdict", "visibleMs", "afterRevision", "afterRegion", "firstOpinionHidden", "seen")   # what later versions added to the answer


def answer_of(plant, run, revision=1):
    return f"second/inspection/{key(run)}/{revision}"


def as_before(plant, item, change=lambda check: None):
    """The stored answer as the published version wrote it, then changed by ``change``."""
    with store.transaction(plant.project) as state:
        check = state["reviewResults"][item]
        for name in SINCE:
            check.pop(name, None)
        assert check.keys() - {"trial"} == review_claims.EARLIER_ANSWERS[1]
        change(check)
        return deepcopy(check)


def in_a_trial(plant):
    """The next inspections are trial ones: with a model that is not the operating one."""
    plant.trial = True
    plant.monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(automaticPassSuspended=False))
    with store.transaction(plant.project) as state:
        state.update(activeModelId=None, designationHistory=[])


def decided(plant, word):
    """The first person's decision on a photo of its own. (A trial inspection draws no sample, which ``inspected`` asks for.)"""
    if not getattr(plant, "trial", False):
        return inspected(plant, ("first", word))
    run = upload(plant.manager, plant.base, ["part.png"])
    terminal(plant.manager, run)
    says(plant.first, run, word).raise_for_status()
    assert stored(plant.project, key(run))["trial"] is True
    return run


def outcome(plant, run):
    record = ledger(plant.manager, plant.base)[key(run)]
    return record["verdict"], record.get("secondCheck")


def agreed(plant, word):
    """The first person decides, the second agrees."""
    percent(plant.manager, plant.base, 100)
    run = decided(plant, word)
    second_says(plant, run, word)
    assert outcome(plant, run) == ({"OK": PASS, "NG": REJECT}[word], "agreed")
    return run


# ------------------------------------------------------------------ R115: an agreement without a verdict of its own

@pytest.mark.parametrize("word", ["OK", "NG"])
@pytest.mark.parametrize("reasons", [True, False], ids=["since 2026-12-12", "since 2026-12-03"])
def test_an_agreement_of_an_earlier_version_is_one(plant, word, reasons):  # noqa: F811
    run = agreed(plant, word)
    stored = as_before(plant, answer_of(plant, run), lambda check: None if reasons else check.pop("reasons"))
    _restart(plant.project, upgrade=True, service=True)
    assert outcome(plant, run) == ({"OK": PASS, "NG": REJECT}[word], "agreed")
    assert verdict(plant, run) == {"OK": PASS, "NG": REJECT}[word]
    assert checked_at(plant, run) == stored["at"]   # it counts for the sample from the moment the second person agreed
    assert plant.manager.get(run).json()["secondChecks"] == dict(pending=0, agreed=1, disagreed=0, unmatched=0)


REFUSED = {
    "its verdict is empty": dict(verdict=None),
    "its verdict is blank": dict(verdict=""),
    "its verdict differs": dict(verdict="NG"),
    "it has a key no version wrote": dict(more=1),
    "it has a later key alone": dict(visibleMs=700),
    "it has no note": dict(note=ABSENT),
    "it does not say who held the photo": dict(claimedBy=ABSENT),
    "somebody else held the photo": dict(claimedBy="manager"),
    "the first person agrees with themselves": "first",
    "it is older than the decision": dict(at="2026-12-01T00:00:00+00:00"),
    "it is about another decision": dict(decision="NG"),
    "it is about another revision": dict(id="second/inspection/other-1/2"),
}


@pytest.mark.parametrize("change", REFUSED.values(), ids=REFUSED)
def test_what_is_not_exactly_that_form_is_no_agreement(plant, change):  # noqa: F811
    run = agreed(plant, "OK")

    def damage(check):
        said = dict(who=check["firstReviewer"], claimedBy=check["firstReviewer"]) if change == "first" else change
        for name, value in said.items():
            check.pop(name, None)
            if value is not ABSENT:
                check[name] = value

    as_before(plant, answer_of(plant, run), damage)
    assert outcome(plant, run) == (REVIEW, "unmatched") and verdict(plant, run) == REVIEW


def test_an_agreement_ends_with_the_decision_it_was_about(plant):  # noqa: F811
    """An earlier version kept the answer when the first person changed their mind: it names the revision it was about."""
    run = agreed(plant, "OK")
    as_before(plant, answer_of(plant, run))
    says(plant.first, run, "NG", override=True).raise_for_status()
    says(plant.first, run, "OK", override=True).raise_for_status()
    assert outcome(plant, run) == (REVIEW, "pending")


# What the agreement does not rest on, with the reason. Every other key says what it was, or it is none.
SHOWN = {name: "it is shown, and nothing rests on it" for name in (
    "note", "photoName", "runDisplayName", "defectScore", "claimedAt", "claimExpiresAt", "reasons")}


def test_every_value_in_every_key_of_the_earlier_agreement(plant):  # noqa: F811
    run = agreed(plant, "OK")
    item = answer_of(plant, run)
    check = as_before(plant, item)
    row = dict(event="decision", decision="OK", actor=check["firstReviewer"], at=photo(plant.manager, run)["reviewedAt"], pid=1)
    taken = lambda one: review_claims.second_check_matches(one, item, run_id(run), row)  # noqa: E731
    assert taken(check)
    different = []
    for name in check:
        for said, value in VALUES.items():
            one = {other: kept for other, kept in check.items() if other != name} | ({} if value is ABSENT else {name: value})
            # (Without ``reasons`` it is the form of the versions before 2026-12-12.)
            if taken(one) != (one == check or name in SHOWN and (value is not ABSENT or name == "reasons")):
                different.append((name, said))
    assert not different


def test_the_forms_are_what_this_version_writes_without_what_later_versions_added(plant):  # noqa: F811
    run = agreed(plant, "OK")
    written = set(store.metadata(plant.project)[0]["reviewResults"][answer_of(plant, run)])
    assert written - set(SINCE) == review_claims.EARLIER_ANSWERS[1] and set(SINCE) <= written
    assert review_claims.EARLIER_ANSWERS[1] - review_claims.EARLIER_ANSWERS[0] == {"reasons"}


# ------------------------------------------------------------------ R116: a different opinion kept beside the history

def differed(plant, word):
    """The first person decides, the second does not agree: as the published version kept it, which let the decision stand."""
    run = agreed(plant, word)
    return run, as_before(plant, answer_of(plant, run), lambda check: check.update(action="disagree"))


def entries(plant, run):
    return [(entry["event"], (entry.get("act") or {}).get("kind"), entry["actor"]) for entry in stored(plant.project, key(run))["overrideHistory"]]


def asked(plant, run):
    settlement = photo(plant.manager, run)["settlement"]
    return bool(settlement and settlement["toSettle"])


@pytest.mark.parametrize("setting", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("word", ["OK", "NG"])
@pytest.mark.parametrize("trial", [False, True], ids=["operating", "trial"])
def test_a_different_opinion_of_an_earlier_version_is_a_dispute(plant, trial, word, setting):  # noqa: F811
    if trial:
        in_a_trial(plant)
    run, said = differed(plant, word)
    assert said.keys() == (review_claims.EARLIER_TRIAL_ANSWER if trial else review_claims.EARLIER_ANSWERS[1])
    percent(plant.manager, plant.base, setting)
    if word == "OK":   # before a start could enter it (the settings could not be read, or the inspection did not open)
        assert outcome(plant, run)[0] == REVIEW
    _restart(plant.project, upgrade=True, service=True)
    record = stored(plant.project, key(run))
    entry = record["overrideHistory"][-1]
    assert entries(plant, run) == [("decision", "decide", said["firstReviewer"]), ("decision", "disagree", said["who"])]
    assert (entry["at"], entry["previous"], entry["decision"]) == (said["at"], word, None) and history_entries.whole(record, words=True)
    assert verdict(plant, run) == REVIEW and asked(plant, run)
    # Nobody's good but its author's ends it, and no start says it twice. (Of a reject the good that counts is its author's.)
    for person in (plant.manager, plant.first) if word == "OK" else (plant.manager,):
        says(person, run, "OK", override=True).raise_for_status()
        kinds = entries(plant, run)
        _restart(plant.project, upgrade=True)
        assert verdict(plant, run) == REVIEW and entries(plant, run) == kinds


def test_the_settlement_of_a_manager_ends_it(plant):  # noqa: F811
    run, _ = differed(plant, "OK")
    percent(plant.manager, plant.base, 0)
    _restart(plant.project, upgrade=True)
    settles(plant, run)
    assert verdict(plant, run) == REVIEW   # one good after the different opinion, the manager's: its author may still be right
    says(plant.first, run, "OK", override=True).raise_for_status()
    assert verdict(plant, run) == PASS and not asked(plant, run)


def test_its_author_can_take_it_back_and_no_start_brings_it_again(plant):  # noqa: F811
    run, _ = differed(plant, "OK")
    percent(plant.manager, plant.base, 0)
    _restart(plant.project, upgrade=True)
    undone(plant.second, run)
    kinds = entries(plant, run)
    _restart(plant.project, upgrade=True)
    assert entries(plant, run) == kinds and [kind for _, kind, _ in kinds] == ["decide", "disagree", "undo"]
    assert verdict(plant, run) == REVIEW and not asked(plant, run)   # an undo brings no pass back
    says(plant.first, run, "OK").raise_for_status()
    assert verdict(plant, run) == PASS


def test_a_start_enters_it_also_when_the_first_one_could_not_read_the_settings(plant):  # noqa: F811
    """The ledger is of this version already, and nobody wrote to the inspection: the settings alone say it."""
    run, _ = differed(plant, "OK")
    _restart(plant.project)
    assert [kind for _, kind, _ in entries(plant, run)] == ["decide", "disagree"]


def one_difference(form, later=()):
    """A record whose first person passed the photo, with ``later``, and the second person's different opinion about that."""
    at = "2026-12-17T01:0{}:00+00:00"
    history, before = [], None
    for place, (event, decision, actor) in enumerate([("decision", "OK", "first"), *later], 1):
        history.append(dict(pid=1, revision=place, event=event, previous=before, decision=decision, actor=actor, at=at.format(place)))
        before = decision   # every version wrote what an undo took back; a row without either says nothing (R267)
    item = "second/inspection/run-1/1"
    check = dict.fromkeys(review_claims.EARLIER_ANSWERS[1]) | dict(
        id=item, item=item, kind="second", source="inspection", run="run", photoId="1", decision="OK", firstReviewer="first",
        who="second", claimedBy="second", at=at.format(9), action="disagree") | form
    check = {name: value for name, value in check.items() if value is not ABSENT}
    return dict(source="run", runId="run", rowId=1, decisionId="run-1", overrideHistory=history), dict(reviewResults={item: check}), item


@pytest.mark.parametrize("later, found", [
    ([], 1),
    ([("undo", None, "second")], 1),          # as the version entered it where the photo was in a sample: it does not say what it is (R295)
    ([("disagreement", None, "second")], 0),
    ([("decision", "OK", "second")], 0),      # its author decided since
    ([("undo", None, "first"), ("decision", "OK", "first")], 1),
], ids=["it stands alone", "it is in the history as an undo", "it is in the history", "its author said something else",
        "the first person said it again"])
def test_which_of_them_are_entered(later, found):
    record, state, item = one_difference({}, later)
    check = state["reviewResults"][item]
    assert opinions.not_entered(record, state) == bool(found)
    assert review_claims.earlier_differences(state) == {"run": {1}}
    assert not opinions.not_entered(record, dict(reviewResults={item: dict(check, more=1)}))


def test_an_agreement_about_a_photo_of_a_trial_inspection_proves_nothing(plant):  # noqa: F811
    """The same writer kept it on the same path. Only the different opinion is taken in that form (C1)."""
    in_a_trial(plant)
    run = agreed(plant, "OK")
    assert as_before(plant, answer_of(plant, run)).keys() == review_claims.EARLIER_TRIAL_ANSWER
    _restart(plant.project, upgrade=True, service=True)
    assert outcome(plant, run) == (REVIEW, "unmatched") and verdict(plant, run) == REVIEW
    percent(plant.manager, plant.base, 0)   # with the check off nobody is asked for: the first person's pass
    assert outcome(plant, run)[0] == PASS and verdict(plant, run) == PASS and not asked(plant, run)


@pytest.mark.parametrize("trial, form, found", [
    (True, dict(trial=True), True), (True, {}, True), (False, dict(trial=True), False), (None, dict(trial=True), False),
    *((True, dict(trial=value), False) for value in (False, None, 1, 1.0, "true", "", [], {})),
    (True, dict(trial=True, reasons=ABSENT), False), (True, dict(trial=True, sorting=True), False),
    (True, dict(trial=True, verdict=None), False), (True, dict(trial=True, claimedBy="third"), False),
], ids=str)
def test_the_form_of_a_trial_inspection_is_taken_only_as_it_was_written(trial, form, found):
    record, state, item = one_difference(form)
    record.update({} if trial is None else dict(trial=trial))
    assert opinions.not_entered(record, state) == found
    # The answer alone does not say what it is about: one in the form of a sorting inspection is looked at there too (R190).
    assert bool(review_claims.earlier_differences(state)) == (found or not trial or form.get("sorting") is True)
    state["reviewResults"][item]["action"] = "agree"
    assert not opinions.not_entered(record, state)


# ------------------------------------------------------- R190: a different opinion about a class, where an inspection only sorts

@pytest.mark.parametrize("trial, sorting, form, found", [
    (False, True, dict(sorting=True), True), (True, True, dict(sorting=True, trial=True), True), (False, True, {}, True),
    (False, False, dict(sorting=True), False), (False, None, dict(sorting=True), False),
    (False, True, dict(sorting=True, trial=True), False), (True, False, dict(sorting=True, trial=True), False),
    *((False, True, dict(sorting=value), False) for value in (False, None, 1, 1.0, "true", "", [], {})),
    (True, True, dict(sorting=True, trial=1), False), (False, True, dict(sorting=True, reasons=ABSENT), False),
    (False, True, dict(sorting=True, verdict=None), False), (False, True, dict(sorting=True, claimedBy="third"), False),
], ids=str)
def test_the_form_of_a_sorting_inspection_is_taken_only_as_it_was_written(trial, sorting, form, found):
    record, state, item = one_difference(dict(form, decision="갑"))
    record.update(dict(trial=trial) | ({} if sorting is None else dict(sorting=sorting)))
    record["overrideHistory"][0]["decision"] = "갑"
    assert opinions.not_entered(record, state) == found
    assert not found or review_claims.earlier_differences(state) == {"run": {1}}
    check = state["reviewResults"][item]
    check["action"] = "agree"   # in this form it proves nothing
    assert not opinions.not_entered(record, state)
    assert not form or not review_claims.consents(check, "first")


@pytest.mark.parametrize("setting", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("action", ["disagree", "agree"])
def test_a_different_opinion_about_a_class_is_a_dispute_after_the_update(plant, action, setting):  # noqa: F811
    from backend.tests.test_crosscheck_verdict import save_good_label, stand_in

    save_good_label(plant.manager, plant.base, None).raise_for_status()
    stand_in(plant.monkeypatch, lambda name: dict(prediction="OK", confidence=.99, verdict=None))
    percent(plant.manager, plant.base, setting)
    run = upload(plant.manager, plant.base, ["part.png"])
    assert terminal(plant.manager, run)["mode"] == "sorting"
    says(plant.first, run, "OK", override=True).raise_for_status()
    record = stored(plant.project, key(run))
    first, item, at, who = record["overrideHistory"][0], answer_of(plant, run), review_claims.utc_now().isoformat(), "member"
    assert first["actor"] != who
    with store.transaction(plant.project) as state:   # what the published version kept beside the inspection
        state.setdefault("reviewResults", {})[item] = dict.fromkeys(review_claims.EARLIER_ANSWERS[1]) | dict(
            id=item, item=item, kind="second", source="inspection", run=run_id(run), photoId="1", decision="OK", sorting=True,
            firstReviewer=first["actor"], who=who, claimedBy=who, at=at, claimedAt=at, action=action)
    _restart(plant.project, upgrade=True, service=True)
    kinds = [("decision", "decide", first["actor"])] + ([("decision", "disagree", who)] if action == "disagree" else [])
    assert entries(plant, run) == kinds
    assert photo(plant.manager, run)["decision"] == (None if action == "disagree" else "OK")
    assert asked(plant, run) == (action == "disagree")
    assert (outcome(plant, run)[0] == REVIEW) == (action == "disagree")
    _restart(plant.project, upgrade=True)
    assert entries(plant, run) == kinds   # said once


# ------------------------------------------------- R124: when a photo arrived, which only its sample assignment kept

RECIPE = dict(task="classification", createdAt="2026-12-17T01:00:00+00:00", policyState=dict(normalRevision=1, passRuleRevision=2))
DRAWN = dict(key='["model", 0.5, "OK", "prospective-v2"]', config=dict(target=.05), bundle="photo:1", group=None, scope="", visual="", seed="s", draw=.5,
             stream="unsampled", excluded=False, wouldPass=True, suspended=False, percent=5., assignedAt=1000., receivedAt=900.)


def test_the_time_of_the_assignment_is_the_time_the_photo_arrived():
    known = pass_stops.basis(RECIPE, dict(verdict="OK", fieldAssignment=DRAWN))
    assert known == pass_stops.basis(RECIPE, dict(verdict="OK", receivedAt=900.))
    assert known["receivedAt"] == 900. and (known["normalRevision"], known["passRuleRevision"]) == (1, 2)
    assert pass_stops.basis(RECIPE, dict(receivedAt=950., fieldAssignment=DRAWN))["receivedAt"] == 950.   # its own word goes first


@pytest.mark.parametrize("name", ["receivedAt", "assignedAt"])
@pytest.mark.parametrize("value", [None, 0, -1, True, "900", float("nan"), [], ABSENT], ids=str)
def test_no_other_value_says_when_a_photo_arrived(name, value):
    odd = {key: kept for key, kept in dict(DRAWN, **{name: value}).items() if kept != ABSENT}
    assert pass_stops.basis(RECIPE, dict(verdict="OK", fieldAssignment=odd)) is None


def test_a_time_after_the_draw_or_without_the_rest_is_not_taken():
    assert pass_stops.basis(RECIPE, dict(fieldAssignment=dict(DRAWN, receivedAt=1001.))) is None
    assert pass_stops.basis(RECIPE, dict(fieldAssignment=dict(DRAWN, receivedAt=float("inf"), assignedAt=float("inf"), bundle=None))) is None
    assert pass_stops.basis(RECIPE, dict(fieldAssignment={name: kept for name, kept in DRAWN.items() if name != "bundle"})) is None
    assert pass_stops.basis(RECIPE, dict(verdict="OK")) is None   # no assignment: when the inspection was made says nothing
    assert pass_stops.basis({**RECIPE, "policyState": None}, dict(fieldAssignment=DRAWN)) is None


# ------------------------------------------------------- R114: a decision after an undo that did not say what it took back

def without_acts(plant, *story):
    """What the versions up to 2026-12-18 kept of ``story``: the rows alone, in the inspection and in the ledger."""
    percent(plant.manager, plant.base, 0)
    run = inspected(plant)
    for who, word in story:
        person = getattr(plant, who)
        undone(person, run) if word == "undo" else says(person, run, word, override=True).raise_for_status()
    forget_acts(plant, run, story[-1][1])
    _restart(plant.project, upgrade=True)
    return run


def forget_acts(plant, run, last):
    with closing_connection(inspection.home(plant.project) / key(run).rpartition("-")[0] / "run.sqlite") as db:
        db.execute("delete from decision_actions")
        db.execute("update photos set decision=?,reviewer=(select actor from decisions order by revision desc limit 1)", (last,))
        db.execute("update evidence set details=json_set(json_remove(details,'$.returnedFor','$.blockOnUndo','$.disagreedRevision',"
                   "'$.disputedDecision','$.disputedOpinion','$.disputedSorting','$.saidPass'),'$.needsReview',json('false'))")
        db.commit()
    with decision_records.connection(plant.directory) as db:
        row = json.loads(db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()[0])
        for entry in row["overrideHistory"]:
            entry.pop("act", None)
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(row), key(run)))


ONE_PERSON = {
    "good, good": (("first", "OK"), ("first", "undo"), ("first", "OK")),
    "defect, good": (("first", "NG"), ("first", "undo"), ("first", "OK")),
    "defect, good, good": (("first", "NG"), ("first", "OK"), ("first", "undo"), ("first", "OK")),
    "good, and somebody else's": (("first", "OK"), ("first", "undo"), ("second", "OK")),
}


@pytest.mark.parametrize("story", ONE_PERSON.values(), ids=ONE_PERSON)
def test_a_good_after_an_own_undo_is_a_recheck_that_any_reviewer_decides(plant, story):  # noqa: F811
    run = without_acts(plant, *story)
    row = photo(plant.manager, run)
    assert verdict(plant, run) == REVIEW and row["returnedFor"] == verdicts.LEGACY_HELD
    assert row["settlement"] is None
    says(plant.manager, run, "OK").raise_for_status()
    assert verdict(plant, run) == PASS and photo(plant.manager, run)["settlement"] is None


@pytest.mark.parametrize("first", ["OK", "NG"])
def test_a_reject_after_an_own_undo_stands_and_only_another_opinion_is_a_dispute(plant, first):  # noqa: F811
    run = without_acts(plant, ("first", first), ("first", "undo"), ("first", "NG"))
    assert verdict(plant, run) == REJECT and photo(plant.manager, run)["settlement"] is None
    says(plant.second, run, "OK", override=True).raise_for_status()
    assert verdict(plant, run) == REVIEW and asked(plant, run)
    says(plant.first, run, "OK", override=True).raise_for_status()
    assert verdict(plant, run) == PASS   # its author changed it


@pytest.mark.parametrize("story", [
    (("second", "NG"), ("first", "OK"), ("first", "undo"), ("first", "OK")),
    (("first", "OK"), ("second", "undo"), ("first", "OK")),
], ids=["a reject of somebody else", "an undo of somebody else"])
def test_what_two_people_disputed_is_asked_for(plant, story):  # noqa: F811
    run = without_acts(plant, *story)
    assert verdict(plant, run) == REVIEW and asked(plant, run)


@pytest.mark.parametrize("last, now", [("OK", REVIEW), ("NG", REJECT)])
def test_the_history_that_only_the_ledger_kept_says_the_same(plant, last, now):  # noqa: F811
    run = without_acts(plant, ("first", "OK"), ("first", "undo"), ("first", last))
    with closing_connection(inspection.home(plant.project) / key(run).rpartition("-")[0] / "run.sqlite") as db:
        for table in ("decision_actions", "decisions"):
            db.execute(f"delete from {table}")
        db.execute("update photos set decision=null,reviewer=null,reviewedAt=null")
        db.commit()
    _restart(plant.project, upgrade=True)
    assert verdict(plant, run) == now and photo(plant.manager, run)["settlement"] is None


def test_a_frozen_good_helps_nobody_to_end_a_defect_opinion():
    def act(rev, kind, actor, **more):
        return dict(rev=rev, kind=kind, actor=actor, at=f"2026-12-17T01:0{rev}:00+00:00", **more)

    before = [act(1, verdicts.DECIDE, "c", verdict="NG"), act(2, verdicts.DECIDE, "a", verdict="OK"),
              act(3, verdicts.LEGACY, "a", state=None, previous="OK")]
    frozen = act(4, verdicts.LEGACY, "a", state=dict(decision="OK", reviewer="a"), plain="OK")
    after = [act(5, verdicts.DECIDE, "b", verdict="OK")]
    assert opinions.read([*before, frozen, *after]).defect_counts and not opinions.read([*before, frozen, *after]).disputes
    assert not opinions.read([*before, dict(frozen, kind=verdicts.DECIDE, verdict="OK"), *after]).defect_counts


# ------------------------- C2: a second person's answer about a decision that stands frozen, as one given after an own undo does

def answered_after_an_undo(plant, word, action, setting, *, trial=False):
    """The first person decides, takes it back and says ``word``; the second person answers that. As the published version kept
    it, whose undo did not say what it took back; then the two-person check is set and this version starts."""
    if trial:
        in_a_trial(plant)
    percent(plant.manager, plant.base, 100)
    run = decided(plant, "OK")
    undone(plant.first, run)
    says(plant.first, run, word).raise_for_status()
    second_says(plant, run, word)
    said = as_before(plant, answer_of(plant, run, 3), lambda check: check.update(action=action))
    forget_acts(plant, run, word)
    percent(plant.manager, plant.base, setting)
    _restart(plant.project, upgrade=True, service=True)
    return run, said


@pytest.mark.parametrize("trial, word, setting", [
    (False, "OK", 0), (False, "OK", 100), (True, "OK", 0), (False, "NG", 0)],
    ids=["check off", "check on", "a trial inspection", "a reject"])
def test_a_different_opinion_on_a_decision_given_again_after_an_undo(plant, trial, word, setting):  # noqa: F811
    run, said = answered_after_an_undo(plant, word, "disagree", setting, trial=trial)
    kinds = entries(plant, run)
    assert [(kind, actor) for _, kind, actor in kinds][-2:] == [("legacy", said["firstReviewer"]), ("disagree", said["who"])]
    act = stored(plant.project, key(run))["overrideHistory"][-1]["act"]
    assert (act["target"], act["verdict"], act["via"]) == (3, word, "second")
    assert verdict(plant, run) == REVIEW and asked(plant, run)
    _restart(plant.project, upgrade=True)
    assert entries(plant, run) == kinds   # no start says it twice
    for person in (plant.first, plant.manager) if word == "OK" else (plant.manager,):
        says(person, run, "OK", override=True).raise_for_status()
        _restart(plant.project, upgrade=True)
        assert verdict(plant, run) == REVIEW and outcome(plant, run)[0] == REVIEW and asked(plant, run)


@pytest.mark.parametrize("setting", [100, 0], ids=["check on", "check off"])
def test_an_agreement_with_a_pass_given_again_after_an_undo_makes_it_none(plant, setting):  # noqa: F811
    run, _ = answered_after_an_undo(plant, "OK", "agree", setting)
    assert verdict(plant, run) == REVIEW and outcome(plant, run)[0] == REVIEW and not asked(plant, run)
    assert photo(plant.manager, run)["returnedFor"] == verdicts.LEGACY_HELD
    record = stored(plant.project, key(run))
    assert not opinions.reading(record, store.metadata(plant.project)[0]).undisputed_good


def about_the_third(later=(), **form):
    """``one_difference`` about the decision that the first person gave again after their undo, with ``later``."""
    word, item = form.get("decision", "OK"), "second/inspection/run-1/3"
    record, state, _ = one_difference(dict(id=item, item=item, **form), [("undo", None, "first"), ("decision", word, "first"), *later])
    return record, dict(reviewResults={item: next(iter(state["reviewResults"].values()))})


@pytest.mark.parametrize("later, found", [
    ((), True), ((("decision", "OK", "first"),), True), ((("decision", "OK", "second"),), False), ((("undo", None, "second"),), True),
    ((("disagreement", None, "second"),), False),
], ids=["nothing", "the first person's new verdict", "the objector's own verdict", "the objector's undo", "the objection itself"])
def test_what_was_said_after_the_answer_about_a_frozen_decision(later, found):
    record, state = about_the_third(later)
    assert opinions.not_entered(record, state) == found
    record["overrideHistory"][2]["act"] = dict(kind=verdicts.LEGACY)   # as the start of this version writes the row
    assert opinions.not_entered(record, state) == found


def test_an_agreement_with_a_frozen_reject_is_a_second_defect_opinion():
    record, state = about_the_third(decision="NG", action="agree")
    for act in ({}, dict(act=dict(kind=verdicts.LEGACY))):
        record["overrideHistory"][2].update(act)
        assert [(o.person, o.opinion) for o in opinions.reading(record, state).counting] == [("first", "NG"), ("second", "NG")]


@pytest.mark.parametrize("last, disputed", [
    (dict(decision="OK", previous=None), False), (dict(decision="OK", previous=None, secondCheck="pending"), False),
    (dict(decision="OK", previous="OK", secondCheck="agreed"), False),
    (dict(event="disagreement", decision=None, previous="OK"), True), (dict(event="undo", decision=None, previous="NG"), True)])
def test_the_same_on_a_line_record(last, disputed):
    def entry(place, actor, **more):
        return dict(actor=actor, at=f"2026-12-17T01:0{place}:00+00:00", revision=place, **more)

    history = [entry(1, "a", decision="OK", previous=None), entry(2, "a", event="undo", decision=None, previous="OK"),
               entry(3, "b", **last)]
    assert [history_entries.of_line(row, place) for place, row in enumerate(history, 1)] == [True] * 3
    item = dict(overrideHistory=history, legacyState=dict(revision=3, state=dict(verdict=PASS, humanVerdict="OK")))
    assert bool(opinions.read(verdicts.line_events(item)).disputes) == disputed
