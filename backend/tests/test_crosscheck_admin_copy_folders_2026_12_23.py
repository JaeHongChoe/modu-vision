"""Independent checks of the copy folders. A setup error must never count as a reproduced finding."""
import json
import os
import sqlite3
from contextlib import closing
from threading import Event

import pytest

from backend.api.v2 import decision_records, inspection, live_copies as copies, pass_stops, store
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401
    line, reject, sorted_pass,
)
from backend.tests.test_crosscheck_paths import decide, shade, stop, until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself, receipt  # noqa: F401
from backend.tests.test_pass_copy_publications_2026_12_22 import base_of, record
from backend.tests.test_per_verdict_copy_files_2026_12_23 import two_copies  # noqa: F401
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder


class Finding(AssertionError):
    pass


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Finding, reason=reason)


def ledger(project):
    return decision_records.connection(store.v2_dir(project))


def restart(project):
    copies.settle(project, start=True, retry=True, wait=None)


def change(api, run, word, version):
    decide(api, run, api.get(run).json(), 1, word, version, override=True).raise_for_status()


def test_hold_committed_before_watch_rename(line, monkeypatch):
    _, project, run, share, _, _ = line
    replace, seen = copies._rename, []

    def at_rename(src, src_dir_fd, dst, dst_dir_fd, file=None):
        if str(src).startswith(".") and str(dst).endswith("part.png"):
            with closing(sqlite3.connect(store.v2_dir(project) / decision_records.FILE, timeout=.1)) as db:
                try:
                    db.execute("insert into unlinked_words(id,why,at) values('other','unlinked','now')")
                    db.commit()
                except sqlite3.OperationalError as error:
                    assert "locked" in str(error)
                    return replace(src, src_dir_fd, dst, dst_dir_fd, file)
            replace(src, src_dir_fd, dst, dst_dir_fd, file)
            seen.append((share / "out" / copies.PASS / dst).exists())
            return
        return replace(src, src_dir_fd, dst, dst_dir_fd, file)

    monkeypatch.setattr(copies, "_rename", at_rename)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0])
    if any(seen):
        raise Finding("A committed unlinked rejection preceded the visible pass")


@pytest.mark.usefixtures("opened_release")
def test_stop_after_export_plan(sorted_pass, monkeypatch):
    api, project, run, share, *_ = sorted_pass
    key, plan, stopped = str(store.v2_dir(project)), copies.plan, []

    def stop_after_plan(*args, **kw):
        plan(*args, **kw)
        pass_stops.not_started(key)
        stopped.append(True)

    monkeypatch.setattr(copies, "plan", stop_after_plan)
    try:
        result = api.post(run + "/copy", json={"folder": "검사"})
        assert stopped and not pass_stops.settings_read(project)
        if list((share / "out").glob("*_복사 */합격/*.png")):
            raise Finding("A stopped project released the staged snapshot")
        assert result.status_code in (200, 409)
    finally:
        pass_stops.started(key)


@pytest.mark.usefixtures("opened_release")
@finding("AC3 withdrawal is visible after the decision committed")
def test_reader_at_withdrawal(sorted_pass, monkeypatch):
    api, project, run, _, _, _, path = sorted_pass
    move, seen = copies._move, []

    def observe(project, row, known):
        if path.exists():
            with ledger(project) as db:
                body, = db.execute("select body from mes.decisions where id=?", (row["run"] + "-1",)).fetchone()
                seen.append(json.loads(body)["verdict"])
        return move(project, row, known)

    monkeypatch.setattr(copies, "_move", observe)
    reject(api, run, project)
    assert not path.exists()
    if copies.REJECT in seen:
        raise Finding("The file could still be taken after rejection")


@pytest.mark.usefixtures("opened_release")
@finding("AC4 a timed out rename can release a rejected part")
def test_rejection_while_enter_is_late(sorted_pass, monkeypatch):
    api, project, run, _, _, _, path = sorted_pass
    reject(api, run, project)
    replace, began, resume, ended, seen = copies._rename, Event(), Event(), Event(), []
    monkeypatch.setattr(copies, "LOCKED_SECONDS", .25)

    def slow(src, src_dir_fd, dst, dst_dir_fd, file=None):
        if dst == path.name and not began.is_set():
            began.set()
            assert resume.wait(15)
            replace(src, src_dir_fd, dst, dst_dir_fd, file)
            seen.append(path.exists())
            ended.set()
            return
        return replace(src, src_dir_fd, dst, dst_dir_fd, file)

    monkeypatch.setattr(copies, "_rename", slow)
    try:
        change(api, run, "OK", 1)
        assert began.wait(5)
        change(api, run, "NG", 2)
        assert not path.exists()
    finally:
        resume.set()
        copies.settle(project, retry=True, wait=None, join=True)
    assert ended.is_set()
    if any(seen):
        raise Finding("The rename completed after the second rejection, before late repair")


@pytest.mark.usefixtures("opened_release")
def test_changed_bytes_never_enter_pass(sorted_pass):
    api, project, run, _, _, _, path = sorted_pass
    reject(api, run, project)
    other = path.parents[1] / copies.REJECT / path.name
    assert other.read_bytes() == shade(200)
    other.write_bytes(shade(10))
    change(api, run, "OK", 1)
    copies.settle(project, retry=True, wait=None)
    if path.exists() and path.read_bytes() == shade(10):
        raise Finding("A different picture was handed out as the approved photo")


def forget_export(project, run, *, receipt_too):
    with ledger(project) as db:
        assert db.execute("delete from mes.copy_files where snapshot!=''").rowcount == 1
        db.execute("delete from mes.live_copy_returns where publication!=''")
    if receipt_too:
        with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
            assert db.execute("delete from export_copies").rowcount == 1


@pytest.mark.usefixtures("opened_release")
def test_export_newer_than_backup(two_copies):
    api, project, run, _, _, _, exported = two_copies
    forget_export(project, run, receipt_too=True)
    reject(api, run, project)
    restart(project)
    if exported.exists() and copies.issues(project) is None:
        raise Finding("Only the watch file was withdrawn")


@pytest.mark.usefixtures("opened_release")
def test_return_after_manual_clearance(two_copies):
    api, project, run, _, _, _, exported = two_copies
    with ledger(project) as db:
        db.execute("update mes.copy_files set output=null,inside=null where snapshot!=''")
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        db.execute("update export_copies set output=null,inside=null")
    reject(api, run, project)
    item, = copies.issues(project)["items"]
    assert item["state"] == "unconfirmed" and not exported.exists()
    record(api, run, item, removed=True).raise_for_status()
    # The acknowledgement was true. The external folder is then restored independently.
    exported.write_bytes(shade(200))
    restart(project)
    if exported.exists() and copies.issues(project) is None:
        raise Finding("The acknowledged row also suppresses a later sighting")


@pytest.mark.usefixtures("opened_release")
def test_receipt_read_error_at_start(two_copies, monkeypatch):
    api, project, run, _, _, _, exported = two_copies
    reject(api, run, project)
    (exported.parents[1] / copies.REJECT / exported.name).rename(exported)
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        db.execute("update export_copies set label=?,inside=null", (copies.PASS,))
    forget_export(project, run, receipt_too=False)
    attempts = []

    def busy(*args):
        attempts.append(True)
        raise sqlite3.OperationalError("busy")

    with monkeypatch.context() as patch:
        patch.setattr(copies, "_unlisted", busy)
        restart(project)
    assert attempts
    copies.settle(project, retry=True, wait=None)
    missed = exported.exists() and copies.issues(project) is None
    restart(project)
    assert not exported.exists()
    if missed:
        raise Finding("A normal retry missed a file recoverable at a second start")


@pytest.mark.usefixtures("opened_release")
def test_unowned_file_with_watch_prefix(sorted_pass):
    """AC9, rewritten to decision 1 of the settlement (2026-12-23): a file under the name of a copy whose photo the
    inspection does not know still leaves the pass folder for 재검, with a finding, and never over another file."""
    _, project, run, _, _, _, path = sorted_pass
    foreign = path.with_name(run.split("/")[-1] + "-98765-other.png")
    foreign.write_bytes(shade(10))
    taken = path.parents[1] / copies.REVIEW / foreign.name
    taken.parent.mkdir(exist_ok=True)
    taken.write_bytes(shade(40))
    restart(project)
    if foreign.exists():
        raise Finding("A file that no photo stands for stayed in the pass folder")
    if taken.read_bytes() != shade(40):
        raise Finding("The file of that name in the review folder was replaced")
    assert sorted(file.read_bytes() for file in taken.parent.iterdir()) == sorted([shade(10), shade(40)])
    shown = copies.issues(project)
    if shown is None or shown["found"] != 1:
        raise Finding("Nobody was told that the file lay in the pass folder")
    item, = shown["items"]
    assert (item["state"], item["photoId"], item["place"]) == (copies.FOUND, 98765, copies.REVIEW)


@pytest.mark.usefixtures("opened_release")
def test_withdrawal_does_not_modify_replacement(sorted_pass):
    api, project, run, share, _, _, path = sorted_pass
    away, _ = replace_folder(share / "out")
    path.parent.mkdir()
    path.write_bytes(shade(10))
    reject(api, run, project)
    assert (away / copies.PASS / path.name).exists()
    if not path.exists() and (share / "out" / copies.REJECT / path.name).read_bytes() == shade(10):
        raise Finding("The server moved an unrelated photo on the other drive")


@pytest.mark.usefixtures("opened_release")
def test_export_to_replaced_registration(sorted_pass):
    api, _, run, share, *_ = sorted_pass
    replace_folder(share / "out")
    result = api.post(run + "/copy", json={"folder": "검사"})
    if result.status_code == 200 and list((share / "out").glob("*_복사 */합격/*.png")):
        raise Finding("The export was delivered to a replacement directory")


def test_first_publication_preserves_other_bytes(line):
    _, project, run, share, _, _ = line
    path = share / "out" / copies.PASS / (run.split("/")[-1] + "-1-part.png")
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(shade(10))
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0] or not inspection._workers or copies.issues(project))
    if path.read_bytes() == shade(200):
        raise Finding("The other photo disappeared during publication")


@pytest.mark.usefixtures("opened_release")
def test_no_clobber_on_withdrawal(sorted_pass):
    api, project, run, _, _, _, path = sorted_pass
    dest = path.parents[1] / copies.REJECT / path.name
    dest.parent.mkdir()
    dest.write_bytes(shade(10))
    reject(api, run, project)
    if dest.read_bytes() == shade(200):
        raise Finding("One of two distinct files is irretrievably gone")


@pytest.mark.usefixtures("opened_release")
def test_record_after_flush_error(sorted_pass, monkeypatch):
    api, project, run, _, _, _, path = sorted_pass

    def fail(*args):
        raise OSError(5, "flush failed")

    monkeypatch.setattr(copies, "_flush", fail)
    reject(api, run, project)
    assert not path.exists() and (path.parents[1] / copies.REJECT / path.name).exists()
    item, = copies.issues(project)["items"]
    if item["place"] == copies.PASS:
        raise Finding("The operator is sent to the old folder after a successful rename")


@pytest.mark.usefixtures("opened_release")
def test_stop_between_export_commits(two_copies):
    _, project, run, _, _, _, exported = two_copies
    root = inspection.home(project) / run.split("/")[-1]
    # Ledger committed, run transaction rolled back at process death.
    with inspection.connection(root) as db:
        assert db.execute("delete from export_copies").rowcount == 1
    restart(project)
    assert exported.exists()
    with inspection.connection(root) as db:
        if not db.execute("select 1 from export_copies").fetchone():
            raise Finding("A later ledger loss will leave the visible pass with no receipt")


@finding("AC16 restoring the old queue can discard an outstanding withdrawal")
def test_newer_failed_publication_survives_conversion(tmp_path):
    with closing(sqlite3.connect(tmp_path / "run.sqlite")) as db:
        db.execute("attach database ? as mes", (str(tmp_path / "queue.sqlite"),))
        db.execute("""create table mes.live_copy_returns(
            run text not null, pid integer not null, publication text not null default '', name text not null, photo text,
            folder text not null, state text not null, reason text, actor text, at text not null, settledAt text,
            detail text, upgrade integer not null default 0, ackBy text, ackAt text, ackNote text, place text,
            registration text, output text, passFolder text, known integer, stage text, snapshot text,
            primary key(run,pid,publication))""")
        db.executemany("""insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at,detail)
                          values('run',1,?,'photo.png','out',?,?,?)""",
                       [("", "moved", "1", None), (".later", "failed", "2", "timeout")])
        db.commit()
        copies.schema(db)
        copies.schema(db)
        if not db.execute("select 1 from mes.live_copy_returns where state='failed'").fetchone():
            raise Finding("An earlier settled row superseded the later open one")


@pytest.mark.usefixtures("opened_release")
@finding("AC17 the old receipt's folder identity does not survive conversion")
def test_premerge_pass_folder_identity(sorted_pass):
    _, project, run, _, _, _, path = sorted_pass
    root = inspection.home(project) / run.split("/")[-1]
    with ledger(project) as db:
        db.execute("delete from mes.copy_files")
    with inspection.connection(root) as db:
        db.execute("alter table snapshots rename column copiedInside to copiedPassFolder")
        saved, = db.execute("select copiedPassFolder from snapshots").fetchone()
        assert saved == f"{path.parent.stat().st_dev}:{path.parent.stat().st_ino}"
    restart(project)
    with ledger(project) as db:
        if db.execute("select inside from mes.copy_files").fetchone()[0] != saved:
            raise Finding("A known pass directory was converted to an unknown one")


@pytest.mark.parametrize("kind", ["watch", "export"])
def test_unbounded_rename_under_project_lock(line, monkeypatch, kind):
    api, project, run, share, _, _ = line
    module, call = (copies, "_rename") if kind == "watch" else (os, "rename")
    rename, owned = getattr(module, call), []

    def observe(src, *args, **kw):
        dst = args[1 if kind == "watch" else 0]
        if str(src).startswith(".") and (str(dst).endswith("part.png") or "_복사 " in str(dst)):
            owned.append(store.project_lock(project)._is_owned())
        return rename(src, *args, **kw)

    monkeypatch.setattr(module, call, observe)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0])
    if kind == "export":
        stop(api, run)
        api.post(run + "/copy", json={"folder": "검사"}).raise_for_status()
    assert owned
    if any(owned):
        raise Finding("A direct output rename can wait with the project locked")


@pytest.mark.usefixtures("opened_release")
def test_pass_missing_at_start_is_visible(sorted_pass):
    """AC19, rewritten to decision 4 of the settlement (2026-12-23): a published pass that was taken out of the folder is
    no finding, a person takes these files. The record still says that it was published, where and when."""
    api, project, run, _, _, _, path = sorted_pass
    path.unlink()
    restart(project)
    result = api.get(base_of(run) + "/operations-status")
    result.raise_for_status()
    if result.json()["passCopyIssues"] is not None:
        raise Finding("Taking a published pass out of the folder was reported as a defect")
    with ledger(project) as db:
        kept = db.execute("select label,published,name,at from mes.copy_files where run=? and pid=1",
                          (run.split("/")[-1],)).fetchall()
    assert [tuple(row)[:3] for row in kept] == [(copies.PASS, 1, path.name)] and kept[0][3]
    assert receipt(project, run)[:2] == (1, copies.PASS)


def test_base_conversion_rolls_back_on_interruption_and_retries(tmp_path):
    """Interrupt between importing the watch queue and dropping the export queue."""
    path = tmp_path / "ledger.sqlite"
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ? as mes", (str(path),))
        for kind in ("live", "export"):
            extra = "upgrade integer not null default 0" if kind == "live" else "snapshot text not null"
            key = "run,pid" if kind == "live" else "run,pid,snapshot"
            db.execute(f"""create table mes.{kind}_copy_returns(
                run text not null, pid integer not null, name text not null, photo text, folder text not null,
                state text not null, reason text, actor text, at text not null, settledAt text, detail text,
                {extra}, ackBy text, ackAt text, ackNote text, primary key({key}))""")
        db.execute("insert into mes.live_copy_returns(run,pid,name,folder,state,at,upgrade,ackAt) "
                   "values('r',1,'w','f','missing','1',1,'2')")
        db.execute("insert into mes.export_copy_returns(run,pid,name,folder,state,at,snapshot) "
                   "values('r',1,'e','f','pending','2','export')")
        db.commit()

        def interrupt(action, name, *_):
            if action == sqlite3.SQLITE_DROP_TABLE and name == "export_copy_returns":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        db.set_authorizer(interrupt)
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            copies.schema(db)
        assert not db.in_transaction
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ? as mes", (str(path),))
        assert "publication" not in copies._columns(db, "live_copy_returns")
        assert db.execute("select name from mes.export_copy_returns").fetchall() == [("e",)]
        for _ in range(2):
            copies.schema(db)
            assert db.execute("select publication,name,state,upgrade,ackAt from mes.live_copy_returns "
                              "order by publication").fetchall() == [
                ("", "w", "missing", 1, "2"), ("export", "e", "pending", 0, None)]


def test_join_conversion_can_resume_between_columns(tmp_path):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ? as mes", (str(tmp_path / "ledger.sqlite"),))
        db.execute("""create table mes.live_copy_returns(
            run text not null, pid integer not null, publication text not null default '', name text not null, photo text,
            folder text not null, state text not null, reason text, actor text, at text not null, settledAt text, detail text,
            upgrade integer not null default 0, ackBy text, ackAt text, ackNote text, snapshot text,
            target text, recheck integer not null default 0, primary key(run,pid,publication))""")
        db.execute("""create table mes.copy_files(
            run text not null, pid integer not null, snapshot text not null, folder text not null, name text not null,
            exact integer not null default 1, photo text, label text, pixels text, published integer not null,
            depends integer not null default 0, stage text, at text not null, primary key(run,pid,snapshot))""")
        db.execute("insert into mes.live_copy_returns(run,pid,publication,snapshot,name,folder,state,at,recheck) "
                   "values('r',1,'s','s','e','f','missing','1',1)")
        db.execute("insert into mes.copy_files(run,pid,snapshot,folder,name,published,at,stage) "
                   "values('r',1,'s','f','e',0,'1','.stage')")
        db.commit()
        db.execute("alter table mes.copy_files add column registration text")
        for _ in range(2):
            copies.schema(db)
            assert db.execute("select publication,snapshot,recheck,place from mes.live_copy_returns").fetchall() == [
                ("s", "s", 1, None)]
            assert db.execute("select stage,output,inside,entering from mes.copy_files").fetchall() == [
                (".stage", None, None, 0)]


@pytest.mark.usefixtures("opened_release")
def test_stop_after_export_rename_then_pickup(two_copies):
    api, project, run, share, _, _, exported = two_copies
    snapshot = exported.parents[1]
    # Reconstruct the durable state just after rename, before either final commit.
    with ledger(project) as db:
        assert db.execute("update mes.copy_files set published=0,stage=? where snapshot=?",
                          ("." + "a" * 32, snapshot.name)).rowcount == 1
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        assert db.execute("delete from export_copies").rowcount == 1
    snapshot.rename(share / "picked-up")
    restart(project)
    reject(api, run, project)
    with ledger(project) as db:
        left = db.execute("select 1 from mes.copy_files where snapshot=?", (snapshot.name,)).fetchone()
    if not left and copies.issues(project) is None:
        raise Finding("The consumed snapshot has neither a record nor a missing-pass alert")


@pytest.mark.usefixtures("opened_release")
def test_comparison_raises_after_finding_a_stale_pass(sorted_pass, monkeypatch):
    _, project, _, _, _, _, path = sorted_pass
    with ledger(project) as db:
        db.execute("insert into mes.unlinked_words(id,why,at) values('other','unlinked','now')")
        db.execute("insert into mes.copy_files(run,pid,snapshot,folder,name,label,published,depends,at) "
                   "select run,2,'',folder,'next.png',label,1,1,at from mes.copy_files where pid=1")
    # Check below that the real pass was read before the injected exception.
    verdict, first = copies.verdict_now, []

    def interrupted(*args, **kw):
        if first:
            raise sqlite3.OperationalError("read interrupted")
        result = verdict(*args, **kw)
        first.append((args[4], result.label))
        return result

    with monkeypatch.context() as patch:
        patch.setattr(copies, "verdict_now", interrupted)
        restart(project)
    assert first == [(1, copies.REVIEW)]
    exposed = path.exists() and copies.issues(project) is None
    copies.settle(project, retry=True, wait=None)
    assert not path.exists()
    if exposed:
        raise Finding("A known withdrawal was discarded until another round")
