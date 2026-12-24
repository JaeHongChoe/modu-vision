"""The confirmation of a line record after the shown photo and the hidden first opinion met the line hardening: a pass on a
kept photo rests on that photo alone, one without a photo on the first person's statement alone, a statement is stored or
refused, and no refusal tells an inspector that somebody passed the record before them."""
import csv
import io
import json

import pytest

from backend.api.v2 import decision_records, store
from backend.tests.photo_shown import look_line
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_record_recovery_2026_12_23 import book, stored
from backend.tests.test_review_claude_guard_2026_12_22 import line_records  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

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
    with book(project(app, base)) as db:
        db.execute("update mes.field_images set data=?", (b"no photo",))
    before = stored(project(app, base), decision)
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


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "the claim of a line record outlives the decision it was taken for: for up to 30 minutes nobody else can give the second "
    "opinion. The claim of an inspected photo ends with its decision (review_claims.end_claim)"))
def test_the_claim_of_a_line_record_ends_with_the_decision_it_was_taken_for(line_records):  # noqa: F811
    app, api, by, put, first_pass, _ = line_records
    base, decision = put(True)
    taken = dict(item=f"line/{decision}", action="claim")
    api.post(base + "/review/actions", json=taken).raise_for_status()
    first_pass(base, decision, True)
    by("member")
    assert api.post(base + "/review/actions", json=taken).status_code == 200
