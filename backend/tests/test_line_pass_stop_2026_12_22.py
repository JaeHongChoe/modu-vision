"""One question decides whether a stored pass of a line may still be handed out (``line_inference.automatic_pass_stop``). Under
every kind of stop a resend is HTTP 200 with a re-check and one reason code, and the record, the webhook body and the answer
agree. A stop that is lifted later does not bring the pass back."""
from __future__ import annotations

from contextlib import contextmanager

import pytest

from backend.api.v2 import (
    decision_reasons, designation, drift_watch, inspection_region, line_answers, line_inference, line_stops, store,
)
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_drift_hold_paths import NOTE
from backend.tests.test_drift_watch import _request
from backend.tests.test_line_answers_2026_12_22 import STATED, notices, outputs, receiver, sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import check, must, own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

RAISED = {"rule": ("passRuleRevision", "pass_rule_changed"), "good label": ("normalRevision", "normal_label_changed")}
REASONS = {**{name: reason for name, (_, reason) in RAISED.items()}, "region": "inspection_region_changed",
           "another model": "model_not_designated", "designated again": "redesignation_confirmation_required",
           "hold": "drift_hold", "hold already released": "drift_hold", "criterion": "pass_candidate_held",
           "region not evaluated": "inspection_region_changed", "stop being written": "stop_unconfirmed"}


@contextmanager
def stopped(project, monkeypatch, kind):
    """The project as it is while ``kind`` stops the pass; afterwards what can be lifted is lifted."""
    if kind == "stop being written":
        with line_stops.writing(project):
            yield
        return
    with monkeypatch.context() as patch:
        before = store.metadata(project)[0]
        if kind == "criterion":
            patch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 1})
        elif kind == "region not evaluated":
            patch.setattr(inspection_region, "held", lambda *_: True)
        elif kind == "designated again":
            patch.setattr(designation, "reentry_at", lambda *_: drift_watch.datetime.now().timestamp() + 60)
        else:
            with store.transaction(project) as state:
                if kind in RAISED:
                    key = RAISED[kind][0]
                    state[key] = state.get(key, 0) + 1
                elif kind == "region":
                    state[inspection_region.KEY] = dict(revision=1)
                elif kind == "another model":
                    state["activeModelId"] = "other"
                else:
                    held = drift_watch.place(state, "model", level=2, measures=["brightness"])
                    if kind == "hold already released":
                        drift_watch.release(state, _request({}), NOTE, held["holdId"])
        yield
        if kind in ("hold", "another model"):
            with store.transaction(project) as state:
                state.pop(drift_watch.HOLD, None)
                state["activeModelId"] = before["activeModelId"]


@pytest.mark.parametrize("kind", list(REASONS))
def test_a_resend_under_a_stop_is_a_recheck_and_every_output_agrees(sender, monkeypatch, kind):  # noqa: F811
    api, base, project, infer, _ = sender
    receiver(project)
    first = infer("part").raise_for_status().json()
    must(first["verdict"] == "합격" and recorded(project, first)["verdict"] == "합격", first["reasons"])
    must(line_inference.automatic_pass_stop(project, store.metadata(project)[0], recorded(project, first)) is None,
         "stopped before anything happened")
    expected = "재검", [REASONS[kind]]
    with stopped(project, monkeypatch, kind):
        reason = line_inference.automatic_pass_stop(project, store.metadata(project)[0], recorded(project, first))
        check(reason == REASONS[kind], reason)
        again = infer("part")
        check(again.status_code == 200, again.text[:300])
        answer = again.json()
        check((answer["verdict"], answer["reasons"]) == expected, (answer["verdict"], answer["reasons"]))
        check(answer["changedAfterFirstReply"]["firstVerdict"] == "합격", answer["changedAfterFirstReply"])
    check(answer["reasonDetails"][0]["message"] == decision_reasons.MESSAGES[REASONS[kind]], answer["reasonDetails"])
    record = recorded(project, first)
    check((record["verdict"], record["reasons"]) == expected, (record["verdict"], record["reasons"]))
    check(record["passStopped"]["reasons"] == first["reasons"] and record["fieldAssignment"]["passWithheld"], record)
    check(notices(project, first["decisionId"])[-1][0] == "재검", "the notice says something else")
    check(outputs(api, base, first["decisionId"]) == ("재검", "재검"), "shown as a pass")
    later = infer("part").raise_for_status().json()  # nothing stops it any more, or still
    check((later["verdict"], later["reasons"]) == expected, (later["verdict"], later["reasons"]))


@pytest.mark.parametrize("now", ["other", None])
def test_a_resend_that_names_a_former_model_is_answered_from_its_record(sender, now):  # noqa: F811
    """A new request for a model that no longer runs is refused; the resend of an answered one is a re-check."""
    api, base, project, infer, _ = sender
    first = infer("part", model="model").raise_for_status().json()
    follows = infer("follows").raise_for_status().json()
    must(first["verdict"] == follows["verdict"] == "합격", first["reasons"])
    with store.transaction(project) as state:
        state.setdefault(designation.HISTORY, []).append(dict(modelId="model", at=drift_watch.now_iso()))
        state["activeModelId"] = now
    for key, answer in (("part", infer("part", model="model")), ("follows", infer("follows"))):
        check(answer.status_code == 200, answer.text[:300])
        said = answer.json()["verdict"], answer.json()["reasons"]
        check(said == ("재검", ["model_not_designated"]), (key, said))
    refused = infer("new", model="model")
    check((refused.status_code, refused.json()["code"]) == (409, "model_not_designated"), refused.text[:300])


@pytest.mark.parametrize("kind", ["rule", "hold"])
def test_a_persons_pass_on_the_record_stays_theirs(sender, monkeypatch, kind):  # noqa: F811
    """The line gets the re-check; what a person decided is not rewritten by a stop of automatic pass."""
    api, base, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    api.put(f"{base}/line-decisions/{first['decisionId']}/confirmation",
            json=dict(STATED, revision=0, verdict="OK")).raise_for_status()
    must(infer("part").raise_for_status().json()["verdict"] == "합격", "a person's pass is not answered")
    before = recorded(project, first)
    with stopped(project, monkeypatch, kind):
        answer = infer("part").raise_for_status().json()
    check((answer["verdict"], answer["reasons"]) == ("재검", [REASONS[kind]]), answer["reasons"])
    check(recorded(project, first) == before, "the record changed")


def test_the_answer_is_a_recheck_also_when_the_record_cannot_be_written(sender, monkeypatch):  # noqa: F811
    _, _, project, infer, _ = sender
    infer("part").raise_for_status()

    def locked(*_):
        raise OSError("storage interrupted")

    with stopped(project, monkeypatch, "criterion"), monkeypatch.context() as patch:
        patch.setattr(line_answers, "_write", locked)
        answer = infer("part").raise_for_status().json()
    check((answer["verdict"], answer["reasons"]) == ("재검", ["pass_candidate_held"]), answer["reasons"])
