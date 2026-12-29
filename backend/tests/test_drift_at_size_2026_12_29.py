"""Work of the change watch that grows with the ledger holds nobody up: the first numbering of an earlier ledger is done by
a start or a look and never inside a request, and an inspection's photos go back to a person in bounded groups."""
import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records as ledger, drift_watch as watch, inspection, store
from backend.tests.test_crosscheck_drift_round3_2026_12_22 import line
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import passed, terminal, upload
from backend.tests.test_drift_hold_paths import stored_allowance
from backend.tests.test_review_claude_drift_2026_12_22 import by_name, records, suspected
from backend.tests.test_team_server import login, team  # noqa: F401

RUN = "a" * 32
watched_line = pytest.mark.usefixtures("real_watch", "line_passes")


def an_earlier_ledger(project):
    """The ledger as a version without the watch left it: records, and no number on any of them."""
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        for name in ("trigger if exists mes.drift_order_record", "table if exists mes.drift_order",
                     "table if exists mes.drift_note"):
            db.execute("drop " + name)
        db.execute("insert into mes.decisions values(?,?,?)", (RUN + "-1", "2026-01-01", json.dumps(dict(
            decisionId=RUN + "-1", source="run", runId=RUN, rowId=1, modelId="older", verdict="재검",
            time="2026-01-01T00:00:00+00:00"))))
    return directory


def numbered(directory):
    with ledger.connection(directory) as db:
        return bool(watch._numbered(db))


@contextmanager
def held_numbering(monkeypatch):
    """The numbering stops half way, with the ledger reserved, as it does for half a minute at a million records."""
    inside, go_on, threads = threading.Event(), threading.Event(), []

    def slow(*_):
        threads.append(threading.current_thread())
        inside.set()
        assert go_on.wait(30)
        return ""

    with monkeypatch.context() as patch:
        patch.setattr(watch, "_folder", slow)
        patch.setattr(carried, "START_WAIT_SECONDS", 1.5)
        try:
            yield inside, threads
        finally:
            go_on.set()


def in_use(reply):
    return reply.status_code == 503 and reply.json()["code"] == "record_file_in_use"


def timed(call):
    start = time.monotonic()
    return call(), time.monotonic() - start


@pytest.mark.usefixtures("opened_release")
@watched_line
def test_a_line_request_does_not_wait_for_the_first_numbering(team, monkeypatch):  # noqa: F811
    _, _, project, streams, send = line(team, monkeypatch)
    send(name="before").raise_for_status()
    directory = an_earlier_ledger(project)
    with ThreadPoolExecutor(max_workers=1) as pool, held_numbering(monkeypatch) as (inside, _):
        look = pool.submit(watch.tick, directory, force=True)
        assert inside.wait(10)
        reply, seconds = timed(send)
        assert in_use(reply), reply.text
        assert seconds < 1.4, seconds       # half a second and the request itself; a page may wait for 1.5
        assert watch.unwatched(store.metadata(project)[0], "model", streams[1])
    look.result(20)
    assert numbered(directory)
    until(lambda: send().status_code == 200)


@pytest.mark.usefixtures("opened_release")
@watched_line
def test_a_page_never_numbers_the_ledger_itself(team, monkeypatch):  # noqa: F811
    api, base, project, _, send = line(team, monkeypatch)
    send(name="before").raise_for_status()
    api.headers.update(login(api, "admin"))
    page = base + "/drift/watch"
    api.get(page).raise_for_status()
    directory = an_earlier_ledger(project)
    with held_numbering(monkeypatch) as (inside, threads):
        reply, seconds = timed(lambda: api.get(page))    # nobody numbers yet: it only has the work begun
        assert in_use(reply), reply.text
        assert inside.is_set() and 1. < seconds < 4., seconds
        reply, seconds = timed(lambda: api.get(page))    # and now somebody does
        assert in_use(reply), reply.text
        assert seconds < 4., seconds
        assert [thread.name for thread in threads] == ["DriftNumbering"]
    until(lambda: numbered(directory))
    until(lambda: api.get(page).status_code == 200)      # a ledger in use: asked again


def test_a_decision_in_its_transaction_is_told_at_once(tmp_path, monkeypatch):
    with ledger.connection(tmp_path) as db:
        db.execute("insert into mes.decisions values(?,?,?)", (RUN + "-1", "1", json.dumps(dict(source="run"))))
    with ledger.connection(tmp_path) as db:
        db.execute("begin immediate")
        start = time.monotonic()
        for write in (lambda: watch.note(db, tmp_path, "b", stream="run"),
                      lambda: watch.note_again(db, tmp_path, RUN + "-1", dict(source="run"))):
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                write()
        assert time.monotonic() - start < 1
        assert not watch._numbered(db)
        db.rollback()
    until(lambda: numbered(tmp_path))
    with ledger.connection(tmp_path) as db:
        watch.note_again(db, tmp_path, RUN + "-1", dict(source="run"))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("ended", [False, True])
def test_the_photos_of_an_inspection_go_back_in_groups(watching, monkeypatch, ended):  # noqa: F811
    api, base, project, *_ = watching
    stored_allowance(monkeypatch)
    since = watch.now_iso()
    run = upload(api, base, [f"{n}.png" for n in range(5)])
    terminal(api, run)
    assert passed(api, run) == 5
    suspected(project, since, "run")
    monkeypatch.setattr(watch, "RECALL_LINES", 2)
    groups, begin, connect = [], ledger.begin_run_write, inspection.connection

    def begun(*args, **kwargs):
        groups.append(1)
        return begin(*args, **kwargs)

    def opened(*args, **kwargs):
        if ended and len(groups) == 1:      # a manager ends the hold between the first group and the second
            with store.transaction(project) as state:
                manager = SimpleNamespace(state=SimpleNamespace(team_actor=dict(username="manager", administrator=False, id="u1")))
                assert watch.release(state, manager, "조명을 교체함", watch.hold_id(state[watch.HOLD]), None,
                                     watch.position(store.v2_dir(project)))
        return connect(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "begin_run_write", begun)
        patch.setattr(inspection, "connection", opened)
        api.post(base + "/drift/watch/recheck", json=dict(holdId="incident")).raise_for_status()
    sent = 2 if ended else 5
    assert len(groups) == (1 if ended else 3)
    assert sum(row["reasonCode"] == "drift_recheck" for row in by_name(api, run).values()) == sent
    assert passed(api, run) == 0   # what came in before the hold does not pass again when the hold ends
    assert sum((row.get("sourceDecisionChanged") or {}).get("reason") == "drift_recheck"
               or row["reasons"] == ["drift_recheck"] for row in records(project)) == sent
    with ledger.connection(store.v2_dir(project)) as db:
        assert db.execute("select sent,noted from mes.drift_recalls").fetchall() == [(sent, 1)]
    audit = [entry["photos"] for entry in store.metadata(project)[0]["accessHistory"] if entry["event"] == "drift_recheck"]
    assert audit == [sent]


@pytest.mark.parametrize("records", [0, 1])
def test_only_a_ledger_with_records_counts_as_one_that_is_being_numbered(tmp_path, monkeypatch, records):
    from datetime import datetime, timezone

    with ledger.connection(tmp_path) as db:
        if records:
            db.execute("insert into mes.decisions(id,at,body) values('one',?,?)", (
                datetime.now(timezone.utc).isoformat(), json.dumps(dict(decisionId="one", source="api", modelId="m"))))
    ordered, told = watch.ordered, []

    def during(db, directory):
        told.append(watch.numbering(directory, wait=False))
        return ordered(db, directory)

    monkeypatch.setattr(watch, "ordered", during)
    watch.number(tmp_path)
    assert told == [bool(records)] and watch.position(tmp_path) == records
