"""A line record whose photo is not proven to show its part is a re-check at every exit, also after a person's pass. Three
things beside the verdict must not say otherwise (reported by the design of the part check, section 0): a statement about the
part that is accepted and dropped (N1), side values that read as a pass (N4), and counts that take it for one (N5).

The record is made as a line makes it, with a request that says it cannot prove its photo; the assertions are about what
people, receivers and reports get, not about how the ledger marks the record."""
from __future__ import annotations

import csv
import io
import json

import pytest
from PIL import Image

from backend.api.v2 import calibration, carried, decision_records, field_evidence, store
from backend.tests import line_photos
from backend.tests.photo_shown import look_line, settled_line
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import stand_in
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_line_answers_2026_12_22 import receiver, sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import check, must, own_pass, recorded  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

NOTE = "부품을 꺼내 치수와 표면을 확인했습니다."


def confirm(api, base, answer, verdict, revision=0, **more):
    if verdict == "OK":
        look_line(api, base, answer["decisionId"])   # the screen shows the photo, when one was kept
    return api.put(f"{base}/line-decisions/{answer['decisionId']}/confirmation",
                   json=dict(visibleMs=800, revision=revision, verdict=verdict, **more))


def listed(api, base, answer, tail=""):
    return api.get(base + "/decisions?limit=1000" + tail).raise_for_status()


STATEMENTS = {"both": dict(partChecked=True, note=NOTE), "the mark alone": dict(partChecked=True), "a note alone": dict(note=NOTE)}


@pytest.mark.parametrize("statement", STATEMENTS)
def test_a_statement_about_the_part_is_refused_when_the_photo_was_kept(sender, statement):  # noqa: F811  N1
    """With a good: never accepted and dropped. It is not stored either: later it would be read as a check that kept the rules of one."""
    api, base, project, infer, _ = sender
    answer = infer("part", capture="unproven").raise_for_status().json()
    before = recorded(project, answer)
    must(before["fieldImageAvailable"], "the photo is not kept")
    said = confirm(api, base, answer, "OK", **STATEMENTS[statement])
    check(said.status_code == 422 and said.json()["code"] == "part_check_not_available", (said.status_code, said.text[:300]))
    check(said.json()["message"] == "이 기록에는 부품 직접 확인을 남길 수 없습니다. 판정은 재검으로 유지됩니다.", said.text)
    check(recorded(project, answer) == before, "the refused request changed the record")
    # Without the statement (a blank note is none) the word of the person is taken as before.
    kept = confirm(api, base, answer, "OK", note="  ").raise_for_status().json()
    check((kept["verdict"], kept["notStored"]) == ("재검", []), kept["verdict"])


@pytest.mark.parametrize("statement", STATEMENTS)
def test_a_reject_is_taken_whatever_comes_with_it(sender, statement):  # noqa: F811
    """A defect that a person states is never refused for a field of this form; the answer names what was not stored."""
    api, base, project, infer, _ = sender
    answer = infer("part", capture="unproven").raise_for_status().json()
    said = confirm(api, base, answer, "NG", **STATEMENTS[statement])
    check(said.status_code == 200, said.text[:300])
    check((said.json()["verdict"], said.json()["notStored"]) == ("불합격", list(STATEMENTS[statement])), said.json()["notStored"])
    kept = recorded(project, answer)
    check(kept["verdict"] == "불합격" and "notStored" not in kept and NOTE not in json.dumps(kept, ensure_ascii=False), kept)
    check(confirm(api, base, answer, "NG", 0, **STATEMENTS[statement]).json()["code"] == "revision_conflict", "taken twice")


@pytest.mark.parametrize("statement", STATEMENTS)
@pytest.mark.parametrize("record", ["no photo", "a proven photo"])
def test_a_statement_that_would_not_be_stored_is_refused_on_every_record(sender, monkeypatch, record, statement):  # noqa: F811
    """An undo with a statement, and a good on a photo: refused, the ledger's bytes stay as they were. A reject is taken, and
    its answer names what was not stored."""
    api, base, project, infer, _ = sender
    if record == "no photo":
        stand_in(monkeypatch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
        answer = infer("part").raise_for_status().json()
    else:
        answer = infer("part").raise_for_status().json()
        with decision_records.connection(store.v2_dir(project)) as db:
            carried.keep_line_photo(db, item := recorded(project, answer), png(dot=0))
            db.execute("update mes.decisions set body=? where id=?",
                       (json.dumps(dict(item, fieldImageAvailable=True)), answer["decisionId"]))

    def stored():
        with decision_records.connection(store.v2_dir(project)) as db:
            return db.execute("select body from mes.decisions where id=?", (answer["decisionId"],)).fetchone()[0]

    before = stored()
    if record == "a proven photo":
        said = confirm(api, base, answer, "OK", **STATEMENTS[statement])
        check((said.status_code, said.json().get("code")) == (422, "part_check_not_available"), said.text[:300])
        check(stored() == before, "the refused request changed the record")
    said = confirm(api, base, answer, "NG", **STATEMENTS[statement])
    check(said.status_code == 200, said.text[:300])
    check((said.json()["verdict"], said.json()["notStored"]) == ("불합격", list(STATEMENTS[statement])), said.json()["notStored"])
    before = stored()
    check(json.loads(before)["verdict"] == "불합격" and NOTE not in before and "partChecked" not in before, before)
    said = confirm(api, base, answer, None, 1, **STATEMENTS[statement])
    check((said.status_code, stored() == before) == (422, True), said.text[:300])


def test_a_statement_is_still_stored_when_no_photo_can_be_shown(sender):  # noqa: F811
    api, base, project, infer, _ = sender
    answer = infer("part", capture="unproven").raise_for_status().json()
    line_photos.lose_all(project)
    saved = confirm(api, base, answer, "OK", partChecked=True, note=f" {NOTE} ").raise_for_status().json()
    check((saved["verdict"], saved["overrideHistory"][-1].get("note")) == ("재검", NOTE), saved["overrideHistory"])


def reads_as_a_pass(value, path=""):
    """Every place in what was sent where a person's word is given as a verdict or a decision of pass."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("humanVerdict", "decision", "verdict", "previous") and inner in ("OK", "합격"):
                yield f"{path}.{key}"
            yield from reads_as_a_pass(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            yield from reads_as_a_pass(inner, f"{path}[{index}]")


@pytest.mark.parametrize("second", [False, True], ids=["one person", "two people"])
def test_nothing_that_leaves_the_product_reads_as_a_pass(sender, reviewers, monkeypatch, second):  # noqa: F811  N4
    api, base, project, infer, _ = sender
    receiver(project)
    answer = infer("part", capture="unproven").raise_for_status().json()
    if second:
        api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    sent = {"the answer of the save": confirm(api, base, answer, "OK").raise_for_status().json()}
    if second:
        sent["the answer of the second save"] = confirm(reviewers[1], base, answer, "OK", 1).raise_for_status().json()
    sent["a resend"] = infer("part").raise_for_status().json()
    sent["the list"], = [r for r in listed(api, base, answer).json()["items"] if r["decisionId"] == answer["decisionId"]]
    sent["the lines file"], = [r for r in map(json.loads, listed(api, base, answer, "&format=jsonl").text.splitlines())
                               if r["decisionId"] == answer["decisionId"]]
    text = listed(api, base, answer, "&format=csv").content.decode("utf-8-sig")
    row, = [r for r in csv.DictReader(io.StringIO(text)) if r["판정 번호"] == answer["decisionId"]]
    sent["the table file"] = dict(판정=row["판정"], history=json.loads(row["판정 변경 이력"]))
    told = []
    monkeypatch.setattr(decision_records.webhook_transport, "post",  # the network boundary: nothing is sent
                        lambda _url, data, _headers: told.append(json.loads(data)) or 200)
    for _ in range(8):
        decision_records.deliver(store.v2_dir(project))
    told = [body for body in told if body.get("decisionId") == answer["decisionId"]]
    must(told and told[-1]["reasons"] == ["capture_unproven"], "the person's word was not sent to the receiver")
    sent.update({f"notice {index}": body for index, body in enumerate(told)})
    for name, body in sent.items():
        found = [place for place in reads_as_a_pass(body) if not place.startswith(".policy")]
        check(not found, (name, found))
        check(body.get("humanVerdict") is None, (name, body.get("humanVerdict")))
        if name == "a resend" or name.startswith("notice"):  # a line and the receiver of its notices are told no history at all
            check("overrideHistory" not in body, name)
            continue
        history = body.get("overrideHistory") or body.get("history")
        check(history[-1].get("opinion") == "OK", (name, history[-1]))
    kept = recorded(project, answer)  # the ledger's own values are not rewritten
    check((kept["humanVerdict"], kept["overrideHistory"][-1].get("decision", "OK")) == ("OK", "OK"), kept["overrideHistory"])


def test_a_reject_on_such_a_record_leaves_as_a_reject(sender):  # noqa: F811
    api, base, _, infer, _ = sender
    answer = infer("part", capture="unproven").raise_for_status().json()
    confirm(api, base, answer, "OK").raise_for_status()
    body = confirm(api, base, answer, "NG", 1).raise_for_status().json()
    check((body["verdict"], body["overrideHistory"][-1]["decision"]) == ("불합격", "NG"), body["overrideHistory"])
    check(body["overrideHistory"][0]["opinion"] == "OK" and "decision" not in body["overrideHistory"][0], body["overrideHistory"])


def drawn(project, answer, model):
    """A model's reject that the random sample shows to a person: only those say how often the model rejects a good part."""
    if model == "NG":
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("""update mes.decisions set body=json_set(body,'$.fieldAssignment.sampled',1,'$.fieldAssignment.rejected',1)
                          where id=?""", (answer["decisionId"],))


def unlike():
    """A picture that no count takes for the part of ``png()`` (``field_evidence.fingerprint``)."""
    picture = io.BytesIO()
    Image.linear_gradient("L").rotate(270).resize((64, 64)).convert("RGB").save(picture, format="PNG")
    must((int(field_evidence.fingerprint(picture.getvalue()), 16) ^ int(field_evidence.fingerprint(png()), 16)).bit_count() > 4,
         "the two pictures look alike")
    return picture.getvalue()


def numbers(api, base, project, record):
    """Every count of passes or of good parts that a person's word on a line record can reach."""
    trends = api.get(base + "/operation-trends").raise_for_status().json()
    drift = api.get(base + "/drift?days=1").raise_for_status().json()["days"][-1]
    day = record["time"][:10]
    end = decision_records.datetime.fromisoformat(day) + decision_records.timedelta(days=1)
    daily = api.get(base + "/decision-summary", params=dict(start=day, end=end.date().isoformat())).raise_for_status().json()
    with decision_records.connection(store.v2_dir(project)) as db:
        evidence = field_evidence.read(db, record["fieldAssignment"]["key"])
        rows, _ = calibration.confirmed_rows(db, "model", {"OK"}, store.metadata(project)[0])
        _, overturned = calibration.sampled_rejects(db, "model", 0)
    return dict(trendPassed=trends["totals"]["passed"], confirmedPass=trends["hold"]["confirmedPass"], dayPassed=daily["passed"],
                failToPass=drift["failToPass"], good=evidence["confirmedGood"], unsampledGood=evidence["unsampledGood"],
                calibrationGood=sum(row["truth"] == "OK" for row in rows), overturned=overturned)


def word(api, base, answer, verdict, revision=0):
    """A person's word. A pass on a record without its photo (a model's reject, for one) needs the statement about the part."""
    said = dict(partChecked=True, note=NOTE) if not answer.get("fieldImageAvailable") and verdict == "OK" else {}
    confirm(api, base, answer, verdict, revision, **said).raise_for_status()


def good(api, base, answer, reviewers):  # noqa: F811
    word(api, base, answer, "OK")


def good_reject_withdrawn(api, base, answer, reviewers):  # noqa: F811
    for revision, verdict in enumerate(("OK", "NG", None)):
        word(api, base, answer, verdict, revision)


def settled(api, base, answer, reviewers):  # noqa: F811
    """Nobody's good opinion stands before it: one person rejects, another disagrees, and a manager settles it as good."""
    word(reviewers[1], base, answer, "NG")
    word(api, base, answer, "OK", 1)
    settled_line(api, f"{base}/line-decisions/{answer['decisionId']}", 2).raise_for_status()


ORDERS = {"a good opinion": good, "good, reject, withdrawal": good_reject_withdrawn, "a manager's settlement": settled}


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("model", ["OK", "NG"])
def test_such_a_record_adds_to_no_count_of_passes_or_good_parts(sender, reviewers, monkeypatch, model, order):  # noqa: F811  N5
    api, base, project, infer, undelivered = sender
    if model == "NG":
        stand_in(monkeypatch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
    answer = infer("part", capture="unproven").raise_for_status().json()
    record = recorded(project, answer)
    must((record["verdict"], record["modelVerdict"]) == ("재검" if model == "OK" else "불합격", model), record["reasons"])
    drawn(project, answer, model)
    before = numbers(api, base, project, record)
    ORDERS[order](api, base, record, reviewers)
    after = numbers(api, base, project, record)
    # A part the line was told to reject stays rejected; a good word on it is an opinion.
    check(recorded(project, answer)["verdict"] == ("재검" if model == "OK" else "불합격"), recorded(project, answer)["verdict"])
    check(after == before, {key: (before[key], after[key]) for key in before if before[key] != after[key]})
    # The control: the same word on a proven record is counted, so the comparison above can see something.
    # (Another photo for a reject: a person's reject of the same picture would hold this answer as a re-check. After a
    # settlement it has to look different as well: photos of a line that look alike count as one part, and a reject stands
    # after somebody else settled it as good, so that part gives no good one.)
    other = (dict(data=unlike(), file="plain-part.png") if order == "a manager's settlement" else
             dict(data=png(dot=5), file="plain-part.png") if model == "NG" else {})
    plain = infer("plain", **other).raise_for_status().json()
    if model == "OK":
        undelivered("plain", plain["decisionId"]).raise_for_status()  # a model's pass that waits for a person
    drawn(project, plain, model)
    held = numbers(api, base, project, record)
    word(api, base, recorded(project, plain), "OK")
    counted = numbers(api, base, project, record)
    seen = {key for key in held if counted[key] > held[key]}
    if model == "NG":   # the line was told to reject it: the word is an opinion, and counts nowhere either
        must(plain["verdict"] == "불합격", plain["reasons"])
        check(not seen, (seen, held, counted))
        # The control for these counts is a reject of the model that was drawn for a person before the line was answered
        # (they are drawn while automatic pass is held): the line heard a re-check, and the good word on a proven photo
        # that nobody judged before makes it a pass.
        hold(project)
        monkeypatch.setattr(field_evidence, "reject_sampled", lambda *_: True)
        shown = infer("drawn", data=png(dot=9), file="another-part.png").raise_for_status().json()
        must((shown["verdict"], recorded(project, shown)["modelVerdict"]) == ("재검", "NG"), shown["reasons"])
        held = numbers(api, base, project, record)
        word(api, base, recorded(project, shown), "OK")
        counted = numbers(api, base, project, record)
        seen = {key for key in held if counted[key] > held[key]}
    check(seen >= ({"trendPassed", "confirmedPass", "good", "calibrationGood"} if model == "OK"
                   else {"trendPassed", "failToPass", "overturned"}), (seen, held, counted))
