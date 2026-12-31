"""Cross-check the third watch hand-in, including the boundaries of its evidence."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

import pytest

from backend.api.v2 import (
    decision_records, image_cache, inspection, live_copies, pass_stops, photo_tiles, report_tables, store, watch, watch_journal,
)
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (shared server fixture)
from backend.tests.test_crosscheck_watchintake_second_2026_12_31 import (  # noqa: F401  (shared fixtures)
    camera, default_watch, site,
)


class Violation(AssertionError):
    """Only the final expectation may fail as expected."""


@contextmanager
def expectation():
    try:
        yield
    except AssertionError as error:
        raise Violation(str(error)) from error


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Violation, reason=reason)


def wait_for(call):
    end = time.monotonic() + 40
    while time.monotonic() < end:
        if result := call():
            return result
        time.sleep(.05)
    pytest.fail("did not reach the interleaving")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bitmap(value):
    import io
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (value, 7, 9)).save(out, "BMP")
    return out.getvalue()


def admit(c):
    c.path.write_bytes(bitmap(1))
    c.scan()
    c.scan(6)
    assert c.take() == 1
    assert (c.root / "1").read_bytes() == bitmap(1)


def read(root):
    try:
        image_cache.judged(root, {"id": 1}, None)
    except ApiV2Error as exc:
        return exc.status, exc.code
    return 200, None


@finding("Z43 an earlier read transaction supplies the digest for the newer record")
@pytest.mark.parametrize("replace", [True, False], ids=["swap", "wal"])
def test_z43_list_started_before_restore(camera, replace):
    c = camera
    if not replace:
        assert c.db.execute("pragma journal_mode=wal").fetchone()[0] == "wal"
    admit(c)
    c.db.execute("""update photos set result='{"verdict":"OK"}'""")
    c.db.commit()
    c.db.execute("begin")
    rows = c.db.execute("select * from photos").fetchall()
    assert c.db.execute("select digest from snapshots").fetchone()[0] == digest(bitmap(1))
    path = c.root / "run.sqlite"
    target = c.root / "new.sqlite" if replace else path
    with closing(sqlite3.connect(target)) as writer:
        if replace:
            c.db.backup(writer)
        writer.execute("update snapshots set digest=?", (digest(bitmap(2)),))
        writer.commit()
        if replace:
            target.replace(path)
        photo_tiles.remember_predictions(c.root, c.db, rows, [dict(id=1)])
        c.db.rollback()
        with closing(sqlite3.connect(path)) as current:
            assert current.execute("select digest from snapshots").fetchone()[0] == digest(bitmap(2))
            assert photo_tiles.recorded_digest(c.root, 1, current) == digest(bitmap(2))
        answer = read(c.root)
        with expectation():
            assert answer == (409, "photo_changed")


@finding("Z44 the thumbnail falls back to an unverified path when the inspection disappears")
def test_z44_report_after_record_file_disappears(camera):
    c = camera
    admit(c)
    c.db.execute("""update photos set result='{"verdict":"OK"}'""")
    c.db.commit()
    path = c.root / "1"
    first = report_tables.thumb(path, c.root)
    assert first
    path.write_bytes(bitmap(210))
    assert report_tables.thumb(path, c.root) is None
    (c.root / "run.sqlite").rename(c.root / "away.sqlite")
    actual = report_tables.thumb(path, c.root)
    with expectation():
        assert actual in (None, first)


@finding("Z45 a missing judged file is skipped without a name or reason")
def test_z45_missing_copy_is_named(site):
    path, file, _ = site.start("upload")
    assert file.is_file()
    file.unlink()
    refused = site.api.post(path + "/copy", json={"folder": "out"})
    assert refused.status_code == 409 and not list(site.out.rglob("*.bmp"))
    assert refused.json()["code"] == "copy_originals_missing"
    with expectation():
        assert "a.bmp" in refused.text


@finding("Z46 a typed but invalid photoDigest breaks the result lookup")
def test_z46_unreadable_digest_refuses_one_picture(camera):
    c = camera
    admit(c)
    c.db.execute("""update photos set result='{"verdict":"OK","photoDigest":["bad"]}'""")
    c.db.commit()
    try:
        answer = read(c.root)
    except TypeError as exc:
        assert "unhashable" in str(exc)
        answer = "unhashable digest"
    with expectation():
        assert answer == (409, "photo_changed")


@finding("Z47 equality of four attributes is not evidence of an unchanged original")
@pytest.mark.parametrize("mode", ["settled", "marker"])
def test_z47_last_copy_after_close_error(camera, monkeypatch, mode):
    c = camera
    c.mode = mode
    c.path.write_bytes(bitmap(1))
    if mode == "settled":
        c.scan()
    else:
        c.path.with_suffix(".bmp.ready").touch()
    original, stamp, written = Path.write_bytes, c.path.stat().st_mtime_ns, []

    def replace_before_error(path, data):
        original(path, data)
        assert data == bitmap(1)
        written.append(path)
        original(c.path, bitmap(2))
        os.utime(c.path, ns=(stamp, stamp))
        raise OSError("close")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", replace_before_error)
        if mode == "settled":
            with pytest.raises(OSError, match="close"):
                c.scan(6)
        else:
            c.scan()
    only, = written
    assert c.path.read_bytes() == bitmap(2)
    with expectation():
        assert only.exists() and only.read_bytes() == bitmap(1)


@finding("Z48 an unfinished admission is compared before the replacement is recorded")
def test_z48_cut_during_pending_comparison(camera, monkeypatch):
    c = camera
    c.path.write_bytes(bitmap(1))
    c.scan()
    stamp = c.path.stat().st_mtime_ns
    c.path.write_bytes(bitmap(2))
    os.utime(c.path, ns=(stamp, stamp))
    compare = watch.digest_now

    class Cut(BaseException):
        pass

    def cut(*args, **kwargs):
        assert compare(*args, **kwargs) == digest(bitmap(2))
        raise Cut

    with monkeypatch.context() as patch:
        patch.setattr(watch, "digest_now", cut)
        with pytest.raises(Cut):
            c.scan(1)
    c.path.unlink()
    c.reopen()
    c.scan(6)
    c.take()
    state = c.progress()
    with expectation():
        assert (state["seen"], state["lost"]) == (2, 2)


@finding("Z49 a queue name alone does not prove a second good copy")
def test_z49_returned_marker_and_missing_queue_file(camera, monkeypatch):
    c = camera
    c.mode = "marker"
    c.path.write_bytes(bitmap(1))
    marker = c.path.with_suffix(".bmp.ready")
    marker.touch()
    c.scan()
    c.scan(6)
    spool, = c.j.execute("select spool from watch_superseded").fetchone()
    (c.root / watch.SPOOL / spool).unlink()
    marker.unlink()
    c.scan(1)
    marker.touch()
    with monkeypatch.context() as patch:
        patch.setattr(watch, "digest_now", lambda *args, **kw: None)
        c.scan(1)
    second, = c.j.execute("select spool from arrivals where done=0").fetchone()
    assert (c.root / watch.SPOOL / second).read_bytes() == bitmap(1)
    c.path.unlink()
    c.scan(6)
    c.take()
    pending = c.db.execute("select digest from snapshots where digest is not null").fetchall()
    with expectation():
        assert [row[0] for row in pending] == [digest(bitmap(1))]


@finding("Z50 a backup includes the admission and neither of its files")
def test_z50_real_archive_during_handoff(camera, tmp_path, monkeypatch):
    from backend.engine import project_archive

    c = camera
    project = dict(id="p", name="검사", project_dir=str(c.root))
    (c.root / "project.json").write_text(json.dumps(project))
    c.path.write_bytes(bitmap(1))
    c.scan()
    snapshot, order = project_archive._sqlite_snapshot, []

    def between(path, directory):
        result = snapshot(path, directory)
        order.append(path.name)
        if path.name == watch_journal.FILE:
            c.scan(6)
            assert c.take() == 1
            c.path.unlink()
        return result

    monkeypatch.setattr(project_archive, "_sqlite_snapshot", between)
    archive = project_archive._create_archive(project, tmp_path / "backups")
    assert order.index(watch_journal.FILE) < order.index("run.sqlite")
    root = project_archive.restore_archive(Path(archive["archive_path"]), tmp_path / "restored")
    assert (c.root / "1").read_bytes() == bitmap(1)
    with closing(sqlite3.connect(root / "run.sqlite")) as db:
        db.row_factory = sqlite3.Row
        with closing(watch_journal.open_for(root, db)) as intake:
            watch.clean_spool(root, db, intake)
            assert db.execute("select digest from snapshots").fetchone()[0] == digest(bitmap(1))
            assert watch_journal.snapshot(root)["seen"] == 1
            with expectation():
                assert (root / "1").is_file() and (root / "1").read_bytes() == bitmap(1)


@finding("Z51 small clock setbacks between looks lose the whole wait")
def test_z51_slow_clock_never_reports_a_delay(camera, monkeypatch):
    c, elapsed = camera, [0.]
    monkeypatch.setattr(watch, "monotonic", lambda: elapsed[0])
    watch._clocks.pop(str(c.root), None)
    c.path.write_bytes(bitmap(1))
    c.scan()
    for _ in range(80):
        elapsed[0] += 4
        c.scan(1)
    state = c.progress()
    assert elapsed[0] == 320 and state["unjudged"] == 1
    with expectation():
        assert state["behind"]


@finding("Z52 the older pass basis has no completion field and passes the ledger check")
def test_z52_old_basis_at_reevaluation(default_watch, monkeypatch):
    c = default_watch
    from backend import release_gate

    with monkeypatch.context() as patch:
        patch.setattr(release_gate, "AUTOMATIC_PASS", True)
        patch.setattr(watch, "without_signal", lambda recipe: False)
        c.begin()
        assert c.rows(1)[0]["verdict"] == "OK"
    assert c.rows(1)[0]["verdict"] == "REVIEW"
    with decision_records.connection(store.v2_dir(c.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions").fetchone()[0])
        assert record["verdict"] == "합격" and not record.get("humanVerdict")
        assert record["passBasis"].pop("withoutSignal") is False
        stops = pass_stops.Stops(c.project, store.metadata(c.project)[0], db)
        held = stops.reason(record), stops.reason(record, counting=True)
        if not c.opened:
            assert all(held)
            monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
            held = stops.reason(record), stops.reason(record, counting=True)
        now = live_copies.verdict_now(c.project, db, store.metadata(c.project)[0], c.root.name, 1,
                                       stops=stops, body=json.dumps(record))
        with expectation():
            assert now.label != live_copies.PASS and all(held), (now.label, held)


@pytest.mark.parametrize("upgrade", [False, True])
def test_restart_with_a_waiting_default_photo(default_watch, monkeypatch, upgrade):
    c = default_watch
    shutdown = c.api.app.state.inspection_shutdown
    with monkeypatch.context() as patch:
        patch.setattr(watch, "admit_portion", lambda *a, **k: 0)
        c.begin()
        wait_for(lambda: (watch_journal.snapshot(c.root) or {}).get("queue"))
        shutdown.set()
        try:
            wait_for(lambda: c.root not in inspection._workers)
            assert not c.observed
            if upgrade:
                with closing(watch_journal.connect(c.root)) as intake, inspection.connection(c.root) as db:
                    for col in ("ticket", "unknown", "whole", "ends"):
                        intake.execute(f"alter table arrivals drop column {col}")
                    for col in ("given", "unknown"):
                        intake.execute(f"alter table intake drop column {col}")
                    intake.commit()
                    db.execute("update run set spec=json_remove(spec,'$.recordsPhotoDigests')")
                    db.commit()
        finally:
            shutdown.clear()
    c.api.get(c.url).raise_for_status()
    item, = c.rows(1)
    assert c.observed == [c.part]
    assert (item["verdict"], item.get("reason"), item["decision"]) == ("REVIEW", watch.NO_SIGNAL, None)
    wait_for(c.copies)
    assert c.copies() == {"재검": ["part.bmp"]}
    assert c.api.get(c.url).raise_for_status().json()["counts"].get("OK", 0) == 0


@finding("Z53 current uploads can look legacy while the decision ledger still has their judged digest")
@pytest.mark.parametrize("mode", ["upload", "folder"])
def test_z53_missing_mark_and_result_digest(site, mode):
    url, file, _ = site.start(mode)
    with inspection.connection(file.parent) as db:
        assert db.execute("select json_extract(spec,'$.recordsPhotoDigests') from run").fetchone()[0] == 1
        recorded = db.execute("select json_extract(result,'$.photoDigest') from photos").fetchone()[0]
        assert recorded == digest(file.read_bytes())
        db.execute("update run set spec=json_remove(spec,'$.recordsPhotoDigests')")
        db.execute("update photos set result=json_remove(result,'$.photoDigest')")
        db.commit()
    with decision_records.connection(file.parent.parent.parent) as db:
        assert db.execute("select json_extract(body,'$.photoHash') from mes.decisions").fetchone()[0] == recorded
    file.write_bytes(bitmap(120))
    image = site.api.get(url + "/photos/1/image")
    copied = site.api.post(url + "/copy", json={"folder": "out"})
    actual = [digest(p.read_bytes()) for p in site.out.rglob("*.bmp")]
    with expectation():
        assert (image.status_code, copied.status_code, actual) == (409, 409, [])


@finding("Z54 a failed result without its required digest still hands out replacement bytes")
def test_z54_no_digest_for_processing_error(site):
    url, file, _ = site.start("upload")
    with inspection.connection(file.parent) as db:
        assert db.execute("select json_extract(spec,'$.recordsPhotoDigests') from run").fetchone()[0] == 1
        db.execute("""update photos set result=json_set(json_remove(result,'$.photoDigest'),
                      '$.reason','processing_failed','$.processingError','processing_failed')""")
        db.commit()
    file.write_bytes(bitmap(120))
    image = site.api.get(url + "/photos/1/image")
    copied = site.api.post(url + "/copy", json={"folder": "out"})
    actual = [digest(p.read_bytes()) for p in site.out.rglob("*.bmp")]
    with expectation():
        assert (image.status_code, copied.status_code, actual) == (409, 409, [])


@finding("Z55 promotion uses current bytes or one of two inconsistent digests")
@pytest.mark.parametrize("conflict", [False, True])
def test_z55_pass_move_does_not_share_the_refusal(camera, tmp_path, monkeypatch, conflict):
    c = camera
    admit(c)
    b = bitmap(2)
    result = dict(verdict="REVIEW")
    if conflict:
        result["photoDigest"] = digest(bitmap(1))
    c.db.execute("update photos set result=?", (json.dumps(result),))
    c.db.execute("update snapshots set digest=?", (digest(b) if conflict else None,))
    c.db.commit()
    (c.root / "1").write_bytes(b)
    assert read(c.root) == (409, "photo_changed")
    with pytest.raises(ApiV2Error) as refused:
        image_cache.judged_bytes(c.root, 1)
    assert (refused.value.status, refused.value.code) == (409, "photo_changed")
    (tmp_path / "review").mkdir()
    (tmp_path / "review" / "copy.bmp").write_bytes(b)
    monkeypatch.setattr(inspection, "home", lambda _: c.root.parent)
    fd = os.open(tmp_path, os.O_DIRECTORY)
    try:
        refusal = live_copies._unfit({}, dict(run=c.root.name, pid=1), fd, "review", "copy.bmp")
    finally:
        os.close(fd)
    with expectation():
        assert refusal is not None


@finding("Z56 a stale twin ends an overdue wait before the worker records it")
def test_z56_twin_gives_up_a_wait_between_notice_checks(camera):
    c = camera
    admit(c)
    (c.root / "1").write_bytes(bitmap(2))
    c.path.with_name("b.bmp").write_bytes(bitmap(1))
    c.scan(293)
    c.scan(6)
    assert c.take() == 1
    state = c.progress()
    assert state["lost"] == 1 and state["unjudged"] == 1
    assert not state["behind"]
    with expectation():
        assert state["lateSeconds"] and state["lateSeconds"] >= 305


@finding("Z57 intake restored before first sight counts the same arrival twice")
def test_z57_camera_still_has_the_one_handed_over_since_intake_backup(camera):
    c = camera
    with closing(sqlite3.connect(":memory:")) as before:
        c.j.backup(before)
        admit(c)
        before.backup(c.j)
    c.reopen()
    assert c.progress()["seen"] == 1
    c.scan(1)
    c.scan(6)
    c.take()
    assert c.db.execute("select count(*) from photos").fetchone()[0] == 1
    state = c.progress()
    with expectation():
        assert (state["seen"], watch.duplicate_frames(c.db)["skipped"]) == (1, 0)


@finding("Z58 a growing file can lose its age at every long look")
def test_z58_emptied_between_long_looks(camera):
    c = camera
    c.path.write_bytes(bitmap(1)[:60])
    stamp = c.path.stat().st_mtime_ns
    c.scan()
    for i in range(1, 53):
        c.path.write_bytes(b"" if i % 2 else bitmap(1)[:60 + i])
        os.utime(c.path, ns=(stamp, stamp + i * 6 * 10**9))
        c.scan(6)
    state = c.progress()
    assert c.now == 10312 and state["unsecured"] == 1
    with expectation():
        assert (state["seen"], state["lost"], state["behind"]) == (1, 0, True)


@finding("Z59 the explanation checks a later read instead of the bytes supplied to the drawing")
def test_z59_map_source_must_be_the_judged_photo(site, monkeypatch):
    """The map model and visibility checks stand in. The image, digest and pixel comparisons are real."""
    from types import SimpleNamespace
    from backend.api.v2 import explanation_access, explanations

    _, file, _ = site.start("upload")
    root, judged, other = file.parent, file.read_bytes(), bitmap(180)
    assert judged == site.judged[0] and digest(judged) != digest(other)
    with inspection.connection(root) as db:
        assert photo_tiles.recorded_digest(root, 1, db) == digest(judged)
        db.execute("""update photos set result=json_set(result,'$.prediction','good')""")
        db.execute("""update evidence set details=json_set(details,'$.mapModel','stand-in',
                   '$.photoContent',?,'$.pixels',?)""", (digest(judged), explanation_access.picture(judged)))
        db.commit()
        assert inspection.carry.read(db, 1)["photoContent"] == digest(judged)
    project = dict(task="classification")
    request = SimpleNamespace(state=SimpleNamespace())
    metadata = store.metadata
    monkeypatch.setattr(store, "metadata", lambda owner: ({}, None) if owner is project else metadata(owner))
    monkeypatch.setattr(inspection, "receipt", lambda *a, **kw: root)
    monkeypatch.setattr(inspection, "registered_job", lambda *a: {})
    monkeypatch.setattr(explanations, "_ready", lambda *a: None)
    monkeypatch.setattr(explanations, "_load", lambda *a: object())
    monkeypatch.setattr(explanation_access, "unsettled", lambda *a: False)
    monkeypatch.setattr(explanation_access, "awaiting_second", lambda *a: False)
    monkeypatch.setattr(explanation_access, "require_free", lambda *a, **kw: None)
    monkeypatch.setattr(explanation_access.model_binding, "matches", lambda *a: True)

    def source():
        _, data, _, _, check = explanations._inspection_source(project, root.name, 1, {}, request)
        check()
        check()
        return data

    assert source() == judged
    file.write_bytes(other)
    assert read(root) == (409, "photo_changed")
    original = explanations._read

    def back_after_first_read(path):
        data = original(path)
        if data == other:
            path.write_bytes(judged)
        return data

    monkeypatch.setattr(explanations, "_read", back_after_first_read)
    try:
        passed = source()
    except (explanations.Unavailable, ApiV2Error):
        passed = None
    with expectation():
        assert passed is None or digest(passed) == digest(judged)


@finding("Z60 missing evidence is reported as a change to an unchanged file")
def test_z60_missing_digest_is_not_evidence_that_the_file_changed(site):
    url, file, _ = site.start("upload")
    assert file.read_bytes() == site.judged[0]
    with inspection.connection(file.parent) as db:
        assert photo_tiles.recorded_digest(file.parent, 1, db) == digest(site.judged[0])
        db.execute("update photos set result=json_remove(result,'$.photoDigest')")
        db.commit()
    refused = site.api.post(url + "/copy", json={"folder": "out"})
    assert refused.status_code == 409 and not list(site.out.rglob("*.bmp"))
    assert file.read_bytes() == site.judged[0]
    message = refused.json()["message"]
    with expectation():
        assert "a.bmp" in message and "바뀌어" not in message and "확인할 수 없" in message
