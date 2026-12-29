"""How long the work list, 오늘, the overview and the sums take while a hold stands on a great many of the model's own passes.

    MV_BENCH_PASSES=1000000 python -m pytest -s -p no:cacheprovider backend/tests/bench_held_passes_2026_12_29.py

One inspected photo is judged by the real routes. Its record stands for all the others: ``PER_RUN`` in each inspection, every one
with a picture of its own. The index of what waits is filled as after an update."""
import json
import os
import shutil
from statistics import median
from time import perf_counter as clock

from backend.api.v2 import decision_records, held_now, operation_trends, store
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_one_verdict_at_every_exit import Case, rejected_elsewhere
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

TOTAL, PER_RUN = int(os.environ.get("MV_BENCH_PASSES", 100_000)), 5000


def test_measure(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).automatic()
    folder = store.v2_dir(case.project)
    with decision_records.connection(folder) as db:
        at, body = db.execute("select at,body from mes.decisions where id=?", (case.id,)).fetchone()
        kept, started = json.loads(body), clock()
        for number in range(TOTAL // PER_RUN):
            run = f"{number + 1:032x}"
            shutil.copytree(case.root, case.root.parent / run)
            db.executemany("insert into mes.decisions(id,at,body) values(?,?,?)", (
                (f"{run}-{pid}", at, json.dumps(dict(kept, decisionId=f"{run}-{pid}", runId=run, pixels=f"{number * PER_RUN + pid:064x}"[::-1]),
                                                ensure_ascii=False)) for pid in range(1, PER_RUN + 1)))
        print(f"\nBUILT {TOTAL} passes in {TOTAL // PER_RUN} inspections, {clock() - started:.0f} s")
        db.execute("delete from mes.trend_ready")
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.commit()
    with decision_records.connection(folder) as db:
        started = clock()
        while operation_trends.prepare(db, directory=folder) is not None:
            pass
        print(f"COUNTED {clock() - started:.1f} s")
        started = clock()
        while not operation_trends._fill_lookup(db):
            pass
        print(f"FILLED {clock() - started:.1f} s, {db.execute('select count(*) from mes.trend_waiting').fetchone()[0]} rows")

    monkeypatch.setattr(store, "file_there", lambda path: True)   # the photos themselves are not copied a million times

    def times(state):
        for name, path, params in (("list, 20", "/review", dict(limit=20)), ("list, 20 after 1000", "/review", dict(limit=20, offset=1000)),
                                   ("today", "/review", dict(summary="true", includeOtherProjects="true")),
                                   ("home", None, {}), ("status", "/operations-status", {}), ("trends", "/operation-trends", dict(days=7))):
            taken = []
            for _ in range(4):
                began = clock()
                case.api.get("/api/v2/home" if path is None else case.base + path, params=params).raise_for_status()
                taken.append(clock() - began)
            print(f"RESULT {state:9} {name:20} first {taken[0]:.3f} median {median(taken[1:]):.3f} max {max(taken):.3f} load {os.getloadavg()[0]:.1f}")
        began = clock()
        held = held_now.read(case.project, store.metadata(case.project)[0])
        print(f"RESULT {state:9} the question itself {clock() - began:.3f}, one picture {len(held.rejected)}, together {held.together}")

    times("no hold")
    rejected_elsewhere(case)
    times("one photo")
    hold(case.project)
    times("all held")
