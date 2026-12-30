"""A person's pass whose decision record holds an entry nobody can read (R7-2): every reader answers what the record
answers, a re-check with its reason, with the two-person check on and off, and somebody is asked to decide it again."""
import csv
import hashlib
import io
import json
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api.v2 import (decision_reasons, decision_records, field_evidence, field_reviews, history_entries, inspection, lifecycle, line_inference,
                            line_originals, live_copies, record_recovery, report_tables, store)
from backend.tests.test_carried_decisions import ledger, photo, run_id, trends
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401  (floor: fixture)
    KINDS, REJECT, a_round_of_the_loop, floor, ledger_goes,
)
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, line, reviewers  # noqa: F401
from backend.tests.test_field_evidence import config, confirm, inspect as sampled
from backend.tests.line_photos import file_of, lose
from backend.tests.photo_shown import look_line, settled_line
from backend.tests.test_join_copy_folders_2026_12_23 import confirms_again, shown_elsewhere
from backend.tests.test_settled_agreement_2026_12_23 import PASS, REVIEW, inspected, plant, says  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_enumeration import _copy
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

CODE = record_recovery.UNMATCHED
REASON = decision_records.reason_details([CODE])[0]["message"]
LISTED = (REASON, decision_reasons.SAMPLE_UNREADABLE)   # the list of what to confirm says which of the two it is
ODD = {
    "the last entry is a number": lambda record: record["overrideHistory"].__setitem__(-1, 7),
    "the last entry is a word": lambda record: record["overrideHistory"].__setitem__(-1, "NG"),
    "an earlier entry is null": lambda record: record["overrideHistory"].__setitem__(-2, None),
    "the history is an object": lambda record: record.update(overrideHistory={}),
    "its number is a text": lambda record: record["overrideHistory"][-1].update(revision=str(record["overrideHistory"][-1]["revision"])),
    "its number is true": lambda record: record["overrideHistory"][-1].update(revision=True),
    "its author is a tab": lambda record: record["overrideHistory"][-1].update(actor="\t"),
    "its time is a number": lambda record: record["overrideHistory"][-1].update(at=7),
    "the assignment has no key": lambda record: record["fieldAssignment"].pop("key"),
    "the assignment has no settings": lambda record: record["fieldAssignment"].pop("config"),
}


def stored(plant, run):
    """The record as the ledger holds it."""
    with decision_records.connection(store.v2_dir(plant.project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (run_id(run) + "-1",)).fetchone()[0])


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
    """The photo in every reader the screens use, for every role that opens them. With the check on, what the first person
    said is kept from the second (``review_claims.withheld``): an ordinary re-check with the same reason."""
    identifier = run_id(run) + "-1"
    for person in (plant.manager, plant.second, plant.first):
        withheld = checked and person is plant.second
        record = ledger(person, plant.base)[identifier]
        assert (record["verdict"], record.get("recordedVerdict"), record["reasons"]) == (REVIEW, None if withheld else PASS, [CODE]), record
        opened = person.get(run + "/photos", params=dict(after=0, limit=1)).json()["items"][0]
        for row in (photo(person, run), opened, person.get(run + "/rows").json()["items"][0]):
            assert (row["reasonCode"], row["reasonMessage"]) == (CODE, REASON), row
            if withheld:
                assert (row["decision"], row["verdict"], row.get("recordedVerdict"), row["reviewer"]) == (None, "REVIEW", None, None), row
                assert not row.get("settledPassAsks") and not row.get("secondCheck"), row
                continue
            assert (row["decision"], row["recordedVerdict"]) == ("REVIEW", "OK"), row
            assert row["settledPassAsks"] is True and row.get("secondCheck") == ("unmatched" if checked else None), row
        text = person.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
        line, = csv.DictReader(io.StringIO(text))
        assert REVIEW in line.values() and REASON in line.values(), line
        asked = entry(person, plant.base, run)
        sample = decision_records.sample_unreadable(stored(plant, run))
        assert asked and (asked["kind"], asked["reason"], asked["reasonText"]) == ("inspection", CODE, LISTED[sample]), asked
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
    good = dict(pid=1, event="decision", actor="first", at="2026-12-24T00:00:00+00:00", revision=1, decision="OK", previous=None)
    sample = dict(key=json.dumps(["model", 1]), config=dict(modelId="model"), bundle="b", group=None, stream="held", excluded=False,
                  wouldPass=True)
    undone = dict(good, event="undo", revision=2, previous="OK")
    histories = [None, [], {}, 3, "text", [None], [7], [good], [7, good], [good, 7], [good, undone], [dict(good, stands=True), undone],
                 [dict(good, stands=True, actor=" "), undone], [dict(good, stands=True), dict(good, stands=True, revision=2), undone],
                 [dict(good, event="settlement", at=None, revision=None)], [{}],
                 *([dict(good, **{field: value})] for field in ("actor", "at", "revision") for value in (
                     None, "", " ", "\t", "\n \u3000", "\u200b", "1", 0, 1, -1, 1.0, 2, True, False, [], ["first"], {})),
                 *([{key: value for key, value in good.items() if key != field}] for field in good)]
    samples = [None, sample, {}, [], [1], 7, "text", dict(stream="audit"), dict(sample, key=None), dict(sample, config=None),
               *(dict(sample, key=key) for key in ("", "[", "[]", "[1]", "{}", '"model"', 7, [], ["model"])),
               *(dict(sample, config=config) for config in ([], 7, "text", {}))]
    records = [dict(humanVerdict=human, overrideHistory=history, **more) for human in ("OK", "NG", None) for history in histories
               for more in ({}, dict(sorting=True), dict(decisionSourceRun="r"), dict(carriedDecision=dict(sourceRun="r")))]
    records += [dict(humanVerdict="OK", overrideHistory=[good], fieldAssignment=assignment) for assignment in samples]
    records += [dict(humanVerdict="OK"), dict(humanVerdict=None)]
    with sqlite3.connect(":memory:") as db:
        history_entries.register(db)
        differ = [(record, bool(odd)) for record in records if bool(
            odd := db.execute(f"select {decision_records.ILLEGIBLE} from (select ? as body)", (json.dumps(record),)).fetchone()[0])
            is decision_records.legible(record)]
    assert not differ, differ[:5]
    assert decision_records.legible(dict(humanVerdict="OK", overrideHistory=[good], fieldAssignment=sample))
    assert decision_records.legible(dict(humanVerdict="OK", overrideHistory=[dict(good, stands=True), undone]))


GONE = object()
BLANK = ("", " ", "\t", "\n", " \r\n\t", "\u00a0", "\u3000")
# Of each value that supports a person's pass: what may stand in its place in a damaged record.
DAMAGED = {
    "overrideHistory": (GONE, None, [], {}, "", " ", "text", 7, True, [None], [7], ["text"], [[]]),
    "actor": (GONE, None, *BLANK, 7, True, [], ["first"], {}),
    "revision": (GONE, None, "", " ", "1", "unknown", True, False, 0, -1, 1.0, 1.5, [], {}),
    "at": (GONE, None, *BLANK, 7, [], {}),
    "fieldAssignment": ("", "text", 7, True, [], [1], {}, dict(stream="audit")),
    "key": (GONE, None, *BLANK, "[", "[]", "[1]", "{}", '"model"', 7, True, [], ["model"], {}),
    "config": (GONE, None, "", " ", "text", 7, True, [], {}),
}


def put(record, field, value):
    place = (record["overrideHistory"][-1] if field in ("actor", "revision", "at") else
             record["fieldAssignment"] if field in ("key", "config") else record)
    if value is GONE:
        del place[field]
    else:
        place[field] = value


@pytest.mark.parametrize("field", DAMAGED)
def test_every_reader_says_the_same_of_each_value_a_pass_rests_on(plant, field):  # noqa: F811
    """R7-5: the rule for one record, its queries, the counts of a day and of an inspection, the lists and the search, with
    the check on and off, and the change of the check over the damaged record."""
    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    identifier = run_id(run) + "-1"

    def answers():
        record = ledger(api, base)[identifier]
        with decision_records.connection(store.v2_dir(plant.project)) as db:
            row = db.execute("select * from (select body from mes.decisions where id=?)", (identifier,)).fetchone()[0]
            queried = bool(db.execute(f"select {decision_records.ILLEGIBLE} from (select ? as body)", (row,)).fetchone()[0])
        listed = {verdict: api.get(run + "/photos", params=dict(verdict=verdict, current=True)).json()["total"] for verdict in ("OK", "REVIEW")}
        found = {verdict: len(api.get(base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"])
                 for verdict in (PASS, REVIEW)}
        summary, totals, status = day(api, base), trends(api, base), api.get(run).json()
        return dict(rule=not decision_records.legible(json.loads(row)), query=queried, ledger=record["verdict"],
                    photo=photo(api, run)["decision"], listed=listed, found=found, day=(summary["passed"], summary["waiting"]),
                    trends=(totals["passed"], totals["pending"]), inspection=(status["counts"].get("OK", 0), status["reviewCount"]))

    stands = dict(rule=False, query=False, ledger=PASS, photo="OK", listed=dict(OK=1, REVIEW=0), found={PASS: 1, REVIEW: 0},
                  day=(1, 0), trends=(1, 0), inspection=(1, 0))
    held = dict(rule=True, query=True, ledger=REVIEW, photo="REVIEW", listed=dict(OK=0, REVIEW=1), found={PASS: 0, REVIEW: 1},
                day=(0, 1), trends=(0, 1), inspection=(0, 1))
    with decision_records.connection(store.v2_dir(plant.project)) as db:
        whole = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0]

    def store_body(body):
        with decision_records.connection(store.v2_dir(plant.project)) as db:
            db.execute("update mes.decisions set body=? where id=?", (body, identifier))

    differ = []
    for check in (100, 0):
        store_body(whole)
        percent(api, base, check)
        assert answers() == stands
        for value in DAMAGED[field]:
            record = json.loads(whole)
            put(record, field, value)
            store_body(json.dumps(record, ensure_ascii=False))
            seen = answers()
            if seen != held:
                differ.append((check, "missing" if value is GONE else value, {key: seen[key] for key in held if seen[key] != held[key]}))
    assert not differ, differ
    if field in ("fieldAssignment", "key", "config"):   # the evidence is counted again over the damaged sample
        for value in DAMAGED[field]:
            record = json.loads(whole)
            put(record, field, value)
            store_body(json.dumps(record, ensure_ascii=False))
            for check in (100, 0):
                percent(api, base, check)
                assert ledger(api, base)[identifier]["verdict"] == REVIEW, value
    store_body(whole)
    assert answers() == stands


@pytest.mark.parametrize("history", (GONE, None, []), ids=("missing", "null", "empty"))
def test_a_history_only_the_ledger_lost_is_written_again_from_the_inspection(plant, history):  # noqa: F811
    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    identifier = run_id(run) + "-1"
    before = ledger(api, base)[identifier]["overrideHistory"]
    with decision_records.connection(store.v2_dir(plant.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
        put(record, "overrideHistory", history)
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(record, ensure_ascii=False), identifier))
    assert ledger(api, base)[identifier]["verdict"] == REVIEW and photo(api, run)["decision"] == "REVIEW"
    _restart(plant.project, service=True)
    record = ledger(api, base)[identifier]
    assert (record["verdict"], record["overrideHistory"]) == (PASS, before) and photo(api, run)["decision"] == "OK"


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
def test_a_pass_whose_inspection_kept_no_history_either_waits_for_a_person(plant, check):  # noqa: F811
    """As the very first inspections (2026-12-01, before the history was kept) stored a decision."""
    api, base = plant.manager, plant.base
    run = inspected(plant, ("first", "OK"))
    identifier = run_id(run) + "-1"
    percent(api, base, check)
    with sqlite3.connect(store.v2_dir(plant.project) / "inspections" / run_id(run) / "run.sqlite") as db:
        db.execute("drop table decisions")
        db.execute("drop table if exists decision_actions")
    with decision_records.connection(store.v2_dir(plant.project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]')) where id=?", (identifier,))
    _restart(plant.project, service=True)
    for _ in range(2):
        assert ledger(api, base)[identifier]["verdict"] == REVIEW and photo(api, run)["decision"] == "REVIEW"
        assert day(api, base)["passed"] == 0
        _restart(plant.project, service=True)
    says(plant.first, run, "OK").raise_for_status()
    if check:
        says(plant.second, run, "OK").raise_for_status()
    assert ledger(api, base)[identifier]["verdict"] == PASS and photo(api, run)["decision"] == "OK"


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


UNSAID = {   # what is stored in the place of the assignment -> of the whole one
    "no stream": lambda found: {key: value for key, value in found.items() if key != "stream"},
    "a stream nobody knows": lambda found: dict(found, stream=["audit"]),
    "held, and not whether it is left out": lambda found: dict({key: value for key, value in found.items() if key != "excluded"}, stream="held"),
    "a list": lambda found: [found],
    "a text": lambda found: "damaged",
    "a number": lambda found: 7,
    "an empty object": lambda found: {},
}


def test_a_waiting_photo_whose_assignment_says_nothing_keeps_its_inspection(plant):  # noqa: F811
    """J3-5b. Whether the evidence needs a person's word on the photo cannot be read: it counts as needed, until somebody
    has decided the photo. The inspections beside it answer as before."""
    api, base = plant.manager, plant.base
    percent(api, base, 0)
    waits, unasked = (inspected(plant) for _ in range(2))
    runs = {how: inspected(plant) for how in UNSAID}

    def write(run, change):
        with decision_records.connection(plant.directory) as db:
            record = json.loads(db.execute("select body from mes.decisions where id=?", (run_id(run) + "-1",)).fetchone()[0])
            record.update(verdict=REVIEW, humanVerdict=None, fieldAssignment=change(record["fieldAssignment"]))
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(record), run_id(run) + "-1"))

    def kept():
        every = {run_id(run) for run in (waits, unasked, *runs.values())}
        archives = field_evidence.pending_archives(plant.project, every)
        with decision_records.connection(plant.directory) as db:
            assert {run for run in every if field_evidence.pending_run_review(db, run, store.metadata(plant.project)[0])} == archives
        return archives

    write(waits, lambda found: dict(found, stream="held", excluded=False))
    write(unasked, lambda found: dict(found, stream="held", excluded=True))
    before = kept()
    assert run_id(waits) in before and run_id(unasked) not in before
    for how, run in runs.items():
        write(run, UNSAID[how])
    assert kept() == {run_id(waits), *map(run_id, runs.values())}

    for run in (waits, unasked, *runs.values()):
        api.post(run + "/archive").raise_for_status()
    listed = {item["id"]: bool(item.get("pendingFieldReview"))
              for item in api.get(base + "/inspections", params=dict(archive="archived")).raise_for_status().json()["items"]}
    assert listed == {run_id(run): run != unasked for run in (waits, unasked, *runs.values())}
    assert api.get("/api/v2/home").status_code == 200
    for how, run in runs.items():
        refused = api.delete(run)
        assert (refused.status_code, refused.json()["code"]) == (409, "inspection_evidence_pending"), how
        says(plant.first, run, "NG").raise_for_status()
        assert run_id(run) not in kept(), how
        api.delete(run).raise_for_status()


UNREAD = {   # J3-12: what is stored in the place of a whole assignment
    "no key": lambda found: {key: value for key, value in found.items() if key != "key"},
    "a text": lambda found: "damaged",
    "an empty object": lambda found: {},
    "neither key nor settings": lambda found: {key: value for key, value in found.items() if key not in ("key", "config")},
}


def counted(plant):
    """How many photos of the list wait for a second person, and how many of the evidence do."""
    counts = plant.manager.get(plant.base + "/review", params=dict(summary=True)).raise_for_status().json()["counts"]
    with decision_records.connection(plant.directory) as db:
        keys = [key for key, in db.execute("select key from mes.field_summary")]
        return counts.get("second", 0), sum(field_evidence.read(db, key).get("secondChecksPending", 0) for key in keys)


def unread(plant, run, how, *, both):
    """The assignment is damaged in the ledger, or (``both``) in what the inspection says of the photo as well."""
    with decision_records.connection(plant.directory) as db:
        record = stored(plant, run)
        record["fieldAssignment"] = UNREAD[how](record["fieldAssignment"])
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(record), run_id(run) + "-1"))
    if both:
        with sqlite3.connect(plant.directory / "inspections" / run_id(run) / "run.sqlite") as db:
            result = json.loads(db.execute("select result from photos where id=1").fetchone()[0])
            db.execute("update photos set result=? where id=1", (json.dumps(dict(result, fieldAssignment=record["fieldAssignment"])),))
    decision_records._uninterpreted.clear()


def waits(plant, run):
    """Is the inspection kept for what people still have to do on its photo?"""
    with decision_records.connection(plant.directory) as db:
        return field_evidence.pending_run_review(db, run_id(run), store.metadata(plant.project)[0])


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("both", [False, True], ids=["the ledger", "the inspection too"])
@pytest.mark.parametrize("how", UNREAD)
def test_a_pass_whose_assignment_cannot_be_read_ends_with_a_new_decision(plant, how, both, check):  # noqa: F811
    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    percent(api, base, check)
    whole, state = stored(plant, run)["fieldAssignment"], store.metadata(plant.project)[0]
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == PASS and counted(plant) == (0, 0)
    unread(plant, run, how, both=both)

    for _ in range(2):   # no start of the service makes it a pass, and it is no wait for a second person
        assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == REVIEW and photo(api, run)["decision"] == "REVIEW"
        record = stored(plant, run)
        assert decision_records.sample_unreadable(record) and not decision_records.awaits_second(record, state)
        assert decision_records.needs_second_check(record, state) and waits(plant, run)
        assert entry(plant.second, base, run)["reasonText"] == decision_reasons.SAMPLE_UNREADABLE
        assert counted(plant) == (0, 0) and day(api, base)["unreadable"] == [run_id(run) + "-1"]
        _restart(plant.project, service=True)

    says(plant.first, run, "OK").raise_for_status()
    record = stored(plant, run)
    assert record["fieldAssignment"] == (None if both else dict(whole, automaticPass=record["fieldAssignment"]["automaticPass"]))
    assert not decision_records.sample_unreadable(record) and day(api, base)["unreadable"] == []
    if check:
        assert (photo(api, run)["decision"], photo(api, run)["secondCheck"]) == ("REVIEW", "pending")
        assert decision_records.awaits_second(record, state) and counted(plant)[0] == 1
        says(plant.second, run, "OK").raise_for_status()
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == PASS and photo(api, run)["decision"] == "OK"
    assert counted(plant) == (0, 0) and not waits(plant, run)
    api.post(run + "/archive").raise_for_status()
    api.delete(run).raise_for_status()


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("how", UNREAD)
def test_a_reject_whose_assignment_cannot_be_read_waits_for_nobody_else(plant, how, check):  # noqa: F811
    """A reject rests on what people said. Its second check runs as for every other one, and ends."""
    api, base = plant.manager, plant.base
    percent(api, base, check)
    run = inspected(plant, ("first", "NG"))
    state, before = store.metadata(plant.project)[0], counted(plant)[0]
    assert counted(plant) == (bool(check), bool(check))
    unread(plant, run, how, both=False)
    for _ in range(2):
        record = stored(plant, run)
        assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == "불합격" and photo(api, run)["decision"] == "NG"
        assert decision_records.needs_second_check(record, state) is decision_records.awaits_second(record, state) is bool(check)
        assert counted(plant)[0] == before and waits(plant, run) is bool(check) and day(api, base)["unreadable"] == []
        _restart(plant.project, service=True)
    if check:
        item = f"second/inspection/{run_id(run)}-1/{photo(api, run)['decisionRevision']}"   # as the list of second checks sends it
        for action in (dict(action="claim"), dict(action="decide", verdict="NG", visibleMs=700)):
            plant.second.post(base + "/review/actions", json=dict(item=item, **action)).raise_for_status()
        assert not decision_records.needs_second_check(stored(plant, run), store.metadata(plant.project)[0])
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == "불합격" and counted(plant) == (0, 0) and not waits(plant, run)
    api.post(run + "/archive").raise_for_status()
    api.delete(run).raise_for_status()


STARTS = ("its record is gone", "its history is empty", "an older ledger is put back")


def rewritten(floor, part, start, older):
    """A start that writes the record of the photo again from its inspection, and one round of the loop."""
    if start == "an older ledger is put back":
        ledger_goes(floor, older, False)
    else:
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            db.execute("delete from mes.decisions where id=?" if "gone" in start else
                       "update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]')) where id=?", (part.id + "-1",))
        _restart(floor.project, service=True)
    a_round_of_the_loop(floor.project)


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("start", STARTS)
@pytest.mark.parametrize("how", ["a text", "neither key nor settings"])
def test_only_a_person_ends_the_wait_for_an_assignment_that_cannot_be_read(floor, monkeypatch, how, start, check):  # noqa: F811
    """J3-14: the assignment is damaged in the inspection as well. No start makes a pass of it, on nobody's older word, and
    none takes back what a person decided after that."""
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(
        fieldConfig=config("model"), reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=True))
    receiver, part = Receiver(monkeypatch, floor.project), floor.copied("sorted")
    place = SimpleNamespace(directory=store.v2_dir(floor.project), project=floor.project)
    older = _copy(place.directory / decision_records.FILE)
    percent(floor.api, floor.base, check)

    def passes():
        floor.say(part, "OK")
        if check:
            floor.check(part, REVIEW)
            floor.second(part, "OK")
        floor.check(part, PASS)
        until(lambda: (decision_records.deliver(place.directory), receiver.verdicts(part.run))[1][-1:] == [PASS], 30)

    passes()
    unread(place, part.run, how, both=True)
    a_round_of_the_loop(floor.project)
    floor.check(part, REVIEW)
    before = len(receiver.verdicts(part.run))
    for _ in range(2):
        rewritten(floor, part, start, older)
        decision_records.deliver(place.directory)
        floor.check(part, REVIEW)
        assert decision_records.sample_unreadable(stored(place, part.run))
        assert PASS not in receiver.verdicts(part.run)[before:]
    passes()
    for _ in range(2):
        record, state = stored(place, part.run), store.metadata(floor.project)[0]
        assert record["fieldAssignment"] is None and record["overrideHistory"][-1]["act"]["sampleUnreadable"] is True
        assert not decision_records.needs_second_check(record, state)
        for person in (floor.api, floor.other):   # nobody is asked twice
            assert part.id not in [row.get("run") for row in person.get(floor.base + "/review").raise_for_status().json()["items"]]
        rewritten(floor, part, start, older)
        floor.check(part, PASS)


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("start", STARTS)
def test_a_reject_never_waits_for_an_assignment_that_cannot_be_read(floor, monkeypatch, start, check):  # noqa: F811
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(
        fieldConfig=config("model"), reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=True))
    part = floor.copied("sorted")
    place = SimpleNamespace(directory=store.v2_dir(floor.project), project=floor.project)
    older = _copy(place.directory / decision_records.FILE)
    percent(floor.api, floor.base, check)
    floor.say(part, "NG")
    unread(place, part.run, "a text", both=True)
    for word in (None, None, "NG"):   # two starts, and two more after a new reject
        rewritten(floor, part, start, older)
        floor.check(part, REJECT)
        record, state = stored(place, part.run), store.metadata(floor.project)[0]
        assert decision_records.needs_second_check(record, state) is decision_records.awaits_second(record, state) is bool(check)
        if word:
            floor.say(part, word)
            rewritten(floor, part, start, older)
            floor.check(part, REJECT)


def line_record(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        body, basis = db.execute(f"select body,{line_inference.BASIS_SQL} from mes.decisions where id='line-pass'").fetchone()
    record = json.loads(body)
    assert basis == line_inference.confirmation_basis(record)   # what the queue asks and what the routes ask
    return record


WITHDRAWN = dict(reason="source_decision_changed", at="2026-12-10T00:00:00+00:00", revision=0,
                 carriedDecision=dict(sourceRun="a" * 32, decision="OK", reviewer="admin", reviewedAt="2026-12-09T00:00:00+00:00"))


@pytest.fixture
def room(monkeypatch):
    """The photo of a passed part is kept only while a fifth of the disk is free: the same disk on every machine. Named
    before ``line``, whose photo is handed over while it is prepared."""
    line_originals._blocked.clear()
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (1000 * 1024**3, 600 * 1024**3, 5 * 1024**3))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("other_basis", (dict(fieldImageAvailable=True), dict(sourceDecisionChanged=WITHDRAWN), {}),
                         ids=("a kept photo", "a withdrawn pass", "none"))
def test_a_damaged_assignment_of_a_line_record_goes_with_a_persons_decision_only(room, reviewers, line, other_basis):  # noqa: F811
    """J3-14: the ledger holds the only record of a line answer, so nothing can write the assignment again. No start drops
    it; the act that does says so. It stays where the record could not be decided any more without it (J4-A)."""
    api, _, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        body = dict(line_record(project), **other_basis)
        del body["fieldAssignment"]["key"]
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(body),))
    for _ in range(2):
        _restart(project, upgrade=True, service=True)
        assert ledger(api, base)["line-pass"]["verdict"] == REJECT and decision_records.sample_unreadable(line_record(project))
    revision = len(line_record(project)["overrideHistory"])
    claimed = "fieldImageAvailable" in other_basis
    if claimed:   # the photo the record speaks of is gone
        lose(project, line_record(project)["photoHash"])
        assert line_record(project)["fieldImageAvailable"] is True and not photo_file(project).exists()
    api.put(url, json=dict(revision=revision, verdict="OK", partChecked=True, note="the part itself")).raise_for_status()
    if claimed:
        act = line_record(project)["overrideHistory"][revision]
        assert (act["photoUnreadable"], act["partChecked"], act["note"]) == (True, True, "the part itself")
    for _ in range(2):
        record = line_record(project)
        assert record["humanVerdict"] == "OK" and (record["fieldAssignment"] is None) == bool(other_basis)
        assert record["overrideHistory"][revision]["act"]["sampleUnreadable"] is True
        assert line_inference.confirmation_basis(record) is not None
        _restart(project, upgrade=True, service=True)


def photo_file(project):
    return file_of(project, line_record(project)["photoHash"])


@pytest.mark.usefixtures("opened_release")
def test_a_damaged_assignment_of_a_line_record_with_its_photo_is_decided_on_the_photo(room, reviewers, line):  # noqa: F811
    """The kept photo is the one that was judged: a person decides on it. A statement on the part, which nothing would
    store, is refused and changes nothing."""
    api, _, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        body = dict(line_record(project), fieldImageAvailable=True)
        del body["fieldAssignment"]["key"]
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(body),))
    _restart(project, upgrade=True, service=True)
    before = line_record(project)
    assert hashlib.sha256(photo_file(project).read_bytes()).hexdigest() == before["photoHash"]
    revision = len(before["overrideHistory"])
    refused = api.put(url, json=dict(revision=revision, verdict="OK", partChecked=True, note="the part itself"))
    assert (refused.status_code, refused.json()["code"]) == (422, "part_check_not_available")
    after = line_record(project)
    assert ledger(api, base)["line-pass"]["verdict"] == REJECT and len(after["overrideHistory"]) == revision
    assert decision_records.sample_unreadable(after) and after == before
    look_line(api, base, "line-pass")
    api.put(url, json=dict(revision=revision, verdict="OK")).raise_for_status()
    for _ in range(2):
        record = line_record(project)
        act = record["overrideHistory"][revision]
        assert record["humanVerdict"] == "OK" and record["fieldAssignment"] is None
        assert act["act"]["sampleUnreadable"] is True and not {"photoUnreadable", "partChecked", "note"} & set(act)
        _restart(project, upgrade=True, service=True)


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
@pytest.mark.parametrize("earlier", [False, True], ids=["nobody decided before", "passed before"])
@pytest.mark.parametrize("word", ["OK", "NG"])
def test_an_undo_of_the_decision_that_ended_the_wait_brings_it_back(floor, monkeypatch, word, earlier, check):  # noqa: F811
    """J3-14: the mark counts only while the decision that carries it stands."""
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(
        fieldConfig=config("model"), reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=True))
    part = floor.copied("sorted")
    place = SimpleNamespace(directory=store.v2_dir(floor.project), project=floor.project)
    percent(floor.api, floor.base, check)
    if earlier:
        floor.say(part, "OK")
        if check:
            floor.second(part, "OK")
        floor.check(part, PASS)
    unread(place, part.run, "a text", both=True)
    a_round_of_the_loop(floor.project)
    floor.check(part, REVIEW)
    floor.say(part, word)
    floor.check(part, REJECT if word == "NG" else REVIEW if check else PASS)
    record = stored(place, part.run)
    # R469: what is left of it stays with a reject, which may be a miss of the model, and holds up nothing (``rejected_unread``).
    assert record["fieldAssignment"] == (None if word == "OK" else "damaged")
    assert record["overrideHistory"][-1]["act"]["sampleUnreadable"] is True and not decision_records.sample_unreadable(record)
    floor.say(part, None)
    for _ in range(3):
        floor.check(part, REVIEW)   # the list, the ledger and the folder
        assert decision_records.sample_unreadable(stored(place, part.run))
        for person in (floor.api, floor.other):
            assert entry(person, floor.base, part.run)
        rewritten(floor, part, "its record is gone", None)


@pytest.mark.parametrize("check", [100, 0], ids=["check on", "check off"])
def test_an_older_ledger_with_the_whole_assignment_of_the_decision_stands(floor, monkeypatch, check):  # noqa: F811
    """J3-14: the ledger that is put back is from after the decision and from before the damage. Everything about the pass
    can be read in it, and the record is a pass again. Its file stays in 재검 until a person confirms the photo again: the
    program cannot tell a file that it moved there for the damage alone from one that a later decision took out of 합격,
    because the ledger that would say so is the one that was replaced. A start that has to write the record from the damaged
    inspection asks for a person again."""
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(
        fieldConfig=config("model"), reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=True))
    part = floor.copied("sorted")
    place = SimpleNamespace(directory=store.v2_dir(floor.project), project=floor.project)
    percent(floor.api, floor.base, check)
    floor.say(part, "OK")
    if check:
        floor.second(part, "OK")
    floor.check(part, PASS)
    whole, older = stored(place, part.run)["fieldAssignment"], _copy(place.directory / decision_records.FILE)
    assert field_evidence.complete(whole)
    unread(place, part.run, "a text", both=True)
    a_round_of_the_loop(floor.project)
    floor.check(part, REVIEW)
    rewritten(floor, part, "an older ledger is put back", older)
    for _ in range(2):
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.said(part) == PASS
        assert floor.files(part.run) == [(part.pid, REVIEW)]
        shown_elsewhere(floor, REVIEW)
        assert stored(place, part.run)["fieldAssignment"] == whole and not entry(floor.api, floor.base, part.run)
        _restart(floor.project, service=True)
        a_round_of_the_loop(floor.project)
    rewritten(floor, part, "its record is gone", None)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.said(part) == REVIEW and floor.files(part.run) == [(part.pid, REVIEW)]
    assert decision_records.sample_unreadable(stored(place, part.run))
    shown_elsewhere(floor, REVIEW)   # the pass is only held: with the finding closed the file would go back when that ends
    rewritten(floor, part, "an older ledger is put back", older)
    shown_elsewhere(floor, REVIEW)
    confirms_again(floor, part, checked=bool(check))


def without_its_key(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        damaged_assignment(db)


def waits_unmatched(api, base):
    row = ledger(api, base)["line-pass"]
    return row["verdict"] == REVIEW and CODE in row["reasons"]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("earlier, word", [(False, "OK"), (False, "NG"), (True, "NG")],
                         ids=["passed", "rejected", "rejected over another person's pass"])
def test_an_undo_on_a_line_record_whose_assignment_was_damaged_leaves_no_pass(reviewers, line, earlier, word):  # noqa: F811
    """J4-A. The photo was not kept, so the record is decided on the part, and nothing but its assignment says that it can
    be. What a person says there can be taken back, and somebody is asked again. A pass on it stays a re-check (R88)."""
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    if earlier:
        other.put(url, json=dict(revision=0, verdict="OK")).raise_for_status()
    without_its_key(project)
    assert waits_unmatched(api, base)
    said = dict(partChecked=True, note="checked") if word == "OK" else {}   # the pass is held, so a good rests on the part (R15)
    api.put(url, json=dict(revision=int(earlier), verdict=word, **said)).raise_for_status()
    assert line_record(project)["overrideHistory"][-1]["act"]["sampleUnreadable"] is True
    assert waits_unmatched(api, base) if word == "OK" else ledger(api, base)["line-pass"]["verdict"] == REJECT
    api.put(url, json=dict(revision=int(earlier) + 1, verdict=None)).raise_for_status()
    for _ in range(3):
        assert ledger(api, base)["line-pass"]["verdict"] == REVIEW
        assert line_inference.confirmation_basis(line_record(project)) == "part"
        for person in (api, other):
            items = person.get(base + "/review", params=dict(limit=500)).raise_for_status().json()["items"]
            assert [item for item in items if "line-pass" in item["id"]], items
        _restart(project, upgrade=True, service=True)


@pytest.mark.usefixtures("opened_release")
def test_a_pass_on_a_line_record_whose_assignment_was_damaged_can_be_contradicted_and_settled(reviewers, line):  # noqa: F811
    """J4-A: another person rejects it, and a manager settles the disagreement, in either way."""
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    without_its_key(project)
    # The line was told that it is a pass and nobody is told so now: a good rests on the part itself (R15).
    bare = api.put(url, json=dict(revision=0, verdict="OK"))
    assert (bare.status_code, bare.json()["code"]) == (422, "part_check_required")
    api.put(url, json=dict(revision=0, verdict="OK", partChecked=True, note="checked")).raise_for_status()
    assert waits_unmatched(api, base)
    other.put(url, json=dict(revision=1, verdict="NG")).raise_for_status()
    assert ledger(api, base)["line-pass"]["verdict"] == REJECT
    settlement = url.rsplit("/", 1)[0] + "/settlement"
    settled_line(api, url, 2).raise_for_status()
    for _ in range(2):
        # The reject still counts beside the settlement, so that is the reason given; with it gone the record would wait as before.
        assert ledger(api, base)["line-pass"]["verdict"] == REVIEW
        assert line_inference.confirmation_basis(line_record(project)) == "part"
        _restart(project, upgrade=True, service=True)
    api.put(settlement, json=dict(revision=3, verdict="NG", reason="the part has a scratch")).raise_for_status()
    assert ledger(api, base)["line-pass"]["verdict"] == REJECT


def damaged_assignment(db):
    db.execute("update mes.decisions set body=json_remove(body,'$.fieldAssignment.key') where id='line-pass'")
    return CODE


def an_unlinked_reject(db):
    """A person's reject of which nobody can say the photo holds every pass of the project; nothing of the line is damaged."""
    db.execute("insert into mes.unlinked_words values(?,?,1,'other.png','picture','2026-12-23T00:00:00+00:00')", ("f" * 32 + "-1", "f" * 32))
    return record_recovery.UNLINKED


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("held_by", (damaged_assignment, an_unlinked_reject))
def test_a_line_request_sent_again_is_answered_what_the_ledger_shows(reviewers, line, held_by):  # noqa: F811
    """What ``pass_stops`` alone knows. The route asks it as the last thing (``line_inference._pass_refused``, R85)."""
    api, _, base, project = reviewers
    _, send = line
    percent(api, base, 0)
    with decision_records.connection(store.v2_dir(project)) as db:
        code = held_by(db)
    row = ledger(api, base)["line-pass"]
    assert row["verdict"] == REVIEW and code in row["reasons"], row
    said = send().raise_for_status().json()
    check(said["verdict"] == REVIEW and code in said["reasons"], (said["verdict"], said["reasons"]))


# What every version up to 3b8020416 wrote into an assignment (``field_evidence.assign`` there; ``sampled`` on some).
@pytest.mark.parametrize("found", (dict(stream="audit"), dict(stream="audit", key=7, config={}, photoScore=.7)))
def test_a_blind_sample_stays_blind_when_the_rest_of_its_assignment_is_damaged(plant, found):  # noqa: F811
    """J3-12: a damaged assignment is no evidence, and that shows nobody the answer of the model on a photo that was
    drawn to be judged without it: neither in the search nor in a report."""
    run = inspected(plant)
    with decision_records.connection(plant.directory) as db:
        record = dict(stored(plant, run), fieldAssignment=found, modelVerdict="NG", score=.7, regions=[dict(cls="scratch")])
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(record), run_id(run) + "-1"))
    row = ledger(plant.manager, plant.base)[run_id(run) + "-1"]
    assert row["verdict"] == REVIEW and row["fieldAssignment"] is None and row["regions"] == []
    assert not [name for name in ("modelVerdict", "modelWouldPass", "prediction", "score", "defectScore") if row.get(name) is not None]
    assert report_tables.blind_sample(dict(verdict="REVIEW", fieldAssignment=found))


def test_a_second_word_on_a_photo_that_is_in_no_sample_reads_no_other_record(plant, monkeypatch):  # noqa: F811
    """J3-12: the evidence is counted again only for a photo of which something was counted."""
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"))
    state, asked = store.metadata(plant.project)[0], []
    monkeypatch.setattr(field_reviews, "_rebuild", lambda *_, **__: asked.append(1) or True)
    with decision_records.connection(plant.directory) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment',null) where id=?", (run_id(run) + "-1",))
        word = dict(run=run_id(run), photoId=1, at="2026-12-24T00:00:00+00:00")
        assert db.execute("select 1 from mes.field_checks where check_id=?", (run_id(run) + "-1",)).fetchone()
        assert field_reviews.sync(db, state, previous=field_reviews._cached(db), opinion=word, verify=True) and asked == [1]
        db.execute("delete from mes.field_checks")
        assert not field_reviews.sync(db, state, previous=field_reviews._cached(db), opinion=word, verify=True) and asked == [1]


WRITTEN = frozenset(("key config bundle group scope visual linkedBundles assignedAt receivedAt auditDeadline approximate photoScore seed "
                     "draw stream excluded wouldPass suspended reason reentryEvidence passAuthority automaticPass percent newBundle "
                     "rejected").split())


@pytest.mark.parametrize("form", ["as it was assigned", "withdrawn", "none"])
@pytest.mark.parametrize("word", ["OK", "NG", None], ids=["passed", "rejected", "nobody decided"])
def test_an_update_changes_no_record_an_earlier_version_wrote(plant, form, word):  # noqa: F811
    api, base = plant.manager, plant.base
    percent(api, base, 0)
    run = inspected(plant, *([("first", word)] if word else []))
    record = stored(plant, run)
    found = record["fieldAssignment"]
    assert WRITTEN <= found.keys() <= WRITTEN | {"sampled"}
    if form == "withdrawn":
        record["fieldAssignment"] = dict(found, excluded=True, withdrawn=True, photoScore=None)
    elif form == "none":
        record["fieldAssignment"] = None
    with decision_records.connection(plant.directory) as db:
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(record), run_id(run) + "-1"))
    says_now = {"OK": PASS, "NG": "불합격", None: REVIEW}[word]
    for _ in range(2):
        assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == says_now
        summary = day(api, base)
        assert (summary["passed"], summary["failed"], summary["waiting"], summary["unreadable"]) == (
            word == "OK", word == "NG", word is None, [])
        assert not decision_records.sample_unreadable(stored(plant, run)) and decision_records.legible(stored(plant, run))
        _restart(plant.project, service=True)


@pytest.mark.parametrize("how", UNSAID)
def test_a_photo_after_one_whose_assignment_says_nothing_is_a_unit_of_its_own(tmp_path, how):
    cfg = config("model")
    with decision_records.connection(tmp_path) as db:
        old = sampled(db, cfg, "old", digest="same", group="part", visual="0f")
        found = json.loads(db.execute("select body from mes.decisions where id='old'").fetchone()[0])
        for odd in (UNSAID[how](found["fieldAssignment"]), dict(found["fieldAssignment"], seed=7)):
            db.execute("update mes.decisions set body=? where id='old'", (json.dumps(dict(found, fieldAssignment=odd)),))
            linked = field_evidence.assign(db, cfg, "same", "part", "run", "0f", False, False)
            assert linked["newBundle"] and linked["bundle"] != old["fieldAssignment"]["bundle"]
        sampled(db, cfg, "next")
        damaged = UNSAID[how](found["fieldAssignment"])
        confirm(db, dict(found, fieldAssignment=damaged), "NG")
        # Writing the record drops nothing (J3-14): what a person decides does (``test_only_a_person_ends_the_wait...``).
        assert json.loads(db.execute("select body from mes.decisions where id='old'").fetchone()[0])["fieldAssignment"] == damaged
        for key, in db.execute("select key from mes.field_summary").fetchall():
            counted = field_evidence.read(db, key)
            assert not any(counted[name] for name in ("caught", "missed", "confirmedGood", "unsampledDefects", "auditCaught", "auditMissed"))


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


def test_a_record_that_the_day_cannot_count_is_named(plant):  # noqa: F811
    run = inspected(plant, ("first", "OK"))
    identifier = run_id(run) + "-1"
    with decision_records.connection(plant.directory) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.time','') where id=?", (identifier,))
    bounds = plant.manager.get(plant.base + "/operation-day").json()
    summed = plant.manager.get(plant.base + "/decision-summary", params={key: bounds[key] for key in ("start", "end")})
    counts = summed.raise_for_status().json()
    assert (counts["inspected"], counts["uncounted"], counts["uncountedRecords"]) == (0, 1, [identifier]), counts


@pytest.mark.parametrize("checked", [100, 0], ids=["check on", "check off"])
def test_the_operation_status_counts_the_passes_that_cannot_be_matched(plant, checked):  # noqa: F811
    """S100. Such a pass was named in the log of the server only. The manager gets how many there are, and each one's photo."""
    percent(plant.manager, plant.base, checked)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))

    def told():
        return plant.manager.get(plant.base + "/operations-status").raise_for_status().json()["unmatchedPasses"]

    assert told() is None
    spoil(plant, run, "the last entry is a number")
    found = told()
    item, = found["items"]
    assert (found["count"], item["decisionId"], item["run"], item["photoId"]) == (1, run_id(run) + "-1", run_id(run), 1)
    assert item["name"] == photo(plant.manager, run)["name"]
    says(plant.second, run, "NG").raise_for_status()   # somebody decided it again
    assert told() is None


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
