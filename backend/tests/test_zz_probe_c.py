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



import collections, os, random, sqlite3, threading, time, traceback


def test_probe_count(floor, monkeypatch):
    """Scratch: how often does a thread of the server open the ledger while write_bytes has emptied it? Always fails with the counts."""
    from backend.api.v2 import carried

    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    told, stage = collections.Counter(), ["none"]

    def exchanged(directory):
        by = [f.name for f in traceback.extract_stack(limit=12)]
        told[(stage[0], threading.current_thread().name[:20], ">".join(n for n in by if n not in ("connection", "__enter__", "attach", "exchanged"))[-60:])] += 1

    monkeypatch.setattr(carried, "ledger_exchanged", exchanged)
    path = store.v2_dir(floor.project) / decision_records.FILE
    counts, gap, errors = collections.Counter(), [], collections.Counter()
    # 1: the steps of the test, from the decision to the exchange
    stage[0], until = "steps", time.monotonic() + 45
    value = 10
    while time.monotonic() < until and value < 250:
        first, summary = floor.inspected(f"f{value}.png", value)
        value += 1
        carried.idle(30)
        saved = path.read_bytes()
        floor.say(SimpleNamespace(run=first, id=run_id(first), summary=summary, pid=1), "NG", floor.other)
        ledger(floor.api, floor.base)
        carried.idle(30)
        with store.project_lock(floor.project):
            at = time.perf_counter()
            path.write_bytes(saved)
            gap.append(time.perf_counter() - at)
        counts["steps"] += 1
        time.sleep(.05)
    # 2 and 3: only the write, at any moment
    for name in ("write_bytes", "in one step"):
        stage[0], until = name, time.monotonic() + 35
        while time.monotonic() < until:
            time.sleep(random.uniform(.002, .012))
            with store.project_lock(floor.project):
                raw = path.read_bytes()
                if name == "write_bytes":
                    path.write_bytes(raw)
                else:
                    with open(path, "r+b") as file:
                        os.pwrite(file.fileno(), raw, 0)
            counts[name] += 1
    gap.sort()
    raise AssertionError(f"COUNTS {dict(counts)} write ms median {gap[len(gap)//2]*1000:.2f} max {gap[-1]*1000:.2f} size {len(saved)} "
                         f"sqlite {sqlite3.sqlite_version}\nTOLD " + "\nTOLD ".join(f"{n} x {k}" for k, n in told.items()))
