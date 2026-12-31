"""Third review. Compare actual copies in temporary watch outputs with decisions and durable records."""
import errno
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

import pytest

from backend.api.v2 import decision_records, inspection, live_copies, store
from backend.tests import test_folder_grants_upgrade_2026_12_22 as upgrade
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401
    deliver, line, reject, sorted_pass, status_of_copy,
)
from backend.tests.test_crosscheck_paths import publish, returns, shade, stop, until
from backend.tests.test_crosscheck_verdict import decide, passed, stored_evaluation_pass  # noqa: F401
from backend.tests.test_folder_grants_upgrade_2026_12_22 import granted  # noqa: F401
from backend.tests.test_pass_copy_place_2026_12_22 import receipt, shown, stop_at_publication
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder


class Discrepancy(AssertionError):
    """The defect a test reproduces. T1 to T8 were strict expected failures when this file was written."""


def test_rejected_before_plan(line, monkeypatch):  # noqa: F811
    api, project, run, share, _, _ = line
    original, replace = inspection.copy_photo_name, live_copies._rename
    replies, observed = [], []

    def before_plan(*args):
        if not replies:
            replies.append(decide(api, run, api.get(run).json(), 1, "NG", 0, override=True))
        return original(*args)

    def publish(source, src_dir_fd, name, dst_dir_fd, file=None):
        result = replace(source, src_dir_fd, name, dst_dir_fd, file)
        if name.endswith("part.png"):
            path = share / "out" / "합격" / name
            if path.exists():
                observed.append(path.read_bytes())
        return result

    monkeypatch.setattr(inspection, "copy_photo_name", before_plan)
    monkeypatch.setattr(live_copies, "_rename", publish)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0] == 1)
    stop(api, run)
    assert replies[0].status_code == 200 and passed(api, run) == 0
    if observed == [shade(200)]:
        raise Discrepancy("The next process could read the rejected photo before the later move")
    assert not observed


@pytest.mark.usefixtures("opened_release")
def test_ambiguous_rename_error(line, monkeypatch):  # noqa: F811
    api, project, run, share, _, _ = line
    replace, renamed = live_copies._rename, Event()

    def unanswered(source, src_dir_fd, name, dst_dir_fd, file=None):
        result = replace(source, src_dir_fd, name, dst_dir_fd, file)
        if name.endswith("part.png") and not renamed.is_set():
            renamed.set()
            raise OSError(errno.EIO, "rename reply lost")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_rename", unanswered)
        copy = deliver(share)
        assert renamed.wait(10)
        until(lambda: not inspection._workers)
    reject(api, run, project)
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: receipt(project, run)[0] == 1)
    stop(api, run)
    live_copies.settle(project, retry=True, wait=None)
    if copy.exists() and not returns(project):
        assert copy.read_bytes() == (share / "out" / "불합격" / copy.name).read_bytes() == shade(200)
        assert shown(api, run) is None and passed(api, run) == 0
        raise Discrepancy("The same rejected part is in both folders with no withdrawal")
    assert not copy.exists()


@pytest.mark.usefixtures("opened_release")
def test_separate_pass_volume(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, copy = sorted_pass
    _, reconnect = replace_folder(copy.parent)
    try:
        reject(api, run, project)
    finally:
        reconnect()
    live_copies.settle(project, retry=True, wait=None)
    if copy.exists() and status_of_copy(project) == ("missing", "not_in_pass_folder"):
        assert shown(api, run)["missing"] == 1 and copy.read_bytes() == shade(200)
        raise Discrepancy("The reconnected pass volume still contains a copy recorded as missing")
    assert not copy.exists()


@pytest.mark.usefixtures("opened_release")
def test_legacy_duplicate_output(sorted_pass):  # noqa: F811
    api, project, run, share, _, _, copy = sorted_pass
    root = inspection.home(project) / run.split("/")[-1]
    with inspection.connection(root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        spec.pop("watchCopyIdentity", None)
        spec.pop("watchCopyInode", None)
        db.execute("update run set spec=?", (json.dumps(spec),))
        db.execute("update snapshots set copiedOutput=null,copiedFolder=null")
    original, reconnect = replace_folder(share / "out")
    try:
        copy.parent.mkdir()
        shutil.copy2(original / "합격" / copy.name, copy)
        reject(api, run, project)
    finally:
        reconnect()
    live_copies.settle(project, retry=True, wait=None)
    if copy.exists() and status_of_copy(project)[0] == "moved":
        assert shown(api, run) is None and copy.read_bytes() == shade(200)
        raise Discrepancy("Only the duplicate was moved")
    assert not copy.exists() or shown(api, run)["waiting"] == 1


@pytest.mark.usefixtures("opened_release")
def test_failed_move_flush(sorted_pass, monkeypatch):  # noqa: F811
    api, project, run, _, _, _, copy = sorted_pass
    sync, failed = os.fsync, []
    source = copy.parent.stat()

    def writeback(fd):
        if os.path.samestat(os.fstat(fd), source):
            failed.append(fd)
            raise OSError(errno.EIO, "directory writeback failed")
        return sync(fd)

    monkeypatch.setattr(os, "fsync", writeback)
    reject(api, run, project)
    assert failed and not copy.exists()
    if status_of_copy(project)[0] == "moved" and shown(api, run) is None:
        raise Discrepancy("The pass directory failed to flush but the ledger says moved")
    assert shown(api, run)["waiting"] == 1


@pytest.mark.usefixtures("opened_release")
def test_stage_lost_before_publication(line, monkeypatch):  # noqa: F811
    api, project, run, share, _, _ = line
    with monkeypatch.context() as patch:
        stop_at_publication(share, patch)
    output = share / "out"
    stage = receipt(project, run)[2]
    assert stage and not list((output / "합격").glob("*.png"))
    (output / stage).unlink()  # model loss of an unflushed directory entry
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: receipt(project, run)[0] == 1 or not inspection._workers)
    stop(api, run)
    assert passed(api, run) == 1
    if receipt(project, run) == (1, "합격", None) and not list((output / "합격").glob("*.png")):
        raise Discrepancy("The only staged file was lost, yet the watch claims to have copied a pass")


@pytest.mark.usefixtures("opened_release")
def test_two_withdrawals_across_resort(line, monkeypatch):  # noqa: F811
    api, project, run, share, _, _ = line

    def full(*args):
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "copied", full)
        copy = deliver(share)
        until(lambda: not inspection._workers)
    reject(api, run, project)
    assert not copy.exists() and status_of_copy(project)[0] == "moved"
    # Adjusted: the photo has one file, which follows its verdict both ways. It is in 불합격 now and on record there, so
    # there is no second sort that could be stopped, and the pass below brings the same file back.
    assert receipt(project, run) == (1, "불합격", None)
    decide(api, run, api.get(run).json(), 1, "OK", 1, override=True).raise_for_status()
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: receipt(project, run)[0] == 1)
    stop(api, run)
    assert copy.exists() and passed(api, run) == 1
    decide(api, run, api.get(run).json(), 1, "NG", 2, override=True).raise_for_status()
    live_copies.settle(project, retry=True, wait=None)
    assert passed(api, run) == 0
    if copy.exists() and status_of_copy(project)[0] == "moved":
        assert copy.read_bytes() == shade(200) and shown(api, run) is None
        raise Discrepancy("The second rejection was hidden by the first move")
    assert not copy.exists()


@pytest.mark.usefixtures("opened_release")
def test_released_file_behind_waiting_rows(sorted_pass):  # noqa: F811
    api, project, run, _, _, registration, copy = sorted_pass
    assert api.delete(registration).status_code == 204
    reject(api, run, project)
    first, = shown(api, run)["items"]
    assert first["state"] == "released" and first["file"] == copy.name
    # One real late withdrawal, then a full page of newer, non-acknowledgeable rows.
    now = datetime.now(timezone.utc)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.executemany(
            """insert into mes.live_copy_returns(run,pid,name,photo,folder,state,detail,at)
               values(?,?,?,?,'다른 검사','failed','output_changed',?)""",
            [("b" * 32, i, f"copy-{i}.png", f"{i}.png", (now + timedelta(seconds=i)).isoformat())
             for i in range(1, 21)],
        )
    notice = shown(api, run)
    assert notice["released"] == 1 and notice["waiting"] == 20 and copy.is_file()
    if all(item["state"] == "waiting" for item in notice["items"]) and not notice.get("next"):
        raise Discrepancy("No visible file, folder or removal action for the released copy")


@pytest.mark.usefixtures("opened_release")
def test_same_input_name_two_inspections(sorted_pass):  # noqa: F811
    api, project, first, share, _, _, original = sorted_pass
    base = first.rsplit("/inspections", 1)[0]
    publish(share / "in" / "part.png", shade(201))
    start = api.post(base + "/models/model/inspections/watch",
                     json=dict(folder="검사", copyTo="검사", quietSeconds=.1, publication="rename"))
    start.raise_for_status()
    second = base + "/inspections/" + start.json()["id"]
    try:
        until(lambda: receipt(project, second)[0] == 1)
    finally:
        stop(api, second)
    other, = set(original.parent.glob("*.png")) - {original}
    assert original.read_bytes() == shade(200) and other.read_bytes() == shade(201)
    reject(api, first, project)
    assert not original.exists() and other.read_bytes() == shade(201) and passed(api, second) == 1


@pytest.mark.skipif(sys.platform != "linux", reason="the installation tools run on Linux")
def test_upgrade_output_and_second_restart(granted, tmp_path, monkeypatch):  # noqa: F811
    """Capture just the permission summary from the real upgrade rehearsal, then restart once more."""
    execute, summary = subprocess.run, []

    def capture(command, *args, **kwargs):
        result = execute(command, *args, **kwargs)
        if isinstance(command, list) and Path(command[0]).name == "upgrade":
            summary.extend(row for row in result.stdout.splitlines() if row.startswith(("허용 경로 ·", "승인 대기 ·")))
        return result

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", capture)
        upgrade.test_the_upgrade_tool_keeps_them_and_prints_the_numbers(granted, tmp_path)
    print("\n".join(summary))
    assert len(summary) == 2 and "이전부터 승인을 기다리는" in summary[1]
    assert upgrade.seen(granted[0]) == (2, ("kept", 2, 1))
