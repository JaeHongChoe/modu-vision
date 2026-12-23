"""Ruling P4-4 of 2026-12-23: a stop is complete only when the numbers agree with what was received."""
import errno
from pathlib import Path
import sqlite3
import threading
import time
from types import SimpleNamespace

from backend.api.v2 import inspection, watch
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
    assert row["reason"] == watch.STOPPED_WITHOUT_COPY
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
