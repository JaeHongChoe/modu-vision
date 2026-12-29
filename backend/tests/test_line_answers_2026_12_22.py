"""From the model's result to the device (``line_answers``): a pass is in the ledger only after it was handed over, a reject
is written before anything else, and a device can say that a pass did not arrive. As in the prerequisites file, ``check``
is the product check and ``must`` a situation that could not be built."""
from __future__ import annotations

import csv
import io
import json

import pytest

from backend.api.v2 import decision_records, inspection_evidence, line_answers, line_inference, store
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_prerequisites_2026_12_22 import check, line_key, must, own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

STATED = dict(visibleMs=800, partChecked=True, note="부품을 직접 확인했습니다.")


def vote(client, base, answer, verdict, revision=0):
    """A person's word on a line record, as the screen sends it: with the statement about the part only when it is asked for."""
    def put(**body):
        return client.put(f"{base}/line-decisions/{answer['decisionId']}/confirmation",
                          json=dict(body, revision=revision, verdict=verdict))
    if verdict == "OK":
        look_line(client, base, answer["decisionId"])   # the screen shows the photo, when one was kept
    said = put(visibleMs=STATED["visibleMs"])
    return put(**STATED) if said.status_code == 422 and said.json()["code"] == "part_check_required" else said


@pytest.fixture
def sender(own_pass, reviewers):  # noqa: F811
    """A line key of its own whose photo the model passes by itself: (client, base, project, infer, say not delivered)."""
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    key = line_key(api, base, "라인")
    auth = {"Authorization": "Bearer " + key["key"]}

    def infer(request, *, data=None, model="operating", file="part.png", **params):
        return api.post(base + f"/models/{model}/infer", params=params, headers={**auth, "Idempotency-Key": request},
                        files={"file": (file, data or png(dot=0), "image/png")})

    def undelivered(request, decision, reason="plc_not_accepted", headers=auth):
        return api.post(base + "/line-answers/not-delivered", headers=headers,
                        json=dict(requestKey=request, decisionId=decision, reason=reason))

    return api, base, project, infer, undelivered


def outputs(api, base, decision):
    """The verdict of one record in the listing and in the CSV."""
    path = base + "/decisions?limit=1000"
    listed, = [row["verdict"] for row in api.get(path).raise_for_status().json()["items"] if row["decisionId"] == decision]
    text = api.get(path + "&format=csv").raise_for_status().content.decode("utf-8-sig")
    exported, = [row["판정"] for row in csv.DictReader(io.StringIO(text)) if row["판정 번호"] == decision]
    return listed, exported


def notices(project, decision):
    with decision_records.connection(store.v2_dir(project)) as db:
        rows = [(json.loads(body), due) for body, due in db.execute("select body,due from mes.outbox order by id")]
    return [(body["verdict"], due) for body, due in rows if body.get("decisionId") == decision]


def receiver(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert or replace into mes.hook values(1,'unused','test')")


def test_a_pass_is_a_recheck_in_the_ledger_until_it_was_handed_over(sender, monkeypatch):
    api, base, project, infer, _ = sender
    receiver(project)
    finish, during = line_answers.finish, []

    def look(decision, delivered):
        during.append((delivered, recorded(project, dict(decisionId=decision)), outputs(api, base, decision),
                       notices(project, decision), infer("part").status_code))
        finish(decision, delivered)

    monkeypatch.setattr(line_answers, "finish", look)
    answer = infer("part").raise_for_status().json()
    must(answer["verdict"] == "합격" and len(during) == 1, (answer["reasons"], len(during)))
    delivered, record, shown, queued, resent = during[0]
    check(delivered and (record["verdict"], record["reasons"], record["answerState"])
          == ("재검", ["not_delivered"], "unconfirmed"), record)
    check(record["fieldAssignment"]["automaticPass"] is False, record["fieldAssignment"])
    check("합격" not in shown, shown)
    check([verdict for verdict, _ in queued] == ["재검"] and queued[0][1] > 0, queued)
    check(resent == 503, resent)  # the first answer is still on its way: ask again
    record = recorded(project, answer)
    check((record["verdict"], record["reasons"], record["answerState"]) == ("합격", answer["reasons"], "confirmed"), record)
    check(record["fieldAssignment"]["automaticPass"] is True, record["fieldAssignment"])
    check(outputs(api, base, answer["decisionId"]) == ("합격", "합격"), "not shown")
    check([verdict for verdict, _ in notices(project, answer["decisionId"])] == ["합격"], "not exactly one notice")
    check(infer("part").raise_for_status().json()["decisionId"] == answer["decisionId"], "the resend is another answer")


@pytest.mark.parametrize("ending", ["server ended", "device gone", "sent too late", "confirmation failed"])
def test_a_pass_that_was_not_handed_over_stays_a_recheck(sender, monkeypatch, ending):
    api, base, project, infer, _ = sender
    receiver(project)
    with monkeypatch.context() as patch:
        if ending == "server ended":
            patch.setattr(line_answers, "finish", lambda decision, delivered: line_answers.close(decision))
        elif ending == "device gone":
            async def gone(_):
                return True
            patch.setattr(line_answers, "_gone", gone)
        elif ending == "sent too late":
            hand_over = line_answers.HandOver
            patch.setattr(line_answers, "HandOver", lambda response, request, decision, deadline:
                          hand_over(response, request, decision, 0.))
        else:
            save = decision_records.save

            def locked(db, item, **kwargs):
                if item.get("answerState") == "confirmed":
                    raise OSError("storage interrupted")
                return save(db, item, **kwargs)
            patch.setattr(decision_records, "save", locked)
        answer = infer("part").raise_for_status().json()
    reason = "timeout" if ending == "sent too late" else "not_delivered"
    if reason == "timeout":
        check((answer["verdict"], answer["reasons"]) == ("재검", [reason]), answer)
    else:
        must(answer["verdict"] == "합격", answer["reasons"])  # what was sent; nobody knows that it arrived
    must(not line_answers.is_open(answer["decisionId"]), "still open")
    record = recorded(project, answer)
    check((record["verdict"], record["reasons"]) == ("재검", [reason]), (record["verdict"], record["reasons"]))
    check("합격" not in outputs(api, base, answer["decisionId"]), "shown as a pass")
    check([verdict for verdict, _ in notices(project, answer["decisionId"])] == ["재검"], "announced as a pass")
    again = infer("part").raise_for_status().json()
    check((again["decisionId"], again["verdict"], again["reasons"]) == (answer["decisionId"], "재검", [reason]), again)
    # A person can decide it: the part itself is checked, and the resend then says what they decided.
    waiting = [row for row in api.get(base + "/review").raise_for_status().json()["items"]
               if row["id"].endswith(answer["decisionId"])]
    check(len(waiting) == 1, waiting)
    vote(api, base, answer, "OK").raise_for_status()
    check(infer("part").raise_for_status().json()["verdict"] == "합격", "a person's pass is not answered")


@pytest.mark.parametrize("reason", ["plc_not_accepted", "deadline_passed", "restart", "capture_unproven"])
def test_a_pass_the_device_could_not_deliver_becomes_a_recheck_everywhere(sender, reason):
    api, base, project, infer, undelivered = sender
    receiver(project)
    answer = infer("part").raise_for_status().json()
    must(answer["verdict"] == "합격", answer["reasons"])
    said = undelivered("part", answer["decisionId"], reason)
    check(said.status_code == 200 and said.json() == dict(decisionId=answer["decisionId"], verdict="재검",
                                                          reasons=["not_delivered"]), said.text)
    record = recorded(project, answer)
    check((record["verdict"], record["reasons"], record["notDelivered"]["reason"], record["fieldAssignment"]["automaticPass"])
          == ("재검", ["not_delivered"], reason, False), record)
    check("합격" not in outputs(api, base, answer["decisionId"]), "shown as a pass")
    check(notices(project, answer["decisionId"])[-1][0] == "재검", "not announced")
    again = infer("part").raise_for_status().json()
    check((again["verdict"], again["reasons"]) == ("재검", ["not_delivered"]), again["reasons"])
    queued = len(notices(project, answer["decisionId"]))
    check(undelivered("part", answer["decisionId"], "restart").json() == said.json(), "the second call says something else")
    check(recorded(project, answer) == record and len(notices(project, answer["decisionId"])) == queued,
          "the second call changed something")


def test_a_pass_a_person_gave_is_taken_back_too_and_can_be_given_again(sender):
    api, base, project, infer, undelivered = sender
    answer = infer("part").raise_for_status().json()
    url = f"{base}/line-decisions/{answer['decisionId']}/confirmation"
    undelivered("part", answer["decisionId"]).raise_for_status()
    for revision in (0, 1):
        api.put(url, json=dict(STATED, revision=revision, verdict="OK")).raise_for_status()
        must(infer("part").raise_for_status().json()["verdict"] == "합격", "no person's pass to take back")
        said = undelivered("part", answer["decisionId"], "restart").raise_for_status().json()
        check((said["verdict"], said["reasons"]) == ("재검", ["not_delivered"]), said)
        record = recorded(project, answer)
        check(record["verdict"] == "재검" and len(record["overrideHistory"]) == revision + 1, record)
        check(infer("part").raise_for_status().json()["verdict"] == "재검", "the resend is a pass")
        status = api.get(base + "/operations-status")  # the project is told until somebody decides it again
        check(status.status_code == 200, status.text[:300])
        listed = [(row["decisionId"], row["reason"]) for row in status.json()["withdrawnLinePasses"]["items"]]
        check(listed == [(answer["decisionId"], "not_delivered")], listed)


@pytest.mark.parametrize("decided", ["NG", None], ids=["a reject", "a re-check"])
def test_what_is_no_pass_stays_as_it_is(sender, monkeypatch, decided):
    api, base, project, infer, undelivered = sender
    if decided is None:
        monkeypatch.setattr(line_inference, "evaluate", lambda *_: (_ for _ in ()).throw(RuntimeError("failed")))
    answer = infer("part").raise_for_status().json()
    if decided:
        api.put(f"{base}/line-decisions/{answer['decisionId']}/confirmation",
                json=dict(revision=0, verdict=decided)).raise_for_status()
    before = recorded(project, answer)
    must(before["verdict"] == ("불합격" if decided else "재검"), before["verdict"])
    said = undelivered("part", answer["decisionId"]).raise_for_status().json()
    check((said["verdict"], said["reasons"]) == (before["verdict"], before["reasons"]), said)
    check(recorded(project, answer) == before, "changed")


def test_the_call_is_refused_for_what_is_not_this_devices_answer(sender):
    api, base, project, infer, undelivered = sender
    answer = infer("part").raise_for_status().json()
    other = infer("other").raise_for_status().json()
    stranger = {"Authorization": "Bearer " + line_key(api, base, "다른 라인")["key"]}
    seen = {name: (said.status_code, said.json().get("code")) for name, said in {
        "unknown key": undelivered("never", answer["decisionId"]),
        "other decision": undelivered("part", other["decisionId"]),
        "other line": undelivered("part", answer["decisionId"], headers=stranger),
        "unknown reason": undelivered("part", answer["decisionId"], "because"),
        "no key": undelivered("part", answer["decisionId"], headers={"Authorization": "Bearer wrong"}),
    }.items()}
    check(seen == {"unknown key": (404, "not_found"), "other decision": (409, "decision_mismatch"),
                   "other line": (409, "idempotency_conflict"), "unknown reason": (422, seen["unknown reason"][1]),
                   "no key": (401, None)}, seen)
    check(recorded(project, answer)["verdict"] == recorded(project, other)["verdict"] == "합격", "a refused call changed it")


def test_a_call_that_overtakes_the_confirmation_wins(sender, monkeypatch):
    _, _, project, infer, undelivered = sender
    finish, said = line_answers.finish, []

    def overtaken(decision, delivered):
        said.append(undelivered("part", decision).raise_for_status().json())
        finish(decision, delivered)

    monkeypatch.setattr(line_answers, "finish", overtaken)
    answer = infer("part").raise_for_status().json()
    must(answer["verdict"] == "합격" and len(said) == 1, answer["reasons"])
    check(said[0]["verdict"] == "재검" and recorded(project, answer)["verdict"] == "재검", said)
    check(infer("part").raise_for_status().json()["verdict"] == "재검", "the resend is a pass")


@pytest.mark.parametrize("restart", [False, True], ids=["same process", "after a restart"])
def test_a_reject_whose_record_failed_is_never_evaluated_into_a_pass(sender, monkeypatch, restart):
    _, _, project, infer, _ = sender
    evaluate = line_inference.evaluate

    def rejecting(*args):
        return dict(evaluate(*args), verdict="불합격", modelVerdict="NG", reasons=["NG"])

    def interrupted(*_, **__):
        raise OSError("storage interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "evaluate", rejecting)
        patch.setattr(line_inference, "record_line", interrupted)
        must(infer("part").status_code == 503, "the record was written")
    if restart:
        monkeypatch.setattr(line_inference, "_PROCESS_INSTANCE", "after-restart")
        monkeypatch.setattr(line_answers, "_INSTANCE", "after-restart")
    other = infer("part", data=png(dot=1))
    check(other.status_code == 409, other.text[:200])  # another photo under this key is no way around it
    # The model would pass the photo now; it is not asked.
    again = infer("part").raise_for_status().json()
    check(again["verdict"] != "합격", again)
    check(recorded(project, again)["modelVerdict"] == "NG", "the model's reject is lost")
    with decision_records.connection(store.v2_dir(project)) as db:
        check(not db.execute("select 1 from mes.line_findings").fetchone(), "left over")


def test_a_reject_left_by_a_process_that_ended_becomes_a_record(sender, monkeypatch):
    api, base, project, infer, _ = sender
    evaluate = line_inference.evaluate

    def interrupted(*_, **__):
        raise OSError("storage interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "evaluate", lambda *args: dict(evaluate(*args), verdict="불합격", modelVerdict="NG",
                                                                     reasons=["NG"]))
        patch.setattr(line_inference, "record_line", interrupted)
        must(infer("part").status_code == 503, "the record was written")
    must(line_answers.recover(project) == 0, "a finding of a running request was taken")
    monkeypatch.setattr(line_answers, "_INSTANCE", "after-restart")
    check(line_answers.recover(project) == 1 and line_answers.recover(project) == 0, "not recovered exactly once")
    again = infer("part").raise_for_status().json()
    check((again["verdict"], again["reasons"]) == ("재검", ["not_delivered"]), again["reasons"])
    check(recorded(project, again)["modelVerdict"] == "NG", "the model's reject is lost")
    check("합격" not in outputs(api, base, again["decisionId"]), "shown as a pass")


def test_a_reject_is_kept_with_its_picture_and_the_picture_is_read_once(sender, monkeypatch):
    """R290: known by its picture from the first write on, and no photo is decoded a second time for it."""
    api, base, project, infer, _ = sender
    predict, keep, identity = line_inference.routes._predict, line_answers.keep_reject, inspection_evidence.pixel_identity
    kept, read = [], []
    monkeypatch.setattr(line_inference.routes, "_predict", lambda *args, **more: dict(predict(*args, **more), verdict="NG"))
    monkeypatch.setattr(line_answers, "keep_reject", lambda project, item, scored, **more: (
        kept.append(scored), keep(project, item, scored, **more)))
    monkeypatch.setattr(inspection_evidence, "pixel_identity", lambda data: read.append(1) or identity(data))
    photo = png(dot=7)
    answer = infer("part", data=photo).raise_for_status().json()
    must(recorded(project, answer)["modelVerdict"] == "NG", "no reject")
    check(len(kept) == 2 and {scored["linePixels"] for scored in kept} == {identity(photo)}, [s.get("linePixels") for s in kept])
    check(len(read) == 1, read)


def test_a_line_is_told_what_was_decided_and_nothing_about_who_did(sender, reviewers):
    """The answer to a resend after a settled dispute: the verdict of the record, no history, and nobody's name or words."""
    api, base, project, infer, undelivered = sender
    answer = infer("part").raise_for_status().json()
    undelivered("part", answer["decisionId"]).raise_for_status()
    vote(reviewers[1], base, answer, "NG").raise_for_status()
    vote(api, base, answer, "OK", 1).raise_for_status()
    api.put(f"{base}/line-decisions/{answer['decisionId']}/settlement",
            json=dict(revision=2, verdict="OK", reason="두 사람이 함께 다시 보았습니다.")).raise_for_status()
    kept = recorded(project, answer)["overrideHistory"]
    again = infer("part").raise_for_status().json()
    must(len(kept) == 3 and kept[-1]["decision"] == "OK", kept)
    # A settlement as good while the defect opinion still counts waits (``verdicts`` rule 2); it is told without saying whose.
    check((again["verdict"], again["reasons"]) == ("재검", ["settlement_open"]), again["reasons"])
    text = json.dumps(again, ensure_ascii=False)
    told = [word for word in ("overrideHistory", '"previous"', '"settlement"', "actor", "visibleMs", "두 사람이 함께", STATED["note"], *(f'"{entry["actor"]}"' for entry in kept))
            if word in text]
    check(not told, told)


@pytest.mark.parametrize("words", [["NG"], ["NG", "OK"]])
def test_the_notice_of_a_line_record_says_nothing_about_who_decided(sender, reviewers, monkeypatch, words):
    """What the receiver of the notices is sent after people decided: the current verdict, its reason and the decision id."""
    api, base, project, infer, _ = sender
    home, sent = store.v2_dir(project), []
    answer = infer("part").raise_for_status().json()
    monkeypatch.setattr(decision_records.webhook_transport, "post",  # the network boundary: nothing is sent
                        lambda url, data, headers: sent.append(data.decode()) or 200)
    with decision_records.connection(home) as db:
        db.execute("insert or replace into mes.hook values(1, 'local', 'fixture')")
    for revision, (client, word) in enumerate(zip((reviewers[1], api), words)):
        vote(client, base, answer, word, revision).raise_for_status()
        for _ in range(4):  # the notice of the decision, and the alert that a pass was taken back
            decision_records.deliver(home)
    row = recorded(project, answer)
    notices = [body for body in map(json.loads, sent) if "verdict" in body]
    must(len(notices) >= len(words) == len(row["overrideHistory"]), sent)
    told = notices[-1]
    check((told["decisionId"], told["verdict"], told["reasons"]) == (row["decisionId"], row["verdict"], row["reasons"]), told)
    for body in sent:
        found = [word for word in ("overrideHistory", "humanVerdict", "lineSecondCheck", "visibleMs", '"previous"', '"opinion"',
                                   STATED["note"], *(f'"{entry["actor"]}"' for entry in row["overrideHistory"]))
                 if word in body]
        check(not found, found)


def test_a_new_field_of_the_records_stays_on_the_server_until_it_is_listed():
    """The answer to a line and the notice carry a list of fields, not what is left after some were taken out."""
    row = dict(decisionId="d", source="api", verdict="불합격", reasons=["operator_decision"], somethingNew="member",
               carriedDecision=dict(decision="NG", reviewer="member", reviewedAt="2026-12-23"), regionDecisions=[dict(by="member")],
               changedAfterFirstReply=dict(firstVerdict="재검", firstReasons=[], changedAt="2026-12-23"))
    assert decision_records.for_line(row) == dict(
        decisionId="d", source="api", verdict="불합격", reasons=["operator_decision"],
        changedAfterFirstReply=dict(firstVerdict="재검", firstReasons=[], changedAt=None))
    empty = {"carriedDecision", "sourceDecisionChanged", "regionDecisions"}
    assert set(line_inference.LineAnswer.model_fields) - empty <= decision_records._LINE_TOLD
