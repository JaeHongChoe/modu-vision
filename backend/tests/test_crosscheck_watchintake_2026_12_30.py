"""Independent interleavings at the folder, journal, inspection and notice boundaries."""
from contextlib import closing
import errno
import hashlib
import io
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from PIL import Image
import pytest

from backend.api.v2 import watch, watch_journal, watch_progress


def picture(i):
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (i % 256, i // 256, 17)).save(out, "BMP")
    return out.getvalue()


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def intake(tmp_path, monkeypatch):
    root, folder = tmp_path / "inspection", tmp_path / "camera"
    root.mkdir()
    folder.mkdir()
    case = SimpleNamespace(root=root, folder=folder, now=10000., mode="settled", pace=watch_progress.Pace())
    monkeypatch.setattr(watch, "time", SimpleNamespace(time=lambda: case.now))

    def start(initial=False):
        case.db = db = sqlite3.connect(root / "run.sqlite")
        db.row_factory = sqlite3.Row
        if initial:
            db.execute("create table photos(id integer primary key,name text,result text)")
            watch.initialize(db)
            watch.ensure_seen(db)
            watch._ensure_frames(db)
            watch._ensure_publications(db)
        case.j = watch_journal.open_for(root, db)

    def stop():
        case.j.close()
        case.db.close()

    def restart():
        stop()
        start()
        watch.clean_spool(root, case.db, case.j)

    def scan(after=0, journal=None):
        case.now += after
        options = watch.Watch(folder="input", publication=case.mode, quietSeconds=5).model_dump()
        descriptor = os.open(folder, os.O_DIRECTORY)
        try:
            watch.scan_folder(root, journal or case.j, ".", options, {".bmp"}, 10000, descriptor,
                              None, 0, None, None, 0, case.pace.came)
        finally:
            os.close(descriptor)

    def take():
        return watch.admit_portion(root, case.db, case.j, 10000, None, None, 8, None)

    def progress(snapshot=None, running=True):
        return watch_progress.view(case.db, root, {}, snapshot or watch_journal.snapshot(root),
                                   running=running, now=case.now)

    start(True)
    case.scan, case.take, case.restart, case.progress = scan, take, restart, progress
    case.path = folder / "part.bmp"
    try:
        yield case
    finally:
        stop()


@pytest.mark.parametrize("elapsed", [1, 10])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z1 two observed complete images collapse into one")
def test_same_size_in_place_overwrite(intake, elapsed):
    c = intake
    c.path.write_bytes(picture(1))
    os.utime(c.path, (500, 500))
    c.scan()
    c.path.write_bytes(picture(2))
    os.utime(c.path, (501, 501))  # camera timestamps differ by less than the quiet period
    c.scan(elapsed)
    c.scan(6)
    c.take()
    if digest(picture(2)) not in [r[0] for r in c.db.execute("select digest from snapshots")]:
        pytest.fail("the replacement was not admitted")
    p = c.progress()
    assert (p["seen"], p["lost"]) == (2, 1)


def test_new_look_during_cleanup(intake, monkeypatch):
    c = intake
    c.path.write_bytes(picture(3))
    c.scan()
    spool = c.root / watch.SPOOL
    spool.mkdir(exist_ok=True)
    original = Path.iterdir

    def list_after_look(path):
        if path == spool:
            with closing(watch_journal.connect(c.root)) as other:
                c.scan(6, other)
            c.path.unlink()
        return original(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", list_after_look)
        watch.clean_spool(c.root, c.db, c.j)
    c.take()
    c.now += 61
    c.take()
    assert [r[0] for r in c.db.execute("select digest from snapshots")] == [digest(picture(3))]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z3 wall clock rollback stalls intake without warning")
def test_clock_back_after_observation(intake):
    c = intake
    c.path.write_bytes(picture(4))
    c.scan()
    c.scan(-3600)
    c.scan(301)
    p = c.progress()
    assert (p["unsecured"], p["unjudged"], p["behind"]) == (0, 1, True)


@pytest.mark.parametrize("before_drop", [False, True])
def test_restart_each_side_of_handoff_with_a_duplicate(intake, monkeypatch, before_drop):
    c = intake
    c.path.write_bytes(picture(5))
    (c.folder / "other.bmp").write_bytes(picture(5))
    c.scan()
    c.restart()
    c.scan(6)
    c.path.unlink()
    (c.folder / "other.bmp").unlink()
    c.restart()
    original = watch._drop

    def interrupt(queue, row, commit=True):
        if not before_drop:
            original(queue, row, commit)
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(watch, "_drop", interrupt)
        with pytest.raises(InterruptedError):
            c.take()
    c.restart()
    c.take()
    c.restart()
    assert c.take() == 0
    assert (c.root / "1").read_bytes() == picture(5)
    assert c.db.execute("select count(*) from snapshots").fetchone()[0] == 1
    assert watch.duplicate_frames(c.db)["skipped"] == 1
    assert c.progress()["seen"] == 2


def test_full_disk_before_run_commit_keeps_the_only_copy(intake, monkeypatch):
    c = intake
    c.path.write_bytes(picture(6))
    c.scan()
    c.scan(6)
    c.path.unlink()
    original = Path.write_bytes

    def short_write(path, data):
        original(path, data[:30])
        raise OSError(errno.ENOSPC, "disk full")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", short_write)
        with pytest.raises(OSError, match="disk full"):
            c.take()
    c.restart()
    assert c.take() == 1
    assert (c.root / "1").read_bytes() == picture(6)


def test_burst_keeps_every_distinct_digest(intake):
    c = intake
    sent = set()
    for i in range(3000):
        data = picture(i)
        sent.add(digest(data))
        (c.folder / f"{i}.bmp").write_bytes(data)
    c.scan()
    c.scan(6)
    c.restart()
    queue = c.j.execute("select digest,spool from watch_superseded").fetchall()
    assert len(queue) == len(sent) == 3000
    assert {r[0] for r in queue} == {digest((c.root / watch.SPOOL / r[1]).read_bytes()) for r in queue} == sent
    assert c.progress()["unjudged"] == 3000


@pytest.mark.parametrize("seen_before", [True, False])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z4 mixed intake and inspection snapshots")
def test_read_straddles_admission(intake, seen_before):
    c = intake
    c.path.write_bytes(picture(7))
    if seen_before:
        c.scan()
    earlier = watch_journal.snapshot(c.root)
    if not seen_before:
        c.scan()
    c.scan(6)
    c.take()
    p = c.progress(earlier)
    assert p["seen"] == p["unsecured"] + p["unjudged"]


def test_read_straddles_keyed_handoff(intake):
    c = intake
    c.path.write_bytes(picture(8))
    c.scan()
    c.scan(6)
    earlier = watch_journal.snapshot(c.root)
    c.take()
    p = c.progress(earlier)
    assert p["seen"] == p["unjudged"] == 1


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z5 secured but no age or warning after marker withdrawal")
def test_withdrawn_marker(intake):
    c = intake
    c.mode = "marker"
    c.path.write_bytes(picture(9))
    marker = c.folder / "part.bmp.ready"
    marker.touch()
    c.scan()
    marker.unlink()
    c.scan(301)
    snap = watch_journal.snapshot(c.root)
    p = c.progress(snap)
    assert snap["marker"] == 1 and watch.queue_length(c.db, snap) == 0
    assert not p["unjudged"] or (p["oldestWaitingAt"] and p["behind"])


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z6 rename counted twice in the receipt rate")
def test_rename_rate(intake):
    c = intake
    c.path.write_bytes(picture(10))
    c.scan()
    c.path.rename(c.folder / "next.bmp")
    c.scan(1)
    c.pace.began -= 60
    assert c.progress()["seen"] == 1
    assert c.pace.rates()[0] == pytest.approx(1, abs=.1)


def test_spool_replaced_before_handoff(intake):
    c = intake
    c.path.write_bytes(picture(11))
    c.scan()
    c.scan(6)
    spool, = c.j.execute("select spool from watch_superseded").fetchone()
    (c.root / watch.SPOOL / spool).write_bytes(picture(12))
    c.take()
    assert c.progress()["lost"] == 1
    assert c.db.execute("select json_extract(result,'$.verdict') from photos").fetchone()[0] == "REVIEW"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z8 run writer held across inspection file write")
def test_run_writer_during_copy(intake, monkeypatch):
    c = intake
    c.path.write_bytes(picture(13))
    c.scan()
    c.scan(6)
    original, blocked = Path.write_bytes, []

    def writing(path, data):
        with closing(sqlite3.connect(c.root / "run.sqlite", timeout=0)) as other:
            try:
                other.execute("begin immediate")
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc):
                    raise
                blocked.append(path.name)
        return original(path, data)

    monkeypatch.setattr(Path, "write_bytes", writing)
    c.take()
    assert not blocked


@pytest.fixture
def worker(tmp_path, monkeypatch, request):
    import json
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import designation, drift_watch, inspection, photo_pages, routes

    folder = tmp_path / "share" / "input"
    folder.mkdir(parents=True)
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(folder)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder.parent))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state" / "user"))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection, "Detector", lambda *a: object())
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    judged = []

    def predict(request, project, model, data, name, **kwargs):
        judged.append(digest(data))
        return dict(verdict="REVIEW", reason="low_confidence", confidence=.5, boxes=[])

    monkeypatch.setattr(routes, "_predict", predict)
    projects = tmp_path / "state" / "projects"
    app = create_app(project_dir=str(projects))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = api.post("/api/v2/projects", json={"name": "검사", "task": "detection"}).raise_for_status().json()["id"]
        project = _load_project_unfenced(next(projects.glob(f"*-{pid}")))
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
        run = api.post(base + "/models/test/inspections/watch",
                       json={"folder": "cam", "quietSeconds": getattr(request, "param", .1)}).raise_for_status().json()["id"]
        yield SimpleNamespace(api=api, project=project, folder=folder, judged=judged, root=inspection.home(project) / run,
                              url=base + "/inspections/" + run, base=base)


def records(worker, count):
    import json
    import time
    from backend.api.v2 import decision_records, store
    end = time.monotonic() + 40
    while time.monotonic() < end:
        with decision_records.connection(store.v2_dir(worker.project)) as db:
            rows = [json.loads(raw) for raw, in db.execute("select body from mes.decisions")]
        if len(rows) >= count:
            return rows
        time.sleep(.1)
    pytest.fail("the worker did not record the photos")


def test_inspection_file_replaced(worker, monkeypatch):
    original = watch.admit_portion
    first, other = picture(14), picture(15)
    swapped = []

    def swap(root, *args, **kwargs):
        n = original(root, *args, **kwargs)
        if n and not swapped:
            swapped.append((root / "1").read_bytes())
            (root / "1").write_bytes(other)
        return n

    monkeypatch.setattr(watch, "admit_portion", swap)
    (worker.folder / "one.bmp").write_bytes(first)
    initial = records(worker, 1)[0]
    (worker.folder / "another.bmp").write_bytes(first)
    both = records(worker, 2)
    if swapped != [first]:
        pytest.fail("did not intercept the secured photo")
    assert digest(other) not in worker.judged and initial.get("photoHash") != digest(other), (
        worker.judged, [(r.get("photoHash"), r.get("verdict")) for r in both])


@pytest.mark.parametrize("cut", ["before_commit", "after_commit"])
def test_retry_across_verdict_commit(worker, monkeypatch, cut):
    from backend.api.v2 import carried, unstarted
    module, name = (carried, "first_record") if cut == "before_commit" else (unstarted, "stored")
    original, hit = getattr(module, name), []

    def interrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        if worker.judged and not hit:
            hit.append(True)
            raise sqlite3.OperationalError("database is locked")
        return result

    monkeypatch.setattr(module, name, interrupt)
    photo = picture(16)
    (worker.folder / "one.bmp").write_bytes(photo)
    records(worker, 1)
    (worker.folder / "two.bmp").write_bytes(picture(17))
    rows = records(worker, 2)
    assert hit and len(rows) == 2
    assert sorted(r["photoHash"] for r in rows) == sorted([digest(photo), digest(picture(17))])
    assert worker.judged.count(digest(photo)) == (2 if cut == "before_commit" else 1)


def notices(c, state="running"):
    from backend.api.v2 import operations_status
    row = dict(id="run", modelId="model", state=state, watchProgress=c.progress(running=state == "running"))
    return operations_status.behind_notices(dict(id="project"), dict(watches=[row]), c.now)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z9 growing file loses its first observation time")
def test_growing_age(intake):
    c = intake
    for i in range(77):
        c.path.write_bytes(picture(18)[:50 + i])
        os.utime(c.path, (500 + 4 * i,) * 2)
        c.scan(4 if i else 0)
    p = c.progress()
    assert p["unsecured"] == 1 and p["behind"] and notices(c)[0], p


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z10 equality ends a delay too early")
def test_half_is_not_below(intake):
    c = intake
    c.path.write_bytes(picture(19))
    c.scan()
    c.now += 150
    assert ("watch_behind", "run") in notices(c)[1]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z11 a delay starting and ending between polls leaves no notice")
def test_between_checks(intake):
    c = intake
    c.path.write_bytes(picture(20))
    c.scan()
    c.scan(6)
    c.take()
    c.now += 293
    earlier = notices(c)[0]
    c.now += 3
    if not c.progress()["behind"]:
        pytest.fail("expected an overdue photo before the verdict")
    c.db.execute("update photos set result=?", ('{"verdict":"REVIEW"}',))
    c.db.commit()
    c.now += 2
    assert earlier or notices(c)[0]


def test_pause_then_first_photo_and_public_fields(intake):
    from backend.api.v2 import notice_body
    c = intake
    c.path.write_bytes(picture(21))
    c.scan(3600)
    c.now += 300
    assert not notices(c)[0]
    c.now += 1
    assert not notices(c, "paused")[0] and not notices(c, "stopped")[0]
    active, _ = notices(c)
    _, body = active["watch_behind", "run"]
    assert body["waiting"] == 1 and body["limitSeconds"] == 300
    assert set(notice_body.alert(body)) == {"type", "time", "project", "message", "inputType", "inputId",
                                           "modelId", "oldestWaitingAt", "waiting", "lost", "limitSeconds"}
    assert c.path.name not in str(body) and str(c.folder) not in str(body)


def wait_for(predicate):
    import time
    end = time.monotonic() + 40
    while time.monotonic() < end:
        if value := predicate():
            return value
        time.sleep(.05)
    pytest.fail("worker did not reach the requested interleaving")


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z12 error predating a pause stops a repaired watch")
def test_pause_repair_resume_during_prediction(worker, monkeypatch):
    import threading
    from backend.api.v2 import routes, watch_looks
    entered, release = threading.Event(), threading.Event()
    predict, look = routes._predict, watch_looks.Looks._look
    scanners = []

    def delayed(*args, **kwargs):
        entered.set()
        release.wait(60)
        return predict(*args, **kwargs)

    def observe(self, journal):
        scanners.append(self)
        return look(self, journal)

    monkeypatch.setattr(routes, "_predict", delayed)
    monkeypatch.setattr(watch_looks.Looks, "_look", observe)
    try:
        (worker.folder / "first.bmp").write_bytes(picture(22))
        wait_for(entered.is_set)
        away = worker.folder.with_name("away")
        worker.folder.rename(away)
        worker.folder.mkdir()
        wait_for(lambda: scanners and scanners[-1].failure)
        worker.api.post(worker.url + "/watch/pause").raise_for_status()
        worker.folder.rmdir()
        away.rename(worker.folder)
        worker.api.post(worker.url + "/watch/resume").raise_for_status()
    finally:
        release.set()
    (worker.folder / "next.bmp").write_bytes(picture(23))

    def settled():
        status = worker.api.get(worker.url).raise_for_status().json()
        return status if status["state"] == "failed" or len(worker.judged) >= 2 else None

    result = wait_for(settled)
    assert result["state"] == "running", result.get("stopReason")


@pytest.mark.parametrize("worker", [60], indirect=True)
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z13 stopped watch disappears from the operations progress total")
def test_stopped_progress_filter(worker):
    """Match a real stopped response to the card's source guard. This is not a browser test."""
    def status():
        return worker.api.get(worker.url).raise_for_status().json()

    (worker.folder / "waiting.bmp").write_bytes(picture(24))
    wait_for(lambda: status()["watchProgress"]["unsecured"] == 1)
    worker.folder.rename(worker.folder.with_name("away"))
    wait_for(lambda: status()["state"] == "failed")
    rows = worker.api.get(worker.base + "/operations-status").raise_for_status().json()["watches"]
    row, = rows
    if row["state"] != "stopped" or row["watchProgress"]["unsecured"] != 1:
        pytest.fail("missing stopped watch with pending intake")
    card = Path(__file__).resolve().parents[2] / "web/src/screens/operation/WatchDelay.tsx"
    source = card.read_text().split("export function WatchDelay(", 1)[1]
    assert f"w.state !== '{row['state']}'" not in source, row["watchProgress"]


def rehearsal_counts(c, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts/acceptance"))
    from watch_rehearsal import Rehearsal

    sent = digest(picture(25))
    sample = dict(at=9, oldestWaitingAt=None, unjudged=0, unsecured=0, behind=False, finishedPerMinute=None)
    plant = SimpleNamespace(homes=lambda: [c.root], runs=["run"], sent=[{sent: 1}], secured=[{sent: 2}],
                            progress=[[sample]], stopped=10, replaced=[0],
                            call=lambda *_: {"replacedPhotos": {"count": 0}})
    return Rehearsal.result(plant)[0]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z14 rehearsal credits a missing inspection file as judged")
def test_rehearsal_processing_error(intake, monkeypatch):
    c = intake
    c.path.write_bytes(picture(25))
    c.scan()
    c.scan(6)
    c.take()
    c.path.unlink()
    (c.root / "1").unlink()
    c.db.execute("update photos set result=?", ('{"verdict":"REVIEW","processingError":"processing_failed"}',))
    c.db.commit()
    report = rehearsal_counts(c, monkeypatch)
    assert report["judged"] == 0, report


def test_rehearsal_detects_two_result_rows_for_sent_digest(intake, monkeypatch):
    c = intake
    for pid in (1, 2):
        c.db.execute("insert into photos values(?,?,?)", (pid, "a.bmp", '{"verdict":"REVIEW"}'))
        c.db.execute("insert into snapshots(pid,digest) values(?,?)", (pid, digest(picture(25))))
    c.db.commit()
    assert rehearsal_counts(c, monkeypatch)["judgedTwice"] == 1


def test_restart_before_queue_insert(intake, monkeypatch):
    c = intake
    data = picture(26)
    c.path.write_bytes(data)
    c.scan()

    def cut(*args, **kwargs):
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(watch, "_enqueue", cut)
        with pytest.raises(InterruptedError):
            c.scan(6)
    if [p.read_bytes() for p in (c.root / watch.SPOOL).iterdir()] != [data]:
        pytest.fail("interruption was not after the complete copy")
    c.path.unlink()
    c.restart()
    c.scan(6)
    c.take()
    assert [r[0] for r in c.db.execute("select digest from snapshots")] == [digest(data)], c.progress()


# Second reading of the three copy repairs. All interruption points use the public
# scanner or the real worker, and the next opening gets a fresh SQLite connection.
@pytest.mark.parametrize("mode", ["marker", "rename"])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z16 cleanup removes the directory before the copy is named")
def test_cleanup_between_mkdir_and_note(intake, monkeypatch, mode):
    c = intake
    c.mode = mode
    c.path.write_bytes(picture(27))
    if mode == "marker":
        (c.folder / "part.bmp.ready").touch()
    mkdir = Path.mkdir

    def start_cleanup(path, *args, **kwargs):
        mkdir(path, *args, **kwargs)
        if path == c.root / watch.SPOOL:
            with closing(watch_journal.connect(c.root)) as other:
                watch.clean_spool(c.root, c.db, other)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "mkdir", start_cleanup)
        c.scan()
    c.path.unlink()
    c.restart()
    c.scan(6)
    c.take()
    assert [r[0] for r in c.db.execute("select digest from snapshots")] == [digest(picture(27))], c.progress()


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z17 replay deletes the sole copy named by keptFile")
def test_replay_kept_file_after_commit(intake, monkeypatch):
    c = intake
    c.path.write_bytes(picture(28))
    c.scan()
    c.scan(6)
    c.path.unlink()

    def unread(*args):
        raise OSError(errno.EIO, "temporary read failure")

    def cut(*args):
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(watch, "_read_secured", unread)
        c.take()
        c.now += watch.COPY_WAIT_SECONDS + 1
        patch.setattr(watch, "_drop", cut)
        with pytest.raises(InterruptedError):
            c.take()
    c.restart()
    name, = c.db.execute("select json_extract(result,'$.keptFile') from photos").fetchone()
    path = c.root / watch.SPOOL / name
    if path.read_bytes() != picture(28):
        pytest.fail("full copy must survive startup before replay")
    c.take()
    assert path.is_file() and path.read_bytes() == picture(28)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z18 relocated pending link loses the only image")
def test_move_pending_rename_to_new_inode(intake):
    import shutil
    c = intake
    c.mode = "rename"
    c.path.write_bytes(picture(29))
    c.scan()
    name, linked = c.j.execute("select spool,linked from arrivals").fetchone()
    if not linked:
        pytest.fail("requires the local hard-link path")
    path = c.root / watch.SPOOL / name
    moved = c.root / "relocated"
    shutil.copy2(path, moved)
    moved.replace(path)
    c.path.unlink()
    c.restart()
    c.scan(6)
    c.scan(6)
    c.take()
    # Unverified bytes may stay for manual inspection. They must not be thrown away.
    assert any(p.read_bytes() == picture(29) for p in [path, c.root / "1"] if p.is_file()), c.progress()


@pytest.mark.parametrize("old_copy", [True, False])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z19 startup erases unmatched previous-version and foreign files")
def test_unclaimed_file_on_upgrade(intake, old_copy):
    c = intake
    spool = c.root / watch.SPOOL
    spool.mkdir()
    if old_copy:
        c.path.write_bytes(picture(30))
        c.scan()
        c.path.unlink()
        # The previous worker completed _keep but stopped before inserting the queue row.
        c.j.execute("drop index kept_arrivals")
        c.j.execute("alter table arrivals drop column keeping")
        c.j.commit()
    path = spool / ("1" * 32 if old_copy else "operator.bmp")
    path.write_bytes(picture(30))
    c.restart()
    c.scan(6)
    c.take()
    assert any(p.read_bytes() == picture(30) for p in [path, c.root / "1"] if p.is_file()), c.progress()


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z20 quarantine replaces a pre-existing file")
def test_prior_quarantine_survives(intake):
    c = intake
    earlier = c.root / "1.changed"
    earlier.write_bytes(picture(31))
    (c.root / "1").write_bytes(picture(32))
    with pytest.raises(watch.CopyChanged):
        watch.secured_bytes(c.root, 1, digest(picture(33)))
    assert earlier.read_bytes() == picture(31)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z21 marked photo read in full but not yet counted")
def test_stop_after_read_before_marker_copy_note(intake, monkeypatch):
    c = intake
    c.mode = "marker"
    c.path.write_bytes(picture(34))
    (c.folder / "part.bmp.ready").touch()
    original = watch.secure
    observed = []

    class EndOfService(BaseException):
        pass

    def stop_at_note(*args, **kwargs):
        def stop(name, value, linked):
            observed.append(value)
            raise EndOfService
        return original(*args, **dict(kwargs, note=stop))

    with monkeypatch.context() as patch:
        patch.setattr(watch, "secure", stop_at_note)
        with pytest.raises(EndOfService):
            c.scan()
    if observed != [digest(picture(34))]:
        pytest.fail("interruption must follow the successful read")
    c.path.unlink()
    c.restart()
    c.scan(6)
    c.take()
    p = c.progress()
    assert (p["seen"], p["lost"]) == (1, 1)


@pytest.mark.parametrize("partial", [False, True])
@pytest.mark.parametrize("removed", [False, True])
def test_recover_unfinished_copy(intake, monkeypatch, partial, removed):
    c = intake
    c.path.write_bytes(picture(35))
    c.scan()
    write = Path.write_bytes

    class EndOfService(BaseException):
        pass

    def stop(path, data):
        if partial:
            write(path, data[:37])
        raise EndOfService

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", stop)
        with pytest.raises(EndOfService):
            c.scan(6)
    if removed:
        c.path.unlink()
    c.restart()
    c.scan(6)
    c.take()
    p = c.progress()
    assert (p["seen"], p["lost"]) == (1, int(removed))
    if removed:
        assert c.db.execute("select json_extract(result,'$.reason') from photos").fetchone()[0] == watch.REMOVED
    else:
        assert (c.root / "1").read_bytes() == picture(35)


@pytest.mark.parametrize("queued", [False, True])
def test_upgrade_intake_without_keeping(intake, queued):
    c = intake
    c.mode = "marker"
    c.path.write_bytes(picture(36))
    (c.folder / "part.bmp.ready").touch()
    c.scan()
    if queued:
        c.scan(6)
    c.path.unlink()
    c.j.execute("drop index kept_arrivals")
    c.j.execute("alter table arrivals drop column keeping")
    c.j.commit()
    c.restart()
    c.scan(6)
    assert c.take() == 1
    c.restart()
    assert c.take() == 0 and c.progress()["seen"] == 1
    assert (c.root / "1").read_bytes() == picture(36)


def swap_pending(worker, monkeypatch, *, missing_digest=False):
    original, swapped = watch.admit_portion, []
    source, replacement = picture(37), picture(238)

    def swap(root, db, *args, **kwargs):
        taken = original(root, db, *args, **kwargs)
        if taken and not swapped:
            path = root / "1"
            swapped.append(path.read_bytes())
            if missing_digest:
                db.execute("update snapshots set digest=null where pid=1")
                db.commit()
            path.write_bytes(replacement)
        return taken

    monkeypatch.setattr(watch, "admit_portion", swap)
    (worker.folder / "one.bmp").write_bytes(source)
    first = records(worker, 1)[0]
    if swapped != [source]:
        pytest.fail("did not replace the pending file")
    return first, source, replacement


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z22 missing snapshot digest lets new bytes reach prediction")
def test_unverified_pending_watch_photo(worker, monkeypatch):
    record, _, replacement = swap_pending(worker, monkeypatch, missing_digest=True)
    assert digest(replacement) not in worker.judged, (worker.judged, record.get("photoHash"))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z23 image without a content parameter shows other bytes after judgement")
def test_display_after_replacement(worker):
    source, replacement = picture(38), picture(239)
    (worker.folder / "one.bmp").write_bytes(source)
    record = records(worker, 1)[0]
    path = worker.url + "/photos/1/image"
    if record.get("photoHash") != digest(source):
        pytest.fail("original decision did not name the sent image")
    (worker.root / "1").write_bytes(replacement)
    pinned = worker.api.get(path, params={"content": digest(source)})
    if pinned.status_code != 409:
        pytest.fail("original digest should still protect a pinned request")
    answer = worker.api.get(path)
    assert answer.status_code in (409, 422) or answer.headers.get("X-Photo-Content") == digest(source), (
        answer.status_code, answer.headers.get("X-Photo-Content"), digest(replacement))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z24 failed quarantine credits a replacement and blocks resubmission")
def test_cannot_move_bad_copy(worker, monkeypatch):
    original, failed = os.replace, []

    def replace(src, dst, *args, **kwargs):
        if src == worker.root / "1" and dst == worker.root / "1.changed":
            failed.append(True)
            raise OSError(errno.EIO, "cannot move file")
        return original(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)
    record, source, replacement = swap_pending(worker, monkeypatch)
    (worker.folder / "retry.bmp").write_bytes(source)
    both = records(worker, 2)
    if not failed or digest(replacement) in worker.judged:
        pytest.fail("expected a failed quarantine before prediction")
    assert record.get("photoHash") != digest(replacement) and worker.judged == [digest(source)], (
        worker.judged, [(r.get("photoHash"), r.get("verdict"), r.get("reasons")) for r in both])


def test_relocated_hashed_queue_survives(intake):
    import shutil
    c = intake
    c.path.write_bytes(picture(39))
    c.scan()
    c.scan(6)
    c.path.unlink()
    name, = c.j.execute("select spool from watch_superseded").fetchone()
    path = c.root / watch.SPOOL / name
    moved = c.root / "relocated"
    shutil.copy2(path, moved)
    moved.replace(path)
    c.restart()
    assert c.take() == 1
    value, = c.db.execute("select digest from snapshots").fetchone()
    assert watch.secured_bytes(c.root, 1, value) == picture(39)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z25 valid second copy discarded against a damaged pending first one")
def test_two_pending_copies_before_first_digest_check(worker, monkeypatch):
    original, admit = watch.admit_portion, watch._admit
    source, replacement = picture(40), picture(241)
    changed = []

    def together(root, db, journal, *args, **kwargs):
        if not changed and watch.superseded(journal) < 2:
            return 0
        return original(root, db, journal, *args, **kwargs)

    def after_first(root, *args, **kwargs):
        result = admit(root, *args, **kwargs)
        if not changed:
            first = root / "1"
            changed.append(first.read_bytes())
            first.write_bytes(replacement)
            for name in ("a.bmp", "b.bmp"):
                (worker.folder / name).unlink()
        return result

    monkeypatch.setattr(watch, "admit_portion", together)
    monkeypatch.setattr(watch, "_admit", after_first)
    for name in ("a.bmp", "b.bmp"):
        (worker.folder / name).write_bytes(source)
    rows = records(worker, 2)
    if changed != [source] or digest(replacement) in worker.judged:
        pytest.fail("failed to establish a damaged first file and a valid second copy")
    assert worker.judged == [digest(source)], [(r["verdict"], r["reasons"]) for r in rows]


def test_complete_numbered_file_before_snapshot_commit(intake, monkeypatch):
    c = intake
    c.path.write_bytes(picture(41))
    c.scan()
    c.scan(6)
    c.path.unlink()
    write = Path.write_bytes

    class EndOfService(BaseException):
        pass

    def stop_after_write(path, data):
        write(path, data)
        raise EndOfService

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", stop_after_write)
        with pytest.raises(EndOfService):
            c.take()
    c.restart()
    assert c.progress()["unjudged"] == 1 and c.take() == 1
    pid, = c.db.execute("select pid from snapshots").fetchone()
    assert (c.root / str(pid)).read_bytes() == picture(41)
    assert c.progress()["seen"] == 1
