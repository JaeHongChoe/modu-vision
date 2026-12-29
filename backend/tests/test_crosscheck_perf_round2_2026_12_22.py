"""Inspection timing cross-check. Only a demonstrated final mismatch may xfail."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import acceleration, image_cache, inspection, inspection_region, line_flights, line_keys, routes, store, watch
from backend.api.v2 import inspection_evidence as evidence, line_inference as line
from backend.engine import inspection_session as sessions
from backend.tests.test_acceleration import apply_record, fake_openvino, run, tiny_graph  # noqa: F401
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_perf_2026_12_20 import graph, intake, judge, model  # noqa: F401
from backend.tests.test_operating_model import named_files
from backend.tests.test_review_claude_perf_2026_12_22 import REJECT, station  # noqa: F401

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


class Difference(AssertionError):
    pass


def defect(reason):
    return pytest.mark.xfail(strict=True, raises=Difference, reason=reason)


def require(condition, message):
    if not condition:
        raise Difference(message)


def judged(station, answer):
    """What the model itself said. The answer to a line does not say it (``for_line``); its record does."""
    record, = [row for row in station.ledger() if row["decisionId"] == answer["decisionId"]]
    return record["modelVerdict"]


@pytest.mark.usefixtures("opened_release")
def test_external_tensor_in_an_active_run(station, server, monkeypatch):
    import onnx
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_inspection_runs import terminal

    _, api = server
    with store.transaction(station.project) as state:
        store.add_job(state, "job_m", "training", last_state="done")
        state.update(activeModelId="job_m", designationHistory=[dict(modelId="job_m")], normal_label="OK")
    root = Path(station.project["models_dir"]) / "job_m"
    root.mkdir(parents=True, exist_ok=True)
    path = root / "classifier.onnx"
    onnx.save_model(graph([0, 9]), path, save_as_external_data=True, location="tensor", size_threshold=0)
    write_model(root, input_size=[32, 32], mean=[0] * 3, std=[1] * 3)
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    observed = []
    original = evidence.evidence

    def note(data, recipe, result, identity):
        observed.append((result.get("prediction"), result.get("verdict"), result.get("reason"), identity))
        if len(observed) == 1:
            replacement = root / "replacement"
            replacement.write_bytes(np.asarray([4, 0], dtype="<f4").tobytes())
            replacement.replace(root / "tensor")
        return original(data, recipe, result, identity)

    monkeypatch.setattr(evidence, "evidence", note)
    base = "/api/v2/projects/" + station.pid
    response = api.post(base + "/models/job_m/inspections/upload",
                        files=[("files", (f"{n}.png", png(n), "image/png")) for n in (10, 20)])
    assert response.status_code == 202, response.text
    assert terminal(api, base + "/inspections/" + response.json()["id"])["processed"] == 2
    assert len(observed) == 2 and observed[0][0] == "OK"
    assert Classifier(root).predict(Image.new("RGB", (32, 32)))[0] == "NG"
    # Ruling 1 after the cross-check: a designated model does not change. The photo after the change is judged by
    # neither file. It waits for a person until a manager designates the model again.
    require(observed[1] == (None, "REVIEW", "model_files_changed", None), str(observed))
    status = api.get(base + "/operations-status").json()
    require("model_files_changed" in status["storageIssues"] and status["modelFilesChangedAt"], str(status))


def test_acceleration_binds_external_tensor(model, monkeypatch, fake_openvino):
    import onnx

    monkeypatch.setattr(sessions, "validators", [])
    onnx.save_model(graph([0, 9]), model, save_as_external_data=True, location="weights.bin", size_threshold=0)
    record = apply_record(model.parent, model, files=acceleration._graph_files(model.parent))
    assert judge(model)[0] == "OK"
    model.with_name("weights.bin").write_bytes(np.asarray([4, 0], dtype="<f4").tobytes())
    with sessions.forced("reference"):
        assert judge(model)[0] == "NG"
    require(sessions.record_problem(model.parent, record, model) is not None, "unchecked weights accepted")


@pytest.mark.parametrize("change", ["later_refusal", "criterion"])
def test_acceleration_cache_after_commit(tmp_path, fake_openvino, change):
    project = {"project_dir": tmp_path}
    catalog = tmp_path / "v2" / "catalog.sqlite"
    catalog.parent.mkdir()
    root = tmp_path / "models" / "m"
    root.mkdir(parents=True)
    path = tiny_graph(root / "classifier.onnx")
    state = {"review_threshold": .6}
    with closing(sqlite3.connect(catalog)) as db, db:
        db.execute("create table meta(body)")
        db.execute("insert into meta values(?)", (json.dumps(state),))
    acceleration._save(project, dict(id="acc_test", modelId="m", runtime="openvino", state="passed"))
    record = apply_record(root, path, criterion=dict(digest=acceleration.criterion_digest(state, "m")))
    target = catalog if change == "criterion" else catalog.with_name("acceleration.sqlite")
    assert sessions.record_problem(root, record, path) is None

    def stamp_of(path):  # what the cache compared before
        return [(info.st_mtime_ns, info.st_size) for name in (path, path.with_name(path.name + "-wal"))
                if name.exists() for info in [name.stat()]]

    before, stamp = target.stat(), stamp_of(target)
    if change == "criterion":
        with closing(sqlite3.connect(catalog)) as db, db:
            db.execute("update meta set body=?", (json.dumps({"review_threshold": .8}),))
    else:
        acceleration._save(project, dict(id="later", modelId="m", runtime="openvino", state="refused"))
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert stamp_of(target) == stamp
    run(sessions.session(path))
    used, _ = sessions.usage(root)
    acceleration._checked_runtime.cache_clear()
    acceleration._criteria.pop((str(catalog), "m"), None)
    assert sessions.record_problem(root, record, path) == (
        "criterion_changed" if change == "criterion" else "check_superseded")
    require(used == {"reference": 1}, str(used))


@pytest.mark.usefixtures("opened_release")
def test_line_graph_directory_aba(station, monkeypatch):
    from backend.engine.getitune_runtime import Classifier

    root = Path(station.project["models_dir"]) / "m"
    other, saved = root.with_name("other"), root.with_name("saved")
    for folder, scores in [(root, [4, 0]), (other, [0, 9])]:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "classifier.onnx").write_bytes(graph(scores).SerializeToString())
        write_model(folder, input_size=[32, 32], mean=[0] * 3, std=[1] * 3)
    assert Classifier(root).predict(Image.new("RGB", (32, 32)))[0] == "NG"
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    monkeypatch.setattr(inspection, "classifier", lambda *_: Classifier(root))
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: dict(
        modelId="m", task="classification", mode="inspection", classes=["OK", "NG"],
        policyState=dict(normal_label="OK", photos={}), createdAt="2026-12-22T00:00:00+00:00",
        policy=dict(automaticPassSuspended=False, modelCreatedAt="2026-12-21T00:00:00+00:00")))
    monkeypatch.setattr(routes, "_field_policy", lambda *_: dict(
        effectiveThreshold=.8, effectiveDefectThreshold=.8, reviewAllNormal=False))
    predict = routes._predict

    def swap(*args, **kwargs):
        root.rename(saved)
        other.rename(root)
        try:
            return predict(*args, **kwargs)
        finally:
            root.rename(other)
            saved.rename(root)

    monkeypatch.setattr(line.designation, "stored_pass_facts", lambda *_: dict(
        split="test", total=1000, defects=500, missed=0, overcalls=0, missedLocations=None))
    assert station.send("control")["verdict"] == "불합격"
    monkeypatch.setattr(routes, "_predict", swap)
    answer = station.send("changed")
    # Nothing is opened while judging any more, so the temporary folder cannot answer: the hashed model does.
    require(judged(station, answer) == "NG", str(judged(station, answer)))
    assert any(row["decisionId"] == answer["decisionId"] and row["verdict"] == answer["verdict"]
               for row in station.ledger())
    require(answer["verdict"] != "합격", "temporary model passed a reference reject")


@pytest.mark.usefixtures("opened_release")
def test_timeout_retries_do_not_mask_a_stuck_worker(station, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(line, "evaluate", lambda *_: release.wait(30) and dict(REJECT))
    try:
        # Long enough that judging has begun: the time counts from the arrival, before the photo is read.
        # A retry names the same time, or it would be another request under the same key.
        assert station.send("a", timeout=2, key="retry")["reasons"] == ["timeout"]
        line_flights._evaluation["started"] -= line_flights.STUCK_SECONDS + 1
        assert line_flights.stuck()
        assert station.send("a", timeout=2, key="retry")["reasons"] == ["timeout"]
        require(station.stopped(), "last photo refreshed by retry, still shown as running")
    finally:
        release.set()
        line._executor.submit(lambda: None).result(10)


@pytest.mark.usefixtures("opened_release")
def test_status_write_does_not_prevent_replay(station, monkeypatch):
    monkeypatch.setattr(line, "evaluate", lambda *_: dict(REJECT))
    first = station.send("a", key="retry")
    assert first["verdict"] == "불합격"
    with line_keys.connect(station.folder) as db:
        db.execute("""create trigger full_activity before insert on key_input
                      begin select raise(abort, 'activity unavailable'); end""")
    try:
        try:
            again = station.send("a", key="retry")
        except sqlite3.IntegrityError as error:
            assert "activity unavailable" in str(error)
            assert station.ledger()[0]["verdict"] == "불합격"
            raise Difference("cannot retrieve the committed reject") from error
        require(again["decisionId"] == first["decisionId"] and again["verdict"] == "불합격", str(again))
    finally:
        with line_keys.connect(station.folder) as db:
            db.execute("drop trigger full_activity")


@pytest.mark.parametrize("mode", ["marker", "rename"])
def test_two_publications_need_two_receipts(intake, mode):
    db, _, publish, scan = intake
    publish(png(10))
    scan(1000, mode)
    publish(png(20))
    scan(1001, mode)
    scan(1007, mode)
    digests = [r[0] for r in db.execute("select digest from snapshots order by pid")]
    assert digests[-1] == hashlib.sha256(png(20)).hexdigest()
    require(len(digests) + watch.duplicate_frames(db)["skipped"] == 2, str(digests))


def test_first_observation_survives_read_retry(tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    (folder / "x.png").write_bytes(png())
    options = watch.Watch(folder="input", publication="rename").model_dump()
    with closing(sqlite3.connect(tmp_path / "receipt")) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")

        def scan(at):
            monkeypatch.setattr(watch, "time", SimpleNamespace(time=lambda: at))
            watch.scan(tmp_path, db, folder, options, {".png"}, 10**7)

        scan(1000)
        with monkeypatch.context() as slow:
            slow.setattr(watch, "snapshot", lambda *_: (_ for _ in ()).throw(OSError("busy")))
            scan(1006)
        assert db.execute("select attempts from arrivals").fetchone()[0] == 1
        scan(1012)
        at, = db.execute("select receivedAt from snapshots").fetchone()
        require(at == 1000, f"lost actual time, receivedAt={at}")


def test_queue_rechecks_retained_photo(tmp_path):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ? as mes", (str(tmp_path / "ledger"),))
        data = png()
        digest = hashlib.sha256(data).hexdigest()
        db.execute("create table mes.field_images(digest text primary key,data blob)")
        db.execute("insert into mes.field_images values(?,?)", (digest, data))
        assert line.unreadable_photos(db, [digest]) == set()
        db.execute("update mes.field_images set data=?", (bytes(len(data)),))
        bad = line.unreadable_photos(db, [digest])
        with pytest.raises(routes.ApiV2Error) as error:
            line._review_bytes(db, dict(photoHash=digest, fieldImageAvailable=True))
        assert error.value.code == "review_origin_changed"
        require(bad == {digest}, str(bad))


@pytest.mark.parametrize("kind", ["patch", "anomaly"])
def test_rewritten_map_is_not_returned_for_a_new_photo(tmp_path, monkeypatch, kind):
    import base64
    from backend.engine import patch_runtime

    def encode(colour):
        out = io.BytesIO()
        Image.new("RGB", (20, 10), colour).save(out, "PNG" if kind == "anomaly" else "JPEG")
        return out.getvalue()

    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "cache")
    data = encode("red")
    key = hashlib.sha256(data).hexdigest()
    if kind == "patch":
        def save():
            return patch_runtime.save_overlay(tmp_path, dict(heatmapOverlay="data:," + base64.b64encode(data).decode()))
        path = tmp_path / "patch-heatmaps" / (key + ".jpg")
    else:
        def save():
            return image_cache.save_encoded_mask(tmp_path, "m", data, (20, 10))
        path = image_cache.mask_path(tmp_path, "m", key)
    assert save() == key and path.read_bytes() == data
    path.write_bytes(encode("blue"))
    again = save()
    require(again == key and path.read_bytes() == data, "wrong map under the same URL")


def allow_initial_pass(monkeypatch):
    # Supply only the prediction and evidence. Keep the publication and replay logic intact.
    monkeypatch.setattr(line.designation, "stored_pass_facts", lambda *_: dict(
        split="test", total=1000, defects=500, missed=0, overcalls=0, missedLocations=None))
    monkeypatch.setattr(line, "evaluate", lambda request, project, model_id, *_: dict(
        verdict="합격", reasons=["OK"], modelVerdict="OK", score=.99,
        policy=dict(inspectionRegion=inspection_region.record(None)), **named_files(project, model_id)))


def change_region(station):
    with store.transaction(station.project) as state:
        store.invalidate_pass_exceptions(state, "test", "영역 변경", changed_rule=False)
        state[inspection_region.KEY] = dict(inspection_region.empty(1),
           include=[dict(kind="rect", points=[[0, 0], [.5, 1]])])


@pytest.mark.usefixtures("opened_release")
def test_region_changed_after_pass(station, monkeypatch):
    allow_initial_pass(monkeypatch)
    assert station.send("a", key="original")["verdict"] == "합격"
    change_region(station)
    assert station.send("a", key="new")["verdict"] == "재검"
    try:
        replay = station.send("a", key="original")
    except routes.ApiV2Error as error:
        assert (error.status, error.code) == (409, inspection_region.CHANGED_REASON)
        return
    require(replay["verdict"] != "합격", str(replay["reasons"]))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("change", ["region", "criterion", "designation"])
def test_change_before_line_commit(station, monkeypatch, change):
    allow_initial_pass(monkeypatch)
    record = line.record_line

    def changed(*args, **kw):
        if change == "region":
            change_region(station)
        else:
            with store.transaction(station.project) as state:
                if change == "designation":
                    state["activeModelId"] = "next"
                else:
                    store.invalidate_pass_exceptions(state, "test", "판정 기준 변경")
        return record(*args, **kw)

    monkeypatch.setattr(line, "record_line", changed)
    assert station.send("a")["verdict"] == "재검"
    assert station.ledger()[0]["verdict"] == "재검"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("journal", ["delete", "wal"])
def test_abrupt_exit_after_commit_before_keeper(tmp_path, journal, monkeypatch):
    # The child exits after SQLite commits but before revoke() returns.
    folder = tmp_path / "projects"
    monkeypatch.setattr(line_keys, "_keep", lambda *_: None)
    key = line_keys.issue(folder, "p", "test", "검사")
    with closing(sqlite3.connect(tmp_path / "line-keys.sqlite")) as db:
        assert db.execute("pragma journal_mode=" + journal).fetchone()[0] == journal
    code = """
import os, sys
from pathlib import Path
from backend.api.v2 import line_keys
line_keys._keep = lambda _: os._exit(73)
line_keys.revoke(Path(sys.argv[1]), "p", sys.argv[2], "test")
"""
    child = subprocess.run([sys.executable, "-c", code, str(folder), key["id"]], timeout=90)
    assert child.returncode == 73
    assert line_keys.authorize(folder, "p", key["key"])[0] == 401


def test_legacy_upgrade_interruption_and_designation_boundary(tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    path = folder / "first.png"
    path.write_bytes(png(10))
    receipt = tmp_path / "receipt"
    with closing(sqlite3.connect(receipt)) as db:
        db.executescript("""
            create table arrivals(name text primary key, signature text, due real, attempts integer,
                                  done integer, previous_digest text);
            create table snapshots(pid integer primary key, digest text, copied integer default 0);
            create table photos(id integer primary key,name text,result text);
        """)
        db.execute("insert into arrivals values(?,?,1005,0,0,null)",
                   (path.name, json.dumps(watch.signature(path.stat()))))
        db.commit()
        db.set_authorizer(lambda op, *_: sqlite3.SQLITE_DENY if op == sqlite3.SQLITE_ALTER_TABLE else sqlite3.SQLITE_OK)
        with pytest.raises(sqlite3.DatabaseError, match="authorized"):
            watch.ensure_activity(db)
        # Close with the migration transaction still open.
    with closing(sqlite3.connect(receipt)) as db:
        db.row_factory = sqlite3.Row
        assert not db.execute("select 1 from sqlite_master where name='input_activity'").fetchone()
        watch.ensure_activity(db)
        watch.ensure_activity(db)
        (folder / "second.png").write_bytes(png(20))
        options = watch.Watch(folder="input", publication="rename").model_dump()
        for at in (1006, 1012):
            monkeypatch.setattr(watch, "time", SimpleNamespace(time=lambda: at))
            watch.scan(tmp_path, db, folder, options, {".png"}, 10**7)
        seen = [r[0] for r in db.execute("select receivedAt from snapshots order by pid")]
        assert seen == [1000, 1006]
        assert [at < 1003 for at in seen] == [True, False]


def test_detector_thread_local_boundary(monkeypatch, tmp_path):
    from backend.engine.getitune_detection import Detector

    class Candidates:
        def get_inputs(self):
            return [SimpleNamespace(name="x")]

        def run(self, names, feed):
            n = round(float(feed["x"][0, 0, 0, 0]) * 255)
            boxes = [[2 * i, 1, 2 * i + 1, 2, .5] for i in range(n)]
            return np.asarray([boxes], dtype=np.float32), np.zeros((1, n), dtype=np.int64)

    detector = object.__new__(Detector)
    detector.meta = dict(input_size=[224, 16], score_floor=.1, classes=["NG"], nms_iou=.4,
                         mean=[0] * 3, std=[1] * 3, pad=0)
    detector.__dict__.update(session=Candidates(), enhancement=None)
    monkeypatch.setattr(routes, "_model", lambda *_: {})
    project = dict(task="detection", models_dir=tmp_path)

    def predict(n):
        data = io.BytesIO()
        Image.new("RGB", (224, 16), (n, 0, 0)).save(data, "PNG")
        result = routes._predict_model(None, project, "m", data.getvalue(), "x.png",
                                       policy_state=dict(review_threshold=.5), runtime=detector)
        return len(result["boxes"]), result["truncated"], result["verdict"], result["reason"]

    expected = [(99, False, "NG", None), (100, False, "NG", None), (100, True, "REVIEW", "box_limit")]
    assert list(map(predict, (99, 100, 101))) == expected
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(predict, (99, 100, 101) * 8)) == expected * 8


@pytest.mark.parametrize("size,rotation", [((101, 89), 1), ((2560, 64), 1), ((2561, 64), 6), ((4097, 512), 6)])
def test_anomaly_border_and_rotation(tmp_path, size, rotation, monkeypatch):
    from backend.engine import patchcore_runtime
    from backend.tests.test_inspection_throughput_equivalence import anomaly_graph

    (tmp_path / "patchcore.onnx").write_bytes(anomaly_graph(32))
    write_model(tmp_path, "anomaly", tileSize=32, overlap=8, inputMode="whole")
    pixels = np.random.default_rng(23).integers(0, 256, (size[1], size[0], 3), dtype=np.uint8)
    data = io.BytesIO()
    exif = Image.Exif()
    exif[274] = rotation
    Image.fromarray(pixels).save(data, "JPEG", exif=exif)
    scores, _ = patchcore_runtime.evaluate(tmp_path, io.BytesIO(data.getvalue()))
    assert scores.shape == (size if rotation == 6 else size[::-1])
    threshold = float(scores.max())
    assert routes.anomaly.decision(threshold, dict(reason=None, threshold=threshold)) == "NG"
    overlay, regions = patchcore_runtime.render(scores, threshold)
    assert regions
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "cache")
    with Image.open(io.BytesIO(overlay)) as im:
        old = image_cache.save_mask(tmp_path, "old", im)
    new = image_cache.save_encoded_mask(tmp_path, "new", overlay, scores.shape[::-1])
    assert old == new
    assert image_cache.mask_path(tmp_path, "old", old).read_bytes() == image_cache.mask_path(tmp_path, "new", new).read_bytes()


@pytest.mark.parametrize("fmt", ["PNG", "TIFF"])
def test_high_depth_is_held_before_prediction(fmt):
    data = io.BytesIO()
    Image.fromarray(np.array([[256, 65535]], dtype=np.uint16)).save(data, fmt)
    with pytest.raises(routes.ApiV2Error) as refused:
        routes.require_original_bytes(data.getvalue())
    assert refused.value.code == "unsupported_depth"


def test_reload_does_not_mix_detector_and_old_threshold(server, monkeypatch):
    from backend.engine.getitune_detection import Detector
    from backend.tests.test_api_v2 import create
    from backend.tests.test_inspection_runs import terminal
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api, task="detection")
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "job_m", "training", last_state="done")
        state.update(activeModelId="job_m", review_threshold=None)
    root = Path(project["models_dir"]) / "job_m"
    root.mkdir(parents=True, exist_ok=True)
    write_model(root, "detection", confidence=.6, classes=["NG"])
    (root / "getitune-input.json").write_text("{}")

    def fixed_box(self, image, minimum_score):
        self.overflow_score = None
        assert minimum_score <= .5
        return [dict(cls="NG", x=2, y=2, w=10, h=10, confidence=.5)]

    monkeypatch.setattr(Detector, "predict", fixed_box)
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    results = []
    original = evidence.evidence

    def note(data, recipe, result, identity):
        results.append((result.get("threshold"), result["verdict"], result.get("reason")))
        if len(results) == 1:
            write_model(root, "detection", confidence=.4, classes=["NG"])
        return original(data, recipe, result, identity)

    monkeypatch.setattr(evidence, "evidence", note)
    base = "/api/v2/projects/" + pid
    response = api.post(base + "/models/job_m/inspections/upload",
                        files=[("files", (f"{n}.png", png(n), "image/png")) for n in (10, 20)])
    assert response.status_code == 202, response.text
    assert terminal(api, base + "/inspections/" + response.json()["id"])["processed"] == 2
    fresh = routes._predict(None, project, "job_m", png(20), "20.png",
                            policy_state=inspection.freeze_policy(project, "job_m")["policyState"])
    assert (fresh["threshold"], fresh["verdict"]) == (.4, "NG")
    assert results[0][:2] == (.6, "REVIEW")
    # Ruling 1 after the cross-check: a run never mixes a reloaded model with values fixed from the old one.
    require(results[1] == (None, "REVIEW", "model_files_changed"), str(results))


@pytest.mark.usefixtures("opened_release")
def test_keeping_a_connection_is_optional(tmp_path, monkeypatch):
    connect = sqlite3.connect

    def fail_keeper(*args, **kwargs):
        if kwargs.get("check_same_thread") is False:
            raise sqlite3.OperationalError("keeper unavailable")
        return connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", fail_keeper)
    try:
        issued = line_keys.issue(tmp_path / "projects", "p", "test", "검사")
    except sqlite3.OperationalError as error:
        assert str(error) == "keeper unavailable"
        with closing(connect(tmp_path / "line-keys.sqlite")) as db:
            assert db.execute("select count(*) from keys where revoked=0").fetchone()[0] == 1
        raise Difference("issued a live key but did not return the answer") from error
    assert issued["id"]


def test_two_projects_do_not_share_model_or_map(tmp_path, monkeypatch):
    from backend.engine.getitune_runtime import Classifier

    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "cache")
    models = []
    paths = []
    for name, scores in [("a", [4, 0]), ("b", [0, 9])]:
        root = tmp_path / name / "models" / "job_m"
        root.mkdir(parents=True)
        (root / "classifier.onnx").write_bytes(graph(scores).SerializeToString())
        write_model(root, input_size=[32, 32], mean=[0] * 3, std=[1] * 3)
        models.append(Classifier(root))
        paths.append(image_cache.mask_path(tmp_path / name / "v2", "job_m", "0" * 64))
    assert paths[0] != paths[1]
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda m: m.predict(Image.new("RGB", (32, 32)))[0], models * 3)) == ["NG", "OK"] * 3


def test_acceleration_requires_equal_verdict_at_cutoff():
    """Ruling 3 after the cross-check: "Acceleration may be stricter, never looser (C13). A verdict that moves towards
    pass blocks the approval. A verdict that moves from pass to re-check or reject is allowed, counted, shown on the
    approval with its photos, and recorded." The record and the approval are tested in test_model_binding_2026_12_22."""
    facts = dict(threshold=.5, reason=None)
    pair = [dict(score=value, threshold=.5, verdict=routes.anomaly.decision(value, facts))
            for value in (float(np.nextafter(.5, 0)), .5)]
    assert [item["verdict"] for item in pair] == ["OK", "NG"]
    kinds, *_ = acceleration.compare(*pair, set(), dict(task="anomaly", policy={}))
    require("stricter" in kinds and not set(kinds) & set(acceleration.REFUSING), str(kinds))
    kinds, *_ = acceleration.compare(*pair[::-1], set(), dict(task="anomaly", policy={}))
    require("lenient" in kinds and set(kinds) & set(acceleration.REFUSING), str(kinds))


@pytest.mark.usefixtures("opened_release")
def test_stateful_folder_classifier_matches_fresh_sessions(station, server, monkeypatch):
    """Ruling 4 after the cross-check: a model whose answers differ between a kept and a fresh session is judged with a
    fresh session for each photo, and its card says so. The product path replaces the earlier direct use of one
    classifier, which is still stateful on purpose."""
    from onnx import helper
    from backend.api.v2 import session_reuse
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_inspection_runs import terminal

    _, api = server
    net = graph([0, 9])
    del net.graph.node[:]
    del net.graph.initializer[:]
    net.graph.node.append(helper.make_node("RandomUniform", [], ["y"], shape=[1, 2], seed=42., high=10.))
    root = Path(station.project["models_dir"]) / "job_m"
    root.mkdir(parents=True, exist_ok=True)
    (root / "classifier.onnx").write_bytes(net.SerializeToString())
    write_model(root, input_size=[32, 32], mean=[0] * 3, std=[1] * 3)
    with store.transaction(station.project) as state:
        store.add_job(state, "job_m", "training", last_state="done")
        state.update(activeModelId="job_m", designationHistory=[dict(modelId="job_m")], normal_label="OK")
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    image = Image.new("RGB", (32, 32))
    shared, expected = Classifier(root), Classifier(root).predict(image)
    assert Classifier(root).predict(image) == expected
    assert any(shared.predict(image)[0] != expected[0] for _ in range(12))  # the graph does keep state

    photos = {str(n): dict(sha256=None, split="test") for n in range(6)}
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("test", photos))
    monkeypatch.setattr(acceleration, "_read", lambda project, photo: png(10))
    assert session_reuse.check(station.project, "job_m") is False
    card = session_reuse.state(station.project, "job_m")
    assert card["state"] == "differs" and card["photos"] == 6 and card["differing"]

    base = "/api/v2/projects/" + station.pid
    response = api.post(base + "/models/job_m/inspections/upload",
                        files=[("files", (f"{n}.png", png(n), "image/png")) for n in range(10, 130, 10)])
    assert response.status_code == 202, response.text
    run = base + "/inspections/" + response.json()["id"]
    assert terminal(api, run)["processed"] == 12
    actual = [row["prediction"] for row in api.get(run + "/photos").json()["items"]]
    require(actual == [expected[0]] * 12, str(actual))
