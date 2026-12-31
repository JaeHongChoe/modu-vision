"""What the repairs after the second reading of folder intake hold to, beside the reader's own cases."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    at_rest, decision_records, image_cache, inspection, operations_status, photo_tiles, store, watch, watch_intake,
    watch_journal, watch_progress)
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import allow_exception, rows, terminal, upload
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_watchintake_second_2026_12_31 import (  # noqa: F401  (fixtures)
    camera, digest, picture, previous_release, refusal, site)
from backend.tests.test_watch_intake_2026_12_30 import idle, live, ready  # noqa: F401  (fixture)
from backend.tests.test_getitune_journey import daemon, trained, unlearned_is_kept  # noqa: F401  (fixtures)

OPENED = pytest.mark.usefixtures("line_passes", "opened_release")


# ------------------------------------------------------------------ A: only the judged bytes leave

def test_a_copy_names_the_photo_that_changed_and_copies_the_others(watching):  # noqa: F811
    api, base, project, *_, copies = watching
    run = upload(api, base, ["a.png", "b.png", "c.png"])
    terminal(api, run)
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    (root / "2").write_bytes((root / "2").read_bytes() + b"later")
    answer = api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status().json()
    assert [(row["id"], row["name"]) for row in answer["notCopied"]] == [(2, "b.png")]
    assert answer["notCopied"][0]["message"] == inspection.COPY_CHANGED and "바뀜 1장" in answer["snapshot"]
    assert sum(answer["copied"].values()) == 2
    assert sorted(path.name.split("-", 1)[1] for path in copies.folder.rglob("*.png")) == ["a.png", "c.png"]


@pytest.mark.parametrize("known", [True, False], ids=["this release", "an earlier release"])
def test_a_photo_without_a_digest_is_told_apart_by_the_mark_of_its_inspection(watching, known):  # noqa: F811
    """Earlier releases kept no digest of uploads and folders: their photos are shown and copied as before."""
    api, base, project, *_ = watching
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    with inspection.connection(root) as db:
        assert db.execute("select json_extract(result,'$.photoDigest') from photos").fetchone()[0] == digest(
            (root / "1").read_bytes())
        db.execute("update photos set result=json_remove(result,'$.photoDigest')")
        if not known:
            db.execute("update run set spec=json_remove(spec,'$.recordsPhotoDigests')")
        db.commit()
    assert api.get(run + "/photos/1/image").status_code == (409 if known else 200)
    assert api.post(run + "/copy", json={"folder": "sorted"}).status_code == (409 if known else 200)


def test_a_digest_is_read_again_after_every_write_into_the_file(camera):  # noqa: F811
    root, item = camera.root, dict(id=1, verdict="OK")
    (root / "1").write_bytes(picture(1))
    camera.db.execute("insert into photos values(1,'a.bmp','{}')")
    camera.db.execute("insert into snapshots(pid,digest) values(1,?)", (digest(picture(1)),))
    camera.db.commit()
    assert photo_tiles.recorded_digest(root, 1) == digest(picture(1))
    for number in range(2, 30):   # one after the other, within one step of the clock of the file system
        camera.db.execute("update snapshots set digest=?", (digest(picture(number)),))
        camera.db.commit()
        assert photo_tiles.recorded_digest(root, 1) == digest(picture(number))
    assert refusal(lambda: image_cache.judged(root, item, None)) == (409, "photo_changed")
    with pytest.raises(ApiV2Error):
        image_cache.judged_bytes(root, 1, camera.db)


# ------------------------------------------------------------------ B: no pass without a sign that the file is complete

@OPENED
@pytest.mark.parametrize("way", ["settled", "rename"])
def test_a_photo_taken_in_without_a_completion_signal_is_no_pass_when_the_release_opens(watching, way):  # noqa: F811
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start(publication=way)
    drop("a.png", 200)
    until(lambda: api.get(run).json()["processed"] == 1)
    if way == "rename":
        assert rows(api, run)["a.png"][0] == "OK"
        until(lambda: copies() == {"합격": ["a.png"]})
        return
    assert rows(api, run)["a.png"] == ("REVIEW", watch.NO_SIGNAL, None)
    until(lambda: copies() == {"재검": ["a.png"]})
    # A pass that an earlier version gave such a photo does not leave either.
    with pytest.MonkeyPatch.context() as earlier:
        earlier.setattr(watch, "without_signal", lambda recipe: False)
        drop("b.png", 210)
        until(lambda: api.get(run).json()["processed"] == 2)
        assert rows(api, run)["b.png"][0] == "OK"
    shown = next(item for item in api.get(run + "/photos").raise_for_status().json()["items"] if item["name"] == "b.png")
    assert (shown["verdict"], shown["reasonCode"]) == ("REVIEW", watch.NO_SIGNAL), shown


# ------------------------------------------------------------------ C: on record before it is read, and never the last copy

def seen(c):
    c.path.write_bytes(picture(1))
    c.scan()
    c.scan(6)
    assert c.take() == 1


def test_a_finished_file_that_only_changed_its_time_is_no_other_photo(camera):  # noqa: F811
    c = camera
    seen(c)
    os.chmod(c.path, 0o600)
    c.scan(1)
    assert c.j.execute("select returned from arrivals").fetchone()[0] is None
    c.path.unlink()
    c.scan(1)
    c.take()
    assert (c.progress()["seen"], c.progress()["lost"]) == (1, 0)


def test_a_failed_copy_leaves_no_piece_while_the_photo_is_in_the_folder(camera, monkeypatch):  # noqa: F811
    c = camera
    c.path.write_bytes(picture(2))
    c.scan()
    write = Path.write_bytes

    def full(path, data):
        write(path, data[:9])
        raise OSError("no space")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", full)
        with pytest.raises(OSError):
            c.scan(6)
    assert list((c.root / watch.SPOOL).iterdir()) == []
    c.scan(1)
    assert c.take() == 1 and c.progress()["keptCopies"] == 0


def test_a_whole_copy_is_used_when_the_error_came_after_its_last_byte(tmp_path, monkeypatch):
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "a.bmp").write_bytes(picture(3))
    write = Path.write_bytes

    def closing_error(path, data):
        write(path, data)
        (folder / "a.bmp").unlink()
        raise OSError("close")

    monkeypatch.setattr(Path, "write_bytes", closing_error)
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        sig = watch_intake.signature(os.stat("a.bmp", dir_fd=fd))
        kept, content, linked, cause = watch_intake.secure(tmp_path / "spool", fd, "a.bmp", sig, 10**6, link=False)
    finally:
        os.close(fd)
    assert (content, linked, cause) == (digest(picture(3)), 0, None)
    assert (tmp_path / "spool" / kept).read_bytes() == picture(3)


# ------------------------------------------------------------------ D: two files, every photo once

def older(c, change):
    """``run.sqlite`` as it was before ``change``."""
    with closing(sqlite3.connect(":memory:")) as backup:
        c.db.backup(backup)
        change()
        backup.backup(c.db)


def test_a_handed_over_photo_whose_name_was_used_again_is_told_as_lost(camera):  # noqa: F811
    c = camera

    def two():
        seen(c)
        c.path.write_bytes(picture(2, 9))
        c.scan(1)
        c.scan(6)
        assert c.take() == 1

    older(c, two)
    c.reopen()
    c.scan(1)
    c.take()
    told = c.progress()
    assert (told["seen"], told["lost"], told["unjudged"], told["unsecured"]) == (2, 1, 1, 0), told
    lost, = c.db.execute("select name,received from watch_replaced").fetchall()
    assert tuple(lost) == ("a.bmp", 10000.)
    assert [row[0] for row in c.db.execute("select digest from snapshots where digest is not null")] == [digest(picture(2, 9))]
    c.reopen()   # and once
    c.scan(1)
    c.take()
    assert (c.progress()["seen"], c.progress()["lost"]) == (2, 1)


def test_an_older_inspection_judges_what_is_still_in_the_folder(camera):  # noqa: F811
    c = camera
    older(c, lambda: seen(c))
    c.reopen()
    c.scan(1)
    c.scan(6)
    assert c.take() == 1
    assert (c.progress()["seen"], c.progress()["lost"], c.progress()["unjudged"]) == (1, 0, 1)


def test_the_backup_of_a_running_service_copies_the_intake_before_the_inspection(tmp_path):
    from backend.engine import project_archive
    run = tmp_path / "v2/inspections/run"
    run.mkdir(parents=True)
    for name in ("run.sqlite", "intake.sqlite", "1"):
        (run / name).touch()
    names = [path.name for path in project_archive._files(tmp_path)]
    assert names.index(watch_journal.FILE) < names.index("run.sqlite")


# ------------------------------------------------------------------ E: the wait belongs to the photo and to the record

def test_a_clock_put_back_between_two_looks_costs_no_waiting_time(monkeypatch):
    now, passed = [1000.], [50.]
    monkeypatch.setattr(watch, "time", SimpleNamespace(time=lambda: now[0]))
    monkeypatch.setattr(watch, "monotonic", lambda: passed[0])
    clock = watch._Clock()
    clock.now()
    now[0], passed[0] = 1010., 450.   # 400 s went by, and the clock was put back by 390 of them
    assert clock.ahead_of(now[0]) == 1400.
    clock.now()
    assert clock.owed == dict(intake=390., run=390.)
    now[0], passed[0] = 1011., 451.
    clock.now()
    assert clock.owed == dict(intake=390., run=390.) and clock.ahead_of(1011.) == 1011.
    before = clock.debt("run")
    with clock.paying("run") as amount:
        assert amount == 390. and clock.still("run", before) == 0 and clock.still("run", clock.debt("run")) == 0
    assert clock.still("run", before) == 0 and clock.debt("run") == (2, 0.)


def test_a_wait_that_ended_with_the_stop_is_told_once_and_on_no_page(camera, monkeypatch):  # noqa: F811
    c = camera
    c.db.execute("create table run(spec text)")
    c.db.execute("insert into run values(?)", (json.dumps(dict(watch=dict(folder="cam"), modelId="m")),))
    watch_progress.finished(c.db, c.now, c.now + 301)
    c.db.commit()
    monkeypatch.setattr(inspection, "registered_job", lambda *_: dict(state="aborted"))
    project = dict(id="p")

    def row():
        return operations_status._watch_source(project, c.root, "m", 3600, c.now + 304)

    ended = row()
    assert (ended["state"], ended["inputStopped"], ended["stopReason"], ended["copiesWaiting"]) == ("ended", False, None, None)
    assert not operations_status.stopped_inputs(dict(watches=[ended], lineKeys=[]))
    watch_progress.reported(c.db, c.root, ended["watchProgress"]["lateSeconds"] + 1)
    assert row() is None


# ------------------------------------------------------------------ F

def test_the_kept_count_stays_while_the_inspection_cannot_be_seen(camera):  # noqa: F811
    c = camera
    (c.root / watch.SPOOL).mkdir()
    (c.root / watch.SPOOL / "unclaimed").write_bytes(b"x")
    c.reopen()
    away = c.root.with_name("away")
    c.root.rename(away)
    watch.clean_spool(c.root, c.db, c.j)
    away.rename(c.root)
    assert c.j.execute("select count(*) from watch_kept").fetchone()[0] == 1


# ------------------------------------------------------------------ the first sight of a file that is still being written

def first_sight(c):
    row = c.j.execute("select seen,unknown from arrivals where done!=1").fetchone()
    return row["seen"], c.progress()["lost"], c.progress()["seen"]


@pytest.mark.parametrize("left", [0, 40], ids=["emptied", "a part written again"])
def test_a_look_that_meets_a_growing_file_while_it_is_written_again_keeps_its_first_time(camera, left):  # noqa: F811
    """A sender that writes the file from the start each time empties it first."""
    c, data = camera, picture(3)
    c.path.write_bytes(data[:60])
    c.scan()
    began = c.now
    c.path.write_bytes(data[:left])
    c.scan(1)
    assert first_sight(c) == (began, 0, 1)
    c.path.write_bytes(data)
    c.scan(1)
    assert first_sight(c) == (began, 0, 1)
    assert c.progress()["lostUnknown"] == 1   # nobody can tell whether the first part was another photo
    c.scan(6)
    assert c.take() == 1 and c.db.execute("select receivedAt,digest from snapshots").fetchone()[:] == (began, digest(data))


@pytest.mark.parametrize("what", ["grows", "is written over"])
def test_a_file_that_changes_between_its_listing_and_its_reading(camera, monkeypatch, what):  # noqa: F811
    """One that only got more bytes in that moment is no unknown photo at the next look."""
    c, data, read = camera, picture(3), watch.whole_digest

    def meanwhile(*args):
        c.path.write_bytes(data[:70] if what == "grows" else bytes(50))
        return read(*args)
    c.path.write_bytes(data[:60])
    with monkeypatch.context() as patch:
        patch.setattr(watch, "whole_digest", meanwhile)
        c.scan()
    began = c.now
    c.path.write_bytes(data)
    c.scan(1)
    c.scan(6)
    assert c.take() == 1 and c.progress()["lostUnknown"] == (0 if what == "grows" else 1)
    assert first_received(c) == began and c.progress()["lost"] == 0


def first_received(c):
    return c.db.execute("select receivedAt from snapshots").fetchone()[0]


def test_a_whole_photo_that_is_emptied_is_lost_as_before(camera):  # noqa: F811
    c = camera
    c.path.write_bytes(picture(3))
    c.scan()
    c.path.write_bytes(b"")
    c.scan(1)
    assert first_sight(c) == (c.now, 1, 2)


@pytest.mark.parametrize("grows", [True, False])
def test_looks_further_apart_than_the_quiet_time_make_no_other_photo_of_a_file_that_grew(camera, grows):  # noqa: F811
    c, data = camera, picture(3)
    c.path.write_bytes(data[:60])
    c.scan()
    began, info = c.now, c.path.stat()
    c.path.write_bytes(data[:70] if grows else picture(9)[:20] + bytes(50))
    os.utime(c.path, ns=(info.st_atime_ns, info.st_mtime_ns + 6 * 10**9))
    c.scan(6)
    # A file that no look found whole is one waiting photo from its first sight on (Z58). That it may have been another one is told.
    assert first_sight(c) == (began, 0, 1)
    assert c.progress()["lostUnknown"] == (0 if grows else 1)


def test_a_photo_whose_marker_was_away_keeps_its_first_sight_until_nobody_can_say_that_it_is_the_same(camera, monkeypatch):  # noqa: F811
    c, marker = camera, camera.path.with_name("a.bmp.ready")
    c.mode = "marker"
    monkeypatch.setattr(watch, "secure", lambda *args, **options: (None, None, None, "read_failed"))
    c.path.write_bytes(picture(1))
    c.scan()
    assert not c.j.execute("select 1 from arrivals").fetchone()   # before its marker a file has no time at all
    marker.touch()
    c.scan(1)
    began = c.now
    marker.unlink()
    c.scan(1)
    assert first_sight(c) == (began, 0, 1)
    marker.touch()   # without a copy nothing says which photo it completes: the first is lost with its own time
    c.scan(1)
    assert first_sight(c) == (c.now, 1, 2)
    assert c.j.execute("select seen from watch_superseded").fetchone()[0] == began


# ------------------------------------------------------------------ the loops rest on the files of the project

def quiet_files(live):  # noqa: F811
    """Waits until nothing was written in the project for a while, and says how its files look then."""
    directory = store.v2_dir(live.project)

    def marks():
        return at_rest.records(directory), at_rest.inspections(directory)
    end = time.monotonic() + 30
    while True:
        before = marks()
        time.sleep(1.2)
        if marks() == before:
            return before
        assert time.monotonic() < end


@pytest.mark.parametrize("way", ["settled", "marker"])
def test_a_photo_is_noticed_and_its_quiet_time_ends_while_nothing_is_written_in_the_project(live, monkeypatch, way):  # noqa: F811
    """The folder of a watch lies outside its project: no file of the project says that a photo came."""
    monkeypatch.setattr(at_rest, "SETTLED", 0)
    live.start(publication=way, quietSeconds=4)
    ready(live)
    quiet_files(live)
    began = time.monotonic()
    (live.folder / "a.bmp").write_bytes(picture(1))
    if way == "marker":
        until(lambda: live.shown()[0]["waitingForMarker"] == 1, 5)
        quiet_files(live)
        began = time.monotonic()
        (live.folder / "a.bmp.ready").touch()
    until(lambda: live.shown()[1]["seen"] == 1, 5)
    quiet_files(live)   # its quiet time goes on, and nobody writes
    assert not live.judged and time.monotonic() - began < 4
    until(lambda: live.judged, 10)
    assert live.judged == [digest(picture(1))]


def test_a_marker_taken_back_is_noticed_while_nothing_is_written_in_the_project(live, monkeypatch):  # noqa: F811
    monkeypatch.setattr(at_rest, "SETTLED", 0)
    monkeypatch.setattr(watch, "secure", lambda *args, **options: (None, None, None, "read_failed"))   # else its copy is judged
    live.start(publication="marker", quietSeconds=60)
    ready(live)
    (live.folder / "a.bmp").write_bytes(picture(1))
    (live.folder / "a.bmp.ready").touch()
    until(lambda: live.shown()[1]["unsecured"] == 1)
    quiet_files(live)
    (live.folder / "a.bmp.ready").unlink()
    until(lambda: live.shown()[0]["waitingForMarker"] == 1, 5)


def test_a_first_sight_that_grows_old_is_told_while_nothing_is_written_in_the_project(live, monkeypatch):  # noqa: F811
    """By the loop of the service itself, which leaves a project alone in which nothing was written: not one with a watch."""
    monkeypatch.setattr(at_rest, "SETTLED", 0)
    monkeypatch.setattr(watch_progress, "limit", lambda state: 12)
    directory = store.v2_dir(live.project)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'unused','test')")
    live.start()
    ready(live)
    live.go.clear()   # the model answers nothing
    live.publish("a.bmp", 1)
    until(lambda: live.shown()[1]["unjudged"] == 1)

    def told():
        with decision_records.connection(directory) as db:
            return [body for raw, in db.execute("select body from mes.outbox")
                    if (body := json.loads(raw)).get("type") == "watch_behind"]
    before = quiet_files(live)
    assert not told()

    def noticed():
        files = at_rest.inspections(directory)
        found = told()
        assert found or files == before[1], "something was written in the inspection"
        return found
    until(noticed)
    assert operations_status.queue_alerts(live.project) is True   # it goes on being asked
    live.go.set()
    until(lambda: live.judged)
    idle(live)
    live.api.post(live.run + "/cancel").raise_for_status()
    until(lambda: not inspection._workers)
    until(lambda: operations_status.queue_alerts(live.project) is False)   # ended, and its wait was told: the project rests
    assert len(told()) == 1
