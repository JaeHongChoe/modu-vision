"""A line request that carries ``capture`` cannot prove which trigger its photo belongs to: it is never answered a pass and
no output shows one. The model's own answer stays with the record, so a defect a person finds there is a miss of the model."""
from __future__ import annotations

import json

import pytest

from backend.api.v2 import decision_records, field_evidence, line_inference, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_field_evidence import confirm as found_defective, inspect
from backend.tests.test_line_answers_2026_12_22 import notices, outputs, receiver, sender, vote  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import (  # noqa: F401
    check, infer, line_key, must, own_pass, recorded,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet

HELD = "재검", ["capture_unproven"]


def said(answer):
    return answer["verdict"], answer["reasons"]


def evidence(project, record):
    with decision_records.connection(store.v2_dir(project)) as db:
        return field_evidence.read(db, record["fieldAssignment"]["key"])


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.usefixtures("opened_release")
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


def confirm(api, base, answer, verdict, revision=0):
    return vote(api, base, answer, verdict, revision).raise_for_status().json()


def waiting(api, base, answer):
    return [row for row in api.get(base + "/review").raise_for_status().json()["items"]
            if row["id"].endswith(answer["decisionId"])]


def kept_as_an_opinion(api, base, project, answer):
    """No pass at any exit, and who passed it when stays readable."""
    record = recorded(project, answer)
    check(said(record) == HELD and record["capture"] == "unproven", said(record))
    said_by = record["overrideHistory"][-1]
    check((record["humanVerdict"], said_by["decision"]) == ("OK", "OK") and said_by["actor"] and said_by["at"], said_by)
    check(outputs(api, base, answer["decisionId"]) == ("재검", "재검"), "shown as a pass")
    check(notices(project, answer["decisionId"])[-1][0] == "재검", "announced as a pass")
    check(not waiting(api, base, answer), "still asked for although a person decided it")


@pytest.mark.usefixtures("opened_release")
def test_a_persons_pass_stays_their_opinion_and_is_no_pass_at_any_exit(sender):  # noqa: F811
    api, base, project, infer, _ = sender
    receiver(project)
    answer = infer("part", capture="unproven").raise_for_status().json()
    check(len(waiting(api, base, answer)) == 1, "nobody is asked")
    check(said(confirm(api, base, answer, "OK")) == HELD, "the person is told that it is a pass")
    kept_as_an_opinion(api, base, project, answer)
    for again in (infer("part", capture="unproven"), infer("part")):
        check(said(again.raise_for_status().json()) == HELD, again.text[:200])
    counted = evidence(project, recorded(project, answer))
    check((counted["unsampledGood"], counted["confirmedGood"], counted["auditPending"]) == (0, 0, 0), counted)
    # It says nothing against the picture either. (And the same word on a proven record does count.)
    plain = infer("plain").raise_for_status().json()
    check(said(plain) == ("합격", ["OK"]), said(plain))
    confirm(api, base, plain, "OK")
    # The person changes their mind: a reject is a reject everywhere, and a defect the model missed.
    must(not evidence(project, recorded(project, answer))["observedPassMiss"], "a miss before the reject")
    confirm(api, base, answer, "NG", 1)
    check(recorded(project, answer)["verdict"] == "불합격" and outputs(api, base, answer["decisionId"]) == ("불합격", "불합격"),
          "the reject does not stand")
    check(evidence(project, recorded(project, answer))["observedPassMiss"], "the defect is not counted")


def test_a_proven_pass_of_a_person_is_favourable_evidence_and_an_unproven_one_is_not():
    """The rule of the count itself, for a part drawn for the audit: reviewed, so nothing stays pending, and not good."""
    def counted(**more):
        # Everything that every version writes into one: less is no assignment and no evidence (``field_evidence.complete``).
        given = dict(key=json.dumps(["job_1"]), stream="audit", bundle="one", group="part", excluded=False, wouldPass=True,
                     automaticPass=False, assignedAt=1., config=dict(target=.01))
        return field_evidence.summarize([dict(fieldAssignment=given, source="api", photoHash="p", humanVerdict="OK", decisionSourceRun=None,
                                              carriedDecision=None, needsSecondCheck=False, secondCheckedAt=None,
                                              overrideHistory=[dict(event=None, revision=1, previous=None, decision="OK", actor="qa",
                                                                    at="2026-12-22T00:00:00+00:00")], **more)])

    names = "auditBundles", "auditPending", "auditGood", "confirmedGood"
    check([counted()[name] for name in names] == [1, 0, 1, 1], counted())
    check([counted(capture="unproven")[name] for name in names] == [1, 0, 0, 0], counted(capture="unproven"))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("passed", ["before the device says so", "after the device says so"])
def test_a_resend_that_first_says_so_ends_a_persons_pass_too(sender, monkeypatch, passed):  # noqa: F811
    api, base, project, infer, _ = sender
    receiver(project)
    with monkeypatch.context() as patch:
        patch.setattr(line_inference.line_stops, "waiting", lambda *_: True)
        answer = infer("part").raise_for_status().json()
    must(answer["reasons"] == ["stop_unconfirmed"], said(answer))
    if passed.startswith("before"):
        must(confirm(api, base, answer, "OK")["verdict"] == "합격", "the person's pass does not stand without it")
        again = infer("part", capture="unproven").raise_for_status().json()
        check(said(again) == HELD, said(again))
    else:
        must(infer("part", capture="unproven").raise_for_status().json()["verdict"] == "재검")
        check(said(confirm(api, base, answer, "OK")) == HELD, "a pass")
    kept_as_an_opinion(api, base, project, answer)
    check(said(infer("part").raise_for_status().json()) == HELD, "the next resend is a pass")


@pytest.mark.usefixtures("opened_release")
def test_a_pass_a_person_gave_the_same_picture_is_no_way_around_it(reviewers):  # noqa: F811
    """The model alone never passes this photo (the fixture's ``held_pass``): only the person's decision could, and no pass is
    taken over from another record (C1), with the statement about the capture or without it."""
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    decide(other, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    key = line_key(api, base, "라인")

    def send(name, **params):
        return infer(api, base, key, png(dot=0), request=name, **params).raise_for_status().json()

    plain = send("plain")
    for answer in plain, send("part", capture="unproven"), send("plain", capture="unproven"):
        record = recorded(project, answer)
        check((answer["verdict"], record["verdict"]) == ("재검", "재검"), said(answer))
        check(not (answer["decisionSourceRun"] or record.get("carriedDecision")), "the pass of the other record is repeated")
    check(recorded(project, plain)["capture"] == "unproven", "the resend that says so is not kept")


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.usefixtures("opened_release")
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


@pytest.mark.usefixtures("opened_release")
def test_a_device_that_reports_an_unproven_photo_of_a_recheck_is_remembered(sender):  # noqa: F811
    """The record was no pass when the device said so. A person passes it later: still no pass, for the line and in the list."""
    api, base, project, infer, undelivered = sender
    answer = infer("part").raise_for_status().json()
    undelivered("part", answer["decisionId"]).raise_for_status()
    said = undelivered("part", answer["decisionId"], "capture_unproven").raise_for_status().json()
    check(said["verdict"] == "재검", said)
    confirm(api, base, answer, "OK")
    again = infer("part").raise_for_status().json()
    check((again["verdict"], *outputs(api, base, answer["decisionId"])) == ("재검",) * 3, again["reasons"])


def as_defined(project, record):
    """The stored count, which must be what a count of all the records gives."""
    counted = evidence(project, record)
    counted.pop("_otherStops", None)
    with decision_records.connection(store.v2_dir(project)) as db:
        check(counted == field_evidence._recount(db, record["fieldAssignment"]["key"], None), counted)
    return counted


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("says", ["a resend", "the device"])
def test_a_reject_is_counted_anew_when_its_photo_turns_out_to_be_unproven(sender, monkeypatch, says):  # noqa: F811
    """It is a miss of the pass, in the count at once. It stays one of a photo that may show another part."""
    api, base, project, infer, undelivered = sender
    with monkeypatch.context() as patch:
        patch.setattr(line_inference.line_stops, "waiting", lambda *_: True)
        answer = infer("part").raise_for_status().json()
    confirm(api, base, answer, "NG")
    record = recorded(project, answer)
    must((as_defined(project, record)["missed"], as_defined(project, record)["observedPassMiss"]) == (1, True))
    if says == "a resend":
        infer("part", capture="unproven").raise_for_status()
    else:
        undelivered("part", answer["decisionId"], "capture_unproven").raise_for_status()
    must(recorded(project, answer)["capture"] == "unproven")
    check(as_defined(project, record)["missed"] == 1, "the count did not hear of it")


@pytest.mark.usefixtures("opened_release")
def test_a_pass_that_left_waits_for_nobody_in_the_count(sender):  # noqa: F811
    """Until it was handed over its record was a re-check that waits for a person."""
    _, _, project, infer, _ = sender
    answer = infer("part").raise_for_status().json()
    record = recorded(project, answer)
    must((record["verdict"], record["answerState"]) == ("합격", "confirmed"), record["verdict"])
    caught = as_defined(project, record)["caught"]
    # Found defects count only as far as no earlier part waits. So a defect caught on a later part shows whether the count
    # still takes the part that left for one that waits.
    with decision_records.connection(store.v2_dir(project)) as db:
        later = inspect(db, dict(record["fieldAssignment"]["config"], percent=100), "later", group="later", score=.9)
        must(later["fieldAssignment"]["stream"] == "audit" and not later["fieldAssignment"]["wouldPass"])
        found_defective(db, later, "NG")
    counted = as_defined(project, record)
    check((counted["caught"], counted.get("waitingForReview")) == (caught + 1, None), counted)
