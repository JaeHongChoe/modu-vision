"""An action of an inspection and the decision record's entry of the same action that say something else (R326): what the row
allows cannot tell which of two true forms was written there, only the other copy can."""

# ruff: noqa: F811  (fixtures)
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import json
import sqlite3

import pytest

from backend.api.v2 import carried, decision_records, inspection, store
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_api_v2 import save_good_label
from backend.tests.test_carried_decisions import ledger
from backend.tests.test_copy_folders_follow_2026_12_23 import REVIEW
from backend.tests.test_crosscheck_verdict import decide, look, stand_in, stored_evaluation_pass, terminal, upload  # noqa: F401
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


def test_a_marked_photo_gets_the_reject_that_the_older_file_does_not_know(reviewers, monkeypatch, tmp_path_factory):
    """Both at once: the file is put back from before a reject, and an action in it says something else than the record."""
    case, act, _ = undone(reviewers, monkeypatch)
    older = tmp_path_factory.mktemp("older") / "run.sqlite"
    with closing(sqlite3.connect(case.root / "run.sqlite")) as db, closing(sqlite3.connect(older)) as copy:
        db.backup(copy)
    act("B:NG").raise_for_status()
    reject = entries(case)[3]
    with closing(sqlite3.connect(older)) as copy, closing(sqlite3.connect(case.root / "run.sqlite")) as db:
        copy.backup(db)
    assert marks(case) == [] and len(kept_actions(case.project, case.run, 1)) == 3   # without the reject
    for _ in range(3):
        exits.compared_again(case)
        assert [mark[:3] for mark in marks(case)] == [("action", 1, "2")]
        assert set(in_every_place(case).values()) == {exits.REJECT}
        said = entries(case)
        assert [entry["decision"] for entry in said] == ["OK", None, "OK", "NG"] and said[3]["actor"] == reject["actor"]
        assert (said[1]["act"], said[1]["doubted"]) == (None, True)
    assert act("B:undo").status_code == act("A:OK").status_code == 409


@pytest.mark.parametrize("steps, row", [("A:NG B:OK A:undo", 1), ("A:NG B:OK A:undo", 2), ("A:NG B:OK A:undo", 3), ("A:NG B:undo", 2)])
def test_a_marked_photo_stays_what_it_is_at_every_later_comparison(reviewers, monkeypatch, steps, row):
    """The record that says ``doubted`` explains no reject away (``record_recovery._explains``), and the index was written with
    it: the next comparison finds nothing that is missing."""
    case, act = three_people(reviewers, monkeypatch, check=0)
    for step in steps.split():
        act(step).raise_for_status()
    own = json.loads(kept_actions(case.project, case.run, 1)[row])
    text = dict(kind="legacy", seq=own["seq"], state=dict(verdict="REVIEW", decision=entries(case)[row - 1]["decision"], reviewer=None, reviewedAt=None))
    set_action(case.project, case.run, 1, row, json.dumps(text))
    said = []
    for _ in range(3):
        exits.compared_again(case)
        said.append((in_every_place(case), len(entries(case)), len(marks(case))))
    assert said[0] == said[1] == said[2] and exits.PASS not in said[0][0].values(), said


# ------------------------------------------------------------------ what a refused act asks for while a comparison runs

def test_what_a_refused_act_names_while_a_comparison_runs_is_compared_after_it(reviewers, monkeypatch):
    case, _, _ = undone(reviewers, monkeypatch)
    rebuild, meanwhile = carried.rebuild, [lambda: carried.ask_again(store.v2_dir(case.project), case.root.name, read=True)]

    def slow(*given, **named):
        rebuild(*given, **named)
        if meanwhile:
            meanwhile.pop()()   # this inspection was looked at already, and its change mark did not move

    monkeypatch.setattr(carried, "rebuild", slow)
    started_again(case)
    assert not meanwhile
    assert set(in_every_place(case).values()) == {REVIEW} and len(marks(case)) == 1
    assert carried.ready(case.project) and str(store.v2_dir(case.project)) not in carried._read_again


def test_what_a_refused_act_named_is_asked_again_when_the_comparison_fails(reviewers, monkeypatch):
    case, act, _ = undone(reviewers, monkeypatch)
    rebuild, asked = carried.rebuild, []

    def failing(project, **named):
        asked.append(set(named["gaps"]))
        if len(asked) == 1:
            raise OSError("the disk")
        rebuild(project, **named)

    monkeypatch.setattr(carried, "rebuild", failing)
    monkeypatch.setattr(carried, "RETRY_SECONDS", 0)
    assert act("M:undo").status_code == 409
    with pytest.raises(OSError):
        carried.ensure(case.project)
    assert marks(case) == []
    assert set(in_every_place(case).values()) == {REVIEW} and len(marks(case)) == 1
    assert asked[:2] == [{case.root.name}] * 2 and str(store.v2_dir(case.project)) not in carried._read_again


# ------------------------------------------------------------------ another opinion that is the first one

@pytest.mark.parametrize("verdict, answered", [("OK", (422, "invalid_decision")), ("banana", (422, "invalid_decision")), ("NG", (200, None)), (None, (200, None))])
def test_another_opinion_is_another_word(reviewers, monkeypatch, verdict, answered):
    case, act = three_people(reviewers, monkeypatch)
    act("A:OK").raise_for_status()
    second = second_check(case)
    second("claim").raise_for_status()
    before = kept_actions(case.project, case.run, 1)
    answer = second("disagree", **({} if verdict is None else dict(verdict=verdict)))
    assert (answer.status_code, answer.json().get("code")) == answered, answer.text
    assert (kept_actions(case.project, case.run, 1) == before) is (answered[0] != 200)
    assert not listed(case.api, case.run)[1].get("rejectOnly")


@pytest.mark.parametrize("verdict", ["OK", "NG", "banana", None])
def test_a_blind_check_answers_the_same_whatever_the_other_opinion_says(reviewers, monkeypatch, verdict):
    """Two answers would tell the first opinion, which whoever holds the check is not shown, a manager neither. (An inspector
    does not even learn that there is one.)"""
    case, act = three_people(reviewers, monkeypatch)
    act("A:OK").raise_for_status()
    said, given = second_check(case, blind=True), {} if verdict is None else dict(verdict=verdict)
    assert said("disagree", **given).status_code == 404
    send = lambda action, **more: case.api.post(case.base + "/review/actions", json=dict(  # noqa: E731
        item=f"second/inspection/{case.id}/1", action=action, **more))
    send("claim").raise_for_status()
    answer = send("disagree", **given)
    assert (answer.status_code, answer.json()["code"]) == (409, "blind_second_check"), answer.text


@pytest.mark.parametrize("verdict, status", [("OK", 422), ("NG", 200), (None, 200)])
def test_another_opinion_in_a_sorting_inspection_is_another_class(reviewers, monkeypatch, verdict, status):
    api, other, base, project = reviewers
    save_good_label(api, base, None).raise_for_status()   # no label means good here
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    stand_in(monkeypatch, lambda name: dict(prediction="OK", confidence=.99, verdict=None))
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", listed(api, run)[1]["decisionRevision"], override=True).raise_for_status()
    item, = [found for found in other.get(base + "/review").raise_for_status().json()["items"] if found["kind"] == "second"]
    assert item["sorting"]
    look(other, run, 1)
    send = lambda action, **more: other.post(base + "/review/actions", json=dict(item=item["id"], action=action, **more))  # noqa: E731
    send("claim").raise_for_status()
    answer = send("disagree", **({} if verdict is None else dict(verdict=verdict)))
    assert answer.status_code == status and (status == 200 or answer.json()["code"] == "invalid_decision"), answer.text
