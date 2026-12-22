"""Third independent security review, part A (docs/rebuild/review-security-third-2026-12-22.md).

Every test here reproduces one finding and is expected to fail until it is fixed. ``Unsafe`` is raised only by the
last statement of a test, which states the safe behaviour: a broken setup is a real failure, not an expected one.
"""
import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import time
import tracemalloc

import pytest

from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload
from backend.tests.test_assistant_product_journeys import start_journey
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

FOLDERS = "/api/v2/server/inspection-folders"


class Unsafe(AssertionError):
    """The product did the unsafe thing. Nothing else may satisfy the expected failure."""


def finding(name):
    return pytest.mark.xfail(strict=True, raises=Unsafe, reason=name)


def require(condition, evidence):
    if not condition:
        raise Unsafe(evidence)


def audit(app, query, *values):
    path = Path(app.state.core.state.project_dir).resolve().parent / "inspection-folders.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute(query, values).fetchall()


@pytest.fixture
def listed(team):  # noqa: F811
    """A team server whose folder registry exists and holds one management record."""
    from types import SimpleNamespace

    from backend.api.v2 import inspection_folders

    app, client = team
    request = SimpleNamespace(app=app.state.core)
    with inspection_folders.registry(request) as db:
        inspection_folders.audit(db, "admin", "allow_root", "r1", current={"path": "/folder"})
    assert audit(app, "select count(*) from audit where event='allow_root'") == [(1,)]
    return app, client


@finding("S3-1")
def test_a_request_without_a_session_does_not_write_the_folder_audit(listed):
    app, client = listed
    for i in range(20):
        reply = client.delete(f"{FOLDERS}/roots/{i:032x}")
        assert reply.status_code == 401, reply.text
    rows, = audit(app, "select count(*) from audit where actor='anonymous'")[0]
    require(rows <= 1, f"{rows} audit rows were written by 20 requests without a session")


@finding("S3-1")
def test_requests_without_a_session_cannot_push_out_who_allowed_a_folder(listed):
    app, client = listed
    # The state after 99,999 refused requests, without sending them.
    audit(app, "insert into audit(rowid,at,actor,event) select max(rowid)+99999,0,'anonymous','refused' from audit")
    assert audit(app, "select count(*) from audit where event='allow_root'") == [(1,)]
    assert client.delete(f"{FOLDERS}/roots/{0:032x}").status_code == 401
    kept, = audit(app, "select count(*) from audit where event='allow_root'")[0]
    require(kept == 1, "one request without a session removed the record of who allowed a server folder")


@finding("S3-2")
def test_a_label_file_cannot_expand_far_beyond_its_size_in_memory(server):  # noqa: F811
    _, api = server
    project = create(api, "이름표 확장", "detection")
    filler, repeats = 256 * 1024, 80
    raw = (b'<!DOCTYPE annotations [<!ENTITY a "' + b"x" * filler + b'">]><annotations><version>'
           + b"&a;" * repeats + b"</version></annotations>")
    tracemalloc.start()
    try:
        reply = upload(api, project, [("part.png", png(dot=1)), ("part.xml", raw)], format="voc", reviewed=False)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert reply.status_code == 422, reply.text   # refused in the end, after it was expanded
    require(peak < 20 * len(raw), f"{len(raw):,} bytes of labels took {peak:,} bytes of memory")


def test_one_assistant_message_does_not_hold_the_server_loop(session, monkeypatch):  # noqa: F811
    """The operator's own words are matched on the event loop that also answers the line and every other person."""
    from backend.assistant import project_creation

    _, client = session
    original, seen = project_creation.prepare, []

    def measured(body, words):
        started = time.thread_time()
        try:
            return original(body, words)
        finally:
            seen.append((time.thread_time() - started, asyncio.get_running_loop().is_running()))

    monkeypatch.setattr(project_creation, "prepare", measured)

    def cost(spaces):
        seen.clear()
        rid, _ = start_journey(session, "기본 역할" + " " * spaces + "x 프로젝트를 만드십시오.", [
            ("create_project", {"body": {"name": "긴 요청", "teamDefaultRole": "inspector"}}),
            ("final", {"text": "끝냈습니다."})])
        assert wait(client, rid, "approval", "done", "failed")["state"] == "approval"
        assert client.post(f"/api/v2/assistant/runs/{rid}/cancel", json={}).status_code < 500
        assert seen and all(on_loop for _, on_loop in seen)
        return min(elapsed for elapsed, _ in seen)

    short, long = cost(950), cost(3800)
    # Four times the text may cost about four times the time. It costs about sixteen times.
    require(long < 8 * short + 0.05, f"950 spaces {short:.3f} s, 3,800 spaces {long:.3f} s on the event loop")
