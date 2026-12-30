"""How long the sums, filters and lists of a great many of the model's own passes take with nothing in their way, with one
reject of the same picture elsewhere, with a hold of the change watch, with a reject nobody can link to its photo and with
a release that opens no automatic pass.

``MV_BENCH_RELEASE=1``: only nothing in the way, and this release with the index whole, being filled and not begun.

    MV_BENCH_PASSES=1000000 python -m pytest -s -p no:cacheprovider backend/tests/bench_held_passes_2026_12_29.py

One inspected photo is judged by the real routes. Its record stands for all the others: ``PER_RUN`` in each inspection, every one
with a picture of its own. ``MV_BENCH_SAMPLE=1``: where the time of a question above two seconds goes. The inspections lie on 30 days and came in by ``INPUTS`` inputs. The index of what waits is filled as after an update."""
import json
import os
import shutil
import sys
import threading
from collections import Counter
from statistics import median
from datetime import datetime, timedelta, timezone
from time import perf_counter as clock

from backend import release_gate
from backend.api.v2 import carried, decision_records, drift_watch, held_now, inspection, operation_trends, store
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_held_numbers_2026_12_30 import photos
from backend.tests.test_one_verdict_at_every_exit import Case, rejected_elsewhere, unlinked_reject
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

TOTAL, PER_RUN = int(os.environ.get("MV_BENCH_PASSES", 100_000)), 5000
INPUTS, DAYS = 40, 30


def sampled(ask):
    """The places of this product where the threads stood while ``ask`` ran, the most frequent first."""
    seen, ended, me = Counter(), threading.Event(), threading.get_ident()

    def look():
        while not ended.wait(.05):
            for thread, frame in sys._current_frames().items():
                place = []
                while frame and thread != me:
                    if "/backend/api/" in frame.f_code.co_filename:
                        place.append(f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno}")
                    frame = frame.f_back
                if place:
                    seen[" < ".join(place[:9])] += 1
    watching = threading.Thread(target=look)
    watching.start()
    try:
        ask()
    finally:
        ended.set()
        watching.join()
    for place, times in seen.most_common(6):
        print(f"RESULT   {times * .05:6.2f} s {place}", flush=True)


def test_measure(reviewers, monkeypatch, opened_release):  # noqa: F811
    case = Case(reviewers, monkeypatch).automatic()
    folder = store.v2_dir(case.project)
    with decision_records.connection(folder) as db:
        at, body = db.execute("select at,body from mes.decisions where id=?", (case.id,)).fetchone()
        kept, started, template = json.loads(body), clock(), None
        for number in range(TOTAL // PER_RUN):
            run = f"{number + 1:032x}"
            when = (datetime.fromisoformat(at).astimezone(timezone.utc) - timedelta(days=number % DAYS)).isoformat()
            mine = dict(kept, runId=run, time=when, intake=dict(kept["intake"], input=f"folder:{number % INPUTS}"))
            shutil.copytree(template or case.root, case.root.parent / run)
            if template is None:   # the first copy gets the photos of all the others
                template = case.root.parent / run
                photos(template, 2, PER_RUN + 1)
            # The record store follows the copy as it follows the original, or the project is compared before it answers.
            assert db.execute("insert into mes.carry_runs(run,mark) select ?,mark from mes.carry_runs where run=?",
                              (run, case.root.name)).rowcount == 1
            jobs = inspection.ledger()
            job = jobs.submit(dict(workspace_id="local", project_id=case.project["id"], actor_id="test", mode="local"),
                              case.project["project_dir"], "inspection", {}, job_id=run)
            jobs.transition(run, job.revision, "complete")
            db.executemany("insert into mes.decisions(id,at,body) values(?,?,?)", (
                (f"{run}-{pid}", when, json.dumps(dict(mine, decisionId=f"{run}-{pid}", pixels=f"{number * PER_RUN + pid:064x}"[::-1]),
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

    started = clock()
    drift_watch.number(folder)
    print(f"NUMBERED {clock() - started:.1f} s")
    # The inspections are copies of one with a single photo: no comparison may find that, and it is not what is measured.
    monkeypatch.setattr(carried, "follows", lambda *_, **__: None)
    monkeypatch.setattr(carried, "ready", lambda *_, **__: True)
    now = datetime.now(timezone.utc)
    span = dict(start=(now - timedelta(hours=24)).isoformat(), end=now.isoformat())
    PAGES = (("inspection", case.run, {}), ("inspection, a large one", f"{case.base}/inspections/{1:032x}", {}),
             ("filter 재검", case.run + "/photos", dict(verdict="REVIEW", current=True)),
             ("filter 합격", case.run + "/photos", dict(verdict="OK", current=True)),
             ("inspections", case.base + "/inspections", {}), ("overview", "/api/v2/home", {}),
             ("overview, the day", case.base + "/decision-summary", span), ("status", case.base + "/operations-status", {}),
             ("오늘", case.base + "/review", dict(summary="true", includeOtherProjects="true")),
             ("work list", case.base + "/review", dict(limit=20)), ("work list, after 1000", case.base + "/review", dict(limit=20, offset=1000)),
             *((f"work list, after {n}", case.base + "/review", dict(limit=20, offset=n)) for n in (10_000, 100_000)),
             ("search 재검", case.base + "/decision-search", dict(verdict="재검")),
             ("search 합격", case.base + "/decision-search", dict(verdict="합격")),
             ("trends, 30 days", case.base + "/operation-trends", dict(days=30)), ("change watch, 30 days", case.base + "/drift", dict(days=30)))

    def times(state, before=None):
        for name, path, params in PAGES:
            if os.environ.get("MV_BENCH_ONLY") and not any(word in name for word in os.environ["MV_BENCH_ONLY"].split(",")):
                continue
            def ask():
                if before:
                    before()
                answer = case.api.get(path, params=params, headers={"accept-encoding": "identity"})  # noqa: B023
                assert answer.status_code == 200 or before and answer.json()["code"] == "records_preparing", answer.text
                return answer.status_code

            taken = []
            for _ in range(4):
                began = clock()
                code = ask()
                taken.append(clock() - began)
            print(f"RESULT {state:20} {name:24} first {taken[0]:.3f} median {median(taken[1:]):.3f} max {max(taken):.3f}"
                  f" load {os.getloadavg()[0]:.1f}{' ABOVE' if max(taken) > 2 else ''}{' refused' if code == 503 else ''}", flush=True)
            if max(taken) > 2 and os.environ.get("MV_BENCH_SAMPLE"):
                sampled(ask)
        began = clock()
        held = held_now.read(case.project, store.metadata(case.project)[0])
        print(f"RESULT {state:20} the question itself {clock() - began:.3f}, one by one {len(held.rejected)}, arrivals held {len(held.closed)}, "
              f"together {held.together}", flush=True)

    times("nothing")
    with monkeypatch.context() as now_closed:
        now_closed.setattr(release_gate, "AUTOMATIC_PASS", False)
        times("this release")

        def unfinished(*tables):
            def begin():
                with decision_records.connection(folder) as db:
                    for table in tables:
                        db.execute(f"update mes.{table} set last=0,done=0")
            return begin
        # An update is done and the filling is not (R682): the index of what waits, then the facts of the trends as well.
        times("release, filling", unfinished("trend_lookup_fill"))
        times("release, not counted", unfinished("trend_lookup_fill", "trend_ready"))
        with decision_records.connection(folder) as db:
            for table in ("trend_lookup_fill", "trend_ready"):
                db.execute(f"update mes.{table} set done=1")
    if os.environ.get("MV_BENCH_RELEASE"):
        return
    rejected_elsewhere(case)
    times("one reject elsewhere")
    with store.transaction(case.project) as state:
        before = {key: state.get(key) for key in (drift_watch.HOLD, drift_watch.HOLDS)}
    hold(case.project)
    times("one hold")
    with store.transaction(case.project) as state:
        for key, value in before.items():
            state.pop(key, None) if value is None else state.update({key: value})
    unlinked_reject(case)
    times("one unlinked reject")
