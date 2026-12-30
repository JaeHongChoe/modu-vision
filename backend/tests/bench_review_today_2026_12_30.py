"""What the review list of 오늘 costs at the end of a day: ``MV_BENCH_DAY`` records of one project, of each three one from the line and two
photos of ten inspections, most of which wait for a person, and beside it ``MV_BENCH_PROJECTS`` projects in which nothing happened.

    MV_BENCH_DAY=5000,41000 MV_BENCH_PROJECTS=200 python -m pytest -s -p no:cacheprovider backend/tests/bench_review_today_2026_12_30.py

For each: the time, the SQL statements, the connections, and where the time goes."""
import cProfile
import io
import json
import os
import pstats
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median
from time import perf_counter as clock

from backend.api.v2 import decision_records as ledger, inspection, operation_trends as trends, store
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_queue_scale_2026_12_29 import photo, plant, said, waits  # noqa: F401  (fixture)

DAYS = [int(n) for n in os.environ.get("MV_BENCH_DAY", "5000,41000").split(",")]
PROJECTS = int(os.environ.get("MV_BENCH_PROJECTS", 200))


def test_measure(plant, monkeypatch):  # noqa: F811
    counted, connect = Counter(), sqlite3.connect

    def watched(*args, **kwargs):
        db = connect(*args, **kwargs)
        counted["connections"] += 1
        db.set_trace_callback(lambda _: counted.update(statements=1))
        return db

    def measure(name, path):
        ask = lambda: plant.api.get(path).raise_for_status().json()  # noqa: E731
        ask()
        taken = []
        for _ in range(5):
            began = clock()
            answer = ask()
            taken.append(clock() - began)
        with monkeypatch.context() as patched:
            patched.setattr(sqlite3, "connect", watched)
            counted.clear()
            ask()
        print(f"RESULT {name:34} median {median(taken):.3f} max {max(taken):.3f} statements {counted['statements']} connections "
              f"{counted['connections']} load {os.getloadavg()[0]:.1f} {json.dumps(answer.get('counts'))}", flush=True)
        if os.environ.get("MV_BENCH_SAMPLE"):
            profile, route = cProfile.Profile(), ledger.__name__
            from backend.api.v2 import review_queue
            real = review_queue._read_queue

            def inside(*args, **kwargs):
                return profile.runcall(real, *args, **kwargs)
            with monkeypatch.context() as patched:
                patched.setattr(review_queue, "_read_queue", inside)
                ask()
            for order in ("tottime", "cumtime"):
                out = io.StringIO()
                pstats.Stats(profile, stream=out).sort_stats(order).print_stats(22)
                print("\n".join("PROFILE " + text for text in out.getvalue().splitlines()[6:]), flush=True)

    summary = plant.base + "/review?summary=true&includeOtherProjects=true"
    pages = (("오늘's review list", summary), ("a page of it", plant.base + "/review?limit=20"), ("a page after 1000", plant.base + "/review?limit=20&offset=1000"))
    began, made = datetime(2026, 12, 29, tzinfo=timezone.utc), 0
    for total in DAYS:
        with ledger.connection(plant.directory) as db:
            for n in range(made, total):
                at, person = (began + timedelta(seconds=n)).isoformat(), n % 10 == 0
                if n % 3 == 0:
                    item = waits(n, time=at)
                else:
                    run = f"{n % 10 + 1:032x}"
                    root = inspection.home(plant.project) / run
                    root.mkdir(parents=True, exist_ok=True)
                    (root / str(n)).touch()
                    item = photo(n, "불합격" if person else "재검", [said(n, "NG")] if person else [], decisionId=f"{run}-{n}", runId=run,
                                 time=at, defectScore=n % 97 / 97, reasons=["pass_candidate_held"], regions=[dict(x=1, y=1, w=9, h=9)] * 4)
                db.execute("insert into mes.decisions values(?,?,?)", (item["decisionId"], item["time"], json.dumps(item, ensure_ascii=False)))
                trends.record(db, item)
        made = total
        for name, path in pages:
            measure(f"{total} records, {name}", path)
    for n in range(PROJECTS):
        plant.api.post("/api/v2/projects", json=dict(name=f"other {n}", task="classification")).raise_for_status()
    with store.transaction(plant.project):
        pass
    measure(f"and {PROJECTS} projects, {pages[0][0]}", summary)
