"""Decision indexes after a real service start, without a visit to operation or search."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from threading import Barrier, Event, current_thread
from time import monotonic
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, operation_trends as trends, store, unstarted
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_v2_operation_trends import line as record


def wait_for(condition):
    until = monotonic() + 10
    tick = Event()
    while not condition():
        assert monotonic() < until, "index did not advance"
        tick.wait(.02)


def progress(directory):
    with decision_records.connection(directory) as db:
        return db.execute("select last, done from mes.trend_ready where id=?", (trends.FILL_REVISION,)).fetchone()


@pytest.mark.usefixtures("opened_release")
def test_recheck_after_start_without_search(reviewers, line):
    api, _, base, project = reviewers
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.policy','bad') where id='line-pass'")
    assert not progress(directory)
    with api:
        workers = list(api.app.state.core.state.inspection_threads)
        assert any(t.name == "DecisionIndexFill" for t in workers)
        wait_for(lambda: (progress(directory) or (0, 0))[1])
        items = api.get(base + "/review").raise_for_status().json()["items"]
        assert "line/line-pass" in [row["id"] for row in items]
    assert not any(t.name == "DecisionIndexFill" and t.is_alive() for t in workers)


def seed(directory, n):
    with decision_records.connection(directory) as db:
        for i in range(n):
            item = record(str(i), "불합격" if i % 2 else "재검", regions=[dict(cls="scratch")])
            db.execute("insert into mes.decisions values(?,?,?)", (str(i), item["time"], json.dumps(item)))


def project(root, name, n):
    folder = root / name
    directory = folder / "v2"
    directory.mkdir(parents=True)
    (folder / "project.json").write_text(json.dumps(dict(id=name, task="classification")), encoding="utf-8")
    (directory / "state.json").write_text("{}", encoding="utf-8")
    seed(directory, n)
    return directory


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(trends, "FILL_CHUNK", 2)
    monkeypatch.setattr(trends, "RESCAN_SECONDS", .04)
    monkeypatch.setattr(trends, "FILL_PAUSE", .01)


@contextmanager
def filling(root):
    state = SimpleNamespace(project_dir=root, inspection_shutdown=Event())
    worker = trends.start_filling(SimpleNamespace(state=state))
    try:
        assert worker in state.inspection_threads
        yield state.inspection_shutdown
    finally:
        state.inspection_shutdown.set()
        worker.join(10)
        assert not worker.is_alive()


def test_stop_inside_step_and_resume_after_last_row(tmp_path, small, monkeypatch):
    directory = project(tmp_path, "resume", 5)
    reconcile = trends._reconcile
    seen = []
    entered = Event()

    def hold(db, key, item):
        seen.append(key)
        if not entered.is_set():
            entered.set()
            assert release.wait(10)
        reconcile(db, key, item)

    monkeypatch.setattr(trends, "_reconcile", hold)
    release = Event()
    with filling(tmp_path) as stop:
        assert entered.wait(10)
        stop.set()
        release.set()
    assert progress(directory) == (2, 0)
    with filling(tmp_path):
        wait_for(lambda: progress(directory) == (5, 1))
    assert seen == list("01234")


def test_rounds_finished_ledgers_and_late_arrival(tmp_path, small, monkeypatch):
    big = project(tmp_path, "a", 9)
    little = project(tmp_path, "b", 1)
    attach = decision_records.attach
    turns = []

    def count(db, directory):
        if current_thread().name == "DecisionIndexFill":
            turns.append(directory)
        attach(db, directory)

    monkeypatch.setattr(decision_records, "attach", count)
    with filling(tmp_path):
        wait_for(lambda: progress(big) == (9, 1))
        assert turns[:3] == [big, little, big]
        assert progress(little) == (1, 1)
        late = project(tmp_path, ".restore", 3)
        late.parent.rename(tmp_path / "c")
        wait_for(lambda: progress(tmp_path / "c/v2") == (3, 1))
        assert turns.count(little) == 1 and turns.count(big) == 5


def test_damage_logged_once_retried_and_other_project_finishes(tmp_path, small, monkeypatch, caplog):
    damaged = project(tmp_path, "bad", 1)
    healthy = project(tmp_path, "good", 3)
    file = damaged / decision_records.FILE
    saved = file.read_bytes()
    file.write_bytes(b"broken ledger")
    attempts = []
    attach = decision_records.attach

    def count(db, directory):
        if directory == damaged and current_thread().name == "DecisionIndexFill":
            attempts.append(monotonic())
        attach(db, directory)

    monkeypatch.setattr(decision_records, "attach", count)
    with filling(tmp_path):
        wait_for(lambda: len(attempts) >= 3 and progress(healthy) == (3, 1))
        assert attempts[2] - attempts[1] >= 2 * trends.RESCAN_SECONDS
        assert caplog.text.count("Could not index decisions") == 1
        file.write_bytes(saved)
        wait_for(lambda: len(attempts) >= 4 and progress(damaged) == (1, 1))


def test_skips_links_hidden_invalid_held_and_busy_projects(tmp_path, small, monkeypatch):
    root = tmp_path / "projects"
    external = project(tmp_path, "external", 1)
    hidden = project(root, ".deleted-a", 1)
    invalid = project(root, "invalid", 1)
    (invalid.parent / "project.json").unlink()
    held = project(root, "held", 1)
    busy = project(root, "busy", 1)
    monkeypatch.setattr(unstarted, "held", lambda path: path == held.parent)
    (root / "linked").symlink_to(external.parent, target_is_directory=True)
    linked = project(root, "ledger", 1) / decision_records.FILE
    linked.unlink()
    linked.symlink_to(external / decision_records.FILE)
    good = project(root, "valid", 5)
    with store.project_lock(dict(project_dir=busy.parent)), filling(root):
        wait_for(lambda: progress(good) == (5, 1))
        assert all(progress(d) is None for d in (external, hidden, invalid, held, busy))


def test_delete_between_chunks_and_create_after_start(server, small, monkeypatch):
    app, api = server
    root = app.state.project_dir
    first, deleted = Event(), Event()
    step = trends._fill_step

    def after_step(folder, stop, finished):
        result = step(folder, stop, finished)
        if result is False and not first.is_set():
            first.set()
            assert deleted.wait(10)
        return result

    monkeypatch.setattr(trends, "_fill_step", after_step)
    with filling(root):
        pid = create(api)
        folder = next(root.glob("*-" + pid))
        with store.project_lock(dict(project_dir=folder)):
            seed(folder / "v2", 7)
        assert first.wait(10)
        try:
            assert progress(folder / "v2") == (2, 0)
            api.delete("/api/v2/projects/" + pid).raise_for_status()
        finally:
            deleted.set()
        other = next(root.glob("*-" + create(api))) / "v2"
        with store.project_lock(dict(project_dir=other.parent)):
            seed(other, 3)
        wait_for(lambda: progress(other) == (3, 1))
        assert not folder.exists()


def test_concurrent_page_matches_fresh_index(server, small, monkeypatch, tmp_path):
    app, api = server
    pid = create(api)
    directory = next(app.state.project_dir.glob("*-" + pid)) / "v2"
    target = directory
    seed(directory, 17)
    barrier, waiting, passed = Barrier(2), Event(), Event()
    prepare = trends.prepare

    def together(db, budget=None, *, directory=None):
        if directory == target and not passed.is_set():
            waiting.set()
            barrier.wait(10)
            passed.set()
        return prepare(db, budget, directory=directory)

    monkeypatch.setattr(trends, "prepare", together)
    # Let the page finish its own project admission before the worker takes the deletion lock.
    # Both callers then enter prepare together, using separate connections to the same ledger.
    with ThreadPoolExecutor(max_workers=1) as pool:
        page = pool.submit(api.get, f"/api/v2/projects/{pid}/operation-trends?days=1")
        assert waiting.wait(10)
        with filling(app.state.project_dir):
            page.result(timeout=15).raise_for_status()
            wait_for(lambda: progress(directory) == (17, 1))

    def snapshot(db):
        return {table: sorted(db.execute("select * from mes." + table)) for table in
                ("trend_facts", "trend_totals", "trend_types", "trend_run_reviews", "trend_line_reviews")}

    with decision_records.connection(directory) as db, decision_records.connection(tmp_path) as fresh:
        fresh.executemany("insert into mes.decisions values(?,?,?)", db.execute("select * from mes.decisions"))
        fresh.commit()
        assert prepare(fresh) is None
        assert snapshot(db) == snapshot(fresh)


def test_locked_ledger_yields_and_recovers(tmp_path, small, caplog):
    locked = project(tmp_path, "a", 3)
    other = project(tmp_path, "b", 3)
    with decision_records.connection(locked) as holder:
        holder.execute("begin exclusive")
        with filling(tmp_path):
            wait_for(lambda: progress(other) == (3, 1))
            assert "Could not index decisions" in caplog.text
            holder.rollback()
            wait_for(lambda: progress(locked) == (3, 1))
