"""CPU only. python -m backend.tests.bench_scale_2026_12_28 ROOT 1 2
ROOT must be a new directory. Use separate invocations for independent fixtures.
8  --records 1000000   project GETs (optional --filter, --after, --exclude, --repeats, --sheet-traffic, --sheet-write-cost)
9  --records 10000 --count 200 or 2000   kept review pictures
10 --records 100000 or 1000000   startup, index, alerts, copies (--filter start, ordinary or index)
11 model list    12 home    13 --count 200 or 2000   proof before evaluation
14 follow-up     15 --count 10, 100 or 1000   first read of misses
16 --count 1000 or 100000   unchanged round and removal
17 --count 100000   competing writer    18 --count 1000, 10000 or 100000   verify files
19 --count 2000   concurrent evaluation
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


def restart(*, sweep=False):
    from backend.tests.test_team_server import make_app, TestClient, ORIGIN, login
    print("reopening application", flush=True)
    line.api.close()
    app = make_app(ROOT, ROOT / "dist", ORIGIN)
    line.api = TestClient(app, base_url=ORIGIN, raise_server_exceptions=not sweep)
    line.api.headers.update(login(line.api, "admin"))


def sample_load():
    global LOAD
    subprocess.run(["uptime"], check=True)
    LOAD = os.getloadavg()[0]
    if LOAD > 40:
        raise RuntimeError("load too high")


def series(name, fn, limit=2, setup=None):
    for attempt in range(4):
        sample_load()
        restart()
        if setup:
            setup()
        print("calling", name, flush=True)
        samples = []
        repeat_first = attempt and (name in ("models", "projects") or name.startswith("kept-"))
        for i in range(1 if SMOKE or TRACE or repeat_first else 21):
            elapsed, _ = timed(lambda: fn(i))
            samples.append(elapsed)
            if elapsed > 5:
                print("slow request", name, i, elapsed, flush=True)
            if not i and not SMOKE:
                print(name, "first", round(elapsed, 4), flush=True)
        if TRACE or SMOKE:
            break
        over = show(name, samples, limit)
        if not attempt and max(samples) < limit / 2:
            break
        if not over or attempt:
            continue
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
            patch.object(designation, "stored_pass_facts", lambda *_: dict(defects=100, missed=0, split="test")):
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
            if i % 100000 == 0:
                print("seed", i, flush=True)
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


def counted_fixture(db, size):
    """Every synthetic line photo has one assigned rule, including unanswered photos."""
    from backend.api.v2 import evidence_check
    counts = dict(db.execute("""select t.key,count(*) from mes.field_tallies t
                             join mes.field_tally_rows r on r.rule=t.rule group by t.rule"""))
    assert counts.keys() == evidence_check.keys(db) and sum(counts.values()) == size, (
        "ordinary restart needs all rules counted", len(counts), sum(counts.values()), size)


def line_fixture(mp, ready):
    """Reuse a finished synthetic build when a long sweep must be split into separate invocations."""
    if not SOURCE:
        seed(mp, False, ready)
        return
    global line, folder
    from backend.api.routes_project import _load_project_unfenced
    from backend.tests.test_team_server import team, login
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import enable_scoring
    from backend.api.v2 import carried, store, field_evidence, decision_records
    from types import SimpleNamespace
    _, api = team.__wrapped__(ROOT)
    api.headers.update(login(api, "admin"))
    path = ROOT / "projects" / SOURCE.name
    shutil.copytree(SOURCE, path)
    project = _load_project_unfenced(path)
    folder = store.v2_dir(project)
    line = SimpleNamespace(project=project, base="/api/v2/projects/" + project["id"], api=api)
    with decision_records.connection(folder) as db:
        size, = db.execute("select count(*) from mes.decisions where json_extract(body,'$.source')='api'").fetchone()
        # The last concurrent line photo in the baseline can have received a verdict.
        assert size == N or (FILTER == "ordinary" and size == N + 1)
        if FILTER == "ordinary":
            counted_fixture(db, size)
    # Match seed(): startup finished before the bulk inserts. Part 10 invalidates this mark.
    carried._built.add(str(folder))
    from backend.api.v2 import model_binding
    identity = model_binding.identity(project, "model")
    with store.transaction(project) as state:
        model_binding.record(state, "model", identity, "designation")
    enable_scoring(mp, project)
    mp.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    line.key = api.post(line.base + "/inference-keys", json={"name":"측정"}).raise_for_status().json()["key"]


def sweep_fixture(mp):
    from backend.api.v2 import field_evidence
    # enable_scoring suppresses random draws for the seed photos. Zero is not a project setting.
    percent = field_evidence.DEFAULT_AUDIT_PERCENT
    line_fixture(mp, True)
    mp.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", percent)


def sheet_write_cost():
    """Same stored line decision, on the benchmark copy. Include all ledger.save
    work. Exclude commit and undo. Install journal triggers between the two runs:
    schema changes inside a savepoint invalidate the statement cache on rollback."""
    from backend.api.v2 import decision_records, evaluation_records
    with decision_records.connection(folder) as db:
        print("journal before first preview", evaluation_records.sheet_revision(db), flush=True)
        assert not db.execute("select 1 from mes.sqlite_master where name glob 'sheet_changed_*'").fetchone(), (
            "Measure on a fresh fixture that has never had a preview")
        # Use the operating model's actual seed answer. The two older
        # synthetic model keys have no initialized per-part tally: rolling
        # back each sample would benchmark a full rebuild every time.
        row = json.loads(db.execute("""select body from mes.decisions where rowid<=50
                                      and json_extract(body,'$.humanVerdict')='OK' and json_extract(body,'$.modelId')='model'
                                      order by rowid limit 1""").fetchone()[0])
        key = row["fieldAssignment"]["key"]
        assert db.execute("select 1 from mes.field_tallies where key=? and json_extract(sums,'$.receipts')", (key,)).fetchone()
        print("initialized tally", os.getloadavg()[0], flush=True)
        for enabled in (False, True):
            if enabled:
                evaluation_records.track_sheet_inputs(db)
            db.execute("savepoint cost")
            try:
                decision_records.save(db, dict(row, decisionId="write-warmup"))
                samples = []
                for i in range(32):
                    db.execute("savepoint one")
                    sample = dict(row, decisionId=f"write-cost-{i}", time=datetime.now(timezone.utc).isoformat())
                    samples.append(timed(lambda: decision_records.save(db, sample))[0])
                    db.execute("rollback to one")
                    db.execute("release one")
                show(f"line-save-journal-{enabled}", samples)
                print("median microseconds", round(median(samples[1:]) * 1e6), "load", os.getloadavg()[0], flush=True)
            finally:
                db.execute("rollback to cost")
                db.execute("release cost")


@contextmanager
def sheet_traffic():
    """One real line request a second, and confirmation of every other photo."""
    from backend.tests.test_line_originals import Line
    line.photo = lambda item: Line.photo(line, item)
    done = threading.Event()

    def run():
        start = clock()
        lines, decisions = [], []
        while not done.wait(max(0, start + len(lines) - clock())):
            elapsed, item = timed(lambda: send(20000 + len(lines)))
            lines.append(elapsed)
            if len(lines) % 2 == 0:
                elapsed, result = timed(lambda: Line.decide(line, item, "OK"))
                result.raise_for_status()
                decisions.append(elapsed)
        show("sheet-line", lines)
        if decisions:
            show("sheet-person", decisions)

    with ThreadPoolExecutor(1) as pool:
        writer = pool.submit(run)
        try:
            yield
        finally:
            done.set()
            writer.result()


def get_sweep(mp):
    from backend.tests.test_crosscheck_verdict import upload, terminal
    from backend.tests.model_fixture import write_model
    from backend.tests.evaluation_record import with_measured_files
    from backend.api.v2 import decision_records

    sweep_fixture(mp)
    sample_load()
    write_model(Path(line.project["models_dir"]) / "model")
    with_measured_files(line.project, "model")
    from backend.api.v2 import model_binding, store
    identity = model_binding.identity(line.project, "model")
    with store.transaction(line.project) as state:
        model_binding.record(state, "model", identity, "designation")
    run = upload(line.api, line.base, ["one.png"])
    assert terminal(line.api, run)["state"] in ("completed", "needs_review")
    with decision_records.connection(folder) as db:
        held = db.execute("select id from mes.decisions where rowid=2").fetchone()[0]
    end = datetime.now(timezone.utc)
    def period(days):
        return f"start={(end-timedelta(days=days)):%Y-%m-%dT%H:%M:%SZ}&end={end:%Y-%m-%dT%H:%M:%SZ}"

    paths = [
        "operations-status", "operations-status/pass-copies", "operation-day", "designations",
        "decision-summary?" + period(1), "decisions?newestFirst=true", "decisions?reviewedOnly=true&limit=20",
        "decisions?" + period(7), "decision-search?field=part&q=d000000121",
        "decision-search?field=name&q=000121.png", "decision-search?q=d&" + period(7),
        "decision-search?held=true", "decision-search?verdict=불합격", "decision-search?modelId=model&q=d", "decision-search?defectType=",
        "decisions?format=csv&limit=1000", "decisions?format=jsonl&limit=1000",
        "decision-search?format=csv&limit=200&field=part&q=d000",
        "decision-search?format=jsonl&limit=200&field=name&q=.png",
        "review-pace?" + period(7), "review/settings/raise?percent=100", "review/disagreements",
        "review/settings", "review/field-settings", "review/label-check", "review/questions",
        "review/questions/answers", "field", "drift/watch", "drift?days=30",
        "inference-keys", "decision-webhook", "alert-mail", "alert-mail/failures", "line-response",
        "line-originals", f"line-originals/{held}", f"line-decisions/{held}/photo", "reject-safety",
        "access", "start-check", "disk-usage", "retention", "removal-holds", "artifact-audit",
        "", "?latestInputs=true", "models", "jobs/model", "trainings", "trainings/model/curves",
        "training/catalogue", "training/estimate", "enhancement/catalogue", "enhancement/recipe",
        "evaluation-sheets", "evaluation-sheet-preview", "defect-book", "smallest-defect",
        "smallest-defect/model-inputs", "inspection-folders", "inspection-folders/photos",
        "inspection-region", "inspections", "label-imports/folders", "label-exports/csv",
        "photos?order=name", "photos/counts", "photos/excluded", "photo-facets", "photo-organize/people",
        "label-drafts", "label-drafts/engines", "label-drafts/examples", "label-quality",
        "label-quality/waiting", "label-requests", "snapshots", "ocr/region-draft",
    ]
    paths += ["models/model/" + suffix for suffix in (
        "designation-preview", "calibration", "results", "evaluation-charts", "routing-forecast",
        "evaluations", "timing", "package", "acceleration", "prelabel-calibration")]
    paths += [run[len(line.base)+1:] + suffix for suffix in (
        "", "/archive", "/photos", "/photos/1/image", "/photos/1/view", "/photos/1/view/base.jpg",
        "/photos/1/pixels/0/0.png", "/photos/1/explanation", "/results.csv", "/unjudged")]
    if "evaluation-sheet-preview?firstDay" in FILTER:
        from backend.api.v2.operation_time import server_zone, midnight_utc
        day = end.astimezone(server_zone()).date() - timedelta(days=2)
        paths.append(f"evaluation-sheet-preview?firstDay={day}&lastDay={day}")
    if AFTER:
        paths = paths[next(i for i, path in enumerate(paths) if path.startswith(AFTER)) + 1:]
    for path in paths:
        if EXCLUDE and any(f in path for f in EXCLUDE.split(",")):
            continue
        if FILTER and not any(f in path for f in FILTER.split(",")):
            continue
        url = line.base + ("" if not path or path.startswith("?") else "/") + path
        period_sheet = path.startswith("evaluation-sheet-preview?firstDay")
        if period_sheet:
            # Keep exactly the last thousand of that day, without changing any line record.
            stop = midnight_utc(day + timedelta(days=1), server_zone())
            with decision_records.connection(folder) as db:
                at, = db.execute("select at from mes.decisions where at<? order by at desc,id desc limit 1 offset 1000",
                                 (stop.isoformat(),)).fetchone()
            with store.transaction(line.project) as state:
                state.setdefault(store.CRITERION_EVENTS, []).append(dict(kind="threshold", at=at))
        over = False
        for attempt in ([1] if ONCE else range(1 if REPEATS else 0, 4)):
            sample_load()
            restart(sweep=True)
            print("GET", path, flush=True)
            samples = []
            for _ in range(1 if SMOKE or TRACE or attempt or REPEATS else 6):
                if period_sheet and SHEET_COST:
                    sheet_write_cost()
                with sheet_traffic() if period_sheet and SHEET_TRAFFIC else nullcontext():
                    with profile() if attempt == 1 and over else nullcontext():
                        elapsed, result = timed(lambda: line.api.get(url))
                    if path.startswith("evaluation-sheet-preview") and result.status_code == 202:
                        print("receipt", elapsed, "load", LOAD, os.getloadavg()[0], flush=True)
                        receipt = line.base + "/jobs/" + result.json()["id"]
                        began = clock()
                        report_at = began + 60
                        while clock() - began < 1200:
                            job = line.api.get(receipt).raise_for_status().json()
                            if job["state"] != "running":
                                break
                            if clock() >= report_at:
                                print("read", job.get("progress"), round(clock() - began, 1), "load", os.getloadavg()[0], flush=True)
                                report_at = clock() + 60
                            sleep(.2)
                        assert job["state"] == "done", job.get("error")
                        preview = job["result"]
                        print("finished", elapsed + clock() - began, "load", os.getloadavg()[0], flush=True)
                        if ONCE:
                            from backend.api.v2 import evaluation_sheets as sheets
                            kept = sheets._previews[preview["inputs"]["previewId"]]
                            print("preview bytes", kept.size, "index", kept.snapshot.disk_bytes(),
                                  "eight", 8 * kept.size, "load", os.getloadavg()[0], flush=True)
                            selected = {k: preview["selection"][k] for k in ("firstDay", "lastDay")}
                            took, saved = timed(lambda: line.api.post(line.base + "/evaluation-sheets",
                                                                     json=dict(selected, expected=preview["inputs"])))
                            assert saved.status_code == 201, saved.text[:160]
                            frozen = saved.json()
                            assert preview == {name: frozen[name] for name in preview}
                            print("saved", took, "load", os.getloadavg()[0], flush=True)
                    else:
                        preview = result.json() if period_sheet else None
                if period_sheet:
                    assert result.is_success and preview["selection"]["records"] == 1000
                if elapsed > 1 or not result.is_success:
                    print("duration", elapsed, "load", LOAD, os.getloadavg()[0], flush=True)
                if not result.is_success:
                    print("SKIP", path, result.status_code, result.text[:160], flush=True)
                    break
                samples.append(elapsed)
            if not samples or SMOKE or TRACE:
                break
            over = show(path or "project", samples, 2)
            if not attempt and max(samples) < 1:
                break


def picture(width, height, i):
    from PIL import Image
    from io import BytesIO
    # Uncompressed RGB with unique pixels so no two records share a cache entry.
    buf = BytesIO()
    Image.new("RGB", (width, height), (i % 256, i // 256, 103)).save(buf, "PNG", compress_level=0)
    return buf.getvalue()


def kept_review(mp):
    from backend.api.v2 import line_inference, decision_records, line_originals as photos, operation_trends as trends
    seed(mp, False, True)
    with decision_records.connection(folder) as db, photos._index(folder, create=True) as index:
        ids = db.execute("select id,body from mes.decisions where json_extract(body,'$.verdict')='재검'").fetchall()
        assert len(ids) == N // 50
        more = COUNT - len(ids)
        ids += [(key, ids[0][1]) for key, in db.execute(
            "select id from mes.decisions where json_extract(body,'$.verdict')='합격' "
            "and json_extract(body,'$.humanVerdict') is null limit ?", (more,))]
        for i, (key, body) in enumerate(ids):
            data = picture(1000, 1000, i)
            digest = hashlib.sha256(data).hexdigest()
            row = dict(json.loads(body), decisionId=key, photoHash=digest, name=f"{i}.png", partId=key)
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(row, ensure_ascii=False), key))
            trends.record(db, row)
            (photos.folder(folder, photos.REVIEW) / digest).write_bytes(data)
            index.execute("insert into photos values(?,?,?,'kept',?,?)", (digest,len(data),time(),time(),photos.REVIEW))
            photos._note(index, key, digest, time(), None, photos.REVIEW)

    def check(i):
        page(line.base + "/review?limit=20", lambda x: len(x["items"]) == 20)(i)
        # Only the photos of the page are read (before 2026-12-29: all that wait).
        assert len(line_inference._readable) == 20, len(line_inference._readable)
    series(f"kept-{COUNT}", check, setup=line_inference._readable.clear)
    series(f"kept-{COUNT}-later", page(line.base + f"/review?limit=20&offset={COUNT - 20}", lambda x: len(x["items"]) == 20),
           setup=line_inference._readable.clear)
    series(f"kept-{COUNT}-summary", page(line.base + "/review?kind=line&summary=true", lambda x: x["counts"] == {"line": COUNT}),
           setup=line_inference._readable.clear)


def line_answer(i):
    from backend.tests.test_api_v2 import png
    return line.api.post(line.base + "/models/operating/infer",
                         params=dict(timeoutSeconds=1, partId=str(i)),
                         files={"file": (f"{i}.png", png(175 + (i // 4096) % 40, i), "image/png")},
                         headers={"Authorization": "Bearer " + line.key, "Idempotency-Key": str(i)})


def ordinary(mp):
    """Part 10, timing the whole restart with a populated ledger, from the first call."""
    import faulthandler
    from collections import Counter
    from itertools import count
    from backend.api.v2 import carried, field_evidence, record_recovery, evidence_check
    line_fixture(mp, False)
    ids = count(50000)
    costs = Counter()
    def wrap(fn):
        def clocked(*args, **kw):
            t = clock()
            try:
                return fn(*args, **kw)
            finally:
                costs[fn.__name__] += clock() - t
        return clocked
    for module, names in [(carried, ['end_carried_passes','index_gaps','_not_entered','_words_that_differ','_restate']),
                          (record_recovery, ['set_aside']), (field_evidence, ['finish'])]:
        for name in names:
            mp.setattr(module, name, wrap(getattr(module, name)))

    def rss():
        return int(Path('/proc/self/statm').read_text().split()[1]) / 256

    def measure():
        restart()
        costs.clear()
        carried._built.discard(str(folder))
        sample_load()
        assert LOAD < 24
        waits, pages, statuses, verdicts = [], [], Counter(), []
        loads = [LOAD]
        done = threading.Event()
        samples = [rss()]
        def monitor():
            while not done.wait(.05):
                samples.append(rss())
        def operations():
            for _ in range(10):
                elapsed, reply = timed(lambda: line.api.get(line.base+'/operations-status'))
                pages.append((round(elapsed, 4), reply.status_code))
        def photos():
            while not done.is_set() or not waits:
                faulthandler.dump_traceback_later(.95)
                elapsed, reply = timed(lambda: line_answer(next(ids)))
                faulthandler.cancel_dump_traceback_later()
                waits.append(elapsed)
                statuses[reply.status_code] += 1
                if reply.status_code == 200:
                    verdicts.append(elapsed)
                loads.append(os.getloadavg()[0])
                if elapsed > .5:
                    print('slow', elapsed, reply.status_code, clock()-start, flush=True)
                done.wait(.25)
        with ThreadPoolExecutor(3) as pool:
            mem = pool.submit(monitor)
            try:
                start = clock()
                worker = carried.start_check(line.project, wait=0)
                lines = pool.submit(photos)
                if worker:
                    worker.join()
                    assert not worker.failure, worker.failure
                ready = clock()-start
                print("ready", ready, costs, "load", LOAD)
                if proof := evidence_check.proof_thread(folder):
                    page_task = pool.submit(operations)
                    proof.join()
                    assert not proof.failure, proof.failure
                    page_task.result()
                end = clock()-start
            finally:
                done.set()
            lines.result()
            mem.result()
        samples.append(rss())
        print('MEASURE', N, 'ready', ready, 'proof', end-ready, 'line', max(waits), statuses,
              'judged', max(verdicts, default=None), 'rss', samples[0], max(samples), samples[-1],
              'pages', pages, 'load', LOAD, max(loads), os.getloadavg()[0], flush=True)

    for _ in range(4 if REPEATS else 1):
        measure()


def ledger_work(mp):
    if FILTER == "ordinary":
        return ordinary(mp)
    from itertools import count
    from collections import Counter
    from backend.api.v2 import carried, field_evidence, operation_trends, live_copies, drift
    from backend.api.v2 import decision_records, operations_status, store
    from backend.tests.test_index_fill_2026_12_27 import filling as fill
    ids = count(5000)
    line_fixture(mp, False)
    with decision_records.connection(folder) as db:
        if SOURCE and FILTER not in ("start", "daily"):
            for table in ("facts", "totals", "types", "line_reviews", "run_reviews", "ready", "lookup"):
                db.execute(f"delete from mes.trend_{table}")
        if FILTER not in ("start", "daily"):
            db.execute("update mes.trend_lookup_fill set last=0,done=0")
    restart()

    def run(name, work, started=None):
        import faulthandler
        sample_load()
        waits, loads, status = [], [], Counter()
        start = clock()
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(timed, work)
            if started:
                while not started.wait(.02):
                    if future.done():
                        future.result()
                        raise AssertionError("did not enter finish")
            while True:
                loads.append(os.getloadavg()[0])
                if not waits:
                    faulthandler.dump_traceback_later(1)
                elapsed, reply = timed(lambda: line_answer(next(ids)))
                if not waits:
                    faulthandler.cancel_dump_traceback_later()
                status[reply.status_code] += 1
                waits.append(elapsed)
                if future.done():
                    break
                sleep(1 if name == "index" else .25)
            total, _ = future.result()
        print(name, "status", status, "wall", clock()-start, flush=True)
        show(name, [total])
        show(name+"-line", waits, 1)
        # The long jobs themselves have no time limit. Compare line waits across
        # four consecutive periods of the same background job.
        if len(waits) >= 4 and max(waits) >= .5:
            for i in range(4):
                at = len(waits)*i//4
                block = waits[at:len(waits)*(i+1)//4]
                print(name, "period", i, "n", len(block), "max", max(block), "load", loads[at])
        return max(waits) >= .5

    started = threading.Event()
    finish = field_evidence.finish
    def measured(db, **kw):
        started.set()
        elapsed, check = timed(lambda: finish(db, **kw))
        show("finish", [elapsed])
        return check

    def start():
        carried.ask_again(folder, "ledger")
        worker = carried.start_check(line.project, wait=0)
        if worker:
            worker.join()
            assert not worker.failure, worker.failure
        from backend.api.v2 import evidence_check
        if proof := evidence_check.proof_thread(folder):
            proof.join()
            assert not proof.failure, proof.failure
    if FILTER not in ("index", "daily"):
        with patch.object(field_evidence, "finish", measured):
            for attempt in range(3 if REPEATS else 1):
                started.clear()
                run("start", start, started)
    if FILTER == "start":
        return

    def build():
        with fill(ROOT / "projects"):
            while True:
                with decision_records.connection(folder) as db:
                    if operation_trends.lookup_ready(db) and db.execute(
                        "select done from mes.trend_ready where id=?", (operation_trends.FILL_REVISION,)
                    ).fetchone() == (1,) and not operation_trends._dirty_lookup(db):
                        break
                sleep(.1)
        with decision_records.connection(folder) as db:
            assert db.execute("select count(*) from mes.trend_facts").fetchone()[0] >= N

    def alert():
        operations_status.queue_alerts(line.project)
        drift.queue_alerts(folder)

    def daily():
        with decision_records.connection(folder) as db:
            db.execute("delete from mes.drift_dirty")
            db.execute("insert into mes.drift_dirty(day,model) values(?,?)",
                       ((datetime.now(timezone.utc)-timedelta(days=2)).date().isoformat(), "model"))
        return run("daily", alert)

    def look():
        return run("look", lambda: live_copies.look(line.project, store.read_state(line.project), unlisted=True))

    if FILTER != "daily":
        run("index", build)
    for action in (daily, look):
        if action():
            for attempt in range(3):
                with profile() if attempt == 2 else nullcontext():
                    action()


def fresh_project(task="detection"):
    global line, folder
    from types import SimpleNamespace
    from backend.tests.test_api_v2 import create
    from backend.tests.test_team_server import team, login
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.api.v2 import store
    app, api = team.__wrapped__(ROOT)
    api.headers.update(login(api, "admin"))
    pid = create(api, "측정", task)
    project = project_of(app.state.core, pid)
    line = SimpleNamespace(api=api, base=f"/api/v2/projects/{pid}", project=project)
    folder = store.v2_dir(project)


def detectors(total, number=2000, *, large=False, active=False):
    from backend.api.v2 import model_manifests, store, detection, model_binding
    from backend.tests.model_fixture import write_model
    from backend.tests.evaluation_record import measured_files
    from backend.tests.test_api_v2 import png
    from backend.tests.test_crosscheck_verdict import DESIGNATED
    fresh_project()
    rows, photos, listed = [], {}, {}
    for i in range(number):
        pid = f"p_{i:032x}"
        data = picture(1000, 667, i) if large else png(dot=i)
        digest = hashlib.sha256(data).hexdigest()
        path = model_manifests.object_path(line.project, digest)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        name = pid + ".png"
        listed[str(path)] = digest
        boxes = [[8, 8, 18, 18, 0]] if i % 2 else []
        rows.append([str(path), boxes, "val", pid, name])
        photos[pid] = dict(id=pid, file=name, name=name, sha256=digest, revision=0, reviewed=True, split="val",
                           width=1000 if large else 64, height=667 if large else 64,
                           boxes=[dict(id="b", cls="scratch", x=8, y=8, w=10, h=10)] if boxes else [])
    with store.transaction(line.project) as state:
        frozen = dict(state, photos=photos, labels=["scratch"], review_threshold=.65 if active else None)
        digest = model_manifests.freeze(line.project, frozen, {})
        for j in range(total):
            model = f"job_detector_{j}"
            root = Path(line.project["models_dir"]) / model
            write_model(root, "detection")
            (root / "getitune-input.json").write_text(json.dumps(dict(rows=rows, snapshotDigests=listed)))
            (root / "detection_evaluation.json").write_text(json.dumps(dict(
                split="val", usedForSelection=True, perClass={"scratch": dict(found=number//2, missed=0, false=0)},
                mistakes=[], boxLimit=100, truncatedPhotos=0, countsComplete=True, defectivePhotos=number//2,
                validationScores=[[bool(i%2), .8 if i%2 else None, None] for i in range(number)],
                photosWithMatchedDefect=number//2, totalPhotos=number, inclusiveCutoff=True,
                confidenceThreshold=.5, defaultThreshold=.5, iouThreshold=.5, evaluatedAt="2026-12-12T00:00:00+00:00")))
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest,
                          signature=detection.signature(frozen), **measured_files(root))
        if active:
            state.update(activeModelId=model, review_threshold=.65,
                         designationHistory=[dict(DESIGNATED, modelId=model)])
    if active:
        identity = model_binding.identity(line.project, model)
        with store.transaction(line.project) as state:
            model_binding.record(state, model, identity, "designation")
    return model, rows, listed


def models(mp):
    total = 2 if SMOKE else 30
    detectors(total, 20 if SMOKE else 2000)
    series("models", page(line.base + "/models", lambda data: len(data["items"]) == total))


def projects(mp):
    from backend.tests.test_api_v2 import create
    fresh_project("classification")
    total = 3 if SMOKE else 150
    for i in range(1, total):
        create(line.api, f"측정 {i}")
    series("projects", page("/api/v2/home?limit=150", lambda data: len(data["items"]) == total))


def proof(mp):
    from backend.api.v2 import model_manifests
    model, rows, listed = detectors(1, COUNT, large=True)
    inputs = [(path, pid, name) for path, _, _, pid, name in rows]
    assert len(model_manifests.recorded_photos(line.project, model)[0]) == COUNT
    sample_load()
    show(f"R231c-{COUNT}", [timed(lambda: model_manifests.prove(line.project, model, inputs, listed))[0]])


def follow(mp):
    from types import SimpleNamespace
    from backend.api.v2 import carried, live_copies, decision_records, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_crosscheck_verdict import project_of
    fresh_project("classification")
    all_projects = [line.project]
    for i in range(19):
        pid = create(line.api, f"프로젝트 {i}")
        all_projects.append(project_of(line.api.app.state.core, pid))
    for project in all_projects:
        with decision_records.connection(store.v2_dir(project)):
            pass
    times, stop, done = {}, threading.Event(), threading.Event()
    due = live_copies._compare_due
    def compare(project):
        if project["id"] in times:
            return 0
        times[project["id"]] = clock()
        if len(times) == 1:
            sleep(1 if SMOKE else 60)
            done.set()
        if len(times) == 20:
            stop.set()
        return due(project)
    mp.setattr(live_copies, "_compare_due", compare)
    mp.setattr(carried, "RETRY_SECONDS", .05)
    app = SimpleNamespace(state=SimpleNamespace(project_dir=ROOT / "projects", inspection_shutdown=stop))
    sample_load()
    worker = carried.follow_up(app)
    try:
        assert stop.wait(90) and done.wait(65)
    finally:
        stop.set()
        worker.join()
        for project in all_projects:
            live_copies.settle(project, wait=None, join=True)
    first, *rest = times.values()
    show("R80", [at - first for at in rest])


def misses(mp):
    from types import SimpleNamespace
    from backend.api.v2 import missed_evidence, store, model_manifests
    from backend.tests.stored_answers import classified
    from backend.tests.model_fixture import write_model
    from backend.tests.evaluation_record import measured_files
    from backend.tests.test_api_v2 import imported
    fresh_project("classification")
    imported(line.api, line.project["id"], per_label=4)
    with store.transaction(line.project) as state:
        state["normal_label"] = None
        for photo in state["photos"].values():
            photo["split"] = "test"
        bad = next(photo for photo in state["photos"].values() if photo["label"] == "NG")
        digest = model_manifests.freeze(line.project, state, {})
        for i in range(COUNT):
            model = f"job_sort_{i}"
            root = Path(line.project["models_dir"]) / model
            write_model(root)
            result = classified(["NG","OK"], [[3,1],[0,4]])
            result["mistakes"][0].update(photoId=bad["id"], name=bad["name"], photo=dict(id=bad["id"]))
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest,
                          frozenResults=result, **measured_files(root))
    with closing(sqlite3.connect(folder / "catalog.sqlite")) as db, db:
        db.execute("update meta set body=json_set(body,'$.normal_label','OK')")
        db.execute("update missed_scans set stamp=substr(stamp,1,instr(stamp,'|'))")
        assert not db.execute("select count(*) from missed_defects").fetchone()[0]
    app = SimpleNamespace(state=SimpleNamespace(inspection_shutdown=threading.Event()))
    sample_load()
    start = clock()
    missed_evidence.refresh_at_start(line.project)
    worker = missed_evidence.start_reading(app)
    assert worker
    worker.join()
    elapsed = clock() - start
    with closing(sqlite3.connect(folder / "catalog.sqlite")) as db:
        found = db.execute("select count(distinct model) from missed_defects where kind='missed'").fetchone()[0]
        assert found == COUNT, found
    show(f"R169c-{COUNT}", [elapsed])



@contextmanager
def copy_floor(mp):
    global folder
    from backend.api.v2 import carried, inspection, store
    from backend.tests.test_ended_copies_leave_first_2026_12_25 import Floor, PASS, PARTS
    from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local
    from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line as watch
    from backend.tests.test_crosscheck_verdict import stored_evaluation_pass

    isolated.__wrapped__(ROOT, mp)
    mp.setattr(carried, "RETRY_SECONDS", 3600)
    with contextmanager(stored_evaluation_pass.__wrapped__)(mp), contextmanager(local.__wrapped__)(ROOT) as site, \
            contextmanager(watch.__wrapped__)(site, mp) as current:
        floor = Floor(current, "watch")
        folder = store.v2_dir(floor.project)
        run = floor.run.split("/")[-1]
        root = inspection.home(floor.project) / run
        # One camera frame repeated under distinct names. Copy its receipt AND original result.
        with floor.ledger() as db, inspection.connection(root) as source:
            template = json.loads(db.execute("select body from mes.decisions where id=?", (run + "-1",)).fetchone()[0])
            first = db.execute("select name from mes.copy_files where pid=1").fetchone()[0]
            data = (floor.root / PASS / first).read_bytes()
            assert hashlib.sha256(data).hexdigest() == source.execute("select digest from snapshots where pid=1").fetchone()[0]
            for i in range(PARTS+1, COUNT+1):
                name, key = f"photo-{i}.png", f"{run}-{i}"
                copy = f"{key}-{name}"
                (floor.root / PASS / copy).write_bytes(data)
                source.execute("insert into photos(id,name,result) select ?,?,result from photos where id=1", (i,name))
                source.execute("insert into evidence select ?,details from evidence where pid=1", (i,))
                source.execute("""insert into snapshots(pid,digest,copied,receivedAt,copiedLabel,copiedName)
                    select ?,digest,1,receivedAt,copiedLabel,? from snapshots where pid=1""", (i,copy))
                body = dict(template, decisionId=key, rowId=i, name=name)
                db.execute("insert into mes.decisions values(?,?,?)", (key,body["time"],json.dumps(body,ensure_ascii=False)))
                db.execute("""insert into mes.copy_files select run,?,snapshot,folder,?,exact,?,label,pixels,published,
                    depends,stage,at,registration,output,inside,entering,earlier,passInside
                    from mes.copy_files where pid=1""", (i,copy,name))
            assert db.execute("select count(*) from mes.copy_files where depends=1 and label=?", (PASS,)).fetchone()[0] == COUNT
            assert source.execute("select count(*) from photos where result is not null").fetchone()[0] == COUNT
        yield floor, root


def copy_check(mp):
    from backend.api.v2 import live_copies as copies, inspection
    with copy_floor(mp) as (floor, root):
        def verify():
            with floor.ledger() as db, inspection.connection(root) as source:
                rows = copies._listed(db, "published=1")
                known = dict(source.execute("select pid,digest from snapshots"))
            assert len(rows) == COUNT == len(known)
            parent = os.open(floor.root, copies._DIRECTORY)
            try:
                bad = [row["pid"] for row in rows if not copies._same_file(
                    parent, row["label"], row["name"], {known[row["pid"]]})]
                assert not bad, len(bad)
            finally:
                os.close(parent)
        sample_load()
        show(f"R175b-{COUNT}", [timed(verify)[0]])


def copy_round(mp):
    from backend.api.v2 import live_copies as copies
    with copy_floor(mp) as (floor, root):
        sample_load()
        # First establish what all passes rest on. A warm turn need not reread each pass.
        key = str(folder)
        copies._compare_at.pop(key, None)
        full, queued = timed(lambda: copies._compare_due(floor.project))
        show(f"full-{COUNT}", [full])
        assert not queued and not floor.queue("state"), queued
        for i in range(4):
            sample_load()
            elapsed, changes = timed(lambda: copies._compare_due(floor.project))
            assert not changes and not floor.queue("state")
            show(f"R227d-{COUNT}", [elapsed], .1)
            if not i and elapsed < .05:
                break
            if not i and elapsed > .1:
                with profile():
                    copies._compare_due(floor.project)
        assert len(floor.lies()[copies.PASS]) == COUNT
        renamed = []
        original = copies._rename
        def moved(*args, **kwargs):
            result = original(*args, **kwargs)
            renamed.append(clock())
            return result
        sample_load()
        with patch.object(copies, "_rename", moved):
            start = clock()
            floor.ends()
            # The production retry loop reaches _compare_due and _leave in this order.
            queued = copies._compare_due(floor.project)
            assert queued == COUNT, queued
            print("queued", queued, clock()-start, flush=True)
            copies._leave(floor.project, True)
        assert len(renamed) == COUNT and not floor.lies()[copies.PASS], len(renamed)
        show(f"R227e-{COUNT}", [renamed[-1]-start], 5 if COUNT <= 1000 else 300)


def copy_writer(mp):
    from backend.api.v2 import live_copies as copies
    with copy_floor(mp) as (floor, root):
        floor.ends()
        for i in range(4):
            if i:
                with floor.ledger() as db:
                    db.execute("delete from mes.live_copy_returns")
            sample_load()
            with profile() if i == 1 else nullcontext():
                elapsed, queued, waits = competing(lambda: copies.compare(floor.project))
            assert queued == COUNT, queued
            show("queue", [elapsed])
            show("R255b", waits, 2)
            if not i and max(waits) < 1:
                break


def threshold(mp):
    from collections import Counter
    from backend.api.v2 import model_binding, store, routes
    from backend.engine.getitune_detection import Detector, OTHER_EVALUATION
    model, rows, _ = detectors(1, COUNT, active=True)
    root = Path(line.project["models_dir"]) / model
    defects = {path for path, boxes, *_ in rows if boxes}
    line.key = line.api.post(line.base + "/inference-keys", json={"name":"측정"}).raise_for_status().json()["key"]
    original = Detector.evaluate
    entered, release = threading.Event(), threading.Event()
    calls = []
    def evaluate(self, cutoff=None):
        if cutoff == .65:
            calls.append(bool(self.files))
            if not self.files:
                entered.set()
                assert release.wait(15)
        return original(self, cutoff)
    def predict(self, image, *args, **kw):
        self.overflow_score = None
        return ([dict(cls="scratch",x=8,y=8,w=10,h=10,confidence=.8)]
                if str(getattr(image, "filename", "")) in defects else [])
    mp.setattr(Detector, "evaluate", evaluate)
    mp.setattr(Detector, "load_files", lambda *args: None)
    mp.setattr(Detector, "predict", predict)
    mp.setattr(routes, "_model", lambda *args, **kw: store.job_entry(line.project, model))
    for attempt in range(4):
        sample_load()
        restart()
        samples, replies = [], Counter()
        calls.clear()
        with ThreadPoolExecutor(1) as pool:
            for i in range(1 if SMOKE or TRACE or attempt else 21):
                (root / OTHER_EVALUATION).unlink(missing_ok=True)
                def clear(meta):
                    current = model_binding.recorded(meta, model)
                    current.pop("thresholdEvaluation", None)
                    current.pop("measurement", None)
                model_binding._update(line.project, clear)
                entered.clear()
                release.clear()
                read = pool.submit(line.api.get, line.base + f"/models/{model}/results")
                if not entered.wait(6):
                    reply = read.result()
                    raise AssertionError((reply.status_code, reply.text[:300]))
                try:
                    with profile() if attempt == 1 and i == 0 else nullcontext():
                        elapsed, reply = timed(lambda: line_answer(9000+attempt*100+i))
                finally:
                    release.set()
                samples.append(elapsed)
                data = reply.json()
                replies[reply.status_code, data.get("verdict"), data.get("code")] += 1
                read.result().raise_for_status()
        print("line replies", replies, "bound evaluations", sum(calls), "page", calls.count(False))
        show("R314c", samples, 1)
        if not attempt and max(samples) < .5:
            break


def main():
    global ONCE, ROOT, LOAD, NEED_COUNT, SMOKE, N, TRACE, OFFSETS, COUNT, FILTER, SOURCE, AFTER, EXCLUDE, REPEATS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("parts", nargs="+", type=int)
    parser.add_argument("--offset", type=int, choices=[0, 1000])
    parser.add_argument("--trace", action="store_true", help="one diagnostic call per route, SQL and stacks")
    parser.add_argument("--smoke", action="store_true", help="small fixture check, no results")
    parser.add_argument("--records", type=int, default=100_000, help="line records of the ledger")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--filter", default="")
    parser.add_argument("--source", type=Path, help="a benchmark project left by an interrupted sweep")
    parser.add_argument("--sheet-traffic", action="store_true")
    parser.add_argument("--sheet-write-cost", action="store_true")
    parser.add_argument("--once", action="store_true", help="part 8: one call per route")
    parser.add_argument("--repeats", action="store_true", help="three repeat calls only")
    parser.add_argument("--exclude", default="", help="comma-separated route substrings to measure separately")
    parser.add_argument("--after", default="", help="start sweep after this route prefix")
    args = parser.parse_args()
    COUNT = 20 if args.smoke else args.count
    global SHEET_TRAFFIC, SHEET_COST
    SHEET_TRAFFIC, SHEET_COST = args.sheet_traffic, args.sheet_write_cost
    ONCE = args.once
    REPEATS = args.repeats
    FILTER, SOURCE, AFTER, EXCLUDE = args.filter, args.source, args.after, args.exclude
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
        if min(args.parts) >= 8:
            # Reuse only the assistant's static API description across identical apps.
            from backend.tests.iteration_switches import keep_one_description
            keep_one_description()
        from backend.api.v2 import line_originals, carried
        import faulthandler
        faulthandler.dump_traceback_later(110, repeat=True)
        with pytest.MonkeyPatch.context() as mp:
            subprocess.run(["uptime"], check=True)
            LOAD = os.getloadavg()[0]
            NEED_COUNT = bool({4, 5, 6} & set(args.parts)) or (10 in args.parts and FILTER not in ("index", "daily"))
            if min(args.parts) <= 7:
                seed(mp, 3 in args.parts, 5 not in args.parts)
            for part in args.parts:
                with profile() if TRACE else nullcontext():
                    if part <= 7:
                        [review, line_photos, cleanup, returned, filling, replay, screens][part - 1]()
                    else:
                        [get_sweep, kept_review, ledger_work, models, projects, proof, follow, misses, copy_round, copy_writer, copy_check, threshold][part - 8](mp)
                assert line_originals.drain() and carried.idle(90)
    finally:
        from backend import line_timing
        line_timing.stop(ROOT / "projects")
        shutil.rmtree(ROOT)


if __name__ == "__main__":
    main()
