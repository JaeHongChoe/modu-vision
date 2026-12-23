"""Joined verdict repairs. Only a final comparison may be marked as an expected failure."""
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, live_copies, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import a_round_of_the_loop, floor  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, later
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, reviewers  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import answer, book, key, lose, pair
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


import pytest


@pytest.mark.parametrize('turn', range(12))
def test_older_ledger_rewritten_in_place(floor, monkeypatch, turn):
    """The file number and the number of changes to the schema are the same."""
    from backend.api.v2 import carried

    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    import sqlite3, threading, time, traceback
    t0, met = time.monotonic(), []
    now = lambda: round(time.monotonic() - t0, 4)
    real_exchanged, real_attach, real_ask = carried.ledger_exchanged, decision_records.attach, carried.ask_again
    def attach(db, directory):
        at, known = now(), decision_records._sure.get(str(directory / decision_records.FILE))
        out = real_attach(db, directory)
        new = decision_records._sure.get(str(directory / decision_records.FILE))
        met.append((at, now(), threading.current_thread().name, "attach", "same" if known is new else str((known and known[:3], new and new[:3]))))
        return out
    def ask(directory, what):
        met.append((now(), now(), threading.current_thread().name, "ASK", str(what) + " " + ">".join(x.name for x in traceback.extract_stack(limit=12)[:-1])))
        return real_ask(directory, what)
    monkeypatch.setattr(decision_records, "attach", attach)
    monkeypatch.setattr(carried, "ask_again", ask)
    path = store.v2_dir(floor.project) / decision_records.FILE
    first, summary = floor.inspected("first.png")
    assert carried.idle(30)
    with book(floor.project) as db:
        before = decision_records._shape(db, path)
        assert db.execute("pragma mes.journal_mode").fetchone()[0] != "wal"
    saved = path.read_bytes()
    floor.say(SimpleNamespace(run=first, id=run_id(first), summary=summary, pid=1), "NG", floor.other)
    assert ledger(floor.api, floor.base)[key(first)]["verdict"] == "불합격"
    assert carried.idle(30)
    with store.project_lock(floor.project):
        a = now()
        path.write_bytes(saved)
        met.append((a, now(), 'test', 'WRITE', str(len(saved))))
    with book(floor.project) as db:
        assert decision_records._shape(db, path) == before
    part = floor.copied("sorted")
    floor.say(part, "OK")
    live_copies.settle(floor.project, wait=None, join=True)
    seen = floor.said(part), floor.files(part.run)
    assert photo(floor.api, first)["decision"] == "NG"
    a = next(x[0] for x in met if x[3] == "WRITE")
    odd = sorted(x for x in met if x[3] in ("ASK", "WRITE") or x[4] != "same" or a - .3 < x[0] < a + .15)
    raise AssertionError(f"PROBE {seen} {sqlite3.sqlite_version} " + " | ".join(map(str, odd))[:5000])
