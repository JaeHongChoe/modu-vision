"""Checks of the last verdict changes. Only a comparison at the end can be an expected failure."""
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records, inspection, live_copies, notice_follow, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    a_round_of_the_loop, floor, folders, forgotten,
)
from backend.tests.test_crosscheck_join_recheck_2_2026_12_23 import pages
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, first_pass, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, later, vote
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, reviewers  # noqa: F401
from backend.tests.test_deleted_reject_2026_12_23 import deleted, rejected_and_deleted
from backend.tests.test_notice_follow_2026_12_23 import SECOND, drain, move
from backend.tests.test_one_project_stops_no_start_2026_12_23 import (  # noqa: F401
    files_of, no_json, pages_of_home, plant as site, put_back, settings_are,
)
from backend.tests.test_record_recovery_2026_12_23 import answer, book, key, lose, pair
from backend.tests.test_settled_agreement_2026_12_23 import TWO_GOODS, inspected, plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unmatched_records_2026_12_23 import day
from backend.tests.test_verdict_enumeration import _copy, _put_back
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver


def test_deleted_reject_with_one_unreadable_entry(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    with book(project) as db:
        assert db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory[#-1]',7) "
                          "where id=?", (key(first),)).rowcount == 1
        assert db.execute("select decision from mes.photo_decisions where run=?", (run_id(first),)).fetchone()[0] == "NG"
    deleted(api, first)
    assert ledger(api, base)[key(first)]["verdict"] == "불합격"
    answer(api, second, "OK").raise_for_status()
    seen = [ledger(api, base)[key(second)]["verdict"]]
    _restart(project)
    seen.append(ledger(api, base)[key(second)]["verdict"])
    check("합격" not in seen, seen)


def test_deleted_reject_after_loss_of_one_index_row(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    deleted(api, first)
    answer(api, second, "OK").raise_for_status()
    assert ledger(api, base)[key(second)]["verdict"] == "재검"
    with book(project) as db:
        assert db.execute("delete from mes.deleted_words where run=?", (run_id(first),)).rowcount == 1
    _restart(project)
    rows = ledger(api, base)
    assert rows[key(first)]["verdict"] == "불합격"
    seen = rows[key(second)]["verdict"], photo(api, second)["decision"]
    check("합격" not in seen and "OK" not in seen, seen)


def test_author_no_longer_in_the_project(reviewers, team):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    deleted(api, first)
    member = next(u["id"] for u in team[0].state.accounts.users() if not u["administrator"])
    preview = api.get(base + "/access").raise_for_status().json()
    api.put(base + "/access", json=dict(mode="assigned", losingAccess=preview["losingAccess"])).raise_for_status()
    api.put(base + "/access/assignment", json=dict(userId=member, role=None)).raise_for_status()
    api.patch(f"/api/session/users/{member}", json=dict(disabled=True)).raise_for_status()
    _restart(project)
    answer(api, second, "OK").raise_for_status()
    seen = ledger(api, base)[key(second)]["verdict"]
    check(seen == "재검", seen)


def test_disagreement_in_a_deleted_inspection(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    vote(other, base, run, "NG")
    assert ledger(api, base)[key(run)]["verdict"] != "합격"
    deleted(api, run)
    percent(api, base, 0)
    _restart(project)
    current, _ = first_pass(api, base)
    seen = ledger(api, base)[key(current)]["verdict"]
    check(seen == "재검", seen)


def test_one_of_two_rejecting_people_changes_their_word(reviewers):
    api, other, base, project = reviewers
    percent(api, base, 100)
    run = later(api, base)
    answer(api, run, "NG").raise_for_status()
    vote(other, base, run, "NG")
    assert ledger(api, base)[key(run)]["verdict"] == "불합격"
    deleted(api, run)
    percent(api, base, 0)
    _restart(project)
    current, _ = first_pass(api, base)
    seen = ledger(api, base)[key(current)]["verdict"]
    check(seen == "재검", seen)


def test_same_author_takes_back_a_later_good_after_restart(floor):
    rejected_and_deleted(floor)
    part = floor.copied("watch")
    floor.say(part, "OK", floor.other)
    floor.check(part, "합격")
    _restart(floor.project)
    floor.say(part, None, floor.other)
    third = floor.copied("watch", "later.png")
    floor.say(third, "OK")
    a_round_of_the_loop(floor.project)
    live_copies.settle(floor.project, wait=None, join=True)
    seen = floor.said(third), floor.files(third.run)
    check(seen == ("재검", [(1, "재검")]), seen)


def test_no_author_on_a_settlement(plant):
    import re

    from backend.tests.test_check_and_publication_2026_12_23 import finished

    api, base = plant.manager, plant.base
    run = inspected(plant, *TWO_GOODS)
    percent(api, base, 100)
    assert ledger(api, base)[key(run)]["verdict"] == "합격"
    with book(plant.project) as db:
        assert db.execute("update mes.decisions set body=json_remove(body,'$.overrideHistory[#-1].actor') "
                          "where id=?", (key(run),)).rowcount == 1
    seen = []
    for setting in (100, 0):
        if not setting:
            percent(api, base, 0)
        record = ledger(api, base)[key(run)]
        opened = api.get(run + "/photos?after=0&limit=1").raise_for_status().json()["items"][0]
        job = finished(api, base, api.post(run + "/reports").raise_for_status().json())
        assert job["state"] == "completed"
        text = api.get(job["downloadUrls"]["html"]).raise_for_status().text
        cells = next(re.findall(r"<td[^>]*>(.*?)</td>", row) for row in text.split("</tr>") if ">part.png</td>" in row)
        seen.append((record["verdict"], opened["decision"], cells[4], day(api, base)["passed"],
                     api.get(run).json()["counts"].get("OK", 0)))
    check(seen == [("재검", "REVIEW", "재검", 0, 0)] * 2, seen)


@pytest.mark.parametrize("revision", ["1", "unknown"])
def test_a_revision_stored_as_text(plant, revision):
    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    with book(plant.project) as db:
        assert db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory[#-1].revision',?) "
                          "where id=?", (revision, key(run))).rowcount == 1
    seen = []
    for setting in (100, 0):
        if not setting:
            percent(api, base, 0)
        seen.append((ledger(api, base)[key(run)]["verdict"], photo(api, run)["decision"], day(api, base)["passed"]))
    check(seen == [("재검", "REVIEW", 0)] * 2, seen)


def test_empty_claim_can_be_taken_again(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"))
    item = f"second/inspection/{key(run)}/1"
    with store.transaction(plant.project) as state:
        state.setdefault("reviewClaims", {})[item] = {}
    try:
        errors = pages(plant)
    except TypeError:
        errors = "TypeError"
    try:
        # An inspector takes it by the number their list gives; the claim is kept under the one of the second check.
        result = plant.second.post(plant.base + "/review/actions", json=dict(item=f"inspection/{key(run)}", action="claim")).status_code
    except TypeError:
        result = "TypeError"
    check(not errors and result == 200, (errors, result))


@pytest.mark.parametrize("field", ["key", "config"])
def test_one_field_of_an_assignment_is_missing(plant, field):
    api, base = plant.manager, plant.base
    run = inspected(plant, ("first", "OK"))
    with book(plant.project) as db:
        assert db.execute("select json_type(body,?) from mes.decisions where id=?",
                          ("$.fieldAssignment." + field, key(run))).fetchone()[0]
        db.execute("update mes.decisions set body=json_remove(body,?) where id=?",
                   ("$.fieldAssignment." + field, key(run)))
    seen = [ledger(api, base)[key(run)]["verdict"], day(api, base)["passed"]]
    for value in (100, 0):
        try:
            percent(api, base, value)
        except KeyError as exc:
            assert exc.args == ("config",)
            seen.append("KeyError")
        seen.append(pages(plant))
    seen.append(photo(api, run)["decision"])
    check(seen == ["재검", 0, {}, {}, "REVIEW"], seen)


def test_different_representations_of_a_blank_actor(plant):
    api, base = plant.manager, plant.base
    run = inspected(plant, ("first", "OK"))
    with book(plant.project) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory[#-1].actor',?) where id=?",
                   ("\t", key(run)))
    seen = ledger(api, base)[key(run)]["verdict"], photo(api, run)["decision"], day(api, base)["passed"]
    check(seen == ("재검", "REVIEW", 0), seen)


def test_deleted_inspection_file_restored_from_backup(reviewers):
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import receipt

    api, _, base, project = reviewers
    first, second = pair(reviewers)
    path = receipt(project, first)
    saved = _copy(path)
    deleted(api, first)
    path.parent.mkdir(exist_ok=True)
    _put_back(saved, path)
    saved.close()
    _restart(project, upgrade=True)
    answer(api, second, "OK").raise_for_status()
    seen = ledger(api, base)[key(second)]["verdict"]
    check(seen == "재검", seen)


def test_verdict_stored_once_after_comparison(reviewers, monkeypatch):
    api, other, base, project = reviewers
    first, second = later(api, base), later(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    older = _copy(path)
    previous = path.with_suffix(".previous")
    _put_back(older, previous)
    older.close()
    answer(other, first, "NG").raise_for_status()
    assert carried.idle(30)
    begin = decision_records.begin_run_write

    def replace(db, root):
        if root.name == run_id(second) and previous.exists():
            previous.replace(path)
        return begin(db, root)

    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "begin_run_write", replace)
        result = answer(api, second, "OK")
    assert not previous.exists()
    with inspection.connection(inspection.home(project) / run_id(second)) as db:
        exists = db.execute("select 1 from sqlite_master where name='decisions'").fetchone()
        count = db.execute("select count(*) from decisions where pid=1").fetchone()[0] if exists else 0
    carried.ensure(project)
    latest = answer(api, second, "OK")
    row = ledger(api, base)[key(second)]
    seen = (result.status_code, result.json().get("code"), count, latest.status_code, row["verdict"],
            len(row["overrideHistory"]))
    check(seen == (503, "upgrade_check_running", 0, 200, "재검", 1), seen)


def test_receipt_for_an_old_rejected_copy(floor, monkeypatch):
    part = floor.copied("sorted")
    floor.say(part, "NG")
    floor.check(part, "불합격")
    with monkeypatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, "OK")
    assert folders(floor) == ["불합격"] and floor.said(part) == "합격"
    forgotten(floor, "an upgrade")
    seen = [folders(floor)]
    for value in (100, 0):
        percent(floor.api, floor.base, value)
        a_round_of_the_loop(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        seen.append(folders(floor))
    check(seen == [["불합격"]] * 3, seen)


def test_notice_to_the_new_address_when_a_row_is_gone(reviewers, monkeypatch):
    api, _, base, project = reviewers
    case = SimpleNamespace(api=api, base=base, receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    before = case.receiver.verdicts(run)
    assert before[-1] == "합격"
    lose(project, key(run))
    seen = []
    post = case.receiver.post
    monkeypatch.setattr(decision_records.webhook_transport, "post", lambda url, *rest: seen.append(url == SECOND) or post(url, *rest))
    move(case, SECOND, monkeypatch=monkeypatch)
    for _ in range(2):
        notice_follow._seen.pop(str(store.v2_dir(project)), None)
        drain(case)
    current = case.receiver.verdicts(run)[len(before):]
    assert photo(api, run)["decision"] == "REVIEW"
    check(current == ["재검"] and all(seen), (current, seen))


def test_lost_row_recovered_at_start(reviewers, monkeypatch):
    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1] == "합격"
    lose(project, key(run))
    _restart(project, service=True)
    for _ in range(2):
        notice_follow._seen.pop(str(store.v2_dir(project)), None)
        drain(case)
    now = ledger(api, base)[key(run)]["verdict"]
    heard = case.receiver.verdicts(run)
    check(heard[-1] == now, (heard, now))


@pytest.mark.parametrize("body", ["[]", "3", "null", "empty file"])
def test_two_rounds_and_return_of_settings(team, floor, monkeypatch, body):  # noqa: F811
    import threading

    sender, owner = decision_records.deliver, threading.current_thread()
    monkeypatch.setattr(decision_records, "deliver", lambda directory: threading.current_thread() is owner and sender(directory))
    case = SimpleNamespace(receiver=Receiver(monkeypatch, floor.project))
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, "합격")
    drain(case)
    before = len(case.receiver.verdicts(part.run))
    assert case.receiver.verdicts(part.run)[-1] == "합격"
    # The server's loops read the settings while this test replaces their file under them: they end first.
    server = team[0].state.core.state
    server.inspection_shutdown.set()
    for thread in server.inspection_threads:
        thread.join(60)
        assert not thread.is_alive(), thread.name
    part.settings = store.v2_dir(floor.project) / "catalog.sqlite"
    saved = files_of(part)
    shown = []

    def damage():
        if body == "empty file":
            for path in part.settings.parent.glob("catalog.sqlite-*"):
                path.unlink()
            part.settings.write_bytes(b"")
        else:
            settings_are(part, body)

    def compare():
        a_round_of_the_loop(floor.project)
        drain(case)
        shown.append(floor.files(part.run))

    try:
        damage()
        compare()
        put_back(part, saved)
        compare()
        damage()
        compare()
        compare()
        compare()
    finally:
        put_back(part, saved)
    compare()
    heard = case.receiver.verdicts(part.run)[before:]
    check(shown == [[(1, "합격")]] * 3 + [[(1, "재검")]] * 2 + [[(1, "합격")]]
          and heard == ["재검", "합격"], (shown, heard))


def test_unknown_location_of_an_old_download(floor, monkeypatch):
    run, summary = floor.inspected()
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(part, "OK")
    floor.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    floor.check(part, "합격")
    floor.say(part, None)
    floor.check(part, "재검")
    with monkeypatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, "OK")
    assert folders(floor) == ["재검"] and floor.said(part) == "합격"
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        assert db.execute("update export_copies set label=null").rowcount == 1
        db.commit()
    forgotten(floor, "a lost ledger")
    seen = [folders(floor)]
    for value in (100, 0):
        percent(floor.api, floor.base, value)
        a_round_of_the_loop(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        seen.append(folders(floor))
    check(seen == [["재검"]] * 3, seen)


@pytest.mark.usefixtures("opened_release")
def test_text_in_place_of_a_boolean(reviewers, monkeypatch):
    from backend.tests.test_crosscheck_verdict import allow_exception, model_pass, stand_in
    from backend.tests.test_unreadable_evidence_2026_12_23 import OTHER, PART, SAME_NAME, inspect, words

    api, _, base, project = reviewers
    allow_exception(api, base)
    stand_in(monkeypatch, model_pass)
    run, _ = inspect(api, base, PART)
    assert words(api, base, run) == ["합격"]
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        db.execute("update evidence set details=json_set(details,'$.needsReview','false')")
        db.commit()
    again, _ = inspect(api, base, PART, SAME_NAME, OTHER)
    seen = words(api, base, again)
    check(seen == ["재검", "재검", "합격"], seen)


def more_projects(site):
    for n in range(4):
        site.client.post("/api/v2/projects", json=dict(name=f"More {n}", task="classification")).raise_for_status()
    listed = [item["projectId"] for item in site.client.get("/api/v2/home").raise_for_status().json()["items"]]
    assert len(listed) == 6
    return listed


def part_at(site, pid):
    path, = (folder for folder in site.odd.settings.parent.parent.parent.iterdir() if folder.name.endswith(pid))
    return SimpleNamespace(settings=path / "v2" / "catalog.sqlite")


def test_home_when_a_project_stops_between_two_pages(site):
    listed = more_projects(site)
    api = site.client
    first = api.get("/api/v2/home?limit=2").raise_for_status().json()
    assert [i["projectId"] for i in first["items"]] == listed[:2]
    part = part_at(site, listed[0])
    saved = files_of(part)
    try:
        no_json(part)
        second = api.get("/api/v2/home?limit=2&offset=2").raise_for_status().json()
        last = api.get("/api/v2/home?limit=2&offset=4").raise_for_status().json()
        assert listed[0] in [notice["projectId"] for notice in second["stoppedProjects"]]
        got = {item["projectId"] for page in (first, second, last) for item in page["items"]}
    finally:
        put_back(part, saved)
    missing = [n for n, pid in enumerate(listed) if pid not in got]
    check(not missing, missing)


def test_home_first_last_and_page_edges(site):
    listed = more_projects(site)
    results = []
    for n in (0, 1, 2, 5):
        part = part_at(site, listed[n])
        saved = files_of(part)
        try:
            no_json(part)
            for limit in (2, 5):
                result = pages_of_home(site.client, limit)
                seen = [i["projectId"] for page in result for i in page["items"]]
                notes = {note["noticeKey"]: note["projectId"] for page in result for note in page["stoppedProjects"]}
                results.append((seen == listed[:n] + listed[n + 1:], list(notes.values()) == [listed[n]]))
        finally:
            put_back(part, saved)
    check(all(items and notes for items, notes in results), results)


def test_two_stopped_projects_and_a_reader_of_neither(site, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN, PASSWORD, login

    reader = site.app.state.accounts.create_user("reader", PASSWORD)
    more_projects(site)
    for part in (site.odd, site.other):
        access = site.client.get(part.base + "/access").raise_for_status().json()
        site.client.put(part.base + "/access", json=dict(mode="assigned", losingAccess=access["losingAccess"])).raise_for_status()
    api = TestClient(site.app, base_url=ORIGIN)
    try:
        api.headers.update(login(api, reader["username"]))
        held = {site.odd.project["id"], site.other.project["id"]}
        original = carried.start_check

        def fail(project, **kwargs):
            if project["id"] in held:
                raise RuntimeError("comparison not ready")
            return original(project, **kwargs)

        monkeypatch.setattr(carried, "start_check", fail)
        site.restarted(lambda: None)
        until(lambda: all(site.folder(p) == "재검" for p in (site.odd, site.other)), 30)
        admin = pages_of_home(site.client, 2)
        notices = {n["noticeKey"]: n["projectId"] for page in admin for n in page["stoppedProjects"]}
        assert set(notices.values()) == held
        seen = pages_of_home(api, 2)
        leaks = [n for page in seen for n in page["stoppedProjects"]]
        shown = [i["projectId"] for page in seen for i in page["items"]]
        check(not leaks and not held.intersection(shown), (len(leaks), len(shown)))
    finally:
        api.close()


def test_start_fails_at_alternating_steps(site, monkeypatch):
    part, api = site.odd, site.client
    receiver = Receiver(monkeypatch, part.project)
    for word, want in (("NG", "불합격"), ("OK", "합격")):
        answer(api, part.run, word).raise_for_status()
        until(lambda: receiver.verdicts(part.run)[-1:] == [want], 30)
    until(lambda: site.folder(part) == "합격", 30)
    before = len(receiver.verdicts(part.run))
    recover, resume, into = inspection.recover_staging, inspection.resume_inspections, live_copies._into
    failures, moved = [], []

    def early(project):
        if project["id"] == part.project["id"] and len(failures) % 2 == 0:
            failures.append("early")
            raise RuntimeError("first step")
        return recover(project)

    def late(app, request, project):
        if project["id"] == part.project["id"]:
            failures.append("late")
            raise RuntimeError("last step")
        return resume(app, request, project)

    names = {p.name for p in part.copy.rglob("*.png")}

    def moved_to(parent, name, places, target):
        outcome = into(parent, name, places, target)
        if name in names:
            moved.append(outcome[2])
        return outcome

    def previous_version():
        with book(part.project) as db:
            db.execute("update mes.carry_index set version=version-1 where id=1")

    monkeypatch.setattr(inspection, "recover_staging", early)
    monkeypatch.setattr(inspection, "resume_inspections", late)
    monkeypatch.setattr(live_copies, "_into", moved_to)
    site.restarted(previous_version)
    until(lambda: len(failures) >= 5 and site.folder(part) == "재검", 60)
    refused = api.post(part.run + "/photos/1/decision", json=dict(decision="NG", revision=3, visibleMs=700))
    site.works(site.other)
    heard = receiver.verdicts(part.run)[before:]
    check(refused.status_code == 503 and heard == ["재검"] and "합격" not in moved, (refused.status_code, heard, moved))


def test_the_first_comparison_finds_two_passes_of_one_deleted_picture(reviewers, monkeypatch):
    from backend.tests.test_notice_follow_2026_12_23 import forget, numbers

    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    first, second = pair(reviewers)
    deleted(api, first)
    with book(project) as db:
        for table in ("deleted_words", "deleted_read"):
            assert db.execute(f"delete from mes.{table}").rowcount
    third = later(api, base)
    for run in (second, third):
        answer(api, run, "OK").raise_for_status()
        assert ledger(api, base)[key(run)]["verdict"] == "합격"
    case.record_id = key(second)
    forget(case)
    _restart(project, upgrade=True, service=True)
    drain(case)
    drain(case)
    records = ledger(api, base)
    seen = [records[key(run)]["verdict"] for run in (second, third)]
    counts = [notice["ended"] for notice in numbers(case)]
    check(seen == ["재검", "재검"] and counts == [2], (seen, counts))


def test_the_file_is_exchanged_after_the_writing_connection_opened(reviewers, monkeypatch):
    api, other, base, project = reviewers
    first, second = later(api, base), later(api, base)
    path = store.v2_dir(project) / decision_records.FILE
    saved = _copy(path)
    previous = path.with_suffix(".previous")
    _put_back(saved, previous)
    saved.close()
    answer(other, first, "NG").raise_for_status()
    assert carried.idle(30)
    begin = decision_records.begin_run_write

    def opened(db, root):
        begin(db, root)
        if root.name == run_id(second) and previous.exists():
            previous.replace(path)

    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "begin_run_write", opened)
        result = answer(api, second, "OK")
    assert not previous.exists()
    with inspection.connection(inspection.home(project) / run_id(second)) as db:
        exists = db.execute("select 1 from sqlite_master where name='decisions'").fetchone()
        count = db.execute("select count(*) from decisions where pid=1").fetchone()[0] if exists else 0
    seen = result.status_code, result.json().get("code"), count
    check(seen == (503, "upgrade_check_running", 0), seen)


def test_another_value_where_a_claim_names_the_owner(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"))
    item = f"second/inspection/{key(run)}/1"
    from fastapi.exceptions import ResponseValidationError

    action = dict(item=f"inspection/{key(run)}", action="claim")   # the number that an inspector's list gives
    path = plant.base + "/review/actions"
    owner = plant.second.post(path, json=action).raise_for_status().json()["claimedBy"]
    assert isinstance(owner, str) and owner
    with store.transaction(plant.project) as state:
        state["reviewClaims"][item]["owner"] = []
    out = []
    for suffix in ("", "?summary=true", "?includeClaimed=true"):
        try:
            out.append(plant.manager.get(plant.base + "/review" + suffix).status_code)
        except ResponseValidationError as exc:
            assert "claimedBy" in str(exc)
            out.append("invalid owner")
    try:
        result = plant.second.post(path, json=action)
        out.append(result.status_code)
    except ResponseValidationError as exc:
        assert "claimedBy" in str(exc)
        out.append("invalid owner")
    stored = store.read_state(plant.project)["reviewClaims"][item].get("owner")
    check(out == [200] * 4 and stored == owner, (out, stored == owner))


def test_one_log_for_each_failed_state(site, monkeypatch):
    from backend.api.v2 import at_rest, drift_watch

    seen, states = [], {}
    tick = drift_watch.tick
    targets = [store.v2_dir(p.project) for p in (site.odd, site.other)]

    def tick_once(directory):
        if directory in targets:
            seen.append(directory)
            if states.get(directory):
                raise ValueError(states[directory])
        return tick(directory)

    def rounds():
        seen.clear()
        until(lambda: all(seen.count(directory) >= 5 for directory in targets), 40)

    site.caplog.clear()
    monkeypatch.setattr(drift_watch, "tick", tick_once)
    # The loop that delivers makes these looks. It rests on a project in which nothing happens once a look has succeeded.
    monkeypatch.setattr(at_rest.Resting, "holds", lambda *_: False)
    for target in targets:
        states[target] = "first"
    rounds()
    states[targets[0]] = "changed"
    rounds()
    states[targets[1]] = None
    rounds()
    states[targets[1]] = "first"
    rounds()
    lines = [r for r in site.caplog.records if "Drift watch unavailable" in r.getMessage()]
    counts = [sum(p.project["id"] in r.getMessage() for r in lines) for p in (site.odd, site.other)]
    check(counts == [2, 2], counts)


def test_empty_history_of_a_persons_pass(plant):
    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    assert ledger(api, base)[key(run)]["verdict"] == "합격"
    with book(plant.project) as db:
        assert db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]')) "
                          "where id=? and json_extract(body,'$.humanVerdict')='OK'", (key(run),)).rowcount == 1
    seen = []
    for setting in (100, 0):
        if not setting:
            percent(api, base, 0)
        seen.append((ledger(api, base)[key(run)]["verdict"], photo(api, run)["decision"], day(api, base)["passed"]))
    check(seen == [("재검", "REVIEW", 0)] * 2, seen)
