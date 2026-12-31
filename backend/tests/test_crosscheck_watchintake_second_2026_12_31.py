"""A second look at folder intake, recovery and what actually leaves beside a verdict."""
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

from PIL import Image
import pytest

from backend.api.v2 import image_cache, inspection, photo_tiles, watch, watch_journal, watch_progress
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (shared server fixture)


def picture(value, size=8):
    out = io.BytesIO()
    Image.new("RGB", (size, size), (value, 7, 9)).save(out, "BMP")
    return out.getvalue()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def steady(c):
    """A clock that only runs forward, by what the case lets pass. Setting ``c.now`` back is somebody setting the clock."""
    last, passed = c.now, 0.

    def read():
        nonlocal last, passed
        last, passed = c.now, passed + max(0., c.now - last)
        return passed
    return read


@pytest.fixture
def camera(tmp_path, monkeypatch):
    root, folder = tmp_path / "run", tmp_path / "camera"
    root.mkdir()
    folder.mkdir()
    c = SimpleNamespace(root=root, path=folder / "a.bmp", now=10000., mode="settled")
    monkeypatch.setattr(watch, "time", SimpleNamespace(time=lambda: c.now))
    monkeypatch.setattr(watch, "monotonic", steady(c))   # both clocks stand still between two steps

    def reopen(first=False):
        if not first:
            c.j.close()
            c.db.close()
        c.db = sqlite3.connect(root / "run.sqlite")
        c.db.row_factory = sqlite3.Row
        if first:
            c.db.execute("create table photos(id integer primary key,name text,result text)")
            watch.initialize(c.db)
            watch.ensure_seen(c.db)
            watch._ensure_frames(c.db)
            watch._ensure_publications(c.db)
        c.j = watch_journal.open_for(root, c.db)
        watch.clean_spool(root, c.db, c.j)

    def scan(elapsed=0):
        c.now += elapsed
        fd = os.open(folder, os.O_DIRECTORY)
        try:
            options = watch.Watch(folder="input", publication=c.mode, quietSeconds=5).model_dump()
            watch.scan_folder(root, c.j, ".", options, {".bmp"}, 10**6, fd, None, 0, None, None, 0, lambda n: None)
        finally:
            os.close(fd)

    def progress(snap=None):
        return watch_progress.view(c.db, root, {}, snap or watch_journal.snapshot(root), running=True, now=c.now)

    c.scan, c.reopen, c.progress = scan, reopen, progress
    c.take = lambda: watch.admit_portion(root, c.db, c.j, 10**6, None, None, 8, None)
    reopen(True)
    try:
        yield c
    finally:
        c.j.close()
        c.db.close()


def refusal(call):
    try:
        call()
    except ApiV2Error as exc:
        return exc.status, exc.code
    return 200, None


def listed(c):
    c.path.write_bytes(picture(1))
    c.scan()
    c.scan(6)
    assert c.take() == 1
    item = dict(id=1, verdict="OK")
    c.db.execute("update photos set result=?", (json.dumps(item),))
    c.db.commit()
    photo_tiles.remember_predictions(c.root, c.db, c.db.execute("select * from photos").fetchall(), [item])
    return lambda: image_cache.judged(c.root, item, None)


def test_listed_file_changes(camera):
    read = listed(camera)
    (camera.root / "1").write_bytes(picture(2))
    assert refusal(read) == (409, "photo_changed")


def test_restore_into_open_database(camera):
    read = listed(camera)
    with closing(sqlite3.connect(":memory:")) as backup:
        camera.db.backup(backup)
        backup.execute("update snapshots set digest=?", (digest(picture(2)),))
        backup.commit()
        backup.backup(camera.db)
    assert refusal(read) == (409, "photo_changed")


@pytest.mark.parametrize("change", ["delete from snapshots", "update snapshots set digest=null"])
def test_missing_watch_evidence(camera, change):
    c = camera
    read = listed(c)
    c.db.execute(change)
    c.db.commit()
    item = dict(id=1, verdict="OK")
    photo_tiles.remember_predictions(c.root, c.db, c.db.execute("select * from photos").fetchall(), [item])
    (c.root / "1").write_bytes(picture(2))
    assert refusal(read) == (409, "photo_changed")


@pytest.fixture(params=["closed", "open"])
def default_watch(request, watching, monkeypatch, tmp_path):
    """A real watch, with passing model and evaluation doubles. Only the release switch varies."""
    from backend import release_gate
    from backend.api.v2 import designation

    if request.param == "open":
        request.getfixturevalue("opened_release")
    criterion = designation.pass_criterion

    def eligible(*args, **kwargs):
        return dict(criterion(*args, **kwargs), rule="stored_evaluation")

    monkeypatch.setattr(designation, "pass_criterion", eligible)
    api, base, project, _, _, copies = watching
    full = picture(90, 320)
    part = full[:65536] + bytes(len(full) - 131072) + full[-65536:]
    file = tmp_path / "in" / "part.bmp"
    file.write_bytes(part)
    observed = []
    predict = inspection.routes._predict

    def capture(request, project, model, data, name, **kwargs):
        observed.append(data)
        return predict(request, project, model, data, name, **kwargs)

    monkeypatch.setattr(inspection.routes, "_predict", capture)

    def begin():
        result = api.post(base + "/models/model/inspections/watch",
                          json=dict(folder="cam", quietSeconds=.1, copyTo="sorted")).raise_for_status().json()
        c.url = base + "/inspections/" + result["id"]
        c.root = inspection.home(project) / result["id"]

    def rows(count):
        def read():
            response = api.get(c.url + "/photos")
            if response.status_code == 503:
                return None
            items = response.raise_for_status().json()["items"]
            judged = [item for item in items if not item.get("processingError")]
            return items if len(observed) >= count and len(judged) >= count else None
        return until(read)

    c = SimpleNamespace(file=file, part=part, full=full, api=api, project=project, begin=begin, rows=rows,
                        observed=observed, copies=copies, opened=release_gate.automatic_pass())
    return c


def assert_held(c, count):
    items = c.rows(count)
    assert len(c.observed) == count
    actual = [(i["verdict"], i.get("reason"), i["decision"]) for i in items if not i.get("processingError")]
    assert actual == [("REVIEW", "no_completion_signal", None)] * count
    assert c.api.get(c.url).raise_for_status().json()["counts"].get("OK", 0) == 0
    until(lambda: sum(map(len, c.copies().values())) >= count)
    assert c.copies() == {"재검": ["part.bmp"] * count}


def test_head_and_tail_with_empty_middle(default_watch):
    c = default_watch
    c.begin()
    c.rows(1)
    assert c.observed == [c.part]
    assert_held(c, 1)


def previous_release(c):
    c.j.execute("drop table watch_kept")
    for table, names in (("arrivals", ("ticket", "whole", "ends", "unknown")), ("intake", ("given", "unknown"))):
        for name in names:
            c.j.execute(f"alter table {table} drop column {name}")
    c.j.commit()


@pytest.mark.parametrize("queued", [False, True])
def test_upgrade_and_reopen(camera, queued):
    c = camera
    c.mode = "marker"
    c.path.write_bytes(picture(3))
    c.path.with_suffix(".bmp.ready").touch()
    c.scan()
    if queued:
        c.scan(6)
    previous_release(c)
    c.path.unlink()
    c.reopen()
    c.scan(7)
    assert c.take() == 1
    watch_progress.finished(c.db, 10000., 10301.)
    c.db.commit()
    c.reopen()
    assert c.take() == 0
    p = c.progress()
    assert (p["seen"], p["unjudged"], p["lost"], p["lateSeconds"]) == (1, 1, 0, 301)
    assert (c.root / "1").read_bytes() == picture(3)


def test_upgrade_during_handoff(camera):
    c = camera
    c.path.write_bytes(picture(4))
    c.scan()
    previous_release(c)
    c.reopen()
    snap = watch_journal.snapshot(c.root)
    c.scan(6)
    if c.take() != 1:
        pytest.fail("no handoff")
    p = c.progress(snap)
    assert p["seen"] == p["unsecured"] + p["unjudged"] == 1, p


def test_older_run_without_camera_file(camera):
    c = camera
    with closing(sqlite3.connect(":memory:")) as backup:
        c.db.backup(backup)
        c.path.write_bytes(picture(5))
        c.scan()
        c.scan(6)
        if c.take() != 1:
            pytest.fail("no handoff")
        c.path.unlink()
        backup.backup(c.db)
    c.reopen()
    c.scan(6)
    c.take()
    p = c.progress()
    assert p["seen"] == p["lost"] + p["unjudged"] == 1, p


def test_renamed_each_look(camera):
    c = camera
    c.path.write_bytes(picture(6))
    c.scan()
    for i in range(76):
        c.path = c.path.rename(c.path.with_name(f"p{i}.bmp"))
        c.scan(4)
    p = c.progress()
    assert p["seen"] == p["unsecured"] == 1 and p["behind"], p


def test_stop_after_comparison(camera, monkeypatch):
    c = camera
    listed(c)
    stamp = c.path.stat().st_mtime_ns
    c.path.write_bytes(picture(2))
    os.utime(c.path, ns=(stamp, stamp))
    compare = watch.digest_now

    class Stop(BaseException):
        pass

    def cut(*args, **kwargs):
        if compare(*args, **kwargs) == digest(picture(2)):
            raise Stop
        pytest.fail("did not read the replacement")

    with monkeypatch.context() as patch:
        patch.setattr(watch, "digest_now", cut)
        with pytest.raises(Stop):
            c.scan(1)
    c.path.unlink()
    c.reopen()
    c.scan(6)
    c.take()
    p = c.progress()
    assert (p["seen"], p["lost"]) == (2, 1), p


def test_close_error_with_source_gone(camera, monkeypatch):
    c = camera
    c.path.write_bytes(picture(7))
    c.scan()
    write = Path.write_bytes

    def fail_close(path, data):
        write(path, data)
        c.path.unlink()
        raise OSError("close")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", fail_close)
        with pytest.raises(OSError):
            c.scan(6)
    c.reopen()
    c.scan(6)
    c.take()
    assert [row[0] for row in c.db.execute("select digest from snapshots")] == [digest(picture(7))]


def test_snapshot_between_migration_commits(camera):
    c = camera
    previous_release(c)
    watch._ensure_publications(c.j)
    assert watch_journal.snapshot(c.root)["seen"] == 0


def until(call):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        if result := call():
            return result
        time.sleep(.1)
    pytest.fail("the requested state was never reached")


@pytest.fixture
def site(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import designation, drift_watch, photo_pages, routes, store

    inbox, out = tmp_path / "share/input", tmp_path / "share/output"
    inbox.mkdir(parents=True)
    out.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {"out": str(out)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox.parent))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state/user"))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    monkeypatch.setattr(inspection, "Detector", lambda *a: object())
    judged = []

    def predict(request, project, model, data, name, **kw):
        judged.append(data)
        return dict(verdict="REVIEW", reason="low_confidence", confidence=.5, boxes=[])

    monkeypatch.setattr(routes, "_predict", predict)
    projects = tmp_path / "state/projects"
    app = create_app(project_dir=str(projects))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = api.post("/api/v2/projects", json={"name": "검사", "task": "detection"}).raise_for_status().json()["id"]
        project = _load_project_unfenced(next(projects.glob(f"*-{pid}")))
        with store.transaction(project) as state:
            store.add_job(state, "test", "training", last_state="done")
        designation.migrate(project)
        with photo_pages.connection(project) as db:
            meta, _ = photo_pages.metadata(db)
            meta["activeModelId"] = "test"
            meta[drift_watch.REFERENCE] = dict(modelId="test", builtAt="2026-01-01T00:00:00+00:00",
                                               calls=dict(m=30, review=0, reject=0))
            meta[designation.HISTORY] = [dict(id="test", at="2026-12-08T00:00:00+00:00", actor="test",
                                              origin="designation", modelId="test")]
            db.execute("update meta set body=? where id=1", (json.dumps(meta),))
        base = f"/api/v2/projects/{pid}"

        def start(mode, live=False):
            source = picture(10)
            url = base + "/models/test/inspections/" + mode
            if mode == "upload":
                answer = api.post(url, files={"files": ("a.bmp", picture(10), "image/bmp")})
            else:
                (inbox / "a.bmp").write_bytes(source)
                options = {"folder": "cam"}
                if mode == "watch":
                    options.update(quietSeconds=.1)
                if live:
                    options.update(copyTo="out")
                answer = api.post(url, json=options)
            run = answer.raise_for_status().json()["id"]
            path = base + "/inspections/" + run

            def ready():
                result = api.get(path)
                if result.status_code == 503:
                    return None
                status = result.raise_for_status().json()
                if status["processed"] and (mode == "watch" or status["state"] == "completed"):
                    return status

            status = until(ready)
            if judged != [source]:
                pytest.fail("expected the first bytes to have been scored once")
            return path, inspection.home(project) / run / "1", status

        yield SimpleNamespace(start=start, api=api, out=out, judged=judged, inbox=inbox)


def pictures(api, path):
    return [api.get(path + "/photos/1/" + part) for part in (
        "image", "view", "view/base.jpg", "view/0/0/0.jpg", "pixels/0/0.png")]


def test_all_watch_views_refuse(site):
    path, file, _ = site.start("watch")
    site.api.get(path + "/photos").raise_for_status()
    assert all(row.status_code == 200 for row in pictures(site.api, path))
    file.write_bytes(picture(20))
    for row in pictures(site.api, path):
        assert row.status_code == 409 and row.json()["code"] == "photo_changed"


@pytest.mark.parametrize("mode", ["upload", "folder"])
def test_batch_views(site, mode):
    path, file, _ = site.start(mode)
    file.write_bytes(picture(20))
    rows = pictures(site.api, path)
    assert [r.status_code for r in rows] == [409] * 5
    assert all(r.json()["code"] == "photo_changed" for r in rows)


@pytest.mark.parametrize("mode,live", [
    ("watch", True),
    ("watch", False),
    ("upload", False),
    ("folder", False),
])
def test_only_judged_bytes_in_pass(site, mode, live, monkeypatch):
    from backend.api.v2 import shown

    # Delay the live delivery until after a human confirmation, as if the output just became available.
    delivery = inspection.copy_watch_results
    release, refused = [], []

    def later(*args, **kwargs):
        if release:
            try:
                return delivery(*args, **kwargs)
            except ApiV2Error as exc:
                if (exc.status, exc.code) == (409, "photo_changed"):
                    refused.append(True)
                raise

    if live:
        monkeypatch.setattr(inspection, "copy_watch_results", later)
    api = site.api
    path, file, status = site.start(mode, live)
    api.get(path + "/photos/1/image").raise_for_status()
    time.sleep(shown.MIN_SHOWN + .1)
    api.post(path + "/photos/1/decision", json=dict(
        decision="OK", policyRevision=status["policyRevision"], revision=0, visibleMs=700)).raise_for_status()
    if api.get(path).raise_for_status().json()["counts"].get("OK") != 1:
        pytest.fail("expected a confirmed pass before replacing the file")
    file.write_bytes(picture(20))
    if live:
        release.append(True)
        until(lambda: refused or list(site.out.rglob("*.bmp")))
    else:
        if mode == "watch":
            api.post(path + "/cancel").raise_for_status()
            until(lambda: api.get(path).json()["state"] == "aborted")
        answer = api.post(path + "/copy", json={"folder": "out"})
        if answer.status_code == 409 and answer.json()["code"] == "photo_changed":
            return
        if not answer.is_success:
            pytest.fail(answer.text)
    sent = [(p.parent.name, digest(p.read_bytes())) for p in site.out.rglob("*.bmp")]
    assert (refused and not sent) or sent == [("합격", digest(picture(10)))], sent


def test_rehearsal_requires_ledger(camera, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts/acceptance"))
    from watch_rehearsal import Rehearsal, verdict

    c = camera
    listed(c)
    value = digest(picture(1))
    sample = dict(at=9, oldestWaitingAt=None, unjudged=0, unsecured=0, behind=False, finishedPerMinute=None)
    plant = SimpleNamespace(homes=lambda: [c.root], runs=["run"], sent=[{value: 1}], secured=[{value: 2}],
                            progress=[[sample]], stopped=10, replaced=[0],
                            call=lambda *_: {"replacedPhotos": {"count": 0}})
    result = Rehearsal.result(plant)
    assert verdict(result) != 0, result


def test_miss_report_thumbnail(camera):
    from backend.api.v2 import report_tables

    c = camera
    listed(c)
    c.db.execute("alter table photos add column decision text")
    c.db.execute("update photos set decision='NG'")
    c.db.commit()
    path = c.root / "1"
    previous = report_tables.thumb(path, c.root)
    path.write_bytes(picture(220))
    assert report_tables.thumb(path, c.root) in (None, previous)


def test_empty_kept_after_manual_retrieval(camera):
    c = camera
    folder = c.root / watch.SPOOL
    folder.mkdir()
    only = folder / "unclaimed"
    only.write_bytes(picture(3))
    c.reopen()
    if c.progress()["keptCopies"] != 1:
        pytest.fail("the copy was never counted")
    only.unlink()
    folder.rmdir()
    c.reopen()
    assert c.progress()["keptCopies"] == 0


def test_watch_status_busy_then_available(site, monkeypatch):
    path, _, _ = site.start("watch")

    def busy(root):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(watch_journal, "snapshot", busy)
        response = site.api.get(path)
        assert response.status_code == 503 and response.json()["code"] == "record_file_in_use"
        assert response.headers["Retry-After"] == "5"
    assert site.api.get(path).raise_for_status().json()["processed"] == 1


def test_while_middle_is_still_empty(default_watch):
    c = default_watch
    c.begin()
    c.rows(1)
    assert c.observed == [c.part]
    until(lambda: bool(c.copies()))
    c.file.write_bytes(c.full)
    c.rows(2)
    assert c.observed == [c.part, c.full]
    assert_held(c, 2)


def test_head_and_tail_completed_before_quiet(default_watch, monkeypatch):
    c = default_watch
    scan, completed = watch.scan_folder, []

    def finish_after_first_look(*args, **kwargs):
        result = scan(*args, **kwargs)
        if not completed and args[1].execute("select 1 from arrivals where done=0").fetchone():
            completed.append(c.file.read_bytes())
            c.file.write_bytes(c.full)
        return result

    monkeypatch.setattr(watch, "scan_folder", finish_after_first_look)
    c.begin()
    c.rows(1)
    assert completed == [c.part] and c.observed == [c.full]
    assert_held(c, 1)


def test_ticket_floor_after_restoring_earlier_counter(camera):
    c = camera
    listed(c)
    c.j.execute("update intake set given=0")
    c.j.commit()
    c.reopen()
    assert c.progress()["seen"] == 1
    assert watch_journal.snapshot(c.root)["given"] == 1
    c.path.with_name("b.bmp").write_bytes(picture(2))
    c.scan(1)
    c.scan(6)
    assert c.take() == 1
    assert c.progress()["seen"] == 2


def test_older_intake_before_queue(camera):
    c = camera
    c.path.write_bytes(picture(3))
    c.scan()
    with closing(sqlite3.connect(":memory:")) as backup:
        c.j.backup(backup)
        c.scan(6)
        if c.take() != 1:
            pytest.fail("no handoff")
        backup.backup(c.j)
    c.reopen()
    c.scan(6)
    c.take()
    p = c.progress()
    assert (p["seen"], p["unjudged"], p["lost"]) == (1, 1, 0), p


def test_clock_back_with_worker_in_prediction(camera):
    c = camera
    c.path.write_bytes(picture(8))
    c.scan()
    c.scan(6)
    if c.take() != 1:
        pytest.fail("expected a pending inspection photo")
    # Only the helper scans while the worker waits on the model. It cannot write run.sqlite.
    c.scan(-3600)
    c.scan(301)
    p = c.progress()
    assert p["unjudged"] == 1 and p["behind"], p


def test_manual_stop_before_next_notice(camera, monkeypatch):
    from backend.api.v2 import operations_status

    c = camera
    project = dict(id="p")
    c.db.execute("create table run(spec text)")
    c.db.execute("insert into run values(?)", (json.dumps(dict(watch=dict(folder="cam"), modelId="m")),))
    watch_progress.finished(c.db, c.now, c.now + 301)
    c.db.commit()
    monkeypatch.setattr(inspection, "registered_job", lambda *_: dict(state="aborted"))
    source = operations_status._watch_source(project, c.root, "m", 3600, c.now + 304)
    notices, _ = operations_status.behind_notices(project, dict(watches=[source] if source else []), c.now + 304)
    assert ("watch_behind", c.root.name) in notices


def test_interrupted_partial_is_kept_but_never_inferred(camera, monkeypatch):
    c = camera
    c.path.write_bytes(picture(9))
    c.scan()
    write = Path.write_bytes

    class Interrupted(BaseException):
        pass

    def cut(path, data):
        write(path, data[:20])
        raise Interrupted

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", cut)
        with pytest.raises(Interrupted):
            c.scan(6)
    c.path.unlink()
    c.reopen()
    c.scan(6)
    c.take()
    p = c.progress()
    assert (p["lost"], p["keptCopies"], p["unjudged"]) == (1, 1, 0)
    assert not c.db.execute("select 1 from photos where result is null").fetchone()
    assert [p.read_bytes() for p in (c.root / watch.SPOOL).iterdir()] == [picture(9)[:20]]


def test_clock_forward_warns_early(camera):
    c = camera
    c.path.write_bytes(picture(9))
    c.scan()
    c.now += 3600
    assert c.progress()["behind"]


def test_restore_by_file_replacement_changes_cache_key(camera):
    c = camera
    read = listed(c)
    other = c.root / "earlier.sqlite"
    with closing(sqlite3.connect(other)) as db:
        c.db.backup(db)
        db.execute("update snapshots set digest=?", (digest(picture(2)),))
        db.commit()
    c.db.close()
    other.replace(c.root / "run.sqlite")
    assert refusal(read) == (409, "photo_changed")
