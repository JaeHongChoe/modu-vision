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


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z2 startup cleanup deletes a newly queued snapshot")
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


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z7 a swapped inspection file reaches prediction and the ledger")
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


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Z15 restart discards a complete copy before queue insertion")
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
