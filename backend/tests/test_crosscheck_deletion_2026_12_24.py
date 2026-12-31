"""Synthetic filesystem and SQLite checks for copy moves, retention and returns."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import errno
import json
import math
import os
import sqlite3
import sys
import tarfile
from threading import Event
from types import SimpleNamespace

import pytest

from backend import backup_rotation, backup_schedule, return_from_backup, upgrade_changes, upgrade_return as undo
from backend.api.v2 import copy_records, inspection, inspection_retention as retention, live_copies as live
from backend.tests.test_copy_retention_2026_12_22 import Installation, opened

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux installation")
NAME = "a" * 32 + "-1-image.jpg"
DAY = 86400
START = 1_800_000_000


class Gap(AssertionError):
    """Only the promised outcome, never a fixture or I/O error, may xfail."""


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Gap, reason=reason)


def expect(ok, observed):
    if not ok:
        raise Gap(observed)


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    out = tmp_path / "output"
    out.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(out))
    project = tmp_path / "data" / "projects" / "sample"
    project.mkdir(parents=True)
    server = Installation(project.parent)
    server.register("보관함", output=out)
    server.out = out
    server.project = dict(project_dir=str(project))
    with ThreadPoolExecutor(1) as recorder:
        monkeypatch.setattr(live, "_recorder", recorder)
        yield server


def publish(site, folder=live.REVIEW, name=NAME):
    category = site.out / folder
    category.mkdir(exist_ok=True)
    source = site.data / "source"
    source.write_bytes(b"original")
    with opened(site.out) as root, opened(category) as dest:
        item = inspection.copy_file(source, dest, name)
        assert item is not None
        site.records("보관함", root).wrote([(f"{folder}/{name}", item)])
    with copy_records.connection(site.data) as db, db:
        assert db.execute("update copies set written_at=? where path=?", (START, f"{folder}/{name}")).rowcount == 1
    return category / name


def move(site, target):
    row = dict(folder="보관함", name=NAME, exact=True, target=target)
    result = live._move(site.project, row, False)
    assert result[0] in (live.MOVED, live.FAILED), result
    if result[0] == live.FAILED:
        assert result[1] not in ("folder_missing", "folder_outside_roots", "allowed_folder_protected"), result
    return result


def drain():
    live._recorder.submit(lambda: None).result(timeout=10)


def test_destination_already_occupied(site):
    src = publish(site)
    dest = site.out / live.REJECT / NAME
    dest.parent.mkdir()
    dest.write_bytes(b"annotated")
    result = move(site, live.REJECT)
    expect(dest.exists() and dest.read_bytes() == b"annotated", (result, src.exists()))


def test_edited_source_is_not_a_pass(site):
    src = publish(site)
    src.write_bytes(b"annotated")
    result = move(site, live.PASS)
    expect(src.exists() and not (site.out / live.PASS / NAME).exists(), result)


def test_replaced_output_does_not_inherit_move(site):
    src = publish(site)
    earlier = site.out.with_name("offline")
    site.out.rename(earlier)
    src.parent.mkdir(parents=True)
    src.write_bytes(b"separate inspection")
    assert earlier.stat().st_ino != site.out.stat().st_ino
    result = move(site, live.PASS)
    expect(src.is_file(), result)


def ledger(root, label):
    folder = root / "projects" / "sample"
    (folder / "v2").mkdir(parents=True, exist_ok=True)
    (folder / "project.json").write_text('{"name":"sample"}')
    path = folder / "v2" / "line-decisions.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("create table copy_files(name text, label text, folder text, published integer)")
        db.execute("insert into copy_files values(?,?,?,1)", (NAME, label, "보관함"))
        decision = dict(decisionId="run-1", name="image.jpg", verdict="NG" if label == live.REJECT else "OK")
        if label == live.PASS:
            decision["overrideHistory"] = [dict(actor="reviewer", at="today", act=dict(kind="decision"))]
        db.execute("insert into decisions values(?,?,?)", ("run-1", "today", json.dumps(decision)))
    return path


def prepare(site, monkeypatch):
    checkout = site.data.parent / "installation"
    (checkout / undo.RUNTIMES).mkdir(parents=True)
    (checkout / undo.RUNTIMES / undo.LINKS).touch()
    kept = site.data / undo.KEPT
    (kept / "data").mkdir(parents=True)
    (kept / undo.LINKS).touch()
    ledger(kept / "data", live.REJECT)
    ledger(site.data, live.PASS)
    facts = dict(phase="opened", checkout=str(checkout), previous="a" * 40, branch=None,
                 entries=["projects"], decisions={"sample": 1}, runtimes=[], web=False)
    undo.write_record(site.data, checkout, facts, links=undo._digest(kept / undo.LINKS), tools={})
    # Keep real data operations. No checkout or machine-wide sync in a unit test.
    monkeypatch.setattr(undo, "subprocess", SimpleNamespace(run=lambda *a, **kw: SimpleNamespace(stderr="")))
    monkeypatch.setattr(undo, "_git", lambda _, verb, *args: facts["previous"] if verb == "rev-parse" else "")
    monkeypatch.setattr(undo.os, "sync", lambda: None)
    return checkout


def test_return_identifies_stranded_pass(site, monkeypatch):
    publish(site, live.REJECT)
    assert move(site, live.PASS)[0] == live.MOVED
    drain()
    checkout = prepare(site, monkeypatch)
    rows = undo.losses(site.data)
    assert any(row["kind"] == "decision" for row in rows)
    _, notes = undo.put_back(site.data, checkout, undo.loss_digest(rows))
    with closing(sqlite3.connect(undo.ledgers(site.data)["sample"])) as db:
        assert json.loads(db.execute("select body from decisions").fetchone()[0])["verdict"] == "NG"
    shown = "\n".join(undo.loss_text(rows) + notes + [p.read_text() for p in (checkout / undo.NOTES).glob("*.txt")])
    expect(not (site.out / live.PASS / NAME).exists() or NAME in shown, shown)


def interrupted(site):
    """Stop after moving to the committed temporary name, before comparing bytes."""
    src = publish(site)
    aside = site.out / (retention.ASIDE + "b" * 32)
    with copy_records.connection(site.data) as db, db:
        assert db.execute("update copies set aside=?", (aside.name,)).rowcount == 1
    src.rename(aside)
    return src, aside


def test_clock_corrected_before_retry(site):
    src, aside = interrupted(site)
    result = site.sweep(cutoff=START - DAY)
    expect(src.exists() and not result.removed, (result, aside.exists()))


def test_forward_jump_has_a_waiting_stage(site, monkeypatch):
    copies = [publish(site, name=f"{i}.jpg") for i in range(3)]
    row, = site.folders()
    rule = retention.Rule(30, START - DAY)
    monkeypatch.setattr(retention, "time", SimpleNamespace(time=lambda: START + DAY))
    assert retention.check(site.request, site.data, row, [], rule, survey_due=False)["left"] == {"not_expired": 3}
    monkeypatch.setattr(retention.time, "time", lambda: START + 366 * DAY)
    report = retention.check(site.request, site.data, row, [], rule, survey_due=False)
    expect(all(path.exists() for path in copies), report)


def test_scheduled_rotation_after_damage(tmp_path):
    folder = tmp_path / "backups" / "scheduled"
    folder.mkdir(parents=True)
    old, new = [folder / f"2026120{i}T010000000000000Z.tar.gz" for i in (1, 2)]
    for archive in old, new:
        with tarfile.open(archive, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("snapshot"))
    (folder / backup_rotation.ORDER).write_text(json.dumps([new.name, old.name]))
    (folder.parent / backup_rotation.BACKUP_STATUS).write_text(
        json.dumps(dict(archive=new.name, sha256=undo._digest(new))))
    new.write_bytes(b"")
    assert tarfile.is_tarfile(old) and not tarfile.is_tarfile(new)
    removed = backup_rotation.rotate(tmp_path, 1, None)
    expect(old.exists(), removed)


def upgrades(tmp_path):
    folder = tmp_path / "backups"
    (folder / "scheduled").mkdir(parents=True)
    paths = [folder / f"2026120{i}T010000Z-aaaaaaaaaaaa-copy.tar.gz" for i in range(1, 5)]
    for path in paths:
        with tarfile.open(path, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("snapshot"))
    return paths


NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def test_upgrade_rotation_before_success(tmp_path):
    old, *rest = upgrades(tmp_path)
    for path in rest:
        path.write_bytes(b"")
    removed = backup_schedule.rotate(tmp_path, 1, None, now=NOW)
    expect(old.exists(), removed)


def test_pending_return_protects_archive(tmp_path):
    oldest, *rest = upgrades(tmp_path)
    # On record as successes: without the return the oldest one would go.
    (tmp_path / "backups" / "scheduled" / backup_rotation.SUCCESSES).write_text(
        json.dumps({path.name: path.stat().st_size for path in (oldest, *rest)}))
    assert backup_schedule.upgrades_to_remove(tmp_path, now=NOW) == [oldest.name]
    (tmp_path / undo.KEPT).mkdir()
    (tmp_path / undo.KEPT / undo.RECORD).write_text(json.dumps(dict(phase="returning", archive=str(oldest))))
    assert not backup_schedule.rotate(tmp_path, 1, None, now=NOW)
    assert all(path.exists() for path in (oldest, *rest))


def test_absent_before_first_exchange(site, monkeypatch):
    checkout = prepare(site, monkeypatch)
    before = site.data / undo.KEPT / "data" / "projects"
    before.rename(before.with_name("unavailable"))
    # The live version has exactly as many decisions as the old version.
    rows = undo.losses(site.data)
    try:
        _, notes = undo.put_back(site.data, checkout, undo.loss_digest(rows))
    except undo.Refused:
        return
    with closing(sqlite3.connect(undo.ledgers(site.data)["sample"])) as db:
        body = json.loads(db.execute("select body from decisions").fetchone()[0])
    expect(body["verdict"] == "NG", (body, notes))


def test_aside_names_survive_repeated_time(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(undo, "datetime", SimpleNamespace(now=lambda zone: NOW))
    previous = undo._new_aside(data)
    previous.mkdir()
    saved = previous / "notes"
    saved.write_bytes(b"previous return")
    (data / "notes").write_bytes(b"current return")
    try:
        next_folder = undo._new_aside(data)
        undo._exchange(tmp_path / "kept", data, next_folder, [], ["notes"])
    except (FileExistsError, undo.Refused):
        return
    expect(saved.read_bytes() == b"previous return", saved.read_bytes())


def test_marker_survives_failed_retry(tmp_path, monkeypatch):
    undo._mark(tmp_path)
    marker = tmp_path / undo.MARKER_FILE
    assert marker.is_file()
    real = os.open

    def full(path, flags, *args, **kwargs):
        # Whatever name it is written under first: no new file fits.
        if os.path.dirname(path) == str(tmp_path) and flags & os.O_CREAT:
            raise OSError(errno.ENOSPC, "full")
        return real(path, flags, *args, **kwargs)

    with monkeypatch.context() as patch, pytest.raises(OSError) as error:
        patch.setattr(os, "open", full)
        undo._mark(tmp_path)
    assert error.value.errno == errno.ENOSPC
    expect(marker.exists(), list(tmp_path.iterdir()))


def projects(tmp_path):
    kept = tmp_path / undo.KEPT
    paths = []
    for root in (kept / "data", tmp_path):
        folder = root / "projects" / "sample"
        (folder / "v2").mkdir(parents=True)
        (folder / "project.json").write_text('{"name":"sample"}')
        paths.append(folder)
    (kept / undo.RECORD).write_text('{"phase":"opened"}')
    return paths


def test_changed_job_is_a_loss(tmp_path):
    for project, state in zip(projects(tmp_path), ("running", "completed")):
        with closing(sqlite3.connect(project / "v2" / "catalog.sqlite")) as db, db:
            db.execute("create table jobs(id text primary key, active integer, pending integer, body text)")
            db.execute("insert into jobs values(?,?,0,?)", ("job1", int(state == "running"), json.dumps(dict(state=state))))
    rows = undo.losses(tmp_path)
    expect(any(r.get("id") == "job1" for r in rows), undo.loss_text(rows))


def test_one_unreadable_verdict(tmp_path):
    projects(tmp_path)
    path = ledger(tmp_path, live.REJECT)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("insert into decisions values(?,?,?)", ("bad-id", "earlier", "{"))
    rows = undo.losses(tmp_path)
    assert any(r["kind"] == upgrade_changes.UNREAD for r in rows)
    expect("bad-id" in json.dumps(rows) and any(r.get("id") == "run-1" for r in rows), rows)


def test_project_without_description(tmp_path):
    _, current = projects(tmp_path)
    ledger(tmp_path, live.REJECT)
    (current / "project.json").unlink()
    rows = undo.losses(tmp_path)
    expect(any(r.get("id") == "run-1" or r["kind"] == upgrade_changes.UNREAD for r in rows), rows)


def test_retry_partly_restored_copy(site):
    src, aside = interrupted(site)
    os.link(aside, src)
    site.sweep(since=math.inf)
    files = list(src.parent.iterdir())
    expect(files == [src] and not aside.exists(), files)


def test_stopped_after_unlink(site):
    src, aside = interrupted(site)
    aside.unlink()
    result = site.sweep(since=math.inf)
    assert not src.exists() and not aside.exists()
    expect(not sum(result.left.values()), result)


def test_forget_while_recorder_is_busy(site):
    publish(site)
    release = Event()
    busy = live._recorder.submit(release.wait, 15)
    try:
        assert move(site, live.REJECT)[0] == live.MOVED
        with opened(site.out) as fd, copy_records.connection(site.data) as db:
            retention.forget_missing(db, "id-보관함", site.out, fd, START + DAY)
        assert not busy.done()
    finally:
        release.set()
        drain()
    assert (site.out / live.REJECT / NAME).exists()
    expect(site.recorded() == [f"{live.REJECT}/{NAME}"], site.recorded())


def test_delayed_record_preserves_different_bytes(site):
    publish(site)
    release = Event()
    busy = live._recorder.submit(release.wait, 15)
    try:
        assert move(site, live.REJECT)[0] == live.MOVED
        assert move(site, live.PASS)[0] == live.MOVED
        dest = site.out / live.PASS / NAME
        dest.rename(site.out / "taken")
        dest.write_bytes(b"other")
        assert not busy.done()
    finally:
        release.set()
        drain()
    result = site.sweep()
    assert result.removed == 0 and dest.read_bytes() == b"other"


def test_folder_receipt_cannot_remove_nonempty_folder_or_root(site):
    folder = site.out / "batch"
    folder.mkdir()
    with opened(site.out) as fd:
        site.records("보관함", fd).wrote([], [("batch", folder.stat().st_ino)])
    note = folder / "note"
    note.write_bytes(b"keep")
    site.sweep()
    assert note.read_bytes() == b"keep"
    note.unlink()
    site.sweep()
    assert not folder.exists() and site.out.is_dir()


def test_between_renames_resume(tmp_path):
    kept, current, aside = (tmp_path / part for part in ("kept", "live", "aside"))
    for folder in (kept, current, aside):
        folder.mkdir()
    (kept / "file").write_bytes(b"old")
    (current / "file").write_bytes(b"new")
    (current / "file").rename(aside / "file")
    for _ in range(2):
        undo._exchange(kept, current, aside, ["file"], undo.entries(current))
    assert (current / "file").read_bytes() == b"old"
    assert (aside / "file").read_bytes() == b"new"


def test_another_writer_creates_folder(site, monkeypatch):
    batch = site.out / "batch"
    batch.mkdir()
    original = publish(site, "batch/" + live.REVIEW)
    with opened(site.out) as fd:
        site.records("보관함", fd).wrote([], [("batch", batch.stat().st_ino)])
    target = batch / live.REJECT
    real = inspection.child_directory

    def another_writer(parent, name):
        target.mkdir()
        return real(parent, name)

    with monkeypatch.context() as patch:
        patch.setattr(inspection, "child_directory", another_writer)
        row = dict(folder="보관함", snapshot="batch", name=NAME, exact=True, target=live.REJECT)
        assert live._move(site.project, row, False)[0] == live.MOVED
        drain()
    assert not original.exists() and (target / NAME).is_file()
    assert site.sweep().removed == 1
    expect(target.is_dir(), list(batch.iterdir()))


def test_interrupted_batch_keeps_unlisted_file(site):
    stage = site.out / ("." + "d" * 32)
    stage.mkdir()
    note = stage / "note"
    note.write_bytes(b"not part of the batch")
    with opened(site.out) as fd:
        result = live._clear_stage(fd, stage.name, [])
    assert not result
    expect(note.exists() and note.read_bytes() == b"not part of the batch", result)


def test_shorter_period_only_includes_earlier_copies_when_selected(site):
    src = publish(site)
    excluded = site.sweep(cutoff=START + DAY, since=START + 1)
    assert src.exists() and excluded.left["before_period"] == 1
    included = site.sweep(cutoff=START + DAY, since=-math.inf)
    assert not src.exists() and included.removed == 1


def test_move_log_failure_preserves_copy(site, monkeypatch, caplog):
    publish(site)

    def full(*args):
        raise sqlite3.OperationalError("full")

    with monkeypatch.context() as patch:
        patch.setattr(copy_records, "connection", full)
        assert move(site, live.REJECT)[0] == live.MOVED
        drain()
    assert "옮긴 검사 사본을 기록하지 못했습니다" in caplog.text
    assert site.sweep().removed == 0
    assert (site.out / live.REJECT / NAME).read_bytes() == b"original"


def test_fill_failure_is_confined_to_unpublished_copy(tmp_path, monkeypatch):
    data = tmp_path / "data"
    target = data / undo.KEPT / "data"
    target.mkdir(parents=True)
    source = data / "note"
    source.write_bytes(b"current")
    (target / "note").write_bytes(b"archived")

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "full")

    def restore(copy, archive, *, for_return):
        assert copy == target and archive == data / "archive" and for_return is True

    monkeypatch.setattr(return_from_backup.team_restore, "restore", restore)
    monkeypatch.setattr(return_from_backup.shutil, "copy2", full)
    with pytest.raises(OSError) as error:
        return_from_backup._fill(data, target, data / "archive", None, ["note"], [])
    assert error.value.errno == errno.ENOSPC
    assert source.read_bytes() == b"current" and undo.record(data) is None
