"""A pass becomes a label candidate or a frozen truth of the evaluation only while it reads pass.

``test_one_verdict_at_every_exit.py`` asks both for every state of a record. Here: a stop that begins between the first
question and the lock, a frozen truth that ends later, and a reject, which no stop concerns."""
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, field_learning, pass_stops, store
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import goodbad, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_line_originals import Line
from backend.tests.test_one_verdict_at_every_exit import (  # noqa: F401  (fixture: later_condition)
    PASS, REVIEW, Case, kept_truth, later_condition, passed_again, photo_example, photo_truth,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

EXITS = {"candidates": photo_example, "holdout": photo_truth}


def ask(case, path, revision=1):
    body = dict(decisionId=case.id, decisionRevision=revision) if path == "candidates" else dict(
        decisionIds=[case.id], decisionRevisions={case.id: revision})
    return case.api.post(f"{case.base}/field/{path}", json=body)


def nothing_kept(project, photos):
    state = store.read_state(project)
    folder = store.v2_dir(project) / "field-holdout"
    return (len(state["photos"]) == photos and not state.get("fieldCandidates") and not state.get("fieldHoldout")
            and not (folder.is_dir() and list(folder.iterdir())))


def before_the_lock(monkeypatch, happen):
    """``happen`` after the record was read and accepted, and before the project's lock is taken."""
    looked_up, happened = field_learning._looked_up, []

    def then(*args, **kwargs):
        if not happened:
            happened.append(True)
            happen()
        return looked_up(*args, **kwargs)
    monkeypatch.setattr(field_learning, "_looked_up", then)
    return happened


@pytest.mark.parametrize("path", EXITS)
def test_a_stop_before_the_request_refuses_a_persons_pass(path, reviewers, monkeypatch):  # noqa: F811
    """The same picture was rejected in another inspection, and the person passed this photo again after it."""
    case = Case(reviewers, monkeypatch).by_person()
    passed_again(case)
    photos = len(store.read_state(case.project)["photos"])
    row, = case.api.get(case.run + "/photos").json()["items"]
    refused = ask(case, path, row["decisionRevision"])
    assert refused.status_code == 409 and refused.json()["code"] == "pass_stopped", refused.text
    assert "재검" in refused.json()["message"] and refused.json()["details"] == {"staleDecisionId": case.id}
    assert nothing_kept(case.project, photos)


@pytest.mark.parametrize("path", EXITS)
def test_a_stop_that_begins_before_the_lock_refuses_a_persons_pass(path, reviewers, monkeypatch, later_condition):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    photos = len(store.read_state(case.project)["photos"])
    happened = before_the_lock(monkeypatch, later_condition)
    refused = ask(case, path)
    assert happened and refused.status_code == 409 and refused.json()["code"] == "pass_stopped", refused.text
    assert nothing_kept(case.project, photos)


@pytest.mark.parametrize("path", EXITS)
def test_a_reject_of_the_same_picture_before_the_lock_refuses_a_persons_pass(path, reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    again = upload(case.api, case.base, ["copy.png"])
    summary = terminal(case.api, again)
    row, = case.api.get(again + "/photos").json()["items"]
    photos = len(store.read_state(case.project)["photos"])
    happened = before_the_lock(monkeypatch, lambda: stand.decide(
        case.other, again, summary, 1, "NG", row["decisionRevision"], override=True).raise_for_status())
    refused = ask(case, path)
    # The photo may have been sent back to a person by then; its decision is another one then.
    assert happened and refused.status_code == 409, refused.text
    assert refused.json()["code"] in ("pass_stopped", "revision_conflict"), refused.text
    assert nothing_kept(case.project, photos)
    assert carried.idle(30)


@pytest.mark.parametrize("path", EXITS)
def test_a_stop_that_begins_before_the_lock_refuses_a_line_pass(path, team, monkeypatch, later_condition):  # noqa: F811
    line = Line(team, monkeypatch)
    case = SimpleNamespace(api=line.api, base=line.base, id=line.confirmed(png(1), "OK", partId="a")["decisionId"])
    photos = len(store.read_state(line.project)["photos"])
    happened = before_the_lock(monkeypatch, later_condition)
    refused = ask(case, path)
    assert happened and refused.status_code == 409 and refused.json()["code"] == "line_not_confirmed", refused.text
    assert nothing_kept(line.project, photos)


def test_a_frozen_pass_that_ends_later_stays_frozen_and_is_no_truth(reviewers, monkeypatch, later_condition):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    frozen = store.read_state(case.project)["fieldHoldout"]
    model = store.read_state(case.project)["activeModelId"]
    compare = lambda: case.api.post(f"{case.base}/field/compare/{model}").json()["code"]  # noqa: E731
    assert compare() == "comparison_unavailable"   # one model alone; the frozen photos are in order
    conditions = pass_stops.CONDITIONS
    later_condition()
    assert kept_truth(case) == REVIEW and compare() == "invalid_holdout"
    monkeypatch.setattr(pass_stops, "CONDITIONS", conditions)
    assert kept_truth(case) == PASS and store.read_state(case.project)["fieldHoldout"] == frozen


def test_a_frozen_pass_that_its_person_rejects_is_no_truth(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    frozen = store.read_state(case.project)["fieldHoldout"]
    stand.decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    assert kept_truth(case) == REVIEW
    stand.decide(case.api, case.run, case.summary, 1, "OK", 2, override=True, visibleMs=600).raise_for_status()
    assert kept_truth(case) == PASS and store.read_state(case.project)["fieldHoldout"] == frozen


@pytest.mark.parametrize("path", EXITS)
def test_a_reject_needs_no_stop(path, reviewers, monkeypatch, later_condition):  # noqa: F811
    case = Case(reviewers, monkeypatch)
    case.run = upload(case.api, case.base, ["part.png"])
    stand.decide(case.api, case.run, terminal(case.api, case.run), 1, "NG", 0).raise_for_status()
    asked = later_condition()
    answer = ask(case, path)
    assert answer.is_success, answer.text
    if path == "candidates":
        assert answer.json()["proposedLabel"] == "NG"
    else:
        kept = case.api.get(case.base + "/field").json()["holdout"]
        assert (kept["byDecision"], kept["unverified"]) == ({"NG": 1}, 0)
    assert not asked
