"""Kept line photos: the answer never waits for the storage, and nothing is deleted without proof from the ledger
(answer to docs/rebuild/crosscheck-lineorig-2026-12-22.md)."""
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import statistics
import threading
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from backend import kept_line_photos, team_restore
from backend.api.v2 import (decision_records, lifecycle, line_inference, line_originals as photos, model_binding, pass_stops,
                            store)
from backend.tests.line_photos import damage, lose
from backend.tests.test_api_v2 import png
from backend.tests.test_line_originals import DAY, GIB, Line, fresh, line, outcome, sha  # noqa: F401
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_lineorig_2026_12_22 import candidate, freeze, ledger, member_of
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_one_project_stops_no_start_2026_12_23 import settings_are
from backend.tests.test_team_server import team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def ledger_path(line):
    return store.v2_dir(line.project) / decision_records.FILE


def rewrite(line, item, **fields):
    with sqlite3.connect(ledger_path(line)) as db:
        body = json.loads(db.execute("select body from decisions where id=?", (item["decisionId"],)).fetchone()[0])
        db.execute("update decisions set body=? where id=?", (json.dumps(dict(body, **fields)), item["decisionId"]))


# ------------------------------------------------------------------ the answer to the line

def test_a_storage_that_stands_still_does_not_change_the_answer_time(line, monkeypatch):
    """Every way this module reaches the disk stops, in turn, while the line goes on."""
    def times(first):
        found = []
        for number in range(first, first + 12):
            data = png(number)
            began = time.monotonic()
            assert line.send(data)["verdict"] == "재검"
            found.append(time.monotonic() - began)
        return found

    line.send(png(100))
    usual = times(101)
    assert photos.drain()
    measured = {}
    for start, name in ((120, "_write"), (140, "_index"), (160, "_store")):
        release, entered, real = threading.Event(), threading.Event(), getattr(photos, name)

        def stands_still(*args, _real=real, **kwargs):
            if threading.current_thread() is photos._writer.thread:
                entered.set()
                assert release.wait(60)
            return _real(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(photos, name, stands_still)
            try:
                measured[name] = times(start)
                assert entered.wait(5)
            finally:
                release.set()
            assert photos.drain(30)
    print("answer time in ms, median and maximum:", {name: (round(1000 * statistics.median(found)), round(1000 * max(found)))
                                                      for name, found in dict(usual=usual, **measured).items()})
    for found in measured.values():
        assert max(found) < max(usual) + 1  # each stop lasted as long as all twelve requests together


def test_the_line_answers_while_the_cleanup_deletes_a_file(line, monkeypatch):
    old = line.confirmed(png(1))
    assert photos.drain()
    unlink, entered, release = Path.unlink, threading.Event(), threading.Event()

    def slow(path, *args, **kwargs):
        if sha(png(1)) in path.name:
            entered.set()
            assert release.wait(30)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", slow)
    cleanup = threading.Thread(target=photos.sweep, args=(line.project, time.time() + 31 * DAY))
    cleanup.start()
    try:
        assert entered.wait(10)
        began = time.monotonic()
        assert line.send(png(2))["verdict"] == "재검"
        # The photo has left its place: nobody can decide on it any more, although its bytes are still there.
        assert line.photo(old).status_code == 404
        assert line.decide(old, None, 1).status_code == 200
        assert time.monotonic() - began < 5
    finally:
        release.set()
        cleanup.join(30)
    assert line.original(old)["reason"] == "expired"


def test_refused_photos_are_bounded_in_memory_and_told_afterwards(line, monkeypatch):
    release, real = threading.Event(), photos._store
    monkeypatch.setattr(photos, "_store", lambda *args: (release.wait(30), real(*args)))
    monkeypatch.setattr(photos, "PENDING_BYTES", 2 * photos.JOB_BYTES)
    monkeypatch.setattr(photos, "REFUSALS", 5)
    try:
        items = [line.send(png(number)) for number in range(10, 23)]
        with photos._writer.changed:
            assert len(photos._writer.jobs) <= 2 and len(photos._writer.failures) == 5
        assert line_status(line)["recentWanted"] >= 10
    finally:
        release.set()
    assert photos.drain()
    assert not photos._writer.failures  # written to the index as soon as it answered
    status = line.status()
    refused, = status["recentNotKept"]
    assert refused["reason"] == "writer_busy" and refused["count"] == 10 and status["recentWanted"] == 13
    assert line.original(items[-1])["reason"] == "writer_busy"


def line_status(line):
    return line.api.get(line.base + "/line-originals").json()


def test_refusals_beyond_the_kept_rows_are_still_counted(line, monkeypatch):
    monkeypatch.setattr(photos, "REFUSED_ROWS", 4)
    monkeypatch.setattr(photos, "limit_bytes", lambda *_, **__: 1)
    for number in range(30, 40):
        line.send(png(number))
    status = line.status()
    assert status["recentNotKept"][0]["count"] == status["recentWanted"] == 10
    with photos._index(store.v2_dir(line.project)) as db:
        assert db.execute("select count(*) from uses").fetchone()[0] == 4


# ------------------------------------------------------------------ proof before a deletion

def test_an_undo_after_the_first_look_at_the_ledger_keeps_the_photo(line, monkeypatch):
    item = line.confirmed(png(40))
    assert photos.drain()
    records, undone = photos._records, []

    def then_undo(directory, db, digests, ledger=None):
        found = records(directory, db, digests, ledger)
        if ledger is not None and not undone:  # the read before the file is renamed
            undone.append(line.decide(item, None, 1).json()["verdict"])
        return found

    monkeypatch.setattr(photos, "_records", then_undo)
    assert photos.sweep(line.project, time.time() + 31 * DAY) == 0
    assert undone == ["재검"] and line.photo(item).status_code == 200


@pytest.mark.parametrize("second_check", [False, True])
def test_the_ledger_is_asked_again_after_the_file_has_left_its_place(line, monkeypatch, second_check):
    """The latest moment in which a person can still need the photo: it is renamed and not yet deleted."""
    item = line.confirmed(png(40))
    assert photos.drain()
    if second_check:
        with store.transaction(line.project) as state:
            state.update(secondCheckPercent=100, secondCheckBlind=True)
    set_aside, seen = photos._set_aside, []

    def then_undo(directory, digest):
        files = set_aside(directory, digest)
        assert files and not (line.folder / digest).exists() and line.photo(item).status_code == 404
        seen.append(line.decide(item, None, 1).json()["verdict"])
        if second_check:  # without the photo, on the part itself
            assert line.decide(item, "OK", 2, partChecked=True, note="부품을 직접 확인했습니다.").status_code == 200
            seen.append(ledger(line, item)["lineSecondCheck"]["state"])
        return files

    with monkeypatch.context() as patch:
        patch.setattr(photos, "_set_aside", then_undo)
        assert photos.sweep(line.project, time.time() + 31 * DAY) == 0
    assert seen == ["재검", "pending"][:1 + second_check]
    assert line.photo(item).status_code == 200 and line.original(item)["state"] == "kept"
    assert line.status()["photos"] == 1 and not list(line.folder.glob("*" + photos.ASIDE))


def test_a_cleanup_that_was_stopped_after_the_rename_loses_nothing(line):
    waiting, item = line.send(png(140)), line.confirmed(png(141))
    assert photos.drain()
    for data in (png(140), png(141)):
        path = line.folder / sha(data)
        path.rename(path.with_name(f".{path.name}{photos.ASIDE}"))
    assert photos.sweep(line.project) == 0
    assert line.photo(waiting).status_code == line.photo(item).status_code == 200
    path = line.folder / sha(png(140))
    path.with_name(f".{path.name}{photos.ASIDE}").write_bytes(b"something else")
    photos.sweep(line.project)
    assert path.read_bytes() == png(140) and not list(line.folder.glob("*" + photos.ASIDE))


def test_a_file_that_cannot_be_renamed_stays_and_stays_readable(line, monkeypatch):
    item = line.confirmed(png(142))
    assert photos.drain()
    replace = Path.replace

    def refused(path, target):
        if path.name == sha(png(142)):
            raise PermissionError
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", refused)
    assert photos.sweep(line.project, time.time() + 31 * DAY) == 0
    assert line.photo(item).status_code == 200 and line.original(item)["state"] == "kept"


def test_a_line_that_never_stops_writing_does_not_hold_up_the_deletion(line, monkeypatch):
    line.confirmed(png(41))
    assert photos.drain()
    records = photos._records

    def then_write(directory, db, digests, ledger=None):
        found = records(directory, db, digests, ledger)
        with sqlite3.connect(ledger_path(line)) as other:
            other.execute("create table if not exists elsewhere(n)")
            other.execute("insert into elsewhere values(1)")
        return found

    monkeypatch.setattr(photos, "_records", then_write)
    assert photos.sweep(line.project, time.time() + 31 * DAY) == 1


def test_a_ledger_that_cannot_be_read_deletes_nothing_and_is_said(line):
    waiting, decided, passed = line.send(png(42)), line.confirmed(png(43)), line.passed(png(44))
    assert photos.drain()
    path = ledger_path(line)
    saved = path.read_bytes()
    for contents in (None, b"not a database" * 100):
        path.unlink() if contents is None else path.write_bytes(contents)
        assert photos.sweep(line.project, time.time() + 400 * DAY) == 0
        assert not path.exists() if contents is None else path.read_bytes() == contents  # and no new one is made
        path.write_bytes(saved)
        assert line.status()["check"]["ledgerRead"] is False
    for item in (waiting, decided, passed):
        assert line.photo(item).status_code == 200
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 2
    assert line.status()["check"]["ledgerRead"] is True and line.photo(waiting).status_code == 200


def test_a_photo_whose_decision_is_not_found_or_names_another_photo_stays_and_is_counted(line):
    gone, changed, good = (line.confirmed(png(number)) for number in (45, 46, 47))
    assert photos.drain() and photos.sweep(line.project) == 0
    with sqlite3.connect(ledger_path(line)) as db:
        db.execute("delete from decisions where id=?", (gone["decisionId"],))
    rewrite(line, changed, photoHash=sha(png(48)))
    assert photos.sweep(line.project, time.time() + 31 * DAY) == 1
    assert (line.folder / sha(png(45))).exists() and (line.folder / sha(png(46))).exists()
    assert not (line.folder / sha(png(47))).exists() and line.original(good)["reason"] == "expired"
    assert line.status()["check"]["heldPhotos"] == 2
    # Nor for space.
    photos._blocked.clear()
    line.monkeypatch.setattr(photos, "limit_bytes", lambda *_, **__: 1)
    assert photos.sweep(line.project) == 0 and line.status()["photos"] == 2


def name(key, byte=0x80):
    """One byte of the name of a field: with the high bit set the text is no UTF-8, and SQLite goes on reading it."""
    return lambda body: body.replace(b'"%s"' % key, b'"%s%c%s"' % (key[:1], key[1] ^ byte, key[2:]))


# What a waiting record may look like after a disk error. A and B: before the ledger was asked for rows that are no
# record, the cleanup deleted the photo (B: when its index was lost too). C: it stayed, and other photos went or did not.
DAMAGE = dict(
    A_verdict=name(b"verdict"), A_source=name(b"source"), A_basis=name(b"fieldImageAvailable"),
    B_text=lambda body: b'"x"', B_list=lambda body: b"[1]", B_photo=name(b"photoHash"),
    C_comma=lambda body: body[:-1] + b",}", C_value=lambda body: body.replace(b"part.png", b"p\xffrt.png"),
    C_word=lambda body: body.replace("재검".encode(), b"\xffxx"), C_torn=lambda body: body[:len(body) // 2])


def stored(line, item, body=None):
    """The bytes of a record. ``body``: written in their place, as a disk leaves them, whatever the indexes would say."""
    with sqlite3.connect(ledger_path(line)) as db:
        found, = db.execute("select cast(body as blob) from decisions where id=?", (item["decisionId"],)).fetchone()
        if body is not None:
            assert body != found
            write = "update decisions set body=cast(? as text) where id=?", (body, item["decisionId"])
            try:
                db.execute(*write)
            except sqlite3.Error:   # an index that reads the text refuses it
                for index, in db.execute("select name from sqlite_master where type='index' and tbl_name='decisions' "
                                         "and sql like '%json%'").fetchall():
                    db.execute(f'drop index "{index}"')
                db.execute(*write)
    return found


def lose_index(line):
    for path in line.folder.glob(photos.INDEX + "*"):
        path.unlink()
    for path in line.folder.iterdir():
        os.utime(path, (1, 1))   # and a file that no decision names is past every period


@pytest.mark.parametrize("index", ("index", "index lost"))
@pytest.mark.parametrize("way", DAMAGE)
def test_a_record_that_cannot_be_read_stops_the_cleanup_of_its_project(line, way, index):
    waiting, decided, passed = line.send(png(60)), line.confirmed(png(61)), line.passed(png(62))
    assert photos.drain() and photos.sweep(line.project) == 0
    sound = stored(line, waiting)
    stored(line, waiting, DAMAGE[way](sound))
    if index == "index lost":
        lose_index(line)
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 0
    assert all((home / sha(png(number))).exists() for home, number in ((line.folder, 60), (line.folder, 61), (line.passes, 62)))
    check = line.status()["check"]
    assert check["ledgerRead"] is False and check["off"]["records"] == 1, check
    assert check["off"]["project"] == "라인 사진" and check["off"]["decisions"] == [waiting["decisionId"]]
    message = check["off"]["message"]   # why, which record, and what to do
    assert "1건을 읽을 수 없어" in message and waiting["decisionId"] in message and "백업에서 이 기록을 복원" in message
    stored(line, waiting, sound)
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 2
    check = line.status()["check"]
    assert check["ledgerRead"] is True and check["off"] is None
    assert line.photo(waiting).status_code == 200 and line.photo(decided).status_code == line.photo(passed).status_code == 404


@pytest.mark.parametrize("index", ("index", "index lost"))
@pytest.mark.parametrize("way", (name(b"verdict", 1), name(b"source", 1), lambda body: body.replace("재검".encode(), "재겸".encode())),
                         ids=("verdict", "source", "word"))
def test_a_record_that_does_not_say_what_it_was_keeps_its_photo_and_no_other(line, way, index):
    """It can be read, and one letter of it is another one: only its own photo is in doubt."""
    waiting, decided = line.send(png(60)), line.confirmed(png(61))
    assert photos.drain() and photos.sweep(line.project) == 0
    stored(line, waiting, way(stored(line, waiting)))
    if index == "index lost":
        lose_index(line)
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 1
    assert (line.folder / sha(png(60))).exists() and line.original(decided)["reason"] == "expired"
    check = line.status()["check"]
    assert check["ledgerRead"] is True and check["off"] is None and check["heldPhotos"] == 1


def entry(**fields):
    return lambda body: dict(overrideHistory=[dict(body["overrideHistory"][0], **fields)])


# What takes the support from a person's good: every page shows a re-check, and the record still says pass.
UNSUPPORTED = dict(number=entry(revision="1"), place=entry(revision=2), author=entry(actor=" "), time=entry(at="t1"),
                   none=lambda body: dict(overrideHistory=[]), sample=lambda body: dict(fieldAssignment=dict(key="x")))


@pytest.mark.parametrize("index", ("index", "index lost"))
@pytest.mark.parametrize("way", UNSUPPORTED)
def test_a_good_that_its_record_does_not_support_keeps_its_photo_until_somebody_decides(line, way, index):
    held, decided = line.confirmed(png(60), "OK"), line.confirmed(png(61), "OK")
    assert photos.drain() and photos.sweep(line.project) == 0 and not line.status()["waitingPhotos"]
    rewrite(line, held, **UNSUPPORTED[way](ledger(line, held)))
    if index == "index lost":
        lose_index(line)
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 1
    assert line.photo(held).status_code == 200 and line.photo(decided).status_code == 404
    status = line.status()
    assert status["waitingPhotos"] == 1 and status["check"]["ledgerRead"] is True and status["check"]["heldPhotos"] == 0
    line.decide(held, "NG", len(ledger(line, held)["overrideHistory"])).raise_for_status()
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 1 and line.photo(held).status_code == 404


def passing_at_backup(line, number):
    """The synthetic evaluation that allowed this pass still holds when the backup asks. The
    older minimal fixture omits the intake, which now stops a pass in its own right."""
    from backend.api.v2 import designation

    line.monkeypatch.setattr(designation, "pass_criterion", lambda *_, **__: dict(
        rule="stored_evaluation", reason=None, minimumDefects=0, facts=None, ruleRevision=0,
        certification=dict(met=True, cohort="test", reason=None), exceptionEnabled=False, exceptionReason=None))
    item = line.passed(png(number))
    state = store.metadata(line.project)[0]
    rewrite(line, item, lineKey=dict(id=line.key_id), normalRevision=state.get("normalRevision", 0),
            passRuleRevision=state.get("passRuleRevision", 0), regionRevision=line_inference._region_revision(state))
    return item


def test_an_automatic_pass_with_a_sample_nobody_can_read_keeps_its_photo_and_goes_into_the_backup(line):
    held, passed = passing_at_backup(line, 62), passing_at_backup(line, 63)
    assert photos.drain() and photos.sweep(line.project) == 0
    home = store.v2_dir(line.project)
    assert photos.left_out(home) == {sha(png(62)), sha(png(63))}
    rewrite(line, held, fieldAssignment=dict(key="x"))
    assert photos.left_out(home) == {sha(png(63))} and photos.lost(home) == []
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 1
    assert line.photo(held).status_code == 200 and line.photo(passed).status_code == 404
    lose(line.project, sha(png(62)))
    assert photos.lost(home) == [held["decisionId"]]


@pytest.mark.parametrize("index", ("index", "index lost"))
@pytest.mark.parametrize("missing", ("modelFingerprint", "designationRevision"))
def test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo(line, missing, index):
    """The model's own pass of an earlier version: every exit shows a re-check (``pass_stops.MODEL_FILES``)."""
    held, passed = passing_at_backup(line, 62), passing_at_backup(line, 63)
    assert photos.drain() and photos.sweep(line.project) == 0
    home = store.v2_dir(line.project)
    rewrite(line, held, **{missing: None})
    with decision_records.connection(home) as db:
        stops = pass_stops.Stops(line.project, store.metadata(line.project)[0], db)
        files = next(one for one in pass_stops.CONDITIONS if one.name == pass_stops.MODEL_FILES)
        said = [files.ask(stops, stops._given(ledger(line, one))) for one in (held, passed)]
        assert said == [model_binding.UNCONFIRMED, None]
        assert stops.reason(ledger(line, held)) not in (None, pass_stops.UNREADABLE)
    if index == "index lost":
        lose_index(line)
    assert photos.left_out(home) == {sha(png(63))} and photos.lost(home) == []
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 1
    assert line.photo(held).status_code == 200 and line.photo(passed).status_code == 404
    assert line.status()["waitingPhotos"] == 1
    assert line.api.get(line.base + "/field/line-photos").json()["items"] == []
    assert ledger(line, held)["verdict"] == "합격", "the stop never writes the record again"
    lose(line.project, sha(png(62)))
    assert photos.lost(home) == [held["decisionId"]]


def test_a_review_photo_is_kept_while_the_settings_cannot_be_read_and_nothing_goes_for_it(line):
    """The limit is in the settings. The line is told to re-check then, and the person needs the photo."""
    decided = line.confirmed(png(61))
    assert photos.drain()
    settings_are(SimpleNamespace(settings=store.v2_dir(line.project) / "catalog.sqlite"), "{")
    waiting, passed = dict(decided, decisionId="waiting", photoHash=sha(png(62))), sha(png(63))
    with decision_records.connection(store.v2_dir(line.project)) as db:
        photos.keep_for_review(db, waiting, png(62))
    assert photos.drain()
    folder = store.v2_dir(line.project)
    assert kept_line_photos.file_of(folder, sha(png(62))) and kept_line_photos.file_of(folder, sha(png(61)))
    photos._writer.put(line.project, dict(decided, decisionId="passed", photoHash=passed), png(63), photos.PASSES)
    assert photos.drain() and kept_line_photos.file_of(folder, passed) is None   # a pass takes no room nobody measured
    line.monkeypatch.setattr(lifecycle, "capacity", lambda *_: (1000 * GIB, 1, 5 * GIB))
    photos._measured.clear()
    with decision_records.connection(folder) as db:
        photos.keep_for_review(db, dict(waiting, decisionId="full", photoHash=sha(png(64))), png(64))
    assert photos.drain() and kept_line_photos.file_of(folder, sha(png(64))) is None


@pytest.mark.parametrize("place", ("file", "ledger"))
def test_a_photo_that_was_read_once_is_read_again_only_after_another_write_of_it(line, monkeypatch, place):
    """One source of the mark for each photo: the store that holds it."""
    data, home = png(65), store.v2_dir(line.project)
    item, read = line.send(data), []
    assert photos.drain()
    if place == "ledger":   # as an earlier version kept it
        lose(line.project, sha(data))
        with decision_records.connection(home) as db:
            db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
            db.execute("insert into mes.field_images values(?,?)", (sha(data), data))
    real = line_inference.unverified_photo
    monkeypatch.setattr(line_inference, "unverified_photo", lambda *args: read.append(1) or real(*args))

    def bad():
        with decision_records.connection(home) as db:
            return line_inference.unreadable_photos(db, {item["photoHash"]})

    def write(found):
        if place == "file":
            return damage(line.project, sha(data), found)
        with decision_records.connection(home) as db:
            db.execute("update mes.field_images set data=?", (found,))

    assert (bad(), bad(), len(read)) == (set(), set(), 1)
    keys = {key for key in line_inference._readable if key[:2] == (str(ledger_path(line)), sha(data))}
    assert keys and all(len(key) == 4 and None not in key and key[3] == len(data) for key in keys)
    write(bytes(len(data)))   # as long as the photo: only the mark tells
    assert (bad(), bad(), len(read)) == ({sha(data)}, {sha(data)}, 3)
    write(data)
    assert (bad(), bad(), len(read)) == (set(), set(), 4)


def test_no_room_is_made_while_a_record_cannot_be_read(line):
    waiting, decided = line.send(png(60)), line.confirmed(png(61))
    assert photos.drain() and photos.sweep(line.project) == 0
    sound = stored(line, waiting)
    stored(line, waiting, name(b"verdict")(sound))
    line.monkeypatch.setattr(photos, "limit_bytes", lambda *_, **__: int(len(png(60)) * 2.5))
    refused = dict(waiting, decisionId="refused", photoHash=sha(png(63)))
    photos.keep(line.project, refused, png(63))   # what follows an answer: a request itself might have the row written again
    assert photos.drain() and photos.state_of(store.v2_dir(line.project), refused).reason == "limit_reached"
    assert (line.folder / sha(png(60))).exists() and (line.folder / sha(png(61))).exists()
    check = line.status()["check"]   # said at once, not after the next cleanup
    assert check["ledgerRead"] is False and check["off"]["decisions"] == [waiting["decisionId"]]
    stored(line, waiting, sound)
    photos._blocked.clear()
    assert line.original(line.send(png(64)))["state"] == "kept"
    assert line.original(decided)["reason"] == "space" and line.photo(waiting).status_code == 200


def test_nothing_is_deleted_when_a_record_is_damaged_after_the_cleanup_asked(line):
    waiting, decided = line.send(png(60)), line.confirmed(png(61))
    assert photos.drain() and photos.sweep(line.project) == 0
    clean = photos._clean

    def damaged(*args):
        stored(line, waiting, name(b"verdict")(stored(line, waiting)))
        return clean(*args)

    line.monkeypatch.setattr(photos, "_clean", damaged)
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 0
    assert (line.folder / sha(png(60))).exists() and (line.folder / sha(png(61))).exists()
    assert line.status()["check"]["off"]["decisions"] == [waiting["decisionId"]] and line.original(decided)["state"] == "kept"


@pytest.mark.parametrize("request_key,index", (("key", "index"), ("key", "index lost"), (None, "index")))
def test_the_cleanup_goes_on_after_a_start_wrote_the_record_again(line, request_key, index):
    """With a request key the answer is kept, and the record names its photo again. Without one it names none, and the
    index still knows whose photo it was: it stays, and is said."""
    sent = line.api.post(line.base + "/models/operating/infer", files={"file": ("part.png", png(60), "image/png")}, headers={
        "Authorization": "Bearer " + line.key, **({"Idempotency-Key": request_key} if request_key else {})})
    waiting, decided = sent.raise_for_status().json(), line.confirmed(png(61))
    assert photos.drain() and photos.sweep(line.project) == 0
    stored(line, waiting, name(b"photoHash")(stored(line, waiting)))
    if index == "index lost":
        lose_index(line)
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 0 and line.status()["check"]["off"]
    _restart(line.project)
    assert photos.sweep(line.project, time.time() + 400 * DAY) == 1
    check = line.status()["check"]
    assert check["off"] is None and check["heldPhotos"] == (0 if request_key else 1)
    assert line.original(decided)["reason"] == "expired" and (line.folder / sha(png(60))).exists()
    assert line.photo(waiting).status_code == (200 if request_key else 404)


def test_every_damaged_record_is_counted_and_the_first_ones_are_named(line):
    items = [line.send(png(number)) for number in range(60, 67)]
    assert photos.drain()
    line.monkeypatch.setattr(photos, "PAGE", 2)
    for item in items:
        stored(line, item, b"[1]")
    assert photos.sweep(line.project) == 0
    off = line.status()["check"]["off"]
    assert (off["records"], off["decisions"]) == (7, [item["decisionId"] for item in items[:5]])
    assert "7건" in off["message"] and "외 2건" in off["message"]


def test_every_decision_on_the_same_photo_counts_whichever_part_it_is_for(line):
    data = png(49)
    line.confirmed(data, partId="a")
    second = line.send(data, partId="b")
    assert photos.drain()
    with photos._index(store.v2_dir(line.project)) as db:
        db.execute("delete from uses")
        db.execute("delete from named")
        db.execute("delete from facts")
    assert photos.sweep(line.project, time.time() + 31 * DAY) == 0
    assert line.decide(second, "NG").status_code == 200
    assert photos.sweep(line.project, time.time() + 31 * DAY) == 1


def test_another_ledger_file_is_read_from_its_start(line):
    line.confirmed(png(50))
    assert photos.drain() and photos.sweep(line.project) == 0
    path = ledger_path(line)
    copy = path.with_suffix(".copy")
    with sqlite3.connect(path) as db:
        db.execute("vacuum into ?", (str(copy),))
    os.replace(copy, path)  # what a restore does: the rows have other numbers
    with photos._index(store.v2_dir(line.project)) as db, photos._ledger(store.v2_dir(line.project)) as ledger:
        db.execute("delete from named")
        assert photos._catch_up(db, store.v2_dir(line.project), ledger, 1)
        assert [digest for digest, in db.execute("select digest from named")] == [sha(png(50))]


# ------------------------------------------------------------------ the folder and the index

def test_missing_files_are_counted_and_a_file_that_is_back_is_used_again(line):
    item, passed = line.send(png(51)), line.passed(png(52))
    lose(line.project, sha(png(51)))
    (line.passes / sha(png(52))).unlink()
    photos.sweep(line.project)
    status = line.status()
    assert (status["photos"], status["missingPhotos"]) == (0, 1)
    assert (status["passes"]["photos"], status["passes"]["missingPhotos"]) == (0, 1)
    assert line.original(item)["reason"] == "missing" and line.original(passed)["reason"] == "missing_pass"
    (line.folder / sha(png(51))).write_bytes(png(51))
    photos.sweep(line.project)
    assert line.status()["photos"] == 1 and line.status()["missingPhotos"] == 0


def test_a_file_that_no_decision_names_stays_for_the_long_period_and_is_said(line):
    line.send(png(53))
    assert photos.drain()
    stray = line.passes / sha(png(54))
    stray.write_bytes(png(54))
    other = line.folder / "notes.txt"
    other.write_text("not a photo")
    line.monkeypatch.setattr(photos, "limit_bytes", lambda *_, **__: 1)
    photos.sweep(line.project, time.time() + 29 * DAY)
    check = line.status()["check"]
    assert stray.exists() and (check["unknownPhotos"], check["unknownBytes"]) == (1, len(png(54)))
    photos.sweep(line.project, time.time() + 31 * DAY)
    assert not stray.exists() and other.exists() and line.status()["check"]["unknownPhotos"] == 0


# ------------------------------------------------------------------ a picture that cannot be decoded

def truncated():
    stream = BytesIO()
    Image.effect_noise((256, 256), 60).convert("RGB").save(stream, "JPEG")
    return stream.getvalue()[:-3000]


def test_a_picture_that_cannot_be_decoded_is_kept_as_received_and_said(line):
    data = truncated()
    item = outcome(line, data, "busy")
    assert photos.drain() and (line.folder / sha(data)).read_bytes() == data
    assert line.original(item) == {"state": "kept", "reason": "damaged", "message": photos.REASONS["damaged"]}
    refused = line.photo(item)
    assert refused.status_code == 409 and refused.json()["code"] == "review_origin_missing" and refused.json()["message"]
    # The same for a record that a person decides: it is decided on the part, not on the photo.
    decided = line.confirmed(png(55))
    damage(line.project, sha(png(55)))
    row, = line.api.get(line.base + "/field/line-photos").json()["items"]
    assert row["originalAvailable"] is False and row["originalReason"] == photos.REASONS["changed"]
    assert line.original(decided)["reason"] == "changed"


# ------------------------------------------------------------------ backup

def test_a_backup_follows_the_decision_and_names_what_is_missing(line, tmp_path_factory):
    """In the pass folder at the moment of the backup: a pass, a pass a person rejected, and a file nobody knows."""
    passed, rejected, gone = (passing_at_backup(line, number) for number in (60, 61, 62))
    lost = [line.send(png(number)) for number in (63, 64)]
    for item in (rejected, gone):
        rewrite(line, item, verdict="불합격", humanVerdict="NG")
    assert photos.drain()
    (line.passes / sha(png(65))).write_bytes(png(65))
    (line.passes / sha(png(62))).unlink()
    for number in (63, 64):
        lose(line.project, sha(png(number)))
    root, output = line.folder.parents[3], tmp_path_factory.mktemp("copy")
    team_restore.migrate(root, str(root))
    report = team_restore.backup(root, output / "copy.tar.gz")
    warning, = report["warnings"]
    assert warning["count"] == 3 and warning["project"] == f"{line.project['name']} ({line.project['id']})"
    from backend.api.v2.server_setup import backup_overview
    assert [item.model_dump() for item in backup_overview(root, True).lastWarnings] == [warning]
    assert set(warning["decisions"]) == {item["decisionId"] for item in (gone, *lost)}
    assert "3건" in team_restore.warning_text(warning) and gone["decisionId"] in team_restore.warning_text(warning)
    team_restore.restore(output / "restored", output / "copy.tar.gz")
    home = output / "restored" / line.folder.parent.relative_to(root)
    assert photos._names(home, photos.PASSES) == {sha(png(61)), sha(png(65))}
    receipt = json.loads((output / "restored" / "backups" / team_restore.RESTORE_STATUS).read_text())
    assert receipt["warnings"] == report["warnings"]
    assert passed["decisionId"] not in warning["decisions"]


# ------------------------------------------------------------------ the second person, training and evaluation

def test_every_decision_that_is_not_final_is_refused_in_the_same_words(line, team):
    inspector = member_of(line, team, "inspector")
    undecided, undone = line.send(png(70)), line.confirmed(png(71), "OK")
    assert line.decide(undone, None, 1).status_code == 200
    with store.transaction(line.project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    first, disputed = line.confirmed(png(72), "OK"), line.confirmed(png(73), "OK")
    assert inspector.put(f"{line.base}/line-decisions/{disputed['decisionId']}/confirmation",
                         json=dict(revision=1, verdict="NG")).status_code == 200
    answers = set()
    for item in (undecided, undone, first, disputed):
        for revision in (None, 0, 1, 2):
            sent = inspector.post(line.base + "/field/candidates",
                                  json=dict(decisionId=item["decisionId"], decisionRevision=revision, flagged=True))
            body = sent.json()
            assert body.pop("details", None) == {"staleDecisionId": item["decisionId"]}
            answers.add((sent.status_code, json.dumps({key: body[key] for key in ("code", "message")})))
    assert len(answers) == 1 and next(iter(answers))[0] == 409


def test_an_evaluation_frozen_before_parts_were_stored_still_blocks_the_part(line):
    a, b, c = line.confirmed(png(74), partId="shared"), line.confirmed(png(75), partId="shared"), line.confirmed(png(76))
    assert freeze(line, b).status_code == 200
    with store.transaction(line.project) as state:
        del state["fieldHoldout"][sha(png(75))]["partId"]
    refused = candidate(line, a)
    assert refused.status_code == 409 and refused.json()["code"] == "reserved_holdout"
    sent = candidate(line, c)  # no part number: only the photo itself is known
    assert sent.status_code == 200
    # A photo that was given the part key by hand stops the training.
    from backend.api.v2 import field_learning
    state = store.read_state(line.project)
    assert not field_learning.shares_a_part(line.project, state)
    state["photos"][sent.json()["photoId"]]["groupKey"] = "shared"
    assert field_learning.shares_a_part(line.project, state)


def test_the_photos_of_one_part_are_not_divided_between_training_and_test():
    photos = {f"{n:03}": dict(label="OK" if n % 2 else "NG", sha256=str(n), split=None, groupKey=f"part-{n // 4}")
              for n in range(80)}
    assert store.assign_splits({"photos": photos})
    splits = {}
    for photo in photos.values():
        splits.setdefault(photo["groupKey"], set()).add(photo["split"])
    assert all(len(found) == 1 for found in splits.values())
    assert {split for found in splits.values() for split in found} == {"train", "val", "test"}
    alone = {str(n): dict(label="NG", sha256=str(n), split=None, groupKey="only") for n in range(3)}
    store.assign_splits({"photos": alone})
    assert {photo["split"] for photo in alone.values()} == {"train"}


@pytest.mark.parametrize("name,stored", [("capture", ".png"), ("capture.0012", ".png"), ("capture.JPG", ".png")])
def test_the_type_of_a_line_photo_comes_from_its_content(line, name, stored):
    item = line.send(png(77), name=name)
    assert line.decide(item, "NG").status_code == 200
    sent = candidate(line, item)
    assert sent.status_code == 200, sent.text
    assert store.read_state(line.project)["photos"][sent.json()["photoId"]]["name"].endswith(stored)


def test_a_candidate_checks_the_decision_again_under_the_lock(line, monkeypatch):
    from backend.api.v2 import field_learning
    item = line.confirmed(png(78), "OK")
    read = field_learning.record

    def then_reject(*args, **kwargs):
        found = read(*args, **kwargs)
        assert line.decide(item, None, 1).status_code == line.decide(item, "NG", 2).status_code == 200
        return found

    monkeypatch.setattr(field_learning, "record", then_reject)
    refused = candidate(line, item)
    assert refused.status_code == 409 and refused.json()["code"] == "revision_conflict"
    assert not store.read_state(line.project)["photos"]


def test_the_card_counts_the_undecided_photos_that_go_soon(line):
    """Only those nobody can decide on the screen: a photo that waits for a person, and one a person decided, are not
    among them."""
    for number, name in ((97, "held pass"), (95, "reject"), (96, "error")):
        outcome(line, png(number), name)
    assert line.status()["undecidedSoon"] == dict(days=7, rejected=0, unscored=0)
    with store.transaction(line.project) as state:
        state["lineOriginals"] = dict(days=7)
    # At once, not only when the measured value is a minute old.
    assert line.api.get(line.base + "/line-originals").json()["undecidedSoon"] == dict(days=7, rejected=1, unscored=1)


def test_a_project_that_cannot_be_read_keeps_no_other_from_its_retention_period(team, monkeypatch, caplog):  # noqa: F811
    """A real start with two projects. The settings of the first one cannot be read: nothing of it is deleted, the log
    names it, and the round goes on."""
    app, client = team
    lines = sorted((Line(team, monkeypatch) for _ in range(2)), key=lambda one: one.project["project_dir"])
    odd, other = lines
    for index, one in enumerate(lines):
        one.confirmed(png(60 + index), "NG", partId="a")
    assert photos.drain()
    assert other.status()["check"] is None
    settings_are(SimpleNamespace(settings=store.v2_dir(odd.project) / "catalog.sqlite"), "{")
    caplog.clear()
    with client:
        until(lambda: other.status()["check"], 30)
    assert Path(odd.project["project_dir"]).name in caplog.text and "retention period" in caplog.text
    for index, one in enumerate(lines):
        assert kept_line_photos.file_of(store.v2_dir(one.project), sha(png(60 + index)))


def test_a_stop_in_force_at_backup_keeps_the_automatic_pass_photo(line):
    from backend.api.v2 import line_stops

    passing_at_backup(line, 85)
    line.passed(png(86))  # the intake of this earlier record cannot be established
    assert photos.drain()
    home = store.v2_dir(line.project)
    assert photos.left_out(home) == {sha(png(85))}
    with line_stops.writing(line.project):
        assert photos.left_out(home) == set()
    assert photos.left_out(home) == {sha(png(85))}
