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
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    carried, decision_records, drift_watch, held_now, inspection, inspection_evidence, live_copies, notice_follow,
    pass_stops, read_form, record_recovery, record_wait, report_tables, store, verdicts,
)
from backend.tests.test_assistant_cards_match_writes_2026_12_22 import line_record
from backend.tests.test_crosscheck_paths import shade
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_carried_decisions import photo
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    decide, goodbad, held_pass, stand_in, stored_evaluation_pass, terminal, upload,
)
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


def _guard(monkeypatch, waits=None):
    """Keep the caller's ledger visible across helper calls. A connection alone is no lock:
    look for a transaction which read mes, or a loop still stepping through its cursor."""
    local = threading.local()
    opened = sqlite3.connect
    violations = []
    caller = threading.get_ident()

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
            # Count time blocked in SQLite, including each short busy retry. The caller
            # makes the reports directly. HTTP readers carry the GET context across threads.
            # Exclude the writer, maintenance, and time building or transporting the response.
            reading = waits is not None and (threading.get_ident() == caller or record_wait._current.get() is not None)
            if reading:
                began, cpu = time.monotonic(), time.thread_time()
            try:
                cursor = self.cursor(Cursor).execute(sql, *args, **kwargs)
            finally:
                if reading:
                    waits.append(max(0, (time.monotonic() - began) - (time.thread_time() - cpu)))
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

    class Writing(record_wait.Ledger, Connection):
        pass

    def connect(path, *args, **kwargs):
        if not hasattr(local, "connections"):
            local.connections = weakref.WeakSet()
            local.walking = weakref.WeakSet()
        if "run.sqlite" in str(path) and kwargs.get("timeout", 5):
            if any(c.connection in local.connections for c in list(local.walking)) or any(
                    db.locked and db.in_transaction for db in list(local.connections)):
                violations.append("".join(traceback.format_stack(limit=10)))
        factory = kwargs.get("factory", Connection)
        kwargs["factory"] = {read_form.Reading: Reading, record_wait.Ledger: Writing}.get(factory, factory)
        db = opened(path, *args, **kwargs)
        if isinstance(db, Connection):
            db.inspection = "run.sqlite" in str(path)
            db.owner = local.connections
            local.connections.add(db)
        return db

    # Both reading() and connection() go through attach() on the first opening that
    # could upgrade the ledger. A read-only preview cannot take that write lock.
    attach = decision_records.attach

    def attaching(db, directory):
        if record_wait._current.get() and any(
                other.inspection and other.in_transaction for other in list(getattr(local, "connections", ()))):
            violations.append("Opening ledger under inspection transaction\n" + "".join(traceback.format_stack(limit=12)))
        return attach(db, directory)

    monkeypatch.setattr(decision_records, "attach", attaching)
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
    with record_wait.reading(dict(path="/api/v2/projects/p/inspections")), inspection.connection(root) as run:
        run.execute("begin")
        for opener in (decision_records.connection, decision_records.reading):
            with opener(tmp_path):
                pass
        decision_records.attach(run, tmp_path)
        run.rollback()
        with decision_records.connection(tmp_path):
            pass
        with decision_records.beside_inspection(tmp_path) as book:
            run.execute("begin")
            with decision_records.connection(tmp_path) as nested:
                assert nested is book
            run.rollback()
        with decision_records.connection(tmp_path) as fresh:
            assert fresh is not book
    assert len(violations) == 7
    assert all("test_guard_finds_both" in stack for stack in violations)


def test_all_of_schema_is_read_only_on_reopening_a_complete_ledger(tmp_path, monkeypatch):
    # No route, server startup or background task can warm the cache for this test.
    with decision_records.connection(tmp_path) as db:
        assert decision_records.complete(db)
    decision_records.forget(tmp_path)
    called, schema = [], decision_records._schema

    def checked(db):
        called.append(True)
        schema(db)

    monkeypatch.setattr(decision_records, "_schema", checked)
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as writer:
        writer.execute("begin immediate")
        with closing(sqlite3.connect(":memory:", timeout=0)) as db:
            decision_records.attach(db, tmp_path)
            assert not db.in_transaction and db.total_changes == 0
        assert called == [True]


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


def _copies(plant, project, root, stopped, first, began):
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
    waits, blocked = [], []
    violations = _guard(monkeypatch, waits)
    stopped = threading.Event()
    first = threading.Event()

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
        jobs = [pool.submit(_copies, plant, project, root, stopped, first, began), pool.submit(add), pool.submit(watch)]
        try:
            assert first.wait(5)
            for template in pages:
                if time.monotonic() - began >= 40:
                    break
                url = re.sub(r"{([^}]+)}", lambda m: str(params.get(m[1], "1")), template)
                waits.clear()
                start = time.monotonic()
                response = plant.client.get(url, params=queries.get(template.split("{project_id}/")[-1]))
                samples.append((time.monotonic() - start, template, response.status_code))
                if waits:  # some paths refuse the request before opening a database
                    blocked.append((sum(waits), template))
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
    assert not [s for s in samples if s[2] >= 500 and s[2] != 501]
    # As in the 33 reads below, budget the reader's SQLite blocking per request.
    # Keep the full elapsed times above for diagnosis, including scheduling and response delivery.
    assert blocked
    print("GETs with SQLite", len(blocked), "max SQLite wait", max(blocked), flush=True)
    assert max(blocked)[0] < 2, max(blocked)


def test_a_commit_changes_no_answer(factory, monkeypatch):
    plant, part = factory
    client, project, base = plant.client, part.project, part.base
    decide(client, part.watch, client.get(part.watch).json(), 1, "OK", 0, visibleMs=700).raise_for_status()
    assert carried.idle(30)
    directory = store.v2_dir(project)
    root = directory / "inspections" / part.watch.rsplit("/", 1)[1]
    _prepare(root)
    day = client.get(base + "/operation-day").raise_for_status().json()
    bounds = {key: day[key] for key in ("start", "end")}
    generated = datetime.now(timezone.utc)

    def read(path):
        if path.endswith("/report"):
            at = directory / "inspections" / path.split("/")[-2]
            tables = report_tables.make_inspection(SimpleNamespace(app=plant.app.state.core), project, at, generated)
            return [(t.columns, t.rows) for t in tables]
        response = client.get(path, params=bounds if path.endswith("decision-summary") else {"q": ".png"} if path.endswith("decision-search") else None)
        answer = response.raise_for_status().json()
        answer.pop("now", None)
        if answer.get("pace"):
            answer["pace"].pop("photosPerMinute", None)
        for field in ("lastLookAt", "receivedPerMinute", "finishedPerMinute"):   # of this moment, like the pace
            (answer.get("watchProgress") or {}).pop(field, None)
        return answer

    pages = [run + suffix for run in (part.watch, part.run) for suffix in ("", "/photos", "/report")]
    pages.extend(base + "/" + path for path in (
        "operation-day", "decision-summary", "decision-search", "operation-trends", "decisions"))
    before = {page: read(page) for page in pages}
    assert before[base + "/decision-summary"]["passed"] == 2
    waits, blocked = [], []
    violations = _guard(monkeypatch, waits)
    stopped, first = threading.Event(), threading.Event()
    began = time.monotonic()
    differences, durations = [], []
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(_copies, plant, project, root, stopped, first, began)
        try:
            assert first.wait(5)
            for _ in range(3):
                for page in pages:
                    waits.clear()
                    start = time.monotonic()
                    actual = read(page)
                    durations.append((time.monotonic() - start, page))
                    assert waits, page
                    blocked.append((sum(waits), page))
                    if actual != before[page]:
                        if isinstance(actual, dict):
                            fields = [k for k in actual if actual[k] != before[page].get(k)]
                        else:
                            fields = [i for i, t in enumerate(actual) if t != before[page][i]]
                        differences.append((page, fields))
        finally:
            stopped.set()
    print("reads", len(durations), "changed", len(differences), differences, "max", max(durations),
          "SQLite wait", max(blocked), "commits", job.result(), "load", os.getloadavg()[0], flush=True)
    assert not violations, violations[:2]
    assert not differences
    assert len(durations) == 33
    assert max(blocked)[0] < 2, max(blocked)


def test_a_busy_source_retries_the_photo(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "원본 재확인")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    decide(api, first, terminal(api, first), 1, "NG", 0).raise_for_status()
    calls = []
    original = carried.source_facts

    def held_once(project, row, fingerprint, ledger=None):
        calls.append(row["run"])
        if len(calls) == 1:
            path = inspection.home(project) / row["run"] / "run.sqlite"
            with closing(sqlite3.connect(path)) as other:
                other.execute("begin exclusive")
                return original(project, row, fingerprint, ledger)
        return original(project, row, fingerprint, ledger)

    monkeypatch.setattr(carried, "source_facts", held_once)
    again = upload(api, base, ["part.png"])
    assert terminal(api, again)["state"] in ("completed", "needs_review")
    item = photo(api, again)
    assert len(calls) >= 2
    assert item["decision"] == "NG" and not item.get("processingError") and not item.get("needsReview")


@pytest.mark.parametrize("released", [True, False])
def test_only_a_file_still_busy_at_the_deadline_holds_a_page(tmp_path, monkeypatch, caplog, released):
    import asyncio
    from backend.api.v2 import evaluation_jobs

    project = dict(id="p", project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    root = directory / "inspections" / ("c" * 32)
    root.mkdir(parents=True)
    _prepare(root)
    with inspection.connection(root) as db:
        db.execute("create table run(spec)")
        db.execute("insert into run values('{}')")
        db.execute("create table photos(id,result)")
    calls, given = [], []
    monkeypatch.setattr(record_wait, "READ_SECONDS", 1 if released else .025)
    another_person = sqlite3.connect   # whoever holds the file is no part of the request that the guard follows
    violations = _guard(monkeypatch)

    async def app(scope, receive, send):
        with decision_records.connection(directory) as db:
            db.execute("begin")
            db.execute("select * from mes.counter").fetchall()
            stops = pass_stops.Stops(project, {}, db)
            result = stops.inspection(root.name)
            for _ in range(1000 if not released and not calls else 1):
                original = stops._asked(lambda: stops._kept(root.name, 1))
            calls.append((result, original))
            if released:
                holder.rollback()
        await send(dict(type="http.response.start", status=200, headers=[(b"content-length", b"1")]))
        await send(dict(type="http.response.body", body=str(len(calls)).encode()))

    async def send(message):
        given.append(message)

    with closing(another_person(root / "run.sqlite")) as holder:
        holder.execute("begin exclusive")
        asyncio.run(evaluation_jobs.PageRequests(app)(dict(type="http", method="GET", path="/api/v2/projects/p/decisions"),
                                                     None, send))
    assert not violations
    assert calls[0] == (record_recovery.UNAVAILABLE, pass_stops.UNREADABLE)
    if released:
        assert calls[-1] == (None, (None, None, None))
    else:
        assert all(answer == calls[0] for answer in calls)
    assert len(given) == 2 and given[-1]["body"] == str(len(calls)).encode()
    assert not [r for r in caplog.records if r.exc_info]


def test_a_stream_runs_once_and_a_page_sends_only_the_second_reading(tmp_path):
    from starlette.responses import JSONResponse, StreamingResponse
    from starlette.testclient import TestClient
    from backend.api.v2 import evaluation_jobs

    path = tmp_path / "inspections" / "one" / "run.sqlite"
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("create table photos(id)")
    for kind in ("stream", "download", "json"):
        read, sent, ran = [], [], []

        def blocks():
            ran.append(1)
            yield b"photo"

        async def handler(scope, receive, send):
            read.append(1)
            if len(read) == 1:
                record_wait.later(path)
            response = JSONResponse({"read": len(read)}) if kind == "json" else StreamingResponse(
                blocks(), headers={"Content-Disposition": "attachment", "Content-Length": "5"} if kind == "download" else {})
            await response(scope, receive, send)

        async def outer(scope, receive, send):
            async def once(message):
                if message["type"] == "http.response.start":
                    sent.append(1)
                await send(message)
            await evaluation_jobs.PageRequests(handler)(scope, receive, once)

        answer = TestClient(outer).get("/api/v2/projects/p/decisions")
        assert sent == [1]
        if kind == "json":
            assert len(read) == 2 and answer.json() == {"read": 2}
        else:
            assert len(read) == len(ran) == 1 and answer.content == b"photo"


def test_a_file_held_for_the_entire_budget_is_not_a_pass(factory, monkeypatch, caplog):
    plant, part = factory
    run = part.run.rsplit("/", 1)[1]
    path = inspection.home(part.project) / run / "run.sqlite"
    attempts = []
    original = decision_records.decision_response

    def read(*args, **kwargs):
        attempts.append(time.monotonic())
        return original(*args, **kwargs)

    monkeypatch.setattr(decision_records, "decision_response", read)
    with closing(sqlite3.connect(path)) as holder:
        holder.execute("begin exclusive")
        began = time.monotonic()
        reply = plant.client.get(part.base + "/decisions")
        print("held GET", time.monotonic() - began, "readings", len(attempts), "load", os.getloadavg()[0], flush=True)
    assert len(attempts) == 2 and reply.status_code == 200
    item, = [item for item in reply.json()["items"] if item["decisionId"] == run + "-1"]
    assert item["verdict"] == "재검"
    assert not [r for r in caplog.records if r.name == pass_stops.__name__ and r.exc_info]


def test_first_read_keeps_the_callers_timeout(tmp_path):
    path = tmp_path / "run.sqlite"
    tried = threading.Event()

    class Reader(sqlite3.Connection):
        def execute(self, sql, *args):
            try:
                return super().execute(sql, *args)
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                    tried.set()
                raise

    def attach():
        with closing(sqlite3.connect(":memory:", factory=Reader, timeout=2)) as db:
            record_wait.first(db, "attach database ? as mes", (str(path),))
            assert db.execute("pragma busy_timeout").fetchone() == (2000,)
            assert db.execute("select * from mes.photos").fetchall() == [(1,)]

    with ThreadPoolExecutor(1) as pool, closing(sqlite3.connect(path)) as writer:
        writer.execute("create table photos(id)")
        writer.execute("begin exclusive")
        writer.execute("insert into photos values(1)")
        with closing(sqlite3.connect(path, timeout=0)) as reader:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                record_wait.first(reader, "select * from photos")
            assert reader.execute("pragma busy_timeout").fetchone() == (0,)
        job = pool.submit(attach)
        assert tried.wait(1)
        writer.commit()
        job.result()


def test_another_first_read_retries_recovery_but_not_a_stale_snapshot():
    class Reader(sqlite3.Connection):
        code = None

        def execute(self, sql, *args):
            if sql == "select 1":
                assert super().execute("pragma busy_timeout").fetchone() == (5,)
                if self.code:
                    exc = sqlite3.OperationalError("busy")
                    exc.sqlite_errorcode, self.code = self.code, None
                    raise exc
            return super().execute(sql, *args)

    with closing(sqlite3.connect(":memory:", factory=Reader, timeout=2)) as db:
        for code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_BUSY_RECOVERY, sqlite3.SQLITE_BUSY_SNAPSHOT):
            db.code = code
            if code == sqlite3.SQLITE_BUSY_SNAPSHOT:
                with pytest.raises(sqlite3.OperationalError, match="busy"):
                    record_wait.first(db, "select 1")
            else:
                assert record_wait.first(db, "select 1").fetchone() == (1,)
            assert db.execute("pragma busy_timeout").fetchone() == (2000,)


def test_held_passes_use_one_snapshot_and_leave_the_callers_transaction(tmp_path, monkeypatch):
    project = dict(id="p", project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    root = directory / "inspections" / ("c" * 32)
    root.mkdir(parents=True)
    _prepare(root)
    checked = []
    by_picture = held_now.Held._by_picture

    def during(held, db, state):
        # After asking about the watch, before asking about the picture. Even at this
        # boundary no other connection can publish newer facts than the first query saw.
        # The watch has the ledger as this connection read it, and keeps no connection for later.
        assert held.watch.stops.ledger.now == drift_watch.ledger_state(None, db)
        with closing(sqlite3.connect(directory / decision_records.FILE, timeout=0)) as writer:
            writer.execute("update counter set i=i+1")
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                writer.commit()
        checked.append(True)
        return by_picture(held, db, state)

    monkeypatch.setattr(held_now.Held, "_by_picture", during)
    assert isinstance(held_now.read(project, {}).watch.stops.ledger, drift_watch.LedgerSeen)
    with decision_records.connection(directory) as db:
        held_now.read(project, {}, ledger=db)
        assert not db.in_transaction
        db.execute("begin")
        held_now.read(project, {}, ledger=db)
        assert db.in_transaction
        db.rollback()
    assert len(checked) == 3
    with closing(sqlite3.connect(directory / decision_records.FILE, timeout=0)) as writer:
        writer.execute("begin exclusive")
