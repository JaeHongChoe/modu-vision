"""CPU only. python -m backend.tests.bench_scale_2026_12_28 ROOT 1 2
ROOT must be a new directory. Use separate invocations for independent fixtures.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
from statistics import median
import subprocess
import threading
from time import perf_counter as clock, sleep, time
from unittest.mock import patch


def show(name, samples, limit=0):
    if SMOKE:
        return False
    first, later = samples[0], samples[1:]
    middle = f"{median(later):.4f}" if later else "-"
    print(f"RESULT {name} n={len(samples)} first={first:.4f} median={middle} max={max(samples):.4f}"
          f" limit={limit} load={LOAD:.2f}", flush=True)
    return limit and max(samples) > limit


def timed(fn):
    start = clock()
    value = fn()
    return clock() - start, value


@contextmanager
def profile():
    """Include SQL inside the ASGI worker and elapsed times of counts, including cursor reads."""
    from backend.api.v2 import field_evidence, field_tally, report_files, report_tables
    from contextlib import ExitStack

    from collections import Counter
    cost, calls = Counter(), Counter()
    active = {}
    def summary():
        for (caller, stmt), seconds in cost.most_common(4):
            print(f"TOTAL {caller} n={calls[caller,stmt]} {seconds:.4f}", stmt[:220], "...", stmt[-150:])
        for caller, stmt in list(active.values()):
            print("ACTIVE", caller, stmt[:220], "...", stmt[-150:])

    class DB(sqlite3.Connection):
        def execute(self, sql, *args, **kw):
            import sys
            caller = sys._getframe(1).f_code.co_name
            start = clock()
            active[threading.get_ident()] = caller, sql
            result = super().execute(sql, *args, **kw)
            cost[caller, sql] += clock() - start
            calls[caller, sql] += 1
            del active[threading.get_ident()]
            if (elapsed := clock() - start) > .08:
                stmt = " ".join(sql.split())
                print(f"SQL {caller} {elapsed:.3f}", stmt[:200], "...", stmt[-200:], flush=True)
            return result

    def watch(fn):
        def measured(*args, **kwargs):
            start = clock()
            value = fn(*args, **kwargs)
            if (elapsed := clock()-start) > .01:
                print(f"TIME {fn.__module__}.{fn.__name__} {elapsed:.4f}")
            return value
        return measured

    connect = sqlite3.connect
    with ExitStack() as stack:
        import faulthandler
        faulthandler.dump_traceback_later(4, repeat=False)
        stack.callback(faulthandler.cancel_dump_traceback_later)
        pending = threading.Timer(8, summary)
        pending.start()
        stack.callback(pending.cancel)
        stack.callback(summary)
        stack.enter_context(patch.object(sqlite3, "connect", lambda *a, **k: connect(*a, **({"factory": DB} | k))))
        for obj, key in [(field_evidence, "_count_again"), (field_tally, "build"), (field_evidence, "_totals"),
                         (report_tables, "make_inspection"), (report_files, "write_html"), (report_files, "write_xlsx")]:
            stack.enter_context(patch.object(obj, key, watch(getattr(obj, key))))
        yield


def restart():
    from backend.tests.test_team_server import make_app, TestClient, ORIGIN, login
    print("reopening application", flush=True)
    line.api.close()
    app = make_app(ROOT, ROOT / "dist", ORIGIN)
    line.api = TestClient(app, base_url=ORIGIN)
    line.api.headers.update(login(line.api, "admin"))


def series(name, fn, limit=2, setup=None):
    for attempt in range(2):
        restart()
        if setup:
            setup()
        print("calling", name, flush=True)
        samples = []
        for i in range(1 if SMOKE or TRACE else 21):
            elapsed, _ = timed(lambda: fn(i))
            samples.append(elapsed)
            if elapsed > 5:
                print("slow request", name, i, elapsed, flush=True)
            if not i and not SMOKE:
                print(name, "first", round(elapsed, 4), flush=True)
        if TRACE or not show(name, samples, limit) or attempt:
            break
        with profile():
            if setup:
                setup()
            fn(0)


def page(path, check=lambda x: True):
    def call(_):
        data = line.api.get(path).raise_for_status().json()
        assert check(data), list(data)[:10]
    return call


def send(key, timeout=5):
    from backend.tests.test_api_v2 import png
    return line.api.post(line.base + "/models/operating/infer", params=dict(timeoutSeconds=timeout, partId=str(key)),
                         files={"file": (f"{key}.png", png(174, key), "image/png")},
                         headers={"Authorization": "Bearer " + line.key,
                                  "Idempotency-Key": str(key)}).raise_for_status().json()


def team_project(mp):
    global line, folder
    from backend.tests.test_team_server import team
    from backend.tests.test_line_originals import Line
    from backend.api.v2 import store
    line = Line(team.__wrapped__(ROOT), mp)
    folder = store.v2_dir(line.project)


def seed(mp, originals, ready):
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import enable_scoring
    from backend.tests.test_api_v2 import png
    from backend.api.v2 import carried, decision_records as ledger, operation_trends as trends, store
    from backend.api.v2 import field_evidence as field, line_originals as photos
    team_project(mp)
    enable_scoring(mp, line.project)
    mp.setattr(field, "excluded_inputs", lambda *_: (set(), set(), True))
    with store.transaction(line.project) as state:
        for model in ("older", "old"):
            store.add_job(state, model, "training", last_state="done")
    passed = line.send(png(20), partId="good")
    held = line.send(png(21), partId="held")
    reject = line.send(png(22), name="ng.png", partId="bad")
    assert photos.drain()
    line.decide(passed, "OK").raise_for_status()
    assert carried.idle(30)
    from backend.api.v2 import line_answers, designation
    # A historical pass as before the release hold. Only this seed photo sees the switches.
    with patch.object(line_answers, "PASS_RELEASED", True), \
            patch.object(field, "read", lambda *_: dict(field.empty(), caught=100)), \
            patch.object(designation, "stored_pass_facts", lambda *_: dict(defects=100, missed=0)):
        automatic = line.send(png(23), partId="automatic")
    assert photos.drain()
    now = datetime.now(timezone.utc)
    with ledger.connection(folder) as db, photos._index(folder, create=True) as index:
        def saved(item):
            return json.loads(db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()[0])
        templates = [saved(x) for x in (passed, held, reject, automatic)]
        print("samples", [(x["verdict"], x.get("reasons"), bool(x.get("fieldAssignment"))) for x in templates])
        assert [x["verdict"] for x in templates] == ["합격", "재검", "불합격", "합격"]
        db.execute("delete from mes.trend_ready")
        if ready:
            db.execute("insert into mes.trend_ready values(?,0,1)", (trends.FILL_REVISION,))
        keys = set()
        for i in range(4, N):
            kind = 0 if i % 10 == 0 else 2 if i % 50 == 2 else 1 if i % 50 == 1 else 3
            template = templates[kind]
            model = ("older", "old", "model", "model")[i // (N // 4)]
            at = now - timedelta(seconds=(N - i) * 60 * 86400 / N)
            identifier = f"d{i:09d}"
            data = png(i // 4096 + 40, i) if originals else None
            digest = hashlib.sha256(data or identifier.encode()).hexdigest()
            row = dict(template, modelId=model, decisionId=identifier, name=identifier + ".png",
                       time=at.isoformat(), partId=identifier, photoHash=digest, photoPixels=digest)
            a = dict(row["fieldAssignment"], bundle=digest[:32], group=identifier,
                     receivedAt=at.timestamp(), assignedAt=at.timestamp())
            key = a["key"].replace('"model"', f'"{model}"')
            keys.add(key)
            a.update(key=key, config=dict(a["config"], key=key))
            row.update(fieldAssignment=a, policy=dict(row["policy"], fieldConfig=a["config"]))
            if "fieldReviewPolicy" in row:
                row["fieldReviewPolicy"] = dict(row["fieldReviewPolicy"], key=key)
            if kind == 0:
                row["overrideHistory"] = [dict(e, at=at.isoformat()) for e in row["overrideHistory"]]
            assert row.keys() == template.keys()
            if i < 54:
                ledger.save(db, row, evidence=False)
                assert saved(row).keys() == template.keys()
            else:
                db.execute("insert into mes.decisions values(?,?,?)",
                           (identifier, row["time"], json.dumps(row, ensure_ascii=False)))
                if ready:
                    trends.record(db, row)
            if originals:
                group = photos.PASSES if kind == 3 else photos.REVIEW
                (photos.folder(folder, group) / digest).write_bytes(data)
                index.execute("insert into photos values(?,?,?,'kept',?,?)",
                              (digest, len(data), at.timestamp(), time(), group))
                photos._note(index, identifier, digest, at.timestamp(), None, group)
        assert len(keys) == 3
        count = db.execute("""select count(*),sum(json_extract(body,'$.humanVerdict') is 'OK'),
                            sum(json_extract(body,'$.verdict')='불합격') from mes.decisions""").fetchone()
        print("built line, human OK, reject", count, "60 days 3 models", "originals", originals, flush=True)
        assert count == (N, N // 10, N // 50)
        if not ready:
            for table in ("facts", "totals", "types", "line_reviews", "run_reviews", "ready"):
                db.execute(f"delete from mes.trend_{table}")
        if NEED_COUNT:
            for key in keys:
                field._keep(db, key, field._count_again(db, key, None))


def review():
    for offset in ([0] if SMOKE else OFFSETS):
        series(f"R113-{offset}", page(line.base + f"/review?limit=20&offset={offset}", lambda x: len(x["items"]) == 20))


def line_photos():
    series("R151a", page(line.base + "/field/line-photos", lambda x: len(x["items"]) == 20), 1)


def competing(fn):
    from backend.api.v2 import decision_records
    stop = threading.Event()
    waits = []

    def write():
        while not stop.wait(.02):
            start = clock()
            with closing(sqlite3.connect(folder / decision_records.FILE, timeout=90)) as db, db:
                db.execute("update decisions set body=body where rowid=(select min(rowid) from decisions)")
            waits.append(clock() - start)

    with ThreadPoolExecutor(1) as pool:
        writer = pool.submit(write)
        try:
            elapsed, value = timed(fn)
        finally:
            stop.set()
            writer.result()
    return elapsed, value, waits


def cleanup():
    from backend.api.v2 import line_originals as photos
    elapsed, removed, waits = competing(lambda: photos.sweep(line.project))
    with photos._index(folder) as db:
        assert photos._fact(db, "check")["ledgerRead"]
    print("removed", removed)
    show("R151b-clean", [elapsed])
    show("R151b-write", waits, 2)


def returned():
    from backend.api.v2 import store, field_evidence
    from backend.tests.test_crosscheck_verdict import DESIGNATED
    from itertools import count
    ids = count(20000)
    counted = []
    original = field_evidence._count_again

    def recount(*args):
        elapsed, value = timed(lambda: original(*args))
        counted.append(elapsed)
        print("recount", round(elapsed, 3), flush=True)
        return value

    def change():
        with store.transaction(line.project) as state:
            state["designationHistory"].extend([dict(DESIGNATED, modelId="old"),
                dict(DESIGNATED, previousModelId="old", at=datetime.now(timezone.utc).isoformat())])
        counted.clear()

    people = iter(i for i in range(N-1, max(0, N-5000), -1) if i % 50 == 1)

    def person(i):
        line.decide(dict(decisionId=f"d{next(people):09d}"), "NG").raise_for_status()
        assert i or counted

    def photo(i):
        send(next(ids))
        assert i or counted

    with patch.object(field_evidence, "_count_again", recount):
        series("R259b-human", person, 2, change)
        series("R259b-line", photo, 1, change)


def filling():
    from backend.tests.test_index_fill_2026_12_27 import filling as fill, progress
    from backend.api.v2 import decision_records
    restart()
    start = clock()
    with fill(ROOT / "projects"), ThreadPoolExecutor(2) as pool:
        def during(fn):
            samples = []
            while len(samples) < 21 or not done.is_set():
                samples.append(timed(lambda: fn(len(samples)))[0])
                done.wait(.25)
            return samples
        done = threading.Event()
        reads = pool.submit(during, page(line.base + "/operations-status"))
        writes = pool.submit(during, lambda i: send(i+5000))
        try:
            while not (progress(folder) or (0, 0))[1]:
                assert clock() - start < 300
                sleep(.04)
            elapsed = clock() - start
        finally:
            done.set()
        show("R411b-fill", [elapsed])
        show("R411b-page", reads.result(), 2)
        show("R411b-line", writes.result(), 1)
    with decision_records.connection(folder) as db:
        assert db.execute("select count(*) from mes.trend_facts").fetchone()[0] >= N


def replay():
    first = send(9000)
    def again(_):
        assert send(9000)["decisionId"] == first["decisionId"]
    series("retry", again, 1)


def screens():
    series("home", page("/api/v2/home"))
    series("status", page(line.base + "/operations-status"))
    series("trends", page(line.base + "/operation-trends?days=90", lambda x: x["totals"]["total"] >= N))
    report()


def report():
    from backend.api.v2 import inspection
    from backend.tests.test_crosscheck_verdict import upload, terminal
    run = upload(line.api, line.base, ["seed.png"])
    assert terminal(line.api, run)["state"] in ("completed", "needs_review")
    root = inspection.home(line.project) / run.split("/")[-1]
    total = 50 if SMOKE else 20000
    with inspection.connection(root) as db:
        db.executemany("""insert into photos(id,name,result) select ?,?,result from photos where id=1""",
                       ((i, f"image{i}.png") for i in range(2, total+1)))
        db.executemany("insert into evidence select ?,details from evidence where pid=1",
                       ((i,) for i in range(2, total+1)))
        assert db.execute("select count(*) from photos where result is not null").fetchone()[0] == total
    print("built", total, "completed photo results")

    def build(i):
        job = line.api.post(run + "/reports").raise_for_status().json()
        url = line.base + "/report-jobs/" + job["id"]
        while job["state"] not in ("completed", "failed", "interrupted"):
            sleep(.05)
            job = line.api.get(url).raise_for_status().json()
        assert job["state"] == "completed", job["error"]

    series("report", build)


def main():
    global ROOT, LOAD, NEED_COUNT, SMOKE, N, TRACE, OFFSETS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("parts", nargs="+", type=int)
    parser.add_argument("--offset", type=int, choices=[0, 1000])
    parser.add_argument("--trace", action="store_true", help="one diagnostic call per route, SQL and stacks")
    parser.add_argument("--smoke", action="store_true", help="small fixture check, no results")
    parser.add_argument("--records", type=int, default=100_000, help="line records of the ledger")
    args = parser.parse_args()
    OFFSETS = [args.offset] if args.offset is not None else [0, 1000]
    TRACE = args.trace
    SMOKE = args.smoke
    N = 1000 if SMOKE else args.records
    ROOT = args.root.resolve()
    ROOT.mkdir(parents=True)
    try:
        os.environ["CUDA_VISIBLE_DEVICES"] = ""
        os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
        for var in ("VISION_AI_STUDIO_USER_DATA_DIR", "MODU_FLOW_TEMPLATE_DIR", "MODU_SPLIT_MANIFEST_DIR",
                    "MODU_THUMBNAIL_CACHE_DIR", "TMPDIR"):
            os.environ[var] = str(ROOT / var)
            Path(os.environ[var]).mkdir()
        import pytest
        from backend.api.v2 import line_originals, carried
        import faulthandler
        faulthandler.dump_traceback_later(110, repeat=True)
        with pytest.MonkeyPatch.context() as mp:
            subprocess.run(["uptime"], check=True)
            LOAD = os.getloadavg()[0]
            NEED_COUNT = bool({4, 5, 6} & set(args.parts))
            if min(args.parts) <= 7:
                seed(mp, 3 in args.parts, 5 not in args.parts)
            for part in args.parts:
                with profile() if TRACE else nullcontext():
                    [review, line_photos, cleanup, returned, filling, replay, screens][part - 1]()
                assert line_originals.drain() and carried.idle(90)
    finally:
        from backend import line_timing
        line_timing.stop(ROOT / "projects")
        shutil.rmtree(ROOT)


if __name__ == "__main__":
    main()
