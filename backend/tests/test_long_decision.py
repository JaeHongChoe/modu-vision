"""The queue shares a commit. A caller whose write is durable need not take another turn."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from threading import Event

import pytest

from backend.api.v2 import decision_records, inspection, record_wait, store
from backend.tests.test_long_ledger_waits import blocked
from backend.tests.test_lock_order_2026_12_29 import factory, team  # noqa: F401


@pytest.mark.parametrize("mode", ["preview", "attach", "reserve"])
def test_open_or_reserve_between_commits(tmp_path, monkeypatch, mode):
    with decision_records.connection(tmp_path):
        pass
    reserve = mode == "reserve"
    with blocked(monkeypatch, tmp_path / decision_records.FILE, "begin" if reserve else "attach", reservation=reserve):
        if mode == "preview":
            with decision_records.preview_connection(tmp_path) as db:
                assert decision_records.complete(db)
        else:
            with closing(sqlite3.connect(":memory:", timeout=.2, factory=record_wait.Ledger)) as db:
                decision_records.attach(db, tmp_path)
                if reserve:
                    decision_records.reserve_run(db, tmp_path)
                    assert db.in_transaction


def test_committed_reviewer_does_not_wait_for_another_writer(factory, monkeypatch):  # noqa: F811
    _, part = factory
    project = part.project
    root = store.v2_dir(project) / "inspections" / part.watch.rsplit("/", 1)[1]
    queued = Event()

    class Queue(list):
        def append(self, value):
            super().append(value)
            queued.set()

    def save(db):
        db.execute("insert into mes.probe values(1)")
        return "stored"

    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("create table mes.probe(n)")
    monkeypatch.setitem(inspection._waiting_reviews, (root, "one"), Queue())
    with ThreadPoolExecutor(1) as pool, store.project_lock(project):
        other = pool.submit(inspection._commit_review, project, root, "one", save)
        assert queued.wait(10)
        assert inspection._commit_review(project, root, "one", save) == "stored"
        with decision_records.connection(store.v2_dir(project)) as writer:
            writer.execute("begin immediate")
            assert writer.execute("select sum(n) from mes.probe").fetchone()[0] == 2
            assert other.result(5) == "stored"


def test_queued_decision_is_not_stored_after_its_limit(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path))
    root = store.v2_dir(project) / "inspections" / "run"
    monkeypatch.setattr(inspection, "REVIEW_WAIT_SECONDS", .01)
    with ThreadPoolExecutor(1) as pool, store.project_lock(project):
        other = pool.submit(inspection._commit_review, project, root, "one", lambda _: pytest.fail("written"))
        with pytest.raises(inspection.ApiV2Error) as error:
            other.result(5)
        assert error.value.code == "decision_store_busy"
        assert (root, "one") not in inspection._waiting_reviews


def test_a_claim_lookup_cannot_refuse_a_stored_decision(monkeypatch):
    from types import SimpleNamespace

    def busy(_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(inspection.routes, "_project", lambda _: pytest.fail("admitted again"))
    monkeypatch.setattr(store, "metadata", busy)
    decision = dict(decision="NG")
    request = SimpleNamespace(state=SimpleNamespace(scoped_project={}))
    assert inspection._claim_ends(request, "run", 1, decision) is decision


def test_a_fresh_peer_rejoins_and_stores_exactly_once(factory, monkeypatch):  # noqa: F811
    _, part = factory
    project = part.project
    root = store.v2_dir(project) / "inspections" / part.watch.rsplit("/", 1)[1]
    key = (root, "one")
    queued = Event()

    class Queue(list):
        def append(self, value):
            super().append(value)
            queued.set()

    def store_one(db):
        db.execute("insert into mes.probe values(1)")
        return "stored"

    monkeypatch.setitem(inspection._waiting_reviews, key, Queue())
    with ThreadPoolExecutor(1) as pool, decision_records.connection(store.v2_dir(project)) as writer:
        writer.execute("create table mes.probe(n)")
        writer.execute("begin immediate")
        with store.project_lock(project):
            other = pool.submit(inspection._commit_review, project, root, "one", store_one)
            assert queued.wait(10)
            with monkeypatch.context() as patch:
                patch.setattr(inspection, "REVIEW_WAIT_SECONDS", .05)
                with pytest.raises(inspection.ApiV2Error) as refused:
                    inspection._commit_review(project, root, "one", lambda db: pytest.fail("expired"))
                assert refused.value.code == "decision_store_busy"
            assert not other.done()
            writer.rollback()
        assert other.result(10) == "stored"
        assert writer.execute("select count(*) from mes.probe").fetchone() == (1,)
    assert key not in inspection._waiting_reviews
