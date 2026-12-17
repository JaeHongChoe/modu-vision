"""Measure operation trends and decision search on a synthetic year of line decisions.

    python -m backend.tests.bench_operation_trends [--per-day 10000] [--days 365]

Writes go through the same fact and total upkeep as the ledger; the JSON bodies are compact
synthetic records. Prints one line per measurement (milliseconds, median of five calls).
"""
import argparse
import json
import random
import statistics
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


def body(i, when, rng):
    roll = rng.random()
    held = roll < .30
    failed = roll > .97
    human = ("NG" if rng.random() < .002 else "OK") if held and rng.random() < .95 else None
    verdict = "불합격" if failed or human == "NG" else "합격" if not held or human == "OK" else "재검"
    item = dict(decisionId=f"d{i:09d}", time=when.isoformat(), project="bench", source="api", modelId="m1",
                modelVersion=None, policy=None, policyVersion=None, photoHash=None,
                name=f"cam{i % 4}_{when:%Y%m%d}_{i:07d}.png", partId=f"P{i // 3:08d}",
                verdict=verdict, modelVerdict="NG" if failed else "OK", humanVerdict=human,
                modelWouldPass=not failed, reasons=["automatic_pass_suspended"] if held else [verdict],
                regions=[{"cls": rng.choice(("긁힘", "찍힘", "이물", "변색", "버"))}] if failed else [],
                overrideHistory=[])
    if human:
        item["initialVerdict"] = "재검"
    return item


def timed(call, repeat=5):
    samples = []
    for _ in range(repeat):
        start = time.perf_counter()
        result = call()
        samples.append((time.perf_counter() - start) * 1000)
    return statistics.median(samples), result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-day", type=int, default=10_000)
    parser.add_argument("--days", type=int, default=365)
    args = parser.parse_args()
    from fastapi.testclient import TestClient
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import decision_records, operation_trends, store
    from backend.main import create_app

    root = Path(tempfile.mkdtemp(prefix="mv-trends-bench-"))
    app = create_app(project_dir=str(root / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token, "X-Modu-Timezone": "Asia/Seoul"})
    pid = api.post("/api/v2/projects", json={"name": "bench", "task": "classification"}).json()["id"]
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    with store.transaction(project) as state:
        store.add_job(state, "m1", "training", last_state="done")
        state["activeModelId"] = "m1"
    directory = store.v2_dir(project)
    rng = random.Random(7)
    now = datetime.now(timezone.utc)
    total = args.per_day * args.days
    step = timedelta(seconds=86400 / args.per_day)
    start = time.perf_counter()
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        db.execute("insert or replace into mes.trend_ready values(?, 0, 1)", (operation_trends.FILL_REVISION,))
        for i in range(total):
            item = body(i, now - timedelta(days=args.days) + step * i, rng)
            db.execute("insert into mes.decisions values(?,?,?)", (item["decisionId"], item["time"], json.dumps(item, ensure_ascii=False)))
            operation_trends.record(db, item)
            if i % 200_000 == 199_999:
                db.execute("commit")
                db.execute("begin immediate")
        db.execute("commit")
    write_ms = (time.perf_counter() - start) * 1000
    print(f"decisions={total} build={write_ms / 1000:.1f}s per_write={write_ms / total * 1000:.0f}us")
    size = sum(p.stat().st_size for p in directory.glob("line-decisions.sqlite*"))
    print(f"ledger_bytes={size}")
    # Single save() through the ledger, with and without the trend upkeep.
    with decision_records.connection(directory) as db:
        extra = [body(total + i, now, rng) for i in range(2000)]
        ms, _ = timed(lambda: [decision_records.save(db, dict(item)) for item in extra], repeat=1)
        print(f"save_with_trends_per_write={ms / len(extra) * 1000:.0f}us")
    url = f"/api/v2/projects/{pid}"
    for days in (7, 30, 90, 366):
        ms, response = timed(lambda: api.get(f"{url}/operation-trends?days={days}"))
        assert response.status_code == 200, response.text
        print(f"trends_days={days} ms={ms:.0f} total={response.json()['totals']['total']}")
    for label, params in (("part_exact", dict(q=f"P{total // 6:08d}", field="part")),
                          ("part_prefix", dict(q="P0012", field="part")),
                          ("name_contains_common", dict(q="cam2_")),
                          ("name_contains_none", dict(q="no-such-photo")),
                          ("type_filter", dict(defectType="이물")),
                          ("held_misses", dict(held="true", verdict="불합격"))):
        ms, response = timed(lambda: api.get(f"{url}/decision-search", params=params))
        assert response.status_code == 200, response.text
        print(f"search_{label} ms={ms:.0f} items={len(response.json()['items'])}")
    # A ledger written before this module: facts rebuilt once on first read.
    with decision_records.connection(directory) as db:
        db.execute("delete from mes.trend_facts")
        db.execute("delete from mes.trend_totals")
        db.execute("delete from mes.trend_types")
        db.execute("delete from mes.trend_line_reviews")
        db.execute("delete from mes.trend_run_reviews")
        db.execute("delete from mes.trend_ready")
    start = time.perf_counter()
    calls = 0
    while True:
        calls += 1
        response = api.get(f"{url}/operation-trends?days=30").json()
        if not response.get("preparing"):
            break
    print(f"backfill_s={time.perf_counter() - start:.1f} calls={calls} total={response['totals']['total']}")
    # Longest wait of a single ledger write while the fill runs.
    from concurrent.futures import ThreadPoolExecutor
    with decision_records.connection(directory) as db:
        for table in ("trend_facts", "trend_totals", "trend_types", "trend_line_reviews", "trend_run_reviews", "trend_ready"):
            db.execute(f"delete from mes.{table}")
    waits = []
    def writer():
        with decision_records.connection(directory) as db:
            for k in range(40):
                started = time.perf_counter()
                decision_records.save(db, body(total + 10_000 + k, now, rng))
                db.commit()
                waits.append((time.perf_counter() - started) * 1000)
                time.sleep(.05)
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(writer)
        api.get(f"{url}/operation-trends?days=30")
        job.result()
    print(f"write_wait_during_fill_max_ms={max(waits):.0f} median_ms={statistics.median(waits):.0f}")
    import shutil
    shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
