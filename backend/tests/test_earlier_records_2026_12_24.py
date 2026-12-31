"""The records that earlier versions of this product really wrote, read by this one.

``data/earlier_records/`` holds, for each version whose stored form differs, what that version left when its own server was
driven through its own routes: the row of the ledger, the photo's part of the inspection file, and the verdict that version
showed. Nothing there was written by hand (``docs/rebuild/earlier-records-2026-12-24.md`` says how it was made and what was
replaced). After an update the one reader has to take every entry and every sample assignment of them, and the verdict has to
be the one that was shown. Where it is not, the difference stands here by name, with its rule and its number (``LISTED``)."""
import json
import sqlite3
from collections import Counter
from contextlib import closing
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

import pytest

from backend import release_gate
from backend.api.v2 import (
    carried, decision_records, field_evidence, history_entries, inspection, inspection_evidence, opinions, pass_stops, photo_history,
    review_claims, verdicts,
)

DATA = Path(__file__).parent / "data" / "earlier_records"
FILES = sorted(path.stem for path in DATA.glob("20*.json"))
PASS, REVIEW, REJECT = "합격", "재검", "불합격"
SHOWN = dict(OK=PASS, NG=REJECT, REVIEW=REVIEW)


# ------------------------------------------------------------------ the corpus

def whole(value, shared):
    """A part that many records have in common stands once (``shared``) and is named by its number."""
    if isinstance(value, dict):
        if value.keys() == {"@"}:
            return whole(shared[value["@"]], shared)
        return {key: whole(part, shared) for key, part in value.items()}
    return [whole(part, shared) for part in value] if isinstance(value, list) else value


@lru_cache(maxsize=None)
def corpus(name):
    kept = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    records = [whole(record, kept["shared"]) for record in kept["records"]]
    for record in records:   # what many rows of the ledger have in common stands apart from the rest of the row
        record["ledger"] = {**record.pop("common", {}), **record["ledger"]}
    return records


def is_line(record):
    return record["ledger"].get("source") == "api"


# ------------------------------------------------------------------ what this version makes of a record

def inspected(record):
    """The photo's part of its inspection file, as a file of its own."""
    db = sqlite3.connect(":memory:")
    for table, rows in record["inspection"].items():
        if table == "run" or not rows:
            continue
        names = list(rows[0])
        db.execute(f"create table {table}({','.join(names)})")
        db.executemany(f"insert into {table} values({','.join('?' * len(names))})", [
            [json.dumps(row[name]) if isinstance(row[name], dict | list) else row[name] for name in names] for row in rows])
    return db


def state_of(record):
    return dict(secondCheckPercent=record["check"], reviewResults=record.get("agreements") or {})


REASONLESS = "2026-12-22-photo-acts"


def reasonless_return(entry):
    """The one form the reader does not take, and is not to take: for three hours of 2026-12-22 a branch wrote the ledger's
    entry of a returned repeat without its reason. No published version and no integration head did."""
    return entry.get("event") == "undo" and entry.get("decision") is None and entry.get("act") == {"kind": "return"}


def photo_now(record):
    """An inspected photo as its history says it now (``verdicts.photo``), and as a list shows it: the verdict and why."""
    if record["ledger"].get("reasons") == ["record_damaged"]:
        return record["ledger"]["verdict"], "record_damaged"   # its row could not be read any more: nothing is derived from it
    row, spec, state = deepcopy(record["ledger"]), record["inspection"]["run"], state_of(record)
    with closing(inspected(record)) as db:
        item = photo_history.row_of(db, 1)
        details = inspection_evidence.read(db, 1) or {}
        out = photo_history.History(db, 1, item, details, spec).derive()
    repeats_pass = bool(out["sourceRun"]) and carried.carries_pass(out["decision"], out["sorting"])
    waits = out["needsReview"] or repeats_pass
    decision = None if waits else out["decision"]
    word = "REVIEW" if waits else decision or inspection.checked_result(item, details).get("verdict")
    row.update(verdict=SHOWN.get(word, REVIEW), humanVerdict=decision, decisionSourceRun=None if waits else out["sourceRun"])
    if waits:
        row.update(carriedDecision=None, reasons=["changed_evidence"])   # as the record of a waiting photo is written
    row = decision_records.show_verdict(row, state)
    if waits:
        why = out["returnedFor"] or ("disagreement" if out["disagreedRevision"] else "repeated_pass" if repeats_pass else "held")
    elif row.get("secondCheck") in review_claims.UNCONFIRMED:
        said = [answer.get("action") for key, answer in state["reviewResults"].items()
                if key.endswith(f"/{len(row['overrideHistory'])}")]
        why = f"{row['secondCheck']}, answered {said[0]}" if said else row["secondCheck"]
    elif row["verdict"] == REVIEW and any(map(reasonless_return, row["overrideHistory"])):
        why = "a return without its reason"
    else:
        why = "decision" if decision else "nothing said" if row["overrideHistory"] else "model"
        if row["verdict"] == PASS and not decision and pass_stops.basis(spec, item) is None:
            timed = (item.get("fieldAssignment") or {}).get("receivedAt") is not None
            return REVIEW, pass_stops.BASIS_UNKNOWN + (", its assignment knows the time" if timed else "")
    return row["verdict"], why


def line_now(record, ledger):
    """A line record as the start of this version derives it (``carried.derive_line``), and why."""
    row = deepcopy(record["ledger"])
    carried.derive_line(ledger, row)
    row = decision_records.show_verdict(row, state_of(record))
    if verdicts.rejected_first(row):
        return row["verdict"], "first answer a reject"
    said = [reason for reason in row.get("reasons") or [] if reason in SENTENCES]
    return row["verdict"], said[0] if said else "nothing said"


def kind_of(before, now):
    """A: a pass that stood is none now. B: a pass that did not stand is one now. C: a reject is lost. D: a re-check became
    a reject."""
    if before == now:
        return None
    return "B" if now == PASS else {PASS: "A", REJECT: "C"}.get(before, "D")


def odd_in_sql(db, record):
    return bool(db.execute(f"select {field_evidence.ODD_ASSIGNMENT} from (select ? as body)", (json.dumps(record["ledger"]),)).fetchone()[0])


def compared(name):
    """Every record with the verdict its version showed, the one of now, and why it is that."""
    return _compared(name, release_gate.line(), release_gate.automatic_pass())


@lru_cache(maxsize=None)
def _compared(name, *release):
    out = []
    with decision_records.preview_connection(Path("nowhere")) as ledger:
        for record in corpus(name):
            now, why = line_now(record, ledger) if is_line(record) else photo_now(record)
            if now == PASS and record["shown"].get("stop"):
                # That version held this pass itself, for something of its project (another photo, the field rule). A stop is
                # asked of the project and not of the record (``pass_stops.Stops``): this file has no project to ask.
                now, why = REVIEW, record["shown"]["stop"]
            out.append((record, record["shown"]["list"], now, why))
    return out


def differences(name):
    found = Counter()
    for record, before, now, why in compared(name):
        if kind := kind_of(before, now):
            found[f"{kind} {'line' if is_line(record) else 'photo'}: {why}"] += record["count"]
    return dict(sorted(found.items()))


# ------------------------------------------------------------------ the differences, by name

STOPS = "backend/api/v2/pass_stops.py"
OWN = "docs/rebuild/earlier-records-2026-12-24.md"
RULES, REPORT, MANUAL = "backend/api/v2/verdicts.py", "docs/rebuild/verdictout-report-2026-12-23.md", "docs/manual/administrator.md"
# Why a verdict is another one now: the document that names it, and its sentence there.
SENTENCES = {
    "pending": (MANUAL, "이전 버전에서 저장한 1~99%는 켜짐으로 읽습니다."),
    "pending, answered disagree": (RULES, "A disagreement with a pass is such a word against passing as well"),
    "pass_basis_unknown": (STOPS, "does not say (an earlier version), which is never filled in from the present."),
    "disagreement": (RULES, "A pass by anyone else,\n   with or without override, is a disagreement with that reject"),
    "conflicting_decisions": (RULES, "A disagreement with a pass is such a word against passing as well"),
    "legacy_history": (RULES, "What that version\n  stored after it (``state``) stands, never as a pass."),
    "decision_undone": (RULES, "An undo never brings a pass back."),
    "a return without its reason": (OWN, "Without the reason a repeated decision has not ended."),
    "settlement_open": (RULES, "Until then the dispute stands\n   with the manager's opinion in it (``SETTLEMENT_OPEN``)"),
    "region_defect": (REPORT, "passes with a region confirmed as a defect"),
    "repeated_pass": (REPORT, "every other entry asks only of the model's own and a person's own pass"),
    "carried_pass_ended": (REPORT, "After the comparison of the first start the record itself says re-check with the same reason."),
    "first answer a reject": (REPORT, "line records whose first answer was a reject and that were shown as a pass or a re-check"),
    "nothing said": (RULES, "what they had said before the undone action is history as well and counts\n   nowhere"),
}
# What is no rule but a fault that is not repaired yet: the cause, its row, and what it has to be.
FAULTS = {
    "unmatched, answered agree": "an earlier version's agreement, stored without a verdict of its own, is an agreement",
    "pass_basis_unknown, its assignment knows the time": "the model's pass is as sure as the time its own sample assignment kept",
}


LISTED = json.loads((DATA / "differences.json").read_text(encoding="utf-8")) if (DATA / "differences.json").exists() else {}


def asked(record, check=None):
    """What a manager is told about a disagreement on the photo (``inspection.attach_settlements``)."""
    state = dict(state_of(record), **({} if check is None else dict(secondCheckPercent=check)))
    with closing(inspected(record)) as db:
        history = photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1) or {}, record["inspection"]["run"])
        said = opinions.read(opinions.from_fold(opinions.with_agreements(history.actions(), record["ledger"]["decisionId"].rpartition("-")[0], 1, state,
                                                                             record["inspection"]["run"].get("trial"))))
    return opinions.settlement_state(said) or dict(canSettle=False, toSettle=False)


def with_answer(name, action):
    """The photos whose second person's answer stands beside the record only and carries no verdict of its own."""
    return [record for record in corpus(name) if not is_line(record) and record["ledger"]["overrideHistory"]
            and record["ledger"]["overrideHistory"][-1].get("event", "decision") == "decision"
            for key, answer in (record.get("agreements") or {}).items()
            if key.endswith(f"/{len(record['ledger']['overrideHistory'])}") and answer["action"] == action and "verdict" not in answer]


# ------------------------------------------------------------------ the tests

def test_a_return_without_its_reason_stays_refused_and_one_decision_ends_it(tmp_path):
    """A limit and no fault. (A start does not write these entries again: that was seen on the server, and is in the report.)"""
    found, seen = [], Counter()
    for record, before, now, why in compared(REASONLESS):
        entries = [(place, entry) for place, entry in enumerate(record["ledger"]["overrideHistory"], 1) if reasonless_return(entry)]
        if entries:
            assert not any(history_entries.accepted(entry, place) for place, entry in entries) and not history_entries.whole(record["ledger"])
            seen["entries"] += record["count"] * len(entries)
            seen[before, now, why == "a return without its reason"] += record["count"]
            found.append(record)
    assert seen == {"entries": 92, (PASS, REVIEW, True): 28, (REVIEW, REVIEW, False): 64}
    for record, said in ((record, said) for record in found for said in ("OK", "NG")):
        spec = record["inspection"]["run"]
        with closing(inspected(record)) as db:
            db.row_factory = sqlite3.Row
            history = photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1), spec)
            place = len(record["ledger"]["overrideHistory"]) + 1
            history.append(place, "decision", None, said, "third", photo_history.now(), dict(kind=verdicts.DECIDE, verdict=said))
            db.commit()
            row = decision_records.derive(db, tmp_path / "inspections" / record["ledger"]["runId"], "project", spec, 1)
        assert len(row["overrideHistory"]) == place and history_entries.whole(row, words=True)


@pytest.mark.parametrize("name", FILES)
def test_the_record_and_the_inspection_say_the_same_of_an_answer_beside_them(name):
    """C2. For every decision of every photo a second person's different opinion, in the form of the published version: whoever
    asks the ledger's record (``opinions.not_entered``) and whoever asks the inspection (``carried.enter_differences``) hear
    the same. (An undo that brought a decision back and a settlement are no decision that is asked about: neither finds one.)"""
    asked_about, differ = 0, []
    for record in corpus(name):
        row = record["ledger"]
        if is_line(record) or not isinstance(row.get("overrideHistory"), list) or not row["overrideHistory"]:
            continue
        run, spec = row["decisionId"].rpartition("-")[0], record["inspection"]["run"]
        with closing(inspected(record)) as db:
            history = photo_history.History(db, 1, photo_history.row_of(db, 1), inspection_evidence.read(db, 1) or {}, spec)
        for entry in row["overrideHistory"]:
            if not entry.get("decision") or not entry.get("actor"):
                continue
            item = f"second/inspection/{run}-1/{entry['revision']}"
            answer = dict.fromkeys(review_claims.EARLIER_ANSWERS[1]) | dict(
                id=item, item=item, kind="second", source="inspection", run=run, photoId="1", decision=entry["decision"],
                firstReviewer=entry["actor"], who="somebody else", claimedBy="somebody else", at="2026-12-31T00:00:00+00:00", action="disagree")
            state = dict(reviewResults={item: answer})
            said = [opinions.different(events, run, 1, state, spec.get("trial"))
                    for events in (opinions._photo_events(row), history.events)]
            asked_about += 1
            if said[0] != said[1] or bool(said[0]) != (entry["event"] == "decision"):
                differ.append((entry["revision"], len(row["overrideHistory"]), entry["event"], entry.get("act"), *said))
    assert asked_about or name == FILES[0]
    assert not differ, (len(differ), asked_about, differ[:3])


def test_every_checkpoint_is_here():
    assert FILES == sorted(LISTED), "a file without its list, or a list without its file"


@pytest.mark.parametrize("name", FILES)
def test_the_reader_takes_every_entry(name):
    refused = []
    for record in corpus(name):
        row = record["ledger"]
        for place, entry in enumerate(row["overrideHistory"], 1):
            taken = (history_entries.of_line(entry, place) if is_line(record)
                     else history_entries.accepted(entry, place, photo=row.get("rowId")))
            if not taken and not (name == REASONLESS and reasonless_return(entry)):
                refused.append((place, entry))
    assert not refused


@pytest.mark.parametrize("name", FILES)
def test_every_sample_assignment_is_whole_and_the_query_says_the_same(name):
    odd = []
    with closing(sqlite3.connect(":memory:")) as db:
        for record in corpus(name):
            assignment = record["ledger"].get("fieldAssignment")
            if assignment is not None and (not field_evidence.complete(assignment) or odd_in_sql(db, record)):
                odd.append((field_evidence.complete(assignment), odd_in_sql(db, record), assignment))
    assert not odd


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("name", FILES)
def test_the_verdict_is_the_one_that_was_shown_or_its_difference_is_listed(name):
    found = {what: number for what, number in differences(name).items() if what.split(": ")[1] not in FAULTS}
    assert not [what for what in found if what.startswith("B")], "what was no pass is one now"
    assert found == LISTED[name]
    assert {what.split(": ")[1] for what in found} <= set(SENTENCES)


@pytest.mark.parametrize("name", FILES)
def test_a_release_without_a_line_or_a_pass_of_its_own_makes_no_pass_of_any(name):
    """The values this release ships with: it takes passes away, and gives none that an earlier version did not."""
    assert not [what for what in differences(name) if what.startswith("B")]


@pytest.mark.parametrize("cause", SENTENCES)
def test_the_sentence_that_names_a_difference_stands_in_its_document(cause):
    document, sentence = SENTENCES[cause]
    assert sentence in (Path(__file__).parents[2] / document).read_text(encoding="utf-8")


def test_each_named_cause_is_needed():
    assert {what.split(": ")[1] for found in LISTED.values() for what in found} == set(SENTENCES)


AGREED = [name for name in FILES if with_answer(name, "agree")]
OBJECTED = [name for name in FILES if with_answer(name, "disagree")]


def by_assignment(name):
    """The passes of the model whose time of arrival stands in the photo's sample assignment alone."""
    return [(now, why) for record, _, now, why in compared(name) if not is_line(record) and (why == "model" or "knows the time" in why)
            and record["inspection"]["photos"][0]["result"].get("receivedAt") is None
            and (record["ledger"].get("fieldAssignment") or {}).get("receivedAt") is not None]


TIMED = [name for name in FILES if by_assignment(name)]
AGAIN = ("first OK; first undo; first OK", "first NG; first undo; first OK", "first OK; first undo; second OK")


def left(name, fault):
    return [what for what in differences(name) if what.split(": ")[1] == fault]


@pytest.mark.parametrize("name", AGREED)
def test_an_agreement_of_an_earlier_version_is_one(name):
    assert not left(name, "unmatched, answered agree")


@pytest.mark.parametrize("name", TIMED)
def test_a_pass_of_the_model_stands_by_the_time_of_its_assignment(name):
    assert not left(name, "pass_basis_unknown, its assignment knows the time")
    assert (PASS, "model") in by_assignment(name)


def test_six_versions_kept_the_time_in_the_assignment_alone():
    assert len(TIMED) == 6


@pytest.mark.parametrize("name", OBJECTED)
def test_a_different_opinion_of_an_earlier_version_holds_the_pass(name):
    for record in with_answer(name, "disagree"):
        if record["ledger"]["overrideHistory"][-1]["decision"] == "OK":
            assert photo_now(dict(record, check=0))[0] != PASS and photo_now(dict(record, check=100))[0] != PASS
            assert asked(record)["toSettle"]


@pytest.mark.parametrize("name", [name for name in FILES if any("; ".join(r["told"]) in AGAIN and not is_line(r)
                                                                and "act" not in r["ledger"]["overrideHistory"][0]
                                                                and photo_now(r)[1] == "legacy_history" for r in corpus(name))])
def test_nobody_is_asked_to_settle_what_nobody_disputed(name):
    said = [asked(record)["toSettle"] for record in corpus(name) if "; ".join(record["told"]) in AGAIN and not is_line(record)]
    assert said and not any(said)
