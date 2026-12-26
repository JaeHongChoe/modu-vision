"""One receipt and one expiry record for the same file, including repairs that happen after a timeout."""
import os
from pathlib import Path
from threading import Event
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import copy_records, decision_records, inspection_retention, live_copies, store
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    KINDS, PASS, REJECT, REVIEW, a_round_of_the_loop, floor, stored_evaluation_pass, team, unreadable,
)
from backend.tests.test_copy_retention_2026_12_22 import Installation


@pytest.fixture
def day(floor, monkeypatch):  # noqa: F811
    server = Installation(Path(floor.project["project_dir"]).parent)
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "1")
    server.in_force(days=1, after=time.time())
    return server


def check(day, patch):
    row, = [entry for entry in day.folders() if entry["output"]]
    with patch.context() as later:
        later.setattr(inspection_retention, "time", SimpleNamespace(time=lambda: time.time() + 2 * 86400))
        return inspection_retention.check(day.request, day.data, row, [], inspection_retention.rule(day.data))


def recorded(day, folder):
    copy_records._writer.submit(lambda: None).result(30)
    path, = day.recorded()
    assert Path(path).parent.name == folder
    return path


def expires(day, floor, folder, patch):
    path = floor.out / recorded(day, folder)
    assert path.is_file()
    other = path.with_name("다른 사진.png")
    other.write_bytes(path.read_bytes())
    kept = {p: p.read_bytes() for p in floor.out.rglob("*") if p.is_file() and p != path}
    assert check(day, patch)["removed"] == 1
    assert not path.exists() and day.recorded() == []
    assert {p: p.read_bytes() for p in floor.out.rglob("*") if p.is_file()} == kept


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("first,second,where", [("OK", None, REVIEW), ("OK", "NG", REJECT),
                                               (None, "OK", PASS), ("NG", None, REVIEW)])
def test_expiry_follows_the_verdict(day, floor, monkeypatch, kind, first, second, where):  # noqa: F811
    part = floor.copied(kind)
    if first:
        floor.say(part, first)
        floor.check(part, PASS if first == "OK" else REJECT)
    floor.say(part, second)
    floor.check(part, where)
    expires(day, floor, where, monkeypatch)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("back", [False, True])
def test_expiry_follows_the_settings_hold_and_its_end(day, floor, monkeypatch, kind, back):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    with monkeypatch.context() as patch:
        unreadable(patch)
        a_round_of_the_loop(floor.project)
        a_round_of_the_loop(floor.project)
        assert floor.files(part.run) == [(part.pid, REVIEW)]
        recorded(day, REVIEW)
        if not back:
            expires(day, floor, REVIEW, monkeypatch)
            return
    a_round_of_the_loop(floor.project)
    floor.check(part, PASS)
    expires(day, floor, PASS, monkeypatch)


@pytest.mark.parametrize("kind", KINDS)
def test_a_late_pass_taken_out_again_expires(day, floor, monkeypatch, kind):  # noqa: F811
    part = floor.copied(kind)
    path = floor.out / recorded(day, REVIEW)
    began, resume, landed, replace = Event(), Event(), Event(), os.replace

    def late(src, dst, **kw):
        if src == dst == path.name and not began.is_set():
            began.set()
            assert resume.wait(30)
            replace(src, dst, **kw)
            landed.set()
            return
        replace(src, dst, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "LOCKED_SECONDS", .25)
        patch.setattr(os, "replace", late)
        try:
            floor.say(part, "OK")
            assert began.wait(10)
            # A check in the second thread must not move this file to its private name.
            assert check(day, patch)["left"] == {"unavailable": 1}
            assert path.exists()
            floor.say(part, "NG")
        finally:
            resume.set()
            live_copies.settle(floor.project, retry=True, wait=None, join=True)
    assert landed.is_set()
    floor.check(part, REJECT)
    expires(day, floor, REJECT, monkeypatch)


def test_a_withdrawn_pass_is_settled_before_its_copy_record_is_written(day, floor, monkeypatch):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    old = recorded(day, PASS)
    busy, resume, moved = Event(), Event(), copy_records.moved

    def delayed(*args):
        busy.set()
        assert resume.wait(30)
        moved(*args)

    monkeypatch.setattr(copy_records, "moved", delayed)
    try:
        floor.say(part, "NG")
        floor.check(part, REJECT)
        assert busy.wait(10)
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            assert db.execute("select state from mes.live_copy_returns where run=?", (part.id,)).fetchone()[0] == "moved"
        assert check(day, monkeypatch)["left"] == {"unavailable": 1}
        with pytest.raises(inspection_retention.CopiesUnknown):
            inspection_retention.existing_copies(day.request, time.time(), lambda _: False)
        assert day.recorded() == [old]  # forget_missing must wait too
    finally:
        resume.set()
    expires(day, floor, REJECT, monkeypatch)
