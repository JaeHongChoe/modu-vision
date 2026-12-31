"""R220. Count the reasons for withdrawing a pass from every stored version, including settlements and undo."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
import sqlite3

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import carried, decision_records, inspection, live_copies, opinions, photo_history, return_opinions, store, stored_values
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_earlier_records_2026_12_24 import FILES, PASS, corpus, inspected, is_line, state_of


def test_return_reasons_on_the_earlier_inspection_passes(tmp_path):
    counts, total, settlements = Counter(), 0, 0
    checked = False
    earlier = Counter()
    changed = Counter()
    withheld, pending = Counter(), Counter()
    for name in FILES:
        for record in corpus(name):
            weight = record["count"]
            total += weight
            row = record["ledger"]
            if is_line(record) or row.get("verdict") != PASS:
                continue
            run = row["decisionId"].rpartition("-")[0]
            state = state_of(record)
            why = undo._unfinished(row, run, 1, state)
            if not undo._ask_about_pass(why, row, run, 1, state):
                earlier[why] += weight
                counts[why] += weight
                continue
            spec = record["inspection"]["run"]
            with closing(inspected(record)) as db:
                stands = return_opinions.in_inspection(db, run, 1, state, spec, for_copy=False)
                checked_pass = return_opinions.in_inspection(db, run, 1, state, spec)
                ledger = opinions.defect_opinion_stands(row, state)
                if not why and stands != ledger:
                    changed[stands] += weight
                if (not why and name == "2026-12-22-settlement" and not record["check"]
                        and stands is False and ledger):
                    settlements += weight
                    if not checked:
                        # Exercise the installed product's separate reader, too.
                        folder = tmp_path / "v2" / "inspections" / run
                        folder.mkdir(parents=True)
                        db.execute("create table run(spec)")
                        db.execute("insert into run values(?)", (json.dumps(spec),))
                        db.commit()
                        with closing(sqlite3.connect(folder / "run.sqlite")) as file:
                            db.backup(file)
                        assert undo._disputed({(run, 1): row}, state, tmp_path) == {}
                        checked = True
            previous = return_opinions.copy_reason(row, state, stands)
            earlier[previous or why or "stay"] += weight
            reason = return_opinions.copy_reason(row, state, checked_pass)
            counts[reason or why or "stay"] += weight
            if why and reason and reason != why:
                pending[reason] += weight
            if not why and stands is False and previous:
                withheld[name, previous, ledger] += weight
        corpus.cache_clear()
    assert total == 105508
    assert sum(counts.values()) == sum(earlier.values()) == 41717
    assert sum(earlier.values()) - earlier["stay"] == 15452
    assert earlier == dict(stay=26265, alone=10911, differs=366, repeats=207, defect=3815, unclear=153)
    assert counts == dict(stay=24042, alone=10845, differs=366, repeats=207, defect=3815, unclear=2442)
    assert sum(counts.values()) - counts["stay"] == 17675
    assert pending == {"defect": 342, "unclear": 84}
    assert withheld == {
        ("2026-12-03-first-assignment", "unclear", False): 12,
        ("2026-12-05-assignment-version-2", "unclear", False): 12,
        ("2026-12-09-received-at", "unclear", False): 12,
        ("2026-12-11-stored-pass-held", "unclear", False): 12,
        ("2026-12-13-rejected-stream", "unclear", False): 11,
        ("2026-12-19-acts", "unclear", False): 24,
        ("2026-12-21-time-on-screen", "unclear", False): 24,
        ("2026-12-22-photo-acts", "unclear", False): 24,
        ("2026-12-22-photo-acts", "unclear", True): 4,
        ("2026-12-22-settlement", "alone", True): 66,
    }
    assert changed == {False: 120, True: 48}
    assert settlements == 50 and checked


def test_agreement_with_the_first_reject_still_holds_after_turning_the_check_off():
    held = Counter()
    for name in FILES:
        for record in corpus(name):
            if is_line(record):
                continue
            row = record["ledger"]
            state = dict(state_of(record), secondCheckPercent=0)
            if not decision_records.reject_agreed(row, state):
                continue
            run = row["decisionId"].rpartition("-")[0]
            with closing(inspected(record)) as db:
                assert return_opinions.in_inspection(db, run, 1, state, record["inspection"]["run"]) is True
            held[name] += record["count"]
        corpus.cache_clear()
    assert len(held) == 14 and set(held.values()) == {6}


def _put_in_run(case, row, *, digests=False, photo=None):
    """Use the stored decision and inspection together, changing the run, the photo name and the digest of the photo for the
    fixture. ``digests``: the settings say, as those of this version, that every result has a digest. ``photo``: another digest."""
    old = row["ledger"]["decisionId"].rpartition("-")[0]
    name = row["inspection"]["photos"][0]["name"]
    row = json.loads(json.dumps(row).replace(old, case.root.name).replace(name, "part.png"))
    case.settings(**state_of(row))
    # The record names its photo by a number. In this fixture it is about the file of the fixture.
    row["ledger"]["photoHash"] = photo or hashlib.sha256((case.root / "1").read_bytes()).hexdigest()
    tables = row["inspection"]
    with inspection.connection(case.root) as db:
        decision_records.begin_run_write(db, case.root)
        assert db.execute("update mes.decisions set body=? where id=?", (json.dumps(row["ledger"]), case.id)).rowcount == 1
        db.execute(photo_history.HISTORY)
        db.execute(photo_history.ACTIONS)
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        if not digests:
            spec.pop("recordsPhotoDigests")   # these releases kept no digest in the inspection
        spec.update(tables["run"])
        db.execute("update run set spec=?", (json.dumps(spec),))
        for table, rows in tables.items():
            if table == "run" or not rows:
                continue
            if table != "photos":
                db.execute(f"delete from {table}")
            for item in rows:
                values = tuple(json.dumps(v) if isinstance(v, (list, dict)) else v for v in item.values())
                if table == "photos":
                    db.execute(f"update photos set {','.join(c+'=?' for c in item)} where id=1", values)
                else:
                    db.execute(f"insert into {table}({','.join(item)}) values({','.join('?' * len(item))})", values)
        carried.sync(db, case.root, force=True)
    return row


# One record for each history where only the inspection ends the defect opinion. For 70 of 120 the page
# and both copies still say review, for 50 the check is off and all three say pass.
SETTLEMENT = "2026-12-22-settlement"


@pytest.mark.parametrize("version, index, reason", [
    ("2026-12-22-photo-acts", 388, "unclear"),
    *((SETTLEMENT, n, "alone") for n in (43, 47, 53, 55, 59)),
    *((SETTLEMENT, n, None) for n in (113, 122, 124, 127, 355)),
])
def test_return_agrees_with_the_photo_page_and_both_copies(version, index, reason, reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).automatic()
    row = _put_in_run(case, corpus(version)[index])
    run, state = case.root.name, state_of(row)
    label = live_copies.REVIEW if reason else live_copies.PASS
    v2 = store.v2_dir(case.project)
    key = run, 1
    assert undo._disputed({key: row["ledger"]}, state, v2.parent) == ({key: reason} if reason else {})
    shown = case.api.get(case.run + "/photos").raise_for_status().json()["items"][0]
    assert shown["decision"] == ("REVIEW" if reason else "OK")
    with decision_records.connection(v2) as db:
        now = live_copies.verdict_now(case.project, db, store.metadata(case.project)[0], run, 1)
    assert now.label == label
    assert exits.live_folder(case) == label
    assert exits.sorted_folder(case) == label


@pytest.mark.parametrize("state_of_it", [dict(digests=True), dict(photo="0" * 64)],
                         ids=["the settings of this version", "a ledger that names other bytes"])
def test_an_earlier_pass_whose_photo_is_not_proven_leaves_no_exit(state_of_it, reviewers, monkeypatch):  # noqa: F811
    """The two states this file held by accident before its records named the file: neither is a pass, and no copy is one."""
    case = exits.Case(reviewers, monkeypatch).automatic()
    _put_in_run(case, corpus(SETTLEMENT)[113], **state_of_it)
    assert case.api.get(case.run + "/photos/1/view").status_code == 409
    if "digests" in state_of_it:
        shown, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
        assert (shown["verdict"], shown["reason"]) == ("REVIEW", stored_values.UNREADABLE)
        assert exits.live_folder(case) == live_copies.REVIEW
    target = store.v2_dir(case.project).parent / "out"
    target.mkdir()
    descriptor = os.open(target, os.O_RDONLY)
    try:
        inspection.sorted_copy(case.root, str(target), descriptor, project_name="검사", unprocessed=0, project=case.project, opened=None)
    except inspection.ApiV2Error as refused:
        assert refused.code in ("needs_review", "photo_changed")
    finally:
        os.close(descriptor)
    assert not [path for path in target.rglob("*part.png") if path.parent.name == live_copies.PASS]
