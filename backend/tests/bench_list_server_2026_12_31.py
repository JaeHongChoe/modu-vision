"""How long a page of the work list takes in a large ledger, and how long a decision waits beside the people who read it.

    MV_BENCH_PHOTOS=200000 python -m pytest -s -p no:cacheprovider backend/tests/bench_list_server_2026_12_31.py

One inspected photo is judged by the real routes. Its record stands for all the others, ``PER_RUN`` in each inspection; one in twenty is
an ordinary re-check. The decisions are real requests about real photos. The process keeps to four cores. The fields of a record that no
list reads are left out. Before the first record is written the size of the largest ledger is estimated from the one that stands for
all: above ``MOST`` nothing is filled, and whoever measures asks first. 200,000 records were 0.65 GB with their index, 800,000 2.60 GB."""
import json
import os
import shutil
import sqlite3
import threading
from contextlib import closing
from time import perf_counter as clock, sleep

from backend.api.v2 import carried, decision_records, inspection, operation_trends, store, waiting_order
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_held_numbers_2026_12_30 import photos
from backend.tests.test_one_verdict_at_every_exit import Case, terminal, upload
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

TOTALS = [int(number) for number in os.environ.get("MV_BENCH_PHOTOS", "20000").split(",")]
PER_RUN, DECISIONS = 20_000, 8
MOST, GROWS = 2e9, 4.5   # bytes; a record took 3.4 to 4.2 times its own length in the ledger, with its index
FIELDS = ("decisionId", "source", "runId", "rowId", "time", "project", "modelId", "name", "verdict", "modelVerdict", "humanVerdict",
          "defectScore", "reasons", "regions", "overrideHistory", "passBasis", "intake", "pixels")


def say(*words):
    print(*words, f"load {os.getloadavg()[0]:.1f}", flush=True)


def test_measure(reviewers, monkeypatch):  # noqa: F811
    if hasattr(os, "sched_setaffinity"):
        os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:4])
    case = Case(reviewers, monkeypatch).automatic()
    folder, home = store.v2_dir(case.project), inspection.home(case.project)
    file = folder / decision_records.FILE
    # Four conditions at each size, a decision and a spare one each.
    names = [f"d{n}.png" for n in range(4 * (DECISIONS + 1))]
    monkeypatch.setattr(carried, "follows", lambda *_, **__: None)
    monkeypatch.setattr(carried, "ready", lambda *_, **__: True)
    built, template, gone = 0, None, []

    def build(until):
        nonlocal built, template
        started = clock()
        with decision_records.connection(folder) as db:
            at, body = db.execute("select at,body from mes.decisions where id=?", (case.id,)).fetchone()
            kept = json.loads(body)
            kept = {key: value for key, value in kept.items() if key in FIELDS}
            print("ONE RECORD", len(json.dumps(kept)), sorted(kept))
            expected = max(TOTALS) * len(json.dumps(kept)) * GROWS
            assert expected < MOST, f"{max(TOTALS)} records would take about {expected / 1e9:.1f} GB: ask before a ledger of that size is filled"
            for run, pid in gone:   # the files are there again
                (home / f"{run + 1:032x}" / str(pid)).touch()
            for number in range(built // PER_RUN, until // PER_RUN):
                run = f"{number + 1:032x}"
                mine = dict(kept, runId=run)
                shutil.copytree(template or case.root, home / run, copy_function=os.link if template else shutil.copy2)
                if template:   # its own inspection file, the photos are links to empty files
                    (home / run / "run.sqlite").unlink()
                    shutil.copy2(template / "run.sqlite", home / run / "run.sqlite")
                else:
                    template = home / run
                    photos(template, 2, PER_RUN + 1)
                assert db.execute("insert into mes.carry_runs(run,mark) select ?,mark from mes.carry_runs where run=?",
                                  (run, case.root.name)).rowcount == 1
                jobs = inspection.ledger()
                job = jobs.submit(dict(workspace_id="local", project_id=case.project["id"], actor_id="test", mode="local"),
                                  case.project["project_dir"], "inspection", {}, job_id=run)
                jobs.transition(run, job.revision, "complete")
                db.executemany("insert into mes.decisions(id,at,body) values(?,?,?)", (
                    (f"{run}-{pid}", at, json.dumps(dict(mine, decisionId=f"{run}-{pid}", rowId=pid, pixels=f"{number * PER_RUN + pid:064x}"[::-1],
                                                         **({} if pid % 20 else dict(verdict="재검", defectScore=pid / PER_RUN))),
                                                    ensure_ascii=False)) for pid in range(1, PER_RUN + 1)))
                db.commit()
                assert file.stat().st_size < MOST, (number, file.stat().st_size)
            db.execute("delete from mes.trend_ready")
            db.execute("update mes.trend_lookup_fill set last=0,done=0")
            db.commit()
        with decision_records.connection(folder) as db:
            while operation_trends.prepare(db, directory=folder) is not None:
                pass
            while not operation_trends._fill_lookup(db):
                pass
        built = until
        say(f"\nBUILT {until} in {clock() - started:.0f} s, {file.stat().st_size / 1e9:.2f} GB")

    def ask(**params):
        began = clock()
        answer = case.api.get(case.base + "/review", params=params, headers={"accept-encoding": "identity"})
        assert answer.status_code in (200, 503), answer.text
        return clock() - began, answer.status_code, answer.json()

    def length():
        for _ in range(20):
            _, code, answer = ask(summary="true")
            if code == 200:
                return sum(answer["counts"].values())
        raise AssertionError(answer)

    def reads(state):
        waiting = length()
        for name, params in (("first page", dict(limit=20)), ("middle page", dict(limit=20, offset=waiting // 2)),
                             ("last page", dict(limit=20, offset=waiting - 20)), ("sums", dict(summary="true")),
                             ("오늘", dict(summary="true", includeOtherProjects="true"))):
            found = [ask(**params) for _ in range(5)]
            assert "limit" not in params or all(len(answer["items"]) == 20 for _, code, answer in found if code == 200)
            say(f"RESULT {built} {state:24} {name:12} of {waiting}: max {max(took for took, *_ in found):.3f} "
                f"all {' '.join(f'{took:.2f}' for took, *_ in found)} refused {sum(code == 503 for _, code, _ in found)}")

    def writes(name, run, summary, number, people, **params):
        """Decisions beside so many people who ask for the same page again and again."""
        ended, taken, refused, problems = threading.Event(), [], [], []

        def read():
            try:
                while not ended.is_set():
                    took, code, _ = ask(limit=20, **params)
                    (taken if code == 200 else refused).append(took)
            except BaseException as exc:
                problems.append(exc)
        readers = [threading.Thread(target=read) for _ in range(people)]
        for reader in readers:
            reader.start()
        sleep(.5)
        saved = []
        try:
            for n in range(number, number + DECISIONS):
                began = clock()
                stand.decide(case.api, run, summary, n, "OK", 0, visibleMs=600).raise_for_status()
                saved.append(clock() - began)
        finally:
            ended.set()
            for reader in readers:
                reader.join()
        assert not problems, problems
        say(f"RESULT {built} decision beside {name:24} max {max(saved):.3f} all {' '.join(f'{took:.2f}' for took in saved)};"
            f" pages read {len(taken)}, slowest {max(taken, default=0):.2f}, refused {len(refused)}")

    for total in TOTALS:
        build(total)
        waiting_order._orders.clear()
        with decision_records.connection(folder) as db:
            began, turns = clock(), 1
            while not waiting_order.prepared(db, file, 0):   # each turn holds the ledger for one part
                turns += 1
        say(f"RESULT {built} the order read by the background: {clock() - began:.3f} in {turns} parts")
        waiting_order._orders.clear()
        for n in range(4):
            took, code, _ = ask(limit=20, offset=total // 2)
            say(f"RESULT {built} deep page after a start, request {n + 1}: {took:.3f} {code}")
        reads("complete")
        gone = [(run, pid) for run in range(total // PER_RUN) for pid in range(50, PER_RUN, 100)]
        for run, pid in gone:
            (home / f"{run + 1:032x}" / str(pid)).unlink(missing_ok=True)
        reads("1 % of files missing")
        with closing(sqlite3.connect(file)) as db:
            db.execute("update decisions set body=body||' ' where rowid in (select rowid from decisions where id like ? limit 1990)", (f"{1:032x}-%",))
            db.commit()
        reads("missing and 1,990 dirty")
        run = upload(case.api, case.base, names)
        summary = terminal(case.api, run)
        waiting = length()
        for step, (name, people, params) in enumerate((("nobody", 0, {}), ("first page, one", 1, {}), ("last page, one", 1, dict(offset=waiting - 100)),
                                                       ("last page, three", 3, dict(offset=waiting - 100)))):
            writes(name, run, summary, 1 + step * (DECISIONS + 1), people, **params)
        with closing(sqlite3.connect(file)) as db:
            say("RESULT past the index at the end:", db.execute("select count(*) from trend_lookup where dirty=1").fetchone()[0])
