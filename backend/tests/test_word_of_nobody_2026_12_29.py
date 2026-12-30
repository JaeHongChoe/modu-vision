"""R267. What nobody can read is a word of nobody against passing, and only a manager ends it: also behind an undo in the
form of an earlier version, which closes what people said before it. For a line record the case stands in
``test_first_opinion_join_2026_12_24.py``; here the rows of an inspected photo, of which two forms could always be read as
far as the product was concerned and still name nobody: one that says nothing at all, and a reject without a person."""
import sqlite3

import pytest

from backend.api.v2 import verdicts
from backend.tests.test_carried_decisions import ledger, photo
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import key
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_settlement_2026_12_20 import settle

AT = "2026-12-05T00:00:00+00:00"
BLANK, UNSIGNED = ("decision", None, None, "manager"), ("decision", None, "NG", None)
READ = ("decision", None, "NG", "manager")   # a reject that says whose it is: the undo closes it
UNDONE = {"blank": ("undo", "OK", None, "manager"), "unsigned": ("undo", "NG", None, "manager"), "read": ("undo", "NG", None, "manager")}
FIRST = dict(blank=BLANK, unsigned=UNSIGNED, read=READ)


def earlier(plant, name, *, undone=True):  # noqa: F811
    """An inspected photo with rows of an earlier version, which wrote no action beside them."""
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))
    rows = [FIRST[name], *([UNDONE[name]] if undone else [])]
    with sqlite3.connect(receipt(plant.project, run)) as db:
        db.execute("delete from decision_actions")
        db.execute("delete from decisions")
        db.executemany("insert into decisions(pid,revision,event,previous,decision,actor,at) values(1,?,?,?,?,?,?)",
                       [(at, event, before, after, who, AT) for at, (event, before, after, who) in enumerate(rows, 1)])
        db.execute("update photos set decision=null,reviewer=null,reviewedAt=null")
    db.close()
    _restart(plant.project, upgrade=True)
    return run


def verdict(plant, run):  # noqa: F811
    row = photo(plant.manager, run)
    return row["decision"] or row["verdict"], ledger(plant.manager, plant.base)[key(run)]["verdict"]


@pytest.mark.parametrize("name", ["blank", "unsigned"])
@pytest.mark.parametrize("setting", [0, 100])
def test_two_goods_behind_an_earlier_undo_do_not_end_a_word_of_nobody(plant, name, setting):  # noqa: F811
    run = earlier(plant, name)
    percent(plant.manager, plant.base, setting)
    for person in (plant.first, plant.second):
        says(person, run, "OK").raise_for_status()
        assert verdict(plant, run) == ("REVIEW", "재검")
    _restart(plant.project)
    assert verdict(plant, run) == ("REVIEW", "재검")
    row, summary = photo(plant.manager, run), plant.manager.get(run).json()
    settle(plant.manager, run, summary, "OK", row["decisionRevision"]).raise_for_status()
    assert verdict(plant, run) == ("OK", "합격")   # only the manager ends it


def test_a_reject_that_names_its_author_is_closed_by_that_undo_as_before(plant):  # noqa: F811
    run = earlier(plant, "read")
    says(plant.first, run, "OK").raise_for_status()
    assert verdict(plant, run) == ("OK", "합격")


def test_a_reject_ends_the_wait_as_well(plant):  # noqa: F811
    run = earlier(plant, "blank")
    says(plant.first, run, "NG").raise_for_status()
    assert verdict(plant, run) == ("NG", "불합격")


def event(rev, kind, actor=None, **more):
    return dict(rev=rev, kind=kind, actor=actor, at=AT, seq=None, **more)


@pytest.mark.parametrize("word, kept", [
    (dict(kind="legacy", state=None, unread=True), True), (dict(kind="decide", verdict="NG"), True),
    (dict(kind="disagree", verdict="OK", via="undo"), True), (dict(kind="decide", verdict="NG", actor=" "), True),
    (dict(kind="decide", verdict="NG", actor="somebody"), False), (dict(kind="decide", verdict="OK"), False)])
def test_the_fold_keeps_only_what_is_nobodys_and_against_passing(word, kept):
    events = [event(1, **word), event(2, "legacy", "manager", state=None), event(3, "decide", "first", verdict="OK"),
              event(4, "decide", "second", verdict="OK")]
    assert verdicts.fold(events)["kind"] == ("disputed" if kept else "decided")
    events.append(event(5, "settle", "manager", verdict="OK", reason="checked"))
    assert verdicts.fold(events)["kind"] == "decided"
