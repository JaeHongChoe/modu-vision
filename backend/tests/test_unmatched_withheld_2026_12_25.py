"""A pass whose two-person check cannot be matched is kept from whoever may decide the photo, like one that waits: what the
first person said, when, and who they are leave the server at no exit, before the comparison of a start and after it."""

# ruff: noqa: F811  (fixtures)
from __future__ import annotations

import csv
import io
import json

import pytest

from backend.api.v2 import decision_records, inspection, store
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass, terminal, upload  # noqa: F401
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
    "a readable action with wrong content": lambda case: set_action(case.project, case.run, 1, 1, '{"kind": "decide", "seq": 1}'),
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


def passed(reviewers, monkeypatch, happen):
    """An inspector passes the photo, the check is on, first opinions are not shown; then ``happen``."""
    case = exits.Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    case.first = exits._person(case, FIRST, "inspector")
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)
    decide(case.first, case.run, case.summary, 1, "OK", 0, visibleMs=700).raise_for_status()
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
    found = said_by_the_first(case, case.other)
    if started:
        # The inspection ended the pass and names nobody. That the photo had been one is told to everybody, as of every
        # pass that a person has to decide anew.
        for exit in ("photos", "rows", "results"):
            assert found.pop(exit, ["OK"]) in ([exits.PASS], ["OK"]), found
    assert found == {}
    # The manager reads all of it as before, and so does the person who said it.
    for reader in (case.api, case.first):
        assert FIRST in json.dumps(said_by_the_first(case, reader)), name


@pytest.mark.parametrize("name", UNMATCHED_PASSES)
def test_the_photo_is_a_re_check_for_the_second_person_with_the_reason(reviewers, monkeypatch, name):
    """Before the comparison: 재검 for every reader, with the reason that names nobody, and a decision ends it."""
    case = passed(reviewers, monkeypatch, UNMATCHED_PASSES[name])
    row = listed(case.other, case.run)[1]
    if name == "a readable action with wrong content":
        assert (row["decision"], row["verdict"]) == (None, "REVIEW") and row["reasonCode"] != UNMATCHED   # it waits until a start
        return
    assert (row["decision"], row["verdict"], row["reasonCode"]) == (None, "REVIEW", UNMATCHED), row
    line, = csv.DictReader(io.StringIO(case.other.get(case.run + "/results.csv").content.decode("utf-8-sig")))
    assert line["현재 판정"] == exits.REVIEW and line["재검토 사유"] == row["reasonMessage"] and not line["두 사람 확인"], line
    refused = case.other.delete(case.run + "/photos/1/decision", params=dict(
        revision=row["decisionRevision"], policyRevision=case.summary["policyRevision"]))
    assert refused.status_code == 409, refused.text
    answer = decide(case.other, case.run, case.summary, 1, "NG", row["decisionRevision"], visibleMs=600)
    if name == "a history row without an author":   # the ledger knows a word that the inspection lacks: compared first, as ever
        assert (answer.status_code, answer.json()["code"]) == (503, "records_differ"), answer.text
        return
    answer.raise_for_status()
    assert listed(case.api, case.run)[1]["decision"] == "NG"


@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize("name", ["an action nobody can read", "an odd answer of the second person", "no history rows"])
def test_no_report_is_handed_to_who_may_decide_the_photo(reviewers, monkeypatch, name, started):
    """A report names who decided what. The manager gets it; the second person gets none, with a sentence that says what
    ends it, until the photo is decided again."""
    case = passed(reviewers, monkeypatch, lambda case: None)
    made = case.api.post(case.run + "/reports").raise_for_status().json()["id"]
    UNMATCHED_PASSES[name](case)
    if started:
        exits.compared_again(case)
    report(case.api, case.base, case.run)
    answer = case.other.get(f"{case.base}/report-jobs/{made}/html")
    assert (answer.status_code, answer.json()["code"]) == (403, "blind_second_check"), answer.text
    assert FIRST not in answer.text
    # The record is whole until a comparison, and then says of an unreadable action that a new decision ends it.
    assert ("대조할 수 없는 판정" in answer.text) == (started and name == "an action nobody can read"
                                              or name == "an odd answer of the second person"), answer.text


def test_with_the_check_off_nothing_is_withheld(reviewers, monkeypatch):
    """As for a pass that waited: without the check nobody is a second person."""
    case = passed(reviewers, monkeypatch, UNMATCHED_PASSES["an action nobody can read"])
    percent(case.api, case.base, 0)
    assert FIRST in json.dumps(said_by_the_first(case, case.other)["photos"])
    exits.compared_again(case)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        row = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
    assert not decision_records.hidden_review(row, store.metadata(case.project)[0], "inspector")
