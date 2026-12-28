"""R220. Count the reasons for withdrawing a pass from every stored version, including settlements and undo."""
from collections import Counter
from contextlib import closing
import json
import sqlite3

from backend import upgrade_return as undo
from backend.api.v2 import decision_records, opinions, return_opinions
from backend.tests.test_earlier_records_2026_12_24 import FILES, PASS, corpus, inspected, is_line, state_of


def test_return_reasons_on_the_earlier_inspection_passes(tmp_path):
    counts, total, settlements = Counter(), 0, 0
    checked = False
    changed = Counter()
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
            if why:
                counts[why] += weight
                continue
            spec = record["inspection"]["run"]
            with closing(inspected(record)) as db:
                stands = return_opinions.in_inspection(db, run, 1, state, spec)
                ledger = opinions.defect_opinion_stands(row, state)
                if stands != ledger:
                    changed[stands] += weight
                if (name == "2026-12-22-settlement" and not record["check"]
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
            counts["unclear" if stands is None else "defect" if stands else "stay"] += weight
        corpus.cache_clear()
    assert total == 105508
    assert counts == dict(stay=26466, alone=11205, differs=366, repeats=207, defect=3473)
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
