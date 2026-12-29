"""A restart with every sampling rule counted, and an upgrade while a project is still opening."""
import json

import pytest

from backend.api.v2 import decision_records, evidence_check, field_evidence
from backend.tests.bench_scale_2026_12_28 import counted_fixture
from backend.tests.test_field_evidence import config
from backend.tests.test_field_tally_2026_12_24 import waiting


def test_rule_discovery_seeks_past_duplicate_keys(tmp_path):
    small, large = config("a"), config("b")
    with decision_records.connection(tmp_path) as db:
        def steps(n):
            db.execute("delete from mes.decisions")
            db.executemany("insert into mes.decisions values(?,?,?)",
                           ((str(i), "", json.dumps({"fieldAssignment": {"key": rule["key"]}}))
                            for i, rule in enumerate([small] * n + [large])))
            ticks = []
            db.set_progress_handler(lambda: ticks.append(1), 10)
            try:
                assert evidence_check.keys(db) == {small["key"], large["key"]}
            finally:
                db.set_progress_handler(None, 0)
            return len(ticks)

        few = steps(50)
        assert steps(5000) <= few + 10


def test_ordinary_fixture_requires_every_rule_and_every_member(tmp_path):
    a, b = config("a"), config("b")
    with decision_records.connection(tmp_path) as db:
        for i, rule in enumerate([a, a, b], 1):
            item = waiting(rule, i)
            db.execute("insert into mes.decisions values(?,?,?)",
                       (item["decisionId"], item["time"], json.dumps(item)))
        field_evidence._count_again(db, a["key"], None)
        with pytest.raises(AssertionError, match="all rules"):
            counted_fixture(db, 3)
        field_evidence.finish(db)
        counted_fixture(db, 3)
        db.execute("delete from mes.field_tally_rows where id=?", (item["decisionId"],))
        with pytest.raises(AssertionError, match="all rules"):
            counted_fixture(db, 3)


@pytest.mark.parametrize("opens", [False, True])
def test_revision_alone_cannot_confirm_an_upgrade(tmp_path, monkeypatch, opens):
    from types import SimpleNamespace
    from backend import upgrade_return

    ticks = []
    monkeypatch.setattr(upgrade_return, "time", SimpleNamespace(
        sleep=ticks.append, monotonic=lambda: sum(ticks)))
    monkeypatch.setattr(upgrade_return, "_server", lambda _: 1)
    monkeypatch.setattr(upgrade_return, "_health", lambda _: dict(
        revision="new", projectsOpening=not opens or len(ticks) < 3))
    if opens:
        assert upgrade_return.started(tmp_path, "new", wait=.1, longest=2, named=True)
        assert len(ticks) == 3
    else:
        with pytest.raises(upgrade_return.Refused):
            upgrade_return.started(tmp_path, "new", wait=.1, longest=2, named=True)
        assert len(ticks) == 4


def test_health_tracks_the_service_check_even_without_inspections(tmp_path, monkeypatch):
    from threading import Event
    from backend.api.v2 import carried
    from backend.tests.test_api_v2 import create
    from backend.tests.test_team_server import team, login

    app, client = team.__wrapped__(tmp_path)
    client.headers.update(login(client, "admin"))
    pid = create(client)
    other = create(client, "다른 검사")
    entered, leave, finished = Event(), Event(), Event()
    real = carried.ensure

    def ensure(project, **kwargs):
        if project["id"] != pid:
            return real(project, **kwargs)
        entered.set()
        assert leave.wait(30)
        real(project, **kwargs)
        finished.set()

    monkeypatch.setattr(carried, "ensure", ensure)
    monkeypatch.setattr(carried, "START_WAIT_SECONDS", .01)
    monkeypatch.setattr(carried, "_built", set())
    with client:
        try:
            assert entered.wait(5)
            assert client.get("/health").json()["projectsOpening"] is True
            path = "/api/v2/projects/"
            assert client.get(path + pid + "/start-check").json()["running"]
            assert client.get(path + pid + "/operations-status").status_code == 503
            assert client.get(path + other + "/operations-status").status_code == 200
        finally:
            leave.set()
        assert finished.wait(10)
        assert not client.get("/health").json().get("projectsOpening")


def parts(db):
    from backend.api.v2 import field_tally

    return {table: sorted(db.execute(f"select * from mes.{table}"), key=repr)
            for table in (*field_tally.TABLES, "field_tally_delta", "field_summary", "field_behind", "field_policy")}


@pytest.mark.parametrize("interrupted", ["member", "unit", "summary"])
def test_interrupted_upgrade_restarts_from_the_same_rows(tmp_path, monkeypatch, interrupted):
    import random
    from backend.api.v2 import field_tally
    from backend.tests.test_field_tally_2026_12_24 import assignment
    from backend.tests.test_start_count_2026_12_29 import caught

    pick = random.Random(42)
    monkeypatch.setattr(evidence_check, "INLINE", 1)
    with decision_records.connection(tmp_path) as db:
        cfg = config()
        for i in range(1, 101):
            item = caught(cfg, i)
            if i % 2:
                item.update(fieldAssignment=assignment(cfg, pick, i, None))
            db.execute("insert into mes.decisions values(?,?,?)",
                       (item["decisionId"], item["time"], json.dumps(item)))
        db.execute("delete from mes.field_repairs where name='unit_receipts'")
        db.commit()
        original = parts(db)
        db.execute("begin immediate")
        field_evidence.finish(db)
        expected = parts(db)
        db.rollback()

    owner, name = {"member": (field_tally, "_put"), "unit": (field_tally, "_store"),
                   "summary": (field_evidence, "_save_count")}[interrupted]
    original_write = getattr(owner, name)

    def stop(*args):
        original_write(*args)
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(owner, name, stop)
        with pytest.raises(InterruptedError), decision_records.connection(tmp_path) as db:
            db.execute("begin immediate")
            field_evidence.finish(db)
    with decision_records.connection(tmp_path) as db:
        assert parts(db) == original
        db.execute("begin immediate")
        field_evidence.finish(db)
        assert parts(db) == expected
        assert field_evidence.finish(db)
        assert parts(db) == expected


def test_review_pace_reads_actions_and_direct_changes_not_empty_histories(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from datetime import datetime, timezone

    lower, upper = (datetime(year, 1, 1, tzinfo=timezone.utc) for year in (2025, 2027))
    at = "2026-01-01T00:00:00+00:00"
    event = dict(actor="a", at=at, visibleMs=300, decision="NG")
    data = json.dumps(dict(overrideHistory=[event, dict(event, event="undo"), 1]))
    with decision_records.connection(tmp_path) as db:
        monkeypatch.setattr(decision_records, "connection", lambda _: nullcontext(db))

        def measured():
            ticks = []
            db.set_progress_handler(lambda: ticks.append(1), 50)
            try:
                result = decision_records.review_pace_counts(tmp_path, {}, lower, upper)
            finally:
                db.set_progress_handler(None, 0)
            return result, len(ticks)

        db.execute("insert into mes.decisions values('acted','',?)", (data,))
        db.execute("insert into mes.decisions values('other','',?)", (json.dumps(dict(overrideHistory=3)),))
        expected = ([dict(reviewer="a", decisions=1, underOneSecond=1, unmeasured=0)], 2)
        assert measured()[0] == expected
        for start, end in [(0, 50), (50, 5000)]:
            db.executemany("insert into mes.decisions values(?,'','{\"overrideHistory\":[]}')",
                           ((str(i),) for i in range(start, end)))
            # Simulate a ledger written before this index existed.
            db.execute("drop trigger mes.pace_insert")
            decision_records._schema(db)
            result, steps = measured()
            assert result == expected
            if start == 0:
                few = steps
            else:
                assert steps <= few + 5
        db.execute("update mes.decisions set body='{}' where id='acted'")
        db.execute("delete from mes.decisions where id='other'")
        assert measured()[0] == ([], 0)
        db.execute("insert or replace into mes.decisions values('acted','',?)", (data,))
        assert measured()[0] == (expected[0], 1)
        db.rollback()
