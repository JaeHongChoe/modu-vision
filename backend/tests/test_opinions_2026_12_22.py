"""Who holds which opinion about a part (``opinions``): a defect opinion ends only when its author takes it back or
when two people with different, identifiable accounts said good in so many words; good is never inferred."""
from __future__ import annotations

import pytest

from backend.api.v2 import decision_records, opinions, store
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
        row = dict(actor=actor, at=at(index), revision=index + 1, event=names[kind], act=act,
                   decision=verdict if kind in ("decide", "agree", "settle") else None)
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
]


@pytest.mark.parametrize("photo", (False, True), ids=("line", "photo"))
@pytest.mark.parametrize("acts,held,counts", CASES)
def test_what_each_person_says_and_whether_a_defect_still_counts(acts, held, counts, photo):
    row = record(entries(*acts, photo=photo), photo=photo)
    assert said(opinions.standing_opinions(row, {})) == held
    assert opinions.defect_opinion_stands(row, {}) is counts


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
    key = "second/inspection/r-1/1"
    return {"reviewResults": {key: dict(dict(id=key, item=key, run="r", photoId="1", kind="second", source="inspection",
            decision="OK", firstReviewer=first, action=action, who=who, at=at(30)), **more)}}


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
