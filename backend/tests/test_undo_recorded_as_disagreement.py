"""An undo pressed on someone else's decision is recorded as a disagreement, and says so before and after.

A person can take back only their own decision (``verdicts`` rule 1). Pressing undo on another person's
decision records a disagreement with it: that decision keeps its weight and the photo or line record waits
for a person. The decision record names the entry ``disagreement``, not ``undo``; the photo tells the person
asking what their undo would record (``undoRecords``), so the review screen can say it before they confirm;
and the assistant's approval card carries the same (``recordedAs``).
"""
from __future__ import annotations

import json

import pytest

from backend.api.v2 import decision_records, inspection, line_inference, store
from backend.assistant import decision_preview
from backend.assistant.runtime import approval_target
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import photo, run_id
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, model_pass, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


def stored(project, decision):
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])


def as_person(monkeypatch, person, call):
    with monkeypatch.context() as acting:
        acting.setattr(inspection, "actor", lambda request: person)
        return call()


def test_an_undo_on_someone_elses_inspection_decision_is_recorded_and_shown_as_a_disagreement(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    pid, base, project = goodbad(app.state.core, api, "다른 사람의 판정 되돌리기")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part-a.png", "part-b.png"])
    summary = terminal(api, run)
    jid = run_id(run)
    for number in (1, 2):
        made = as_person(monkeypatch, "alice", lambda: decide(api, run, summary, number, "NG", 0))
        assert made.status_code == 200, made.text
        assert made.json()["undoRecords"] == "undo"

    # What an undo would record depends on who asks: the author takes back, anyone else disagrees.
    assert as_person(monkeypatch, "alice", lambda: photo(api, run, 1))["undoRecords"] == "undo"
    assert as_person(monkeypatch, "bob", lambda: photo(api, run, 1))["undoRecords"] == "disagreement"

    # The assistant's card says the same before the person approves.
    def card(person, number):
        revision = photo(api, run, number)["decisionRevision"]
        target = approval_target("undo_inspection", {"project_id": pid, "jid": jid, "pid": number,
                                                     "revision": revision,
                                                     "policyRevision": summary["policyRevision"]})
        user = dict(id=person, username=person, administrator=True)   # as the session gives it
        return decision_preview.decision_preview(app.state.core, user, "undo_inspection", target)["review"]["recordedAs"]

    assert card("alice", 1) == "undo"
    assert card("bob", 1) == "disagreement"

    def undo(person, number):
        revision = photo(api, run, number)["decisionRevision"]
        return as_person(monkeypatch, person, lambda: api.delete(
            f"{run}/photos/{number}/decision",
            params=dict(revision=revision, policyRevision=summary["policyRevision"])))

    own = undo("alice", 1)
    assert own.status_code == 200, own.text
    other = undo("bob", 2)
    assert other.status_code == 200, other.text
    disputed = other.json()
    assert disputed["decision"] is None and disputed["needsReview"], disputed
    assert disputed["undoRecords"] is None   # nothing decided stands to take back

    own_entry = stored(project, f"{jid}-1")["overrideHistory"][-1]
    other_entry = stored(project, f"{jid}-2")["overrideHistory"][-1]
    assert own_entry["event"] == "undo" and own_entry["actor"] == "alice", own_entry
    assert other_entry["event"] == "disagreement" and other_entry["actor"] == "bob", other_entry
    assert other_entry["previous"] == "NG" and other_entry["decision"] is None, other_entry
    # The disagreement is not read as a person's direct decision, nor offered as one.
    assert not decision_records._direct_change(other_entry)

    # The run's own history, which the report's change table lists, names the entry as what it was.
    with inspection.connection(inspection.receipt(project, jid)) as db:
        events = dict(db.execute("select pid, event from decisions where revision=2").fetchall())
    assert events == {1: "undo", 2: "disagreement"}, events


@pytest.mark.usefixtures("opened_release")
def test_an_undo_on_someone_elses_line_decision_is_recorded_as_a_disagreement(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    pid, base, project = goodbad(app.state.core, api, "다른 사람의 라인 판정 되돌리기")
    stand_in(monkeypatch, model_pass)
    line_pass(project, monkeypatch, png(dot=0), "part-1")
    url = f"{base}/line-decisions/line-pass/confirmation"

    def confirm(person, revision, verdict):
        return as_person(monkeypatch, person, lambda: api.put(url, json=dict(revision=revision, verdict=verdict)))

    assert confirm("alice", 0, "NG").json()["verdict"] == "불합격"
    record = stored(project, "line-pass")
    assert line_inference.undo_records(record, "alice") == "undo"
    assert line_inference.undo_records(record, "bob") == "disagreement"

    def card(person):
        target = dict(project_id=pid, decision_id="line-pass", verdict=None, revision=1)
        return decision_preview._from_line(json.dumps(record), target, dict(username=person)).get("recordedAs")

    assert card("alice") == "undo"
    assert card("bob") == "disagreement"

    disputed = confirm("bob", 1, None)
    assert disputed.status_code == 200, disputed.text
    assert disputed.json()["verdict"] == "재검", disputed.json()
    entry = stored(project, "line-pass")["overrideHistory"][-1]
    assert entry["event"] == "disagreement" and entry["actor"] == "bob", entry
    assert entry["act"]["kind"] == "disagree" and entry["act"]["via"] == "undo", entry
    assert not decision_records._direct_change(entry)


def test_what_an_earlier_version_left_under_the_persons_own_name_is_not_taken_back(server, monkeypatch):  # noqa: F811
    """The person's own name on a decision is not enough: when the photo's history holds rows an earlier
    version wrote and what stands is what that version left, an undo is a disagreement with it, and the
    photo says so as the undo does."""
    from backend.tests.test_review_verdict_fixes_2026_12_18 import closing_connection

    app, api = server
    _, base, project = goodbad(app, api, "이전 판이 남긴 자기 판정")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part-a.png", "part-b.png"])
    summary = terminal(api, run)
    jid = run_id(run)
    for number in (1, 2):
        assert decide(api, run, summary, number, "NG", 0).status_code == 200
    # Photo 1: changed to a pass and that change taken back, as an earlier version wrote it (no actions).
    with closing_connection(inspection.home(project) / jid / "run.sqlite") as db:
        rejected = db.execute("select decision,reviewer,reviewedAt from photos where id=1").fetchone()
        facts = db.execute("select details from evidence where pid=1").fetchone()
    assert decide(api, run, summary, 1, "OK", 1, override=True).status_code == 200
    back = api.delete(f"{run}/photos/1/decision", params=dict(revision=2, policyRevision=summary["policyRevision"]))
    assert back.status_code == 200, back.text
    with closing_connection(inspection.home(project) / jid / "run.sqlite") as db:
        db.execute("delete from decision_actions where pid=1")
        # That version let the reject stand again. Now an undo leaves its author no earlier statement (ruling of
        # 2026-12-23), so its result is written here as it was stored then.
        db.execute("update photos set decision=?,reviewer=?,reviewedAt=? where id=1", tuple(rejected))
        db.execute("update evidence set details=? where pid=1", tuple(facts))
        db.commit()
    earlier, current = photo(api, run, 1), photo(api, run, 2)
    assert earlier["decision"] == "NG" and earlier["reviewer"] == current["reviewer"], (earlier, current)
    assert earlier["undoRecords"] == "disagreement", earlier
    assert current["undoRecords"] == "undo", current
    undone = api.delete(f"{run}/photos/1/decision",
                        params=dict(revision=earlier["decisionRevision"], policyRevision=summary["policyRevision"]))
    assert undone.status_code == 200, undone.text
    assert undone.json()["decision"] is None and undone.json()["needsReview"], undone.json()
    with inspection.connection(inspection.receipt(project, jid)) as db:
        last = db.execute("select event from decisions where pid=1 order by revision desc limit 1").fetchone()[0]
    assert last == "disagreement"
