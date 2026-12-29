"""Upgrade from data an earlier version left (crosscheck section 12.6).

An earlier version wrote an undo as "what stood after it", not as "which action it took back". Where its
history cannot be read as actions, what it showed stands, never as a pass: a pass waits for a person with
``legacy_history``, and the operation status counts those photos and line records.
"""
from __future__ import annotations

import json

import pytest

from backend.api.v2 import carried, decision_records, inspection, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import forget_index, photo, run_id
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import (
    allow_exception, decide, goodbad, model_pass, passed, stand_in, terminal, upload)
from backend.tests.test_review_verdict_fixes_2026_12_18 import closing_connection

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")


def _line(db):
    return json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])


def _as_earlier_version_left_it(project, run, pid):
    """The photo as the earlier version stored it after a person's reject and that person's undo: the
    automatic pass again, the two history rows, and no record of what the undo took back."""
    with closing_connection(inspection.home(project) / run_id(run) / "run.sqlite") as db:
        db.execute("delete from decision_actions where pid=?", (pid,))
        db.execute("update photos set decision=null, reviewer=null, reviewedAt=null where id=?", (pid,))
        details = json.loads(db.execute("select details from evidence where pid=?", (pid,)).fetchone()[0] or "{}")
        for key in ("needsReview", "blockOnUndo", "returnedFor", "previousDecision", "legacyHeld"):
            details.pop(key, None)
        details["needsReview"] = False   # every version wrote this one: evidence without it cannot be read (R7-1)
        db.execute("update evidence set details=? where pid=?", (json.dumps(details), pid))
        assert [row[:2] for row in db.execute(
            "select revision,event from decisions where pid=? order by revision", (pid,))] == [(1, "decision"), (2, "undo")]
        db.commit()


def test_an_earlier_versions_undo_that_left_an_automatic_pass_is_held_and_counted(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "이전 판의 되돌리기")
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200  # the stored evaluation lets the model pass by itself
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    assert passed(api, run) == 2
    assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200
    undone = api.delete(f"{run}/photos/1/decision", params=dict(revision=1, policyRevision=summary["policyRevision"]))
    assert undone.status_code == 200, undone.text
    # A line record the earlier version passed again after a person's reject and undo.
    data = png(dot=7)
    item = line_pass(project, monkeypatch, data, "part-legacy")
    assert item["verdict"] == "합격"
    with decision_records.connection(store.v2_dir(project)) as db:
        stored = _line(db)
        stored["overrideHistory"] = [
            dict(event="decision", actor="admin", at="2026-12-10T00:01:00+00:00", revision=1, decision="NG"),
            dict(event="undo", actor="admin", at="2026-12-10T00:02:00+00:00", revision=2, decision=None, previous="NG")]
        for key in ("initialVerdict", "initialReasons", "initialCarriedDecision", "legacyState", "humanVerdict"):
            stored.pop(key, None)
        stored.update(verdict="합격", reasons=["OK"])
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(stored),))
    _as_earlier_version_left_it(project, run, 1)
    assert api.get(base + "/operations-status").json().get("legacyHistoryHeld") is None

    forget_index(project)  # the first start of this version reads every inspection again
    carried.ensure(project)

    held, kept = photo(api, run, 1), photo(api, run, 2)
    assert held["decision"] is None and held["needsReview"] and held["returnedFor"] == "legacy_history", held
    assert not kept["needsReview"], kept  # nobody acted on it: the model's pass stands
    assert passed(api, run) == 1
    queue = api.get(base + "/review").json()["items"]
    assert any(str(entry.get("photoId")) == "1" and entry.get("run") == run_id(run) for entry in queue), queue
    assert any(entry["id"] == "line/line-pass" for entry in queue), queue
    with decision_records.connection(store.v2_dir(project)) as db:
        record = _line(db)
    assert (record["verdict"], record["reasons"]) == ("재검", ["legacy_history"]), record
    status = api.get(base + "/operations-status").json()["legacyHistoryHeld"]
    assert (status["photos"], status["lines"]) == (1, 1) and status["at"], status

    # Reading again counts nothing twice, and a person's decision settles the photo as usual.
    forget_index(project)
    carried.ensure(project)
    status = api.get(base + "/operations-status").json()["legacyHistoryHeld"]
    assert (status["photos"], status["lines"]) == (1, 1), status
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "OK", photo(api, run, 1)["decisionRevision"]).status_code == 200
    assert passed(api, run) == 2
