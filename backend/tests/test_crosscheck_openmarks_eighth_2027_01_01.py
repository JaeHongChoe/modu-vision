"""Eighth reading of the open marks: what a photo, its inspection and the operation status say while a copy of a photo that is
no pass lies or may lie in a pass folder, or is missing from it. Every state is made by the product's own routes, with real
files; a folder that refuses a rename is a folder without write permission.
OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import os
import shutil
from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, inspection, live_copies, store
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    PASS, REJECT, REVIEW, _restart, a_drift_hold, a_round_of_the_loop, a_stopped_copy, floor, percent, stored_evaluation_pass, team)
from backend.tests.test_crosscheck_paths import allow_exception, shade
from backend.tests.test_crosscheck_verdict import model_pass, stand_in


def om(number, says):
    """Only the last ``assert`` may fail: what leads there is made in ``made``, which turns its own failures into errors."""
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"OM{number} {says}")


@contextmanager
def made():
    try:
        yield
    except AssertionError as exc:
        pytest.fail(f"the set-up did not lead there: {exc}")


def settled(floor, rounds=0):  # noqa: F811
    live_copies.settle(floor.project, wait=None, join=True)
    for _ in range(rounds):
        a_round_of_the_loop(floor.project)


def says(floor, part):  # noqa: F811
    """The sentences of the photo page, the inspection, the list of inspections and the operation status, and its copies."""
    get = lambda path: floor.api.get(path).raise_for_status().json()  # noqa: E731
    photo, = [row for row in get(part.run + "/photos")["items"] if row["id"] == part.pid]
    listed, = [row for row in get(floor.base + "/inspections")["items"] if row["id"] == part.id]
    status = get(floor.base + "/operations-status")
    issues = status["passCopyIssues"] or dict(items=[], inPassFolder=0, warnsPhoto=0)
    return SimpleNamespace(verdict=photo["decision"] or photo["verdict"], issues=issues, states=[row["state"] for row in issues["items"]],
                           warnings=[answer.get("passCopyWarning") for answer in (photo, get(part.run), listed, status)])


def acknowledged(floor, *rows):  # noqa: F811
    keys = ("run", "photoId", "publication", "finding")
    return floor.api.post(floor.base + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[{key: row.get(key) for key in keys} for row in rows], note="부품을 확인했습니다."))


def passed(floor, kind="watch"):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    file, = floor.out.rglob("*.png")
    return part, file


@contextmanager
def refuses(folder):
    """The pass folder can be read and not written, as after an error of its drive."""
    os.chmod(folder, 0o555)
    try:
        yield
    finally:
        os.chmod(folder, 0o755)


def unclear(floor, monkeypatch):  # noqa: F811
    """A pass whose copy may have reached the pass folder: a stop at the rename, and neither file is there."""
    run, summary = floor.inspected("a.png")
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    if summary["counts"].get("OK") != 1:
        floor.say(part, "OK")
    a_stopped_copy(floor, monkeypatch, run, True)
    for folder in [path for path in floor.out.iterdir() if path.is_dir()]:
        shutil.rmtree(folder)
    _restart(floor.project)
    before = says(floor, part)
    assert before.states == ["unclear"] and before.warnings == [None] * 4 and before.verdict == "OK", vars(before)
    return part


# ---------------------------------------------------------------- states without a warning

@om(49, "the photo that was judged is not found and another file had its name: neither the photo nor its inspection warns")
@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_a_pass_whose_file_was_exchanged_warns_after_its_reject(floor, kind):  # noqa: F811
    with made():
        part, file = passed(floor, kind)
        new = file.with_name("viewer.tmp")
        new.write_bytes(shade(12))
        os.replace(new, file)
        floor.say(part, "NG")
        settled(floor, 1)
        after = says(floor, part)
        assert after.verdict == "NG" and after.states == ["replaced"] and not after.issues["missing"], vars(after)
    assert all(after.warnings) and after.issues["warnsPhoto"] == 1, after.warnings


def returned(floor, answered):  # noqa: F811
    """The pass folder was away at the reject and comes back with the file, and the file cannot be moved out."""
    part, file = passed(floor)
    away = floor.out.parent / "away"
    file.parent.rename(away)
    floor.say(part, "NG")
    settled(floor)
    before = says(floor, part)
    assert before.states == ["missing"] and before.warnings == [live_copies.REMOVE_WARNING] * 4, vars(before)
    if answered:
        assert acknowledged(floor, *before.issues["items"]).status_code == 200
    away.rename(file.parent)
    return part, file


@om(50, "a file that comes back into the pass folder after its absence was recorded lies there without any warning")
def test_a_file_that_came_back_warns_although_its_absence_was_recorded(floor):  # noqa: F811
    with made():
        part, file = returned(floor, True)
    with refuses(file.parent):
        with made():
            settled(floor, 2)
            after = says(floor, part)
            assert file.exists() and after.verdict == "NG"
        assert all(after.warnings) and after.issues["inPassFolder"] == 1, after.warnings


@om(50, "a file that came back into the pass folder and could not be moved out is not in the count of those that lie there")
def test_a_file_that_came_back_is_counted(floor):  # noqa: F811
    with made():
        part, file = returned(floor, False)
    with refuses(file.parent):
        with made():
            settled(floor, 2)
            after = says(floor, part)
            assert file.exists() and after.issues["warnsPhoto"] == 1 and all(after.warnings), vars(after)
        assert after.issues["inPassFolder"] == 1, after.issues


@om(51, "a move out of the pass folder keeps what an earlier move said about another folder: the reject answers without a warning")
def test_a_reject_warns_while_the_file_may_have_entered_the_pass_folder(floor, monkeypatch):  # noqa: F811
    """The first reject was moved and the drive did not confirm it. The pass after it was renamed into the pass folder and
    its answer came too late. Then the folder does not answer."""
    go, reached, answers = Event(), Event(), []
    with made():
        part = floor.copied("watch")

        def not_confirmed(*args, **more):
            raise OSError(5, "the drive did not confirm")

        with monkeypatch.context() as patch:
            patch.setattr(live_copies, "_flush", not_confirmed)
            floor.say(part, "NG")
            settled(floor)
        enter = live_copies._into_pass_folder

        def late(*args, **more):
            assert enter(*args, **more)[0] == live_copies.MOVED
            return live_copies.PENDING, None, None

        with monkeypatch.context() as patch:
            patch.setattr(live_copies, "_into_pass_folder", late)
            floor.say(part, "OK")
            settled(floor)
        assert floor.files(part.run) == [(part.pid, PASS)]
    rename = live_copies._rename

    def silent(*args, **more):
        reached.set()
        go.wait(60)
        return rename(*args, **more)

    def heard(answer):
        if answer.request.method == "POST":
            answer.read()
            answers.append(answer.json().get("passCopyWarning"))

    monkeypatch.setattr(live_copies, "_rename", silent)
    floor.api.event_hooks["response"].append(heard)
    try:
        with made():
            floor.say(part, "NG")
            assert reached.wait(10)
            after = says(floor, part)
            assert after.verdict == "NG" and floor.files(part.run) == [(part.pid, PASS)] and len(answers) == 1
        assert answers[0] and all(after.warnings), (answers, after.warnings)
    finally:
        floor.api.event_hooks["response"].remove(heard)
        go.set()
        settled(floor)


@pytest.mark.parametrize("lost", [False, pytest.param(True, marks=om(
    52, "a withdrawn pass of an earlier version whose inspection cannot be read waits in the pass folder and is not counted"))])
def test_a_waiting_copy_of_an_earlier_version_is_counted(floor, lost):  # noqa: F811
    """An earlier version kept no list of its files. The start makes it from the receipts of the inspections."""
    with made():
        part, file = passed(floor)
        away = floor.out.with_name("away")
        floor.out.rename(away)
        floor.say(part, "NG")
        settled(floor)
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            db.execute("delete from mes.copy_files")
        if lost:
            (inspection.home(floor.project) / part.id / "run.sqlite").write_bytes(b"x" * 5000)
        _restart(floor.project, upgrade=True)
        settled(floor, 2)
        status = floor.api.get(floor.base + "/operations-status").raise_for_status().json()
        issues = status["passCopyIssues"]
        assert [row["state"] for row in issues["items"]] == ["waiting"] and (away / file.relative_to(floor.out)).exists()
    assert issues["inPassFolder"] == issues["warnsPhoto"] == 1 and status.get("passCopyWarning"), issues


@pytest.mark.parametrize("change", ["second check", "undo", "reject"])
def test_an_unclear_copy_becomes_a_missing_one_with_the_pass(floor, monkeypatch, change):  # noqa: F811
    part = unclear(floor, monkeypatch)
    if change == "second check":
        percent(floor.api, floor.base, 100)
    else:
        floor.say(part, "NG" if change == "reject" else None)
    settled(floor)
    after = says(floor, part)
    assert after.verdict != "OK" and after.states == ["missing"] and after.warnings == [live_copies.MISSING_WARNING] * 4


@om(53, "an unclear copy of a pass that the project holds stays unclear: the photo is a re-check and nothing warns")
@pytest.mark.usefixtures("opened_release")
def test_an_unclear_copy_of_a_held_pass_warns(floor, monkeypatch):  # noqa: F811
    with made():
        stand_in(monkeypatch, model_pass)
        assert allow_exception(floor.api, floor.base).status_code == 200
        part = unclear(floor, monkeypatch)
        a_drift_hold(floor)
        settled(floor, 1)
        after = says(floor, part)
        assert floor.said(part) == REVIEW and after.states == ["unclear"], vars(after)
    assert all(after.warnings), after.warnings


# ---------------------------------------------------------------- the other direction, and other readers

@om(54, "the photo is a pass again, and its page and its inspection go on saying that it is none")
def test_a_photo_that_passes_again_is_not_called_no_pass(floor):  # noqa: F811
    with made():
        part, file = passed(floor)
        file.parent.rename(floor.out.parent / "away")
        for word in ("NG", "OK"):
            floor.say(part, word)
            settled(floor, 1)
        after = says(floor, part)
        assert after.verdict == "OK" and floor.said(part) == PASS and after.states == ["missing"], vars(after)
    assert live_copies.REMOVE_WARNING not in after.warnings, after.warnings


@om(55, "the change of the second check takes passes back, leaves their files in the pass folder and answers without a word")
def test_the_setting_that_takes_passes_back_answers_with_the_warning(floor):  # noqa: F811
    answers = []

    def heard(answer):
        if answer.request.method not in ("GET", "HEAD"):
            answer.read()
            answers.append(answer.text)

    with made():
        part, file = passed(floor)
    with refuses(file.parent):
        with made():
            floor.api.event_hooks["response"].append(heard)
            percent(floor.api, floor.base, 100)
            floor.api.event_hooks["response"].remove(heard)
            settled(floor, 1)
            after = says(floor, part)
            assert file.exists() and answers and after.warnings == [live_copies.WITHDRAW_WARNING] * 4, vars(after)
        assert any("passCopyWarning" in answer for answer in answers), answers


@om(56, "the assistant gets the operation status and the photo page without their sentence and without the two counts")
def test_the_assistant_is_given_the_sentence(floor):  # noqa: F811
    from backend.assistant import runtime

    with made():
        part, file = passed(floor)
    with refuses(file.parent):
        with made():
            floor.say(part, "NG")
            settled(floor)
            status = floor.api.get(floor.base + "/operations-status").raise_for_status().json()
            assert status["passCopyWarning"]
            owner, = [kind for kind in vars(runtime).values() if isinstance(kind, type) and "compact" in vars(kind)]
            given = object.__new__(owner).compact({}, status)
        assert live_copies.WITHDRAW_WARNING in str(given) or "inPassFolder" in str(given), given


# ---------------------------------------------------------------- where it ends, counts and order

def test_a_record_about_one_publication_leaves_the_warning_of_the_other(floor):  # noqa: F811
    part = floor.copied("watch")
    floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
    floor.say(part, "OK")
    settled(floor)
    for file in list(floor.out.rglob("*.png")):
        file.unlink()
    floor.say(part, "NG")
    settled(floor)
    for left in (2, 1):
        now = says(floor, part)
        assert now.warnings == [live_copies.MISSING_WARNING] * 4 and now.issues["warnsPhoto"] == len(now.states) == left
        assert acknowledged(floor, now.issues["items"][0]).status_code == 200
    assert says(floor, part).warnings == [None] * 4


def test_both_counts_are_the_rows_of_all_pages(tmp_path):
    """Twenty-five of every group, by the ledger: pages of twenty, each group whole before the next."""
    project = {"project_dir": str(tmp_path)}
    store.v2_dir(project).mkdir()
    groups = [(live_copies.FAILED, live_copies.RELEASED, REVIEW, PASS), (live_copies.FAILED, "PermissionError", REJECT, PASS),
              (live_copies.MISSING, "not_in_pass_folder", REVIEW, PASS), (live_copies.UNCLEAR, None, PASS, PASS),
              (live_copies.FAILED, "PermissionError", REJECT, REVIEW), (live_copies.PENDING, None, PASS, REVIEW)]
    with decision_records.connection(store.v2_dir(project)) as db:
        for pid in range(150):
            state, detail, target, label = groups[pid % 6]
            db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                          values('run',?,'','out','a.png','a.png',?,1,'2026')""", (pid, label))
            db.execute("""insert into mes.live_copy_returns(run,pid,name,photo,folder,state,detail,target,at)
                          values('run',?,'a.png','a.png','out',?,?,?,'2026')""", (pid, state, detail, target))
    rows, offset = [], 0
    while offset is not None:
        page = live_copies.issues(project, offset=offset)
        assert (page["inPassFolder"], page["warnsPhoto"]) == (50, 75)
        rows, offset = rows + page["items"], page["next"]
    assert [row["photoId"] % 6 for row in rows] == [group for group in range(6) for _ in range(25)]
    assert [(row["inPassFolder"], row["warnsPhoto"]) for row in rows] == [(True, True)] * 50 + [(False, True)] * 25 + [(False, False)] * 75
