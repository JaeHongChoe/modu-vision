"""Deletion and delivery of a re-check. Single-file checks on the development server."""
import json
import os
import time

import pytest

from backend.api.v2 import carried, decision_records, inspection, photo_history, project_removal, store
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_notices_2026_12_30 import told
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_secondcheck_undo_2026_12_24 import UNMATCHED, Unread
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unreadable_action_2026_12_25 import first_read


@pytest.mark.parametrize("count", [1, 100, 2000])
def test_settlement_under_lock(reviewers, monkeypatch, count):
    """Shipped. Repeat the rows of one real inspection. Only the settlement holds the timed lock."""
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    with inspection.connection(case.root) as db:
        for table in ("photos", "evidence", "decisions", "decision_actions"):
            key, *rest = [r[1] for r in db.execute(f"pragma table_info({table})")]
            db.executemany(f"insert into {table} select ?,{','.join(rest)} from {table} where {key}=1",
                           ((n,) for n in range(2, count + 1)))
    with decision_records.connection(case.receiver.directory) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        for n in range(2, count + 1):
            key = f"{case.root.name}-{n}"
            db.execute("insert into mes.decisions values(?,?,?)",
                       (key, item["time"], json.dumps(dict(item, decisionId=key, rowId=n))))
    with monkeypatch.context() as patch, inspection.connection(case.root) as db:
        patch.setattr(carried, "_name", lambda *args: None)
        assert len(photo_history.unreadable(db)) == count
    state = store.metadata(case.project)[0]
    with store.project_lock(case.project):
        start = time.monotonic()
        held = carried.settle_before_removal(case.project, case.root, state)
        print("SETTLE", count, time.monotonic() - start, os.getloadavg(), len(held))
    assert len(held) == (count if count > carried.REMOVAL_COMPARE_LIMIT else 0)
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute("select count(*) from mes.decisions where json_extract(body,'$.verdict')='재검'").fetchone()[0] == count


@pytest.fixture(params=["shipped", "opened_release"])
def release(request):
    if request.param == "opened_release":
        request.getfixturevalue(request.param)
    return request.param


@pytest.mark.parametrize("answer", ["accepted", "retry", "disabled", "never configured"])
def test_project_approval_settles_what_the_receiver_is_owed(release, reviewers, monkeypatch, answer):
    case = Unread(reviewers, monkeypatch)
    if answer == "never configured":
        with decision_records.connection(case.receiver.directory) as db:
            db.execute("delete from mes.hook")
    case.made("newest", "off")
    with first_read(monkeypatch):
        if answer != "never configured":
            assert exits.notice(case) is None
        else:
            with inspection.connection(case.root) as db:
                assert photo_history.unreadable(db) == {1}
        if answer in ("retry", "disabled"):
            case.receiver.status = 503
            failed = case.api.delete(case.base)
            assert failed.status_code == 409 and failed.json()["code"] == "corrections_pending", failed.text
            assert failed.json()["details"] == {"count": 1}
            assert "서버 관리자는 설정에서 통보를 해제할 수 있습니다." in failed.json()["message"]
            assert case.root.is_dir() and len(case.receiver.queued()) == 1
            assert case.receiver.queued()[0]["verdict"] == exits.REVIEW
            assert exits.day_count(case) == exits.REVIEW
            assert exits.to_confirm(case) == exits.REVIEW
            if answer == "disabled":
                case.api.put(case.base + "/decision-webhook", json={"url": None}).raise_for_status()
            else:
                case.receiver.status = 204
                case.receiver.deliver(due=True)
                assert not case.receiver.queued()
                assert len(set(case.receiver.numbers)) == 1
        preview = case.api.get(case.base + "/removal-holds?includeProject=true").raise_for_status().json()
        assert preview["undeliveredCorrections"] == int(answer == "disabled")
        result = case.api.delete(case.base).raise_for_status().json()["removed"]
        assert result["undecided"] == 1
        assert result["undeliveredCorrections"] == preview["undeliveredCorrections"]
    assert not case.receiver.directory.parent.exists()
    expected = {"accepted": 1, "retry": 2, "disabled": 1, "never configured": 0}
    assert [(n["verdict"], n["reasons"]) for n in told(case)] == [
        (exits.REVIEW, ["changed_evidence", UNMATCHED])] * expected[answer]


def test_preview_counts_an_unseen_correction_without_sending_or_naming_it(release, reviewers, monkeypatch):
    from backend.tests.test_secondcheck_undo_2026_12_24 import set_action

    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == exits.PASS and carried.idle(30)
    case.api.put(case.base + "/decision-webhook", json={"url": None}).raise_for_status()
    set_action(case.project, case.run, 1, 1, "{")
    preview = case.base + "/removal-holds?includeProject=true"

    def unavailable(*args):
        raise OSError("unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "_corrections", unavailable)
        assert case.api.get(preview).raise_for_status().json()["undeliveredCorrections"] is None
    assert case.api.get(preview).raise_for_status().json()["undeliveredCorrections"] == 1
    assert not carried.action_owed(case.project, case.root.name, 1)
    assert not (case.root / carried.OWED).exists()
    record = case.receiver.directory.parent.parent / project_removal.RECORD
    assert case.api.delete(case.base).raise_for_status().json()["removed"]["undeliveredCorrections"] == 1
    assert json.loads(record.read_text(encoding="utf-8").splitlines()[-1])["undeliveredCorrections"] == 1
    assert [n["verdict"] for n in told(case)] == [exits.PASS]


@pytest.mark.parametrize("busy", [False, True])
def test_deleting_at_the_comparison_lock(release, reviewers, monkeypatch, busy):
    """The worker has taken this photo. Hold it just before it takes the project lock."""
    import threading

    case = Unread(reviewers, monkeypatch).made("newest", "off")
    case.api.post(case.run + "/archive").raise_for_status()
    entered, resume = threading.Event(), threading.Event()
    compare = carried._as_it_reads

    def taken(*args):
        entered.set()
        assert resume.wait(60)
        compare(*args)

    def locked(*args, **kwargs):
        raise ValueError("cannot write")

    monkeypatch.setattr(carried, "_as_it_reads", taken)
    if busy:
        monkeypatch.setattr(carried, "_compare_photos", locked)
    try:
        assert exits.notice(case) is None
        assert entered.wait(30)
        case.api.delete(case.run).raise_for_status()
    finally:
        resume.set()
        assert carried.idle(30)
    for _ in range(3):
        case.receiver.deliver(due=True)
    assert [(n["verdict"], n["reasons"]) for n in told(case)] == [(exits.REVIEW, ["changed_evidence", UNMATCHED])]
    assert not case.receiver.queued() and not case.root.exists()
    entry = store.metadata(case.project)[0]["archivedInspections"][case.root.name]
    assert entry["summary"]["counts"].get("OK", 0) == 0 and entry["summary"]["reviewCount"] == 1
    assert exits.day_count(case) == exits.REVIEW
    report = case.api.get(case.base + "/operation-trends").raise_for_status().json()
    assert (report["deletedPending"], report["openDeletedReviews"]) == (1, 1)


@pytest.mark.parametrize("word", ["unreadable", "reject"])
def test_removal_corrects_a_pass_already_received(release, reviewers, monkeypatch, word):
    from backend.tests.test_crosscheck_verdict import decide
    from backend.tests.test_secondcheck_undo_2026_12_24 import set_action

    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == exits.PASS
    before = told(case)[0]["noticeRevision"]
    case.receiver.sent.clear()
    if word == "unreadable":
        set_action(case.project, case.run, 1, 1, "{")
        with monkeypatch.context() as patch, inspection.connection(case.root) as db:
            patch.setattr(carried, "_name", lambda *args: None)
            assert photo_history.unreadable(db) == {1}
        expected = exits.REVIEW
    else:
        decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
        expected = "불합격"
    case.api.delete(case.base).raise_for_status()
    correction, = told(case)
    assert correction["verdict"] == expected and correction["noticeRevision"] > before


def waiting_for_action(case):
    with decision_records.connection(case.receiver.directory) as db:
        assert decision_records.held_notices(db) == 0
        return db.execute("select count(*) from mes.outbox where action_until is not null").fetchone()[0]


def test_an_unfinished_comparison_has_one_deadline(release, reviewers, monkeypatch):
    """An inert worker, with a clock under this case's control. Polling cannot reset the deadline."""
    from types import SimpleNamespace

    case = Unread(reviewers, monkeypatch).made("newest", "off")
    start = time.time()
    clock = [start]
    monkeypatch.setattr(decision_records, "time", SimpleNamespace(**{**vars(time), "time": lambda: clock[0]}))
    with first_read(monkeypatch):
        assert exits.notice(case) is None and waiting_for_action(case) == 1
        for n in range(1, decision_records.ACTION_WAIT_SECONDS):
            clock[0] = start + n
            case.receiver.deliver(due=True)
            assert not told(case) and waiting_for_action(case) == 1
        clock[0] = start + decision_records.ACTION_WAIT_SECONDS
        case.receiver.deliver()
        assert len(told(case)) == 1 and waiting_for_action(case) == 0
    case.receiver.deliver(due=True)
    first, last = told(case)
    assert first["verdict"] == last["verdict"] == exits.REVIEW
    assert first["noticeRevision"] < last["noticeRevision"]
    assert first["reasons"] == last["reasons"] == ["changed_evidence", UNMATCHED]
    assert not case.receiver.queued()


def test_dropped_work_cannot_keep_its_notice(release, reviewers, monkeypatch):
    import threading
    from collections import deque

    case = Unread(reviewers, monkeypatch).made("newest", "off")
    assert carried.idle(30)
    with carried._work, monkeypatch.context() as patch:
        # wait_for(..., 0) briefly releases its condition, even at zero. Keep the real worker
        # behind its original condition for the lifetime of this simulated service.
        patch.setattr(carried, "_work", threading.Condition())
        other = dict(project_dir=str(case.receiver.directory.parent / "another"))
        patch.setattr(carried, "_worker", threading.current_thread())
        patch.setattr(carried, "_tasks", deque([(other, False)]))
        patch.setattr(carried, "_named", {})
        assert exits.notice(case) is None and waiting_for_action(case) == 1
        assert len(carried._tasks) == 2
        assert not carried.idle(0, drop=True) and len(carried._tasks) == 1
        case.receiver.deliver(due=True)
        assert waiting_for_action(case) == 0 and case.receiver.verdicts(case.run) == [exits.REVIEW]


def test_ten_other_projects_before_this_one(release, reviewers, monkeypatch):
    """Ten projects ahead of this one, one actual damaged action each. Time from the first deferral."""
    from backend.tests.test_crosscheck_verdict import goodbad

    case = Unread(reviewers, monkeypatch).made("newest", "off")
    others = []
    for n in range(10):
        _, base, project = goodbad(case.api.app.state.core, case.api, f"검사 {n}")
        others.append(Unread((case.api, case.other, base, project), monkeypatch).made("newest", "off"))
    monkeypatch.setattr(decision_records.webhook_transport, "post", case.receiver.post)
    assert carried.idle(30)
    with carried._work:
        for other in others:
            with inspection.connection(other.root) as db:
                assert photo_history.unreadable(db) == {1}
        assert len(carried._tasks) == 10
        start = time.monotonic()
        assert exits.notice(case) is None and waiting_for_action(case) == 1
        assert len(carried._tasks) == 11
    while not told(case) and time.monotonic() - start < decision_records.ACTION_WAIT_SECONDS + 3:
        time.sleep(.25)   # the dispatch interval
        case.receiver.deliver()
    print("TEN PROJECTS", release, time.monotonic() - start, os.getloadavg())
    assert carried.idle(30) and case.receiver.verdicts(case.run) == [exits.REVIEW]
