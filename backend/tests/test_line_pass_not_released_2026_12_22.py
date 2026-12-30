"""NO ANSWER OF THE LINE ROUTE CARRIES A PASS IN THIS RELEASE (``line_answers.PASS_RELEASED``, false in the product).

The fixtures of the pass path switch passes on; ``shipped`` switches them off again, so that a test can start with what an
earlier version answered. What the reports L1 to L20 of the review of 2026-12-22 showed with passes on is sent here as shipped:
no answer carries a pass."""
from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import time

import pytest

from backend.api.v2 import decision_records, line_answers, line_inference, store
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import as_an_earlier_release_answered
from backend.tests.test_crosscheck_linehard_2026_12_22 import encoding, view, writing_fails
from backend.tests.test_crosscheck_verdict import DESIGNATED, decide, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import notices, outputs, receiver, sender, vote  # noqa: F401  (fixture)
from backend.tests.test_line_capture_2026_12_22 import waiting
from backend.tests.test_line_prerequisites_2026_12_22 import check, line_key, must, own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

HELD = "재검", ["line_pass_not_released"]
RUN = "0123456789abcdef"


def said(answer):
    return answer["verdict"], answer["reasons"]


def switch_off(monkeypatch):
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)


@pytest.fixture
def shipped(sender, monkeypatch):  # noqa: F811
    receiver(sender[2])
    switch_off(monkeypatch)
    return sender


def confirm(api, base, answer, verdict, revision=0):
    return vote(api, base, answer, verdict, revision).raise_for_status().json()


def test_the_switch_is_one_constant_that_nothing_else_reads_or_sets():
    """No setting, environment variable, request field or stored value: the name is assigned once, with a literal false."""
    root, assigned, named = Path(line_answers.__file__).parents[2], [], set()
    for path in root.rglob("*.py"):
        if "tests" in path.parts or path.name == "conftest.py":
            continue
        text = path.read_text(encoding="utf-8")
        if "PASS_RELEASED" not in text:
            continue
        named.add(path.name)
        for node in ast.walk(ast.parse(text)):
            targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
            if any(getattr(t, "id", getattr(t, "attr", None)) == "PASS_RELEASED" for t in targets):
                assigned.append((path.name, isinstance(node, ast.Assign) and getattr(node.value, "value", None)))
    assert assigned == [("line_answers.py", False)] and named <= {"line_answers.py", "line_inference.py", "line_commissioning.py"}, (assigned, named)


def test_a_pass_candidate_is_a_recheck_for_the_line_and_waits_for_a_person(shipped):
    api, base, project, infer, _ = shipped
    first = infer("part").raise_for_status().json()
    check(said(first) == HELD, said(first))
    record = recorded(project, first)
    check(said(record) == HELD and "answerState" not in record, said(record))
    # The model's own answer stays as it was, for the evidence and for whoever decides.
    check((record["modelVerdict"], record["score"], record["fieldAssignment"]["wouldPass"],
           record["fieldAssignment"]["automaticPass"], record["fieldAssignment"]["passWithheld"]) == ("OK", .99, True, False, True),
          record)
    check(view(api, base, project, first) == ("재검",) * 4 + (0,), view(api, base, project, first))
    must(len(waiting(api, base, first)) == 1, "nobody is asked")
    again = infer("part").raise_for_status().json()
    check(said(again) == HELD and again["decisionId"] == first["decisionId"], said(again))
    # With a reason of its own, a record keeps it.
    check(said(infer("other", capture="").raise_for_status().json())[0] == "재검", "a pass")


def test_a_pass_people_settled_stays_one_except_for_the_line(shipped):
    api, base, project, infer, _ = shipped
    first = infer("part").raise_for_status().json()
    confirm(api, base, first, "OK")
    for _ in range(2):
        again = infer("part").raise_for_status().json()
        check(said(again) == HELD and again["decisionId"] == first["decisionId"], said(again))
        check(view(api, base, project, first) == ("합격",) * 4 + (1,), view(api, base, project, first))
        record = recorded(project, first)
        check((record["verdict"], record["humanVerdict"]) == ("합격", "OK") and "passStopped" not in record, said(record))


def test_a_pass_an_earlier_version_answered_is_not_repeated(sender, monkeypatch):  # noqa: F811
    api, base, project, infer, _ = sender
    receiver(project)
    first = infer("part").raise_for_status().json()
    must(said(first) == ("합격", ["OK"]), said(first))
    before = recorded(project, first)
    switch_off(monkeypatch)
    again = infer("part").raise_for_status().json()
    check(said(again) == HELD and again["changedAfterFirstReply"]["firstVerdict"] == "합격", again)
    after = recorded(project, first)
    check({name: after.get(name) for name in before} == before and "passStopped" not in after, after)
    check(view(api, base, project, first) == ("합격",) * 4 + (1,), view(api, base, project, first))


def test_a_photo_people_passed_in_an_inspection_is_no_pass_on_the_line(reviewers, monkeypatch):  # noqa: F811
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    decide(other, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    key = line_key(api, base, "라인")

    def send(request):
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", png(), "image/png")},
                        headers={"Authorization": "Bearer " + key["key"], "Idempotency-Key": request}).raise_for_status().json()

    with monkeypatch.context() as patch:
        patch.setattr(line_answers, "PASS_RELEASED", True)
        as_an_earlier_release_answered(patch)
        earlier = send("earlier")
        must(earlier["verdict"] == "합격" and earlier["decisionSourceRun"], said(earlier))
    switch_off(monkeypatch)
    stand_in(monkeypatch, lambda _: dict(prediction="OK", confidence=.99, verdict="OK"))
    for request in ("earlier", "new", "new"):
        answer = send(request)  # no pass is taken over from another record (C1), whatever is released
        # The earlier answer repeated that person's pass, and says that it no longer does. The new one is the model's own
        # pass, which waits already because automatic pass is not open for this model.
        reason = "source_decision_changed" if request == "earlier" else "pass_candidate_held"
        check(said(answer) == ("재검", [reason]) and not answer["decisionSourceRun"], (request, said(answer)))


def test_a_reject_goes_out_as_before(shipped, monkeypatch):
    api, base, project, infer, _ = shipped
    stand_in(monkeypatch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
    first = infer("part").raise_for_status().json()
    must(said(first) == ("불합격", ["NG"]), said(first))
    again = infer("part").raise_for_status().json()
    check(said(again) == said(first) and again["decisionId"] == first["decisionId"], said(again))
    check(view(api, base, project, first) == ("불합격",) * 4 + (0,), view(api, base, project, first))


def test_commissioning_answers_as_before(shipped):
    """Not part of the ruling: a trial with the equipment stopped, kept apart from production. It can answer a pass."""
    api, base, project, _, _ = shipped
    token = {"Authorization": "Bearer " + line_key(api, base, "시운전")["key"]}
    api.post(base + "/line-commissioning", headers=token, json={"run": RUN, "seconds": 60}).raise_for_status()
    trial = api.post(base + "/models/operating/infer", params={"commissioningRun": RUN}, headers=token,
                     files={"file": ("part.png", png(dot=0), "image/png")}).raise_for_status().json()
    check(said(trial) == ("합격", ["OK"]) and trial["commissioningRun"] == RUN, said(trial))
    with decision_records.connection(store.v2_dir(project)) as db:
        check(db.execute("select 1 from mes.decisions where id=?", (trial["decisionId"],)).fetchone() is None, "in production")


# ------------------------------------------------------------------ the reports, as shipped

@pytest.mark.parametrize("again", [False, True], ids=["first", "resend"])
@pytest.mark.parametrize("moment", ["reject", "deadline"])
def test_what_happens_while_the_body_is_built_meets_no_pass(shipped, monkeypatch, moment, again):  # L1, L2
    api, base, project, infer, _ = shipped
    if again:
        confirm(api, base, infer("part").raise_for_status().json(), "OK")

    def meanwhile(reply):
        if moment == "reject":
            confirm(api, base, reply, "NG", int(again))
        else:
            time.sleep(.3)

    with encoding(monkeypatch, meanwhile):
        answer = infer("part", remainingMs=60000 if moment == "reject" else 250).raise_for_status().json()
    later = infer("part").raise_for_status().json()
    check(answer["verdict"] == "재검" and later["verdict"] == ("불합격" if moment == "reject" else "재검"),
          (said(answer), said(later)))


@pytest.mark.parametrize("state", ["재검", "confirmed"])
def test_a_write_that_fails_meets_no_pass(shipped, state):  # L4, L10
    api, base, project, infer, _ = shipped
    confirm(api, base, infer("part").raise_for_status().json(), "OK")
    broken = f"json_extract(new.body, '$.verdict')='{state}'" if state == "재검" else "json_extract(new.body,'$.answerState')='confirmed'"
    with writing_fails(project, broken):
        check(said(infer("part", remainingMs=0).raise_for_status().json()) == HELD, "a pass")
        new = infer("new")
        check(new.status_code == 503 if state == "재검" else said(new.json()) == HELD, new.text[:200])
    for request in ("part", "new"):
        check(said(infer(request).raise_for_status().json()) == HELD, request)


def test_the_same_photo_after_a_reject_or_another_model_meets_no_pass(shipped, monkeypatch):  # L6, L7
    api, base, project, infer, _ = shipped
    with monkeypatch.context() as patch:
        stand_in(patch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
        must(infer("first", partId="same").raise_for_status().json()["verdict"] != "합격", "a pass")
    second = infer("new", partId="same").raise_for_status().json()
    check(second["verdict"] == "재검", said(second))
    confirm(api, base, infer("settled", partId="own").raise_for_status().json(), "OK")
    with store.transaction(project) as state:
        store.add_job(state, "other", "training", last_state="done")
        state["activeModelId"] = "other"
        state["designationHistory"].append(dict(DESIGNATED, id="second", modelId="other", previous="model"))
    check(infer("settled", partId="own").raise_for_status().json()["verdict"] == "재검", "a pass")


def test_a_standing_alert_or_a_slow_transfer_meets_no_pass(shipped, monkeypatch):  # L9, L18
    api, base, project, infer, _ = shipped
    confirm(api, base, infer("part").raise_for_status().json(), "OK")
    monkeypatch.setattr(line_inference.line_stops, "waiting", lambda *_: True)
    check(said(infer("part").raise_for_status().json()) == HELD, "a pass")
    check(infer("new", timeoutSeconds=.5, remainingMs=60000).raise_for_status().json()["verdict"] == "재검", "a pass")


def test_a_receiver_never_hears_a_pass_nobody_settled(shipped, monkeypatch):  # L20
    api, base, project, infer, undelivered = shipped
    first = infer("part").raise_for_status().json()
    undelivered("part", first["decisionId"]).raise_for_status()
    told = []

    def collect(_destination, data, _headers):
        body = json.loads(data)
        if body.get("decisionId") == first["decisionId"] and "verdict" in body:
            told.append(body["verdict"])
        return 200

    monkeypatch.setattr(decision_records.webhook_transport, "post", collect)  # the network boundary: nothing is sent
    for _ in range(3):
        decision_records.deliver(store.v2_dir(project))
    check(told and set(told) == {"재검"}, told)


# ------------------------------------------------------------------ settings that cannot be read

def unreadable(monkeypatch, name, module, after, error=sqlite3.OperationalError("disk I/O error")):
    """Reading the settings works ``after`` times and fails from then on."""
    real, calls = getattr(module, name), []

    def read(*args):
        calls.append(1)
        if len(calls) > after:
            raise error
        return real(*args)

    monkeypatch.setattr(module, name, read)


@pytest.mark.parametrize("released", [False, True], ids=["shipped", "passes on"])
@pytest.mark.parametrize("moment", ["from the start", "at the record"])
def test_while_the_settings_cannot_be_read_a_line_has_a_recheck_with_one_reason(sender, monkeypatch, moment, released):  # noqa: F811
    """What holds a pass is unknown then: never a pass, and never an error the line could take for no answer."""
    api, base, project, infer, _ = sender
    receiver(project)
    passed = infer("passed").raise_for_status().json()
    must(passed["verdict"] == "합격", said(passed))
    monkeypatch.setattr(line_answers, "PASS_RELEASED", released)
    late = moment == "at the record"
    with monkeypatch.context() as patch:
        if late:  # the photo was scored; what holds a pass is read again where the record is written
            unreadable(patch, "_settings", line_inference, 1, line_inference.SettingsUnreadable())
        else:
            unreadable(patch, "metadata", store, 0)
        first = infer("new").raise_for_status().json()
        check(first["verdict"] == "재검" and len(first["reasons"]) == 1, said(first))
    with monkeypatch.context() as patch:
        unreadable(patch, "metadata", store, int(late))
        old = infer("passed").raise_for_status().json()
        check(old["verdict"] == "재검" and len(old["reasons"]) == 1 and old["decisionId"] == passed["decisionId"], said(old))
        check(said(old) == (HELD if not released else ("재검", ["stop_unconfirmed"])), said(old))
    record = recorded(project, first)
    check(said(record) == said(first) and record["reasons"] == ["stop_unconfirmed"], said(record))
    check(recorded(project, passed)["verdict"] == "합격", "a pass that was given is rewritten")
    again = infer("new").raise_for_status().json()
    check(said(again) == said(first) and again["decisionId"] == first["decisionId"], said(again))


def test_a_reject_stays_one_while_the_settings_cannot_be_read(shipped, monkeypatch):
    api, base, project, infer, _ = shipped
    stand_in(monkeypatch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
    with monkeypatch.context() as patch:
        unreadable(patch, "_settings", line_inference, 1, line_inference.SettingsUnreadable())
        first = infer("part").raise_for_status().json()
    check(said(first) == ("불합격", ["NG"]) and said(recorded(project, first)) == said(first), said(first))


# ------------------------------------------------------------------ one request, one meaning, one decision

@pytest.mark.parametrize("more", [dict(remainingMs=["0", "60000"]), dict(partId=["a", "b"]), dict(timeoutSeconds=[5, 6]),
                                  dict(capture=["", "unproven"])], ids=lambda more: next(iter(more)))
def test_a_query_item_with_two_values_is_refused_and_leaves_nothing(shipped, more):
    api, base, project, infer, _ = shipped
    refused = infer("twice", **more)
    check((refused.status_code, refused.json()["code"]) == (422, "repeated_parameter"), refused.text[:200])
    with decision_records.connection(store.v2_dir(project)) as db:
        check(db.execute("select 1 from mes.line_requests where key='twice'").fetchone() is None, "kept")
    same = infer("twice", **{name: [values[0]] * 2 for name, values in more.items()})
    check(same.status_code == 200, same.text[:200])  # said twice with one value: one meaning


def test_what_an_open_request_was_told_of_its_photo_reaches_the_record_with_passes_on(sender, monkeypatch):  # noqa: F811  L11
    api, base, project, infer, _ = sender
    receiver(project)
    with encoding(monkeypatch, lambda _: infer("part", capture="unproven")):
        first = infer("part").raise_for_status().json()
    record = recorded(project, first)
    check(said(record) == ("재검", ["capture_unproven"]) and record["capture"] == "unproven", said(record))
    check(view(api, base, project, first) == ("재검",) * 4 + (0,), view(api, base, project, first))
    check(said(infer("part").raise_for_status().json()) == ("재검", ["capture_unproven"]), "a later resend")


def test_a_report_before_the_confirmation_keeps_its_reason_and_first_time(sender, monkeypatch):  # noqa: F811  L8
    api, base, project, infer, undelivered = sender
    receiver(project)
    finish, reports = line_answers.finish, []

    def early(decision, delivered):
        reports.append(undelivered("part", decision, "deadline_passed").raise_for_status().json())
        finish(decision, delivered)

    with monkeypatch.context() as patch:
        patch.setattr(line_answers, "finish", early)
        first = infer("part").raise_for_status().json()
    kept = recorded(project, first)["notDelivered"]
    must(len(reports) == 1 and kept["reason"] == "deadline_passed", kept)
    check(datetime.fromisoformat(kept["at"]) <= datetime.now(timezone.utc), kept)
    undelivered("part", first["decisionId"], "restart").raise_for_status()
    check(recorded(project, first)["notDelivered"] == kept, "a repeated report rewrote it")
    check(outputs(api, base, first["decisionId"]) == ("재검", "재검"), "shown as a pass")
    check(notices(project, first["decisionId"])[-1][0] == "재검", "announced as a pass")
