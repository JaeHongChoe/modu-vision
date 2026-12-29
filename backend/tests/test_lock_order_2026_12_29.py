"""A reader of the ledger must never wait for the first file of a two-file commit."""
import json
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
    carried, decision_records, drift_watch, held_now, inspection, inspection_evidence, live_copies, notice_follow,
    pass_stops, read_form, record_recovery, store, verdicts,
)
from backend.tests.test_assistant_cards_match_writes_2026_12_22 import line_record
from backend.tests.test_crosscheck_paths import shade
from backend.tests.test_crosscheck_verdict import held_pass, stand_in, stored_evaluation_pass  # noqa: F401
from backend.tests.test_one_project_stops_no_start_2026_12_23 import Plant
from backend.tests.test_team_server import http_routes, login, team  # noqa: F401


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
    "mode", "original", "marks", "receipt", "adopt", "document", "snapshot", "started", "source",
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

    if reader == "other_name":
        # The decision handler hands its ledger to name_words. Supply the conflict and
        # the other inspection's word, but leave the resolution of its name to the product.
        own = "c" * 32
        with decision_records.connection(directory) as book:
            book.executemany("insert into mes.decisions(id,body) values(?, '{}')", [(own + "-1",), (run + "-1",)])
        monkeypatch.setattr(store, "metadata", lambda project: ({}, None))
        monkeypatch.setattr(inspection_evidence, "read", lambda *_: dict(pixels="photo"))
        monkeypatch.setattr(carried, "standing", lambda *a, **kw: dict(row=dict(run=run, pid=1)))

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
        elif reader == "source":
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                carried.source_facts(project, dict(run=run, pid=1), None, ledger)
            answer = None
        elif reader == "snapshot":
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                live_copies._digests(root, 1)
            answer = None
        elif reader == "started":
            answer = live_copies._started(root)
        elif reader == "other_name":
            item = dict(id=1, reasonCode=verdicts.CONFLICT)
            held_now.name_words(ledger, project, own, [item], None, ledger=ledger)
            answer = item["rejectElsewhere"]["runDisplayName"]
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
                          receipt=None, adopt=None, document=True, snapshot=None, started=None, source=None, other_name=None)[reader]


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
        # The older writer is still connected. A new reservation supersedes it,
        # even in the upgrade and comparison paths that do not update the change mark.
        with inspection.connection(root) as newer:
            decision_records.attach(newer, tmp_path)
            decision_records.reserve_run(newer, root)
            newer.execute("update main.counter set i=i+1")
            newer.execute("pragma main.cache_size=1")
            newer.execute("create table spill(bytes)")
            newer.execute("insert into spill values(zeroblob(200000))")
            with closing(sqlite3.connect(root / "run.sqlite", timeout=0)) as reader:
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    reader.execute("select * from counter")
            decision_records.restore_sorting(item, tmp_path, {})
            assert not item.get("sorting")


def _guard(monkeypatch):
    """Keep the caller's ledger visible across helper calls. A connection alone is no lock:
    look for a transaction which read mes, or a loop still stepping through its cursor."""
    local = threading.local()
    opened = sqlite3.connect
    violations = []

    class Cursor(sqlite3.Cursor):
        def __next__(self):
            try:
                return super().__next__()
            except StopIteration:
                local.walking.discard(self)
                raise

        def fetchall(self):
            result = super().fetchall()
            local.walking.discard(self)
            return result

        def fetchone(self):
            result = super().fetchone()
            if result is None:
                local.walking.discard(self)
            return result

        def close(self):
            local.walking.discard(self)
            super().close()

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
            ledger = self.attached and "mes." in query
            if ledger and cursor.description:
                local.walking.add(cursor)
            self.locked = self.in_transaction and (self.locked or ledger or
                                                    self.attached and query.startswith("begin immediate"))
            return cursor

        def close(self):
            self.owner.discard(self)
            super().close()

    class Reading(read_form.Reading, Connection):
        pass

    def connect(path, *args, **kwargs):
        if not hasattr(local, "connections"):
            local.connections = weakref.WeakSet()
            local.walking = weakref.WeakSet()
        if "run.sqlite" in str(path) and kwargs.get("timeout", 5):
            if any(c.connection in local.connections for c in list(local.walking)) or any(
                    db.locked and db.in_transaction for db in list(local.connections)):
                violations.append("".join(traceback.format_stack(limit=10)))
        if kwargs.setdefault("factory", Connection) is read_form.Reading:
            kwargs["factory"] = Reading
        db = opened(path, *args, **kwargs)
        if isinstance(db, Connection):
            db.owner = local.connections
            local.connections.add(db)
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    return violations


def test_guard_finds_both_a_cursor_and_a_callers_transaction(tmp_path, monkeypatch):
    root = tmp_path / "inspections" / ("d" * 32)
    root.mkdir(parents=True)
    _prepare(root)
    violations = _guard(monkeypatch)
    for open_ledger in (decision_records.connection, decision_records.preview_connection):
        with open_ledger(tmp_path) as db:
            cursor = db.execute("select * from mes.counter")
            next(cursor)
            with closing(sqlite3.connect(root / "run.sqlite")):
                pass
            cursor.close()
            db.execute("begin")
            db.execute("select * from mes.counter").fetchall()
            with closing(sqlite3.connect(root / "run.sqlite")):
                pass
            db.rollback()
            with closing(sqlite3.connect(root / "run.sqlite")):
                pass
    assert len(violations) == 4
    assert all("test_guard_finds_both" in stack for stack in violations)


@pytest.fixture
def factory(team, tmp_path_factory, monkeypatch, caplog):  # noqa: F811
    app, client = team
    place = tmp_path_factory.mktemp("folders")
    for name in ("cam1", "out"):
        (place / name).mkdir()
    config = place / "folders.json"
    config.write_text(json.dumps({"input": {"cam1": str(place / "cam1")},
                                  "output": {"sorted": str(place / "out")}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", os.pathsep.join(str(place / name) for name in ("cam1", "out")))
    stand_in(monkeypatch, held_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
    with client:
        client.headers.update(login(client, "admin"))
        plant = Plant(client, app, place, caplog)
        yield plant, plant.add("Factory", 1, monkeypatch)


def test_every_project_page_during_commits(factory, monkeypatch):
    plant, part = factory
    project = part.project
    directory = store.v2_dir(project)
    root = directory / "inspections" / part.watch.rsplit("/", 1)[1]
    line = "a" * 32
    line_record(project, project["id"], line, "재검", 0)
    _prepare(root)
    bounds = plant.client.get(part.base + "/operation-day").raise_for_status().json()
    queries = {key: {k: bounds[k] for k in ("start", "end")} for key in ("decision-summary", "review-pace")}
    queries.update({"operation-trends": {"days": 7}, "decision-search": {"q": "part"},
                    "review/settings/raise": {"percent": 100}, "inspection-folders/photos": {"folder": "cam1"}, "drift": {"days": 30}})
    violations = _guard(monkeypatch)
    stopped = threading.Event()
    first = threading.Event()

    def write():
        count = 0
        # Stage the next copy and make its rename durable, then record it in both files.
        # No pause or change of journal or synchronous settings between commits.
        staged = plant.place / "next"
        folder = os.open(plant.place, os.O_RDONLY)
        try:
            while not stopped.is_set() and time.monotonic() - began < 40:
                with staged.open("wb") as stream:
                    stream.write(shade(count % 256))
                    stream.flush()
                    os.fsync(stream.fileno())
                staged.replace(plant.place / "copy")
                os.fsync(folder)
                with inspection.connection(root) as db, store.project_lock(project):
                    _change(db, root)
                    db.commit()
                count += 1
                first.set()
        finally:
            os.close(folder)
        return count

    def add():
        for i in range(1, 80):
            (plant.place / "cam1" / f"new{i}.png").write_bytes(shade(70 + i))
            if stopped.wait(1):
                break

    def watch():
        rounds = 0
        while not stopped.is_set():
            drift_watch.tick(directory, force=True)
            drift_watch.window(directory, "model", None)
            notice_follow.follow(directory)
            live_copies.retry_waiting(project)
            rounds += 1
            stopped.wait(.25)
        return rounds

    params = dict(project_id=project["id"], jid=root.name, pid=1, model_id="model", decision_id=line,
                  job_id="model", run_id="model", col=0, row=0, bx=0, by=0, x=0, y=0, level=0,
                  format="coco", rendition="preview")
    pages = sorted({path for method, path in http_routes(plant.app.state.core.routes)
                    if method == "GET" and path.startswith("/api/v2/") and "{project_id}" in path})
    assert len(pages) >= 132
    samples = []
    began = time.monotonic()
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(fn) for fn in (write, add, watch)]
        try:
            assert first.wait(5)
            for template in pages:
                if time.monotonic() - began >= 40:
                    break
                url = re.sub(r"{([^}]+)}", lambda m: str(params.get(m[1], "1")), template)
                start = time.monotonic()
                response = plant.client.get(url, params=queries.get(template.split("{project_id}/")[-1]))
                samples.append((time.monotonic() - start, template, response.status_code))
        finally:
            stopped.set()
    print("GET", len(samples), "max", max(samples), "load", os.getloadavg()[0], "503",
          sum(status == 503 for _, _, status in samples), flush=True)
    print("slow", [s for s in samples if s[0] >= .5], "4xx", sum(400 <= status < 500 for _, _, status in samples))
    writes, _, rounds = (job.result() for job in jobs)
    print("writes", writes, "rounds", rounds, "violations", violations[:2], flush=True)
    assert not violations, violations[:3]
    assert len(samples) == len(pages), max(samples)
    assert writes > 1 and rounds >= 1
    # This project has no masks or overlays. Those routes report 501 by design.
    assert not [s for s in samples if s[0] >= 2 or (s[2] >= 500 and s[2] != 501)]
