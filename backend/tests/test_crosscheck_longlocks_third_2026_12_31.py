"""Third reading of the long waits: LL10 to LL14 by one neighbour each, the namesake rule, the pages of a stopped project's
list, and what is said of a withdrawn pass whose file is not known to be out of the pass folder
(docs/rebuild/crosscheck-longlocks-2026-12-30.md)."""
import json
import os
import sqlite3
import threading
import time

import pytest

from backend import restore_notices
from backend.api.v2 import decision_records, inspection, live_copies, notice_follow, store
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    PASS, REJECT, REVIEW, _restart, finish_retry, floor, percent, stored_evaluation_pass, team,
)
from backend.tests.test_copy_moves_2026_12_24 import MINE, exchange_during_move, items, settled
from backend.tests.test_crosscheck_longlocks_second_2026_12_30 import Told, end_it, old_ledger, opened
from backend.tests.test_crosscheck_verdict import decide
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401
from backend.tests.test_released_folder_copies_2026_12_22 import released  # noqa: F401
from backend.tests.test_replaced_copy_2026_12_25 import stopped_at
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder
from backend.tests.test_unreadable_files_2026_12_24 import damaged_ledger
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

KINDS, ACTS = ("watch", "sorted"), ("a person rejects", "a label changes")


# ---------------------------------------------------------------- LL10: a setting ends the pass

def test_the_second_person_confirms_and_the_warning_ends(floor, monkeypatch):  # noqa: F811
    told = Told(floor, monkeypatch)
    end_it(told, "second person")
    assert told.warned() == [True] * 3
    floor.second(told.part, "OK")
    assert floor.said(told.part) == PASS and told.warned() == [False] * 3
    percent(floor.api, floor.base, 0)
    percent(floor.api, floor.base, 100)
    assert floor.said(told.part) == PASS and told.warned() == [False] * 3


def test_a_first_fill_that_cannot_read_the_settings(floor, monkeypatch):  # noqa: F811
    """The first opening of the new version meets a settings file that is busy. The list is made once and never again."""
    told = Told(floor, monkeypatch)
    end_it(told, "second person")
    with decision_records.connection(told.directory) as db:
        db.execute("drop table mes.notice_corrections")
    asked, real = [], decision_records._settings
    with monkeypatch.context() as patch:
        patch.setattr(decision_records, "_settings", lambda directory: asked.append(directory))
        told.first_opening()
    assert asked and decision_records._settings is real
    told.receiver.status = 503
    for _ in range(40):   # under load the comparison can need more than a few rounds
        if any(told.warned()):
            break
        notice_follow._seen.pop(str(told.directory), None)
        with decision_records.connection(told.directory) as db:
            db.execute("update mes.outbox set due=0")
        told.deliver(told.directory)
    print("SETTINGS", floor.said(told.part), told.told(), told.receiver.verdicts(told.part.run), told.warned())
    assert floor.said(told.part) != PASS
    assert told.warned() == [True] * 3


# ---------------------------------------------------------------- LL11: a restore

@pytest.mark.parametrize("backup", ["the answer waited", "the answer was confirmed"])
@pytest.mark.parametrize("word", ["undecided", "NG"])
def test_a_backup_from_before_the_first_pass(floor, monkeypatch, word, backup):  # noqa: F811
    """In the backup the photo was never a pass. After it a person passed the photo on the original server, and the receiver
    was told 합격. The restored server cannot know it. It gives no correction warning, as for every decision that never was a
    pass (R799, first rule); the restore and the operating manual say in general that the receiver's record is the newer one."""
    monkeypatch.setattr(decision_records, "deliver", lambda directory, real=decision_records.deliver: False)
    real = decision_records.deliver.__defaults__[0]
    time.sleep(.5)
    receiver = Receiver(monkeypatch, floor.project)
    directory, api = receiver.directory, floor.api
    part = floor.copied("sorted")
    if word == "NG":
        floor.say(part, "NG")
    key = f"{part.id}-{part.pid}"

    def rounds():
        for _ in range(12):
            notice_follow._seen.pop(str(directory), None)
            with decision_records.connection(directory) as db:
                db.execute("update mes.outbox set due=0")
            real(directory)

    if backup == "the answer was confirmed":
        rounds()
        assert receiver.verdicts(part.run)[-1:] == [REJECT if word == "NG" else REVIEW]
    before = len(receiver.verdicts(part.run))
    restore_notices._tell_again(directory.parents[2])
    decision_records.forget(directory)
    receiver.status = 503
    rounds()
    photo, = [row for row in api.get(part.run + "/photos").json()["items"] if row["id"] == part.pid]
    status = api.get(floor.base + "/operations-status").json()
    with decision_records.connection(directory) as db:
        row = db.execute("select verdict,sure from mes.notice_told where id=?", (key,)).fetchone()
        waits = db.execute("select count(*) from mes.outbox where json_extract(body,'$.decisionId')=?", (key,)).fetchone()[0]
    print("FIRST", word, backup, "told row", row, "waits", waits, "said again", receiver.verdicts(part.run)[before:], {
        name: value for name, value in status.items() if value and name in (
            "correctionWarning", "restoredPasses", "receiverReentry", "passesChanged", "heldNotices", "unreadNotices", "retryingAlerts")})
    assert [bool(answer.get("correctionWarning")) for answer in (photo, api.get(part.run).json(), status)] == [False] * 3


# ---------------------------------------------------------------- LL12: no history of what was told

def test_a_pass_from_before_the_history_is_withdrawn_later(floor, monkeypatch):  # noqa: F811
    """The pass stood at the upgrade, so nothing was to be said. It ends afterwards, and the warning ends with the answer."""
    told = Told(floor, monkeypatch)
    with decision_records.connection(told.directory) as db:   # every table of the notices, as before 2026-12-23
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from mes.sqlite_master where type=? and name like 'notice_%'", (kind,)).fetchall():
                db.execute(f"drop {kind} mes.{name}")
    told.first_opening()

    def rounds(status):   # the upgrade is another process, which has compared nothing yet
        told.receiver.status = status
        for _ in range(20):
            notice_follow._seen.pop(str(told.directory), None)
            with decision_records.connection(told.directory) as db:
                db.execute("update mes.outbox set due=0")
            told.deliver(told.directory)
        print("LATER", status, told.told(), told.receiver.verdicts(told.part.run)[-3:], told.warned())

    rounds(204)
    assert told.warned() == [False] * 3
    floor.say(told.part, None)
    assert told.warned() == [True] * 3
    rounds(503)
    assert told.warned() == [True] * 3
    rounds(204)
    assert told.told() == (REVIEW, 1) and told.warned() == [False] * 3


# ---------------------------------------------------------------- LL13: the file is out and the commit fails

@pytest.mark.parametrize("kind", KINDS)
def test_a_late_rename_to_another_name_after_a_refused_commit(floor, monkeypatch, kind):  # noqa: F811
    """The name is taken in 불합격, so the copy goes there under another one, after the decision was refused."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    copy, = floor.out.rglob("*.png")
    body, inode = copy.read_bytes(), copy.stat().st_ino
    taken = copy.parent.parent / REJECT / copy.name
    taken.parent.mkdir(exist_ok=True)
    taken.write_bytes(MINE)
    go, rename, before = threading.Event(), live_copies._rename, live_copies._before_commit

    def slow(*given, **more):
        go.wait(20)
        return rename(*given, **more)

    def then_busy(project, db, withdrawals):
        before(project, db, withdrawals)
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_rename", slow)
        patch.setattr(live_copies, "_before_commit", then_busy)
        answer = decide(floor.api, part.run, part.summary, part.pid, "NG", 1, override=True, visibleMs=700)
        if answer.status_code != 503:
            pytest.fail(answer.text)
        go.set()
        until(lambda: not copy.exists(), 20)
        time.sleep(.5)
    for _ in range(3):
        live_copies._compare_at.clear()
        live_copies._retry_at.clear()
        finish_retry(floor.project)
    where = [path.relative_to(copy.parent.parent) for path in copy.parent.parent.rglob("*.png") if path.stat().st_ino == inode]
    print("OTHER NAME", kind, floor.said(part), where, floor.issues())
    assert floor.said(part) == PASS and taken.read_bytes() == MINE
    assert len(where) == 1 and (copy.parent.parent / where[0]).read_bytes() == body
    assert where[0].parent.name == PASS or floor.issues()


# ---------------------------------------------------------------- LL14: first openings at the same time

@pytest.mark.parametrize("number", [2, 4])
@pytest.mark.parametrize("without", ["the list", pytest.param("the history", marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason=(
        "LL16: of several first openings of a ledger without notice_told all but one are refused at once")))])
def test_several_processes_open_an_older_ledger_at_once(tmp_path, without, number):
    old_ledger(tmp_path, passes=20000)
    if without == "the history":
        with sqlite3.connect(tmp_path / decision_records.FILE) as db:
            for name, in db.execute("select name from sqlite_master where type='trigger' "
                                    "and (sql like '%notice_told%' or sql like '%notice_pass_due%')").fetchall():
                db.execute(f"drop trigger {name}")
            db.execute("drop table notice_told")
            db.execute("drop table notice_pass_due")
        db.close()
    several = [opened(tmp_path, "wait") for _ in range(number)]
    for process in several:
        assert process.stdout.readline().strip() == "ready"
    for process in several:
        process.stdin.write("\n")
        process.stdin.flush()
    answers = [process.communicate(timeout=90) for process in several]
    print("FOUR", without, [(out.strip(), err.strip()[-900:]) for out, err in answers])
    if without == "the list" and {out.strip() for out, _ in answers} - {"", "300"}:
        pytest.fail("the fill is not whole")
    # Without the history the number is not judged here: these decisions never were a pass (R799).
    assert [process.returncode for process in several] == [0] * number


# ---------------------------------------------------------------- the namesake rule

def everything(floor):  # noqa: F811
    """Every file below the output folder: which file it is, its bytes and its time."""
    return {path.stat().st_ino: (path.relative_to(floor.out), path.read_bytes(), path.stat().st_mtime_ns)
            for path in floor.out.rglob("*") if path.is_file() and not any(p.startswith(".") for p in path.relative_to(floor.out).parts)}


def nothing_lost(before, after):
    """No file of before was deleted or rewritten; it may have another name."""
    for inode, (_, body, at) in before.items():
        assert inode in after and after[inode][1:] == (body, at)


def next_attempt(floor):  # noqa: F811
    live_copies.settle(floor.project, retry=True, wait=None, join=True)


def waits_in_pass(floor, target):  # noqa: F811
    item, = items(floor)
    status = floor.api.get(floor.base + "/operations-status").json()
    return ((item["state"], item["reason"], item["place"], item["target"]) == ("waiting", live_copies.REPLACED, PASS, target)
            and bool(status["passCopyWarning"]))


def has_left(floor, copy, mine, target):  # noqa: F811
    """The one named line says replaced and where the file really is."""
    after = everything(floor)
    where = after[mine][0]
    assert not copy.exists() and where.parent.name == target
    item, = items(floor)
    assert (item["state"], item["place"], item["other"]) == (live_copies.REPLACED, target, copy.name)
    assert floor.out / item["file"] == floor.out / where
    return after


@pytest.mark.parametrize("taken", [False, True], ids=["name free", "name taken"])
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("act", ACTS)
def test_a_namesake_leaves_at_the_next_attempt(floor, monkeypatch, kind, act, taken):  # noqa: F811
    copy, _, _, target = exchange_during_move(floor, monkeypatch, kind, act)
    mine = copy.stat().st_ino
    if taken:
        (other := copy.parent.parent / target / copy.name).parent.mkdir(exist_ok=True)
        other.write_bytes(b"another file at the destination")
    before = everything(floor)
    assert waits_in_pass(floor, target)
    next_attempt(floor)
    after = has_left(floor, copy, mine, target)
    nothing_lost(before, after)
    assert {inode: where for inode, (where, *_) in after.items() if inode != mine} == {
        inode: where for inode, (where, *_) in before.items() if inode != mine}   # the copy of the product too
    next_attempt(floor)
    assert everything(floor) == after


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("act", ACTS)
def test_a_second_writer_during_the_retry(floor, monkeypatch, kind, act):  # noqa: F811
    copy, _, _, target = exchange_during_move(floor, monkeypatch, kind, act)
    first, before = copy.stat().st_ino, everything(floor)
    real, wrote = inspection.child_directory, []

    def child(parent, name):
        if not wrote:
            wrote.append(True)
            copy.rename(copy.with_name("second"))
            copy.write_bytes(b"the second writer")
        return real(parent, name)

    # The folder is opened between the first look at the file and the move.
    with monkeypatch.context() as patch:
        patch.setattr(inspection, "child_directory", child)
        next_attempt(floor)
    assert wrote
    second = next(inode for inode, (_, body, _) in everything(floor).items() if body == b"the second writer")
    print("WRITER", kind, act, everything(floor)[second][0], items(floor))
    nothing_lost(before, everything(floor))
    if copy.exists():
        assert waits_in_pass(floor, target)
        next_attempt(floor)
    after = has_left(floor, copy, second, target)
    nothing_lost(before, after)
    assert after[first][0].name == "second" and after[second][1] == b"the second writer"


@pytest.mark.parametrize("taken", [False, True], ids=["name free", "name taken"])
@pytest.mark.parametrize("step", ["_replaced", "_record"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_stop_between_the_move_of_a_namesake_and_its_record(floor, monkeypatch, kind, step, taken):  # noqa: F811
    copy, _, _, target = exchange_during_move(floor, monkeypatch, kind, "a person rejects")
    mine = copy.stat().st_ino
    if taken:
        (other := copy.parent.parent / target / copy.name).parent.mkdir(exist_ok=True)
        other.write_bytes(b"another file at the destination")
    before = everything(floor)
    stopped_at(monkeypatch, step, lambda: live_copies.settle(floor.project, retry=True, wait=None))
    assert not copy.exists()
    live_copies.settle(floor.project, start=True, retry=True, wait=None, join=True)
    nothing_lost(before, has_left(floor, copy, mine, target))


@pytest.mark.parametrize("kind", KINDS)
def test_a_stop_after_the_first_attempt_and_before_its_record(floor, monkeypatch, kind):  # noqa: F811
    """The decision is stored and the service stops: the start has only what the decision wrote."""
    stop = live_copies._settle_file
    monkeypatch.setattr(live_copies, "_settle_file", lambda project, row: stop(project, row) if row["label"] != PASS else False)
    copy, _, _, target = exchange_during_move(floor, monkeypatch, kind, "a person rejects")
    mine, before = copy.stat().st_ino, everything(floor)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        assert db.execute("select state,detail from mes.live_copy_returns").fetchall() == [
            (live_copies.PENDING, live_copies.REPLACED)]
    assert waits_in_pass(floor, target)
    monkeypatch.setattr(live_copies, "_settle_file", stop)
    _restart(floor.project, service=True)
    for _ in range(3):
        live_copies.settle(floor.project, start=True, retry=True, wait=None, join=True)
    nothing_lost(before, has_left(floor, copy, mine, target))


@pytest.mark.parametrize("kind", KINDS)
def test_the_photo_is_passed_again_before_the_retry(floor, monkeypatch, kind):  # noqa: F811
    """Then the name belongs to a pass again, and the file under it is still not its photo: a person has to hear of it."""
    copy, _, _, _ = exchange_during_move(floor, monkeypatch, kind, "a label changes")
    before = everything(floor)
    from types import SimpleNamespace
    part = SimpleNamespace(run=floor.base + "/inspections/" + items(floor)[0]["run"], pid=1, summary=None)
    part.summary = floor.api.get(part.run).json()
    floor.say(part, "OK")
    next_attempt(floor)
    print("AGAIN", kind, items(floor), [where for where, *_ in everything(floor).values()])
    nothing_lost(before, everything(floor))
    assert items(floor)


# ---------------------------------------------------------------- the list of a stopped project

@pytest.fixture
def stopped(plant, monkeypatch):  # noqa: F811
    """A project whose ledger is damaged; the receipts name as many copies as the case says."""
    odd = plant.odd
    root = inspection.home(odd.project) / odd.run.split("/")[-1]
    copy, = live_copies._by_receipt(root)
    receipts = []
    monkeypatch.setattr(live_copies, "_by_receipt", lambda path: list(receipts) if path == root else [])
    monkeypatch.setattr(live_copies, "_out_together", lambda *_: set())
    monkeypatch.setattr(live_copies, "_took_by_receipt", lambda *_: False)

    def names(numbers):
        receipts[:] = [dict(copy, pid=i, name=f"{i}.png") for i in numbers]
        wanted = set(numbers)
        key = str(store.v2_dir(odd.project))

        def seen():
            live_copies._retry_at.pop(key, None)
            return {item["pid"] for item in live_copies._left.get(key, ())} == wanted and key not in live_copies._by_receipts
        until(seen, 60)

    def page(offset):
        answer = plant.client.get(odd.base + "/operations-status/pass-copies", params=dict(offset=offset))
        return answer.raise_for_status().json()

    names.first = lambda: damaged_ledger(odd)
    names.status = lambda: plant.client.get(odd.base + "/operations-status").raise_for_status().json()
    return names, page


def test_the_pages_of_a_stopped_project_name_every_copy_once(stopped):  # noqa: F811
    names, page = stopped
    names.first()
    names(range(1, 46))
    assert names.status()["passCopyWarning"] and names.status()["passCopyIssues"] == page(0)
    offset, found, sizes = 0, [], []
    while offset is not None:
        answer = page(offset)
        assert answer["waiting"] == answer["inPassFolder"] == 45
        found += [item["photoId"] for item in answer["items"]]
        sizes.append(len(answer["items"]))
        offset = answer["next"]
    assert sizes == [20, 20, 5] and found == list(range(1, 46))
    past = page(60)
    assert past["items"] == [] and past["next"] is None and past["waiting"] == 45
    names([])
    assert page(0) is None and page(20) is None and names.status()["passCopyIssues"] is None


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL17: a page begins at a count, so copies are left out when others left the list since the page before"))
def test_a_stopped_project_whose_list_changes_between_two_pages(stopped):  # noqa: F811
    """Five copies of the first page left the pass folder meanwhile. Every other one is still to be named."""
    names, page = stopped
    names.first()
    names(range(1, 46))
    first = page(0)
    names(range(6, 46))
    offset, found = first["next"], [item["photoId"] for item in first["items"]]
    while offset is not None:
        answer = page(offset)
        found += [item["photoId"] for item in answer["items"]]
        offset = answer["next"]
    print("CHANGED", first["waiting"], answer["waiting"], sorted(set(range(6, 46)) - set(found)))
    if answer["waiting"] != 40:
        pytest.fail(str(answer["waiting"]))
    assert set(range(6, 46)) <= set(found)


# ---------------------------------------------------------------- a withdrawn pass that is not known to be out

def said_where(api, base, run, project):
    """Where a person can hear of it: the three warnings, the listed states, and the alerts."""
    status = api.get(base + "/operations-status").raise_for_status().json()
    photo, = [row for row in api.get(run + "/photos").json()["items"] if row["id"] == 1]
    with decision_records.connection(store.v2_dir(project)) as db:
        alerts = [json.loads(body) for body, in db.execute("select body from mes.outbox")]
    issues = status["passCopyIssues"] or {}
    found = dict(warnings=[bool(photo.get("passCopyWarning")), bool(api.get(run).json().get("passCopyWarning")),
                           bool(status["passCopyWarning"])],
                 listed=[(item["state"], item.get("place"), item["folderChanged"]) for item in issues.get("items", [])],
                 inside=issues.get("inPassFolder"), alerts=[a["message"] for a in alerts if a.get("type") == live_copies.ALERT])
    print("SAID", json.dumps(found, ensure_ascii=False))
    return found


def with_hook(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook(url,secret) values('http://127.0.0.1:9/hook','s')")


def lies_in_pass(place):
    return len(list(place.rglob(f"{PASS}/*.png"))) == 1


@pytest.fixture
def withdrawn(request):
    """(api, base, run, project) of a withdrawn pass whose file is still in 합격 of the folder it was put in."""
    state = request.param
    if state == "released":
        request.getfixturevalue("opened_release")
        api, _, base, project, copies, run, reject = request.getfixturevalue("released")
        with_hook(project)
        reject()
        live_copies.settle(project, retry=True, wait=None, join=True)
        assert lies_in_pass(copies.folder)
        return state, api, base, run, project
    floor = request.getfixturevalue("floor")  # noqa: F811
    part = floor.copied("sorted" if state.endswith("sorted") else "watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    with_hook(floor.project)
    if state.startswith("no record"):
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            db.execute("update mes.copy_files set output=null,inside=null")
    if state == "label unknown":
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            db.execute("update mes.copy_files set label=null,earlier=1")
        copy, = floor.out.rglob("*.png")
        monkeypatch = request.getfixturevalue("monkeypatch")

        def silent(*args, **more):
            raise PermissionError("output drive is read-only")
        monkeypatch.setattr(live_copies, "_rename", silent)
        away = floor.out
    elif state.startswith("no record"):   # no folder on record: the copy lies in the pass folder that was connected before
        copy, = floor.out.rglob("*.png")
        away = floor.out.with_name("before")
        (away / PASS).mkdir(parents=True)
        copy.rename(away / PASS / copy.name)
    else:
        away, _ = replace_folder(floor.out)
    floor.say(part, "NG")
    for _ in range(2):
        live_copies._compare_at.clear()
        live_copies._retry_at.clear()
        finish_retry(floor.project)
    assert lies_in_pass(away)
    return state, floor.api, floor.base, part.run, floor.project


STATES = ["released", "no record watch", "no record sorted", "folder changed watch", "folder changed sorted",
          pytest.param("label unknown", marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
              "LL18: the copy of a version that did not note its folder waits, and nothing says that it can be in the pass folder")))]


@pytest.mark.parametrize("withdrawn", STATES, indirect=True)
def test_a_person_hears_that_it_can_be_in_the_pass_folder(withdrawn):
    """Listed at all, and with the pass folder named: by a warning, by the count, by the alert, or by a state whose sentence
    on the operation page says so."""
    state, *where = withdrawn
    print("STATE", state)
    said = said_where(*where)
    if [name for name, *_ in said["listed"]] != [{"released": "released", "no": "missing"}.get(state.split()[0], "waiting")]:
        pytest.fail(str(said["listed"]))
    assert any(said["warnings"]) or said["inside"] or any("합격 폴더" in text for text in said["alerts"])


# ---------------------------------------------------------------- a delivery round and the ledger it began with

def test_nobody_else_holds_the_delivery_while_a_round_is_on(floor, monkeypatch):  # noqa: F811
    """What an upgrade rests on: a round of delivery, in whatever process, keeps the lock until it ends. So no round goes from
    the ledger of before into the one of after, unless somebody exchanges the tables without asking for the lock."""
    from backend.engine.runtime_process_control import runtime_state_lock

    monkeypatch.setattr(decision_records, "deliver", lambda directory, real=decision_records.deliver: False)
    real = decision_records.deliver.__defaults__[0]
    time.sleep(.5)
    directory, inside, go = store.v2_dir(floor.project), threading.Event(), threading.Event()
    floor.copied("sorted")
    monkeypatch.setattr(notice_follow, "follow", lambda where: (inside.set(), go.wait(20)))
    round_ = threading.Thread(target=real, args=(directory,))
    round_.start()
    try:
        assert inside.wait(20)
        with pytest.raises(ValueError), runtime_state_lock(directory, filename="alert-delivery.lock"):
            pass
    finally:
        go.set()
        round_.join(20)
    with runtime_state_lock(directory, filename="alert-delivery.lock"):
        pass
