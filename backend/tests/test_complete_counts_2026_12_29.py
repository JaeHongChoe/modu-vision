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


@pytest.mark.parametrize("result", ["failed", "time", "offline", "legacy"])
def test_project_wait_never_refuses_a_confirmed_version(tmp_path, monkeypatch, capsys, result):
    from types import SimpleNamespace
    from backend import upgrade_return

    ticks = []
    monkeypatch.setattr(upgrade_return, "time", SimpleNamespace(
        sleep=ticks.append, monotonic=lambda: sum(ticks)))
    monkeypatch.setattr(upgrade_return, "_server", lambda _: 1)

    def answer(_):
        if result == "legacy":
            return {"status": "ok"}
        if result == "offline" and ticks:
            return None
        failed = int(result == "failed" and bool(ticks))
        return dict(revision="new", projectsTotal=2, projectsOpening=1 - failed, projectsFailed=failed)

    monkeypatch.setattr(upgrade_return, "_health", answer)
    assert upgrade_return.started(tmp_path, "new", wait=.1, longest=2, named=result != "legacy") == (result != "legacy")
    assert not ticks
    upgrade_return.projects(tmp_path, "new", longest=125)
    text = capsys.readouterr().out
    if result == "legacy":
        assert not text and not ticks
    elif result == "time":
        assert sum(ticks) == 125 and text.count("2개 중 1개") == 3
        assert "확인 중인 프로젝트 1개" in text and "자동으로 열립니다" in text
    elif result == "offline":
        assert len(ticks) == 1 and "서비스 응답" in text
    else:
        assert len(ticks) == 1 and "1개를 열지 못했습니다" in text and "운영 현황과 서비스 로그" in text


def test_project_report_follows_the_end_of_automatic_return():
    from pathlib import Path
    from backend import upgrade_changes

    script = (Path(__file__).parents[2] / "deploy" / "upgrade").read_text()
    confirmed = script.split('confirm_start "$next" --named')[-1]
    assert confirmed.index("phase=done") < confirmed.index('report_projects "$next"')
    assert 'review_pace' in upgrade_changes.LEFT[upgrade_changes.LEDGER]


@pytest.mark.parametrize("fails", [False, True])
def test_health_tracks_the_service_check_even_without_inspections(tmp_path, monkeypatch, fails):
    from threading import Event
    from backend.api.v2 import unstarted
    from backend.api.v2 import carried
    from backend.tests.test_api_v2 import create
    from backend.tests.test_team_server import team, login

    app, client = team.__wrapped__(tmp_path)
    client.headers.update(login(client, "admin"))
    pid = create(client)
    other = create(client, "다른 검사")
    entered, leave, finished = Event(), Event(), Event()
    real = carried.ensure
    monkeypatch.setattr(unstarted, "start_again", lambda *a: False)

    def ensure(project, **kwargs):
        if project["id"] != pid:
            return real(project, **kwargs)
        entered.set()
        assert leave.wait(30)
        if fails:
            raise ValueError("late failure")
        real(project, **kwargs)
        finished.set()

    monkeypatch.setattr(carried, "ensure", ensure)
    monkeypatch.setattr(carried, "START_WAIT_SECONDS", .01)
    monkeypatch.setattr(carried, "_built", set())
    with client:
        try:
            assert entered.wait(5)
            check = client.get("/health").json()
            assert check["projectsOpening"] == 1 and check["projectsTotal"] == 2 and not check["projectsFailed"]
            path = "/api/v2/projects/"
            assert client.get(path + pid + "/start-check").json()["running"]
            assert client.get(path + pid + "/operations-status").status_code == 503
            assert client.get(path + other + "/operations-status").status_code == 200
        finally:
            leave.set()
        for thread in app.state.core.state.inspection_threads:
            if thread.name == "StartCheckFollowUp":
                thread.join(10)
                assert not thread.is_alive()
        assert finished.is_set() != fails
        check = client.get("/health").json()
        assert check["projectsOpening"] == 0 and check["projectsTotal"] == 2 and check["projectsFailed"] == int(fails)
        assert pid not in str(check) and other not in str(check)
        if fails:
            directory, = app.state.core.state.opening_projects
            directory.rename(tmp_path / "removed")
            check = client.get("/health").json()
            assert check["projectsTotal"] == 1 and not check["projectsOpening"] and not check["projectsFailed"]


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


@pytest.mark.usefixtures("opened_release")
def test_proof_connection_yields_to_a_writer_within_one_slice(tmp_path, monkeypatch):
    from backend.tests.test_start_count_2026_12_29 import join, launch, prepare

    folder = tmp_path / "v2"
    prepare(folder)
    monkeypatch.setattr(evidence_check, "INLINE", 1)
    waits = []
    original = evidence_check.Proof.check

    def check(self, db):
        waits.append(db.execute("pragma busy_timeout").fetchone()[0])
        return original(self, db)

    monkeypatch.setattr(evidence_check.Proof, "check", check)
    join(launch(folder))
    assert waits == [int(evidence_check.SLICE * 1000)]


@pytest.mark.usefixtures("opened_release")
def test_delivery_loops_leave_the_opening_ledger_to_its_start(tmp_path, monkeypatch):
    from threading import current_thread
    from types import SimpleNamespace
    from backend.api.v2 import alert_mail, carried, drift, line_answers, live_copies, operations_status, unstarted

    directories = [tmp_path / name / "v2" for name in ("first", "second")]
    for directory in directories:
        directory.mkdir(parents=True)
        (directory / decision_records.FILE).touch()
        (directory.parent / "project.json").write_text(json.dumps(dict(id="p", task="classification")))
    monkeypatch.setitem(carried._checking, str(directories[0]), dict(done=0, total=0))
    seen = []
    monkeypatch.setattr(line_answers, "recover", lambda project: seen.append(("line", project["project_dir"])))
    monkeypatch.setattr(operations_status, "queue_alerts", lambda project: seen.append(("input", project["project_dir"])))
    monkeypatch.setattr(drift, "queue_alerts", lambda d: seen.append(("drift", str(d.parent))))
    monkeypatch.setattr(decision_records, "deliver", lambda d: seen.append(("hook", str(d.parent))))
    monkeypatch.setattr(alert_mail, "deliver", lambda d, _: seen.append(("mail", str(d.parent))))

    monkeypatch.setattr(unstarted, "look_at_ledger", lambda d: seen.append(("follow", str(d.parent))))
    monkeypatch.setattr(unstarted, "inspections_again", lambda *_: None)
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: seen.append(("copy", project["project_dir"])))

    # Both five-second loops must run. Give each a pending withdrawal,
    # including in the project whose first opening is not yet complete.
    for directory in directories:
        monkeypatch.setitem(live_copies._urgent, str(directory), dict(project_dir=str(directory.parent)))
    monkeypatch.setattr(live_copies, "retry_withdrawals", lambda p: seen.append(("withdraw", p["project_dir"])))

    class OneRound:
        def __init__(self):
            self.visited = set()

        def wait(self, interval):
            thread = current_thread()
            if thread in self.visited:
                return True
            self.visited.add(thread)
            return False

        def is_set(self):
            return False

    app = SimpleNamespace(state=SimpleNamespace(project_dir=tmp_path, inspection_shutdown=OneRound()))
    decision_records.dispatch(app)
    carried.follow_up(app)
    for thread in app.state.inspection_threads:
        thread.join(5)
        assert not thread.is_alive()
    names = ("copy", "drift", "follow", "hook", "input", "line", "mail", "withdraw")
    assert sorted(seen) == [(name, str(directories[1].parent)) for name in names]
