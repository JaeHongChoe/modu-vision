"""R741: both receipt reads are after withdrawal, even when the ledger is locked."""
from contextlib import closing
import sqlite3
import time
from threading import get_ident

import pytest

from backend.api.v2 import decision_records, inspection, live_copies, record_wait, store
from backend.tests.test_copy_folders_follow_2026_12_23 import (
    PASS, REVIEW, finish_retry, floor, stored_evaluation_pass, team,  # noqa: F401
)


@pytest.mark.parametrize("kind", ["watch", "sorted"])
@pytest.mark.parametrize("when", ["before", "after"])
def test_a_blocked_copy_is_reconciled_in_the_next_round(floor, monkeypatch, kind, when):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    directory = store.v2_dir(floor.project)
    root = inspection.home(floor.project) / part.id
    before = when == "before"
    path = directory / decision_records.FILE if before else root / "run.sqlite"
    step = "_settle_file" if before else "_replaced"
    original = getattr(live_copies, step)
    refused = []

    def held(project, row, *args, **kwargs):
        if row["run"] != part.id:
            return original(project, row, *args, **kwargs)
        with closing(sqlite3.connect(path)) as writer, monkeypatch.context() as patch:
            writer.execute("begin exclusive")
            # Force the mover's budget to expire here. Do not shorten a page's wait.
            if before:
                seconds, owner = record_wait.seconds, get_ident()
                patch.setattr(record_wait, "seconds",
                              lambda folder, limit: 0 if get_ident() == owner else seconds(folder, limit))
            else:
                patch.setattr(live_copies._asking, "read_until", 0)
            try:
                return original(project, row, *args, **kwargs)
            except sqlite3.OperationalError as exc:
                refused.append(exc.sqlite_errorcode)
                raise

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, step, held)
        patch.setattr(live_copies, "retry_withdrawals", lambda *_: 0)  # drive this round explicitly below
        floor.say(part, None)
        live_copies.settle(floor.project, wait=None, join=True)
        assert refused and set(refused) == {sqlite3.SQLITE_BUSY}
        assert floor.said(part) == REVIEW
        assert floor.files(part.run) == [(part.pid, REVIEW)]
        with decision_records.connection(directory) as db:
            state, place = db.execute("select state,leaves from mes.live_copy_returns where run=?", (part.id,)).fetchone()
        assert place.startswith(REVIEW + "/")
        if before:
            # Waiting to record a completed move is not a warning about a pass file.
            assert state == live_copies.PENDING and floor.issues() is None
        else:
            assert state == live_copies.FAILED and floor.issues() == (0, 1, [("waiting", REVIEW, REVIEW)])
            issues = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
            assert issues["inPassFolder"] == 0
    # Only the short round. The next full comparison is still an hour away.
    finish_retry(floor.project)
    floor.check(part, REVIEW)


def _read_warning(floor, part, key):
    run = floor.api.get(part.run).raise_for_status().json()
    items = floor.api.get(part.run + "/photos").raise_for_status().json()["items"]
    photo, = [row for row in items if row["id"] == part.pid]
    project = floor.api.get(floor.base + "/operations-status").raise_for_status().json()
    assert project.get(key) == run.get(key) == photo.get(key)
    return photo.get(key)


def _undo(floor, part):
    from backend.tests.test_carried_decisions import photo
    return floor.api.delete(f"{part.run}/photos/{part.pid}/decision", params={
        "revision": photo(floor.api, part.run, part.pid)["decisionRevision"],
        "policyRevision": part.summary["policyRevision"]})


@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_stop_after_withdrawal_before_commit_leaves_the_copy_out(floor, monkeypatch, kind):  # noqa: F811
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    withdraw = live_copies._before_commit
    seen = []

    def stop(project, db, withdrawals):
        withdraw(project, db, withdrawals)
        assert db.in_transaction
        seen.append([file.parent.name for file in floor.out.rglob("*.png")])
        raise sqlite3.OperationalError("database is locked")  # force a rollback before either store commits

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_before_commit", stop)
        response = _undo(floor, part)
    assert response.status_code == 503 and response.json()["code"] == "decision_store_busy"
    assert seen == [[REVIEW]]
    assert floor.said(part) == PASS and floor.files(part.run) == [(part.pid, REVIEW)]
    _restart(floor.project)
    live_copies.settle(floor.project, retry=True, wait=None, join=True)
    assert floor.files(part.run) == [(part.pid, REVIEW)]


@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_a_refused_rename_warns_the_reviewer_and_retries_in_each_short_round(floor, kind):  # noqa: F811
    from backend.tests.test_copy_folders_follow_2026_12_23 import blocked

    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    obstacle = blocked(floor, kind, REVIEW)
    reply = _undo(floor, part).raise_for_status().json()
    assert "합격 폴더" in reply["passCopyWarning"] and "출하" in reply["passCopyWarning"]
    assert floor.said(part) == REVIEW
    for _ in range(2):
        finish_retry(floor.project)
        assert floor.files(part.run) == [(part.pid, PASS)]
        assert floor.issues() == (0, 1, [("waiting", PASS, REVIEW)])
        assert _read_warning(floor, part, "passCopyWarning") == reply["passCopyWarning"]
    obstacle.unlink()
    finish_retry(floor.project)
    floor.check(part, REVIEW)
    assert not _read_warning(floor, part, "passCopyWarning")


def test_a_recall_leaves_before_commit_and_a_trial_moves_nothing(floor, monkeypatch, opened_release):  # noqa: F811
    from backend.api.v2 import pass_recall, pass_releases
    from backend.tests.test_crosscheck_paths import allow_exception
    from backend.tests.test_crosscheck_verdict import model_pass, stand_in

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied("watch")
    floor.check(part, PASS)
    root = inspection.home(floor.project) / part.id
    with store.project_lock(floor.project), inspection.connection(root) as db:
        decision_records.begin_run_write(db, root)
        state = store.metadata(floor.project)[0]

        def recall():
            assert pass_recall.send_back(floor.project, db, root, part.pid, pass_recall.RECHECK, state=state)

        with pass_releases._taken_back(db):
            recall()
            assert [file.parent.name for file in floor.out.rglob("*.png")] == [PASS]
        recall()
        assert [file.parent.name for file in floor.out.rglob("*.png")] == [REVIEW]
    floor.check(part, REVIEW)


def test_a_manager_recalling_passes_learns_of_a_blocked_folder(floor, monkeypatch, opened_release):  # noqa: F811
    from backend.api.v2 import drift_watch
    from backend.tests.test_copy_folders_follow_2026_12_23 import blocked
    from backend.tests.test_crosscheck_paths import allow_exception
    from backend.tests.test_crosscheck_verdict import model_pass, stand_in
    from backend.tests.test_review_claude_drift_2026_12_22 import suspected

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    since = drift_watch.now_iso()
    part = floor.copied("sorted")
    floor.check(part, PASS)
    obstacle = blocked(floor, "sorted", REVIEW)
    suspected(floor.project, since, "run")
    answer = floor.api.post(floor.base + "/drift/watch/recheck", json={"holdId": "incident"}).raise_for_status()
    assert answer.json()["passCopyWarning"] == live_copies.WITHDRAW_WARNING
    assert floor.issues() == (0, 1, [("waiting", PASS, REVIEW)])
    obstacle.unlink()
    finish_retry(floor.project)
    floor.check(part, REVIEW)


def test_receiver_warning_lasts_until_the_correction_is_accepted(floor, monkeypatch):  # noqa: F811
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    receiver = Receiver(monkeypatch, floor.project)
    deliver = decision_records.deliver
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)  # drive the receiver ourselves

    def send():
        with decision_records.connection(receiver.directory) as db:
            db.execute("update mes.outbox set due=0")
        deliver(receiver.directory)

    def warning():
        return _read_warning(floor, part, "correctionWarning")

    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    for _ in range(5):
        if PASS in receiver.verdicts(part.run):
            break
        send()
    assert receiver.verdicts(part.run)[-1] == PASS and warning() is None
    response = _undo(floor, part).raise_for_status().json()
    assert response["correctionWarning"] == warning() == decision_records.CORRECTION_WARNING
    assert not response.get("passCopyWarning")
    floor.check(part, REVIEW)
    receiver.status = 503
    send()
    assert receiver.verdicts(part.run)[-1] == REVIEW and warning()
    receiver.status = 204
    send()
    assert warning() is None


@pytest.mark.parametrize("case", ["withdrawn", "uncertain", "confirmed", "only queued", "still passed", "cleared"])
def test_upgrade_recovers_the_receivers_outstanding_correction(floor, monkeypatch, case):  # noqa: F811
    """Offer a real pass and stop the delivery loop at different points in its history.
    The previous ledger contained all of these records except notice_corrections.
    """
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    deliver = decision_records.deliver
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    part = floor.copied("sorted")
    receiver = Receiver(monkeypatch, floor.project)
    directory = receiver.directory
    key = f"{part.id}-{part.pid}"

    def send():
        with decision_records.connection(directory) as db:
            db.execute("update mes.outbox set due=0")
        deliver(directory)

    floor.say(part, "OK")
    floor.check(part, PASS)
    if case != "only queued":
        send()
        assert receiver.verdicts(part.run) == [PASS]
    if case != "still passed":
        floor.say(part, None)
        floor.check(part, REVIEW)
    if case in ("confirmed", "uncertain"):
        receiver.status = 204 if case == "confirmed" else 503
        send()
        assert receiver.verdicts(part.run)[-1] == REVIEW

    with decision_records.connection(directory) as db:
        assert bool(db.execute("select 1 from mes.notice_pass_due where id=?", (key,)).fetchone()) == (case != "confirmed")
        assert bool(db.execute("select 1 from mes.notice_told where id=?", (key,)).fetchone()) == (case != "only queued")
        db.execute("drop table mes.notice_corrections")
    decision_records.forget(directory)
    with decision_records.connection(directory) as db:
        expected = case in ("withdrawn", "uncertain", "cleared")
        assert db.execute("select id from mes.notice_corrections").fetchall() == ([(key,)] if expected else [])
    assert _read_warning(floor, part, "correctionWarning") == (decision_records.CORRECTION_WARNING if expected else None)
    if case == "cleared":
        # Leave the old evidence in place so a second fill would be visible.
        with decision_records.connection(directory) as db:
            db.execute("delete from mes.notice_corrections where id=?", (key,))
        decision_records.forget(directory)
        with decision_records.connection(directory) as db:
            assert not db.execute("select 1 from mes.notice_corrections").fetchone()
        assert not _read_warning(floor, part, "correctionWarning")
    elif expected:
        receiver.status = 204
        send()
        assert not _read_warning(floor, part, "correctionWarning")


def test_an_older_ledger_builds_pass_receipts_before_the_warnings(tmp_path):
    """An old OK or uncertain receipt still matters when the current verdict cannot be read."""
    from backend.tests.test_one_damaged_record_2026_12_29 import damage

    with decision_records.connection(tmp_path) as db:
        db.executemany("insert into mes.notice_told(id,verdict,sure) values(?,?,?)", [
            ("missing", "OK", 1), ("damaged", REVIEW, 0), ("passed", PASS, 1), ("confirmed", REVIEW, 1)])
        db.executemany("insert into mes.decisions values(?, '', ?)", [
            ("damaged", '{"verdict":"REVIEW","decisionId":"damaged"}'),
            ("passed", '{"verdict":"OK"}'), ("confirmed", '{"verdict":"NG"}')])
    damage(tmp_path, "{", name="damaged", indexed=False)
    with decision_records.connection(tmp_path) as db:
        db.execute("drop table mes.notice_corrections")
        db.execute("drop trigger mes.queued_pass")
        db.execute("drop table mes.notice_pass_due")
    decision_records.forget(tmp_path)
    with decision_records.connection(tmp_path) as db:
        assert db.execute("select id from mes.notice_corrections order by id").fetchall() == [("damaged",), ("missing",)]


@pytest.mark.parametrize("cause, owed", [
    ("undone", True), ("rejected elsewhere", True), ("second person", True),
    ("restore", True), ("no history", True), ("only queued", False),
    ("confirmed", False), ("still passed", False),
])
def test_correction_on_each_page_at_change_and_upgrade(floor, monkeypatch, cause, owed):  # noqa: F811
    """Each row goes through the same three endpoints before and after rebuilding the index."""
    from backend import restore_notices
    from backend.tests.test_crosscheck_longlocks_second_2026_12_30 import Told, end_it
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    if cause == "only queued":
        monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
        directory = Receiver(monkeypatch, floor.project).directory
        part = floor.copied("sorted")
        floor.say(part, "OK")
        floor.say(part, None)
    else:
        told = Told(floor, monkeypatch)
        part, directory = told.part, told.directory
        if cause != "still passed":
            end_it(told, cause if cause in ("second person", "rejected elsewhere") else "undone")
        if cause in ("confirmed", "restore"):
            told.send(REVIEW)
        if cause == "restore":
            restore_notices._tell_again(directory.parents[2])
            decision_records.forget(directory)
        if cause == "no history":
            with decision_records.connection(directory) as db:
                for name, in db.execute("select name from mes.sqlite_master where type='trigger' "
                                        "and (sql like '%notice_told%' or sql like '%notice_pass_due%')").fetchall():
                    db.execute(f"drop trigger mes.{name}")
            told.reopened("notice_pass_due", "notice_told")

    for rebuild in (False, True):
        if rebuild:
            with decision_records.connection(directory) as db:
                db.execute("drop table mes.notice_corrections")
            decision_records.forget(directory)
        assert bool(_read_warning(floor, part, "correctionWarning")) is owed
    if cause == "second person":
        from backend.tests.test_copy_folders_follow_2026_12_23 import percent
        percent(floor.api, floor.base, 0)
        assert not _read_warning(floor, part, "correctionWarning")
    elif owed:
        from backend.api.v2 import notice_follow
        deadline = time.monotonic() + 60
        while True:
            notice_follow._seen.pop(str(directory), None)
            try:
                told.send()
                if not told.listed():
                    break
            except sqlite3.OperationalError as exc:
                if not record_wait.busy(exc):
                    raise
            assert time.monotonic() < deadline, "the receiver has not confirmed the correction"
            time.sleep(.1)
        assert told.told() == (REVIEW, 1)
        assert not _read_warning(floor, part, "correctionWarning")


def test_copy_totals_and_page_observe_one_commit_without_delaying_a_writer(tmp_path, monkeypatch):
    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        assert db.execute("pragma mes.journal_mode").fetchone()[0] == "delete"

    def add(pid):
        with closing(sqlite3.connect(directory / decision_records.FILE, timeout=0)) as other, other:
            other.execute("""insert into copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                             values('run',?,'','out','a.png','a.png',?,1,'2026-01-01T00:00:00Z')""", (pid, PASS))
            other.execute("""insert into live_copy_returns(run,pid,name,photo,folder,state,target,at)
                             values('run',?,'a.png','a.png','out',?,?,'2026-01-01T00:00:00Z')""",
                          (pid, live_copies.FAILED, REVIEW))

    add(1)
    execute = record_wait.Ledger.execute
    committed = []

    def between(db, sql, *args):
        if "limit ? offset ?" in sql and "mes.live_copy_returns" in sql and not committed:
            # Immediately before fetching the list, even a zero-timeout writer can commit.
            add(2)
            committed.append(2)
        return execute(db, sql, *args)

    monkeypatch.setattr(record_wait.Ledger, "execute", between)
    issues = live_copies.issues(project)
    assert committed == [2]
    assert issues["waiting"] == issues["inPassFolder"] == issues["warnsPhoto"] == len(issues["items"]) == 2, issues
    assert {item["photoId"] for item in issues["items"]} == {1, 2}
    assert issues["next"] is None


def test_the_list_names_each_copy_counted_in_the_pass_folder(tmp_path, monkeypatch):
    from typing import get_args
    from backend.api.v2.operations_status import PassCopyIssue, PassCopyIssues

    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    at = "2026-01-01T00:00:00Z"
    with decision_records.connection(directory) as db:
        # The last confirmed label is still review. The rename into pass was not flushed,
        # and a withdrawal changed the target before that move could be confirmed.
        def queue(pid, state, detail=None, *, label=PASS, entering=0, target=REVIEW, left=None):
            db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at,entering)
                          values('run',?,'','out','a.png','a.png',?,1,?,?)""", (pid, label, at, entering))
            db.execute("""insert into mes.live_copy_returns(run,pid,name,photo,folder,state,target,at,detail,leftAt)
                          values('run',?,'a.png','a.png','out',?,?,?,?,?)""", (pid, state, target, at, detail, left))

        queue(1, live_copies.FAILED, live_copies.NOT_FLUSHED + PASS, label=REVIEW, entering=1)
        queue(2, live_copies.PENDING, live_copies.NOT_FLUSHED + PASS, label=REVIEW, entering=1)
        queue(3, live_copies.FAILED, "folder_missing", label=REVIEW, entering=1)
        queue(4, live_copies.FAILED, live_copies.PLACE_CHANGED)
        queue(5, live_copies.PENDING)
        queue(6, live_copies.FAILED, "folder_missing", label=None)
        queue(7, live_copies.FAILED, live_copies.NOT_FLUSHED + PASS, label=REVIEW, entering=1, target=PASS)
        queue(8, live_copies.FAILED, left=at)
        queue(9, live_copies.FAILED, label=REVIEW)
        queue(10, live_copies.MISSING)
        queue(11, live_copies.UNCLEAR)
        queue(12, live_copies.FAILED, live_copies.RELEASED)
        queue(13, live_copies.FAILED, live_copies.PLACE_UNKNOWN)
        for pid, kind in enumerate((live_copies.FOUND, live_copies.ELSEWHERE, live_copies.FOREIGN, live_copies.REPLACED,
                                    live_copies.UNLISTED, live_copies.NOTED), 14):
            db.execute("""insert into mes.copy_findings(run,pid,publication,kind,name,folder,went,foundAt)
                          values('run',?,'',?,'a.png','out',?,?)""", (pid, kind, REVIEW, at))
        db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                      values('run',20,'','out','a.png','a.png',?,0,?)""", (PASS, at))

    issues = PassCopyIssues(**live_copies.issues(project))
    assert issues.next is None and len(issues.items) == 20
    assert {row.state for row in issues.items} == set(get_args(PassCopyIssue.model_fields["state"].annotation))
    assert next(row.place for row in issues.items if row.photoId == 1) == PASS
    assert issues.inPassFolder == 8
    assert {row.photoId for row in issues.items if row.inPassFolder} == {1, 2, 3, 4, 5, 6, 12, 13}
    assert all(row.warnsPhoto for row in issues.items if row.inPassFolder)
    assert [row.photoId for row in issues.items[:9]] == [12, 13, 1, 2, 3, 4, 5, 6, 10]
    with decision_records.connection(directory) as db:
        photos = [dict(id=row.photoId) for row in issues.items]
        live_copies.withdrawal_warnings(db, "run", items=photos)
        warned = {row["id"] for row in photos if row.get("passCopyWarning")}
        assert warned == {1, 2, 3, 4, 5, 6, 10, 12, 13}
        assert issues.warnsPhoto == len(warned) == sum(row.warnsPhoto for row in issues.items)
        assert {row.photoId for row in issues.items if row.warnsPhoto} == warned
        assert all(row.place in (None, PASS) for row in issues.items if row.inPassFolder)

    monkeypatch.setattr(live_copies, "SHOWN", 11)
    first = live_copies.issues(project)
    second = live_copies.issues(project, offset=first["next"])
    assert first["next"] == 11 and second["next"] is None
    assert first["inPassFolder"] == second["inPassFolder"] == sum(
        row["inPassFolder"] for row in first["items"] + second["items"])


def test_a_waiting_receipt_says_that_the_pass_copy_still_needs_checking(tmp_path, monkeypatch):
    project = {"project_dir": str(tmp_path)}
    left = [dict(run="run", pid=pid, snapshot="", photo="a.png", name="a.png", folder="out", at="now", detail=detail)
            for pid, detail in enumerate(("folder_missing", live_copies.PLACE_CHANGED), 1)]
    monkeypatch.setitem(live_copies._left, str(store.v2_dir(project)), left)
    issues = live_copies.left_by_receipts(project)
    assert issues["inPassFolder"] == 2 == sum(item["inPassFolder"] for item in issues["items"])
    assert issues["warnsPhoto"] == 2 == sum(item["warnsPhoto"] for item in issues["items"])


@pytest.mark.parametrize("beside", [False, True])
def test_unconfirmed_pass_is_counted_before_and_after_the_withdrawal_times_out(floor, monkeypatch, beside):  # noqa: F811
    """W31. The rename succeeded, its directory sync did not. Neither withdrawal can move the file."""
    from threading import Event

    part = floor.copied("watch")
    others = []
    if beside:
        other = floor.copied("watch", "other.png", 180)
        floor.say(other, "OK")
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.files(other.run) == [(other.pid, PASS)]
        others.append(other)

    def no_sync(*args):
        raise OSError(5, "the drive did not confirm")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_flush", no_sync)
        floor.say(part, "OK")
        live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(part.pid, PASS)]

    def status(place):
        answer = floor.api.get(floor.base + "/operations-status").raise_for_status().json()
        issues = answer["passCopyIssues"]
        rows = {row["run"]: row for row in issues["items"]}
        assert rows[part.id]["place"] == place and rows[part.id]["target"] == live_copies.REJECT, rows
        for inspection_run in [part, *others]:
            assert floor.files(inspection_run.run) == [(inspection_run.pid, PASS)]
            assert rows[inspection_run.id]["inPassFolder"] is rows[inspection_run.id]["warnsPhoto"] is True
        assert issues["inPassFolder"] == issues["warnsPhoto"] == len(rows) == 1 + len(others)
        assert answer["passCopyWarning"] == live_copies.WITHDRAW_WARNING

    release, reached = Event(), Event()

    def held(*args, **kwargs):
        reached.set()
        release.wait(60)
        raise PermissionError("drive unavailable")

    monkeypatch.setattr(live_copies, "_rename", held)
    try:
        floor.say(part, "NG")
        assert reached.wait(5)
        if beside:
            floor.say(other, "NG")
        status(PASS)
        live_copies.settle(floor.project, wait=None, join=True)
        status(None)  # entering=1: the old review receipt cannot locate the file after the timeout.
    finally:
        release.set()
        live_copies.settle(floor.project, wait=None, join=True)


def _queue_copy(db, pid, state, target, label, detail=None):
    # The first two withdrawals tie. Only one of the person rows warns its photo.
    at = f"2026-01-01T00:00:{max(pid, 2):02d}Z"
    db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                  values('run',?,'','out','a.png','a.png',?,?,?)""", (pid, label, int(state is not None), at))
    if state is not None:
        db.execute("""insert into mes.live_copy_returns(run,pid,name,photo,folder,state,target,at,detail)
                      values('run',?,'a.png','a.png','out',?,?,?,?)""", (pid, state, target, at, detail))


@pytest.mark.parametrize("writer", [False, True])
@pytest.mark.parametrize("non_pass_targets,unfinished", [(3, False), (3, True), (22, False)])
def test_waiting_withdrawals_precede_newer_incoming_copies(tmp_path, non_pass_targets, unfinished, writer):
    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        _queue_copy(db, 0, live_copies.MISSING, REVIEW, PASS)
        _queue_copy(db, 26, live_copies.UNCLEAR, PASS, REVIEW)
        _queue_copy(db, 1, live_copies.FAILED, live_copies.REJECT, PASS)
        _queue_copy(db, 2, live_copies.FAILED, REVIEW, PASS, live_copies.PLACE_CHANGED)
        _queue_copy(db, 3, live_copies.PENDING, live_copies.REJECT, REVIEW)
        for pid in range(4, 26):
            if pid <= non_pass_targets:
                _queue_copy(db, pid, live_copies.PENDING, REVIEW, PASS)
            elif unfinished and pid == 25:
                _queue_copy(db, pid, None, None, PASS)
            else:
                _queue_copy(db, pid, live_copies.PENDING, PASS, REVIEW)

    expected = [*range(non_pass_targets, 3, -1), 1, 2, 0, 26, 3, *range(25, non_pass_targets, -1)]
    page = live_copies.issues(project)
    assert page["next"] == live_copies.SHOWN == 20
    assert [item["photoId"] for item in page["items"]] == expected[:20]
    if non_pass_targets > live_copies.SHOWN:
        assert all(row["inPassFolder"] for row in page["items"])
    if writer:
        # A genuine commit between requests that leaves the sort keys and membership intact.
        with closing(sqlite3.connect(directory / decision_records.FILE, timeout=0)) as other, other:
            other.execute("update live_copy_returns set photo='updated.png' where pid=?", (expected[-1],))
    rows = []
    while True:
        assert (page["unclear"], page["missing"], page["waiting"]) == (1, 1, 25)
        assert (page["inPassFolder"], page["folderChanged"]) == (non_pass_targets - 1, 1)
        assert page["warnsPhoto"] == non_pass_targets
        rows.extend(page["items"])
        if page["next"] is None:
            break
        assert page["next"] == len(rows) < len(expected)
        page = live_copies.issues(project, offset=page["next"])
    assert [row["photoId"] for row in rows] == expected
    assert rows[-1]["name"] == ("updated.png" if writer else "a.png")
    assert [row["warnsPhoto"] for row in rows] == [i < non_pass_targets for i in range(len(rows))]
    assert [(row["state"], row["place"], row["target"], row["inPassFolder"], row["folderChanged"])
            for row in rows[non_pass_targets - 3:non_pass_targets + 2] if row["state"] == "waiting"] == [
        ("waiting", PASS, live_copies.REJECT, True, False),
        ("waiting", None, REVIEW, True, True),
        ("waiting", REVIEW, live_copies.REJECT, False, False),
    ]
    if unfinished:
        assert rows[non_pass_targets + 2]["target"] is None


def test_files_still_in_pass_precede_newer_moves_from_review_to_reject(tmp_path):
    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        _queue_copy(db, 0, live_copies.MISSING, REVIEW, PASS)
        _queue_copy(db, 29, live_copies.UNCLEAR, PASS, REVIEW)
        for pid in range(1, 29):
            _queue_copy(db, pid, live_copies.FAILED, live_copies.REJECT, PASS if pid <= 3 else REVIEW)

    first = live_copies.issues(project)
    assert (first["waiting"], first["inPassFolder"], first["next"]) == (28, 3, 20)
    rows = first["items"]
    assert [row["photoId"] for row in rows if row["inPassFolder"]] == [3, 1, 2]
    assert [row["photoId"] for row in rows] == [3, 1, 2, 0, 29, *range(28, 13, -1)]
    assert all(row["place"] == REVIEW and row["target"] == live_copies.REJECT for row in rows[5:])


@pytest.mark.parametrize("state,detail,warning", [
    (live_copies.FAILED, live_copies.PLACE_UNKNOWN, live_copies.REMOVE_WARNING),
    (live_copies.MISSING, live_copies.NO_PASS_FOLDER, live_copies.REMOVE_WARNING),
    *[(live_copies.MISSING, detail, live_copies.MISSING_WARNING)
      for detail in ("not_in_pass_folder", "not_in_any_folder", "copy_folder_gone", live_copies.REPLACED)],
    (live_copies.FOUND, "removed", live_copies.REMOVE_WARNING),
    (live_copies.FOUND, "moved", live_copies.REMOVE_WARNING),
])
def test_an_open_copy_warns_on_the_photo_and_inspection_until_settled(floor, state, detail, warning):  # noqa: F811
    # A real inspection and a withdrawn pass. Supply the last observation of the drive in its ledger.
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    floor.say(part, "NG")
    floor.check(part, live_copies.REJECT)
    directory = store.v2_dir(floor.project)
    with decision_records.connection(directory) as db:
        if state == live_copies.FOUND:
            db.execute("""insert into mes.copy_findings(run,pid,publication,kind,name,photo,folder,went,foundAt)
                          select run,pid,snapshot,?,name,photo,folder,?,at from mes.copy_files""", (state, PASS))
        else:
            db.execute("update mes.copy_files set label=?", (PASS,))
            db.execute("update mes.live_copy_returns set state=?,detail=?,leftAt=null,leaves=null", (state, detail))

    def status():
        return floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]

    assert _read_warning(floor, part, "passCopyWarning") == warning
    runs = floor.api.get(floor.base + "/inspections").raise_for_status().json()["items"]
    assert next(run for run in runs if run["id"] == part.id)["passCopyWarning"] == warning
    issues = status()
    row, = issues["items"]
    assert row["warnsPhoto"] and issues["warnsPhoto"] == 1
    assert row["inPassFolder"] is (state != live_copies.MISSING)
    assert issues["inPassFolder"] == int(row["inPassFolder"])
    if state == live_copies.FAILED:
        assert row["place"] is None
    if detail == "moved":
        with decision_records.connection(directory) as db:
            live_copies._went(db, row["finding"], REVIEW, row["name"])
        after = status()
        assert after["warnsPhoto"] == 0 and not after["items"][0]["warnsPhoto"]
    else:
        ref = {key: row[key] for key in ("run", "photoId", "publication", "finding")}
        floor.api.post(floor.base + "/operations-status/pass-copies/acknowledge", json=dict(
            items=[ref], removed=state != live_copies.MISSING, note="부품을 확인하고 따로 보관했습니다.")).raise_for_status()
        assert status() is None
    assert _read_warning(floor, part, "passCopyWarning") is None


def test_warning_priority_across_publications_and_pages(tmp_path, monkeypatch):
    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    monkeypatch.setattr(live_copies, "SHOWN", 1)
    with decision_records.connection(directory) as db:
        _queue_copy(db, 1, live_copies.FAILED, REVIEW, PASS)
        for publication, state, detail in (("old", live_copies.MISSING, live_copies.NO_PASS_FOLDER),
                                            ("new", live_copies.MISSING, "not_in_pass_folder")):
            db.execute("""insert into mes.live_copy_returns(run,pid,publication,name,photo,folder,state,target,at,detail)
                          values('run',1,?,'a.png','a.png','out',?,?,?,?)""",
                       (publication, state, REVIEW, "2026-01-01" if publication == "old" else "2026-01-02", detail))
    for count, expected in [(3, live_copies.REMOVE_WARNING), (2, live_copies.MISSING_WARNING), (1, live_copies.WITHDRAW_WARNING)]:
        status, run, photo = {}, {}, {"id": 1}
        page = live_copies.issues(project, summary=status)
        assert page["warnsPhoto"] == count and page["inPassFolder"] == 1
        if count == 3:
            assert page["items"][0]["publication"] == ""  # Both manual warnings are on later pages.
        with decision_records.connection(directory) as db:
            live_copies.withdrawal_warnings(db, "run", summary=run)
            live_copies.withdrawal_warnings(db, "run", items=[photo])
            assert status["passCopyWarning"] == run["passCopyWarning"] == photo["passCopyWarning"] == expected
            db.execute("update mes.live_copy_returns set ackAt='done' where publication=?", ("old" if count == 3 else "new",))


def test_findings_warn_only_for_an_open_pass_file_and_missing_only_for_a_possible_pass(tmp_path):
    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        for pid, kind in enumerate((live_copies.FOUND, live_copies.ELSEWHERE, live_copies.FOREIGN, live_copies.REPLACED,
                                    live_copies.UNLISTED, live_copies.NOTED), 1):
            for went in (PASS, REVIEW, "", None):
                db.execute("""insert into mes.copy_findings(run,pid,publication,kind,name,folder,went,foundAt)
                              values('run',?,'',?,'a.png','out',?,'now')""", (pid, kind, went))
        for pid, label in enumerate((None, PASS, REVIEW, REVIEW, PASS, PASS), 7):
            _queue_copy(db, pid, live_copies.MISSING, REVIEW, label, "not_in_any_folder")
        db.execute("update mes.copy_files set entering=1 where pid=9")
        db.execute("update mes.live_copy_returns set ackAt='done' where pid=11")
        db.execute("update mes.live_copy_returns set leftAt='done' where pid=12")
    first = live_copies.issues(project)
    second = live_copies.issues(project, offset=first["next"])
    rows = first["items"] + second["items"]
    assert len(rows) == 23 and second["next"] is None
    assert first["inPassFolder"] == second["inPassFolder"] == 1
    assert rows[0]["inPassFolder"] and rows[0]["state"] == live_copies.FOUND and rows[0]["place"] == PASS
    assert first["warnsPhoto"] == second["warnsPhoto"] == sum(row["warnsPhoto"] for row in rows) == 4
    assert {row["photoId"] for row in rows if row["warnsPhoto"]} == {1, 7, 8, 9}
    assert all(row["warnsPhoto"] == (i < 4) for i, row in enumerate(rows))
    assert not any(row["photoId"] == 11 for row in rows)


def test_returns_count_the_surviving_photos_once_before_the_page_limit(tmp_path, monkeypatch):
    from backend.api.v2 import carried

    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        db.execute("insert or replace into mes.carry_index values(1,1,1,4,'2029')")
        for run, pid, at in (("run", 1, "2026"), ("run", 2, "2027"), ("run", 1, "2028"), ("gone", 1, "2029")):
            db.execute("insert or replace into mes.carry_returned values(?,?,?)", (run, pid, at))
    monkeypatch.setattr(carried, "_deleted", lambda _: {"gone"})
    monkeypatch.setattr(carried, "SHOWN", 1)
    page = carried.returned(project)
    assert page["count"] == 2 and page["at"] == "2028"
    assert page["items"] == [dict(run="run", photoId=1, name=None, at="2028")]


@pytest.mark.parametrize("changes", [1, 3])
def test_single_person_passes_retry_a_changed_ledger_or_say_busy(tmp_path, monkeypatch, changes):
    from backend.api.v2 import carried
    from backend.api.v2.errors import ApiV2Error

    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        db.execute("insert or replace into mes.line_single_checked values(1,'2026',1)")
        db.execute("insert into mes.line_single_passes values('1','a',null,'reviewer','2026')")
    execute, commits = record_wait.Ledger.execute, []

    def between(db, sql, *args):
        if "from mes.line_single_passes" in sql and len(commits) < changes:
            with closing(sqlite3.connect(directory / decision_records.FILE, timeout=0)) as other, other:
                other.execute("insert into line_single_passes values(?,'b',null,'reviewer','2026')", (len(commits) + 2,))
                other.execute("update line_single_checked set count=count+1")
            commits.append(1)
        return execute(db, sql, *args)

    monkeypatch.setattr(record_wait.Ledger, "execute", between)
    if changes == 1:
        answer = carried.single_passes(project)
        assert answer["count"] == len(answer["items"]) == 2
    else:
        with pytest.raises(ApiV2Error) as stopped:
            carried.single_passes(project)
        assert stopped.value.code == "record_file_in_use"
    assert len(commits) == changes


def test_a_present_pass_is_not_called_a_withdrawal_by_an_older_observation(tmp_path):
    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        for pid, (state, detail) in enumerate(((live_copies.MISSING, live_copies.NO_PASS_FOLDER),
                                                (live_copies.MISSING, "not_in_pass_folder"),
                                                (live_copies.FAILED, live_copies.PLACE_UNKNOWN),
                                                (live_copies.FAILED, live_copies.RELEASED)), 1):
            _queue_copy(db, pid, state, PASS, PASS, detail)
        assert live_copies.copy_warning(db, "run") is None
    page = live_copies.issues(project)
    assert len(page["items"]) == 4 and page["warnsPhoto"] == page["inPassFolder"] == 0
    assert not any(row["warnsPhoto"] or row["inPassFolder"] for row in page["items"])


def test_only_a_replacement_without_its_original_warns_until_recorded(tmp_path):
    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        for pid, state in enumerate((live_copies.GONE, live_copies.MOVED), 1):
            _queue_copy(db, pid, state, REVIEW, PASS, live_copies.REPLACED)
            db.execute('''insert into mes.copy_findings(run,pid,publication,kind,name,folder,went,foundAt)
                          values('run',?,'',?,'other.png','out',?,'now')''', (pid, live_copies.REPLACED, REVIEW))
        assert live_copies.copy_warning(db, "run", 1) == live_copies.MISSING_WARNING
        assert live_copies.copy_warning(db, "run", 2) is None
    page = live_copies.issues(project)
    assert (page["inPassFolder"], page["warnsPhoto"]) == (0, 1)
    first, second = page["items"]
    assert first["warnsPhoto"] and not second["warnsPhoto"]
    with decision_records.connection(directory) as db:
        live_copies.acknowledge(db, [("run", 1, "", first["finding"])], "부품을 확인했습니다.", "operator")
        assert live_copies.copy_warning(db, "run") is None


def test_assistant_keeps_only_the_copy_counts_and_fixed_warning():
    from backend.assistant.runtime import Runtime

    compact = object.__new__(Runtime).compact
    counts = dict(inPassFolder=1, warnsPhoto=2)
    for sentence in (live_copies.WITHDRAW_WARNING, live_copies.MISSING_WARNING, live_copies.REMOVE_WARNING):
        answer = compact({}, dict(passCopyWarning=sentence, passCopyIssues=dict(counts, items=[dict(path="out")])))
        assert answer == dict(passCopyWarning=sentence, passCopyIssues=counts)
    assert not compact({}, dict(passCopyWarning="out"))


def test_missing_folder_is_distinguished_from_an_absent_copy_across_pages(tmp_path):
    from backend.api.v2.operations_status import PassCopyIssues

    project = {"project_dir": str(tmp_path)}
    directory = store.v2_dir(project)
    directory.mkdir()
    with decision_records.connection(directory) as db:
        _queue_copy(db, 1, live_copies.MISSING, REVIEW, PASS, live_copies.NO_PASS_FOLDER)
        _queue_copy(db, 2, live_copies.MISSING, REVIEW, PASS, "not_in_pass_folder")
        for pid in range(3, live_copies.SHOWN + 3):
            _queue_copy(db, pid, live_copies.PENDING, REVIEW, PASS)
    first = live_copies.issues(project)
    assert first["next"] == live_copies.SHOWN
    last = live_copies.issues(project, offset=first["next"])
    for page in (first, last):
        assert page["missing"] == 2 and page["passFolderMissing"] == 1
        sent = PassCopyIssues(**page).model_dump(mode="json")
        assert sent["passFolderMissing"] == 1
        for rows in (page["items"], sent["items"]):
            if page is first:
                assert all("passFolderMissing" not in row for row in rows)
            else:
                assert [(row["photoId"], row["passFolderMissing"]) for row in rows] == [(1, True), (2, False)]
