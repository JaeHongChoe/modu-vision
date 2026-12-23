"""A person's pass whose decision record holds an entry nobody can read (R7-2): every reader answers what the record
answers, a re-check with its reason, with the two-person check on and off, and somebody is asked to decide it again."""
import csv
import io
import json

import pytest

from backend.api.v2 import decision_records, live_copies, record_recovery, store
from backend.tests.test_carried_decisions import ledger, photo, run_id, trends
from backend.tests.test_copy_folders_follow_2026_12_23 import KINDS, a_round_of_the_loop, floor  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_settled_agreement_2026_12_23 import PASS, REVIEW, inspected, plant, says  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401

CODE = record_recovery.UNMATCHED
REASON = decision_records.reason_details([CODE])[0]["message"]
ODD = {
    "the last entry is a number": lambda record: record["overrideHistory"].__setitem__(-1, 7),
    "the last entry is a word": lambda record: record["overrideHistory"].__setitem__(-1, "NG"),
    "an earlier entry is null": lambda record: record["overrideHistory"].__setitem__(-2, None),
    "the history is an object": lambda record: record.update(overrideHistory={}),
    "the history is empty": lambda record: record.update(overrideHistory=[]),
    "there is no history": lambda record: record.pop("overrideHistory"),
    "its number is a text": lambda record: record["overrideHistory"][-1].update(revision=str(record["overrideHistory"][-1]["revision"])),
    "its number is true": lambda record: record["overrideHistory"][-1].update(revision=True),
    "its author is a tab": lambda record: record["overrideHistory"][-1].update(actor="\t"),
    "its time is a number": lambda record: record["overrideHistory"][-1].update(at=7),
    "the assignment has no key": lambda record: record["fieldAssignment"].pop("key"),
    "the assignment has no settings": lambda record: record["fieldAssignment"].pop("config"),
}


def spoil(plant, run, how):
    identifier = run_id(run) + "-1"
    with decision_records.connection(store.v2_dir(plant.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
        ODD[how](record)
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(record, ensure_ascii=False), identifier))
    decision_records._uninterpreted.clear()


def entry(person, base, run):
    """The entry of the photo in this person's review list."""
    items = person.get(base + "/review", params=dict(limit=500)).raise_for_status().json()["items"]
    return next((item for item in items if item.get("run") == run_id(run) and str(item.get("photoId")) == "1"), None)


def day(person, base):
    bounds = person.get(base + "/operation-day").raise_for_status().json()
    return person.get(base + "/decision-summary", params={key: bounds[key] for key in ("start", "end")}).raise_for_status().json()


def says_recheck(plant, run, *, checked):
    """The photo in every reader the screens use, for every role that opens them."""
    identifier = run_id(run) + "-1"
    for person in (plant.manager, plant.second, plant.first):
        record = ledger(person, plant.base)[identifier]
        assert (record["verdict"], record["recordedVerdict"], record["reasons"]) == (REVIEW, PASS, [CODE]), record
        opened = person.get(run + "/photos", params=dict(after=0, limit=1)).json()["items"][0]
        for row in (photo(person, run), opened, person.get(run + "/rows").json()["items"][0]):
            assert (row["decision"], row["recordedVerdict"], row["reasonCode"], row["reasonMessage"]) == (
                "REVIEW", "OK", CODE, REASON), row
            assert row["settledPassAsks"] is True and row.get("secondCheck") == ("unmatched" if checked else None), row
        text = person.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
        line, = csv.DictReader(io.StringIO(text))
        assert REVIEW in line.values() and REASON in line.values(), line
        asked = entry(person, plant.base, run)
        assert asked and (asked["kind"], asked["reason"], asked["reasonText"]) == ("inspection", CODE, REASON), asked
        counts = person.get(plant.base + "/review", params=dict(summary=True)).raise_for_status().json()["counts"]
        assert counts["inspection"] == 1, counts
        summary = day(person, plant.base)
        assert (summary["passed"], summary["waiting"], summary["unreadable"]) == (1, 1, [identifier]), summary
        found = person.get(plant.base + "/decision-search", params=dict(verdict=REVIEW)).raise_for_status().json()["items"]
        assert [row["decisionId"] for row in found] == [identifier]
        listed = person.get(run + "/photos", params=dict(verdict="REVIEW", current=True)).json()
        assert [row["id"] for row in listed["items"]] == [1] and listed["total"] == 1
        status = person.get(run).json()
        assert status["counts"].get("OK", 0) == 0 and status["reviewCount"] == 1, status
    totals = trends(plant.manager, plant.base)
    assert (totals["passed"], totals["pending"]) == (1, 1), totals


def test_the_query_and_the_program_ask_the_same_of_a_record():
    """``ILLEGIBLE`` picks the candidates of every count, ``legible`` answers for one record."""
    import sqlite3

    good = dict(event="decision", actor="first", at="2026-12-24T00:00:00+00:00", revision=1, decision="OK")
    sample = dict(key=json.dumps(["model", 1]), config=dict(modelId="model"))
    histories = [None, [], {}, 3, "text", [None], [7], [good], [7, good], [good, 7], [good, dict(event="undo", actor="first")],
                 [dict(good, stands=True), dict(event="undo", actor="first")],
                 [dict(good, stands=True, actor=" "), dict(event="undo", actor="first")],
                 [dict(good, event="settlement", at=None, revision=None)], [{}],
                 *([dict(good, **{field: value})] for field in ("actor", "at", "revision") for value in (
                     None, "", " ", "\t", "\n \u3000", "\u200b", "1", 0, 1, -1, 1.0, 2, True, False, [], ["first"], {})),
                 *([{key: value for key, value in good.items() if key != field}] for field in good)]
    samples = [None, sample, {}, [], [1], 7, "text", dict(stream="audit"), dict(sample, key=None), dict(sample, config=None),
               *(dict(sample, key=key) for key in ("", "[", "[]", "[1]", "{}", '"model"', 7, [], ["model"])),
               *(dict(sample, config=config) for config in ([], 7, "text", {}))]
    records = [dict(humanVerdict=human, overrideHistory=history, **more) for human in ("OK", None) for history in histories
               for more in ({}, dict(sorting=True), dict(decisionSourceRun="r"), dict(carriedDecision=dict(sourceRun="r")))]
    records += [dict(humanVerdict="OK", overrideHistory=[good], fieldAssignment=assignment) for assignment in samples]
    records += [dict(humanVerdict="OK"), dict(humanVerdict=None)]
    with sqlite3.connect(":memory:") as db:
        differ = [(record, bool(odd)) for record in records if bool(
            odd := db.execute(f"select {decision_records.ILLEGIBLE} from (select ? as body)", (json.dumps(record),)).fetchone()[0])
            is decision_records.legible(record)]
    assert not differ, differ[:5]
    assert decision_records.legible(dict(humanVerdict="OK", overrideHistory=[good], fieldAssignment=sample))


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("how", ODD)
def test_a_record_nobody_can_read_is_a_recheck_everywhere_and_asked_for(plant, how, check):  # noqa: F811
    run, good = (inspected(plant, ("first", "NG"), ("first", "OK")) for _ in range(2))
    percent(plant.manager, plant.base, 100)
    for part in (run, good):
        says(plant.second, part, "OK").raise_for_status()
    percent(plant.manager, plant.base, check)
    assert photo(plant.manager, run)["decision"] == "OK" and entry(plant.first, plant.base, run) is None
    spoil(plant, run, how)
    says_recheck(plant, run, checked=check)
    for value in (100 - check, check):   # the setting changes nothing about it
        percent(plant.manager, plant.base, value)
        says_recheck(plant, run, checked=value)
    _restart(plant.project, service=True)
    says_recheck(plant, run, checked=check)
    assert photo(plant.manager, good)["decision"] == "OK"

    # Anybody who may decide photos ends it with a decision of their own, as the review screen sends it.
    says(plant.first, run, "OK").raise_for_status()
    if check:
        assert (photo(plant.first, run)["decision"], photo(plant.first, run)["secondCheck"]) == ("REVIEW", "pending")
        says(plant.second, run, "OK").raise_for_status()
    record = ledger(plant.manager, plant.base)[run_id(run) + "-1"]
    assert record["verdict"] == PASS and photo(plant.manager, run)["decision"] == "OK"
    assert record["overrideHistory"] and all(event["event"] == "decision" for event in record["overrideHistory"]), record
    assert entry(plant.first, plant.base, run) is entry(plant.second, plant.base, run) is None
    assert day(plant.manager, plant.base)["unreadable"] == []


def test_an_entry_the_inspection_does_not_have_is_compared_first(plant):  # noqa: F811
    """The record is longer than the history of the inspection: the first answer says that the two are compared again."""
    percent(plant.manager, plant.base, 100)
    run, _ = (inspected(plant, ("first", "OK"), ("second", "OK")) for _ in range(2))
    ODD["one entry more"] = lambda record: record["overrideHistory"].insert(0, None)
    try:
        spoil(plant, run, "one entry more")
    finally:
        del ODD["one entry more"]
    says_recheck(plant, run, checked=100)
    first = says(plant.first, run, "OK")
    assert first.status_code == 503 and first.json()["code"] == "records_differ", first.text
    says(plant.first, run, "OK").raise_for_status()
    says(plant.second, run, "OK").raise_for_status()
    assert ledger(plant.manager, plant.base)[run_id(run) + "-1"]["verdict"] == PASS


def test_a_reject_ends_it_too(plant):  # noqa: F811
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    spoil(plant, run, "the last entry is a number")
    says(plant.second, run, "NG").raise_for_status()
    assert ledger(plant.manager, plant.base)[run_id(run) + "-1"]["verdict"] == "불합격"
    assert photo(plant.manager, run)["decision"] == "NG" and day(plant.manager, plant.base)["unreadable"] == []


def test_a_day_that_cannot_be_summed_names_the_record(plant):  # noqa: F811
    run = inspected(plant, ("first", "OK"))
    identifier = run_id(run) + "-1"
    with decision_records.connection(plant.directory) as db:
        db.execute("update mes.decisions set body=json_remove(body,'$.modelId') where id=?", (identifier,))
    bounds = plant.manager.get(plant.base + "/operation-day").json()
    refused = plant.manager.get(plant.base + "/decision-summary", params={key: bounds[key] for key in ("start", "end")})
    assert refused.status_code == 409 and refused.json()["details"] == dict(decisionId=identifier)
    assert refused.json()["code"] == "decision_summary_unavailable" and identifier in refused.json()["message"]


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("kind", KINDS)
def test_its_file_leaves_the_pass_folder_until_a_person_decided_again(floor, kind, check):  # noqa: F811
    percent(floor.api, floor.base, check)
    part = floor.copied(kind)
    floor.say(part, "OK")
    if check:
        floor.second(part, "OK")
    floor.check(part, PASS)
    spoil(floor, part.run, "the last entry is a number")
    a_round_of_the_loop(floor.project)
    floor.check(part, REVIEW)
    _restart(floor.project, service=True)
    floor.check(part, REVIEW)
    floor.say(part, "OK", override=False)
    if check:
        floor.second(part, "OK")
    floor.check(part, PASS)
