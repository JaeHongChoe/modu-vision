"""A reader of the ledger must never wait for the first file of a two-file commit."""
import os
import re
import sqlite3
import threading
import time
import traceback
import weakref
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from backend.api.v2 import (
    carried, decision_records, drift_watch, held_now, inspection, live_copies, notice_follow, pass_stops, record_recovery, store,
)
from backend.tests.test_assistant_cards_match_writes_2026_12_22 import line_record
from backend.tests.test_crosscheck_paths import shade
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401
from backend.tests.test_team_server import http_routes, team  # noqa: F401


def _prepare(root):
    with decision_records.connection(root.parent.parent) as db:
        db.execute("create table mes.counter(i)")
        db.executemany("insert into mes.counter values(?)", [(1,), (2,), (3,)])
    with inspection.connection(root) as db:
        db.execute("create table counter(i)")
        db.execute("insert into counter values(0)")


def _change(db, root):
    decision_records.begin_run_write(db, root)
    db.execute("update main.counter set i=i+1")
    db.execute("update mes.counter set i=i+1")


@pytest.mark.parametrize("reader", [
    "mode", "original", "marks", "receipt", "adopt", "document", "snapshot", "started",
    pytest.param("other_name", marks=pytest.mark.xfail(
        raises=AssertionError, strict=True, reason="held_now._run_name can be called under the deciding transaction")),
])
def test_commit_does_not_wait_for_its_reader(tmp_path, monkeypatch, reader):
    project = dict(id="p", project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    run = "b" * 32
    root = directory / "inspections" / run
    root.mkdir(parents=True)
    _prepare(root)
    with inspection.connection(root) as db:
        db.execute("create table run(spec)")
        db.execute("""insert into run values('{"mode":"sorting"}')""")
        db.execute("create table photos(id,result)")
    committing = threading.Event()

    def write():
        with inspection.connection(root) as db:
            _change(db, root)
            committing.set()
            db.commit()

    connect, thread, violations = sqlite3.connect, threading.get_ident(), []

    def checked(path, *args, **kwargs):
        if (threading.get_ident() == thread and "run.sqlite" in str(path)
                and kwargs.get("timeout", 5) != 0):
            violations.append("".join(traceback.format_stack(limit=6)))
            kwargs["timeout"] = 0 if reader == "other_name" else 5
        return connect(path, *args, **kwargs)

    with ThreadPoolExecutor(1) as pool, decision_records.connection(directory) as ledger:
        if reader != "mode":
            ledger.execute("begin")
        rows = ledger.execute("select * from mes.counter")
        assert next(rows)
        writer = pool.submit(write)
        assert committing.wait(5)
        # A real failed read on another connection proves main is exclusive. Until then the
        # writer may merely have reached the call to commit. The ledger pins it there.
        deadline = time.monotonic() + 3
        while True:
            try:
                with closing(connect(root / "run.sqlite", timeout=0)) as probe:
                    probe.execute("select * from counter").fetchall()
            except sqlite3.OperationalError as exc:
                assert exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
                break
            assert time.monotonic() < deadline
        monkeypatch.setattr(sqlite3, "connect", checked)
        row = dict(decisionId=run + "-1", source="run", runId=run, rowId=1, humanVerdict="OK", modelVerdict=None)
        stops = pass_stops.Stops(project, {}, ledger)
        began = time.monotonic()
        if reader == "mode":
            decision_records.restore_sorting(row, directory, {})
            answer = row.get("sorting")
        elif reader == "original":
            answer = stops._asked(lambda: stops._kept(run, 1))
        elif reader == "marks":
            answer = stops.inspection(run)
        elif reader == "receipt":
            answer = drift_watch._receipt(directory, run)
        elif reader == "snapshot":
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                live_copies._digests(root, 1)
            answer = None
        elif reader == "started":
            answer = live_copies._started(root)
        elif reader == "other_name":
            answer = held_now._run_name(project, run)
        elif reader == "adopt":
            answer = carried._original(project, dict(sourceRun=run, reviewer="one", reviewedAt="at"), ())
        else:
            monkeypatch.setattr(decision_records, "current_check", lambda *_: "pending")
            answer = decision_records._ends_with_the_second(directory, row, dict(secondCheckPercent=100))
        elapsed = time.monotonic() - began
        rows.close()
        ledger.rollback()
    writer.result()
    print(reader, elapsed, os.getloadavg()[0])
    assert not violations, violations
    assert elapsed < 1
    assert answer == dict(mode=True, original=pass_stops.UNREADABLE, marks=record_recovery.UNAVAILABLE,
                          receipt=None, adopt=None, document=True, snapshot=None, started=None, other_name=None)[reader]


def test_an_edit_of_the_same_file_is_read_again(tmp_path):
    root = tmp_path / "inspections" / ("a" * 32)
    root.mkdir(parents=True)
    _prepare(root)
    with inspection.connection(root) as db:
        db.execute("create table run(spec)")
        db.execute("""insert into run values('{"mode":"sorting"}')""")
        db.commit()
        _change(db, root)
        db.commit()
        with closing(sqlite3.connect(root / "run.sqlite")) as other, other:
            other.execute("""update run set spec='{"mode":"inspection"}'""")
        item = dict(source="run", decisionId=root.name + "-1", modelVerdict=None, humanVerdict="OK")
        decision_records.restore_sorting(item, tmp_path, {})
        assert not item.get("sorting")


def _guard(monkeypatch):
    """Keep the caller's ledger visible across helper calls. A connection alone is no lock:
    look for a transaction which read mes, or a loop still stepping through its cursor."""
    local = threading.local()
    opened = sqlite3.connect
    violations = []

    class Cursor(sqlite3.Cursor):
        ledger = False

        def __iter__(self):
            local.walking += self.ledger
            try:
                yield from iter(self.fetchone, None)
            finally:
                local.walking -= self.ledger

    class Connection(sqlite3.Connection):
        attached = False
        locked = False

        def execute(self, sql, *args, **kwargs):
            cursor = self.cursor(Cursor).execute(sql, *args, **kwargs)
            query = sql.lower().strip()
            if query.startswith("attach") and "as mes" in query:
                self.attached = bool(args and decision_records.FILE in str(args[0]))
            elif query.startswith("detach") and "mes" in query:
                self.attached = False
            cursor.ledger = self.attached and "mes." in query
            self.locked = self.in_transaction and (self.locked or cursor.ledger or
                                                    self.attached and query.startswith("begin immediate"))
            return cursor

        def close(self):
            self.owner.discard(self)
            super().close()

    def connect(path, *args, **kwargs):
        if not hasattr(local, "connections"):
            local.connections = weakref.WeakSet()
            local.walking = 0
        if "run.sqlite" in str(path) and kwargs.get("timeout", 5):
            if local.walking or any(db.locked and db.in_transaction for db in list(local.connections)):
                violations.append("".join(traceback.format_stack(limit=10)))
        kwargs.setdefault("factory", Connection)
        db = opened(path, *args, **kwargs)
        if isinstance(db, Connection):
            db.owner = local.connections
            local.connections.add(db)
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    return violations


def test_every_project_page_during_commits(plant, monkeypatch):  # noqa: F811
    part = plant.odd
    project = part.project
    directory = store.v2_dir(project)
    root = directory / "inspections" / part.watch.rsplit("/", 1)[1]
    line = "a" * 32
    line_record(project, project["id"], line, "재검", 0)
    _prepare(root)
    bounds = plant.client.get(part.base + "/operation-day").raise_for_status().json()
    queries = {key: {k: bounds[k] for k in ("start", "end")} for key in ("decision-summary", "review-pace")}
    queries.update({"operation-trends": {"days": 7}, "decision-search": {"q": "part"},
                    "raise": {"percent": 100}, "drift": {"days": 30}})
    violations = _guard(monkeypatch)
    stopped = threading.Event()
    first = threading.Event()

    def write():
        count = 0
        with inspection.connection(root) as db:
            while not stopped.is_set():
                _change(db, root)
                db.commit()
                count += 1
                first.set()
        return count

    def add():
        for i in range(1, 80):
            (plant.place / "cam1" / f"new{i}.png").write_bytes(shade(70 + i))
            if stopped.wait(.1):
                break

    def watch():
        while not stopped.is_set():
            drift_watch.tick(directory, force=True)
            drift_watch.window(directory, "model", None)
            notice_follow.follow(directory)
            live_copies.retry_waiting(project)

    params = dict(project_id=project["id"], jid=root.name, pid=1, model_id="model", decision_id=line,
                  job_id="model", run_id="model", col=0, row=0, bx=0, by=0, x=0, y=0, level=0,
                  format="coco", rendition="preview")
    pages = sorted({path for method, path in http_routes(plant.app.state.core.routes)
                    if method == "GET" and path.startswith("/api/v2/") and "{project_id}" in path})
    assert len(pages) >= 85
    samples = []
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(fn) for fn in (write, add, watch)]
        try:
            assert first.wait(5)
            for template in pages:
                url = re.sub(r"{([^}]+)}", lambda m: str(params.get(m[1], "1")), template)
                start = time.monotonic()
                response = plant.client.get(url, params=queries.get(template.rsplit("/", 1)[1]))
                samples.append((time.monotonic() - start, template, response.status_code))
        finally:
            stopped.set()
    writes, _, _ = (job.result() for job in jobs)
    print("GET", len(samples), "writes", writes, "max", max(samples), "load", os.getloadavg()[0])
    print("missing", [(path, status) for _, path, status in samples if status >= 400])
    assert not violations, violations[:3]
    assert writes > 1
    assert not [sample for sample in samples if sample[0] >= 2 or sample[2] >= 500]
