"""What cannot be told about a pass copy stays on record and a person sees it (the rules behind T1 to T8 of
docs/rebuild/crosscheck-allowed-folders-round3-2026-12-22.md)."""
import errno
import json
import os
import sqlite3
from contextlib import closing
from threading import Event, Thread

import pytest

from backend.api.v2 import carried, decision_records, inspection, live_copies, store
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401  (fixtures)
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401  (fixtures)
    line, reject, sorted_pass, status_of_copy,
)
from backend.tests.test_crosscheck_paths import decide, shade, stop, until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_pass_copy_place_2026_12_22 import (  # noqa: F401  (no_round_by_itself: autouse fixture)
    alerts, listen, no_round_by_itself, receipt, shown, staged,
)


def base_of(run):
    return run.rsplit("/inspections", 1)[0]


def record(api, run, item, **values):
    return api.post(base_of(run) + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[{key: item[key] for key in ("run", "photoId", "publication") if key in item}],
        note="부품을 찾아 확인했습니다.", **values))


def fail_once(monkeypatch, wanted, error, *, first=lambda source, name, dirs: None):
    """The publishing rename of ``wanted`` fails once, after ``first`` did what the drive did."""
    replace, failed = live_copies._rename, Event()

    def failing(source, src_dir_fd, name, dst_dir_fd, file=None):
        if name.endswith(wanted) and not failed.is_set():
            failed.set()
            first(source, name, dict(src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd))
            raise OSError(error, os.strerror(error))
        return replace(source, src_dir_fd, name, dst_dir_fd, file)

    monkeypatch.setattr(live_copies, "_rename", failing)
    return failed


# ------------------------------------------------------------------ nobody can say whether it was published

@pytest.fixture
def unclear(line, monkeypatch):  # noqa: F811
    """The drive answered the publishing rename with an error, and neither file is there."""
    api, project, run, share, _, _ = line
    listen(project)
    with monkeypatch.context() as patch:
        failed = fail_once(patch, "part.png", errno.EIO,
                           first=lambda source, name, dirs: os.unlink(source, dir_fd=dirs["src_dir_fd"]))
        (share / "in" / "part.png").write_bytes(shade(200))
        assert failed.wait(30)
        until(lambda: not inspection._workers)
    return api, project, run, share


@pytest.mark.usefixtures("opened_release")
def test_a_person_is_told_at_once_and_the_plan_stays(unclear):
    api, project, run, share = unclear
    done, label, stage = receipt(project, run)
    assert (done, label) == (0, "합격") and stage
    issues = shown(api, run)
    item, = issues["items"]
    assert (issues["unclear"], issues["waiting"], issues["missing"], item["state"]) == (1, 0, 0, "unclear"), issues
    assert item["file"].endswith("part.png") and item["path"] == str(share / "out")
    assert alerts(project) == []  # the photo is a pass; nothing was withdrawn


@pytest.mark.usefixtures("opened_release")
def test_it_is_neither_receipted_nor_copied_again_and_the_watch_goes_on(unclear):
    api, project, run, share = unclear
    api.post(run + "/watch/resume").raise_for_status()
    (share / "in" / "next.png").write_bytes(shade(210))
    folder = share / "out" / "합격"
    until(lambda: [path.name for path in folder.glob("*next.png")])
    stop(api, run)
    assert not list(folder.glob("*part.png")) and staged(share) == []
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        copied, stage = db.execute("select copied,copiedStage from snapshots where pid=1").fetchone()
        assert copied == 1 and stage  # done with, and the plan says that there is no receipt
    name = run.split("/")[-1]
    assert live_copies.to_move(project, [f"{name}-1", f"{name}-2"], into_pass_folder=False) == 1   # the other one
    item, = shown(api, run)["items"]
    assert item["state"] == "unclear"
    assert record(api, run, item).status_code == 200 and shown(api, run) is None
    assert record(api, run, item).json()["code"] == "pass_copy_changed"


@pytest.mark.usefixtures("opened_release")
def test_rejected_afterwards_it_is_reported_as_gone_from_the_pass_folder(unclear):
    api, project, run, _ = unclear
    record(api, run, shown(api, run)["items"][0]).raise_for_status()
    reject(api, run, project)
    # What was recorded about the pass says nothing about the reject.
    assert status_of_copy(project) == ("missing", "not_in_pass_folder") and shown(api, run)["missing"] == 1
    assert len(alerts(project)) == 1


@pytest.mark.usefixtures("opened_release")
def test_a_file_that_comes_back_settles_it(unclear):
    api, project, run, share = unclear
    copy = share / "out" / "합격" / shown(api, run)["items"][0]["file"]
    copy.write_bytes(shade(200))
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: receipt(project, run) == (1, "합격", None))
    assert shown(api, run) is None and copy.read_bytes() == shade(200)


@pytest.mark.usefixtures("opened_release")
def test_a_file_with_other_bytes_is_not_the_copy(unclear):
    api, project, run, share = unclear
    copy = share / "out" / "합격" / shown(api, run)["items"][0]["file"]
    copy.write_bytes(shade(200)[:50])  # what a power cut leaves of a file that was not flushed
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: receipt(project, run)[0] == 1)
    assert receipt(project, run)[2] and shown(api, run)["unclear"] == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("error", [errno.ENOSPC, errno.EIO], ids=["full", "write error"])
def test_an_error_before_the_rename_took_effect_leaves_nothing_behind(line, monkeypatch, error):  # noqa: F811
    api, project, run, share, _, _ = line
    with monkeypatch.context() as patch:
        failed = fail_once(patch, "part.png", error)
        (share / "in" / "part.png").write_bytes(shade(200))
        assert failed.wait(30)
        if error == errno.ENOSPC:
            def full():
                with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
                    return (inspection.waiting_copies(db) or {}).get("cause") == "full"
            until(full)
            assert inspection._workers  # a full drive waits without stopping the watch
        else:
            until(lambda: not inspection._workers)
    assert receipt(project, run) == (0, None, None) and staged(share) == [] and shown(api, run) is None
    if error != errno.ENOSPC:
        api.post(run + "/watch/resume").raise_for_status()
    until(lambda: receipt(project, run) == (1, "합격", None), 30)
    assert len(list((share / "out" / "합격").iterdir())) == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("error,published", [(errno.EIO, False), (errno.EINVAL, True)])
def test_a_pass_is_planned_only_when_the_drive_has_its_staged_file(line, monkeypatch, error, published):  # noqa: F811
    """A write error stops the watch before the plan. A file system that cannot flush a folder is passed over."""
    api, project, run, share, _, _ = line
    sync, output, asked = os.fsync, (share / "out").stat(), []

    def flush(fd):
        if os.path.samestat(os.fstat(fd), output):
            asked.append(fd)
            raise OSError(error, os.strerror(error))
        return sync(fd)

    monkeypatch.setattr(os, "fsync", flush)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0] == 1 if published else asked and not inspection._workers)
    assert asked and receipt(project, run) == ((1, "합격", None) if published else (0, None, None))
    assert len(list((share / "out").glob("합격/*.png"))) == published and staged(share) == []


@pytest.mark.usefixtures("opened_release")
def test_a_drive_that_takes_its_time_holds_up_no_decision(line, monkeypatch):  # noqa: F811
    """What waits for the drive around a publication is done without the project lock."""
    api, project, run, share, _, _ = line
    flush, free = live_copies._flush, []

    def other_thread():
        with store.project_lock(project):
            free.append(1)

    def slow(*files):
        thread = Thread(target=other_thread, daemon=True)
        thread.start()
        thread.join(20)
        assert not thread.is_alive()
        flush(*files)

    monkeypatch.setattr(live_copies, "_flush", slow)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run) == (1, "합격", None))
    assert len(free) == 2  # the staged file before the plan, the pass folder before the receipt


@pytest.mark.usefixtures("opened_release")
def test_a_write_error_after_the_publication_keeps_the_plan(line, monkeypatch):  # noqa: F811
    api, project, run, share, _, _ = line

    def fail(self):
        raise OSError(errno.EIO, "writeback")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies.StagedCopy, "confirm", fail)
        (share / "in" / "part.png").write_bytes(shade(200))
        until(lambda: receipt(project, run)[2] and not inspection._workers)
    copy, = (share / "out" / "합격").glob("*.png")
    reject(api, run, project)
    assert not copy.exists() and status_of_copy(project) == ("moved", None)


@pytest.mark.usefixtures("opened_release")
def test_a_stop_of_the_project_between_the_two_looks_is_not_a_pass(line, monkeypatch):  # noqa: F811
    _, project, run, share, _, _ = line
    asked, whole = [], inspection.watch_copy_label

    def look(*args, **kwargs):
        asked.append(whole(*args, **kwargs))
        return asked[-1] if len(asked) == 1 else "재검"

    monkeypatch.setattr(inspection, "watch_copy_label", look)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0] == 1)
    assert asked[0] == "합격"
    assert receipt(project, run) == (1, "재검", None) and not list((share / "out").glob("합격/*.png"))


@pytest.mark.usefixtures("opened_release")
def test_a_folder_that_takes_its_time_holds_up_the_ledger_only_for_the_bound(line, monkeypatch):  # noqa: F811
    """The plan is committed before the rename. The rename itself has the ledger, so that no hold is stored between the last
    question and the moment the file can be taken (AC1), but only for ``LOCKED_SECONDS``: an output folder that takes its
    time holds up no decision's record for longer. Until 2026-12-23 the ledger was free at that moment, and the hold came
    too late."""
    _, project, run, share, _, _ = line
    monkeypatch.setattr(live_copies, "LOCKED_SECONDS", .5)
    replace, began, answer = live_copies._rename, Event(), Event()

    def silent(source, src_dir_fd, name, dst_dir_fd, file=None):
        if name.endswith("part.png"):
            began.set()
            assert answer.wait(60)
        return replace(source, src_dir_fd, name, dst_dir_fd, file)

    monkeypatch.setattr(live_copies, "_rename", silent)
    (share / "in" / "part.png").write_bytes(shade(200))
    try:
        assert began.wait(30)
        with closing(sqlite3.connect(store.v2_dir(project) / decision_records.FILE, timeout=10, isolation_level=None)) as db:
            db.execute("begin immediate")
            db.execute("rollback")
        assert not answer.is_set() and receipt(project, run)[0] == 0
    finally:
        answer.set()
    until(lambda: receipt(project, run)[0] == 1)
    assert receipt(project, run) == (1, "합격", None)


def test_a_pass_is_asked_about_with_the_model_that_gave_it(line, monkeypatch):  # noqa: F811
    """The watch took another model before this photo was copied (a full output folder can delay the copies). The model
    that passed it is no operating model any more, so the pass does not leave."""
    _, project, run, share, _, _ = line
    sort, changed = inspection.copy_watch_results, []

    def after_the_change(root, db, fd, **options):
        if not changed and db.execute("select 1 from photos where result is not null").fetchone():
            changed.append(1)
            db.execute("insert into watch_models(last_photo,at,previous_spec,model) values(1,'now',?,'model')",
                       (json.dumps(dict(options["recipe"], modelId="earlier-model")),))
            db.commit()
        return sort(root, db, fd, **options)

    monkeypatch.setattr(inspection, "copy_watch_results", after_the_change)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0] == 1)
    assert changed and receipt(project, run) == (1, "재검", None) and not list((share / "out").glob("합격/*.png"))


@pytest.mark.usefixtures("opened_release")
def test_a_stop_of_the_project_after_the_publication_takes_the_copy_back(line, monkeypatch):  # noqa: F811
    """C3 and C5: the look that puts the copy on record asks everything that stops a pass, not the photo alone."""
    _, project, run, share, _, _ = line
    asked, whole = [], inspection.watch_copy_label

    def look(*args, **kwargs):
        asked.append(whole(*args, **kwargs))
        return asked[-1] if len(asked) < 4 else "재검"   # the third is asked with the ledger held, at the rename (AC1)

    monkeypatch.setattr(inspection, "watch_copy_label", look)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: rows(project) and status_of_copy(project) == ("moved", None))
    assert asked[:4] == ["합격"] * 4
    assert not list((share / "out").glob("합격/*.png")) and len(list((share / "out").glob("재검/*.png"))) == 1


# ------------------------------------------------------------------ one photo of a watch has one file, and one row

def rows(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return db.execute("select pid,publication,state,ackAt from mes.live_copy_returns order by pid,publication").fetchall()


def test_the_record_of_an_earlier_version_is_kept_with_its_rows(tmp_path):
    with decision_records.connection(tmp_path) as db:
        db.execute("drop table mes.live_copy_returns")
        db.execute("""create table mes.live_copy_returns(
            run text not null, pid integer not null, name text not null, photo text, folder text not null,
            state text not null, reason text, actor text, at text not null, settledAt text, detail text,
            upgrade integer not null default 0, ackBy text, ackAt text, ackNote text, place text, stage text,
            primary key(run, pid))""")
        db.executemany("insert into mes.live_copy_returns(run,pid,name,folder,state,at,ackAt,stage) values(?,?,?,?,?,?,?,?)", [
            ("r", 1, "a.png", "f", "moved", "1", None, None), ("r", 2, "b.png", "f", "missing", "2", "3", None),
            ("r", 3, "c.png", "f", "pending", "3", None, ".staged")])
    for _ in range(2):  # and only once
        with decision_records.connection(tmp_path) as db:
            assert db.execute("select pid,publication,name,state,ackAt from mes.live_copy_returns order by pid").fetchall() == [
                (1, "", "a.png", "moved", None), (2, "", "b.png", "missing", "3"), (3, "", "c.png", "pending", None)]
            assert [name for name, in db.execute("select name from mes.sqlite_master where name like 'live_copy%' "
                                                 "order by name")] == ["live_copy_returns", "live_copy_state"]
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at) values('r',1,'2026_복사','a','f','pending','4')")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("insert into mes.live_copy_returns(run,pid,name,folder,state,at) values('r',1,'a','f','pending','4')")


@pytest.mark.usefixtures("opened_release")
def test_two_open_copies_of_a_photo_are_recorded_one_by_one(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, copy = sorted_pass
    copy.unlink()
    reject(api, run, project)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at) "
                   "values(?,1,'.earlier','x.png','검사','missing','2026-12-22T00:00:00+00:00')", (run.split("/")[-1],))
    items = shown(api, run)["items"]
    assert len(items) == 2 and len({item["publication"] for item in items}) == 2
    # Without saying which one, nothing is recorded.
    vague = record(api, run, dict(run=items[0]["run"], photoId=1))
    assert vague.status_code == 409 and vague.json()["code"] == "pass_copy_changed" and shown(api, run)["missing"] == 2
    record(api, run, items[0]).raise_for_status()
    left, = shown(api, run)["items"]
    assert left["publication"] == items[1]["publication"]
    record(api, run, dict(run=left["run"], photoId=1)).raise_for_status()  # the only open one
    assert shown(api, run) is None


def start_again(project):
    """The first use after a start that has to read every inspection again (an upgrade, a restore)."""
    carried._built.clear()
    carried._stale.add(carried._key(project))
    carried.ensure(project)
    live_copies.settle(project, retry=True, wait=None, start=True)


def rejected_with_its_removal_lost(api, run, monkeypatch):
    """No round follows either: the round compares the list with the records, and would find the copy."""
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        assert decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code == 200


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("named", [True, False])
def test_a_start_finds_the_second_removal_that_was_lost_and_does_not_repeat_it(sorted_pass, monkeypatch, named):  # noqa: F811
    """The photo was withdrawn once before. Its second rejection was kept and the removal of the second copy was not.
    ``named``: the earlier removal is of a version that gave every publication of the photo a row of its own."""
    api, project, run, _, _, _, copy = sorted_pass
    listen(project)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at) "
                   "values(?,1,?,?,'검사','moved','2026-12-22T00:00:00+00:00')",
                   (run.split("/")[-1], ".earlier" if named else "", copy.name))
    rejected_with_its_removal_lost(api, run, monkeypatch)
    assert copy.exists() and len(rows(project)) == 1
    start_again(project)
    found = rows(project)
    assert not copy.exists() and [row[1:3] for row in found] == [("", "moved")]
    for _ in range(2):
        start_again(project)
    assert rows(project) == found and alerts(project) == [] and shown(api, run) is None


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("state,detail", [("failed", "timeout"), ("missing", "pass_folder_missing"), ("failed", "folder_released")])
def test_an_open_removal_without_a_name_is_this_copys(sorted_pass, monkeypatch, state, detail):  # noqa: F811
    """A second row for the same copy would be a second alert, and one more to record."""
    api, project, run, _, _, _, copy = sorted_pass
    rejected_with_its_removal_lost(api, run, monkeypatch)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.live_copy_returns(run,pid,name,folder,state,detail,at) values(?,1,?,'검사',?,?,'1')",
                   (run.split("/")[-1], copy.name, state, detail))
    for _ in range(2):
        start_again(project)
        assert [row[1:3] for row in rows(project)] == [("", "moved")] and not copy.exists()


# ------------------------------------------------------------------ what an earlier version did not record

@pytest.mark.usefixtures("opened_release")
def test_a_copy_of_an_unrecorded_folder_waits_for_a_person_who_took_it_out(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, copy = sorted_pass
    listen(project)
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        db.execute("update run set spec=json_remove(spec,'$.watchCopyIdentity','$.watchCopyInode')")
        db.execute("update snapshots set copiedOutput=null,copiedFolder=null,copiedInside=null")
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.copy_files set registration=null,output=null,inside=null")
    reject(api, run, project)
    assert not copy.exists() and status_of_copy(project) == ("failed", "output_unconfirmed")
    live_copies.settle(project, retry=True, wait=None)
    issues = shown(api, run)
    item, = issues["items"]
    assert (issues["unconfirmed"], issues["waiting"], item["state"], item["path"]) == (1, 0, "unconfirmed", str(share / "out"))
    alert, = alerts(project)
    assert alert["folderUnconfirmed"] and alert["file"] == copy.name and str(share) not in alert["message"]
    assert api.delete(registration).json()["code"] == "withdrawn_copies_remain"
    assert record(api, run, item).json()["code"] == "copy_removal_required"
    record(api, run, item, removed=True).raise_for_status()
    live_copies.settle(project, retry=True, wait=None)
    assert shown(api, run) is None and len(alerts(project)) == 1
    assert api.delete(registration).status_code == 204


# ------------------------------------------------------------------ the list

@pytest.mark.usefixtures("opened_release")
def test_every_copy_can_be_reached_and_those_for_a_person_come_first(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, _ = sorted_pass
    kinds = [("missing", "not_in_pass_folder"), ("failed", "folder_released"), ("failed", "output_unconfirmed"),
             ("unclear", None)]
    with decision_records.connection(store.v2_dir(project)) as db:
        db.executemany("insert into mes.live_copy_returns(run,pid,name,folder,state,detail,at) values('r',?,'x.png','f',?,?,?)",
                       [(i, *kinds[i % 4], f"2026-12-01T00:00:{i:02}") for i in range(30)]
                       + [(100 + i, "failed", "timeout", f"2026-12-22T00:00:{i:02}") for i in range(25)])
    page, seen, sizes = shown(api, run), [], []
    while True:
        seen += [(item["photoId"], item["state"]) for item in page["items"]]
        sizes.append(len(page["items"]))
        if page["next"] is None:
            break
        reply = api.get(base_of(run) + "/operations-status/pass-copies", params=dict(offset=page["next"]))
        assert reply.status_code == 200, reply.text
        page = reply.json()
    assert sizes == [20, 20, 15] and len({pid for pid, _ in seen}) == 55
    assert all(state != "waiting" for _, state in seen[:30]) and all(state == "waiting" for _, state in seen[30:])
    assert (page["missing"], page["released"], page["unconfirmed"], page["unclear"], page["waiting"]) == (8, 8, 7, 7, 25)


def test_a_photo_rejected_at_the_moment_of_its_plan_is_found_by_the_plan_or_not_published(line, monkeypatch):  # noqa: F811
    """The decision comes after the look inside the plan's transaction: it waits for it, and then finds the plan."""
    api, project, run, share, _, _ = line
    from concurrent.futures import ThreadPoolExecutor
    pool, replies, plan = ThreadPoolExecutor(1), [], live_copies.plan

    def and_a_decision(*args, **kwargs):
        plan(*args, **kwargs)
        if not replies:
            replies.append(pool.submit(lambda: decide(api, run, api.get(run).json(), 1, "NG", 0, override=True)))

    monkeypatch.setattr(live_copies, "plan", and_a_decision)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: replies and replies[0].done())
    assert replies[0].result().status_code == 200
    live_copies.settle(project, retry=True, wait=None)
    until(lambda: not list((share / "out" / "합격").glob("*.png")))
    until(lambda: len(list((share / "out").glob("*/*part.png"))) == 1)
    pool.shutdown()
