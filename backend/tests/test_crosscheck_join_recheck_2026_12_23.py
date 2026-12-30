"""Checks adjacent to the joined verdict fixes. Only the final comparison can xfail."""
from types import SimpleNamespace

import pytest

from backend.api.v2 import live_copies, store
from backend.tests.test_carried_decisions import ledger, photo
from backend.tests.test_copy_folders_follow_2026_12_23 import floor  # noqa: F401
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, first_pass, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, line, reviewers  # noqa: F401
from backend.tests.test_notice_follow_2026_12_23 import drain
from backend.tests.test_record_recovery_2026_12_23 import answer, key, lose, pair
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver


def test_all_three_rows_absent(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    assert ledger(api, base)[key(first)]["verdict"] == "불합격"
    lose(project, key(first), index=True, facts=True)
    _restart(project)
    assert photo(api, first)["decision"] == "NG"
    answer(api, second, "OK").raise_for_status()
    current = photo(api, second)["decision"], ledger(api, base)[key(second)]["verdict"]
    check("합격" not in current and "OK" not in current, current)


def test_deleted_run_in_preview(floor):
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, "합격")
    floor.api.post(part.run + "/archive", json={}).raise_for_status()
    floor.api.delete(part.run).raise_for_status()
    assert floor.files(part.run) == [(1, "합격")]
    preview = floor.preview()
    percent(floor.api, floor.base, 100)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(1, "재검")]
    check(preview == 1, preview)


def test_missing_file_while_running(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    assert ledger(api, base)[key(run)]["verdict"] == "합격"
    path = receipt(project, run)
    original = path.with_suffix(".saved")
    path.rename(original)
    try:
        path.write_bytes(b"incomplete")
        current = ledger(api, base)[key(run)]["verdict"]
    finally:
        path.unlink()
        original.rename(path)
    check(current != "합격", current)


def test_deleted_run_notice_preview(reviewers, monkeypatch):
    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1:] == ["합격"]
    api.post(run + "/archive", json={}).raise_for_status()
    api.delete(run).raise_for_status()
    drain(case)
    assert ledger(api, base)[key(run)]["verdict"] == "합격"
    preview = api.get(base + "/review/settings/raise?percent=100").raise_for_status().json()
    before = len(case.receiver.verdicts(run))
    percent(api, base, 100)
    drain(case)
    assert ledger(api, base)[key(run)]["verdict"] == "재검"
    actual = case.receiver.verdicts(run)[before:]
    check(preview["notices"] == 1 and actual == ["재검"], (preview, actual))


def test_older_ledger_while_running(reviewers):
    from backend.api.v2 import decision_records
    from backend.tests.test_verdict_enumeration import _copy, _put_back

    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    saved = _copy(path)
    answer(api, run, "NG").raise_for_status()
    assert photo(api, run)["decision"] == "NG"
    _put_back(saved, path)
    saved.close()
    current = ledger(api, base)[key(run)]["verdict"]
    assert photo(api, run)["decision"] == "NG"
    _restart(project)
    assert ledger(api, base)[key(run)]["verdict"] == "불합격"
    check(current != "합격", current)


def test_wrong_pixels_on_reject(reviewers):
    from backend.tests.test_record_recovery_2026_12_23 import book

    api, _, base, project = reviewers
    first, second = pair(reviewers)
    with book(project) as db:
        assert db.execute("update mes.photo_decisions set pixels=? where run=?",
                          ("0" * 64, key(first)[:-2])).rowcount == 1
    _restart(project)
    assert photo(api, first)["decision"] == "NG"
    answer(api, second, "OK").raise_for_status()
    current = photo(api, second)["decision"], ledger(api, base)[key(second)]["verdict"]
    check("합격" not in current and "OK" not in current, current)


def test_no_file_left_to_move(floor):
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, "합격")
    original, = floor.out.rglob("*.png")
    original.unlink()
    count = floor.preview()
    percent(floor.api, floor.base, 100)
    live_copies.settle(floor.project, wait=None, join=True)
    assert not floor.files(part.run)
    check(count == 0, count)


def test_closed_undo_history_for_inspector(reviewers):
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo

    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    answer(api, run, "NG").raise_for_status()
    undo(api, run, summary, 2).raise_for_status()
    a, b = (ledger(client, base)[key(run)] for client in (api, other))
    assert a["verdict"] == b["verdict"] == "재검"
    assert a["recordedVerdict"] == "합격" and not a.get("secondCheck")
    check(b.get("recordedVerdict") == a["recordedVerdict"], b.get("recordedVerdict"))


def test_copy_after_receipt_goes_away(floor):
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, "합격")
    path = receipt(floor.project, part.run)
    saved = path.with_suffix(".saved")
    path.rename(saved)
    try:
        assert ledger(floor.api, floor.base)[key(part.run)]["verdict"] == "재검"
        live_copies._compare_at.pop(str(store.v2_dir(floor.project)), None)
        live_copies.settle(floor.project, retry=True, wait=None)
        folders = floor.files(part.run)
    finally:
        saved.rename(path)
    check(folders == [(1, "재검")], folders)


def check_missing_catalogue(project, run):
    import json

    from backend.api.v2 import decision_records, pass_stops

    with decision_records.connection(store.v2_dir(project)) as db:
        raw, = db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()
        row = json.loads(raw)
        why = pass_stops.Stops(project, {}, db).reason(row)
        assert why == pass_stops.UNREADABLE
        assert pass_stops.current(row["verdict"], why) == "재검"


def test_missing_catalogue_after_restart(floor):
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, "합격")
    path = store.v2_dir(floor.project) / "catalog.sqlite"
    saved = path.with_suffix(".saved")
    path.rename(saved)
    try:
        _restart(floor.project)
        check_missing_catalogue(floor.project, part.run)
        live_copies.settle(floor.project, retry=True, wait=None, start=True)
        folders = floor.files(part.run)
    finally:
        saved.rename(path)
    check(folders == [(1, "재검")], folders)


def test_notice_after_restart_with_no_receipt(reviewers, monkeypatch):
    from backend.api.v2 import notice_follow

    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1:] == ["합격"]
    before = len(case.receiver.verdicts(run))
    path = receipt(project, run)
    saved = path.with_suffix(".saved")
    path.rename(saved)
    try:
        _restart(project)
        for _ in range(2):
            notice_follow._seen.pop(str(store.v2_dir(project)), None)
            drain(case)
        assert ledger(api, base)[key(run)]["verdict"] == "재검"
        received = case.receiver.verdicts(run)[before:]
    finally:
        saved.rename(path)
    check(received == ["재검"], received)


def sent(case):
    """Nothing is left to send. The sender of the server takes notices too: while it holds one, ``drain`` finds nothing to do."""
    until(lambda: drain(case) or not case.receiver.queued())


def test_reject_and_agreement_follow_after_restart(floor, monkeypatch):
    case = SimpleNamespace(receiver=Receiver(monkeypatch, floor.project))
    percent(floor.api, floor.base, 100)
    part = floor.copied("watch")
    floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
    floor.say(part, "OK")
    floor.second(part, "OK")
    sent(case)
    floor.check(part, "합격", copies=2)
    assert case.receiver.verdicts(part.run)[-1:] == ["합격"]
    before = len(case.receiver.verdicts(part.run))
    floor.say(part, "NG")
    _restart(floor.project)
    sent(case)
    floor.check(part, "불합격", copies=2)
    received = case.receiver.verdicts(part.run)[before:]
    check(received == ["불합격"], received)


def test_notice_after_restart_with_no_catalogue(reviewers, monkeypatch):
    from backend.api.v2 import notice_follow

    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1:] == ["합격"]
    before = len(case.receiver.verdicts(run))
    path = store.v2_dir(project) / "catalog.sqlite"
    saved = path.with_suffix(".saved")
    path.rename(saved)
    try:
        _restart(project)
        check_missing_catalogue(project, run)
        for _ in range(2):
            notice_follow._seen.pop(str(store.v2_dir(project)), None)
            drain(case)
        received = case.receiver.verdicts(run)[before:]
    finally:
        saved.rename(path)
    check(received == ["재검"], received)


def test_late_rename_after_a_reject(floor, monkeypatch):
    """Use the real move time limit. Only the destination folder takes longer to answer."""
    import threading

    part, real = floor.copied("watch"), live_copies._into
    entered, resume, finished = threading.Event(), threading.Event(), threading.Event()
    replies = []

    def slow(parent, name, places, target):
        if target != "합격":
            return real(parent, name, places, target)
        entered.set()
        try:
            assert resume.wait(30)
            return real(parent, name, places, target)
        finally:
            finished.set()

    def reject():
        floor.say(part, "NG", floor.other)
        replies.append(True)

    monkeypatch.setattr(live_copies, "_into", slow)
    other = threading.Thread(target=reject)
    try:
        floor.say(part, "OK")
        assert entered.wait(10)
        other.start()
        other.join(live_copies.LOCKED_SECONDS + 4)
        saved_first = bool(replies)
        if saved_first:
            assert floor.said(part) == "불합격"
            assert floor.on_its_way(part)
    finally:
        resume.set()
        if other.ident is not None:
            other.join(30)
    assert finished.wait(10) and replies
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.said(part) == "불합격"
    folders = floor.files(part.run)
    check(folders == [(1, "불합격")], (saved_first, folders))


@pytest.mark.usefixtures("opened_release")
@finding("JR13 (R16) 보고서 마지막 쓰기 동안 라인 재요청이 기본 제한 시간을 넘깁니다")
def test_line_waits_during_the_last_report_write(reviewers, line, monkeypatch):
    """Pause at the last write, the third, for the default seven seconds of the gateway."""
    import threading

    from backend.api.v2 import report_files
    from backend.tests.test_check_and_publication_2026_12_23 import finished

    api, _, base, project = reviewers
    _, resend = line
    run, _ = first_pass(api, base)
    write, writes, replies, waiting = report_files.write_xlsx, [], [], []
    started = threading.Event()

    def request():
        started.set()
        replies.append(resend().status_code)

    caller = threading.Thread(target=request)

    def written(*args):
        writes.append(True)
        if len(writes) < 3:   # the last one is under the project's lock, where a change by this thread would wait
            percent(api, base, 100 if len(writes) % 2 else 0)
        elif len(writes) == 3:
            caller.start()
            assert started.wait(10)
            caller.join(7.1)
            waiting.append(caller.is_alive())
        return write(*args)

    monkeypatch.setattr(report_files, "write_xlsx", written)
    job = finished(api, base, api.post(run + "/reports").raise_for_status().json())
    if caller.ident is not None:
        caller.join(30)
    assert job["state"] == "completed" and replies == [200] and len(writes) == 3
    check(waiting == [False], waiting)
