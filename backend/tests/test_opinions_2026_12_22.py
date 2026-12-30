"""Who holds which opinion about a part (``opinions``): a defect opinion ends only when its author takes it back or
when two other people with different, identifiable accounts said good in so many words after it; good is never inferred."""
from __future__ import annotations

import pytest

from backend.api.v2 import decision_records, opinions, store, verdicts
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import first_pass, percent, second_person


def at(minute):
    return f"2026-12-22T01:{minute:02d}:00+00:00"


def entries(*acts, photo=False):
    """``(actor, kind, verdict, more)`` per action, as the two kinds of record store them."""
    names = dict(decide="decision", agree="decision", settle="settlement", undo="undo", disagree="disagreement")
    out = []
    for index, (actor, kind, verdict, *more) in enumerate(acts):
        act = dict(kind=kind, **({"verdict": verdict} if verdict else {}), **(more[0] if more else {}))
        row = dict(actor=actor, at=at(index), revision=index + 1, act=act, previous=None,
                   decision=verdict if kind in ("decide", "agree", "settle") else None)
        if photo or names[kind] != "decision":
            row["event"] = names[kind]   # a decision on a line record has none
        if "opinion" in act:
            row["opinion"] = act["opinion"]
        out.append(dict(row, pid=1) if photo else row)
    return out


def record(history, *, photo=False, **more):
    return dict(dict(source="run" if photo else "api", decisionId="r-1", runId="r" if photo else None, rowId=1,
                     verdict="재검", humanVerdict=None, overrideHistory=history), **more)


def said(found):
    return [(o.person, o.opinion, o.stated) for o in found]


UNDONE = dict(target=1, via="undo")
CASES = [
    # The finding: a reject, someone's undo of it, and one manager's settlement as good.
    ([("a", "decide", "NG"), ("b", "disagree", "NG", UNDONE), ("m", "settle", "OK")],
     [("a", "NG", True), ("b", None, False), ("m", "OK", True)], True),
    ([("a", "decide", "NG"), ("b", "disagree", "NG", dict(target=1, via="decide", opinion="OK")), ("m", "settle", "OK")],
     [("a", "NG", True), ("b", "OK", True), ("m", "OK", True)], False),
    ([("a", "decide", "NG"), ("a", "undo", None, dict(target=1))], [], False),
    ([("a", "decide", "NG"), ("a", "decide", "OK")], [("a", "OK", True)], False),
    ([("a", "decide", "OK"), ("b", "disagree", "OK", UNDONE)], [("a", "OK", True), ("b", "NG", False)], True),
    ([("a", "decide", "OK"), ("b", "disagree", "OK", UNDONE), ("b", "undo", None, dict(target=2))], [("a", "OK", True)], False),
    ([("a", "decide", "OK"), ("b", "disagree", "OK", dict(target=1, via="second", opinion="NG"))],
     [("a", "OK", True), ("b", "NG", True)], True),
    # Their own word stays when they dispute someone else's.
    ([("a", "decide", "NG"), ("m", "settle", "NG"), ("a", "disagree", "NG", dict(target=2, via="undo"))],
     [("a", "NG", True), ("m", "NG", True)], True),
    # Someone else's undo entry cannot take an opinion back, whatever it names.
    ([("a", "decide", "NG"), ("b", "undo", None, dict(target=1))], [("a", "NG", True)], True),
    # Nobody, the server and a stand-in for no login are not two people; one account written twice is one.
    ([("a", "decide", "NG"), (None, "settle", "OK"), ("m", "settle", "OK")],
     [("a", "NG", True), (None, "OK", True), ("m", "OK", True)], True),
    ([("a", "decide", "NG"), ("process-token", "settle", "OK"), ("m", "settle", "OK")],
     [("a", "NG", True), ("process-token", "OK", True), ("m", "OK", True)], True),
    ([("a", "decide", "NG"), ("m ", "settle", "OK"), ("m", "settle", "OK")], [("a", "NG", True), ("m", "OK", True)], True),
    ([(None, "decide", "NG"), (None, "undo", None, dict(target=1))], [(None, "NG", True)], True),
    # A good said before the defect opinion does not answer it. Said again after it, it counts from there.
    ([("a", "decide", "OK"), ("d", "decide", "NG"), ("m", "disagree", "NG", dict(target=2, via="decide", opinion="OK")),
      ("m", "settle", "OK")], [("a", "OK", True), ("d", "NG", True), ("m", "OK", True)], True),
    ([("a", "decide", "OK"), ("d", "decide", "NG"), ("m", "disagree", "NG", dict(target=2, via="decide", opinion="OK")),
      ("a", "disagree", "NG", dict(target=2, via="decide", opinion="OK"))],
     [("d", "NG", True), ("m", "OK", True), ("a", "OK", True)], False),
    # A dispute without an opinion does not move the place of the earlier good.
    ([("a", "decide", "OK"), ("d", "decide", "NG"), ("a", "disagree", "NG", dict(target=2, via="undo")), ("m", "settle", "OK")],
     [("a", "OK", True), ("d", "NG", True), ("m", "OK", True)], True),
    # Rejected again after being answered: a new defect opinion. Each one is asked on its own.
    ([("d", "decide", "NG"), ("a", "disagree", "NG", dict(target=1, via="decide", opinion="OK")), ("m", "settle", "OK"),
      ("d", "decide", "NG")], [("a", "OK", True), ("m", "OK", True), ("d", "NG", True)], True),
    ([("d", "decide", "NG"), ("a", "disagree", "NG", dict(target=1, via="decide", opinion="OK")), ("e", "decide", "NG"),
      ("m", "settle", "OK")], [("d", "NG", True), ("a", "OK", True), ("e", "NG", True), ("m", "OK", True)], True),
]


def test_a_reject_after_two_people_agreed_on_a_pass_counts():
    """The defect found on a part that the model and two people passed is the miss the evidence has to count. The
    agreement of a photo carries the revision of its decision: the place in the history decides, not the number."""
    row = record(entries(("a", "decide", "OK"), ("d", "decide", "NG"), photo=True), photo=True)
    in_between, after_it = check("c", afterRevision=1, afterRegion=0), check("c", afterRevision=2, afterRegion=0)
    assert said(opinions.standing_opinions(row, in_between)) == [("a", "OK", True), ("c", "OK", True), ("d", "NG", True)]
    assert opinions.defect_opinion_stands(row, in_between)
    assert said(opinions.standing_opinions(row, after_it)) == [("a", "OK", True), ("d", "NG", True), ("c", "OK", True)]
    assert opinions.defect_opinion_stands(row, after_it)   # one other person said good since
    on_the_line = record(entries(("a", "decide", "OK"), ("c", "agree", "OK"), ("d", "decide", "NG")))
    assert opinions.defect_opinion_stands(on_the_line, {})


@pytest.mark.parametrize("photo", (False, True), ids=("line", "photo"))
@pytest.mark.parametrize("acts,held,counts", CASES)
def test_what_each_person_says_and_whether_a_defect_still_counts(acts, held, counts, photo):
    row = record(entries(*acts, photo=photo), photo=photo)
    assert said(opinions.standing_opinions(row, {})) == held
    assert opinions.defect_opinion_stands(row, {}) is counts


GOOD_TOO = dict(target=1, via="decide", opinion="OK")


@pytest.mark.parametrize("photo", (False, True), ids=("line", "photo"))
@pytest.mark.parametrize("acts,undisputed", [
    ([], False),
    ([("a", "decide", "NG")], True),
    ([("a", "decide", "OK")], False),
    # Both orders of a defect opinion and somebody else's good opinion.
    ([("a", "decide", "NG"), ("b", "disagree", "NG", GOOD_TOO)], False),
    ([("b", "decide", "OK"), ("a", "disagree", "OK", dict(target=1, via="second", opinion="NG"))], False),
    ([("b", "decide", "OK"), ("a", "decide", "NG")], False),
    ([("a", "decide", "NG"), ("c", "agree", "NG"), ("b", "disagree", "NG", GOOD_TOO)], False),
    # The good opinion was taken back, or the same person changed their mind.
    ([("b", "decide", "OK"), ("a", "decide", "NG"), ("b", "undo", None, dict(target=1))], True),
    ([("a", "decide", "OK"), ("a", "decide", "NG")], True),
    # Somebody disputed the reject without a word of their own, or it was taken back.
    ([("a", "decide", "NG"), ("b", "disagree", "NG", UNDONE)], False),
    ([("a", "decide", "NG"), ("a", "undo", None, dict(target=1))], False),
])
def test_a_defect_counts_as_evidence_only_while_nobody_says_good(acts, undisputed, photo):
    """The question of whoever counts a found defect in favour of the model: a doubt answers no, in either order."""
    row = record(entries(*acts, photo=photo), photo=photo)
    assert opinions.undisputed_defect_stands(row, {}) is undisputed


def test_a_record_that_cannot_be_read_is_no_evidence():
    row = record(["damaged", *entries(("a", "decide", "NG"))])
    assert opinions.defect_opinion_stands(row, {}) and not opinions.undisputed_defect_stands(row, {})


def test_rows_of_earlier_versions_infer_no_good():
    row = lambda actor, event, decision, previous, revision: dict(  # noqa: E731
        pid=1, actor=actor, event=event, decision=decision, previous=previous, revision=revision, at=at(revision))
    undone_by_other = record([row("a", "decision", "NG", None, 1), row("b", "undo", None, "NG", 2),
                              row("m", "settlement", "OK", None, 3)], photo=True)
    assert said(opinions.standing_opinions(undone_by_other, {})) == [("a", "NG", True), ("b", None, False), ("m", "OK", True)]
    assert opinions.defect_opinion_stands(undone_by_other, {})
    own = record([row("a", "decision", "NG", None, 1), row("a", "undo", None, "NG", 2)], photo=True)
    assert opinions.standing_opinions(own, {}) == ()
    # A second person's disagreement was a decision without a verdict; the first row may have been a repeat.
    disputed = record([row("a", "decision", "OK", None, 1), row("b", "decision", None, "OK", 2)], photo=True)
    assert said(opinions.standing_opinions(disputed, {})) == [("a", "OK", False), ("b", "NG", False)]
    assert opinions.defect_opinion_stands(record(["damaged", row("a", "decision", "NG", None, 2)], photo=True), {})


def test_a_repeated_reject_is_a_defect_opinion_and_a_repeated_pass_is_nobodys_word():
    carried = lambda verdict: dict(sourceRun="s", decision=verdict, reviewer="a", reviewedAt=at(0))  # noqa: E731
    row = record(entries(("m", "settle", "OK")), initialCarriedDecision=carried("NG"))
    assert said(opinions.standing_opinions(row, {})) == [("a", "NG", False), ("m", "OK", True)]
    assert opinions.defect_opinion_stands(row, {})
    assert opinions.standing_opinions(record([], carriedDecision=carried("OK")), {}) == ()


def check(who, first="a", action="agree", **more):
    # J2 (fx-verdict-6, 118fc10ac): an agreement is stored with the value agreed with (``review_queue.review_action``);
    # one without a verdict of its own is no agreement (test_join_fixes_2026_12_23.py). These cases are about where an
    # agreement stands, so theirs is stored as the product stores it now.
    agreed = dict(verdict=more.get("decision", "OK")) if action == "agree" else {}
    key = "second/inspection/r-1/1"
    return {"reviewResults": {key: dict(dict(id=key, item=key, run="r", photoId="1", kind="second", source="inspection",
            decision="OK", firstReviewer=first, action=action, who=who, at=at(30)), **agreed, **more)}}


def test_the_time_of_a_second_check_alone_is_no_second_person():
    """``secondCheckedAt`` names nobody. The agreement counts by who gave it, read from the catalogue."""
    row = record(entries(("a", "decide", "OK"), photo=True),
                 photo=True, verdict="합격", humanVerdict="OK", secondCheckedAt=at(30))
    assert said(opinions.standing_opinions(row, {})) == [("a", "OK", True)]
    assert said(opinions.standing_opinions(row, check("b"))) == [("a", "OK", True), ("b", "OK", True)]
    # Earlier versions compared the two names as they were typed.
    good = lambda state: [o for o in opinions.standing_opinions(row, state) if o.identified]  # noqa: E731
    assert len(good(check("a "))) == 1 and len(good(check("process-token"))) == 1
    assert len(good(check("b", action="disagree"))) == 1 and len(good(check("b", decision="NG"))) == 1


def test_a_caller_that_forgets_what_the_opinions_need_fails():
    with pytest.raises(TypeError):
        opinions.standing_opinions(record([]))
    with pytest.raises(AttributeError):
        opinions.standing_opinions(record([]), None)
    with pytest.raises(KeyError):
        opinions.standing_opinions(dict(overrideHistory=[]), {})


def photo_rows(*acts):
    return record(entries(*acts, photo=True), photo=True)


@pytest.mark.parametrize("clock", (0, 1, 30, 59))
def test_the_clock_places_no_agreement(clock):
    """V2. The time of an agreement says nothing about what came first: the same record reads the same whatever the
    clock said. A good whose place is unknown does not end a defect; a defect whose place is unknown is not ended."""
    later = check("c")
    later["reviewResults"]["second/inspection/r-1/1"]["at"] = at(clock)
    good = photo_rows(("a", "decide", "OK"), ("d", "decide", "NG"), ("b", "disagree", "NG", dict(target=2, via="decide", opinion="OK")))
    assert opinions.defect_opinion_stands(good, later)   # b alone said good after it, as far as anybody can tell
    assert [o.person for o in opinions.standing_opinions(good, later)] == ["a", "c", "d", "b"]
    place = later["reviewResults"]["second/inspection/r-1/1"]
    place.update(afterRevision=2, afterRegion=0)   # recorded: the agreement came after the defect opinion
    assert not opinions.defect_opinion_stands(good, later)
    place.update(afterRevision=1)
    assert opinions.defect_opinion_stands(good, later)
    place.update(afterRevision="2")   # not a place
    assert opinions.defect_opinion_stands(good, later)
    # c agreed with a's reject. It was answered twice since, but c's agreement cannot have come after b's disagreement.
    reject = photo_rows(("a", "decide", "NG"), ("b", "disagree", "NG", dict(target=1, via="decide", opinion="OK")),
                        ("m", "settle", "OK"))
    agreed = check("c", decision="NG")
    agreed["reviewResults"]["second/inspection/r-1/1"]["at"] = at(clock)
    assert not opinions.defect_opinion_stands(reject, agreed)
    # While the reject stood again it may have come as late as that: b's good and m's do not both follow it.
    again = photo_rows(("a", "decide", "NG"), ("b", "disagree", "NG", dict(target=1, via="decide", opinion="OK")),
                       ("b", "undo", None, dict(target=2)), ("m", "disagree", "NG", dict(target=1, via="decide", opinion="OK")))
    assert [o.person for o in opinions.standing_opinions(again, agreed)] == ["a", "c", "m"]


P, F = "OK", "NG"
OVER = lambda target: dict(target=target, via="decide", opinion="OK")  # noqa: E731
AGAINST = lambda target: dict(target=target, via="second", opinion="NG")  # noqa: E731
A_F, A_P = ("a", "decide", F), ("a", "decide", P)
# (what was done, a found defect, a caught defect before the conditions on the first answer, a reject that was not
# needed, a manager can settle). The decided table of 2026-12-23.
TABLE = {
    "nothing": ([], 0, 0, 0, 0),
    "AF AZ": ([A_F, ("a", "undo", None, dict(target=1))], 0, 0, 0, 0),
    "AF": ([A_F], 1, 1, 0, 0),
    "AP AF": ([A_P, A_F], 1, 1, 0, 0),
    "AP": ([A_P], 0, 0, 1, 0),
    "AF AP": ([A_F, A_P], 0, 0, 1, 0),
    "AF BP": ([A_F, ("b", "disagree", F, OVER(1))], 1, 0, 0, 1),
    "AP BF": ([A_P, ("b", "decide", F)], 1, 0, 0, 1),
    "AP BF, said as a second person": ([A_P, ("b", "disagree", P, AGAINST(1))], 1, 0, 0, 1),
    "AF BP BZ": ([A_F, ("b", "disagree", F, OVER(1)), ("b", "undo", None, dict(target=2))], 1, 1, 0, 0),
    "AP BF BZ": ([A_P, ("b", "decide", F), ("b", "undo", None, dict(target=2))], 0, 0, 1, 0),
    "AF, B undoes A's answer": ([A_F, ("b", "disagree", F, UNDONE)], 1, 0, 0, 1),
    "AF BP MP": ([A_F, ("b", "disagree", F, OVER(1)), ("m", "disagree", F, OVER(1))], 0, 0, 1, 1),
    "AF BP, M settles as good": ([A_F, ("b", "disagree", F, OVER(1)), ("m", "settle", P)], 0, 0, 1, 1),
    "AF, B undoes, M settles as good": ([A_F, ("b", "disagree", F, UNDONE), ("m", "settle", P)], 1, 0, 0, 1),
    "AF BP, M settles as defect": ([A_F, ("b", "disagree", F, OVER(1)), ("m", "settle", F)], 1, 0, 0, 1),
    "AP BP MF": ([A_P, ("b", "decide", P), ("m", "decide", F)], 1, 0, 0, 1),
    # The review's two examples of a dispute that disappeared.
    "AF BP BF, A undoes B's answer": ([A_F, ("b", "disagree", F, OVER(1)), ("b", "decide", F), ("a", "disagree", F, dict(target=3, via="undo"))],
                                      1, 0, 0, 1),
    "AP BF, A undoes B's answer, BZ": ([A_P, ("b", "decide", F), ("a", "disagree", F, dict(target=2, via="undo")),
                                        ("b", "undo", None, dict(target=2))], 0, 0, 0, 1),
}


@pytest.mark.parametrize("photo", (False, True), ids=("line", "photo"))
@pytest.mark.parametrize("name", TABLE)
def test_the_table_of_opinions_and_disputes(name, photo):
    acts, found, caught, needless, settle = TABLE[name]
    row = record(entries(*acts, photo=photo), photo=photo)
    said_now = opinions.reading(row, {})
    assert (opinions.defect_opinion_stands(row, {}), opinions.undisputed_defect_stands(row, {}),
            opinions.undisputed_good_stands(row, {}), said_now.can_be_settled) == tuple(map(bool, (found, caught, needless, settle)))
    # ``verdicts`` lets a manager settle by the same reading, from its own events.
    assert verdicts.unsettled(verdicts.fold(opinions._events(row, {}))) is bool(settle)


@pytest.mark.parametrize("ending,still_open", [
    ([], True),
    ([("b", "undo", None, dict(target=2))], False),              # taken back
    ([("b", "disagree", F, OVER(1))], False),                    # the same person says what the part is
    ([("b", "settle", F)], False),
    ([("a", "undo", None, dict(target=1))], True),               # what it disputed is gone; it was not answered
    ([("m", "settle", F)], True),                                # somebody else settles or speaks
    ([("m", "settle", P)], True),
    ([("m", "disagree", F, OVER(1))], True),
    ([("b", "disagree", F, OVER(1)), ("b", "undo", None, dict(target=3))], False),   # after an undo they say nothing
])
def test_what_ends_a_dispute_without_a_word_about_the_part(ending, still_open):
    row = record(entries(A_F, ("b", "disagree", F, UNDONE), *ending))
    now = opinions.reading(row, {})
    assert bool(now.disputes) is still_open
    if still_open:
        assert now.can_be_settled and not now.undisputed_defect and not now.undisputed_good


UNDO = lambda who, target: (who, "undo", None, dict(target=target))  # noqa: E731
# (what was done, who says what then, does a defect count, what stands on a photo the model would pass)
AFTER_AN_UNDO = {
    # The case of the ruling: c's reject is answered by b alone, because a says nothing any more.
    "CF AP AF AZ BP": ([("c", "decide", F), ("a", "disagree", F, OVER(1)), ("a", "decide", F), UNDO("a", 3),
                        ("b", "disagree", F, OVER(1))], [("c", F), ("b", P)], True, None),
    "CF AP AF AZ": ([("c", "decide", F), ("a", "disagree", F, OVER(1)), ("a", "decide", F), UNDO("a", 3)], [("c", F)], True, F),
    # a states it again: now two people said good after c's reject.
    "CF AP AF AZ BP AP": ([("c", "decide", F), ("a", "disagree", F, OVER(1)), ("a", "decide", F), UNDO("a", 3),
                           ("b", "disagree", F, OVER(1)), ("a", "disagree", F, OVER(1))], [("c", F), ("b", P), ("a", P)], False, None),
    # The roles turned: the good is taken back, and the reject before it is not back either.
    "AF AP AZ": ([A_F, A_P, UNDO("a", 2)], [], False, None),
    "AF AP AZ BP": ([A_F, A_P, UNDO("a", 2), ("b", "decide", P)], [("b", P)], False, P),
    "AP AF AZ": ([A_P, A_F, UNDO("a", 2)], [], False, None),
    "AF AF AZ": ([A_F, A_F, UNDO("a", 2)], [], False, None),
    # What the others said stays, a pass as an opinion only.
    "BP AP AF AZ": ([("b", "decide", P), A_P, A_F, UNDO("a", 3)], [("b", P)], False, None),
    # A manager's settlement taken back: their own good before it is gone as well.
    "AF MP, settled as good, MZ": ([A_F, ("m", "disagree", F, OVER(1)), ("m", "settle", P), UNDO("m", 3)], [("a", F)], True, F),
}


@pytest.mark.parametrize("photo", (False, True), ids=("line", "photo"))
@pytest.mark.parametrize("name", AFTER_AN_UNDO)
def test_after_an_undo_a_person_has_no_standing_statement(name, photo):
    acts, says, counts, stands = AFTER_AN_UNDO[name]
    row = record(entries(*acts, photo=photo), photo=photo, initialVerdict="재검", initialReasons=["REVIEW"])
    now = opinions.reading(row, {})
    assert [(o.person, o.opinion) for o in now.opinions] == says
    assert now.defect_counts is counts
    if photo:
        base = dict(known=True, verdict="OK", decision=None, source=None)
        out = verdicts.photo(base, opinions._events(row, {}), {})
        assert (out["decision"], out["needsReview"]) == (stands, stands is None), out
    else:
        assert verdicts.line(row)["verdict"] == {P: "합격", F: "불합격", None: "재검"}[stands]


def test_an_undo_takes_back_nothing_twice():
    """There is no undo of an undo: whoever took their action back has nothing left to take back, and whoever wants the
    earlier word states it again. Pressed on what somebody else said it is a dispute."""
    standing = verdicts.fold(opinions._events(record(entries(A_P, A_F, UNDO("a", 2))), {}))
    assert standing["kind"] is None and verdicts.undo_action(standing, "a") is None
    standing = verdicts.fold(opinions._events(record(entries(("b", "decide", F), A_F, UNDO("a", 2))), {}))
    assert verdicts.undo_action(standing, "a") == (verdicts.DISAGREE, 1)


def test_an_agreement_is_history_after_its_author_takes_a_later_action_back():
    """b agreed with a's pass (kept in the catalogue), then rejected and took the reject back."""
    row = record(photo_rows(A_P, ("b", "decide", F), UNDO("b", 2))["overrideHistory"], photo=True)
    assert [o.person for o in opinions.standing_opinions(row, check("b", afterRevision=1))] == ["a"]
    assert [o.person for o in opinions.standing_opinions(row, check("c", afterRevision=1))] == ["a", "c"]


def test_a_region_taken_back_leaves_no_earlier_good_and_keeps_an_earlier_reject():
    taken = (("b", "r1", "confirm", 1), ("b", "r1", "dismiss", 1))
    assert region_reading(answered(photo_rows(("b", "decide", "OK")), *taken)) == (False, False, False)
    assert region_reading(answered(photo_rows(("b", "decide", "NG")), *taken)) == (True, True, False)


def test_a_repeated_reject_stays_when_its_author_takes_a_later_good_back():
    """The reject stands on the original, where nobody took it back."""
    kept = dict(sourceRun="s", decision="NG", reviewer="a", reviewedAt=at(0))
    row = record(entries(A_P, UNDO("a", 1)), initialCarriedDecision=kept)
    assert [(o.person, o.opinion) for o in opinions.standing_opinions(row, {})] == [("a", "NG")]


def test_a_dispute_that_names_nobody_never_ends():
    row = record(entries(A_F, (None, "disagree", F, UNDONE), (None, "undo", None, dict(target=2)), (None, "decide", F)))
    assert opinions.reading(row, {}).disputes and not opinions.undisputed_defect_stands(row, {})


@pytest.mark.parametrize("after,asked", [
    ([], False),
    ([("c", "disagree", F, OVER(1))], False),                    # the same as was settled
    ([("b", "undo", None, dict(target=2))], False),
    ([("a", "decide", F)], True),                                # another opinion than the settled one
    ([("c", "disagree", P, dict(target=3, via="undo"))], True),  # a new dispute
    ([("m", "undo", None, dict(target=3))], True),               # the settlement itself is taken back
])
def test_a_settlement_is_shown_and_not_asked_again_until_something_else_is_said(after, asked):
    row = record(entries(A_F, ("b", "disagree", F, OVER(1)), ("m", "settle", P), *after))
    now = opinions.reading(row, {})
    assert now.to_settle is asked
    shown = opinions.settlement_state(now)
    if after and after[0][0] == "m":
        assert shown["last"] is None and shown["canSettle"]
    else:
        assert (shown["last"]["decision"], shown["last"]["by"], shown["last"]["disputedSince"]) == ("OK", "m", asked)
    assert opinions.settlement_state(opinions.reading(record([]), {})) is None


# ------------------------------------------------------------------ a region confirmed as a defect (V4)

def answered(row, *answers):
    """``(actor, region, decision, after)`` per answer to a region."""
    return dict(row, regionHistory=[dict(id=index + 1, evidenceHash=region, decision=decision, actor=actor, at=at(index),
                                         after=after) for index, (actor, region, decision, after) in enumerate(answers)])


def region_reading(row):
    now = opinions.reading(row, {})
    return now.defect_counts, now.undisputed_defect, now.undisputed_good


GOODS = (("a", "decide", "OK"), ("c", "decide", "OK"), ("m", "decide", "OK"))


@pytest.mark.parametrize("answers,counts", [
    ([("b", "r1", "confirm", 3)], True),                                       # after every good
    ([("b", "r1", "confirm", 1)], False),                                      # c and m said good after it
    ([("b", "r1", "confirm", 2)], True),                                       # m alone did
    ([("b", "r1", "confirm", None)], True),                                    # nobody can tell when
    ([("a", "r1", "confirm", 0)], False),                                      # c and m; a's own good is none here
    ([("a", "r1", "confirm", 1)], False),
    ([("c", "r1", "confirm", 0)], False),
    ([("b", "r1", "confirm", 3), ("b", "r1", "dismiss", 3)], False),           # taken back by its author
    ([("b", "r1", "confirm", 3), ("d", "r1", "dismiss", 3)], True),            # answered by somebody else
    ([("b", "r1", "confirm", 3), ("b", "r2", "confirm", 3), ("b", "r1", "dismiss", 3)], True),   # another one is left
    ([("b", "r1", "confirm", 3), ("b", "r2", "dismiss", 3)], True),
    ([(None, "r1", "confirm", 3), (None, "r1", "dismiss", 3)], True),          # nobody takes nothing back
    ([("b", "r1", "dismiss", 3)], False),
])
def test_a_confirmed_region_is_its_authors_defect_opinion(answers, counts):
    row = answered(photo_rows(*GOODS), *answers)
    now = opinions.reading(row, {})
    assert now.defect_counts is counts and len(now.counting) == int(counts)   # one found defect, once
    assert not now.undisputed_defect
    assert not (counts and now.undisputed_good)


def test_a_persons_later_good_on_the_photo_does_not_take_their_region_back():
    row = answered(photo_rows(("b", "decide", "NG"), ("b", "decide", "OK")), ("b", "r1", "confirm", 1))
    assert region_reading(row) == (True, False, False)
    assert [(o.person, o.opinion, o.act) for o in opinions.standing_opinions(row, {})] == [("b", "NG", "region")]


def test_a_region_is_no_favourable_evidence_and_does_not_take_the_reject_of_the_photo_away():
    alone = answered(photo_rows(), ("b", "r1", "confirm", 0))
    assert region_reading(alone) == (True, False, False)
    both = answered(photo_rows(("b", "decide", "NG")), ("b", "r1", "confirm", 0), ("c", "r2", "confirm", 1))
    assert region_reading(both) == (True, True, False)
    assert opinions.reading(answered(photo_rows(("a", "decide", "OK")), ("b", "r1", "confirm", 1)), {}).can_be_settled


def test_a_record_without_the_region_history_keeps_the_confirmation_its_region_shows():
    own = dict(evidenceHash="r1", decision="confirm", sourceRun=None, reviewer="b", reviewedAt=at(1))
    assert region_reading(dict(photo_rows(*GOODS), regionDecisions=[own])) == (True, False, False)
    # Repeated from an earlier inspection: nobody's word about this photo.
    repeated = dict(evidenceHash="r1", decision="confirm", sourceRun="s", sourcePhotoId=1)
    assert region_reading(dict(photo_rows(*GOODS), regionDecisions=[repeated])) == (False, False, True)


def test_an_agreement_and_a_region_answer_at_the_same_revision_keep_their_order():
    row = answered(photo_rows(("a", "decide", "OK"), ("c", "decide", "OK")), ("b", "r1", "confirm", 0), ("e", "r2", "confirm", 1))
    order = lambda state: [o.person for o in opinions.standing_opinions(row, state)]  # noqa: E731
    assert order(check("d", afterRevision=1, afterRegion=1)) == ["b", "a", "d", "e", "c"]
    assert order(check("d", afterRevision=1, afterRegion=2)) == ["b", "a", "e", "d", "c"]
    assert order(check("d")) == ["b", "a", "d", "e", "c"]


def ledger_row(project, run):
    import json
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (run_id(run) + "-1",)).fetchone()[0])


def test_the_record_of_a_photo_keeps_what_each_person_meant(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    first = opinions.standing_opinions(ledger_row(project, run), store.metadata(project)[0])
    assert [(o.opinion, o.stated, o.act) for o in first] == [("OK", True, "decide")]
    second_person(other, base, run)
    row, state = ledger_row(project, run), store.metadata(project)[0]
    both = opinions.standing_opinions(row, state)
    assert [(o.opinion, o.stated, o.act, o.identified) for o in both] == [("OK", True, "decide", True), ("OK", True, "agree", True)]
    assert len({o.person for o in both}) == 2


def test_the_blind_verdict_of_a_second_person_is_kept_in_so_many_words(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    second_person(other, base, run, "NG")
    row = ledger_row(project, run)
    act = row["overrideHistory"][-1]["act"]
    assert (act["kind"], act["via"], act["target"], act["verdict"], act["opinion"]) == ("disagree", "second", 1, "OK", "NG")
    held = opinions.standing_opinions(row, store.metadata(project)[0])
    assert [(o.opinion, o.stated) for o in held] == [("OK", True), ("NG", True)]
    assert opinions.defect_opinion_stands(row, store.metadata(project)[0])
