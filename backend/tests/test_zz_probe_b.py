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



import hashlib, json, sys, threading, time, traceback


@pytest.mark.parametrize("turn", range(12))
def test_older_ledger_probe(floor, monkeypatch, turn):
    """Scratch: the steps of test_older_ledger_rewritten_in_place, with what is seen at each; it always fails with its notes."""
    from backend.api.v2 import carried

    t0, notes = time.monotonic(), []

    def note(what, **more):
        notes.append((round(time.monotonic() - t0, 3), threading.current_thread().name[:22], what, more))

    real_connection = decision_records.connection

    def connection(directory):
        frames = [f.name for f in traceback.extract_stack(limit=9)][:-1]
        name = threading.current_thread().name
        if not name.startswith(("AnyIO", "MainThread")):
            note("open", by=frames[-5:])
        return real_connection(directory)

    monkeypatch.setattr(decision_records, "connection", connection)
    for name in ("_compare", "rebuild", "_recheck", "_reread", "settings_back", "_refuse"):
        def call(*a, _n=name, _r=getattr(carried, name), **k):
            note(_n)
            return _r(*a, **k)
        monkeypatch.setattr(carried, name, call)
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    path = store.v2_dir(floor.project) / decision_records.FILE

    def look(what):
        raw, file = path.read_bytes(), path.stat()
        with book(floor.project) as db:
            rows = db.execute("select run,pid,decision,seq from mes.photo_decisions").fetchall()
            people = [(i[-8:], json.loads(b).get("verdict"), json.loads(b).get("humanVerdict"), json.loads(b).get("reasons"))
                      for i, b in db.execute("select id,body from mes.decisions").fetchall()]
            runs = db.execute("select run,mark from mes.carry_runs").fetchall()
        k = carried._key(floor.project)
        note(what, size=file.st_size, counter=int.from_bytes(raw[24:28], "big"), sha=hashlib.sha256(raw).hexdigest()[:10],
             side=[p.name for p in path.parent.glob(path.name + "-*")], rows=[(r[0][-6:], *r[1:]) for r in rows], people=people,
             runs=[(r[0][-6:], (r[1] or "")[:6]) for r in runs], built=k in carried._built, stale=k in carried._stale,
             threads=sorted({t.name[:22] for t in threading.enumerate()}))

    first, summary = floor.inspected("first.png")
    assert carried.idle(30)
    with book(floor.project) as db:
        before = decision_records._shape(db, path)
        mode = db.execute("pragma mes.journal_mode").fetchone()[0]
    saved = path.read_bytes()
    look("saved " + mode)
    floor.say(SimpleNamespace(run=first, id=run_id(first), summary=summary, pid=1), "NG", floor.other)
    assert ledger(floor.api, floor.base)[key(first)]["verdict"] == "불합격"
    assert carried.idle(30)
    look("rejected")
    with store.project_lock(floor.project):
        path.write_bytes(saved)
    note("EXCHANGED", same=path.read_bytes() == saved)
    with book(floor.project) as db:
        same = decision_records._shape(db, path) == before
    look("after")
    part = floor.copied("sorted")
    look("copied")
    row = photo(floor.api, part.run, part.pid)
    note("row", decision=row.get("decision"), verdict=row.get("verdict"), returned=row.get("returnedFor"), code=row.get("reasonCode"))
    floor.say(part, "OK")
    look("passed")
    live_copies.settle(floor.project, wait=None, join=True)
    row = photo(floor.api, part.run, part.pid)
    seen = floor.said(part), floor.files(part.run)
    look("end")
    note("row", decision=row.get("decision"), stop=row.get("handoutStop"), code=row.get("reasonCode"), returned=row.get("returnedFor"))
    import sqlite3
    raise AssertionError(("LIMIT" if seen == ("합격", [(1, "합격")]) else "HELD") + f" shape={same} seen={seen} first={run_id(first)[-6:]} "
                         f"sqlite={sqlite3.sqlite_version}\n" + "\n".join(map(str, notes)))
