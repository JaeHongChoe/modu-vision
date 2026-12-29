"""The confirmation of a line record after the shown photo and the hidden first opinion met the line hardening: a pass on a
kept photo rests on that photo alone, one without a photo on the first person's statement alone, a statement is stored or
refused, and no refusal tells an inspector that somebody passed the record before them."""
import csv
import io
import json

import pytest

from backend.api.v2 import carried, decision_records, line_inference, store
from backend.tests.line_photos import damage
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_record_recovery_2026_12_23 import stored
from backend.tests.test_review_claude_guard_2026_12_22 import line_records  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

NOTE = "부품을 꺼내 표면을 확인했습니다."
WHOLE = dict(partChecked=True, note=NOTE)
STATEMENTS = (WHOLE, dict(partChecked=True), dict(note=NOTE))


def project(app, base):
    return project_of(app.state.core, base.rsplit("/", 1)[1])


def said(reply):
    return reply.status_code, reply.json().get("code"), reply.json().get("message")


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "no photo"])
def test_a_statement_tells_nobody_that_a_pass_waits(line_records, kept):  # noqa: F811
    """An undo with a statement is refused for the statement before it is asked whether there is anything to take back."""
    app, _, by, put, first_pass, confirm = line_records
    answers = {}
    for passed in (True, False):
        base, decision = put(kept)
        if passed:
            first_pass(base, decision, kept)
        by("member")
        before = stored(project(app, base), decision)
        tries = [dict(verdict=None, **statement) for statement in STATEMENTS] + [dict(verdict=None)]
        tries += [dict(verdict="OK", **statement) for statement in STATEMENTS if kept or statement != WHOLE]
        answers[passed] = [said(confirm(base, decision, revision=int(passed), **body)) for body in tries]
        assert stored(project(app, base), decision) == before
    assert answers[True] == answers[False]
    codes = [code for _, code, _ in answers[True]]
    assert codes[:4] == ["part_check_not_available"] * 3 + ["revision_conflict"], codes
    assert codes[4:] == (["part_check_not_available"] * 3 if kept else ["part_check_required"] * 2), codes
    assert all("재검으로 유지" in text for _, code, text in answers[True] if code == "part_check_not_available")


def test_a_pass_on_a_kept_photo_rests_on_the_photo_alone(line_records):  # noqa: F811
    app, api, by, put, _, confirm = line_records
    base, decision = put(True)
    before = stored(project(app, base), decision)
    assert said(confirm(base, decision, revision=0, verdict="OK"))[:2] == (422, "photo_not_shown")
    look_line(api, base, decision)
    for statement in STATEMENTS:   # opened or not: with a photo to decide on there is nothing to state
        assert said(confirm(base, decision, revision=0, verdict="OK", **statement))[:2] == (422, "part_check_not_available")
    assert stored(project(app, base), decision) == before
    answer = confirm(base, decision, revision=0, verdict="OK").raise_for_status().json()
    assert (answer["revision"], answer["notStored"], answer["verdict"]) == (1, [], "재검")
    assert "partChecked" not in answer["overrideHistory"][-1]


def test_the_second_person_has_no_statement_in_place_of_a_photo_that_was_lost(line_records):  # noqa: F811
    """They opened the photo, and it cannot be read any more: a statement of theirs would be dropped, so it is refused."""
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)
    first_pass(base, decision, True)
    by("member")
    look_line(api, base, decision)
    before = stored(project(app, base), decision)
    damage(project(app, base), before["photoHash"], b"no photo")
    assert said(confirm(base, decision, revision=1, verdict="OK", **WHOLE))[:2] == (422, "photo_not_shown")
    assert said(confirm(base, decision, revision=1, verdict="OK"))[:2] == (422, "part_check_required")
    assert stored(project(app, base), decision) == before
    answer = confirm(base, decision, revision=1, verdict="NG", **WHOLE).raise_for_status().json()
    assert (answer["revision"], answer["notStored"]) == (2, ["partChecked", "note"])
    kept = stored(project(app, base), decision)
    assert "notStored" not in kept and "revision" not in kept and NOTE not in json.dumps(kept, ensure_ascii=False)


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "no photo"])
def test_a_waiting_record_says_neither_that_nor_how_often_somebody_decided(line_records, kept):  # noqa: F811
    """The history of a waiting pass is empty like that of a record nobody decided: its length alone would tell. The number
    to send comes with the item of the person's own list, and the answer to a decision carries the next one."""
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(kept)
    first_pass(base, decision, kept)
    told = dict(legacyState=dict(revision=1, state=dict(humanVerdict="OK")), changedAfterFirstReply=dict(firstVerdict="합격", firstReasons=[]))
    row = dict(stored(project(app, base), decision), **told)
    with decision_records.connection(store.v2_dir(project(app, base))) as db:
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(row, ensure_ascii=False), decision))
        db.commit()
    by("member")
    lines = api.get(base + "/decisions?format=jsonl").raise_for_status().text.splitlines()
    shown = next(item for item in map(json.loads, lines) if item["decisionId"] == decision)
    listed = next(item for item in api.get(base + "/decisions").json()["items"] if item["decisionId"] == decision)
    table = csv.DictReader(io.StringIO(api.get(base + "/decisions?format=csv").content.decode("utf-8-sig")))
    cells = next(item for item in table if item["판정 번호"] == decision)
    assert shown["overrideHistory"] == listed["overrideHistory"] == [] and json.loads(cells["판정 변경 이력"]) == []
    assert shown["verdict"] == "재검" and shown.get("humanVerdict") is None
    assert not {"partCheck", "lineSecondCheck", "secondCheck", "carriedDecision", "recordedVerdict", *told} & shown.keys()
    assert "admin" not in json.dumps(shown) and "보관함" not in json.dumps(shown, ensure_ascii=False)
    item = next(entry for entry in api.get(base + "/review").json()["items"] if entry["id"] == f"line/{decision}")
    assert "admin" not in json.dumps(item)
    answer = confirm(base, decision, revision=item["revision"], verdict="NG").raise_for_status().json()
    assert answer["revision"] == item["revision"] + 1 == len(answer["overrideHistory"])


def act(api, base, decision, action, **more):
    return api.post(base + "/review/actions", json=dict(item=f"line/{decision}", action=action, **more))


def taken(api, base, decision):
    """The person takes the record, as the page does when it opens it. The claim as the page sends it back."""
    answer = act(api, base, decision, "claim").raise_for_status().json()
    return dict(claimedBy=answer["claimedBy"], claimedAt=answer["claimedAt"])


def holder(app, base, decision):
    return store.read_state(project(app, base)).get("reviewClaims", {}).get(f"line/{decision}", {}).get("owner")


def in_list(api, base, decision):
    return next((item for item in api.get(base + "/review?kind=line").raise_for_status().json()["items"]
                 if item["id"] == f"line/{decision}"), None)


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "no photo"])
def test_the_claim_of_a_line_record_ends_with_the_decision_it_was_taken_for(line_records, kept):  # noqa: F811
    """A pass, a disagreement with it, a settlement and a reject: after each the next person has the record at once."""
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(kept)
    taken(api, base, decision)
    by("member")
    assert in_list(api, base, decision) is None and said(act(api, base, decision, "claim"))[:2] == (409, "claimed")
    by("admin")
    first_pass(base, decision, kept)
    assert holder(app, base, decision) is None and in_list(api, base, decision) is None
    by("member")
    assert in_list(api, base, decision)["claimedBy"] is None
    claim = taken(api, base, decision)
    differs = confirm(base, decision, revision=1, verdict="NG", expectedClaim=claim).raise_for_status().json()
    assert differs["reasons"] == ["conflicting_decisions"] and holder(app, base, decision) is None
    by("admin")
    assert in_list(api, base, decision)["disagreement"]["decision"] == "OK"
    taken(api, base, decision)
    api.put(f"{base}/line-decisions/{decision}/settlement", json=dict(
        revision=2, verdict="NG", reason="부품에 흠이 있습니다.")).raise_for_status()
    assert holder(app, base, decision) is None
    base, decision = put(kept)
    taken(api, base, decision)
    confirm(base, decision, revision=0, verdict="NG").raise_for_status()
    assert holder(app, base, decision) is None
    by("member")   # somebody else's reject is contradicted at once, not after half an hour
    assert confirm(base, decision, revision=1, verdict=None).raise_for_status().json()["verdict"] == "재검"


@pytest.mark.parametrize("word", ["OK", "NG"])
def test_an_undo_needs_no_claim_and_is_refused_while_somebody_else_has_the_record(line_records, word):  # noqa: F811
    app, api, by, put, _, confirm = line_records
    base, decision = put(True)
    look_line(api, base, decision)

    def decided(revision):
        by("admin")
        claim = taken(api, base, decision)
        confirm(base, decision, revision=revision, verdict=word, expectedClaim=claim).raise_for_status()
        return claim

    def undo(revision, **more):
        return confirm(base, decision, revision=revision, verdict=None, **more)

    # Nobody has the record: without a claim, with the one that ended (a page from before), and with "mine".
    for revision, sent in ((0, lambda claim: {}), (2, lambda claim: dict(expectedClaim=claim)), (4, lambda claim: dict(expectedClaim="mine"))):
        claim = decided(revision)
        undo(revision + 1, **sent(claim)).raise_for_status()
        assert in_list(api, base, decision)["claimedBy"] is None
    if word == "OK":
        claim = decided(6)
        by("member")
        other = taken(api, base, decision)
        by("admin")
        before = stored(project(app, base), decision)
        for more in ({}, dict(expectedClaim=claim), dict(expectedClaim="mine")):
            assert said(undo(7, **more))[:2] == (409, "claimed")
        assert stored(project(app, base), decision) == before and holder(app, base, decision) == "member"
        by("member")
        act(api, base, decision, "release", expectedClaim=other).raise_for_status()
        by("admin")
        # A claim of somebody else's that is not there is still a mistake of the sender.
        assert said(undo(7, expectedClaim=other))[:2] == (409, "review_claim_changed")
        undo(7, expectedClaim=claim).raise_for_status()
    # The record is undecided again and the person takes it again: there is nothing to take back, and it stays theirs.
    taken(api, base, decision)
    assert said(undo(in_list(api, base, decision)["revision"], expectedClaim=claim))[:2] == (409, "revision_conflict")
    assert holder(app, base, decision) == "admin"


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "no photo"])
def test_the_ended_claim_tells_nobody_that_a_pass_waits(line_records, kept):  # noqa: F811
    """Whoever must not know that somebody passed the record gets the answers of a record nobody decided, by the list and by
    every action, once it is free. The number to send is the one difference (``docs/manual/limits.md``)."""
    app, api, by, put, first_pass, confirm = line_records
    answers = {}
    for passed in (True, False):
        base, decision = put(kept)
        claim = taken(api, base, decision)
        if passed:
            first_pass(base, decision, kept)
        else:
            act(api, base, decision, "release").raise_for_status()
        by("member")
        found = in_list(api, base, decision)
        assert found.pop("revision") == int(passed) and found.get("secondCheckOn") is (None if kept else True)
        (found.get("lineSender") or {}).pop("id", None)   # the key of this project
        told = [sorted(found), {key: value for key, value in found.items() if key not in ("id", "at", "originalUrl")}]
        for action in ("release", "takeover", "agree", "disagree", "decide", "claim", "claim", "release"):
            answer = act(api, base, decision, action)
            told.append((action, answer.status_code, answer.json().get("code"), answer.json().get("message"),
                         answer.json().get("claimedBy")))
        told.append(said(act(api, base, decision, "claim", expectedClaim=claim)))
        told.append(said(confirm(base, decision, revision=int(passed), verdict="NG", expectedClaim=claim)))
        told.append(said(confirm(base, decision, revision=int(passed), verdict=None, expectedClaim="mine")))
        answers[passed] = told
    assert answers[True] == answers[False]


def test_a_stored_decision_is_answered_also_when_its_claim_cannot_be_ended(line_records, monkeypatch):  # noqa: F811
    from backend.api.v2 import review_claims
    app, api, by, put, _, confirm = line_records
    base, decision = put(True)
    taken(api, base, decision)

    def broken(*_):
        raise OSError("disk")
    with monkeypatch.context() as patched:
        patched.setattr(review_claims, "end_claims", broken)
        assert confirm(base, decision, revision=0, verdict="NG").raise_for_status().json()["verdict"] == "불합격"
    assert holder(app, base, decision) == "admin"
    # A claim of the person's own that is still there is no obstacle to the undo, and stays: they have the record.
    confirm(base, decision, revision=1, verdict=None).raise_for_status()
    assert holder(app, base, decision) == "admin"


def withdrawn(api, base):
    """The passes of the line that were taken back, as the operation status lists them."""
    found = api.get(base + "/operations-status").raise_for_status().json()["withdrawnLinePasses"]
    assert found is None or found["count"] == len(found["items"]) > 0
    return found and found["items"]


def with_photo(app, base, decision):
    """The record is a pass that was taken back, like the one ``put(False)`` makes, and its photo was kept."""
    with decision_records.connection(store.v2_dir(project(app, base))) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])
        body.update(reasons=["source_decision_changed"],
                    sourceDecisionChanged=dict(reason="source_decision_changed", at=body["time"]))
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body, ensure_ascii=False), decision))
        db.execute("insert or replace into mes.line_copies values(?,?,null,null,'OK',?,?,?)",
                   (decision, "", carried.WITHDRAWN, "source_decision_changed", body["time"]))
        db.commit()


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "no photo"])
def test_a_pass_that_was_taken_back_stays_listed_until_the_record_is_decided_for_good(line_records, kept):  # noqa: F811
    app, api, by, put, first_pass, confirm = line_records

    def start():
        base, decision = put(kept)
        if kept:
            with_photo(app, base, decision)
        item, = withdrawn(api, base)
        assert item["decisionId"] == decision and item["reviewable"] is kept
        return base, decision, [item]

    base, decision, listed = start()
    first_pass(base, decision, kept)
    assert withdrawn(api, base) == listed
    by("member")   # they have the record in their list, and nothing here says that somebody passed it
    assert in_list(api, base, decision) and withdrawn(api, base) == listed
    if kept:   # two people passed it
        look_line(api, base, decision)
        assert confirm(base, decision, revision=1, verdict="OK").raise_for_status().json()["verdict"] == "합격"
        assert withdrawn(api, base) is None
        base, decision, listed = start()
        first_pass(base, decision, kept)
        by("member")
    confirm(base, decision, revision=1, verdict="NG").raise_for_status()   # they disagree: a manager settles it
    assert withdrawn(api, base) == listed
    by("admin")
    api.put(f"{base}/line-decisions/{decision}/settlement", json=dict(
        revision=2, verdict="NG", reason="부품에 흠이 있습니다.")).raise_for_status()
    assert withdrawn(api, base) is None

    base, decision, listed = start()   # a reject counts at once, and taking it back leaves a record to decide
    confirm(base, decision, revision=0, verdict="NG").raise_for_status()
    assert withdrawn(api, base) is None
    confirm(base, decision, revision=1, verdict=None).raise_for_status()
    assert withdrawn(api, base) == listed

    base, decision, listed = start()   # without the two-person check one person's pass is for good
    api.put(base + "/review/settings", json=dict(secondCheckPercent=0)).raise_for_status()
    if kept:
        look_line(api, base, decision)
    answer = confirm(base, decision, revision=0, verdict="OK", **({} if kept else WHOLE)).raise_for_status().json()
    assert answer["verdict"] == "합격" and withdrawn(api, base) is None


def started_again(project):
    """What a start of the service does with the project's line records: each is compared and derived again."""
    key = carried._key(project)
    for cache in (carried._built, carried._dirty, carried._stale):
        cache.discard(key)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.carry_index set version=version-1 where id=1")
    carried.ensure(project)


def told_and_taken_back(line_records, percent, reason):  # noqa: F811
    """A held photo that people passed: the line was told the pass, and then the device sent it back for ``reason``.
    ``(base, record, the people, the pass of one of them, the entry of the list)``."""
    app, api, by, put, _, confirm = line_records
    base, _ = put(True)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    sender = {"Authorization": "Bearer " + api.post(base + "/inference-keys", json=dict(name="둘째 라인")).json()["key"]}

    def infer():
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=1), "image/png")},
                        params=dict(partId="부품 8"), headers={**sender, "Idempotency-Key": "part-2"}).raise_for_status().json()

    decision = infer()["decisionId"]
    people = ["admin", "member"][:1 + bool(percent)]

    def passed(name, revision):
        by(name)
        look_line(api, base, decision)
        return confirm(base, decision, revision=revision, verdict="OK").raise_for_status().json()

    answers = [passed(name, revision) for revision, name in enumerate(people)]
    assert answers[-1]["verdict"] == "합격" and withdrawn(api, base) is None
    told = infer()
    assert (told["decisionId"], told["verdict"]) == (decision, "합격")
    api.post(base + "/line-answers/not-delivered", headers=sender, json=dict(
        requestKey="part-2", decisionId=decision, reason=reason)).raise_for_status()
    record = stored(project(app, base), decision)
    assert (record["verdict"], record["reasons"]) == ("재검", ["not_delivered"])
    listed = withdrawn(api, base)
    assert [(item["decisionId"], item["reason"], item["reviewable"]) for item in listed] == [(decision, "not_delivered", True)]
    return base, decision, people, passed, listed


@pytest.mark.usefixtures("line_passes")
@pytest.mark.parametrize("percent", [0, 100], ids=["one person", "two people"])
def test_a_pass_on_an_unproven_photo_leaves_the_list_with_the_last_decision_asked_for(line_records, percent):  # noqa: F811
    """The line was told a pass, and then the device says that the photo is not proven to be this part's. People pass the
    record all the same: it stays a re-check, and nothing is left to decide (R328)."""
    app, api, by, *_ = line_records
    base, decision, people, passed, listed = told_and_taken_back(line_records, percent, "capture_unproven")
    assert stored(project(app, base), decision)["capture"] == "unproven"
    for place, name in enumerate(people):
        for reader in ("admin", "member"):   # also whoever must not know that somebody passed it
            by(reader)
            assert withdrawn(api, base) == listed
        by(name)
        assert in_list(api, base, decision)
        answer = passed(name, len(people) + place)
    record = stored(project(app, base), decision)
    assert (answer["verdict"], answer["reasons"], record["humanVerdict"]) == ("재검", ["capture_unproven"], "OK")
    for again in (False, True):
        if again:
            started_again(project(app, base))
        for reader in ("admin", "member"):
            by(reader)
            assert in_list(api, base, decision) is None
            assert withdrawn(api, base) is None, "nobody is asked, and the list says that the record waits"


@pytest.mark.usefixtures("line_passes")
@pytest.mark.parametrize("found", ["nothing to decide on", "no line record", "a reject"])
def test_a_pass_that_was_taken_back_stays_listed_also_when_the_queue_cannot_offer_it(line_records, found):  # noqa: F811
    """Nobody decided it since, so the part is still to be looked for (R328). Only a reject is no pass that waits."""
    app, api, *_ = line_records
    base, decision, _, _, (entry,) = told_and_taken_back(line_records, 0, "plc_not_accepted")
    record = stored(project(app, base), decision)
    if found == "nothing to decide on":
        for key in ("fieldAssignment", "sourceDecisionChanged", "fieldImageAvailable", "answerState"):
            record.pop(key, None)
        assert line_inference.confirmation_basis(record) is None
    elif found == "a reject":
        record.update(verdict="불합격", humanVerdict="NG")
    else:
        record = dict(note="not a record")
    with decision_records.connection(store.v2_dir(project(app, base))) as db:
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(record, ensure_ascii=False), decision))
        db.commit()
    listed = withdrawn(api, base)
    if found == "a reject":
        assert listed is None
        return
    assert in_list(api, base, decision) is None
    known = found == "nothing to decide on"
    assert listed == [dict(entry, reviewable=False, name=entry["name"] if known else None, partId=entry["partId"] if known else None)]
