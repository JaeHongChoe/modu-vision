"""Ruling P4-4 of 2026-12-23: a stop is complete only when the numbers agree with what was received."""
from contextlib import closing
import errno
import os
from pathlib import Path
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, inspection, watch, watch_journal
from backend.tests.test_crosscheck_perf_round3_2026_12_22 import quiet_watch  # noqa: F401
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_watch_replaced_photos import picture


def folder_of(app_root, run):
    return next(Path(app_root).rglob(run.rsplit("/", 1)[1] + "/run.sqlite")).parent


def test_a_photo_whose_copy_cannot_be_written_is_counted_at_the_stop(quiet_watch, tmp_path, monkeypatch):
    api, folder, base, run = quiet_watch
    original = Path.write_bytes

    def partly(path, data):
        if path.name == "1":
            original(path, data[:100])
            raise OSError(errno.ENOSPC, "no space")
        return original(path, data)

    monkeypatch.setattr(Path, "write_bytes", partly)
    api.post(run + "/cancel").raise_for_status()
    ended = terminal(api, run)
    assert (ended["state"], ended["total"], ended["processed"], ended["counts"]) == ("aborted", 1, 1, {"REVIEW": 1})
    row, = api.get(run + "/photos").json()["items"]
    assert row["reason"] == watch.KEPT_UNUSED
    assert not (folder_of(tmp_path, run) / "1").exists()  # no part of a photo is left under its number
    assert len(api.get(base + "/decisions").json()["items"]) == 1


def test_a_stop_that_cannot_be_recorded_stays_open_and_ends_once_storage_works(quiet_watch, tmp_path, monkeypatch):
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    original, tried, repaired = watch.admit_stopped, [], threading.Event()

    def full(*args, **kwargs):
        if not repaired.is_set():
            tried.append(1)
            raise sqlite3.OperationalError("database or disk is full")
        return original(*args, **kwargs)

    monkeypatch.setattr(watch, "admit_stopped", full)
    api.post(run + "/cancel").raise_for_status()
    deadline = time.monotonic() + 30
    while len(tried) < 4:
        assert api.get(run).json()["state"] == "stopping" and time.monotonic() < deadline
        time.sleep(.02)
    assert api.get(run).json()["state"] == "stopping"
    repaired.set()
    ended = terminal(api, run)
    assert (ended["state"], ended["total"]) == ("aborted", 1)
    row, = api.get(run + "/photos").json()["items"]
    assert row["reason"] == watch.STOPPED and (folder_of(tmp_path, run) / "1").read_bytes() == picture(10)


def test_a_service_that_ends_first_leaves_the_stop_open(monkeypatch):
    monkeypatch.setattr(inspection, "record_stopped", lambda *a, **kw: (_ for _ in ()).throw(OSError("full")))
    ending = threading.Event()
    ending.set()
    app = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(inspection_shutdown=ending)))
    assert inspection.finish_stop(app, {}, Path("run"), {}) is False


def unwritable_lock(monkeypatch, root, blocked):
    opened = Path.open

    def read_only(path, *args, **kwargs):
        if path == root / ".worker.lock" and blocked:
            raise OSError(errno.EROFS, "read only")
        return opened(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", read_only)


def until(condition):
    deadline = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(.02)


def end_worker(api, root):
    """As when the service ends: the worker leaves everything as it is."""
    api.app.state.inspection_shutdown.set()
    until(lambda: root not in inspection._workers)
    api.app.state.inspection_shutdown.clear()


def test_a_live_inspection_that_cannot_be_owned_at_a_start_goes_on_once_it_can(quiet_watch, tmp_path, monkeypatch):
    """Found by the generated sequences: it ended as failed for good, with a photo waiting in it."""
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    root, blocked = folder_of(tmp_path, run), [1]
    unwritable_lock(monkeypatch, root, blocked)
    end_worker(api, root)
    until(lambda: api.get(run).json()["state"] == "failed")
    shown = api.get(run).json()
    assert shown["stopReason"] == inspection.UNREAD_MESSAGE and shown["queueLength"] == 1
    assert inspection.ledger().get(root.name).state == "running"
    blocked.clear()
    until(lambda: api.get(run).json()["state"] == "running")
    api.post(run + "/cancel").raise_for_status()
    ended = terminal(api, run)
    assert (ended["state"], ended["total"], ended["processed"], ended["queueLength"]) == ("aborted", 1, 1, 0)


def test_a_stop_whose_inspection_cannot_be_owned_ends_by_itself_once_it_can(quiet_watch, tmp_path, monkeypatch):
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    root, blocked = folder_of(tmp_path, run), [1]
    unwritable_lock(monkeypatch, root, blocked)
    end_worker(api, root)
    api.post(run + "/cancel").raise_for_status()
    time.sleep(.5)
    assert inspection.ledger().get(root.name).state == "stopping"
    blocked.clear()
    # Nobody asks for it meanwhile: the retry alone finishes it.
    until(lambda: inspection.ledger().get(root.name).state == "aborted")
    ended = api.get(run).json()
    assert (ended["total"], ended["processed"], ended["queueLength"]) == (1, 1, 0)


def test_a_stop_stays_open_while_the_folder_of_all_inspections_is_closed(quiet_watch, tmp_path, monkeypatch):
    """A closed folder says nothing about an inspection in it. It was taken for gone, and the stop ended without the
    photo that waited."""
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    root, blocked = folder_of(tmp_path, run), [1]
    unwritable_lock(monkeypatch, root, blocked)
    end_worker(api, root)
    api.post(run + "/cancel").raise_for_status()
    looked, unread = [], inspection.unread
    monkeypatch.setattr(inspection, "unread", lambda *args: looked.append((unread(*args), args)) or looked[-1][0])

    def state():
        return inspection.ledger().get(root.name).state

    mode = root.parent.stat().st_mode & 0o777
    root.parent.chmod(0)
    try:
        if os.path.lexists(root):
            pytest.skip("this process may read a closed folder")
        looked.clear()
        blocked.clear()  # from here on the closed folder alone keeps the worker out
        until(lambda: len(looked) >= 3 or state() != "stopping")
        assert state() == "stopping" and all(answer for answer, _ in looked)
        asked = looked[-1][1]
        assert api.get(base + "/decisions").json()["items"] == []
    finally:
        root.parent.chmod(mode)
    until(lambda: state() == "aborted")
    ended = api.get(run).json()
    assert (ended["total"], ended["processed"], ended["counts"], ended["queueLength"]) == (1, 1, {"REVIEW": 1}, 0)
    row, = api.get(run + "/photos").json()["items"]
    assert row["reason"] == watch.STOPPED and (root / "1").read_bytes() == picture(10)
    assert len(api.get(base + "/decisions").json()["items"]) == 1
    root.rename(tmp_path / "taken away")
    assert unread(*asked) is False  # gone from a folder that can be read


def test_a_stop_is_not_confirmed_while_a_count_disagrees(quiet_watch, monkeypatch):
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    asked, unrecorded = [], watch.unrecorded
    monkeypatch.setattr(watch, "unrecorded",
                        lambda *args: asked.append(1) or (1 if len(asked) < 4 else unrecorded(*args)))
    api.post(run + "/cancel").raise_for_status()
    ended = terminal(api, run)
    assert len(asked) == 4 and (ended["state"], ended["total"], ended["queueLength"]) == ("aborted", 1, 0)


def test_a_photo_whose_record_raises_keeps_no_other_from_being_recorded(quiet_watch, monkeypatch, caplog):
    """The rule for every loop over records: the one that raises is named, and the others are recorded all the same."""
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    for number in (2, 3):
        (folder / f"more{number}.png").write_bytes(picture(10 * number))
    until(lambda: api.get(run).json()["queueLength"] == 3)
    original, broken = decision_records.run_record, [1]

    def raises(db, root, project_id, spec, pid, *args):
        if broken and pid == 2:
            raise KeyError("something of this record")
        return original(db, root, project_id, spec, pid, *args)

    monkeypatch.setattr(decision_records, "run_record", raises)
    api.post(run + "/cancel").raise_for_status()
    until(lambda: "photos whose record raised: [2]" in caplog.text)
    shown = api.get(run).json()
    assert (shown["state"], shown["processed"], shown["counts"]) == ("stopping", 2, {"REVIEW": 2})
    assert len(api.get(base + "/decisions").json()["items"]) == 2
    broken.clear()
    ended = terminal(api, run)
    assert (ended["state"], ended["total"], ended["counts"], ended["queueLength"]) == ("aborted", 3, {"REVIEW": 3}, 0)
    assert len(api.get(base + "/decisions").json()["items"]) == 3


def test_a_ledger_that_does_not_open_ends_the_round_and_is_blamed_on_no_photo(quiet_watch, monkeypatch, caplog):
    """The other half of the rule: a file that does not open is not the fault of the photo that met it. The round ends
    there and is made again."""
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    for number in (2, 3):
        (folder / f"more{number}.png").write_bytes(picture(10 * number))
    until(lambda: api.get(run).json()["queueLength"] == 3)
    original, closed, asked = decision_records.run_record, [1], []

    def raises(db, root, project_id, spec, pid, *args):
        if closed:
            asked.append(pid)
            raise sqlite3.OperationalError("unable to open database file")
        return original(db, root, project_id, spec, pid, *args)

    monkeypatch.setattr(decision_records, "run_record", raises)
    api.post(run + "/cancel").raise_for_status()
    until(lambda: len(asked) >= 3)
    closed.clear()
    ended = terminal(api, run)
    assert (ended["state"], ended["total"], ended["counts"], ended["queueLength"]) == ("aborted", 3, {"REVIEW": 3}, 0)
    assert len(api.get(base + "/decisions").json()["items"]) == 3
    assert set(asked) == {1} and "photos whose record raised" not in caplog.text


def closed_copies(root):
    """Close the folder of the kept copies once the photo of ``quiet_watch`` is in it."""
    copies = root / watch.SPOOL
    until(lambda: copies.is_dir() and any(copies.iterdir()))
    kept, = copies.iterdir()
    copies.chmod(0)
    if os.access(copies, os.R_OK):
        copies.chmod(0o700)
        pytest.skip("this process may read a closed folder")
    return copies, kept


def test_a_stop_waits_for_a_copy_that_cannot_be_read_and_keeps_the_picture(quiet_watch, tmp_path, monkeypatch, caplog):
    """Row R157. The photo was recorded without its picture, and the copy, which was there all the time, was deleted."""
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    root = folder_of(tmp_path, run)
    copies, kept = closed_copies(root)
    try:
        api.post(run + "/cancel").raise_for_status()
        until(lambda: caplog.text.count("The photos waiting at the stop were not recorded") >= 3)
        shown = api.get(run).json()
        assert (shown["state"], shown["total"], shown["queueLength"]) == ("stopping", 0, 1)
    finally:
        copies.chmod(0o700)
    until(lambda: inspection.ledger().get(root.name).state == "aborted")
    ended = api.get(run).json()
    assert (ended["total"], ended["processed"], ended["counts"], ended["queueLength"]) == (1, 1, {"REVIEW": 1}, 0)
    row, = api.get(run + "/photos").json()["items"]
    assert row["reason"] == watch.STOPPED and (root / "1").read_bytes() == picture(10)
    assert api.get(run + "/photos/1/image").status_code == 200 and not copies.exists()


def test_a_stop_ends_when_a_copy_cannot_be_read_for_too_long_and_leaves_the_copy(quiet_watch, tmp_path, monkeypatch,
                                                                                 caplog):
    api, folder, base, run = quiet_watch
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    monkeypatch.setattr(watch, "COPY_WAIT_SECONDS", .3)
    root = folder_of(tmp_path, run)
    copies, kept = closed_copies(root)
    try:
        api.post(run + "/cancel").raise_for_status()
        until(lambda: inspection.ledger().get(root.name).state == "aborted")  # while the folder is still closed
    finally:
        copies.chmod(0o700)
    ended = api.get(run).json()
    assert (ended["total"], ended["processed"], ended["counts"], ended["queueLength"]) == (1, 1, {"REVIEW": 1}, 0)
    assert ended["replacedPhotos"]["count"] == 0
    page = api.get(run + "/photos")
    row, = page.json()["items"]
    assert (row["reason"], row["keptFile"]) == (watch.KEPT_UNUSED, kept.name) and str(root) not in page.text
    assert "보관한 파일은 삭제하지 않았습니다" in row["reasonMessage"]
    assert kept.read_bytes() == picture(10) and not (root / "1").exists() and caplog.text.count(kept.name) == 1
    refused = api.post(run + "/photos/1/decision", json=dict(decision="OK"))
    assert refused.status_code == 422 and refused.json()["code"] == "no_picture"
    api.post(run + "/photos/1/handled", json=dict(note="다시 촬영함")).raise_for_status()
    record, = api.get(base + "/decisions").json()["items"]
    assert record["verdict"] == "재검" and record["reasons"] == [watch.KEPT_UNUSED]
    assert api.get(run).json()["reviewCount"] == 0 and kept.exists()


def test_a_live_inspection_goes_on_past_a_copy_that_cannot_be_read(quiet_watch, tmp_path, monkeypatch):
    """The time is kept over a restart, the photo is recorded once it is over, and its copy outlives the stop."""
    api, folder, base, run = quiet_watch
    root = folder_of(tmp_path, run)
    until(lambda: api.get(run).json()["queueLength"] == 1 and any((root / watch.SPOOL).glob("*")))
    kept, = (root / watch.SPOOL).iterdir()
    opened = os.open

    def refuse(name, *args, **kwargs):
        if name == kept.name:
            raise OSError(errno.EIO, "read error")
        return opened(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", refuse)
    (folder / "next.tmp").write_bytes(picture(20))
    os.replace(folder / "next.tmp", folder / "part.png")

    def since():
        with closing(watch_journal.connect(root)) as db:
            return [row[0] for row in db.execute("select unread from watch_superseded")]

    until(lambda: any(since()))
    first = since()
    end_worker(api, root)
    until(lambda: api.get(run).json()["state"] == "running" and root in inspection._workers)
    assert since() == first and api.get(run).json()["total"] == 0
    monkeypatch.setattr(watch, "COPY_WAIT_SECONDS", 0)
    until(lambda: api.get(run).json()["processed"] == 1)
    shown = api.get(run).json()
    assert (shown["state"], shown["total"], shown["counts"], shown["queueLength"]) == ("running", 1, {"REVIEW": 1}, 1)
    until(lambda: len(api.get(base + "/decisions").json()["items"]) == 1)
    end_worker(api, root)
    until(lambda: api.get(run).json()["state"] == "running" and root in inspection._workers)
    api.post(run + "/cancel").raise_for_status()
    until(lambda: inspection.ledger().get(root.name).state == "aborted")
    ended = api.get(run).json()
    assert (ended["total"], ended["processed"], ended["queueLength"]) == (2, 2, 0)
    rows = {row["id"]: row["reason"] for row in api.get(run + "/photos").json()["items"]}
    assert rows == {1: watch.KEPT_UNUSED, 2: watch.STOPPED} and (root / "2").read_bytes() == picture(20)
    assert list((root / watch.SPOOL).iterdir()) == [kept] and kept.read_bytes() == picture(10)


def test_a_photo_that_cannot_be_written_at_the_stop_leaves_its_copy(quiet_watch, tmp_path, monkeypatch, caplog):
    """The copy was read, and there was no space for the photo. The copy is the only picture of a received part."""
    api, folder, base, run = quiet_watch
    root, original = folder_of(tmp_path, run), Path.write_bytes
    until(lambda: any((root / watch.SPOOL).glob("*")))
    kept, = (root / watch.SPOOL).iterdir()
    (folder / "part.png").unlink()

    def full(path, data):
        if path.parent == root:
            raise OSError(errno.ENOSPC, "no space")
        return original(path, data)

    with monkeypatch.context() as storage:
        storage.setattr(Path, "write_bytes", full)
        api.post(run + "/cancel").raise_for_status()
        terminal(api, run)
        until(lambda: root not in inspection._workers)

    def agrees():
        ended = api.get(run).json()
        assert (ended["state"], ended["total"], ended["processed"], ended["counts"], ended["queueLength"]) == (
            "aborted", 1, 1, {"REVIEW": 1}, 0)
        page = api.get(run + "/photos")
        row, = page.json()["items"]
        assert (row["reason"], row["keptFile"]) == (watch.KEPT_UNUSED, kept.name) and str(root) not in page.text
        assert "보관한 파일은 삭제하지 않았습니다" in row["reasonMessage"]
        record, = api.get(base + "/decisions").json()["items"]
        assert record["verdict"] == "재검" and record["reasons"] == [watch.KEPT_UNUSED]
        assert kept.read_bytes() == picture(10) and not (root / "1").exists()

    agrees()
    assert caplog.text.count(kept.name) == 1 and "could not be written at the stop" in caplog.text
    # The storage works again. Neither the tidying nor the next start of the service makes a photo of the copy.
    with inspection.connection(root) as db:
        watch.clean_spool(root, db)
    inspection.recover_watches(api.app)
    until(lambda: root not in inspection._workers)
    agrees()
    assert caplog.text.count(kept.name) == 1
    api.post(run + "/photos/1/handled", json=dict(note="다시 촬영함")).raise_for_status()
    assert api.get(run).json()["reviewCount"] == 0 and kept.exists()
