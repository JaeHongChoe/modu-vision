"""An action of an inspection and the decision record's entry of the same action that say something else (R326): what the row
allows cannot tell which of two true forms was written there, only the other copy can."""

# ruff: noqa: F811  (fixtures)
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records, inspection, store
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_carried_decisions import ledger
from backend.tests.test_copy_folders_follow_2026_12_23 import REVIEW
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_secondcheck_undo_2026_12_24 import kept_actions, listed, set_action, undo_photo
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_unreadable_action_2026_12_25 import (
    in_every_place, restored, second_check, started_again, three_people,
)

GOOD = dict(kind="disagree", via="decide", verdict="NG", opinion="OK")
RETURNED = dict(kind="return", reason="source_changed")
# What people do; the row and the text over its action, a true form of that row; what somebody does then, which is refused on
# the whole history as well; and a row whose time is moved to after the last one.
OPENED = {
    "a good in the place of an undo": ("A:NG B:undo M:settle", 2, GOOD, "", None),
    "a return in the place of an undo": ("A:NG B:OK A:undo", 3, RETURNED, "M:settle", None),
    "an objection to an older decision": ("A:NG A:OK B:NG M:settle", 3, dict(kind="disagree", via="second", verdict="NG", target=1), "", 2),
}


def damaged(reviewers, monkeypatch, name):
    before, row, text, then, moved = OPENED[name]
    case, act = three_people(reviewers, monkeypatch)
    for step in before.split():
        act(step).raise_for_status()
    assert set(in_every_place(case).values()) == {REVIEW}
    own = json.loads(kept_actions(case.project, case.run, 1)[row])
    set_action(case.project, case.run, 1, row, json.dumps(dict(text, seq=own["seq"])))
    if moved:
        with inspection.connection(case.root) as db:
            db.execute("update decisions set at=(select max(at) from decisions)||'' where revision=?", (moved,))
            db.commit()
    return case, act, then


@pytest.mark.parametrize("name", OPENED)
def test_no_true_form_in_the_place_of_another_makes_a_pass(reviewers, monkeypatch, name):
    case, act, then = damaged(reviewers, monkeypatch, name)
    places = [in_every_place(case)]
    for step in then.split():
        assert act(step).status_code == 409
        places.append(in_every_place(case))
    exits.compared_again(case)
    places.append(in_every_place(case))
    # An undo that nobody can read takes nothing back: a reject before it stands again.
    assert all(len(found) == 14 and set(found.values()) <= {REVIEW, exits.REJECT} for found in places), places


UNDONE = "A:OK A:undo A:OK"   # and the undo of it that says a return: the pass above it stands on what nobody can show
AWAY = "record_unmatched"


def undone(reviewers, monkeypatch):
    case, act = three_people(reviewers, monkeypatch, check=0)
    for step in UNDONE.split():
        act(step).raise_for_status()
    whole = kept_actions(case.project, case.run, 1)[2]
    set_action(case.project, case.run, 1, 2, json.dumps(dict(RETURNED, seq=json.loads(whole)["seq"])))
    return case, act, whole


def marks(case):
    with inspection.connection(case.root) as db:
        there = db.execute("select 1 from sqlite_master where name='doubted_values'").fetchone()
        return [tuple(row) for row in db.execute("select * from doubted_values order by pid,place")] if there else []


def entries(case):
    return ledger(case.api, case.base)[case.id]["overrideHistory"]


def test_a_mark_says_what_both_said_and_outlives_what_comes_after(reviewers, monkeypatch, tmp_path_factory):
    # Where an installation keeps its jobs: in the folder that is backed up.
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(store.v2_dir(reviewers[3]).parents[2] / "state"))
    case, _, whole = undone(reviewers, monkeypatch)
    said, damaged_text = entries(case)[1], kept_actions(case.project, case.run, 1)[2]
    older = tmp_path_factory.mktemp("older") / "run.sqlite"
    with closing(sqlite3.connect(case.root / "run.sqlite")) as db, closing(sqlite3.connect(older)) as copy:
        db.backup(copy)
    exits.compared_again(case)
    (kind, pid, place, here, record, at), = first = marks(case)
    assert (kind, pid, place, here) == ("action", 1, "2", damaged_text) and datetime.fromisoformat(at).tzinfo is not None
    assert json.loads(record)["act"] == said["act"] and said["act"]["kind"] == "undo"
    assert (entries(case)[1]["act"], entries(case)[1]["doubted"]) == (None, True)
    # Another comparison, an ordinary start, and the old text put back: the first mark stays, and the photo waits.
    exits.compared_again(case)
    started_again(case)
    assert started_again(case) == []
    set_action(case.project, case.run, 1, 2, whole, damage=False)
    exits.compared_again(case)
    assert marks(case) == first and set(in_every_place(case).values()) == {REVIEW}
    # The inspection as it was before the mark: the record says that its action was doubted.
    with closing(sqlite3.connect(older)) as copy, closing(sqlite3.connect(case.root / "run.sqlite")) as db:
        copy.backup(db)
    assert marks(case) == []
    exits.compared_again(case)
    assert [mark[:4] for mark in marks(case)] == [first[0][:4]] and set(in_every_place(case).values()) == {REVIEW}
    there = restored(case, tmp_path_factory.mktemp("elsewhere"), monkeypatch)
    assert ledger(there.api, there.base)[case.id]["verdict"] == REVIEW
    assert listed(there.api, there.run)[1]["decision"] is None


@pytest.mark.parametrize("found", ["by the act", "by a comparison"])
def test_nothing_but_a_reject_is_stored_on_a_doubted_photo(reviewers, monkeypatch, found):
    case, act, _ = undone(reviewers, monkeypatch)
    if found == "by a comparison":
        exits.compared_again(case)
        assert marks(case)
    before = kept_actions(case.project, case.run, 1)
    for step in ("A:OK", "B:undo", "M:undo"):
        answer = act(step)
        assert (answer.status_code, answer.json()["code"]) == (409, AWAY), answer.text
    assert kept_actions(case.project, case.run, 1) == before and len(marks(case)) == 1   # by the comparison after the first
    act("B:NG").raise_for_status()
    assert len(marks(case)) == 1 and set(in_every_place(case).values()) == {exits.REJECT}
    exits.compared_again(case)
    assert len(marks(case)) == 1 and set(in_every_place(case).values()) == {exits.REJECT}
    assert act("A:OK").status_code == act("B:undo").status_code == 409


def test_an_agreement_asks_the_record(reviewers, monkeypatch):
    case, act, _ = undone(reviewers, monkeypatch)
    second = second_check(case)
    second("claim", 3).raise_for_status()
    answer = second("agree", 3, visibleMs=600)
    assert (answer.status_code, answer.json()["code"]) == (409, AWAY), answer.text
    # What is refused leaves no mark. The next request compares this inspection, although its change mark did not move.
    assert marks(case) == []
    assert set(in_every_place(case).values()) == {REVIEW} and len(marks(case)) == 1


def test_a_region_answer_asks_the_record(reviewers, monkeypatch):
    case = exits.Case(reviewers, monkeypatch).by_person_with_region()
    undo_photo(case.api, case, listed(case.api, case.run)[1]["decisionRevision"]).raise_for_status()
    row = max(kept_actions(case.project, case.run, 1))
    set_action(case.project, case.run, 1, row, json.dumps(dict(RETURNED, seq=json.loads(
        kept_actions(case.project, case.run, 1)[row])["seq"])))
    with pytest.raises(AssertionError, match=AWAY):
        exits.answer_region(case, case.other, "confirm")


def test_the_record_is_not_written_over_a_difference(reviewers, monkeypatch):
    """What the server does by itself (a repeat that goes back) writes the record without a person's act and without a
    comparison: the difference is marked in that transaction."""
    case, _, _ = undone(reviewers, monkeypatch)
    with inspection.connection(case.root) as db:
        decision_records.attach(db, store.v2_dir(case.project))
        decision_records.begin_run_write(db, case.root)
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        decision_records.run_record(db, case.root, case.project["id"], spec, 1)
        db.commit()
    assert len(marks(case)) == 1 and entries(case)[1]["doubted"] is True


@pytest.mark.parametrize("steps", ["A:NG B:undo M:settle", "A:NG B:OK A:undo", "A:NG A:OK B:NG M:settle", "A:OK B:NG A:undo B:undo"])
def test_no_whole_history_is_marked(reviewers, monkeypatch, steps):
    case, act = three_people(reviewers, monkeypatch)
    for step in steps.split():
        act(step)
    exits.compared_again(case)
    assert marks(case) == []


def test_a_record_of_an_earlier_version_says_nothing_against_an_action(reviewers, monkeypatch):
    """The versions before 2026-12-19 wrote no act: that limit stays (``doubted_values``)."""
    case, _, _ = undone(reviewers, monkeypatch)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.decisions set body=json_remove(body,'$.overrideHistory[1].act') where id=?", (case.id,))
    exits.compared_again(case)
    assert marks(case) == []


@pytest.mark.parametrize("check", [0, 100])
@pytest.mark.parametrize("then", ["A:NG", "B:NG", "A:undo", "B:undo"])
def test_what_an_act_writes_beside_a_row_without_an_action_is_not_a_difference(reviewers, monkeypatch, then, check):
    """The actions of the photo are gone and the record still has them. The next act writes beside the last row what was left
    there: nobody found that in the file, so the act is stored, a reject above all, and nothing is marked."""
    case, act = three_people(reviewers, monkeypatch, check=check)
    for step in ("A:OK", "A:NG", "A:undo"):
        act(step).raise_for_status()
    with inspection.connection(case.root) as db:
        db.execute("delete from decision_actions where pid=1")
    if then == "A:NG":
        exits.compared_again(case)
        assert marks(case) == []
    answer = act(then)
    if then.endswith("NG"):
        assert answer.status_code == 200 and set(in_every_place(case).values()) == {exits.REJECT}, answer.text
    assert answer.status_code != 503, answer.text
    exits.compared_again(case)
    assert marks(case) == []


def test_an_entry_that_no_version_wrote_marks_nothing(reviewers, monkeypatch):
    case, act = three_people(reviewers, monkeypatch, check=0)
    act("A:NG").raise_for_status()
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory[0].act.kind','x') where id=?", (case.id,))
    exits.compared_again(case)
    assert marks(case) == [] and set(in_every_place(case).values()) == {exits.REJECT}
