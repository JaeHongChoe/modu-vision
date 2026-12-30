"""What a person's good on a line record rests on (R15, R30), and what a damaged sample assignment of an inspected photo
leaves behind when somebody rejected the photo (R469)."""
import json

import pytest

from backend.api.v2 import decision_records, field_evidence, inspection, shown, store
from backend.tests.photo_shown import keep_line_photo, look, look_line
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import later_condition  # noqa: F401  (fixture)
from backend.tests.test_settled_agreement_2026_12_23 import PASS, REVIEW, inspected, plant, says  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unmatched_records_2026_12_23 import UNREAD, stored, without_its_key

LINE = "line-pass"
STATED = dict(partChecked=True, note="부품을 직접 확인했습니다.")
WHY = "부품을 다시 확인했습니다."


def told(api, base):
    return ledger(api, base)[LINE]["verdict"]


def asks(api, base):
    """What the page is told: does a good need the statement?"""
    return api.get(f"{base}/line-decisions/{LINE}/pass-basis").raise_for_status().json()["statement"]


def refused(answer):
    return answer.status_code, answer.json().get("code")


# ------------------------------------------------------------------ R15: a good on the pass that the line was given


@pytest.mark.usefixtures("opened_release")
def test_r15_a_pass_that_stands_is_confirmed_without_a_statement(reviewers, line):  # noqa: F811
    api, _, base, project = reviewers
    percent(api, base, 0)
    assert told(api, base) == PASS and asks(api, base) is False
    api.put(line[0], json=dict(revision=0, verdict="OK")).raise_for_status()
    assert told(api, base) == PASS


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("held_by", ("its sample assignment", "a condition of its pass"))
def test_r15_a_pass_that_is_held_now_is_confirmed_with_the_statement_only(reviewers, line, later_condition, held_by):  # noqa: F811
    api, _, base, project = reviewers
    percent(api, base, 0)
    if held_by == "its sample assignment":
        without_its_key(project)
    else:
        later_condition()
    assert told(api, base) == REVIEW and asks(api, base) is True
    assert refused(api.put(line[0], json=dict(revision=0, verdict="OK"))) == (422, "part_check_required")
    assert told(api, base) == REVIEW
    api.put(line[0], json=dict(revision=0, verdict="OK", **STATED)).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id=?", (LINE,)).fetchone()[0])
    assert kept["overrideHistory"][-1]["partChecked"] is True


@pytest.mark.usefixtures("opened_release")
def test_r15_with_the_kept_photo_it_rests_on_the_photo_and_no_statement_is_asked_for(reviewers, line, later_condition):  # noqa: F811
    api, _, base, project = reviewers
    percent(api, base, 0)
    keep_line_photo(project, LINE, png(dot=0))
    later_condition()
    assert told(api, base) == REVIEW and asks(api, base) is False
    assert refused(api.put(line[0], json=dict(revision=0, verdict="OK"))) == (422, "photo_not_shown")
    look_line(api, base, LINE)
    api.put(line[0], json=dict(revision=0, verdict="OK")).raise_for_status()


@pytest.mark.usefixtures("opened_release")
def test_r15_a_reject_needs_nothing(reviewers, line, later_condition):  # noqa: F811
    api, _, base, _ = reviewers
    percent(api, base, 0)
    later_condition()
    api.put(line[0], json=dict(revision=0, verdict="NG")).raise_for_status()


# ------------------------------------------------------------------ R30: the settlement of a disagreement as good


def disputed(reviewers, line, photo_kept):  # noqa: F811
    """One person rejects the part, another says it is good, and the settlement is the manager's."""
    api, other, base, project = reviewers
    percent(api, base, 0)
    if photo_kept:
        keep_line_photo(project, LINE, png(dot=0))
        look_line(api, base, LINE)
    other.put(line[0], json=dict(revision=0, verdict="NG")).raise_for_status()
    api.put(line[0], json=dict(revision=1, verdict="OK", **({} if photo_kept else STATED))).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id=?", (LINE,)).fetchone()[0])
    assert kept["reasons"] == ["conflicting_decisions"]
    url = line[0].replace("/confirmation", "/settlement")
    return lambda word="OK", **more: api.put(url, json=dict(revision=2, verdict=word, reason=WHY, **more))


def last(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (LINE,)).fetchone()[0])["overrideHistory"][-1]


def forgets(project):
    """Nobody was sent any photo."""
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(store.v2_dir(project) / shown.FILE)) as db, db:
        db.execute("delete from sent")


@pytest.mark.usefixtures("opened_release")
def test_r30_as_good_rests_on_the_kept_photo(reviewers, line):  # noqa: F811
    api, _, base, project = reviewers
    settle = disputed(reviewers, line, True)
    forgets(project)
    assert refused(settle()) == (422, "photo_not_shown") and last(project)["revision"] == 2
    assert refused(settle(partChecked=True)) == (422, "part_check_not_available")   # there is a photo to look at
    look_line(api, base, LINE)
    settle(visibleMs=900).raise_for_status()
    said = last(project)
    assert (said["event"], said["decision"], said["visibleMs"]) == ("settlement", "OK", 900) and "partChecked" not in said


@pytest.mark.usefixtures("opened_release")
def test_r30_as_good_without_a_photo_rests_on_the_statement(reviewers, line):  # noqa: F811
    api, _, base, project = reviewers
    settle = disputed(reviewers, line, False)
    assert refused(settle()) == (422, "part_check_required") and last(project)["revision"] == 2
    settle(partChecked=True).raise_for_status()
    said = last(project)
    assert (said["event"], said["partChecked"], said["note"], said["reason"]) == ("settlement", True, WHY, WHY)
    _restart(project)
    row = ledger(api, base)[LINE]
    assert row["partCheck"]["note"] == WHY and row["reasons"] == ["settlement_open"]


@pytest.mark.usefixtures("opened_release")
def test_r30_where_the_project_takes_no_statement(reviewers, line, monkeypatch):  # noqa: F811
    _, _, _, project = reviewers
    settle = disputed(reviewers, line, False)
    monkeypatch.setattr(shown, "part_check_allowed", lambda state: False)
    for more in ({}, dict(partChecked=True)):
        assert refused(settle(**more)) == (422, "part_check_off")
    settle("NG").raise_for_status()
    assert last(project)["decision"] == "NG"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("photo_kept", (True, False))
def test_r30_as_defect_needs_neither(reviewers, line, photo_kept):  # noqa: F811
    _, _, _, project = reviewers
    settle = disputed(reviewers, line, photo_kept)
    if photo_kept:
        forgets(project)
    settle("NG").raise_for_status()
    assert last(project)["decision"] == "NG" and "partChecked" not in last(project)


# ------------------------------------------------------------------ R469: the count of the rule after a reject


def counted(plant):  # noqa: F811
    """Does the only rule know of a missed defect, how many photos of its sample wait, and does it let a pass out?"""
    with decision_records.connection(plant.directory) as db:
        (rule,), = db.execute("select key from mes.field_summary").fetchall()
        found = field_evidence.read(db, rule)
        (gate,), = db.execute("select gate from mes.field_policy").fetchall()
    return bool(found["observedPassMiss"]), found["auditPending"], json.loads(gate)["reviewAllNormal"]


def settles(plant, run, word):  # noqa: F811
    row, summary = photo(plant.manager, run), plant.manager.get(run).json()
    if word == "OK":
        look(plant.manager, run, 1)
    plant.manager.post(f"{run}/photos/1/settlement", json=dict(
        decision=word, reason=WHY, revision=row["decisionRevision"], policyRevision=summary["policyRevision"])).raise_for_status()


def takes_back(plant, run):  # noqa: F811
    row, summary = photo(plant.first, run), plant.first.get(run).json()
    plant.first.delete(f"{run}/photos/1/decision", params=dict(
        revision=row["decisionRevision"], policyRevision=summary["policyRevision"])).raise_for_status()


STEPS = {
    "rejected": lambda plant, run: says(plant.first, run, "NG").raise_for_status(),
    "taken back": takes_back,
    "disputed": lambda plant, run: says(plant.second, run, "OK", override=True).raise_for_status(),
    "settled as good": lambda plant, run: settles(plant, run, "OK"),
    "settled as defect": lambda plant, run: settles(plant, run, "NG"),
}
STORIES = (("rejected", "taken back", "rejected"), ("rejected", "disputed", "settled as good"),
           ("rejected", "disputed", "settled as defect"))


def judged(plant, run, how):  # noqa: F811
    """The model passed the photo by itself, and then its assignment is damaged in the inspection and in the ledger
    (``how``; None: it stays whole)."""
    with decision_records.connection(plant.directory) as db, inspection.connection(
            plant.directory / "inspections" / run_id(run)) as home:
        record = stored(plant, run)
        found = dict(record["fieldAssignment"], stream="unsampled", suspended=False, wouldPass=True, automaticPass=True)
        found = UNREAD[how](found) if how else found
        db.execute("begin immediate")
        decision_records.save(db, dict(record, fieldAssignment=found))
        result = json.loads(home.execute("select result from photos where id=1").fetchone()[0])
        home.execute("update photos set result=? where id=1", (json.dumps(dict(result, fieldAssignment=found)),))
    decision_records._uninterpreted.clear()


def goes(plant, story, how):  # noqa: F811
    """After each step, and again after a start: the count, is something left of the assignment, and does the photo wait for
    one that says nothing?"""
    run, seen = inspected(plant), []
    judged(plant, run, how)
    for step in story:
        STEPS[step](plant, run)
        for _ in range(2):
            record = stored(plant, run)
            seen.append((step, counted(plant), record["fieldAssignment"] is not None, decision_records.sample_unreadable(record)))
            _restart(plant.project, service=True)
    return seen


@pytest.mark.parametrize("how", (None, *UNREAD))
@pytest.mark.parametrize("story", STORIES, ids=" then ".join)
def test_r469_a_damaged_assignment_forgets_no_miss_that_a_whole_one_counts(plant, story, how):  # noqa: F811
    """``None``: the same steps on a whole one, which the others are held against."""
    percent(plant.manager, plant.base, 0)
    seen = goes(plant, story, how)
    print(seen)
    for step, (missed, _, everything), kept, waits in seen:
        if step in ("rejected", "settled as defect"):   # while two people disagree a whole one is not asked here (J19)
            assert (missed, everything, kept, waits) == (True, True, True, False), seen
        if step == "settled as good":
            assert not waits, seen
