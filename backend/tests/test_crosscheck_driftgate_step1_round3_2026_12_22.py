"""Third bounded review.

The fix round after it closed the 13 strict expected failures and took their marks off. Two cases had a set-up in which a
ledger ahead of the settings still passes; ruling D4-2 withdrew that, and they say so."""
import json
import shutil
import sqlite3
from copy import deepcopy
from dataclasses import replace

import pytest

from backend.api.v2 import decision_records as ledger, drift_terms as g
from backend.api.v2.drift_reference import summary
from backend.tests.test_drift_terms import BASIS, CAMERA, REFERENCE, Project, dark, normal


class Unsafe(AssertionError):
    pass


def require(condition, observed):
    if not condition:
        raise Unsafe(observed)


@pytest.fixture(scope="module")
def filled(tmp_path_factory):
    p = Project(tmp_path_factory.mktemp("filled") / "v2")
    p.begin()
    photos, answers = p.feed(normal(200))
    assert answers[-1].allowed and p.leave(photos[-1]) == {}
    return p, photos[-1]


@pytest.fixture
def ready(filled, tmp_path):
    source, old = filled
    p = Project(tmp_path / "v2", tables=False)
    shutil.copyfile(source.directory / ledger.FILE, p.directory / ledger.FILE)
    p.now, p.known, p.count = source.now, source.known.copy(), source.count
    return p, old


@pytest.mark.parametrize("camera", ["line:a", CAMERA])
def test_one_more_lost_request_cannot_end_a_caution(tmp_path, camera):
    p = Project(tmp_path / "v2")
    lo, hi = .1, .35
    p.begin(reference=dict(REFERENCE, score=summary([lo, hi] * 50, sample=True)))
    scores = [lo, hi] * 47 + [hi] * 106
    photos, answers = p.feed([dict(v, score=s) for v, s in zip(normal(200), scores, strict=True)], camera=camera)
    old = photos[-1]
    assert answers[-1].allowed and p.leave(old) == {}
    assert p.receive("first", camera)
    if camera == CAMERA:
        assert p.judge(p.photo(old.values, digest=old.digest)).reason == g.REPEATED
        assert p.leave(old) == {old.id: g.CAUTION}
        assert p.receive("second", camera)
        assert p.judge(p.photo(old.values, digest=old.digest)).reason == g.REPEATED
        refused = p.leave(old)
    else:
        p.now += 1
        assert p.receive("second", camera)
        assert p.leave(old, now=p.now + 60) == {old.id: g.CAUTION}
        refused = p.leave(old, now=p.now + 61)
    assert len(p.rows()) == 200
    require(old.id in refused, refused)


def test_a_refused_line_request_gets_neither_a_number_nor_a_pass(ready):
    p, old = ready
    key = "wrong-route"
    assert p.receive(key, source=g.LINE) is None and p.receipt.reason == g.SOURCE_MISMATCH
    assert p.receive("unsupported", source="upload") is None and p.receipt.reason == g.SOURCE
    assert g.SOURCE != g.SOURCE_MISMATCH
    photo = replace(old, request=key, source=g.LINE, intake=None, id=key, digest=key)
    assert not p.judge(photo).allowed
    assert p.leave(old, photo) == {key: g.NOT_ALLOWED}
    assert not p.rows("select 1 from mes.watch_intake where request='wrong-route'")


def test_minus_one_is_rejected_with_the_new_mandatory_columns_present(ready):
    p, _ = ready
    with p.open() as db:
        sql = """insert into mes.watch_intake(id,uid,term,input,source,request,at,step,chain)
                 values(?,'probe',1,?,'live','probe',?,?,?)"""
        facts = (CAMERA, p.now, p.known["seq"] + 1, "probe")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute(sql, (-1, *facts))
        assert db.execute(sql, (None, *facts)).rowcount == 1
        db.rollback()


def test_replay_does_not_complete_a_release_from_other_settings(ready):
    p, old = ready
    kept = p.known
    with pytest.raises(g.Refused):
        p.release(request="lift")
    # A mismatch permits a person to release. Its settings were missing when that happened.
    p.known = None
    released = p.release(request="lift", keep=False)
    assert released.ended is None
    p.known = kept
    assert p.leave(old) == {old.id: g.SEPARATED}
    try:
        p.release(request="lift", expected=kept["term"])
    except g.Stale:
        return
    require(p.known == kept, p.known)


def test_an_observed_separation_survives_replacing_the_ledger_with_the_first_unnoted_write(ready, tmp_path):
    p, old = ready
    other = "folder:other"
    p.feed([dark(v) for v in normal(99)], camera=other)
    kept, none = p.known, tmp_path / "none"
    shutil.copyfile(p.directory / ledger.FILE, none)
    # Ruling D4-2: a ledger ahead of the settings passes nothing. The settings lose the update of the first receipt.
    last = p.photo(dark(normal(1)[0]), camera=other)
    p.known = kept
    assert last.intake and p.leave(old) == {old.id: g.SEPARATED}
    backup = tmp_path / "one"
    shutil.copyfile(p.directory / ledger.FILE, backup)
    assert p.judge(last).reason == g.SEPARATED
    assert p.leave(old) == {old.id: g.SEPARATED}
    for n in range(4):
        assert p.receive(f"later-{n}")
    assert p.leave(old) == {old.id: g.SEPARATED}
    shutil.copyfile(backup, p.directory / ledger.FILE)
    refused = p.leave(old)
    require(old.id in refused, refused)
    shutil.copyfile(none, p.directory / ledger.FILE)
    refused = p.leave(old)
    require(old.id in refused, refused)


def test_a_single_missing_note_can_be_followed_by_a_block_with_two_receipts(ready):
    p, old = ready
    kept = p.known
    with p.write(keep=False) as w:
        assert g.receive(w, source=g.LIVE, input=CAMERA, request="one", basis=BASIS, known=kept, now=p.now)
    # Ruling D4-2: nothing passes from here until a person releases; the later receipts are kept.
    assert p.known == kept and p.leave(old) == {old.id: g.SEPARATED}
    with p.write() as w:
        for request in ("two", "three"):
            assert g.receive(w, source=g.LIVE, input=CAMERA, request=request, basis=BASIS, known=kept, now=p.now)
    assert p.rows("select count(distinct step) from mes.watch_intake where id>200") == [(2,)]
    refused = p.leave(old)
    require(old.id in refused, refused)
    require(p.release().ended is None and p.admitted() == p.term().uid, (kept, p.known, p.term()))


def test_a_photo_without_a_recorded_end_does_not_leave(ready):
    p, _ = ready
    photo = p.photo(normal(1)[0])
    kept = p.known
    # An additional statement, with the schema and all the triggers still in force.
    try:
        with p.write() as w:
            w.execute("""insert into mes.watch_photo(id,term,input,intake,digest,at,allowed,
                         score,brightness,contrast,sharpness,pixels)
                         select ?,term,input,id,?,?,1,?,?,?,?,? from mes.watch_intake where uid=?""",
                      (photo.id, photo.digest, p.now, *(photo.values[k] for k in
                       ("score", "brightness", "contrast", "sharpness", "pixels")), photo.intake))
    except (sqlite3.IntegrityError, RuntimeError):
        return
    assert p.known == kept
    assert p.rows("select endStep,endChain from mes.watch_intake where id=201") == [(None, None)]
    refused = p.leave(photo)
    require(photo.id in refused, refused)


@pytest.mark.parametrize("change", [dict(pixels=11), dict(pixels=9, brightness=100, contrast=20, sharpness=1)])
def test_impossible_image_geometry_is_not_a_measurement(ready, change):
    p, _ = ready
    photo = p.photo(dict(normal(1)[0], **change))
    answer = p.judge(photo, own_range=False)
    require(not answer.allowed, answer)


def test_an_impossible_input_histogram_does_not_release_a_pass(ready):
    p, old = ready
    ref = deepcopy(REFERENCE)
    part = ref["inputs"]["brightness"]
    assert part["edges"][0] < part["median"]
    part["counts"] = [part["m"]] + [0] * len(part["edges"])
    p.tamper(("update mes.watch_term set reference=?", (json.dumps(ref),)))
    refused = p.leave(old)
    require(old.id in refused, refused)


def test_a_stored_blank_digest_is_not_evidence_of_identity(ready):
    p, old = ready
    blank = "\t\n"
    p.tamper(("update mes.watch_photo set digest=? where seq=200", (blank,)))
    assert p.rows("select digest from mes.watch_photo where seq=200") == [(blank,)]
    refused = p.leave(replace(old, digest=blank))
    require(old.id in refused, refused)


def test_a_caught_error_reading_the_next_row_rolls_back_the_verdict(ready):
    p, _ = ready
    photo = p.photo(normal(1)[0])
    try:
        with p.write() as w:
            assert g.gate(w, photo, basis=BASIS, known=p.known, now=p.now).allowed
            with pytest.raises(sqlite3.OperationalError, match="integer overflow"):
                w.execute("select 1 union all select abs(-9223372036854775808)").fetchall()
    except RuntimeError:
        pass
    rows = p.rows("select id,allowed from mes.watch_photo where seq=201")
    require(not rows, rows)


def test_an_early_commit_cannot_leave_half_of_a_failed_block(ready):
    p, _ = ready
    photo = p.photo(normal(1)[0])
    try:
        with p.write() as w:
            assert g.gate(w, photo, basis=BASIS, known=p.known, now=p.now).allowed
            w.execute("commit")
            raise RuntimeError("the caller failed")
    except (RuntimeError, sqlite3.DatabaseError):
        pass
    rows = p.rows("select id,allowed from mes.watch_photo where seq=201")
    require(not rows, rows)


def test_each_verdict_does_not_read_the_entire_waiting_batch(ready):
    p, old = ready
    batch = 2000
    photos = []
    with p.write() as w:
        for i in range(batch):
            key = f"batch-{i}"
            receipt = g.receive(w, source=g.LIVE, input=CAMERA, request=key, basis=BASIS, known=p.known, now=p.now)
            assert receipt.intake
            if i < 3:
                photos.append(replace(old, id=key, request=key, intake=receipt.intake, digest=key))

    # Count rows returned by SQLite, independent of clock speed and query text.
    counts = []

    def counted(cursor, row):
        counts[-1] += 1
        return row

    with p.open() as db:
        db.row_factory = counted
        for photo in photos:
            counts.append(0)
            with g.writing(db, note=p.keep) as w:
                assert g.gate(w, photo, basis=BASIS, known=p.known, now=p.now).allowed
    require(min(counts) < batch, counts)
