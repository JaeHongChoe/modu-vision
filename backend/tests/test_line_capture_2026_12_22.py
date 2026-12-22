"""A line request that carries ``capture`` cannot prove which trigger its photo belongs to: it is never answered a pass and
no output shows one. The model's own answer stays with the record, so a defect a person finds there is a miss of the model."""
from __future__ import annotations

import json

import pytest

from backend.api.v2 import decision_records, field_evidence, line_inference, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import STATED, notices, outputs, receiver, sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import (  # noqa: F401
    check, infer, line_key, must, own_pass, recorded,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

HELD = "재검", ["capture_unproven"]


def said(answer):
    return answer["verdict"], answer["reasons"]


def evidence(project, record):
    with decision_records.connection(store.v2_dir(project)) as db:
        return field_evidence.read(db, record["fieldAssignment"]["key"])


@pytest.mark.parametrize("value", ["unproven", "proven", "", "1"])
def test_a_pass_of_the_model_is_a_recheck_everywhere(sender, value):  # noqa: F811
    api, base, project, infer, undelivered = sender
    receiver(project)
    must(said(infer("alone").raise_for_status().json()) == ("합격", ["OK"]), "the photo does not pass by itself")
    answer = infer("part", capture=value).raise_for_status().json()
    check(said(answer) == HELD and answer["capture"] == "unproven", said(answer))
    record = recorded(project, answer)
    check(said(record) == HELD and record["capture"] == "unproven", said(record))
    check((record["modelVerdict"], record["fieldAssignment"]["wouldPass"], record["fieldAssignment"]["automaticPass"],
           record["fieldAssignment"]["passWithheld"], record["fieldImageAvailable"]) == ("OK", True, False, True, True), record)
    check(outputs(api, base, answer["decisionId"]) == ("재검", "재검"), "shown as a pass")
    check([verdict for verdict, _ in notices(project, answer["decisionId"])] == ["재검"], "announced as a pass")
    for again in (infer("part", capture=value), infer("part")):  # the record remembers it when a resend leaves it out
        check(said(again.raise_for_status().json()) == HELD, again.text[:200])
    check(undelivered("part", answer["decisionId"], "capture_unproven").json()["reasons"] == HELD[1], "changed by the call")


def test_the_reason_wins_over_a_wait_that_came_too_late_and_a_reject_stands(sender, monkeypatch):  # noqa: F811
    _, _, project, infer, _ = sender
    with monkeypatch.context() as patch:
        patch.setattr(line_inference.line_stops, "waiting", lambda *_: True)
        check(said(infer("waiting", capture="unproven").raise_for_status().json()) == HELD, "another reason")
    evaluate = line_inference.evaluate
    monkeypatch.setattr(line_inference, "evaluate", lambda *args: dict(evaluate(*args), verdict="불합격", modelVerdict="NG",
                                                                       reasons=["NG"]))
    plain, unproven = (infer(name, **more).raise_for_status().json() for name, more in
                       (("plain", {}), ("unproven", dict(capture="unproven"))))
    check(said(unproven) == said(plain) and unproven["verdict"] != "합격", (said(plain), said(unproven)))
    check(recorded(project, unproven)["modelVerdict"] == "NG", "the model's reject is lost")


@pytest.mark.parametrize("held", ["capture", "not delivered", "stop waiting"])
def test_a_defect_found_in_a_withheld_pass_is_a_miss_of_the_model(sender, monkeypatch, held):  # noqa: F811
    """The same count as for a pass that reached the line: the model would have let the part go."""
    api, base, project, infer, undelivered = sender
    if held == "capture":
        answer = infer("part", capture="unproven").raise_for_status().json()
    elif held == "stop waiting":
        with monkeypatch.context() as patch:
            patch.setattr(line_inference.line_stops, "waiting", lambda *_: True)
            answer = infer("part").raise_for_status().json()
    else:
        answer = infer("part").raise_for_status().json()
        undelivered("part", answer["decisionId"]).raise_for_status()
    record = recorded(project, answer)
    must(record["verdict"] == "재검" and record["fieldAssignment"]["stream"] == "unsampled", record["fieldAssignment"])
    must(not evidence(project, record)["observedPassMiss"], "a miss before anybody looked")
    api.put(f"{base}/line-decisions/{answer['decisionId']}/confirmation",
            json=dict(revision=0, verdict="NG")).raise_for_status()
    counted = evidence(project, record)
    check(counted["observedPassMiss"] and counted["unmeasuredPassMiss"], counted)
    later = infer("later").raise_for_status().json()
    check(later["verdict"] != "합격", said(later))


def test_a_persons_pass_is_theirs_and_the_line_still_gets_none(sender):  # noqa: F811
    api, base, project, infer, _ = sender
    answer = infer("part", capture="unproven").raise_for_status().json()
    waiting = [row for row in api.get(base + "/review").raise_for_status().json()["items"]
               if row["id"].endswith(answer["decisionId"])]
    check(len(waiting) == 1, waiting)
    api.put(f"{base}/line-decisions/{answer['decisionId']}/confirmation",
            json=dict(STATED, revision=0, verdict="OK")).raise_for_status()
    check(said(recorded(project, answer)) == ("합격", ["operator_decision"]), "the person's decision is not on record")
    for again in (infer("part", capture="unproven"), infer("part")):
        check(said(again.raise_for_status().json()) == HELD, again.text[:200])


def test_a_pass_repeated_from_a_person_is_no_way_around_it(reviewers):  # noqa: F811
    """The model alone never passes this photo (the fixture's ``held_pass``): only the person's decision could."""
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    decide(other, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    key = line_key(api, base, "라인")

    def send(name, **params):
        return infer(api, base, key, png(dot=0), request=name, **params).raise_for_status().json()

    plain = send("plain")
    must(plain["verdict"] == "합격" and plain["carriedDecision"], said(plain))
    answer = send("part", capture="unproven")
    check(said(answer) == HELD and not answer["carriedDecision"], said(answer))
    check(said(recorded(project, answer)) == HELD, "recorded as a pass")
    # The one answered before the device said so stops being a pass with the first resend that says it.
    check(said(send("plain", capture="unproven")) == HELD and said(recorded(project, plain)) == HELD, "still a pass")


def test_a_resend_that_carries_it_takes_an_earlier_pass_back(sender):  # noqa: F811
    api, base, project, infer, _ = sender
    receiver(project)
    first = infer("part").raise_for_status().json()
    must(first["verdict"] == "합격", said(first))
    again = infer("part", capture="unproven").raise_for_status().json()
    check(said(again) == HELD and again["changedAfterFirstReply"]["firstVerdict"] == "합격", again)
    check(said(recorded(project, first)) == HELD, said(recorded(project, first)))
    check(outputs(api, base, first["decisionId"]) == ("재검", "재검"), "shown as a pass")
    check(notices(project, first["decisionId"])[-1][0] == "재검", "not announced")
    check(said(infer("part").raise_for_status().json()) == HELD, "the next resend is a pass")


def test_commissioning_gets_no_exception(sender):  # noqa: F811
    api, base, project, _, _ = sender
    auth, run = {"Authorization": "Bearer " + line_key(api, base, "시운전")["key"]}, "0123456789abcdef"
    api.post(base + "/line-commissioning", json=dict(run=run, seconds=60), headers=auth).raise_for_status()

    def trial(**params):
        return api.post(base + "/models/operating/infer", params=dict(params, commissioningRun=run), headers=auth,
                        files={"file": ("part.png", png(dot=0), "image/png")}).raise_for_status().json()

    must(trial()["verdict"] == "합격", "the photo does not pass by itself")
    answer = trial(capture="unproven")
    check(said(answer) == HELD and answer["commissioningRun"] == run, said(answer))
    with decision_records.connection(store.v2_dir(project)) as db:
        kept = [json.loads(body) for body, in db.execute("select body from mes.commissioning_decisions")]
    check([said(row) for row in kept if row["decisionId"] == answer["decisionId"]] == [HELD], "recorded as a pass")
