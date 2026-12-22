"""T10 of docs/rebuild/design-release-locks-2026-12-23.md, on the values this release ships with: a pass that an earlier
version gave by the model alone is a re-check at every exit, with its reason, and stands as a pass only where the history
is named. The states and the exits are those of ``test_one_verdict_at_every_exit``; the earlier version is the time in
which the value was open."""
from __future__ import annotations

from dataclasses import replace
import json

import pytest

from backend import release_gate
from backend.api.v2 import decision_records, pass_stops, store
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

PASS, REVIEW = "합격", "재검"
CODE = "automatic_pass_not_offered"
SENTENCE = "이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다."


@pytest.fixture(autouse=True)
def earlier(monkeypatch):
    """``earlier(make, case)``: what an earlier version did, then this release as it ships."""
    def did(make, *args):
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
        try:
            return make(*args)
        finally:
            monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    return did


def _expected(make, expected):
    """The lock is the last reason: it changes only what the model alone still passed."""
    own = make in (exits.Case.automatic, exits.Case.automatic_with_region)
    return (REVIEW, REVIEW, CODE) if own and expected == (PASS, PASS, None) else expected


@pytest.mark.parametrize("state", exits.STATES)
def test_a_pass_of_an_earlier_version_reads_the_same_at_every_exit(state, reviewers, monkeypatch, earlier):  # noqa: F811
    make, happen, before = exits.STATES[state]
    case = earlier(make, exits.Case(reviewers, monkeypatch))
    case.expected, case.state = expected, _ = _expected(make, before), state
    if happen is not None:
        happen(case)
    listed, handed, reason = expected
    said = {exit.__name__: exit(case) for exit in (*exits.SHOWN, *exits.HANDING_OUT)}
    wanted = {**{exit.__name__: (listed, reason) for exit in exits.SHOWN},
              **{exit.__name__: handed for exit in exits.HANDING_OUT}}
    if handed is None:
        wanted.update({exit.__name__: REVIEW for exit in exits.HANDING_OUT if exit is not exits.notice})
    assert said == wanted


def _passed_by_the_model(reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    case.expected, case.state = (REVIEW, REVIEW, CODE), "the model's pass"
    return case


def test_the_reason_is_the_sentence_of_the_release_and_the_stored_word_is_not_rewritten(reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    row, = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    assert row["handoutStop"] == dict(code=CODE, message=SENTENCE) and row["recordedVerdict"] == PASS
    with decision_records.connection(store.v2_dir(case.project)) as db:
        stored = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
    assert (stored["verdict"], "handoutStop" in stored) == (PASS, False)


def test_a_notice_that_was_queued_as_a_pass_leaves_as_a_recheck(reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    decision_records.announce(case.receiver.directory, case.id)
    case.receiver.deliver(due=True)
    left = [n for n in case.receiver.sent if n.get("decisionId") == case.id]
    assert left and {n["verdict"] for n in left} == {REVIEW} and left[-1]["reasons"] == [CODE]


def test_a_person_confirms_it_and_an_undo_brings_no_pass_back(reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    answer = stand.decide(case.api, case.run, case.summary, 1, "OK", 0, visibleMs=600)
    answer.raise_for_status()
    assert answer.json()["decision"] == "OK"
    case.expected, case.state = (PASS, PASS, None), "a person's pass"
    assert exits.notice(case) == exits.sorted_folder(case) == PASS
    assert exits.decision_list(case) == exits.photo_list(case) == exits.report(case) == (PASS, None)
    taken = case.api.delete(case.run + "/photos/1/decision", params=dict(revision=1, policyRevision=case.summary["policyRevision"]))
    taken.raise_for_status()
    assert taken.json()["verdict"] != "OK" and taken.json()["decision"] != "OK"
    case.expected, case.state = (REVIEW, REVIEW, None), "a person's pass, a reject after it taken back"
    assert exits.notice(case) == exits.sorted_folder(case) == REVIEW


def test_the_lock_is_the_last_condition_and_is_about_the_models_own_pass_only():
    last = pass_stops.CONDITIONS[-1]
    assert (last.name, last.asked_of) == ("release", frozenset((source, pass_stops.OWN) for source in (pass_stops.LINE, pass_stops.PHOTO)))
    assert [condition.name for condition in pass_stops.CONDITIONS].count("release") == 1
    given = pass_stops.Pass(pass_stops.PHOTO, pass_stops.OWN)
    assert last.ask(None, given) == CODE == last.ask(None, replace(given, source=pass_stops.LINE))
