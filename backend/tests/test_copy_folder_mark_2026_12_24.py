"""The mark of a per-verdict output folder, and what is shown while something could not be compared.

A share that is not mounted leaves an empty folder that opens. Only a file inside the folder says that it is the registered
one. A registration of an earlier version has no such file on record: the folder proves itself by a copy that is on record, or
an administrator confirms it."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Event, Thread

import pytest

from backend.api.v2 import decision_records, inspection, inspection_folders as folders, live_copies as copies, store
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import REG, isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401
    deliver, line, reject, sorted_pass,
)
from backend.tests.test_crosscheck_paths import decide, shade, stop, until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import allow_exception, stored_evaluation_pass  # noqa: F401
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401
from backend.tests.test_pass_copy_publications_2026_12_22 import base_of
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder


def earlier_version(project):
    """The registry as an earlier version left it: no id is on record, and no folder has a mark."""
    with closing(sqlite3.connect(store.v2_dir(project).parents[2] / "inspection-folders.sqlite")) as db:
        outputs = [path for path, in db.execute("select output from folders where output is not null")]
        db.execute("delete from output_marks")
        db.commit()
    for path in outputs:
        (Path(path) / folders.MARK).unlink(missing_ok=True)


def mark_of(share):
    file = share / "out" / folders.MARK
    return file.read_text(encoding="utf-8").split("id: ")[1].strip() if file.exists() else None


def state_of(api, registration):
    return next(row for row in api.get(REG).json()["items"] if registration.endswith(row["id"]))["outputMark"]


def export(api, run, folder="검사"):
    return api.post(run + "/copy", json=dict(folder=folder))


def again(project, start=False):
    copies.settle(project, start=start, retry=True, wait=None)


def due(api, run):
    reply = api.get(base_of(run) + "/operations-status")
    reply.raise_for_status()
    shown = reply.json()["passCopyIssues"]
    return shown and shown["notCompared"] and {row["folder"]: row["reason"] for row in shown["notCompared"]["folders"]}


def exported(share):
    return list((share / "out").glob("*_복사 */합격/*.png"))


# ------------------------------------------------------------------ the four cases of a registration without a mark

@pytest.mark.usefixtures("opened_release")
def test_a_folder_of_an_earlier_version_with_a_copy_on_record_is_marked_by_the_server(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, _ = sorted_pass
    earlier_version(project)
    assert state_of(api, registration) == "unconfirmed"
    again(project, start=True)
    assert state_of(api, registration) == "confirmed" and mark_of(share)
    assert due(api, run) is None
    assert export(api, run).status_code == 200 and len(exported(share)) == 1


@pytest.mark.usefixtures("opened_release")
def test_a_file_with_other_bytes_proves_nothing(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, copy = sorted_pass
    earlier_version(project)
    copy.write_bytes(shade(10))
    again(project, start=True)
    assert state_of(api, registration) == "unconfirmed" and mark_of(share) is None
    refused = export(api, run)
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_folder_unconfirmed"), refused.text
    assert not exported(share) and due(api, run) == {"검사": "unconfirmed"}


@pytest.mark.usefixtures("opened_release")
def test_an_empty_folder_of_an_earlier_version_waits_for_an_administrator(line):  # noqa: F811
    api, project, run, share, _, registration = line
    earlier_version(project)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: api.get(run).json()["processed"] == 1)   # judging goes on
    until(lambda: due(api, run) == {"검사": "unconfirmed"})
    again(project)
    assert due(api, run) == {"검사": "unconfirmed"} and mark_of(share) is None
    assert not list((share / "out").rglob("*.png"))
    done = api.post(registration + "/confirm-output")
    assert done.status_code == 200 and done.json()["outputMark"] == "confirmed", done.text
    until(lambda: len(list((share / "out" / "합격").glob("*.png"))) == 1)
    again(project)
    assert due(api, run) is None and mark_of(share)


def test_a_confirmation_after_the_watch_was_stopped_ends_the_notice(line):  # noqa: F811
    """Only a running watch says that its folder can be used again."""
    api, project, run, share, _, registration = line
    earlier_version(project)
    until(lambda: due(api, run) == {"검사": "unconfirmed"})
    stop(api, run)
    assert due(api, run) == {"검사": "unconfirmed"}
    assert api.post(registration + "/confirm-output").status_code == 200
    assert due(api, run) is None


@pytest.mark.usefixtures("opened_release")
def test_two_registrations_of_one_output_folder_share_its_id(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, _ = sorted_pass
    first = mark_of(share)
    (share / "in2").mkdir()
    added = api.post(REG, json=dict(name="둘째", input=str(share / "in2"), output=str(share / "out")))
    assert added.status_code == 201 and added.json()["outputMark"] == "confirmed", added.text
    second = REG + "/" + added.json()["id"]
    assert mark_of(share) == first
    for name in ("검사", "둘째"):
        assert export(api, run, name).status_code == 200, name
    # The same after an update: one confirmation is enough for the folder.
    earlier_version(project)
    assert (state_of(api, registration), state_of(api, second)) == ("unconfirmed", "unconfirmed")
    assert api.post(registration + "/confirm-output").status_code == 200
    assert (state_of(api, registration), state_of(api, second)) == ("confirmed", "confirmed")
    for name in ("검사", "둘째"):
        assert export(api, run, name).status_code == 200, name


@pytest.mark.usefixtures("opened_release")
def test_a_folder_whose_mark_was_removed_is_not_written_to_until_confirmed(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, _ = sorted_pass
    first = mark_of(share)
    (share / "out" / folders.MARK).unlink()
    refused = export(api, run)
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_folder_missing"), refused.text
    again(project, start=True)
    assert state_of(api, registration) == "missing" and due(api, run) == {"검사": "missing"}
    assert mark_of(share) is None and not exported(share)   # a copy on record does not bring a lost mark back
    assert api.post(registration + "/confirm-output").status_code == 200
    assert mark_of(share) == first                          # the id on record, no new one
    again(project)
    assert due(api, run) is None and export(api, run).status_code == 200


# ------------------------------------------------------------------ another folder, and a share that is away

@pytest.mark.usefixtures("opened_release")
def test_a_folder_with_another_id_cannot_be_confirmed(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, _ = sorted_pass
    file = share / "out" / folders.MARK
    file.write_text(file.read_text(encoding="utf-8").replace(mark_of(share), "f" * 32), encoding="utf-8")
    again(project, start=True)
    assert state_of(api, registration) == "other" and due(api, run) == {"검사": "other"}
    for reply in (api.post(registration + "/confirm-output"), export(api, run)):
        assert (reply.status_code, reply.json()["code"]) == (409, "copy_folder_other"), reply.text
    assert mark_of(share) == "f" * 32 and not exported(share)


@pytest.mark.usefixtures("opened_release")
def test_a_share_that_is_not_mounted_stays_due_until_it_is_back(sorted_pass):  # noqa: F811
    api, project, run, share, *_ = sorted_pass
    _, back = replace_folder(share / "out")
    again(project, start=True)
    for _ in range(2):
        assert due(api, run) == {"검사": "missing"}
        again(project)
    assert not list((share / "out").iterdir())   # nothing was written into the empty place
    back()
    again(project)
    assert due(api, run) is None


@pytest.mark.usefixtures("opened_release")
@pytest.mark.unconfirmed_folders
def test_a_folder_of_the_settings_file_is_confirmed_once(watching):  # noqa: F811
    from backend.tests.folder_admin import admin_client

    api, base, _, start, drop, files = watching
    assert allow_exception(api, base).status_code == 200
    refused = api.post(base + "/models/model/inspections/watch", json=dict(folder="cam", quietSeconds=.1, copyTo="sorted"))
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_folder_unconfirmed"), refused.text
    admin = admin_client(api.app)
    target = next(row for row in admin.get(REG).json()["items"] if row["name"] == "sorted")
    assert target["outputMark"] == "unconfirmed" and "복사 폴더 확인" in target["issues"]["output"]
    assert admin.post(f"{REG}/{target['id']}/confirm-output").json()["outputMark"] == "confirmed"
    start()
    drop("a.png", 200)
    until(lambda: files() == {"합격": ["a.png"]})


# ------------------------------------------------------------------ the first publication never holds a decision up

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kind", ["watch", "export"])
def test_a_decision_is_stored_while_the_folder_does_not_take_a_new_copy(line, monkeypatch, kind):  # noqa: F811
    api, project, run, share, *_ = line
    first = deliver(share)
    monkeypatch.setattr(copies, "LOCKED_SECONDS", .3)
    module, call = (copies, "_rename") if kind == "watch" else (os, "rename")
    original, began, answer = getattr(module, call), Event(), Event()

    def silent(src, *args, **kw):
        dst = args[1 if kind == "watch" else 0]
        if str(src).startswith(".") and (str(dst).endswith("next.png") or "_복사 " in str(dst)):
            began.set()
            assert answer.wait(60)
        return original(src, *args, **kw)

    monkeypatch.setattr(module, call, silent)
    replies = []
    if kind == "watch":
        (share / "in" / "next.png").write_bytes(shade(210))
        work = None
    else:
        stop(api, run)
        work = Thread(target=lambda: replies.append(export(api, run)))
        work.start()
    try:
        assert began.wait(30)
        stored = decide(api, run, api.get(run).json(), 1, "NG", 0, override=True)
        assert stored.status_code == 200 and not answer.is_set(), stored.text
        if work:
            work.join(30)
            assert (replies[0].status_code, replies[0].json()["code"]) == (503, "copy_folder_no_answer"), replies[0].text
        # The folder does not answer, so the withdrawn copy cannot leave yet: it is shown as due.
        again(project)
        assert first.exists() and copies.issues(project)["waiting"] == (1 if kind == "watch" else 2)
    finally:
        answer.set()

    def left():
        again(project)
        return not first.exists()
    until(left)
    if kind == "watch":
        until(lambda: any(name.name.endswith("next.png") for name in (share / "out" / "합격").glob("*.png")))
    else:   # the folder took the copy after all, and the part was rejected in the meantime

        def settled():
            again(project)
            return not exported(share)
        until(settled)


# ------------------------------------------------------------------ what could not be compared stays due and shows

@pytest.mark.usefixtures("opened_release")
def test_a_folder_that_does_not_answer_is_shown_until_it_was_compared(sorted_pass, monkeypatch):  # noqa: F811
    api, project, run, share, *_ = sorted_pass
    limit = copies.MOVE_SECONDS
    monkeypatch.setattr(copies, "MOVE_SECONDS", .3)
    original, answer = folders.os.open, Event()

    def silent(path, *args, **kwargs):
        if path == share.name:
            assert answer.wait(60)
        return original(path, *args, **kwargs)

    with monkeypatch.context() as away:
        away.setattr(folders.os, "open", silent)
        try:
            again(project, start=True)
            assert due(api, run) == {"검사": "no_answer"}
            again(project)
            assert due(api, run) == {"검사": "no_answer"}
        finally:
            answer.set()
        stuck = copies._stuck.get("검사")
        stuck and stuck.join(15)
    # The short limit is for the folder that does not answer. A folder that answers may take longer on a busy machine.
    monkeypatch.setattr(copies, "MOVE_SECONDS", limit)
    again(project)
    assert due(api, run) is None


@pytest.mark.usefixtures("opened_release")
def test_an_inspection_whose_receipts_cannot_be_read_is_counted_until_they_were_read(sorted_pass, monkeypatch):  # noqa: F811
    _, project, *_ = sorted_pass

    def busy(*args):
        raise sqlite3.OperationalError("busy")

    with monkeypatch.context() as patch:
        patch.setattr(copies, "_unlisted", busy)
        for start in (True, False):
            again(project, start=start)
            shown = copies.issues(project)["notCompared"]
            assert shown["inspections"] == 1 and shown["since"]
    again(project)
    assert copies.issues(project) is None


# ------------------------------------------------------------------ findings about files the server does not move

def acknowledge(api, run, item, **more):
    return api.post(base_of(run) + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[dict(run=item["run"], photoId=item["photoId"], finding=item["finding"])], note="파일을 확인했습니다.", **more))


@pytest.mark.usefixtures("opened_release")
def test_the_files_of_an_unknown_inspection_are_shown_and_settle_when_they_are_gone(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    unknown = path.with_name("a" * 32 + "-1-part.png")
    unknown.write_bytes(shade(200))
    again(project, start=True)
    item, = copies.issues(project)["items"]
    assert (item["state"], item["run"], item["folder"]) == ("unlisted", "", "검사")
    assert item["file"].startswith("합격/" + "a" * 32) and unknown.exists()
    assert acknowledge(api, run, item).status_code == 200
    assert copies.issues(project) is None
    again(project, start=True)
    assert copies.issues(project) is None   # dealt with by a person: not told again
    unknown.unlink()
    again(project, start=True)
    unknown.write_bytes(shade(200))
    again(project, start=True)
    assert copies.issues(project)["unlisted"] == 1   # another time


@pytest.mark.usefixtures("opened_release")
def test_a_file_in_another_folder_is_left_when_it_is_not_the_photo(sorted_pass):  # noqa: F811
    api, project, run, share, _, _, path = sorted_pass
    away, _ = replace_folder(share / "out")
    path.parent.mkdir()
    path.write_bytes(shade(10))
    reject(api, run, project)
    shown = copies.issues(project)
    assert (shown["foreign"], shown["waiting"]) == (1, 1), shown   # what is due at the registered folder stays due
    assert path.read_bytes() == shade(10) and (away / copies.PASS / path.name).exists()
    item = next(item for item in shown["items"] if item["state"] == "foreign")
    assert acknowledge(api, run, item).status_code == 200


@pytest.mark.usefixtures("opened_release")
def test_the_photo_itself_leaves_the_pass_folder_of_another_folder(sorted_pass):  # noqa: F811
    api, project, run, share, _, _, path = sorted_pass
    away, _ = replace_folder(share / "out")
    path.parent.mkdir()
    path.write_bytes(shade(200))
    taken = share / "out" / copies.REJECT / path.name
    taken.parent.mkdir()
    taken.write_bytes(shade(10))
    reject(api, run, project)
    assert not path.exists() and taken.read_bytes() == shade(10)   # beside it, never over another file
    assert sorted(file.read_bytes() for file in taken.parent.iterdir()) == sorted([shade(10), shade(200)])
    assert copies.issues(project)["waiting"] == 1 and (away / copies.PASS / path.name).exists()


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("how, cause", [("bytes", "other_file"), ("name", "name_taken")])
def test_a_copy_that_may_not_go_into_the_pass_folder_says_why(sorted_pass, how, cause):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    reject(api, run, project)
    rejected = path.parents[1] / copies.REJECT / path.name
    if how == "bytes":
        rejected.write_bytes(shade(10))
    else:
        path.write_bytes(shade(10))
    decide(api, run, api.get(run).json(), 1, "OK", 1, override=True).raise_for_status()
    again(project)
    item = next(item for item in copies.issues(project)["items"] if item["state"] == "waiting")
    assert item["cause"] == cause
    assert not path.exists() or path.read_bytes() == shade(10) and how == "name"


@pytest.mark.usefixtures("opened_release")
def test_a_row_that_raises_leaves_the_others_to_be_compared(sorted_pass, monkeypatch):  # noqa: F811
    _, project, _, _, _, _, path = sorted_pass
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.unlinked_words(id,why,at) values('other','unlinked','now')")
        db.execute("insert into mes.copy_files(run,pid,snapshot,folder,name,label,published,depends,at) "
                   "select run,0,'',folder,'first.png',label,1,1,at from mes.copy_files where pid=1")
    verdict = copies.verdict_now

    def raising(*args, **kw):
        if args[4] == 0:
            raise sqlite3.OperationalError("read interrupted")
        return verdict(*args, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(copies, "verdict_now", raising)
        again(project, start=True)
        assert not path.exists()


@pytest.mark.usefixtures("opened_release")
def test_a_staged_copy_whose_inspection_could_not_be_read_is_still_known_as_never_published(sorted_pass, monkeypatch):  # noqa: F811
    """The staged folder is the proof that nothing was handed out. It goes only after that is on record."""
    api, project, run, share, *_ = sorted_pass
    with monkeypatch.context() as patch:
        def stopped(*args, **kwargs):
            raise OSError("stopped")
        patch.setattr(os, "rename", stopped)
        patch.setattr(inspection, "_publication_stopped", lambda *args: None)
        patch.setattr(copies, "not_published", lambda *args, **kwargs: None)
        with pytest.raises(OSError, match="stopped"):
            export(api, run)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.copy_files set at='2026-12-23T00:00:00+00:00' where published=0")

    def damaged(*args):
        raise sqlite3.DatabaseError("damaged")

    with monkeypatch.context() as patch:
        patch.setattr(copies, "receipts", damaged)
        for _ in range(2):
            again(project)
            assert copies.issues(project)["waiting"] == 1
    again(project)
    assert copies.issues(project) is None and not exported(share)
    assert not [path for path in (share / "out").iterdir() if path.name.startswith(".")]
