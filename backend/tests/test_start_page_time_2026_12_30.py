"""Work done while reading the two lists of the first page."""
import builtins
from collections import Counter
from contextvars import ContextVar
import io
import os
from pathlib import Path
import sqlite3

import pytest

from backend.api.v2 import copy_records, photo_pages, record_wait, store
from backend.tests.test_api_v2 import create
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401


def meter(monkeypatch):
    active = ContextVar("request_cost", default=None)

    def count(module, name, key):
        original = getattr(module, name)

        def counted(*args, **kwargs):
            cost = active.get()
            if cost is not None:
                cost[key] += 1
            result = original(*args, **kwargs)
            if key == "connect" and cost is not None:
                def statement(sql):
                    cost["sql"] += 1
                    if " from reports" in sql.lower():
                        cost["reports"] += 1
                result.set_trace_callback(statement)
            return result
        monkeypatch.setattr(module, name, counted)

    count(sqlite3, "connect", "connect")
    for name in ("stat", "lstat"):
        count(os, name, "stat")
    for module in (io, builtins, os):
        count(module, "open", "open")

    def request(api, route, n):
        cost = Counter()
        token = active.set(cost)
        try:
            response = api.get("/api/v2/" + route, params={"limit": n})
        finally:
            active.reset(token)
        data = response.raise_for_status().json()
        assert len(data["items"]) == n and not data["stoppedProjects"], (len(data["items"]), data["stoppedProjects"][:2])
        key = "id" if route == "projects" else "projectId"
        assert len({item[key] for item in data["items"]}) == n
        if route == "home":
            assert cost["reports"] == 1, cost
            assert sum(item["awaitingReviewCount"] for item in data["items"]) == n // 10
        assert min(cost[name] for name in ("connect", "stat", "sql", "open")) > 0
        return cost
    return request


def test_work_for_two_sizes_of_the_first_page(team, monkeypatch):  # noqa: F811
    """Keep the same mix, including a real result waiting in each tenth project. Count only this GET."""
    app, api = team
    stand_in(monkeypatch, held_pass)
    read = meter(monkeypatch)
    measured = {}
    with api:
        api.headers.update(login(api, "admin"))
        data = Path(app.state.core.state.project_dir).parent
        (data / "inspection-folders.sqlite").touch(exist_ok=True)
        for n in (30, 60):
            # One report per output folder. Reading all of them for each project used to visit n squared rows.
            with copy_records.connection(data) as db, db:
                db.executemany("insert into reports values (?, ?, ?, ?)",
                               [(str(i), str(i), str(i), "{}") for i in range(n - 30, n)])
            for i in range(n - 30, n):
                if i % 10:
                    create(api, str(i))
                else:
                    _, base, _ = goodbad(app.state.core, api, str(i))
                    assert terminal(api, upload(api, base, ["part.png"]))["processed"] == 1
            for route in ("home", "projects"):
                # Finish any first-time comparison. Force the directory scan in the counted request too.
                read(api, route, n)
                app.state.core.state.context_registry._v2_directories_indexed = False
                measured[route, n] = read(api, route, n)

    # Path.resolve checks each parent on some systems. The bound must allow for the depth of the test folder.
    depth = len(Path(app.state.core.state.project_dir).parts)
    for route, sql, connections, stats, maximum in (
        ("home", 45, 3, 100 + 10 * depth, 180),
        ("projects", 22, 2, 42 + 6 * depth, 125),
    ):
        small, large = (measured[route, n] for n in (30, 60))
        for key, per_project in dict(sql=sql, connect=connections, stat=stats, open=5).items():
            assert large[key] - small[key] <= 30 * per_project + 10, (key, measured)
        assert max(small["connect"], large["connect"]) < maximum, measured


def test_a_card_keeps_only_an_idle_handle(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    with photo_pages.connection(project):
        pass
    waits = iter((1, .5, .25, 0))
    monkeypatch.setattr(record_wait, "seconds", lambda *_: next(waits))
    with photo_pages.card(project):
        with photo_pages.connection(project) as first:
            first.execute("begin")
            assert first.execute("pragma busy_timeout").fetchone() == (1000,)
        with photo_pages.connection(project) as again:
            assert again is first and not again.in_transaction
            assert again.execute("pragma busy_timeout").fetchone() == (500,)
            with photo_pages.connection(project) as nested:
                assert nested is not again
        with photo_pages.connection(project) as last:
            assert last.execute("pragma busy_timeout").fetchone() == (0,)
    for handle in (first, nested, last):
        with pytest.raises(sqlite3.ProgrammingError):
            handle.execute("select 1")


@pytest.mark.skipif(os.name == "nt", reason="open SQLite files cannot be replaced on Windows")
def test_a_replaced_catalogue_is_read_anew_even_inside_one_card(tmp_path):
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    with photo_pages.connection(project):
        pass
    with photo_pages.card(project):
        assert store.metadata(project)[0].get("teamDefaultRole") == "viewer"
        path = store.v2_dir(project) / "catalog.sqlite"
        other = path.with_suffix(".other")
        other.write_bytes(b"unreadable catalogue")
        other.replace(path)
        with pytest.raises(sqlite3.DatabaseError):
            store.metadata(project)


def test_storage_keeps_no_failed_reading_or_project_local_warning(tmp_path, monkeypatch):
    from backend.api.v2 import operations_status

    first, second = (store.ListedProject({}, tmp_path / name) for name in ("first", "second"))
    first.storage = second.storage = {}
    pending = [dict(name="sorted", output="sorted", count=2, total=3)]
    replies = iter([OSError(), pending, []])

    def reports(root):
        assert root == tmp_path
        reply = next(replies)
        if isinstance(reply, OSError):
            raise reply
        return reply

    monkeypatch.setattr(copy_records, "open_questions", reports)
    read = operations_status._installation_storage
    with pytest.raises(OSError):
        read(first, tmp_path, 10)
    issues, _, questions = read(first, tmp_path, 10)
    assert "copies_confirm" in issues and questions == pending
    issues.append("designation_removed")
    issues, _, questions = read(second, tmp_path, 10)
    assert "designation_removed" not in issues and questions == pending
    first.storage = {}  # a new traversal
    issues, _, questions = read(first, tmp_path, 10)
    assert "copies_confirm" not in issues and questions == []
