"""Round five fixes (docs/rebuild/crosscheck-verdict-round5-2026-12-22.md): what the cross-check file does not
reach. A first line answer whose comparison cannot be made, a raise of the two-person percentage that reaches
passes already made (their repeats, and their copies in a watch's pass folder), and the numbers the settings
dialog shows before such a raise."""
from __future__ import annotations

import sqlite3

import pytest

from backend.api.v2 import access, carried, line_inference, live_copies, store
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_carried_decisions import photo, three_runs
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    allow_exception, decide, passed, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_enumeration import _restart

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


def percent(api, base, value):
    api.put(base + "/review/settings", json={"secondCheckPercent": value}).raise_for_status()


def raise_preview(api, base, value):
    return api.get(base + "/review/settings/raise", params={"percent": value}).raise_for_status().json()


def test_a_first_line_answer_that_cannot_be_compared_again_is_a_review(own_pass, monkeypatch):
    """R5-7: the comparison before the first answer fails. The answer is re-check and so is the record: the pass was never
    confirmed (``line_answers``). The same request sent again is answered from the record."""
    _, _, _, project, send = own_pass

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "current_answer", locked)
        answer = send("locked").raise_for_status().json()
    assert answer["verdict"] == "재검" and answer["reasons"] == ["not_delivered"], answer
    assert answer["decisionSourceRun"] is None
    record = recorded(project, answer)
    assert (record["verdict"], record["reasons"]) == ("재검", ["not_delivered"]), record
    again = send("locked").raise_for_status().json()
    assert (again["decisionId"], again["verdict"], again["reasons"]) == (answer["decisionId"], "재검", ["not_delivered"])


def test_a_raise_holds_the_repeats_of_a_pass_it_draws_at_once(reviewers):
    """Ruling 7 of round 5, under the round-6 cut (adjusted by the worker). C1: the later inspections never repeat
    the pass; they wait for a person throughout and the preview counts no repeats. C3: turning the check on makes
    the original wait for its second person; turning it off again is a manager's recorded act after which one
    person's pass is final, so the original is a pass again (before C3, ruling 2 of round 5: it stayed waiting)."""
    api, _, base, project = reviewers
    first, _, copies = three_runs(api, base)
    assert passed(api, first) == 1 and not any(passed(api, copy) for copy in copies)
    preview = raise_preview(api, base, 100)
    assert (preview["waiting"], preview["copies"], preview["lineAnswers"], preview["current"]) == (1, 0, 0, 0), preview
    percent(api, base, 100)
    assert carried.idle(30)
    assert not passed(api, first) and photo(api, first)["secondCheck"] == "pending"
    assert [passed(api, copy) for copy in copies] == [0, 0]
    percent(api, base, 0)
    _restart(project)
    assert passed(api, first) == 1 and [passed(api, copy) for copy in copies] == [0, 0]


def test_a_raise_moves_the_pass_folder_copy_of_a_pass_it_draws(watching):
    """Ruling 4: a watch copied the model's pass, a person confirmed it at 0%, and the copy stays in the pass
    folder. The dialog's numbers name it before the raise; the raise moves it to the review folder."""
    api, base, project, start, drop, copies = watching
    allow_exception(api, base)
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]}, 30)
    summary = api.get(run).raise_for_status().json()
    decide(api, run, summary, 1, "OK", 0, override=True, visibleMs=600).raise_for_status()
    assert passed(api, run) == 1 and copies() == {"합격": ["a.png"]}
    preview = raise_preview(api, base, 100)
    assert (preview["waiting"], preview["passFolder"]) == (1, 1), preview
    assert raise_preview(api, base, 0)["waiting"] == 0   # lowering reaches nothing
    percent(api, base, 100)
    live_copies.settle(project, retry=True, wait=None)
    until(lambda: not copies().get("합격"), 30)
    assert copies() == {"재검": ["a.png"]}
    assert not passed(api, run)


def test_lowering_the_percentage_does_not_release_a_decision_that_waited(reviewers):
    """R2-12 through the settings route the approval card calls, under the round-6 cut (C3; adjusted by the
    worker): a decision made while the check is on waits for its second person; turning the check off is a
    manager's act, recorded in the access history, after which one person's pass is final (before C3 the
    decision stayed waiting after the lowering). Turning it on again makes it wait again."""
    api, other, base, project = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    assert photo(api, run)["secondCheck"] == "pending" and not passed(api, run)
    percent(api, base, 0)
    assert passed(api, run) == 1
    events = [event for event in store.metadata(project)[0].get("accessHistory", [])
              if event.get("event") == access.PERCENT_EVENT]
    assert [(event.get("previous"), event.get("current")) for event in events][-2:] == [(0, 100), (100, 0)], events
    percent(api, base, 100)
    assert photo(api, run)["secondCheck"] == "pending" and not passed(api, run)
