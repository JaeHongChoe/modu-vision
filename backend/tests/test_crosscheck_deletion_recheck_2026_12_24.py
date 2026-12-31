"""Independent checks on synthetic copies and backups after the deletion repairs."""
from contextlib import closing
import errno
import gzip
import io
import json
import math
import os
import random
import sqlite3
import sys
import tarfile
import zlib
from types import SimpleNamespace

import pytest

from backend import backup_rotation, backup_schedule, upgrade_return as undo
from backend.api.v2 import copy_records, inspection, inspection_retention as retention, live_copies as live, store
from backend.tests.test_copy_folders_follow_2026_12_23 import floor, team  # noqa: F401
from backend.tests.test_crosscheck_deletion_2026_12_24 import (  # noqa: F401
    DAY, NAME, NOW, START, Installation, drain, expect, interrupted, ledger, opened, projects, publish, site,
    upgrades,
)

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux copy handling")
PERSONAL = b"personal copy"


def move(place, target):
    row = dict(folder="보관함", name=NAME, exact=True, target=target)
    result = live._move(place.project, row, False)
    drain()
    return result


def settle(line):
    live.settle(line.project, wait=None, join=True)
    drain()


def reports(line):
    setup = Installation(store.v2_dir(line.project).parent.parent)
    row, = [one for one in setup.folders() if one["output"] == str(line.out)]
    report = retention.check(setup.request, setup.data, row, [], retention.Rule(0, math.inf))
    assert not report.get("error"), report
    storage = line.api.get("/api/v2/server/copy-reports").raise_for_status().json()["items"]
    saved, = [item for item in storage if item["output"] == str(line.out)]
    assert saved["checkedAt"] == report["checkedAt"]
    return line.issues(), saved


def test_original_pass_returns_after_rejection(floor):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    settle(floor)
    floor.check(part, live.PASS)
    copy, = floor.out.rglob("*.png")
    original = floor.out.rename(floor.out.with_name("original"))
    other = floor.out / live.REJECT / copy.name
    other.parent.mkdir(parents=True)
    other.write_bytes(PERSONAL)
    try:
        floor.say(part, "NG")
        settle(floor)
        assert floor.said(part) == live.REJECT
    finally:
        floor.out.rename(floor.out.with_name("other"))
        original.rename(floor.out)
    live.settle(floor.project, retry=True, start=True, wait=None)
    drain()
    issues, saved = reports(floor)
    expect(not copy.exists() or issues or saved.get("waiting") or saved.get("unrecorded"),
           (floor.files(part.run), issues, saved))


def test_fallback_preserves_concurrent_publication(site, monkeypatch):  # noqa: F811
    src = publish(site)
    dest = site.out / live.REJECT / NAME
    dest.parent.mkdir()
    monkeypatch.setattr(live, "_renameat2", None)
    real = live._rename
    published = []

    def rename(*args, **kwargs):
        if not published:
            with dest.open("xb") as stream:
                stream.write(PERSONAL)
            published.append(dest)
        return real(*args, **kwargs)

    monkeypatch.setattr(live, "_rename", rename)
    result = move(site, live.REJECT)
    if published:
        expect(dest.read_bytes() == PERSONAL, (result, src.exists(), dest.read_bytes()))
    else:
        assert result[0] == live.FAILED and src.is_file() or dest.read_bytes() == b"original"


def test_same_bytes_do_not_prove_ownership(site):  # noqa: F811
    src = publish(site, live.PASS)
    personal = site.out / live.REVIEW / NAME
    personal.parent.mkdir()
    personal.write_bytes(src.read_bytes())
    assert personal.stat().st_ino != src.stat().st_ino
    assert site.recorded() == [f"{live.PASS}/{NAME}"]
    result = move(site, live.REJECT)
    expect(personal.exists(), (result, site.recorded()))


def test_edited_review_is_not_moved(site):  # noqa: F811
    src = publish(site)
    src.write_bytes(PERSONAL)
    result = move(site, live.REJECT)
    expect(src.is_file() and src.read_bytes() == PERSONAL, result)


@pytest.mark.parametrize("replaced", [False, True], ids=["original", "replacement"])
def test_reused_name_after_expiration(site, replaced):  # noqa: F811
    path = publish(site)
    assert site.sweep().removed == 1 and not site.recorded()
    if replaced:
        site.out.rename(site.out.with_name("offline"))
        path.parent.mkdir(parents=True)
    path.write_bytes(PERSONAL)
    result = move(site, live.REJECT)
    expect(path.exists(), result)


def test_reconnected_volume_requires_proof_per_file(site):  # noqa: F811
    publish(site, live.REVIEW)
    personal = site.out / live.PASS / NAME
    personal.parent.mkdir()
    personal.write_bytes(PERSONAL)
    with copy_records.connection(site.data) as db, db:
        assert db.execute("update copies set root_dev=root_dev+1").rowcount == 1
    result = move(site, live.REJECT)
    expect(personal.exists() and personal.read_bytes() == PERSONAL, (result, site.recorded()))


def test_batch_failure_keeps_unlisted_note(floor, monkeypatch):  # noqa: F811
    run, _ = floor.inspected()
    notes = []
    real = os.rename

    def fail_publication(src, dst, *args, **kwargs):
        if kwargs.get("src_dir_fd") is not None and (floor.out / src).is_dir():
            note = floor.out / src / "note"
            note.write_bytes(PERSONAL)
            notes.append(note)
            raise OSError(errno.ENOSPC, "full")
        return real(src, dst, *args, **kwargs)

    local_os = SimpleNamespace(**vars(os))
    local_os.rename = fail_publication
    with monkeypatch.context() as patch:
        patch.setattr(live, "os", local_os)
        try:
            response = floor.api.post(run + "/copy", json={"folder": "sorted"})
        except OSError as error:
            assert error.errno == errno.ENOSPC
        else:
            assert response.status_code >= 400
    note, = notes
    expect(note.is_file() and note.read_bytes() == PERSONAL, list(floor.out.iterdir()))
    finding, = live.issues(floor.project)["items"]
    assert finding["finding"] and finding["reason"] == live.STAGE and finding["file"] == note.parent.name


# DR08 is no fault (ruling of 2026-12-24): inside a staging folder the program made, a file under a planned name with the
# planned bytes is the program's. A file with other bytes, or with a name outside the plan, stays and is named.
@pytest.mark.parametrize("left", [None, "other bytes", "another name"])
def test_staged_file_replaced_by_a_person(site, left):  # noqa: F811
    stage = site.out / ("." + "b" * 32)
    staged = stage / live.REVIEW / NAME
    staged.parent.mkdir(parents=True)
    photo = site.data / "photo"
    photo.write_bytes(b"original")
    with opened(staged.parent) as folder, opened(site.out) as fd:
        item = inspection.copy_file(photo, folder, NAME)
        site.records("보관함", fd).wrote([(f"batch/{live.REVIEW}/{NAME}", item)])
    staged.rename(site.out / "saved")
    staged.write_bytes(PERSONAL if left == "other bytes" else photo.read_bytes())
    assert staged.stat().st_ino != item.ino
    if left == "another name":
        (staged.parent / "note").write_bytes(PERSONAL)
    with opened(site.out) as fd:
        cleared = live._clear_stage(fd, stage.name, [(live.REVIEW, NAME, photo)])
    if left is None:
        assert not stage.exists() and cleared
    else:
        kept = staged if left == "other bytes" else staged.parent / "note"
        assert kept.read_bytes() == PERSONAL and not cleared
        assert left != "another name" or not staged.exists()


def test_clock_jump_with_stale_records(site, monkeypatch):  # noqa: F811
    old = publish(site, name="older.jpg")
    with copy_records.connection(site.data) as db, db:
        db.execute("update copies set written_at=?", (START - 10 * DAY,))
    current = publish(site)
    rule = retention.Rule(30, START - DAY)
    row, = site.folders()
    clock = SimpleNamespace(time=lambda: START + DAY)
    monkeypatch.setattr(retention, "time", clock)
    before = retention.check(site.request, site.data, row, [], rule)
    assert before["left"] == {"before_period": 1, "not_expired": 1}
    old.unlink()
    clock.time = lambda: START + 31 * DAY
    after = retention.check(site.request, site.data, row, [], rule)
    expect(current.exists() and after.get("question"), after)


def archive(path):
    data = random.Random(1).randbytes(65536)
    with tarfile.open(path, "w:gz") as tar:
        tar.addfile(tarfile.TarInfo("first"))
        item = tarfile.TarInfo("second")
        item.size = len(data)
        tar.addfile(item, io.BytesIO(data))


def damaged(path):
    size = path.stat().st_size
    # The first member still opens. A failed write lost the last block.
    with path.open("r+b") as stream:
        stream.seek(-4096, os.SEEK_END)
        stream.write(bytes(4096))
    assert size == path.stat().st_size
    with pytest.raises((EOFError, OSError, zlib.error)):
        gzip.decompress(path.read_bytes())


def test_scheduled_last_readable_archive(tmp_path):
    folder = tmp_path / "backups" / "scheduled"
    folder.mkdir(parents=True)
    old, new = [folder / f"2026120{i}T010000000000000Z.tar.gz" for i in (1, 2)]
    for path in old, new:
        archive(path)
    (folder / backup_rotation.ORDER).write_text(json.dumps([new.name, old.name]))
    (folder.parent / backup_rotation.BACKUP_STATUS).write_text(json.dumps(
        dict(archive=new.name, sizeBytes=new.stat().st_size, sha256=undo._digest(new))))
    damaged(new)
    assert gzip.decompress(old.read_bytes())
    removed = backup_rotation.rotate(tmp_path, 1, None)
    expect(old.exists(), removed)


def successful(paths):
    folder = paths[0].parent / "scheduled"
    (folder / backup_rotation.SUCCESSES).write_text(json.dumps({p.name: p.stat().st_size for p in paths}))


def test_upgrade_last_readable_archive(tmp_path):
    paths = upgrades(tmp_path)
    for path in paths:
        archive(path)
    successful(paths)
    for path in paths[1:]:
        damaged(path)
    assert gzip.decompress(paths[0].read_bytes())
    removed = backup_schedule.rotate(tmp_path, 1, None, now=NOW)
    expect(paths[0].exists(), removed)


def test_upgrade_with_three_opening_successes_really_protects_return(tmp_path):
    paths = upgrades(tmp_path)
    successful(paths)
    assert backup_schedule.upgrades_to_remove(tmp_path, now=NOW) == [paths[0].name]
    (tmp_path / undo.KEPT).mkdir()
    (tmp_path / undo.KEPT / undo.RECORD).write_text(json.dumps(dict(phase="returning", archive=str(paths[0]))))
    assert not backup_schedule.rotate(tmp_path, 1, None, now=NOW)
    assert all(path.is_file() for path in paths)


def test_full_disk_during_marker_creation(tmp_path, monkeypatch):
    undo._mark(tmp_path)
    marker = tmp_path / undo.MARKER_FILE
    before = marker.stat()
    real = os.open

    def full(path, flags, *args, **kwargs):
        if flags & os.O_CREAT and path.parent == tmp_path:
            raise OSError(errno.ENOSPC, "full")
        return real(path, flags, *args, **kwargs)

    with monkeypatch.context() as patch, pytest.raises(OSError) as error:
        patch.setattr(undo.os, "open", full)
        undo._mark(tmp_path)
    assert error.value.errno == errno.ENOSPC
    assert os.path.samestat(before, marker.stat()) and marker.read_bytes()


def test_old_pending_rejection_is_not_an_old_pass(tmp_path):
    projects(tmp_path)
    old = ledger(tmp_path / undo.KEPT / "data", live.REJECT)
    current = ledger(tmp_path, live.PASS)
    for path in (old, current):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("alter table copy_files add column run text default 'run'")
            db.execute("alter table copy_files add column pid integer default 1")
            db.execute("alter table copy_files add column snapshot text default ''")
            db.execute("create table live_copy_returns(run,pid,publication,state,target)")
            if path == old:
                # The person rejected it, but the output was offline when the old release stopped.
                db.execute("update copy_files set label=?", (live.PASS,))
                db.execute("insert into live_copy_returns values('run',1,'','failed',?)", (live.REJECT,))
            history = [dict(actor="reviewer", at="before", decision="NG")]
            if path == current:
                history.append(dict(actor="reviewer", at="after", decision="OK"))
            body = dict(decisionId="run-1", verdict=live.REJECT if path == old else live.PASS,
                        humanVerdict=history[-1]["decision"], overrideHistory=history)
            db.execute("update decisions set body=?", (json.dumps(body),))
    rows = undo.losses(tmp_path)
    assert any(row["kind"] == "decision" for row in rows)
    expect(any(row["kind"] == undo.COPY and NAME in row["id"] for row in rows), undo.loss_text(rows))


def test_move_refusals_are_for_the_expected_reasons(site):  # noqa: F811
    src = publish(site)
    dest = site.out / live.REJECT / NAME
    dest.parent.mkdir()
    dest.write_bytes(PERSONAL)
    assert move(site, live.REJECT) == (live.FAILED, live.TAKEN, live.REVIEW)
    dest.unlink()
    src.write_bytes(PERSONAL)
    assert move(site, live.PASS) == (live.FAILED, live.NO_PROOF, live.REVIEW)
    site.out.rename(site.out.with_name("offline"))
    src.parent.mkdir(parents=True)
    src.write_bytes(PERSONAL)
    assert move(site, live.PASS) == (live.FAILED, live.OTHER_FOLDER, live.REVIEW)


def test_answer_still_required_after_new_publication(site, monkeypatch):  # noqa: F811
    current = publish(site)
    rule = retention.Rule(30, START - DAY)
    row, = site.folders()
    clock = SimpleNamespace(time=lambda: START + DAY)
    monkeypatch.setattr(retention, "time", clock)

    def check():
        return retention.check(site.request, site.data, row, [], rule, survey_due=False)

    assert check()["left"] == {"not_expired": 1}
    clock.time = lambda: START + 31 * DAY
    assert check()["question"]["count"] == 1 and current.exists()
    fresh = publish(site, name="fresh.jpg")
    with copy_records.connection(site.data) as db, db:
        assert db.execute("update copies set written_at=? where path=?",
                          (clock.time(), f"{live.REVIEW}/{fresh.name}")).rowcount == 1
    clock.time = lambda: START + 31 * DAY + 3600
    report = check()
    assert fresh.is_file()
    expect(current.is_file() and report.get("question"), report)


def test_existing_watch_destination(floor, monkeypatch):  # noqa: F811
    # Another downstream process has stored its own inspection under the same name.
    made = []
    name_of = inspection.copy_photo_name

    def reserve(directory, prefix, name):
        name = name_of(directory, prefix, name)
        if not made:
            path = floor.out / live.REVIEW / name
            with path.open("xb") as stream:
                stream.write(PERSONAL)
            made.append(path)
        return name

    monkeypatch.setattr(inspection, "copy_photo_name", reserve)
    part = floor.copied("watch")
    settle(floor)
    path, = made
    assert floor.said(part) == live.REVIEW
    expect(path.is_file() and path.read_bytes() == PERSONAL, floor.files(part.run))


def test_fewer_than_twenty_ask_at_exactly_one_period(site, monkeypatch):  # noqa: F811
    path = publish(site)
    row, = site.folders()
    rule = retention.Rule(30, START - DAY)
    clock = SimpleNamespace(time=lambda: START + DAY)
    monkeypatch.setattr(retention, "time", clock)
    assert retention.check(site.request, site.data, row, [], rule)["question"] is None
    clock.time = lambda: START + 31 * DAY
    report = retention.check(site.request, site.data, row, [], rule)
    assert report["question"]["count"] == 1 and path.is_file() and report["removed"] == 0


def test_upgrade_comparison_skips_both_paths(site, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MODU_UPGRADE_COMPARISON", "1")

    def unexpected(*args):
        pytest.fail("comparison reached the mover")

    monkeypatch.setattr(store, "v2_dir", unexpected)
    assert live.settle(site.project, retry=True, start=True) == 0
    assert live.out_by_receipts(site.project) is None


def test_save_during_move_to_pass(site, monkeypatch):  # noqa: F811
    src = publish(site)
    real = inspection.child_directory
    saved = []

    def save_and_open(parent, name):
        if name == live.PASS and not saved:
            src.write_bytes(PERSONAL)
            saved.append(src)
        return real(parent, name)

    monkeypatch.setattr(inspection, "child_directory", save_and_open)
    result = move(site, live.PASS)
    assert saved
    expect(src.is_file() and src.read_bytes() == PERSONAL and not (site.out / live.PASS / NAME).exists(), result)


def test_resume_preserves_concurrent_publication(site, monkeypatch):  # noqa: F811
    src, aside = interrupted(site)
    real = live._rename
    local_os = SimpleNamespace(**vars(os))

    published = []

    def no_links(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "no links")

    def publish_before_return(*args, **kwargs):
        if not published:   # _rename calls itself by this name
            with src.open("xb") as stream:
                stream.write(PERSONAL)
            published.append(src)
        return real(*args, **kwargs)

    local_os.link = no_links
    monkeypatch.setattr(live, "_renameat2", None)
    monkeypatch.setattr(live, "os", local_os)
    monkeypatch.setattr(live, "_rename", publish_before_return)
    result = site.sweep(since=math.inf)
    if published:
        expect(src.is_file() and src.read_bytes() == PERSONAL, (result, aside.is_file()))
    else:
        assert src.is_file() or aside.is_file()
