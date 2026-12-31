"""A pass whose two-person check cannot be matched is kept from whoever may decide the photo, like one that waits: what the
first person said, when, and who they are leave the server at no exit, before the comparison of a start and after it."""

# ruff: noqa: F811  (fixtures)
from __future__ import annotations

import csv
import io
import json
import sqlite3
import time

import pytest

from backend.api.v2 import decision_records, inspection, store
from backend.api.v2.errors import ApiV2Error
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import decide, model_pass, stand_in, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_open_totals_2026_12_23 import report
from backend.tests.test_secondcheck_undo_2026_12_24 import UNMATCHED, listed, set_action
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

FIRST = "firsthand"   # a name that nobody else has


def in_the_run(sql):
    def happen(case):
        with inspection.connection(case.root) as db:
            for one in sql.split(";"):
                db.execute(one)
            db.commit()
    return happen


def odd_answer(case):
    with store.transaction(case.project) as state:
        state.setdefault("reviewResults", {})[f"second/inspection/{case.id}/1"] = dict(action="agree", who=5, at=7)


# The pass cannot be matched: what is wrong, and whether the photo still holds the pass after the comparison.
UNMATCHED_PASSES = {
    "an action nobody can read": lambda case: set_action(case.project, case.run, 1, 1, "{"),
    "an action without the word of its row": lambda case: set_action(case.project, case.run, 1, 1, '{"kind": "decide", "seq": 1}'),
    "no history rows": in_the_run("delete from decisions;delete from decision_actions"),
    "a history row without an author": in_the_run("update decisions set actor=''"),
    "an entry of the record without its action": lambda case: case.record(lambda row: row["overrideHistory"][0].update(act=None)),
    "an entry of the record with an odd time": lambda case: case.record(lambda row: row["overrideHistory"][0].update(at=5)),
    "an odd answer of the second person": odd_answer,
}
# Nothing of the first person left the server in these before either.
OTHERS = {
    "a pass that waits": lambda case: None,
    "a history row with an odd time": in_the_run("update decisions set at='x'"),
    "an inspection that could not be read": exits.inspection_unread,
    "a reject nobody can link": exits.unlinked_reject,
}


def passed(reviewers, monkeypatch, happen, model="re-check"):
    """An inspector passes the photo, the check is on, first opinions are not shown; then ``happen``. ``model``: what the
    model says of the photo."""
    if model == "good":
        exits.stand._STORED_EVALUATION_PASSES["on"] = True
        stand_in(monkeypatch, model_pass)
    case = exits.Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.first = exits._person(case, FIRST, "inspector")
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)
    decide(case.first, case.run, case.summary, 1, "OK", 0, override=model == "good", visibleMs=700).raise_for_status()
    case.at = listed(case.api, case.run)[1]["reviewedAt"][:23]
    happen(case)
    return case


def said_by_the_first(case, reader):
    """``{exit: what of it}``: the name, the time and the verdict of the first person, wherever ``reader`` reads them."""
    urls = dict(photos=case.run + "/photos", rows=case.run + "/rows", rechecks=case.run + "/photos?verdict=REVIEW&current=true",
                results=case.run + "/results.csv", decisions=case.base + "/decisions", latest=case.base + "/decisions?reviewedOnly=true",
                decisions_csv=case.base + "/decisions?format=csv", decisions_jsonl=case.base + "/decisions?format=jsonl",
                search=case.base + "/decision-search?verdict=재검", review=case.base + "/review", inspection=case.run,
                home="/api/v2/home?limit=100", trends=case.base + "/operation-trends?days=2")
    found = {}
    for name, url in urls.items():
        text = reader.get(url).raise_for_status().content.decode("utf-8-sig")
        if said := [word for word in (FIRST, case.at) if word in text]:
            found[name] = said
        if name in ("photos", "rows"):
            row, = json.loads(text)["items"]
            word = row.get("recordedVerdict")
        elif name in ("decisions", "search"):
            row = next((row for row in json.loads(text)["items"] if row["decisionId"] == case.id), {})
            word = row.get("recordedVerdict") or row.get("overrideHistory") or None
        elif name in ("results", "decisions_csv"):
            word = next(csv.DictReader(io.StringIO(text))).get("당시 판정")
        else:
            continue
        if word:
            found.setdefault(name, []).append(word)
    return found


@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize("name", [*UNMATCHED_PASSES, *OTHERS])
def test_what_the_first_person_said_leaves_at_no_exit(reviewers, monkeypatch, name, started):
    case = passed(reviewers, monkeypatch, {**UNMATCHED_PASSES, **OTHERS}[name])
    if started:
        exits.compared_again(case)
    assert said_by_the_first(case, case.other) == {}
    # The manager reads all of it as before, and so does the person who said it.
    for reader in (case.api, case.first):
        assert FIRST in json.dumps(said_by_the_first(case, reader)), name


def passed_again(revision, body="{"):
    """The first person takes the pass back and passes again; then one of the three rows is damaged."""
    def happen(case):
        case.first.delete(case.run + "/photos/1/decision", params=dict(
            revision=1, policyRevision=case.summary["policyRevision"])).raise_for_status()
        decide(case.first, case.run, case.summary, 1, "OK", 2, override=True, visibleMs=700).raise_for_status()
        set_action(case.project, case.run, 1, revision, body)
    return happen


def content(**said):
    return lambda case: set_action(case.project, case.run, 1, 1, json.dumps(said))


# A comparison ends the pass, and what the photo had been is then the first person's word (R302). Of the two whose action
# itself cannot be read nobody can say it, so nobody is told.
ENDED = {
    "a history row with an odd time": OTHERS["a history row with an odd time"],
    "a history row without an author": UNMATCHED_PASSES["a history row without an author"],
    "content carried without a source": content(kind="carried", seq=1),
    "a settlement on the row of the decision": content(kind="settle", verdict="OK", seq=1),
    "passed again, the first row damaged": passed_again(1),
    "passed again, the undo damaged": passed_again(2),
}


def said_then(case, reader):
    """``당시 판정`` in the list, the rows, the page of the photo and the result file."""
    found = {}
    for name, url in dict(photos="/photos", rows="/rows", page="/photos?after=0&limit=1", rechecks="/photos?verdict=REVIEW&current=true").items():
        row, = reader.get(case.run + url).raise_for_status().json()["items"]
        assert (row["decision"], row["verdict"]) == (None, "REVIEW") and row["returnedFor"] in decision_records.NOT_MATCHED, row
        found[name] = row.get("recordedVerdict")
    line, = csv.DictReader(io.StringIO(reader.get(case.run + "/results.csv").raise_for_status().content.decode("utf-8-sig")))
    assert line["현재 판정"] == exits.REVIEW, line
    return {**found, "file": {"": None, exits.PASS: "OK"}[line["당시 판정"]]}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("model", ["re-check", "good"])
@pytest.mark.parametrize("name", ENDED)
def test_that_the_photo_had_been_a_pass_is_the_word_of_the_first_person(reviewers, monkeypatch, name, model):
    """The manager and the first person read it. The second person reads it only where it is the model's own word."""
    case = passed(reviewers, monkeypatch, ENDED[name], model)
    exits.compared_again(case)
    told = dict.fromkeys(("photos", "rows", "page", "rechecks", "file"), "OK")
    untold = dict.fromkeys(told)
    unread = name in ("content carried without a source", "a settlement on the row of the decision")
    for reader, tells in ((case.other, False), (case.first, not unread), (case.api, not unread)):
        assert said_then(case, reader) == (told if tells or model == "good" else untold)


# Read by the second person with name, time and the pass after a comparison: the photo was a re-check for another reason (R303).
SAID_ANOTHER = {
    "a disagreement on the row of the decision": content(kind="disagree", verdict="OK", via="second", seq=1),
    "an undo on the row of the decision": content(kind="undo", target=1, seq=1),
    "passed again, the last row says undo": passed_again(3, '{"kind": "undo", "target": 1, "seq": 3}'),
    "content carried without a source": ENDED["content carried without a source"],
}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize("model", ["re-check", "good"])
@pytest.mark.parametrize("name", SAID_ANOTHER)
def test_an_action_that_says_another_one_tells_nothing_of_the_first_person(reviewers, monkeypatch, name, model, started):
    case = passed(reviewers, monkeypatch, SAID_ANOTHER[name], model)
    if started:
        exits.compared_again(case)
    found = said_by_the_first(case, case.other)
    if model == "good":   # its own word, in the inspection only: from a start on, or once the first reader named the photo
        for exit in ("photos", "rows", "results"):
            assert found.pop(exit, None) in (["OK"], [exits.PASS], *([] if started else [None]))
    assert found == {}
    row = listed(case.api, case.run)[1]
    assert "OK" not in (row["decision"], row["verdict"]) and UNMATCHED in (row["reasonCode"], row["returnedFor"]), row
    answer = case.other.post(case.run + "/reports")
    assert (answer.status_code, answer.json()["code"]) == (403, "report_photos_open"), answer.text


def test_a_pass_that_ended_for_another_reason_is_told_to_everybody(reviewers, monkeypatch):
    """As before: nobody is asked for a second opinion on it, and the first person took it back."""
    case = passed(reviewers, monkeypatch, lambda case: None)
    decide(case.first, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    case.first.delete(case.run + "/photos/1/decision", params=dict(
        revision=2, policyRevision=case.summary["policyRevision"])).raise_for_status()
    rows = [listed(reader, case.run)[1] for reader in (case.api, case.first, case.other)]
    assert [(row["returnedFor"], row["recordedVerdict"]) for row in rows] == [("decision_undone", "OK")] * 3


@pytest.mark.parametrize("name", UNMATCHED_PASSES)
def test_the_photo_is_a_re_check_for_the_second_person_with_the_reason(reviewers, monkeypatch, name):
    """Before the comparison: 재검 for every reader, with the reason that names nobody, and a decision ends it."""
    case = passed(reviewers, monkeypatch, UNMATCHED_PASSES[name])
    row = listed(case.other, case.run)[1]
    assert (row["decision"], row["verdict"], row["reasonCode"]) == (None, "REVIEW", UNMATCHED), row
    line, = csv.DictReader(io.StringIO(case.other.get(case.run + "/results.csv").content.decode("utf-8-sig")))
    assert line["현재 판정"] == exits.REVIEW and line["재검토 사유"] == row["reasonMessage"] and not line["두 사람 확인"], line
    refused = case.other.delete(case.run + "/photos/1/decision", params=dict(
        revision=row["decisionRevision"], policyRevision=case.summary["policyRevision"]))
    # The number 0 is that of a photo nobody decided: no page offers to take that back, and the form of the request says so.
    assert refused.status_code == (409 if row["decisionRevision"] else 422), refused.text
    answer = decide(case.other, case.run, case.summary, 1, "NG", row["decisionRevision"], visibleMs=600)
    if name == "a history row without an author":   # the ledger knows a word that the inspection lacks: compared first, as ever
        assert (answer.status_code, answer.json()["code"]) == (503, "records_differ"), answer.text
        return
    answer.raise_for_status()
    end = listed(case.api, case.run)[1]
    if name == "no history rows":   # the file found that the records differ: the rows are written again from the record
        # before the decision, and it answers a pass that waits, like any other. Without the file: the next test.
        assert (end["decision"], end["verdict"], end["disputedDecision"]) == (None, "REVIEW", "OK"), end
        return
    assert end["decision"] == "NG", end


@pytest.mark.parametrize("name", ["an action nobody can read", "an action without the word of its row"])
def test_the_number_stays_when_the_comparison_ends_the_pass_before_the_answer(reviewers, monkeypatch, name):
    """The background comparison can come between the list and the decision. The person sends the number they were shown, and
    a new look at the list does not say by its number that somebody had passed the photo."""
    case = passed(reviewers, monkeypatch, UNMATCHED_PASSES[name])
    revision = listed(case.other, case.run)[1]["decisionRevision"]
    exits.compared_again(case)
    ended = listed(case.api, case.run)[1]
    assert (ended["decision"], ended["decisionRevision"], ended["returnedFor"]) == (None, 1, UNMATCHED), ended
    for url in ("/photos", "/rows", "/photos?after=0&limit=1", "/photos?verdict=REVIEW&current=true"):
        row, = case.other.get(case.run + url).raise_for_status().json()["items"]
        assert row["decisionRevision"] == revision == 0, (url, row)
    decide(case.other, case.run, case.summary, 1, "NG", revision, visibleMs=600).raise_for_status()
    end = listed(case.other, case.run)[1]
    assert (end["decision"], end["decisionRevision"]) == ("NG", 2), end


def test_a_reject_on_a_pass_without_its_rows_counts_at_once_when_nothing_was_compared(reviewers, monkeypatch):
    case = passed(reviewers, monkeypatch, UNMATCHED_PASSES["no history rows"])
    row = listed(case.other, case.run)[1]
    decide(case.other, case.run, case.summary, 1, "NG", row["decisionRevision"], visibleMs=600).raise_for_status()
    assert listed(case.api, case.run)[1]["decision"] == "NG"


@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize("name", ["an action nobody can read", "an odd answer of the second person", "no history rows"])
def test_no_report_is_handed_to_who_may_decide_the_photo(reviewers, monkeypatch, name, started):
    """A report names who decided what. The manager gets it; the second person gets none until the photo is decided again,
    with the sentence that every photo gets which is open for them."""
    case = passed(reviewers, monkeypatch, lambda case: None)
    made = case.api.post(case.run + "/reports").raise_for_status().json()["id"]
    UNMATCHED_PASSES[name](case)
    if started:
        exits.compared_again(case)
    report(case.api, case.base, case.run)
    answer = case.other.get(f"{case.base}/report-jobs/{made}/html")
    assert (answer.status_code, answer.json()["code"]) == (403, "report_photos_open"), answer.text
    assert FIRST not in answer.text and "두 사람" not in answer.text


def test_the_report_of_a_pass_that_waits_says_that_a_photo_is_open(reviewers, monkeypatch):
    case = passed(reviewers, monkeypatch, lambda case: None)
    made = case.api.post(case.run + "/reports").raise_for_status().json()["id"]
    report(case.api, case.base, case.run)
    answer = case.other.get(f"{case.base}/report-jobs/{made}/html")
    assert answer.status_code == 403 and "아직 판정하지 않은 사진이 있어" in answer.text and "두 사람" not in answer.text


def test_a_locked_inspection_does_not_hold_up_the_refusal(reviewers, monkeypatch):
    """The inspection is asked only for the better sentence. While somebody else holds its file the answer took 30 s. Now it is
    not waited for at all, and the sentence is the general one."""
    case = passed(reviewers, monkeypatch, UNMATCHED_PASSES["an action nobody can read"])
    state = store.metadata(case.project)[0]
    held = sqlite3.connect(case.root / "run.sqlite", isolation_level=None)
    try:
        held.execute("pragma locking_mode=exclusive")
        held.execute("begin exclusive")
        asked = time.monotonic()
        with pytest.raises(ApiV2Error) as refused:
            decision_records.require_unmasked_document(case.project, state, "inspector")
        took = time.monotonic() - asked
    finally:
        held.close()
    assert refused.value.status == 403 and refused.value.message == "두 사람 확인이 끝나면 조회할 수 있습니다."
    assert took < 10, took


def test_with_the_check_off_nothing_is_withheld(reviewers, monkeypatch):
    """As for a pass that waited: without the check nobody is a second person."""
    case = passed(reviewers, monkeypatch, UNMATCHED_PASSES["an action nobody can read"])
    percent(case.api, case.base, 0)
    exits.compared_again(case)   # the first reader of the photo asks for the same
    told = said_by_the_first(case, case.other)
    assert FIRST in json.dumps(told) and told == said_by_the_first(case, case.api)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        row = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
    assert not decision_records.hidden_review(row, store.metadata(case.project)[0], "inspector")
