"""Check independent sessions, anomaly overlay bytes, watch intake, line admission and durable writes."""
from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import sqlite3
import struct
import time

import numpy as np
from PIL import Image
import pytest

onnx = pytest.importorskip("onnx")
from onnx import TensorProto, helper  # noqa: E402

from backend.tests.model_fixture import write_model
from backend.engine import inspection_session  # noqa: E402


def exact(value):
    """A float compared by its bits, so 0.1 + 0.2 and 0.3 are different results."""
    return struct.pack("<d", value).hex() if isinstance(value, float) else value


def photos(count=8, size=(96, 72)):
    rng = np.random.default_rng(20261219)
    out = []
    for index in range(count):
        pixels = rng.integers(0, 256, (size[1], size[0], 3), dtype=np.uint8)
        if index % 3 == 0:
            pixels[10:30, 20:50] = (230, 30, 20)
        buffer = io.BytesIO()
        Image.fromarray(pixels).save(buffer, "PNG")
        out.append(buffer.getvalue())
    return out


def classifier_graph():
    weight = np.random.default_rng(5).normal(0, .3, (2, 3, 3, 3)).astype(np.float32)
    body = helper.make_graph(
        [helper.make_node("Conv", ["x", "w"], ["c"], pads=[1, 1, 1, 1]),
         helper.make_node("GlobalAveragePool", ["c"], ["p"]),
         helper.make_node("Flatten", ["p"], ["y"])],
        "classifier", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, 32, 32])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 2])],
        [helper.make_tensor("w", TensorProto.FLOAT, weight.shape, weight.flatten().tolist())])
    model = helper.make_model(body, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    return model.SerializeToString()


def patch_graph(size):
    body = helper.make_graph(
        [helper.make_node("ReduceMean", ["tiles"], ["m"], axes=[1, 2, 3], keepdims=0),
         helper.make_node("Sigmoid", ["m"], ["s"])],
        "patch", [helper.make_tensor_value_info("tiles", TensorProto.FLOAT, ["n", 3, size, size])],
        [helper.make_tensor_value_info("s", TensorProto.FLOAT, ["n"])])
    model = helper.make_model(body, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    return model.SerializeToString()


def anomaly_graph(size):
    weight = helper.make_tensor("w", TensorProto.FLOAT, [1, 3, 3, 3], [1 / 27] * 27)
    body = helper.make_graph(
        [helper.make_node("Conv", ["x", "w"], ["c"], pads=[1, 1, 1, 1]), helper.make_node("Abs", ["c"], ["y"])],
        "anomaly-map", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, size, size])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 1, size, size])], [weight])
    model = helper.make_model(body, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    return model.SerializeToString()


# What the code before the speed work (cd6d49c2c) answers for photos() with the graphs above, computed there. Both sides
# of the comparisons below run today's code, so only these numbers notice a changed verdict or score.
BEFORE_CLASSIFIER = [("NG", .5006133), ("NG", .5023377), ("NG", .5066984), ("OK", .5007607),
                     ("OK", .5101759), ("OK", .505154), ("OK", .5068443), ("OK", .505492)]
BEFORE_PATCH = [("NG", .5704126), ("NG", .5680995), ("NG", .5689521), ("NG", .5654445),
                ("NG", .556445), ("NG", .5660771), ("NG", .5584894), ("NG", .5648671)]
BEFORE_ANOMALY = [.5264587, .5643589, .527534, .5340383, .5045846, .5203943, .5372222, .5135459]


def as_before(results, before):
    assert [row[0] for row in results] == [verdict for verdict, _ in before]
    assert [struct.unpack("<d", bytes.fromhex(row[1]))[0] for row in results] == pytest.approx(
        [score for _, score in before], abs=2e-6)


def unchanged_session(path, options=None):
    """inspection_session.session as it was: every caller opened its own session."""
    return inspection_session.Session(Path(path), options)


@pytest.fixture
def cpu(monkeypatch):
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")


def classifier_model(tmp_path):
    root = tmp_path / "models" / "classifier"
    root.mkdir(parents=True)
    (root / "classifier.onnx").write_bytes(classifier_graph())
    write_model(root, input_size=[32, 32], mean=[.5] * 3, std=[.25] * 3)
    return root


def patch_model(tmp_path):
    root = tmp_path / "models" / "patch"
    root.mkdir(parents=True)
    (root / "patch.onnx").write_bytes(patch_graph(32))
    write_model(root, "patch", patchSize=32, stride=24, threshold=.52)
    return root


def classify_each(root, images):
    """One fresh model object per photo, as one single-photo inspection run per photo does."""
    from backend.engine.getitune_runtime import Classifier
    out = []
    for data in images:
        with Image.open(io.BytesIO(data)) as image:
            label, confidence = Classifier(root).predict(image.convert("RGB"))
        out.append((label, exact(confidence)))
    return out


def patch_each(root, images):
    from backend.engine import patch_runtime
    out = []
    for data in images:
        result = patch_runtime.load(root).predict(io.BytesIO(data))
        out.append((result["verdict"], exact(result["score"]),
                    [[exact(v) for v in row] for row in result["scoreMap"]], result.get("heatmapOverlay")))
    return out


def test_independent_sessions_give_the_reference_verdicts_and_scores(tmp_path, cpu, monkeypatch):
    images = photos()
    classifier, patch = classifier_model(tmp_path), patch_model(tmp_path)
    opened = []
    reference = inspection_session._reference
    monkeypatch.setattr(inspection_session, "_reference",
                        lambda path, options: opened.append(Path(path).name) or reference(path, options))

    with monkeypatch.context() as before:
        before.setattr(inspection_session, "session", unchanged_session)
        expected = classify_each(classifier, images), patch_each(patch, images)
    assert opened.count("classifier.onnx") == len(images) and opened.count("patch.onnx") == len(images)

    opened.clear()
    assert (classify_each(classifier, images), patch_each(patch, images)) == expected
    assert opened == ["classifier.onnx"] * len(images) + ["patch.onnx"] * len(images)
    as_before(expected[0], BEFORE_CLASSIFIER)
    as_before(expected[1], BEFORE_PATCH)


def test_a_replaced_graph_or_another_device_opens_a_new_session(tmp_path, cpu, monkeypatch):
    root = classifier_model(tmp_path)
    graph = root / "classifier.onnx"
    first = inspection_session.session(graph)
    assert inspection_session.session(graph) is not first
    options = __import__("onnxruntime").SessionOptions()
    options.intra_op_num_threads = 2
    assert inspection_session.session(graph, options) is not first
    time.sleep(.01)
    graph.write_bytes(classifier_graph())  # retrained in place: same name, new file contents and time
    os.utime(graph, ns=(time.time_ns(), time.time_ns()))
    assert inspection_session.session(graph) is not first
    seen = []
    monkeypatch.setattr(inspection_session, "_reference", lambda path, opts: seen.append(os.environ["MODU_PATCH_ORT_DEVICE"]))
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cuda:9")
    inspection_session.session(graph)
    assert seen == ["cuda:9"]  # the session for the CPU is not used for another inspection device


def test_concurrent_photos_on_one_session_score_exactly_as_one_at_a_time(tmp_path, cpu):
    """Concurrent callers of a single model object still agree."""
    from backend.engine.getitune_runtime import Classifier
    images = photos(16)
    root = classifier_model(tmp_path)
    model = Classifier(root)

    def judge(data):
        with Image.open(io.BytesIO(data)) as image:
            label, confidence = model.predict(image.convert("RGB"))
        return label, exact(confidence)

    one_at_a_time = [judge(data) for data in images]
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(judge, images * 3)) == one_at_a_time * 3


def test_anomaly_results_and_overlay_files_are_unchanged_without_the_second_encoding(tmp_path, cpu, monkeypatch):
    from backend.api.v2 import image_cache, routes
    from backend.engine import patchcore_runtime

    root = tmp_path / "models" / "anomaly"
    root.mkdir(parents=True)
    (root / "patchcore.onnx").write_bytes(anomaly_graph(32))
    write_model(root, "anomaly", tileSize=32, overlap=8, inputMode="combined")
    cache = tmp_path / "thumbnails"
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", cache)
    project = dict(id="0123abcd", task="anomaly", project_dir=str(tmp_path / "project"))
    monkeypatch.setattr(routes.store, "v2_dir", lambda project: tmp_path / "project" / "v2")
    images = photos(8, size=(90, 70))

    def facts_for(threshold):
        return dict(threshold=threshold, reason=None, autoOkOverride=None, reviewAll=False)

    # The verdict rule is the same function on both paths; a plain cutoff keeps the facts this small.
    monkeypatch.setattr(routes.anomaly, "capture_fault", lambda *args: None)
    monkeypatch.setattr(routes.anomaly, "decision", lambda score, facts: "NG" if score >= facts["threshold"] else "OK")

    def run(threshold):
        monkeypatch.setattr(routes, "_anomaly_data", lambda *args: (root, None, facts_for(threshold)))
        out = []
        for index, data in enumerate(images):
            result = routes._anomaly_predict(project, "model", data, f"{index}.png")
            assert "processingError" not in result
            scores, _ = patchcore_runtime.evaluate(root, io.BytesIO(data))
            score = float(scores.max())
            assert exact(result["score"]) == exact(score)
            assert score == pytest.approx(BEFORE_ANOMALY[index], abs=2e-6)
            assert result["verdict"] == ("NG" if score >= threshold else "OK")
            out.append({k: exact(v) for k, v in result.items() if k != "regions"} | {"regions": result["regions"]})
        return out

    def unchanged_save(project_root, model_id, png, size):
        with Image.open(io.BytesIO(png)) as overlay:
            return image_cache.save_mask(project_root, model_id, overlay)

    for threshold in (.05, .2, .4, .53):  # the last one separates these photos
        for path in cache.iterdir() if cache.is_dir() else ():
            path.unlink()
        with monkeypatch.context() as before:
            before.setattr(image_cache, "save_encoded_mask", unchanged_save)
            expected = run(threshold)
        files_before = {p.name: p.read_bytes() for p in cache.iterdir()}
        for path in cache.iterdir():
            path.unlink()
        assert run(threshold) == expected
        assert {p.name: p.read_bytes() for p in cache.iterdir()} == files_before


def test_an_overlay_larger_than_the_limit_is_still_reduced_as_before(tmp_path, monkeypatch):
    from backend.api.v2 import image_cache
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path)
    pixels = np.random.default_rng(1).integers(0, 255, (40, 2600, 4), dtype=np.uint8)
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, format="PNG")
    with Image.open(io.BytesIO(out.getvalue())) as overlay:
        expected = image_cache.save_mask(tmp_path, "m", overlay)
    assert image_cache.save_encoded_mask(tmp_path, "m", out.getvalue(), (2600, 40)) == expected


# ------------------------------------------------------------------------------------------- watch intake

class CountingConnection(sqlite3.Connection):
    """Counts the commits that end a transaction (a commit with nothing written does nothing)."""

    def commit(self):
        self.commits = getattr(self, "commits", 0) + int(self.in_transaction)
        super().commit()


def watch_db(tmp_path):
    from backend.api.v2 import inspection, watch
    root = tmp_path / "run"
    root.mkdir(parents=True)
    db = sqlite3.connect(root / "run.sqlite", factory=CountingConnection)
    db.row_factory = sqlite3.Row
    db.execute("create table photos(id integer primary key, name text, result text)")
    watch.initialize(db)
    inspection.watch_schema(db)
    return root, db


def intake(tmp_path, publication, images, clock):
    """Scan a folder the way a watch does and return what was admitted, with the time of each scan."""
    from backend.api.v2 import watch
    folder = tmp_path / f"in-{publication}"
    folder.mkdir()
    root, db = watch_db(tmp_path / publication)
    options = dict(publication=publication, quietSeconds=5, maxAttempts=3, temporaryPattern="*.tmp*")
    for index, data in enumerate(images):
        (folder / f"{index}.png").write_bytes(data)
        if publication == "marker":
            (folder / f"{index}.png.ready").write_bytes(b"")
    admitted = []
    for step in range(21):
        clock[0] = 1000.0 + step * 0.25
        watch.scan(root, db, str(folder), options, {".png"}, 10 ** 7)
        for pid, name, digest, received in db.execute(
                "select photos.id,name,digest,receivedAt from photos join snapshots on pid=photos.id order by name"):
            if not any(a[0] == name for a in admitted):
                admitted.append((name, digest, (root / str(pid)).read_bytes(), received, clock[0]))
        if step < 20:
            assert admitted == []
    db.close()
    return admitted


@pytest.mark.parametrize("publication", ["rename", "marker"])
def test_a_published_file_is_admitted_unchanged_after_the_quiet_wait(tmp_path, monkeypatch, publication):
    from backend.api.v2 import watch
    clock = [1000.0]
    monkeypatch.setattr(watch.time, "time", lambda: clock[0])
    images = photos(6)
    settled = intake(tmp_path, "settled", images, clock)
    published = intake(tmp_path, publication, images, clock)
    assert [(name, data) for name, _, data, _, _ in published] == [(f"{i}.png", data) for i, data in enumerate(images)]
    assert published == settled
    assert {at for *_, at in published} == {1005.0}
    assert {received for _, _, _, received, _ in published} == {1000.0}
    # The bytes judged are the bytes written, so the verdict and score are those of the settled intake.
    assert all(digest == __import__("hashlib").sha256(data).hexdigest() for _, digest, data, _, _ in published)


def test_photos_arriving_together_are_first_noted_individually_and_admitted_as_before(tmp_path, monkeypatch):
    """Six photos seen in one scan are noted with twelve commits: the row of each stands before its file is read, and what the
    file says about its end is stored after it. Each admission keeps its own commit (with a skipped
    duplicate's journal in the same transaction), and what is admitted, in which order and with which arrival
    time, is as before."""
    from backend.api.v2 import watch
    clock = [1000.0]
    monkeypatch.setattr(watch.time, "time", lambda: clock[0])
    images = photos(6)
    folder = tmp_path / "in"
    folder.mkdir()
    root, db = watch_db(tmp_path / "settled")
    options = dict(publication="settled", quietSeconds=5, maxAttempts=3, temporaryPattern="*.tmp*")
    watch.scan(root, db, str(folder), options, {".png"}, 10 ** 7)  # the first scan sets up its tables
    db.commits = 0
    for index, data in enumerate(images):
        (folder / f"{index}.png").write_bytes(data)
    watch.scan(root, db, str(folder), options, {".png"}, 10 ** 7)
    assert db.commits == 12
    with sqlite3.connect(root / "run.sqlite") as other:  # committed: another connection sees every arrival
        assert other.execute("select name, due, done from arrivals order by name").fetchall() == [
            (f"{i}.png", 1005.0, 0) for i in range(6)]
    clock[0] = 1004.0
    watch.scan(root, db, str(folder), options, {".png"}, 10 ** 7)
    assert db.commits == 12 and db.execute("select count(*) from photos").fetchone()[0] == 0
    clock[0] = 1005.0
    watch.scan(root, db, str(folder), options, {".png"}, 10 ** 7)
    assert db.commits == 12 + 6
    admitted = db.execute("""select name, digest, receivedAt from photos join snapshots on pid=photos.id
                             order by photos.id""").fetchall()
    import hashlib
    assert [tuple(row) for row in admitted] == [
        (f"{i}.png", hashlib.sha256(data).hexdigest(), 1000.0) for i, data in enumerate(images)]
    assert [(root / str(pid)).read_bytes() for (pid,) in db.execute("select id from photos order by id")] == images


@pytest.mark.parametrize("publication", ["settled", "rename", "marker"])
def test_all_intake_modes_keep_the_configured_quiet_time(publication):
    from backend.api.v2 import watch
    assert watch.Watch(folder="input", publication=publication, quietSeconds=5).quietSeconds == 5


# ------------------------------------------------------------------------------------------- line workers

def test_only_one_line_worker_can_be_configured(monkeypatch):
    from backend.api.v2 import line_inference
    assert not hasattr(line_inference, "_worker_count")
    assert line_inference._executor._max_workers == 1
    with line_inference._slot:
        assert not line_inference._slot.acquire(blocking=False)


def test_a_detector_shared_by_line_workers_keeps_each_photos_overflow_score(monkeypatch):
    """Two line workers may predict on one warm detector at the same moment: each reads the overflow score of its
    own photo, as one worker reading the detector it alone used."""
    import threading
    from backend.engine import getitune_detection
    from backend.engine.getitune_detection import Detector
    ready = threading.Barrier(2)

    def detect(session, meta, image, minimum_score):
        value = image.size[0] / 1000
        ready.wait(timeout=5)  # both photos are predicted before either reads its overflow score
        return [], value

    monkeypatch.setattr(getitune_detection, "detect", detect)
    detector = object.__new__(Detector)
    detector.meta = {}
    detector.__dict__["enhancement"] = None
    detector.__dict__["session"] = object()

    def judge(width):
        detector.predict(Image.new("RGB", (width, 8)))
        ready.wait(timeout=5)
        return exact(detector.overflow_score)

    with ThreadPoolExecutor(2) as pool:
        shared = list(pool.map(judge, (100, 300)))
    alone = []
    for width in (100, 300):
        own = object.__new__(Detector)
        own.meta, own.__dict__["enhancement"], own.__dict__["session"] = {}, None, object()
        monkeypatch.setattr(getitune_detection, "detect", lambda s, m, image, minimum: ([], image.size[0] / 1000))
        own.predict(Image.new("RGB", (width, 8)))
        alone.append(exact(own.overflow_score))
    assert shared == alone == [exact(.1), exact(.3)]


# ------------------------------------------------------------------------------------------- line key store

@pytest.mark.usefixtures("opened_release")
def test_line_key_writes_of_each_photo_and_key_changes_are_full_sync(tmp_path, monkeypatch):
    from backend.api.v2 import line_keys
    projects = tmp_path / "projects"
    projects.mkdir()
    levels = []
    real_connect = line_keys.connect

    def watched(folder, **options):
        manager = real_connect(folder, **options)

        class Watch:
            def __enter__(self):
                db = manager.__enter__()
                levels.append((bool(options.get("quick")), db.execute("pragma synchronous").fetchone()[0]))
                return db

            def __exit__(self, *exc):
                return manager.__exit__(*exc)
        return Watch()

    monkeypatch.setattr(line_keys, "connect", watched)
    issued = line_keys.issue(projects, "abcd1234", "admin", "라인 1")
    assert levels.pop() == (False, 3)  # EXTRA: FULL, and a rollback journal's removal is synced too
    assert line_keys.authorize(projects, "abcd1234", issued["key"]) == (200, issued["id"])
    line_keys.record_photo(projects, issued["id"], "model-a", 1000.0)
    line_keys.set_error(projects, issued["id"], 1000.0, None)
    assert levels == [(False, 3)] * 3
    # The kept connection has the log open, so closing a connection does not checkpoint the log and remove it (which
    # waits for the disk again on every request).
    assert (tmp_path / "line-keys.sqlite-wal").is_file()
    levels.clear()
    assert line_keys.revoke(projects, "abcd1234", issued["id"], "admin") is True
    assert levels.pop() == (False, 3)
    assert line_keys.authorize(projects, "abcd1234", issued["key"]) == (401, issued["id"])
    with sqlite3.connect(tmp_path / "line-keys.sqlite") as db:
        assert db.execute("pragma journal_mode").fetchone()[0] == "wal"
        assert db.execute("select revoked from keys").fetchall() == [(1,)]
        assert db.execute("select last_photo, model from key_input").fetchall() == [(1000.0, "model-a")]
        assert db.execute("select at, message from key_errors").fetchall() == [(1000.0, None)]
        assert db.execute("select total from key_stats").fetchall() == [(1,)]
