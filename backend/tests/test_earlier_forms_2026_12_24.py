"""What earlier versions stored in a form of their own, taken by name: exactly the form their writer gave it, with the
conservative reading (``docs/rebuild/verdictout-report-2026-12-23.md``, section 24). Anything else stays refused."""
from copy import deepcopy

import pytest

from backend.api.v2 import history_entries, opinions, review_claims, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import ABSENT, VALUES, key, second_says, settles, undone
from backend.tests.test_record_recovery_2026_12_23 import stored
from backend.tests.test_settled_agreement_2026_12_23 import PASS, REJECT, REVIEW, checked_at, inspected, plant, says, verdict  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

SINCE = ("verdict", "visibleMs", "afterRevision", "afterRegion")   # what later versions added to the answer


def answer_of(plant, run, revision=1):
    return f"second/inspection/{key(run)}/{revision}"


def as_before(plant, item, change=lambda check: None):
    """The stored answer as the published version wrote it, then changed by ``change``."""
    with store.transaction(plant.project) as state:
        check = state["reviewResults"][item]
        for name in SINCE:
            check.pop(name, None)
        assert check.keys() == review_claims.EARLIER_ANSWERS[1]
        change(check)
        return deepcopy(check)


def outcome(plant, run):
    record = ledger(plant.manager, plant.base)[key(run)]
    return record["verdict"], record.get("secondCheck")


def agreed(plant, word):
    """The first person decides, the second agrees."""
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", word))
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
            if taken(one) != (one == check or name in SHOWN and value is not ABSENT):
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
    return [(entry["event"], entry["act"]["kind"], entry["actor"]) for entry in stored(plant.project, key(run))["overrideHistory"]]


def asked(plant, run):
    return photo(plant.manager, run)["settlement"]["toSettle"]


@pytest.mark.parametrize("setting", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("word", ["OK", "NG"])
def test_a_different_opinion_of_an_earlier_version_is_a_dispute(plant, word, setting):  # noqa: F811
    run, said = differed(plant, word)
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


@pytest.mark.parametrize("later, found", [
    ([], 1),
    ([("undo", None, "second")], 0),       # the version entered it itself: where the photo was in a sample
    ([("decision", "OK", "second")], 0),   # its author decided since
    ([("undo", None, "first"), ("decision", "OK", "first")], 1),
], ids=["it stands alone", "it is in the history", "its author said something else", "the first person said it again"])
def test_which_of_them_are_entered(later, found):
    at = "2026-12-17T01:0{}:00+00:00"
    history = [dict(pid=1, revision=place, event=event, previous=None, decision=decision, actor=actor, at=at.format(place))
               for place, (event, decision, actor) in enumerate([("decision", "OK", "first"), *later], 1)]
    item = "second/inspection/run-1/1"
    check = dict.fromkeys(review_claims.EARLIER_ANSWERS[1]) | dict(
        id=item, item=item, kind="second", source="inspection", run="run", photoId="1", decision="OK", firstReviewer="first",
        who="second", claimedBy="second", at=at.format(9), action="disagree")
    record = dict(source="run", runId="run", rowId=1, decisionId="run-1", overrideHistory=history)
    state = dict(reviewResults={item: check})
    assert opinions.not_entered(record, state) == bool(found)
    assert review_claims.earlier_differences(state) == {"run": {1}}
    assert not opinions.not_entered(record, dict(reviewResults={item: dict(check, more=1)}))
