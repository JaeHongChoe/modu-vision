"""A person's pass whose decision record holds an entry nobody can read (R7-2): every reader answers what the record
answers, a re-check with its reason, with the two-person check on and off, and somebody is asked to decide it again."""
import csv
import io
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records, field_evidence, live_copies, record_recovery, store
from backend.tests.test_carried_decisions import ledger, photo, run_id, trends
from backend.tests.test_copy_folders_follow_2026_12_23 import KINDS, a_round_of_the_loop, floor  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_field_evidence import config, confirm, inspect as sampled
from backend.tests.test_settled_agreement_2026_12_23 import PASS, REVIEW, inspected, plant, says  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401

CODE = record_recovery.UNMATCHED
REASON = decision_records.reason_details([CODE])[0]["message"]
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
        confirm(db, dict(found, fieldAssignment=UNSAID[how](found["fieldAssignment"])), "NG")
        assert json.loads(db.execute("select body from mes.decisions where id='old'").fetchone()[0])["fieldAssignment"] is None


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
