"""How soon the daily alarm goes out while verdicts keep arriving, and whether the daily facts stay in use beside them (D1 and
D2 of docs/rebuild/crosscheck-days-2026-12-30.md).

No test run collects this file by itself (its name does not begin with ``test_``). By name, on the development server:
``python -m pytest -s backend/tests/measure_days_alarm.py``; ``MV_N`` records (30,000), each case ends after ``MV_SECONDS`` (25)."""
from contextlib import closing
from datetime import timedelta
import json
import os
import random
import sqlite3
import threading
import time

import pytest

from backend.api.v2 import decision_records as ledger, drift, drift_days, held_now, operation_trends, record_wait
from backend.tests.test_crosscheck_days_2026_12_30 import _queue, stored  # noqa: F401
from backend.tests.test_drift_days import BASE, NOW, photo

pytestmark = pytest.mark.usefixtures("opened_release")
RECORDS, SECONDS = int(os.getenv("MV_N", "30000")), float(os.getenv("MV_SECONDS", "25"))


def _fill(directory):
    with ledger.connection(directory) as db:
        while operation_trends.prepare(db, budget=0, directory=directory) is not None:
            pass
        while not operation_trends._fill_lookup(db):
            pass
        while not drift_days.fill(db):
            pass


def _rows():
    """Half of them decided by a person, a third of them of today, the others of the six days before."""
    rng = random.Random(1)
    for n in range(10, RECORDS + 10):
        row = photo(n, person=n % 2 == 0)
        row["time"] = (NOW - timedelta(seconds=rng.randrange(7200), days=0 if n % 3 == 0 else rng.randrange(1, 7))).isoformat()
        row["score"] = rng.random()
        if n % 2:
            row.update(verdict="재검", modelVerdict="REVIEW")
        yield row["decisionId"], row["time"], json.dumps(row)


def _load(directory):
    with closing(sqlite3.connect(directory / ledger.FILE)) as db, db:
        db.executemany("insert or replace into decisions values(?,?,?)", _rows())
    record_wait._ledger_files.clear()   # the load above is no write of the product
    _fill(directory)


def test_the_facts_beside_writers_and_readers(stored):  # noqa: F811
    """Four writers and four readers of this process, as long as one case of the alarm."""
    directory = stored.directory
    _load(directory)

    def page(facts=True):
        with ledger.connection(directory) as db:
            held = held_now.read(stored.project, stored.state, ledger=db)
            days = drift_days.Days(db, directory, "active", stored.state, held, stored.zone, BASE, drift.Thresholds())
            used = days.ready = bool(days.ready and facts)
            began = time.perf_counter()
            for n in range(7):
                days.read(NOW.date() - timedelta(days=n))
            return used, time.perf_counter() - began

    def told(rows):
        return " / ".join(f"{seconds:.2f}" for _, seconds in rows)

    before, bodies = [page() for _ in range(3)], [page(False) for _ in range(2)]
    stop, written, looks = threading.Event(), [], []

    def write(first):
        while not stop.wait(.05):
            with ledger.connection(directory) as db:
                db.execute("begin immediate")
                ledger.save(db, dict(photo(first), verdict="재검", modelVerdict="REVIEW"))
            written.append(True)

    def look():
        while not stop.is_set():
            with ledger.connection(directory) as db:
                looks.append(record_wait.ledger_intact(db))

    threads = [threading.Thread(target=write, args=(n,)) for n in range(5, 9)] + [threading.Thread(target=look) for _ in range(4)]
    load = os.getloadavg()[0]
    for thread in threads:
        thread.start()
    time.sleep(SECONDS * 2)
    stop.set()
    for thread in threads:
        thread.join()
    after = [page() for _ in range(3)]
    print(f"\n{RECORDS} records, 7 days: facts {told(before)} s, records {told(bodies)} s; {len(written)} verdicts beside {len(looks)} looks "
          f"in {SECONDS * 2:.0f} s, {looks.count(False)} of them met a commit; afterwards {told(after)} s, facts in use "
          f"{[used for used, _ in after]}; load {load:.1f}", flush=True)
    assert all(used for used, _ in before + after)


def test_the_alarm_beside_a_line(stored):  # noqa: F811
    directory = stored.directory
    _load(directory)
    name = "second/inspection/zz-1/1"
    answer = {name: dict(kind="second", action="agree", source="inspection", id=name, item="x", run="zz", photoId="1", who="a",
                         firstReviewer="b", decision="OK", verdict="OK", at=NOW.isoformat())}
    plain, answered = stored.state, drift.store.State(**dict(stored.state, reviewResults=answer))
    print(f"\n{RECORDS} records", flush=True)
    for label, state, gap in (("one second answer", answered, .3), ("one second answer", answered, .3), ("one second answer", answered, 1.),
                              ("no second answer", plain, .3)):
        stored.state = state
        _fill(directory)
        with ledger.connection(directory) as db:
            for table in ("drift_sent", "mail_outbox", "drift_dirty"):
                db.execute(f"delete from mes.{table}")
        stop, written = threading.Event(), []

        def line():
            while not stop.wait(gap):
                with ledger.connection(directory) as db:
                    db.execute("begin immediate")
                    ledger.save(db, dict(photo(5 + len(written) % 3), verdict="재검", modelVerdict="REVIEW"))
                written.append(True)

        writer = threading.Thread(target=line)
        writer.start()
        while not written:
            time.sleep(.01)
        load, began, rounds, sent = os.getloadavg()[0], time.perf_counter(), 0, None
        while time.perf_counter() - began < SECONDS:   # it goes on after the alarm: no second one may come
            drift.queue_alerts(directory)
            rounds += 1
            if sent is None and _queue(directory)[1]:
                sent = time.perf_counter() - began, rounds
            time.sleep(.25)
        stop.set()
        writer.join()
        during, more = _queue(directory), 0
        while _queue(directory)[0] and more < 5:
            drift.queue_alerts(directory)
            more += 1
        found = f"sent after {sent[0]:.2f} s in round {sent[1]}" if sent else "NOT SENT"
        print(f"{label}, a verdict every {gap} s: {found}; {rounds} rounds beside {len(written)} verdicts; (marks, alarms, mails) "
              f"{during}, {more} rounds after the last verdict {_queue(directory)}; load {load:.1f}", flush=True)
