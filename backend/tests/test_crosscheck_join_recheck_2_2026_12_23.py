"""Joined verdict repairs. Only a final comparison may be marked as an expected failure."""
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, ledger_mark, live_copies, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import a_round_of_the_loop, floor  # noqa: F401
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, later
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, reviewers  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import answer, book, key, lose, pair
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def test_deleted_inspection_with_a_reject(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    api.post(first + "/archive", json={}).raise_for_status()
    api.delete(first).raise_for_status()
    _restart(project)
    assert ledger(api, base)[key(first)]["verdict"] == "불합격"
    answer(api, second, "OK").raise_for_status()
    views = photo(api, second)["decision"], ledger(api, base)[key(second)]["verdict"]
    check("OK" not in views and "합격" not in views, views)


def test_no_actor_in_the_last_opinion(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "합격"
    with book(plant.project) as db:
        assert db.execute("update mes.decisions set body=json_remove(body,'$.overrideHistory[#-1].actor') "
                          "where id=?", (key(run),)).rowcount == 1
    seen = []
    for value in (100, 0):
        if not value:
            percent(plant.manager, plant.base, value)
        record = ledger(plant.manager, plant.base)[key(run)]
        seen.append((record["verdict"], photo(plant.manager, run)["decision"]))
    check(seen == [("재검", "REVIEW")] * 2, seen)


def pages(plant):
    result = {}
    for path in ("/api/v2/projects", plant.base, plant.base + "/review/settings", plant.base + "/review",
                 plant.base + "/review?summary=true", plant.base + "/operations-status", plant.base + "/decisions"):
        try:
            result[path] = plant.manager.get(path).status_code
        except (KeyError, ValueError, AttributeError) as exc:
            result[path] = type(exc).__name__
    return {path: value for path, value in result.items() if value != 200}


def test_one_assignment_with_a_damaged_key(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    assert pages(plant) == {}
    with book(plant.project) as db:
        db.execute("delete from mes.field_review_state")
        assert db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment.key','[') "
                          "where id=?", (key(run),)).rowcount == 1
    failures = pages(plant)
    check(not failures, failures)


def take(plant, run):
    """The second person takes the waiting decision by the number their list gives. A pass is an ordinary re-check there: the
    claim is kept under the number of the second check, which they are not told. A reject is told to everybody."""
    listed = [i["id"] for i in plant.second.get(plant.base + "/review").raise_for_status().json()["items"]]
    if photo(plant.manager, run)["decision"] == "NG":
        item, = [i for i in listed if i.startswith(f"second/inspection/{key(run)}/")]
        assert f"inspection/{key(run)}" not in listed, listed
    else:
        item = f"inspection/{key(run)}"
        assert item in listed and not any(i.startswith("second/") for i in listed), listed
    return plant.second.post(plant.base + "/review/actions", json=dict(item=item, action="claim")).raise_for_status().json()


def test_claim_with_no_time(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"))
    item = f"second/inspection/{key(run)}/1"
    take(plant, run)
    assert pages(plant) == {}
    with store.transaction(plant.project) as state:
        del state["reviewClaims"][item]["at"]
    failures = pages(plant)
    check(not failures, failures)


@pytest.mark.parametrize("kept_store", ["index", "facts", "ledger"])
def test_reject_in_only_one_store(reviewers, kept_store):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    third = later(api, base)
    lose(project, key(first), row=kept_store != "ledger", index=kept_store != "index", facts=kept_store != "facts")
    _restart(project)
    assert photo(api, first)["decision"] == "NG"
    for run in (second, third):
        answer(api, run, "OK").raise_for_status()
    states = [ledger(api, base)[key(run)]["verdict"] for run in (second, third)]
    check("합격" not in states, states)


def test_assistant_approval_moves_both_copies(floor, team):
    from backend.api.v2 import second_check_raise
    from backend.tests.test_assistant_product_journeys import respond, start_journey, wait

    part = floor.copied("watch")
    floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
    floor.say(part, "OK")
    floor.check(part, "합격", copies=2)
    results = []
    for setting, want in ((100, "재검"), (0, "합격")):
        pid = floor.project["id"]
        steps = [("review_settings", dict(project_id=pid, body=dict(secondCheckPercent=setting))),
                 ("final", dict(text="설정을 확인하십시오."))]
        rid, _ = start_journey(team, "두 사람 확인 설정을 변경하십시오.", steps, project=pid)
        event = wait(floor.api, rid, "approval", "failed")["events"][-1]
        assert event["tool"] == "review_settings"
        if setting:
            respond(floor.api, rid, "approval", event, approve=True)
            wait(floor.api, rid, "done")
        else:   # R148: one person's pass would stand by it, so the settings page turns the check off
            assert (event["type"], event["reason"]) == ("error", "assistant_own_page"), event
            floor.api.put(f"/api/v2/projects/{pid}/review/settings", json=dict(secondCheckPercent=0)).raise_for_status()
            live_copies.settle(floor.project, wait=None, join=True)   # into the pass folder they go behind the answer
        state = store.metadata(floor.project)[0]
        assert state["secondCheckPercent"] == setting
        results.append((second_check_raise.FOLLOW in state, floor.files(part.run), want))
    check(all(not intent and files == [(1, want)] * 2 for intent, files, want in results), results)


def test_alternating_settings_reads(floor, monkeypatch):
    from backend.tests.test_copy_folders_follow_2026_12_23 import unreadable

    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, "합격")
    seen = []
    for unavailable in (True, False, True, False, True, True, False):
        with monkeypatch.context() as patch:
            if unavailable:
                unreadable(patch)
            a_round_of_the_loop(floor.project)
            seen.append(floor.files(part.run))
    check(seen == [[(1, "합격")]] * 5 + [[(1, "재검")], [(1, "합격")]], seen)


def test_delayed_download_rename_after_reject_and_undo(floor, monkeypatch):
    import threading

    from backend.tests.test_crosscheck_paths import until

    part = floor.copied("sorted")
    entered, release = threading.Event(), threading.Event()
    original = live_copies._rename
    monkeypatch.setattr(live_copies, "LOCKED_SECONDS", .3)
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0)

    def delayed(*args, **kwargs):
        if threading.current_thread().name == "PassCopyMove" and not entered.is_set():
            entered.set()
            assert release.wait(40)
        return original(*args, **kwargs)

    monkeypatch.setattr(live_copies, "_rename", delayed)
    try:
        floor.say(part, "OK")
        assert entered.wait(10)
        until(lambda: floor.issues() and live_copies._stuck, 10)
        floor.say(part, "NG")
        floor.say(part, None)
        assert floor.said(part) == "재검"
        assert floor.on_its_way(part)
    finally:
        release.set()
    live_copies.settle(floor.project, wait=None, join=True)
    folders = floor.files(part.run)
    check(folders == [(1, "재검")], folders)


def test_damaged_inspection_then_older_file(reviewers):
    from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import receipt
    from backend.tests.test_verdict_enumeration import _copy, _put_back

    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    path = receipt(project, run)
    previous = _copy(path)
    answer(api, run, "NG").raise_for_status()
    assert ledger(api, base)[key(run)]["verdict"] == "불합격"
    path.rename(path.with_suffix(".saved"))
    path.write_bytes(b"incomplete")
    during = ledger(api, base)[key(run)]["verdict"]
    path.unlink()
    _put_back(previous, path)
    previous.close()
    before = ledger(api, base)[key(run)]["verdict"]
    _restart(project)
    current = photo(api, run)["decision"], ledger(api, base)[key(run)]["verdict"]
    check(during == before == "불합격" and current == ("NG", "불합격"), (during, before, current))


def test_same_manager_after_settlement(plant):
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo

    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "NG"), ("manager", "settle"))
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "재검"
    states = []
    for override in (False, True):
        result = says(plant.manager, run, "OK", override=override)
        assert result.status_code in (200, 409)
        states.append(ledger(plant.manager, plant.base)[key(run)]["verdict"])
    row = photo(plant.manager, run)
    undo(plant.manager, run, plant.manager.get(run).json(), row["decisionRevision"]).raise_for_status()
    _restart(plant.project)
    states.append(ledger(plant.manager, plant.base)[key(run)]["verdict"])
    check("합격" not in states, states)


def test_report_for_unmatched_photo(plant):
    import re

    from backend.tests.test_check_and_publication_2026_12_23 import finished
    from backend.tests.test_unmatched_records_2026_12_23 import day, entry, spoil

    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    spoil(plant, run, "the last entry is a number")
    seen = []
    for setting in (100, 0):
        if not setting:
            percent(api, base, 0)
            _restart(plant.project)
        assert ledger(api, base)[key(run)]["verdict"] == "재검"
        assert day(api, base)["unreadable"] == [key(run)]
        assert entry(plant.second, base, run) and entry(api, base, run)
        job = finished(api, base, api.post(run + "/reports").raise_for_status().json())
        assert job["state"] == "completed"
        text = api.get(job["downloadUrls"]["html"]).raise_for_status().text
        columns = next(re.findall(r"<td[^>]*>(.*?)</td>", row) for row in text.split("</tr>") if ">part.png</td>" in row)
        seen.append(columns[4])
    check(seen == ["재검", "재검"], seen)


def test_live_settings_that_are_not_an_object(floor):
    from backend.tests.test_one_project_stops_no_start_2026_12_23 import files_of, no_object, put_back

    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, "합격")
    part.settings = store.v2_dir(floor.project) / "catalog.sqlite"
    kept = files_of(part)
    try:
        no_object(part)
        for _ in range(3):
            a_round_of_the_loop(floor.project)
        folders = floor.files(part.run)
    finally:
        put_back(part, kept)
    check(folders == [(1, "재검")], folders)


def test_due_field_recount_with_an_unreadable_key(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    with book(plant.project) as db:
        assert db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment.key',json('[]')) "
                          "where id=?", (key(run),)).rowcount == 1
    with store.transaction(plant.project) as state:
        state["inspectionReviewRevision"] = "changed"
    failures = pages(plant)
    check(not failures, failures)


@contextmanager
def nobody_reads(path):
    """Whoever has the ledger open is done with it, and nobody of the server reads or writes it until the end."""
    with closing(sqlite3.connect(path, timeout=30, isolation_level=None)) as db:
        db.execute("begin exclusive")
        yield
        db.execute("rollback")


def write_over(path, content):
    """The content of a file in place: its number stays, and it is never empty on the way (``path.write_bytes`` empties it)."""
    with nobody_reads(path), path.open("r+b") as file:
        assert os.pwrite(file.fileno(), content, 0) == len(content)
        os.ftruncate(file.fileno(), len(content))


def an_older_ledger_in_the_same_file(floor, monkeypatch, *, opened=False, compared=False):
    """J2-5 (J3-16). ``opened``: a thread of the server opens the file while the copy that writes over it has emptied it and
    not written it yet; ``compared``: and a comparison is asked for before the copy goes on. The loops of the notices do that by themselves (several openings a second, without the project
    lock), so with ``path.write_bytes`` it was up to the machine which of the two cases was met."""
    from backend.api.v2 import carried

    told, real = [], carried.ledger_exchanged
    monkeypatch.setattr(carried, "ledger_exchanged", lambda directory: (told.append(Path(directory)), real(directory)))
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    path = store.v2_dir(floor.project) / decision_records.FILE
    first, summary = floor.inspected("first.png")
    assert carried.idle(30)
    with book(floor.project) as db:
        before = decision_records._shape(db, path)
        assert db.execute("pragma mes.journal_mode").fetchone()[0] != "wal"
    with nobody_reads(path):
        saved = path.read_bytes()
    floor.say(SimpleNamespace(run=first, id=run_id(first), summary=summary, pid=1), "NG", floor.other)
    assert ledger(floor.api, floor.base)[key(first)]["verdict"] == "불합격"
    assert carried.idle(30)
    with store.project_lock(floor.project):   # no comparison ends before the older ledger is whole
        if opened:
            write_over(path, b"")
            with pytest.raises(ledger_mark.EmptyLedger), book(floor.project):   # nothing is written into an emptied ledger
                pass
            if compared:   # and no comparison ends with it
                with pytest.raises(ledger_mark.EmptyLedger):
                    carried.ensure(floor.project)
                assert not carried.ready(floor.project)
        write_over(path, saved)
    with book(floor.project) as db:
        assert decision_records._shape(db, path)[:3] == before[:3]
    noticed = [path.parent] if opened else []
    assert list(dict.fromkeys(told)) == noticed, told
    until(lambda: floor.api.get(floor.base + "/decisions").status_code == 200, 30)
    part = floor.copied("sorted")
    floor.say(part, "OK")
    live_copies.settle(floor.project, wait=None, join=True)
    seen = floor.said(part), floor.files(part.run)
    assert photo(floor.api, first)["decision"] == "NG"
    assert list(dict.fromkeys(told)) == noticed, told   # no other failure than the last line is the expected one
    check(seen[0] != "합격" and seen[1] != [(1, "합격")], seen)
    return seen, ledger(floor.api, floor.base)[key(first)]["verdict"]


@finding("알려진 한계(limits.md의 원장 파일 교체): J2-5 같은 파일에 이전 원장을 복원하면 다른 검사에서 같은 사진이 합격입니다")
def test_older_ledger_rewritten_in_place(floor, monkeypatch):
    """The file number and the number of changes to the schema are the same, and nobody opened the file in between."""
    an_older_ledger_in_the_same_file(floor, monkeypatch, opened=False)


def test_older_ledger_rewritten_in_place_while_the_server_opens_it(floor, monkeypatch):
    """Whoever opens the emptied file sees another ledger: the records are compared with the inspections again."""
    seen, first = an_older_ledger_in_the_same_file(floor, monkeypatch, opened=True)
    assert seen == ("재검", [(1, "재검")]) and first == "불합격", (seen, first)


def test_older_ledger_rewritten_in_place_after_a_comparison_in_the_gap(floor, monkeypatch):
    """R79. A comparison that is asked for in the gap does not end with the emptied ledger, so the older one that follows is
    compared, although it has the same file number and the same number of changes to the schema."""
    seen, first = an_older_ledger_in_the_same_file(floor, monkeypatch, opened=True, compared=True)
    assert seen == ("재검", [(1, "재검")]) and first == "불합격", (seen, first)


def test_correction_for_a_lost_record_before_restart(reviewers, monkeypatch):
    from backend.api.v2 import notice_follow
    from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
    from backend.tests.test_notice_follow_2026_12_23 import drain
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1] == "합격"
    lose(project, key(run))
    for _ in range(2):
        notice_follow._seen.pop(str(store.v2_dir(project)), None)
        drain(case)
    current = photo(api, run)
    assert current["decision"] == "REVIEW"
    received = case.receiver.verdicts(run)
    check(received[-1:] == ["재검"], received)


def test_unreadable_history_during_first_start(plant):
    from backend.tests.test_unmatched_records_2026_12_23 import spoil

    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    other = inspected(plant, ("first", "OK"), ("second", "OK"))
    spoil(plant, run, "the last entry is a number")
    with book(plant.project) as db:
        db.execute("delete from mes.field_checks")
        db.execute("delete from mes.field_review_state")
    decision_records._sure.clear()
    _restart(plant.project, upgrade=True, service=True)
    errors = pages(plant)
    current = ledger(plant.manager, plant.base)
    pair_now = current[key(run)]["verdict"], current[key(other)]["verdict"]
    check(not errors and pair_now == ("재검", "합격"), (errors, pair_now))


def test_ledger_replaced_just_before_a_new_answer_is_saved(reviewers, monkeypatch):
    from backend.api.v2 import carried
    from backend.tests.test_verdict_enumeration import _copy, _put_back

    api, other, base, project = reviewers
    first, second = later(api, base), later(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    older = _copy(path)
    previous = path.with_suffix(".previous")
    _put_back(older, previous)
    older.close()
    answer(other, first, "NG").raise_for_status()
    assert carried.idle(30)
    assert ledger(api, base)[key(first)]["verdict"] == "불합격"
    begin = decision_records.begin_run_write
    exchanged = []

    def replace(db, root):
        if root.name == run_id(second) and not exchanged:
            previous.replace(path)
            exchanged.append(True)
        return begin(db, root)

    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "begin_run_write", replace)
        result = answer(api, second, "OK")
    assert exchanged and result.status_code in (200, 409, 503)
    reported = result.json()["decision"] if result.status_code == 200 else None
    _restart(project)
    seen = ledger(api, base)[key(second)]["verdict"]
    check(reported != "OK" and seen != "합격", (result.status_code, reported, seen))


def test_one_odd_claim_during_first_start(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"))
    item = f"second/inspection/{key(run)}/1"
    take(plant, run)
    with store.transaction(plant.project) as state:
        state["reviewClaims"][item]["at"] = "unknown"
    decision_records._sure.clear()
    _restart(plant.project, upgrade=True, service=True)
    failures = pages(plant)
    check(not failures, failures)


@finding("알려진 한계(limits.md의 사본 폴더): J2-7 불합격을 저장한 뒤 늦은 이동이 합격 폴더에 파일을 잠시 표시합니다")
def test_file_visible_when_a_delayed_rename_lands(floor, monkeypatch):
    """Read the folder as soon as the filesystem has committed the rename, before control returns."""
    import threading

    part = floor.copied("sorted")
    entered, release = threading.Event(), threading.Event()
    replace, observed = live_copies._rename, []
    monkeypatch.setattr(live_copies, "LOCKED_SECONDS", .3)
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0)

    def slow(*args, **kwargs):
        if threading.current_thread().name != "PassCopyMove" or entered.is_set():
            return replace(*args, **kwargs)
        entered.set()
        assert release.wait(40)
        result = replace(*args, **kwargs)
        observed.append([p.parent.name for p in floor.out.rglob("*.png")])
        return result

    monkeypatch.setattr(live_copies, "_rename", slow)
    try:
        floor.say(part, "OK")
        assert entered.wait(10)
        floor.say(part, "NG")
        assert floor.said(part) == "불합격"
        assert floor.on_its_way(part)
    finally:
        release.set()
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(1, "불합격")] and len(observed) == 1
    check("합격" not in observed[0], observed)


def test_an_earlier_copy_with_unknown_folder_during_two_settings_changes(floor, monkeypatch):
    from backend.api.v2 import inspection
    from backend.tests.test_copy_folders_follow_2026_12_23 import forgotten, folders

    part = floor.copied("watch")
    with monkeypatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, "OK")
    assert floor.said(part) == "합격" and folders(floor) == ["재검"]
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        db.execute("update snapshots set copiedLabel=null,copiedName=null")
        db.commit()
    forgotten(floor, "a lost ledger")
    seen = [folders(floor)]
    for value in (100, 0):
        percent(floor.api, floor.base, value)
        a_round_of_the_loop(floor.project)
        seen.append(folders(floor))
    check(seen == [["재검"]] * 3, seen)


@pytest.mark.usefixtures("opened_release")
def test_a_number_in_place_of_the_evidence_flag(reviewers, monkeypatch):
    from backend.api.v2 import inspection
    from backend.tests.test_crosscheck_verdict import allow_exception, model_pass, stand_in
    from backend.tests.test_unreadable_evidence_2026_12_23 import OTHER, PART, SAME_NAME, inspect, words

    api, _, base, project = reviewers
    allow_exception(api, base)
    stand_in(monkeypatch, model_pass)
    run, _ = inspect(api, base, PART)
    assert words(api, base, run) == ["합격"]
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        assert db.execute("update evidence set details=json_set(details,'$.needsReview',0) where pid=1").rowcount == 1
        assert db.execute("select json_type(details,'$.needsReview') from evidence where pid=1").fetchone()[0] == "integer"
        db.commit()
    again, _ = inspect(api, base, PART, SAME_NAME, OTHER)
    seen = words(api, base, again)
    check(seen == ["재검", "재검", "합격"], seen)


def test_one_of_two_files_taken_before_the_change(floor, monkeypatch):
    from backend.tests.test_notice_follow_2026_12_23 import drain
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    # Only drain() runs the real sender during this test.
    import threading

    deliver = decision_records.deliver
    owner = threading.current_thread()
    monkeypatch.setattr(decision_records, "deliver", lambda path: threading.current_thread() is owner and deliver(path))
    case = SimpleNamespace(receiver=Receiver(monkeypatch, floor.project))
    part = floor.copied("watch")
    floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
    floor.say(part, "OK")
    floor.check(part, "합격", copies=2)
    drain(case)
    assert case.receiver.verdicts(part.run)[-1:] == ["합격"]
    next(floor.out.rglob("*.png")).unlink()
    floor.api.post(part.run + "/archive", json={}).raise_for_status()
    floor.api.delete(part.run).raise_for_status()
    drain(case)
    assert floor.files(part.run) == [(1, "합격")]
    seen = []
    for value in (100, 0):
        summary = floor.api.get(floor.base + f"/review/settings/raise?percent={value}").raise_for_status().json()
        before = len(case.receiver.verdicts(part.run))
        percent(floor.api, floor.base, value)
        live_copies.settle(floor.project, wait=None, join=True)
        drain(case)
        seen.append((summary["passFolder"], summary["notices"], floor.files(part.run),
                     case.receiver.verdicts(part.run)[before:]))
    check(seen == [(1, 1, [(1, "재검")], ["재검"]), (1, 1, [(1, "합격")], ["합격"])], seen)


def test_settings_restored_between_rounds_of_the_sender(reviewers, monkeypatch):
    from backend.api.v2 import pass_stops
    from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
    from backend.tests.test_notice_follow_2026_12_23 import drain
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1:] == ["합격"]
    before = len(case.receiver.verdicts(run))
    seen = []
    for available in (False, True, False, True, False, False, True):
        with monkeypatch.context() as patch:
            if not available:
                patch.setattr(pass_stops, "settings_read", lambda project: False)
            pass_stops.settings_round(project)
            drain(case)
            seen.append(case.receiver.verdicts(run)[before:])
    check(seen == [[]] * 5 + [["재검"], ["재검", "합격"]], seen)


def test_change_the_setting_over_one_unknown_field_key(plant):
    run = inspected(plant, ("first", "OK"))
    with book(plant.project) as db:
        assert db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment.key',json('[]')) "
                          "where id=?", (key(run),)).rowcount == 1
        assert db.execute("select json_type(body,'$.fieldAssignment.key') from mes.decisions where id=?",
                          (key(run),)).fetchone()[0] == "array"
    try:
        result = plant.manager.put(plant.base + "/review/settings", json={"secondCheckPercent": 100}).status_code
    except TypeError as exc:
        result = type(exc).__name__
    errors = pages(plant)
    assert not errors
    check(result == 200, result)


def test_a_notice_when_settings_become_an_array(reviewers, monkeypatch):
    from backend.api.v2 import pass_stops, unstarted
    from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
    from backend.tests.test_notice_follow_2026_12_23 import drain
    from backend.tests.test_one_project_stops_no_start_2026_12_23 import files_of, no_object, put_back
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project), settings=store.v2_dir(project) / "catalog.sqlite")
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1:] == ["합격"]
    before = len(case.receiver.verdicts(run))
    kept = files_of(case)
    try:
        no_object(case)
        assert api.get(base + "/operations-status").raise_for_status().json()["stopped"]["reason"] == unstarted.SETTINGS
        assert api.get(base + "/decisions").status_code == 503
        for _ in range(3):
            pass_stops.settings_round(project)
            drain(case)
        seen = case.receiver.verdicts(run)[before:]
    finally:
        put_back(case, kept)
    check(seen == ["재검"], seen)


def test_one_field_assignment_that_is_not_an_object(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    assert not pages(plant)
    with book(plant.project) as db:
        assert db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment',json('[1]')) "
                          "where id=?", (key(run),)).rowcount == 1
    failures = pages(plant)
    check(not failures, failures)


def test_a_person_answers_after_starting_without_settings(floor, monkeypatch):
    from backend.api.v2 import carried
    from backend.tests.test_copy_folders_follow_2026_12_23 import unreadable

    part = floor.copied("sorted")
    with monkeypatch.context() as patch:
        unreadable(patch)
        _restart(floor.project)
        floor.say(part, "OK")
        a_round_of_the_loop(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        before = floor.files(part.run)
    carried.settings_back(floor.project)
    assert carried.idle(30)
    a_round_of_the_loop(floor.project)
    live_copies.settle(floor.project, wait=None, join=True)
    after = floor.files(part.run)
    check((before, after) == ([(1, "재검")], [(1, "합격")]), (before, after))


def test_two_slow_renames_of_the_same_download(floor, monkeypatch):
    import threading

    from backend.tests.test_crosscheck_paths import until

    part = floor.copied("sorted")
    original = live_copies._rename
    monkeypatch.setattr(live_copies, "LOCKED_SECONDS", .3)
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0)
    observations = []

    def one_move():
        entered, release = threading.Event(), threading.Event()

        def delayed(*args, **kwargs):
            if threading.current_thread().name == "PassCopyMove" and not entered.is_set():
                entered.set()
                assert release.wait(40)
            return original(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(live_copies, "_rename", delayed)
            try:
                floor.say(part, "OK")
                assert entered.wait(10)
                until(lambda: floor.issues() and live_copies._stuck, 10)
                floor.say(part, "NG")
                assert floor.said(part) == "불합격"
            finally:
                release.set()
            live_copies.settle(floor.project, wait=None, join=True)
            observations.append(floor.files(part.run))

    one_move()
    one_move()
    check(observations == [[(1, "불합격")]] * 2, observations)
