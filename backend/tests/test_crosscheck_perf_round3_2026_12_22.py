"""Independent third review. Only the final, observed difference can be an expected failure."""
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import acceleration, inspection, inspection_evidence, model_binding, routes, session_reuse, store, watch
from backend.api.v2 import line_inference as line
from backend.engine import inspection_session, model_files
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_acceleration import fake_openvino, finish, url  # noqa: F401
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_perf_2026_12_20 import graph
from backend.tests.test_crosscheck_perf_round2_2026_12_22 import defect, judged, require
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_inspection_throughput_equivalence import patch_graph
from backend.tests.test_model_binding_2026_12_22 import operating, trained  # noqa: F401
from backend.tests.test_ocr_family import provision_ocr  # noqa: F401
from backend.tests.test_review_claude_perf_2026_12_22 import station  # noqa: F401
from backend.tests.test_watch_replaced_photos import inbox, picture, received, unsecured  # noqa: F401

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


def write_model(root, scores=(9, 0)):
    root.mkdir(parents=True, exist_ok=True)
    (root / "classifier.onnx").write_bytes(graph(scores).SerializeToString())
    (root / "model_meta.json").write_text(json.dumps(dict(
        classes=["NG", "OK"], input_size=[32, 32], mean=[0] * 3, std=[1] * 3,
        passGate=dict(cutoff=.8, normalClass="OK"))))   # the class it learned as the good one


def allow_pass(monkeypatch):
    # As in the second review, provide a field policy that permits automatic passes.
    monkeypatch.setattr(routes, "_field_policy", lambda *_: dict(
        effectiveThreshold=.8, effectiveDefectThreshold=.8, reviewAllNormal=False))
    monkeypatch.setattr(line.designation, "stored_pass_facts", lambda *_: dict(
        split="test", total=1000, defects=500, missed=0, overcalls=0, missedLocations=None))


def submit(api, project, mid, shades=(10, 20)):
    base = "/api/v2/projects/" + project["id"]
    response = api.post(f"{base}/models/{mid}/inspections/upload",
                        files=[("files", (f"{n}.png", png(n), "image/png")) for n in shades])
    assert response.status_code == 202, response.text
    run = base + "/inspections/" + response.json()["id"]
    assert terminal(api, run)["processed"] == len(shades)
    return sorted(api.get(run + "/photos").json()["items"], key=lambda r: r["id"])


def test_single_prediction_after_stop(server, operating, monkeypatch):
    _, api = server
    project, mid, root = operating
    write_model(root)
    model_binding.load(project, mid)
    allow_pass(monkeypatch)

    def predict():
        return api.post(f"/api/v2/projects/{project['id']}/models/{mid}/predict",
                        files={"file": ("part.png", png(), "image/png")})

    control = predict()
    assert control.status_code == 200 and control.json()["prediction"] == "NG", control.text
    write_model(root, (0, 9))
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, mid)
    assert submit(api, project, mid, (100,))[0]["reason"] == model_binding.REASON
    later = predict()
    assert later.status_code in (200, 409), later.text
    require(later.json().get("code") == model_binding.REASON or
            later.json().get("reason") == model_binding.REASON, later.text)


@pytest.mark.usefixtures("opened_release")
def test_patch_appears_only_during_prediction(station, monkeypatch):
    root = Path(station.project["models_dir"]) / "m"
    write_model(root)
    other, saved = root.with_name("other"), root.with_name("saved")
    other.mkdir()
    (other / "patch.onnx").write_bytes(patch_graph(32))
    (other / "model_meta.json").write_text(json.dumps(dict(
        task="classification", classes=["NG", "OK"], normalClasses=["OK"], patchSize=32, stride=24, threshold=1)))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    monkeypatch.setattr(inspection, "classifier", lambda *_: Classifier(root))
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: dict(
        modelId="m", task="classification", mode="inspection", classes=["OK", "NG"],
        policyState=dict(normal_label="OK", photos={}), createdAt="2026-12-22T00:00:00+00:00",
        policy=dict(automaticPassSuspended=False, modelCreatedAt="2026-12-21T00:00:00+00:00")))
    allow_pass(monkeypatch)
    assert judged(station, station.send("control")) == "NG"
    original = routes._predict

    def swap(*args, **kwargs):
        assert isinstance(kwargs["runtime"], Classifier)
        root.rename(saved)
        other.rename(root)
        try:
            return original(*args, **kwargs)
        finally:
            root.rename(other)
            saved.rename(root)

    monkeypatch.setattr(routes, "_predict", swap)
    reply = station.send("same")
    assert judged(station, reply) in ("NG", "REVIEW") and model_binding.unchanged(station.project, "m"), reply
    require(judged(station, reply) == "NG", str(reply))


def test_two_first_users(operating, monkeypatch):
    project, mid, root = operating
    write_model(root)
    original = model_binding._adopt
    child = """
import json, sys
from backend.api.v2 import model_binding
model_binding.load(json.loads(sys.argv[1]), sys.argv[2])
"""

    def concurrent(*args):
        write_model(root, (0, 9))
        subset = {k: str(project[k]) for k in ("id", "project_dir", "models_dir", "task")}
        subprocess.run([sys.executable, "-c", child, json.dumps(subset), mid], check=True, timeout=90)
        original(*args)

    monkeypatch.setattr(model_binding, "_adopt", concurrent)
    try:
        losing = model_binding.load(project, mid)
    except model_binding.Changed:
        return
    stored = model_binding.recorded(store.metadata(project)[0], mid)
    assert stored["digest"] == model_files.read(root).digest
    require(losing.digest == stored["digest"], str((losing.digest, stored["digest"])))


def test_running_folder_observes_another_readers_stop(server, operating, monkeypatch):
    project, mid, root = operating
    write_model(root)
    model_binding.load(project, mid)
    other, saved = root.with_name("other"), root.with_name("saved")
    write_model(other, (0, 9))
    original = inspection_evidence.evidence
    seen = []

    def stop(*args):
        seen.append(args[2].get("prediction"))
        if len(seen) == 1:
            root.rename(saved)
            other.rename(root)
            try:
                with pytest.raises(model_binding.Changed):
                    model_binding.load(project, mid)
            finally:
                root.rename(other)
                saved.rename(root)
        return original(*args)

    monkeypatch.setattr(inspection_evidence, "evidence", stop)
    rows = submit(server[1], project, mid)
    assert model_binding.changed_at(store.metadata(project)[0]) and seen[0] == "NG"
    require(rows[1].get("reason") == model_binding.REASON and seen[1] is None, str((seen, rows[1])))


def test_designation_when_hashing_is_unavailable(server, operating, monkeypatch):
    project, mid, root = operating
    with store.transaction(project) as state:
        state["activeModelId"] = None
        state["designationHistory"] = []
    with monkeypatch.context() as busy:
        busy.setattr(model_binding, "_read", lambda *_: (_ for _ in ()).throw(OSError("read failed")))
        reply = server[1].put(f"/api/v2/projects/{project['id']}/models/{mid}/active", json=dict(reason="확인"))
    if reply.status_code == 409:
        return
    assert reply.status_code == 200, reply.text
    write_model(root, (0, 9))
    try:
        files = model_binding.load(project, mid)
    except model_binding.Changed:
        return
    record = model_binding.recorded(store.metadata(project)[0], mid)
    require(record["origin"] != "first_use", str((record["origin"], files.digest)))


@pytest.mark.parametrize("kind", ["hard", "symbolic"])
def test_external_replacement_with_same_time_and_size(operating, kind):
    import onnx
    project, mid, root = operating
    write_model(root)
    target = root / ("numbers-" + kind)
    onnx.save_model(graph([9, 0]), root / "classifier.onnx", save_as_external_data=True,
                    location=target.name, size_threshold=0)
    assert model_binding.upgrade(project)
    files = model_binding.load(project, mid)
    original = target.stat()
    other = root / "other"
    other.write_bytes(np.asarray([0, 9], dtype="<f4").tobytes())
    os.utime(other, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert other.stat().st_size == original.st_size
    target.unlink()
    if kind == "hard":
        target.hardlink_to(other)
    else:
        target.symlink_to(other)
    try:
        runtime = model_files.bind(Classifier(root), files)
        assert runtime.predict(Image.new("RGB", (32, 32)))[0] == "NG"
        with pytest.raises(model_binding.Changed):
            model_binding.load(project, mid)
    finally:
        target.unlink(missing_ok=True)


def conditional_graph():
    """Black input hides session state. White input exposes the second sample from the seeded generator."""
    from onnx import helper, numpy_helper
    net = graph([5, 0])
    del net.graph.node[:]
    net.graph.initializer.append(numpy_helper.from_array(np.array([[0, 50]], np.float32), "gain"))
    net.graph.node.extend([
        helper.make_node("ReduceMean", ["x"], ["intensity"], keepdims=0),
        helper.make_node("RandomUniform", [], ["n"], shape=[1, 1], seed=42.),
        helper.make_node("Mul", ["n", "intensity"], ["signal"]),
        helper.make_node("Mul", ["signal", "gain"], ["delta"]),
        helper.make_node("Add", ["bias", "delta"], ["y"]),
    ])
    return net.SerializeToString()


@pytest.mark.parametrize("case", ["normal_only", "decode_failed", "defect_changed", "after_proof", "last_of_101"])
def test_reuse_with_no_effective_defect_comparison(operating, monkeypatch, case, tmp_path):
    project, mid, root = operating
    write_model(root)
    (root / "classifier.onnx").write_bytes(conditional_graph())
    files = model_binding.load(project, mid)
    allow_pass(monkeypatch)

    def image(level):
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), (level,) * 3).save(buf, "PNG")
        return buf.getvalue()

    black, white = image(0), image(255)
    valid = tmp_path / "normal.png"
    valid.write_bytes(b"invalid picture" if case == "decode_failed" else black)
    photos = {"a": dict(label="OK", path=valid, sha256=hashlib.sha256(valid.read_bytes()).hexdigest())}
    if case == "defect_changed":
        photos["b"] = dict(label="NG", path=valid, sha256=hashlib.sha256(white).hexdigest())
    if case == "last_of_101":
        # All 100 selected entries have identical pixels. Sorted last is the only bright input.
        defect_photo = tmp_path / "defect.png"
        defect_photo.write_bytes(white)
        photos = {f"a{i}": dict(photos["a"]) for i in range(100)}
        photos["b"] = dict(label="NG", path=defect_photo, sha256=hashlib.sha256(white).hexdigest())
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("test", photos))
    monkeypatch.setattr(store, "photo_path", lambda project, photo: photo["path"])
    if case == "defect_changed":
        assert acceleration._read(project, photos["b"]) is None
    session_reuse.check(project, mid)
    if case == "after_proof":
        valid.write_bytes(white)
        assert acceleration._read(project, photos["a"]) is None
    shared = model_files.bind(inspection.open_runtime(project, mid), files)

    def judge(runtime):
        return routes._predict_model(None, project, mid, white, "part.png",
                                     policy_state=dict(normal_label="OK", photos={}), runtime=runtime)["verdict"]

    monkeypatch.setattr(routes, "_model", lambda *_: {})
    assert judge(shared) == "NG"
    fresh = judge(model_files.bind(inspection.open_runtime(project, mid), files))
    assert fresh == "NG"
    actual = judge(shared) if session_reuse.proven(project, mid, files.digest) else fresh
    evidence = session_reuse.state(project, mid)
    if case == "last_of_101":
        assert evidence["photos"] <= 100
        # Include the omitted input in a small control set. Comparison now sees the mismatch.
        photos.clear()
        photos.update(b=dict(label="NG", path=defect_photo, sha256=hashlib.sha256(white).hexdigest()))
        assert not session_reuse.check(project, mid)
    require(actual != "OK", str((evidence, fresh, actual)))


def test_acceleration_first_answer(server, operating, monkeypatch, fake_openvino):
    project, mid, root = operating
    write_model(root)
    allow_pass(monkeypatch)
    _, api = server
    monkeypatch.setattr(inspection_session, "open_accelerated", FirstCallDiffers)
    pid = project["id"]
    started = api.post(url(pid, mid, "/checks"), json={"runtime": "openvino"})
    assert started.status_code == 202, started.text
    report = finish(api, pid, mid, started.json())
    assert report["counts"]["compared"] == 4, report
    if report["state"] == "refused":
        assert "lenient_verdict" in report["reasons"]
        return
    assert report["state"] == "passed", report
    applied = api.put(url(pid, mid), json=dict(runtime="openvino", checkId=report["id"]))
    assert applied.status_code == 200, applied.text
    try:
        data = acceleration._read(project, next(iter(acceleration._photos(project, mid)[1].values())))

        def judge():
            model = model_files.bind(Classifier(root), model_binding.load(project, mid))
            return routes._predict_model(None, project, mid, data, "p.png", policy_state=dict(normal_label="OK", photos={}),
                                         runtime=model)["verdict"]

        monkeypatch.setattr(routes, "_model", lambda *_: {})
        with inspection_session.forced("reference"):
            assert judge() == "NG"
        answer = judge()
        require(answer != "OK", str((report["counts"], answer)))
    finally:
        api.put(url(pid, mid), json={"runtime": None})


class FirstCallDiffers:
    """Provider stand-in with a cold-start discrepancy only. Actual reference graph on every later call."""

    def __init__(self, path, options, name):
        self.cold = True
        self.reference = inspection_session._reference(path, options)

    def run(self, *args):
        if self.cold:
            self.cold = False
            return [np.asarray([[0, 9]], dtype=np.float32)]
        return self.reference.run(*args)


@pytest.mark.parametrize("mode", ["marker", pytest.param("rename", marks=defect(
    "D8: writing in place under the rename method is outside the sender's contract"))])
def test_in_place_same_mtime(inbox, mode):
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    source = inbox.folder / "part.png"
    stamp = source.stat()
    level = next(n for n in range(11, 256) if len(picture(n)) == stamp.st_size)
    if mode == "marker":
        (inbox.folder / "part.png.ready").unlink()
        inbox.scan(mode, 1001)
    source.write_bytes(picture(level))
    os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert source.stat().st_ino == stamp.st_ino
    if mode == "marker":
        inbox.mark()
    for t in (1002, 1008, 1014):
        inbox.scan(mode, t)
    rows = [(at, digest) for at, digest in inbox.db.execute("select receivedAt,digest from snapshots order by pid")]
    digest = lambda n: hashlib.sha256(picture(n)).hexdigest()
    require(len(rows) == 2 and rows[0] in [(1000, digest(10)), (1000, None)] and
            rows[1] == (1002, digest(level)), str((rows, digest(10), digest(level))))


def test_marker_chmod_does_not_reset_arrival(inbox):
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000)
    path = inbox.folder / "part.png"
    import time
    time.sleep(.02)
    path.chmod(path.stat().st_mode ^ 0o100)
    assert list(watch.signature(path.stat())) != json.loads(inbox.db.execute("select signature from arrivals").fetchone()[0])
    inbox.scan("marker", 1004)
    inbox.scan("marker", 1010)
    assert (inbox.root / "1").read_bytes() == picture(10)
    assert received(inbox) == [1000]


@pytest.mark.parametrize("mode", ["rename", "marker"])
def test_two_unseen_writes_leave_the_observed_photos_intact(inbox, mode):
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    inbox.publish(mode, 20)
    inbox.publish(mode, 30)
    inbox.scan(mode, 1010)
    inbox.scan(mode, 1016)
    assert received(inbox) == [1000, 1010]
    assert [(inbox.root / str(i)).read_bytes() for i in (1, 2)] == [picture(10), picture(30)]


def test_distinct_names_and_cross_device_copy(inbox, monkeypatch):
    import errno
    monkeypatch.setattr(os, "link", lambda *a, **kw: (_ for _ in ()).throw(OSError(errno.EXDEV, "other device")))
    names = ["A.png", "a.png", "가.png", "\u1100\u1161.png"]
    for i, name in enumerate(names):
        inbox.publish("rename", i + 1, name)
    inbox.scan("rename", 1000)
    assert inbox.db.execute("select count(*) from arrivals where linked=0").fetchone()[0] == 4
    for name in names:
        (inbox.folder / name).unlink()
    inbox.scan("rename", 1006)
    assert {name: (inbox.root / str(pid)).read_bytes() for pid, name in
            inbox.db.execute("select id,name from photos")} == {name: picture(i+1) for i, name in enumerate(names)}


def test_restore_unversioned_line_photo(tmp_path):
    data = png()
    digest = hashlib.sha256(data).hexdigest()
    ledger = tmp_path / "ledger"
    for blob in (data, bytes(len(data))):
        with closing(sqlite3.connect(tmp_path / "replacement")) as db, db:
            db.execute("create table field_images(digest text primary key, data blob)")
            db.execute("insert into field_images values(?,?)", (digest, blob))
        (tmp_path / "replacement").replace(ledger)
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("attach database ? as mes", (str(ledger),))
            bad = line.unreadable_photos(db, [digest])
            if blob == data:
                assert not bad
            else:
                with pytest.raises(routes.ApiV2Error) as error:
                    line._review_bytes(db, dict(photoHash=digest, fieldImageAvailable=True))
                assert error.value.code == "review_origin_changed"
                require(bad == {digest}, str(bad))


def test_line_photo_rekeyed_in_place(tmp_path):
    first, second = png(10), png(20)
    key = hashlib.sha256(first).hexdigest()
    other = hashlib.sha256(second).hexdigest()
    ledger = tmp_path / "ledger"
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ? as mes", (str(ledger),))
        db.execute("create table mes.field_images(digest text primary key, data blob)")
        line.mark_image_writes(db)
        db.executemany("insert into mes.field_images values(?,?)", [(key, first), (other, second)])
        db.commit()
        assert not line.unreadable_photos(db, [key])
        with closing(sqlite3.connect(ledger)) as writer, writer:
            writer.execute("delete from field_images where digest=?", (key,))
            writer.execute("update field_images set digest=? where digest=?", (key, other))
        with pytest.raises(routes.ApiV2Error) as error:
            line._review_bytes(db, dict(photoHash=key, fieldImageAvailable=True))
        assert error.value.code == "review_origin_changed"
        require(line.unreadable_photos(db, [key]) == {key}, "queue still says readable")


def test_ocr_rule_changes_answer(server, monkeypatch, provision_ocr):
    from backend.engine import ocr_runtime
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project
    app, api = server
    project = _project(app, create(api, "문자 읽기", "text_reading"))
    mid = "job_reader"
    root = Path(project["models_dir"]) / mid
    root.mkdir(parents=True)
    (root / "model_meta.json").write_text(json.dumps(dict(task="text_reading")))
    recipe = root / "recipe.json"

    def change(expected):
        recipe.write_text(json.dumps(dict(automatic=True, regions=[dict(rule=dict(expected=expected))],
                                          threshold=.99, provider="cpu", policyVersion=3)))

    change("B")
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done", ocr=True)
        state.update(activeModelId=mid, designationHistory=[dict(modelId=mid, at="2026-01-01T00:00:00+00:00")])
        model_binding.record(state, mid, model_binding.identity(project, mid), "reader")
    monkeypatch.setattr(ocr_runtime, "load", lambda *_: (None, None, None))
    monkeypatch.setattr(ocr_runtime, "detect", lambda *_: [[0, 0, 10, 10]])
    monkeypatch.setattr(ocr_runtime, "recognize", lambda *_: ("A", [.999]))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    seen = []
    original = inspection_evidence.evidence

    def between(data, spec, result, identity):
        seen.append(result["verdict"])
        if len(seen) == 1:
            change("A")
        return original(data, spec, result, identity)

    monkeypatch.setattr(inspection_evidence, "evidence", between)
    rows = submit(api, project, mid)
    assert seen[0] == "NG", rows
    require(seen[1] != "OK", str((seen, rows)))


def test_legacy_pt_path_swap(server, operating, monkeypatch):
    import torch
    from backend.engine import trainer, annotation_storage

    project, mid, root = operating
    (root / "classifier.onnx").unlink()
    other = root.with_name("temporary")
    saved = root.with_name("original")
    other.mkdir()

    def network(**kwargs):
        return torch.nn.Sequential(torch.nn.AdaptiveAvgPool2d(1), torch.nn.Flatten(), torch.nn.Linear(3, 2))

    monkeypatch.setattr(trainer, "create_classification_model", network)
    for folder, bias in [(root, [9., 0.]), (other, [0., 9.])]:
        model = network()
        with torch.no_grad():
            model[-1].weight.zero_()
            model[-1].bias.copy_(torch.tensor(bias))
        torch.save(dict(model_state_dict=model.state_dict(), classes=["NG", "OK"]), folder / "best_model.pt")
        (folder / "model_meta.json").write_text(json.dumps(dict(classes=["NG", "OK"])))
    allow_pass(monkeypatch)
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    monkeypatch.setattr(annotation_storage, "request_project_root", lambda: Path(project["project_dir"]))
    monkeypatch.setattr(routes, "_server_device", lambda *_: "cpu")
    model_binding.load(project, mid)
    before = inspection_evidence.runtime_stamp(root)
    predict = routes._predict
    calls = []

    def swap(*a, **kw):
        second = bool(calls)
        if second:
            root.rename(saved)
            other.rename(root)
        try:
            result = predict(*a, **kw)
            calls.append(result["prediction"])
            return result
        finally:
            if second:
                root.rename(other)
                saved.rename(root)

    monkeypatch.setattr(routes, "_predict", swap)
    rows = submit(server[1], project, mid)
    assert calls and calls[0] == "NG" and before == inspection_evidence.runtime_stamp(root), rows
    require(rows[1].get("prediction") != "OK", str((calls, rows)))


@pytest.fixture
def quiet_watch(tmp_path, tmp_path_factory, monkeypatch):
    import time
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import mark_designated

    folder = tmp_path_factory.mktemp("share") / "input"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(folder)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection, "Detector", lambda *a: object())
    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, task="detection")
        mark_designated(tmp_path / "projects", pid, "test")
        base = "/api/v2/projects/" + pid
        (folder / "part.png").write_bytes(picture(10))
        response = api.post(base + "/models/test/inspections/watch",
                            json=dict(folder="cam", publication="rename", quietSeconds=120))
        response.raise_for_status()
        run = base + "/inspections/" + response.json()["id"]
        deadline = time.monotonic() + 30
        while not api.get(run).json()["queueLength"]:
            assert time.monotonic() < deadline
            time.sleep(.05)
        yield api, folder, base, run


def test_stop_during_quiet_period(quiet_watch):
    api, folder, base, run = quiet_watch
    # The photo is on record before its copy is made.
    until(lambda: (folder / "part.png").stat().st_nlink == 2)
    (folder / "part.png").unlink()
    api.post(run + "/cancel").raise_for_status()
    ended = terminal(api, run)
    assert ended["state"] == "aborted", ended
    records = api.get(base + "/decisions").json()["items"]
    require(ended["total"] == 1 and len(records) == 1, str((ended["total"], ended["queueLength"], records)))


@pytest.mark.parametrize("view", [pytest.param("all", marks=defect(
    "D21: the screen also asks for the closed records (verdict=HANDLED), these three do not")), "changes"])
def test_handled_row_for_the_review_screen(unsecured, quiet_watch, view):
    import time

    api, folder, _, run = quiet_watch
    (folder / "part.png").unlink()
    deadline = time.monotonic() + 30
    while api.get(run).json()["processed"] != 1:
        assert time.monotonic() < deadline
        time.sleep(.05)
    api.post(run + "/cancel").raise_for_status()
    before = terminal(api, run)
    assert before["reviewCount"] == 1
    photos = run + "/photos"
    closed = api.post(photos + "/1/handled", json=dict(note="부품을 따로 보관함"))
    closed.raise_for_status()
    after = api.get(run).json()
    assert after["reviewCount"] == 0 and after["counts"] == before["counts"]
    undo = api.delete(photos + "/1/decision", params=dict(revision=1, policyRevision=after["policyRevision"]))
    assert undo.status_code == 409 and undo.json()["code"] in {"revision_conflict", "no_decision"}, undo.text
    row, = api.get(photos).json()["items"]
    assert row["handled"]["note"] == "부품을 따로 보관함" and row["decision"] is None
    if view == "changes":
        # This is a request for a row refresh, never for a human verdict.
        cursor = before["decisionVersion"]
        updates = api.get(photos, params=dict(changedAfter=cursor)).json()["items"]
        require(after["decisionVersion"] > cursor and any(r["id"] == 1 and r.get("handled") for r in updates),
                str((cursor, after["decisionVersion"], updates)))
    else:
        # Reproduce useRunRows('all') on a cold cache. Keep the pending-only query intact.
        groups = {v: api.get(photos, params=dict(verdict=v, current=True)).json()["items"]
                  for v in ("REVIEW", "OK", "NG")}
        require(any(r["id"] == 1 for rows in groups.values() for r in rows), str(groups))


def test_applied_check_falls_out_of_status(server, operating, fake_openvino, monkeypatch):
    project, mid, root = operating
    api = server[1]
    pid = project["id"]
    original = acceleration.compare

    def stricter(*args):
        _, _, rs, ac = original(*args)
        return ["stricter"], -.1, rs, ac

    monkeypatch.setattr(acceleration, "compare", stricter)
    start = api.post(url(pid, mid, "/checks"), json=dict(runtime="openvino"))
    assert start.status_code == 202, start.text
    report = finish(api, pid, mid, start.json())
    assert report["state"] == "passed", report
    reply = api.put(url(pid, mid), json=dict(runtime="openvino", checkId=report["id"]))
    # Ruling P4-2 of 2026-12-23: no runtime can be applied in this version, so no applied check can fall out of it.
    # What followed here (a PUT with 200, then the photos of the applied check beside ten newer ones) has no subject.
    assert reply.status_code == 409 and reply.json()["code"] == "measurement_only", reply.text
    assert api.get(url(pid, mid)).json()["earlierApproval"] is None


def test_detector_threshold_swapped_at_freeze(server, monkeypatch):
    from backend.engine.getitune_detection import Detector
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project
    app, api = server
    project = _project(app, create(api, task="detection"))
    mid = "job_detector"
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
        state.update(activeModelId=mid, review_threshold=None)
    root = Path(project["models_dir"]) / mid
    root.mkdir(parents=True, exist_ok=True)
    (root / "detector.onnx").write_bytes(b"fixture")
    (root / "getitune-input.json").write_text("{}")
    meta = root / "model_meta.json"
    original = json.dumps(dict(confidence=.4, classes=["NG"]))
    meta.write_text(original)
    model_binding.load(project, mid)

    def box(self, image, minimum_score):
        self.overflow_score = None
        assert minimum_score <= .5
        return [dict(cls="NG", x=2, y=2, w=10, h=10, confidence=.5)]

    monkeypatch.setattr(Detector, "predict", box)
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    freeze = inspection.run_policy

    def temporary(*a, **kw):
        meta.write_text(json.dumps(dict(confidence=.6, classes=["NG"])))
        try:
            return freeze(*a, **kw)
        finally:
            meta.write_text(original)

    control = routes._predict(None, project, mid, png(10), "10.png",
                              policy_state=inspection.freeze_policy(project, mid)["policyState"])
    assert (control["threshold"], control["verdict"]) == (.4, "NG")
    seen = []
    evidence = inspection_evidence.evidence

    def note(data, spec, result, identity):
        seen.append((result.get("threshold"), result["verdict"], result.get("reason")))
        return evidence(data, spec, result, identity)

    monkeypatch.setattr(inspection_evidence, "evidence", note)
    monkeypatch.setattr(inspection, "run_policy", temporary)
    submit(api, project, mid, (10,))
    assert model_binding.unchanged(project, mid) and len(seen) == 1
    require(seen[0][:2] == (.4, "NG") or seen[0][2] == model_binding.REASON, str(seen))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("result", ["NG", "REVIEW"])
def test_line_change_latches_on_every_verdict(station, monkeypatch, result):
    root = Path(station.project["models_dir"]) / "m"
    write_model(root)
    model_binding.load(station.project, "m")
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    monkeypatch.setattr(inspection, "classifier", lambda *_: Classifier(root))
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: dict(
        modelId="m", task="classification", mode="inspection", classes=["OK", "NG"],
        policyState=dict(normal_label="OK", photos={}), createdAt="2026-12-22T00:00:00+00:00",
        policy=dict(automaticPassSuspended=False, modelCreatedAt="2026-12-21T00:00:00+00:00")))

    def replace(*a, **kw):
        write_model(root, (0, 9))
        return dict(verdict=result, prediction="NG", confidence=.98 if result == "NG" else .55)

    monkeypatch.setattr(routes, "_predict", replace)
    answer = station.send("one")
    assert judged(station, answer) == result and answer["verdict"] != "합격", answer
    write_model(root)
    require(model_binding.changed_at(store.metadata(station.project)[0]) is not None, str(answer["reasons"]))


def test_external_json_tensor_missing_from_earlier_approval(operating, fake_openvino):
    import onnx
    from backend.tests.test_acceleration import apply_record
    project, mid, root = operating
    write_model(root)
    path = root / "classifier.onnx"
    onnx.save_model(graph([9, 0]), path, save_as_external_data=True, location="weights.json", size_threshold=0)
    files = acceleration._graph_files(root)
    assert files.pop("weights.json")
    criteria = dict(digest=acceleration.criterion_digest(store.metadata(project)[0], mid))
    record = apply_record(root, path, files=files, criterion=criteria)
    acceleration._save(project, dict(id=record["checkId"], modelId=mid, runtime="openvino", state="passed"))
    try:
        assert acceleration._criterion_problem(root, record) is None
        (root / "weights.json").write_bytes(np.asarray([0, 9], dtype="<f4").tobytes())
        current = model_files.read(root)
        assert "weights.json" in current.digests
        assert model_files.bind(Classifier(root), current).predict(Image.new("RGB", (32, 32)))[0] == "OK"
        require(inspection_session.record_problem(root, record, current.held(path.name)) is not None,
                str(inspection_session.usage(root)))
    finally:
        with acceleration._db(project) as db, db:
            db.execute("delete from checks where id=?", (record["checkId"],))


def test_duplicate_keeps_first_seen(inbox):
    from datetime import datetime
    for n, shade in enumerate([10, 10, 30]):
        inbox.publish("rename", shade)
        inbox.scan("rename", 1000 + n * 10)
        inbox.scan("rename", 1006 + n * 10)
    assert received(inbox) == [1000, 1020] and watch.duplicate_frames(inbox.db)["skipped"] == 1
    row = dict(inbox.db.execute("select * from watch_skips").fetchone())
    require(1010 in row.values() or datetime.fromisoformat(row["at"]).timestamp() == 1010, str(row))


def test_anomaly_evaluation_scores_changed(server, operating, monkeypatch, tmp_path):
    from backend.api.v2 import image_cache
    project, mid, root = operating
    key = "p_" + "a" * 32
    path = root / (key + ".scores.npy")
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "maps")
    monkeypatch.setattr(routes, "_anomaly_data", lambda *_: (root, [dict(photoId=key, score=.9)], dict(threshold=.5)))
    endpoint = f"/api/v2/projects/{project['id']}/models/{mid}/heatmaps/{key}"
    scores = np.zeros((10, 10), dtype=np.float32)
    scores[:4] = .9
    np.save(path, scores)
    before = server[1].get(endpoint)
    assert before.status_code == 200 and before.content.startswith(b"\x89PNG")
    np.save(path, np.zeros_like(scores))
    after = server[1].get(endpoint)
    require(after.status_code != 200 or after.content == before.content, "the marked region vanished")


def test_detection_evaluation_changes_an_answer(server, monkeypatch):
    from backend.api.v2 import field_evidence
    from backend.engine.getitune_detection import Detector
    from backend.engine.training_recipes import PINNED_WEIGHTS
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project
    app, api = server
    project = _project(app, create(api, task="detection"))
    mid = "job_score"
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
        state.update(activeModelId=mid, review_threshold=None)
    root = Path(project["models_dir"]) / mid
    root.mkdir(parents=True, exist_ok=True)
    (root / "detector.onnx").write_bytes(b"fixture")
    (root / "getitune-input.json").write_text("{}")
    (root / "model_meta.json").write_text(json.dumps(dict(
        confidence=.5, classes=["NG"], recipe="yolox_s", pretrained=True, initialWeightsSha256=PINNED_WEIGHTS["yolox_s"][1])))

    def evaluation(found):
        (root / "detection_evaluation.json").write_text(json.dumps(dict(
            inclusiveCutoff=True, confidenceThreshold=.5, perClass=dict(NG=dict(found=found, missed=10-found)))))

    def no_boxes(self, image, minimum_score):
        self.overflow_score = None
        return []

    monkeypatch.setattr(Detector, "predict", no_boxes)
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    monkeypatch.setattr(field_evidence, "read", lambda *_: dict(field_evidence.empty(), caught=10000))
    evaluation(0)
    files = model_binding.load(project, mid)
    runtime = model_files.bind(Detector(project, mid), files)

    def judge():
        return routes._predict_model(None, project, mid, png(), "part.png", policy_state=dict(review_threshold=None),
                                     runtime=runtime)["verdict"]

    assert judge() == "REVIEW"
    evaluation(10)
    try:
        current = model_binding.load(project, mid)
    except model_binding.Changed:
        return
    require(current.digest != files.digest or judge() != "OK", "unchanged identity allowed a pass")


def test_cache_after_restore_and_second_writer(tmp_path):
    catalog = tmp_path / "v2" / "catalog.sqlite"
    catalog.parent.mkdir()
    project = dict(project_dir=tmp_path)
    path = catalog.with_name("acceleration.sqlite")
    acceleration._save(project, dict(id="one", modelId="m", runtime="openvino", state="passed"))

    def problem():
        return acceleration._check_problem(catalog, "m", "openvino", "one")

    assert problem() is None
    original = path.read_bytes()
    script = """
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("update checks set body=json_set(body,'$.state','refused')")
"""
    subprocess.run([sys.executable, "-c", script, str(path)], check=True, timeout=30)
    assert problem() == "check_unreadable"
    path.write_bytes(original)
    assert problem() is None
    acceleration._save(project, dict(id="two", modelId="m", runtime="openvino", state="refused"))
    assert problem() == "check_superseded"


@pytest.mark.usefixtures("opened_release")
def test_status_without_another_request(station, monkeypatch):
    from backend.api.v2 import line_flights
    monkeypatch.setattr(line_flights, "_evaluation", dict(
        keyId=station.kid, projectId=station.pid, since=line.time.time() - line_flights.STUCK_SECONDS - 1,
        started=line.time.monotonic() - line_flights.STUCK_SECONDS - 1))
    assert any(entry["stopReason"] for entry in station.stopped())


@pytest.mark.usefixtures("opened_release")
def test_keeper_fails_after_connect(tmp_path, monkeypatch):
    from backend.api.v2 import line_keys
    from backend.engine import sqlite_wal

    def fail(*args, **kw):
        raise sqlite3.OperationalError("busy")

    monkeypatch.setattr(sqlite_wal, "use_wal", fail)
    issued = line_keys.issue(tmp_path / "projects", "p", "test", "검사")
    assert issued["id"]
    with closing(sqlite3.connect(tmp_path / "line-keys.sqlite")) as db:
        assert db.execute("select count(*) from keys where revoked=0").fetchone()[0] == 1


def test_line_and_folder_after_normal_only_proof(server, operating, monkeypatch):
    from fastapi import Request
    project, mid, root = operating
    with store.transaction(project) as state:
        state.update(normal_label="OK", designationHistory=[dict(modelId=mid, at="2026-01-01T00:00:00+00:00")])
    write_model(root)
    (root / "classifier.onnx").write_bytes(conditional_graph())
    allow_pass(monkeypatch)
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "black").save(buffer, "PNG")
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("test", {"a": dict(label="OK")}))
    monkeypatch.setattr(acceleration, "_read", lambda *_: buffer.getvalue())
    session_reuse.check(project, mid)
    app, api = server
    request = Request(dict(type="http", app=app, path_params={"project_id": project["id"]}))
    request.state.scoped_project = project
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    fresh = line.evaluate(request, project, mid, png(255), "255.png")
    assert fresh["modelVerdict"] == "NG" and fresh["verdict"] == "불합격", fresh
    rows = submit(api, project, mid, (254, 255))
    assert rows[0]["prediction"] == "NG", rows
    require(rows[1]["verdict"] != "OK", str([(r["prediction"], r["verdict"]) for r in rows]))


@pytest.mark.usefixtures("opened_release")
def test_replay_on_activity_update_error(station, monkeypatch):
    from backend.api.v2 import line_keys
    from backend.tests.test_review_claude_perf_2026_12_22 import REJECT
    monkeypatch.setattr(line, "evaluate", lambda *_: dict(REJECT))
    first = station.send("a", key="retry")
    assert first["verdict"] == "불합격"
    with line_keys.connect(station.folder) as db:
        db.execute("""create trigger no_refresh before update on key_input
                      begin select raise(abort, 'cannot refresh'); end""")
    try:
        try:
            answer = station.send("a", key="retry")
        except sqlite3.IntegrityError as exc:
            assert "cannot refresh" in str(exc) and station.ledger()[0]["verdict"] == "불합격"
            answer = {}
        require(answer.get("decisionId") == first["decisionId"] and answer.get("verdict") == "불합격", str(answer))
    finally:
        with line_keys.connect(station.folder) as db:
            db.execute("drop trigger no_refresh")


@pytest.mark.usefixtures("opened_release")
def test_replay_after_excluding_part_of_photo(station, monkeypatch):
    from backend.api.v2 import inspection_region
    from backend.tests.test_crosscheck_perf_round2_2026_12_22 import allow_initial_pass
    allow_initial_pass(monkeypatch)
    assert station.send("a", key="original")["verdict"] == "합격"
    with store.transaction(station.project) as state:
        store.invalidate_pass_exceptions(state, "test", "영역 변경", changed_rule=False)
        state[inspection_region.KEY] = dict(inspection_region.empty(1),
            exclude=[dict(kind="rect", points=[[.2, .2], [.4, .4]])])
    assert station.send("a", key="new")["verdict"] == "재검"
    try:
        answer = station.send("a", key="original")
    except routes.ApiV2Error as exc:
        assert exc.status == 409
        return
    require(answer["verdict"] != "합격", str(answer["reasons"]))


@pytest.mark.usefixtures("opened_release")
def test_line_commit_observes_model_stop(station, monkeypatch):
    from backend.tests.test_crosscheck_perf_round2_2026_12_22 import allow_initial_pass
    root = Path(station.project["models_dir"]) / "m"
    write_model(root, (0, 9))
    model_binding.load(station.project, "m")
    allow_initial_pass(monkeypatch)
    assert station.send("control")["verdict"] == "합격"
    original = line.record_line

    def stop(*args, **kwargs):
        write_model(root)
        with pytest.raises(model_binding.Changed):
            model_binding.load(station.project, "m")
        return original(*args, **kwargs)

    monkeypatch.setattr(line, "record_line", stop)
    reply = station.send("after")
    assert model_binding.changed_at(store.metadata(station.project)[0])
    assert any(item["decisionId"] == reply["decisionId"] and item["verdict"] == reply["verdict"]
               for item in station.ledger())
    require(reply["verdict"] != "합격", str(reply["reasons"]))


def test_marker_permission_change_after_admission(inbox):
    import time
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000)
    inbox.scan("marker", 1006)
    assert received(inbox) == [1000]
    path = inbox.folder / "part.png"
    for at in [1010, 1020]:
        time.sleep(.02)
        path.chmod(path.stat().st_mode ^ 0o100)
        inbox.scan("marker", at)
        inbox.scan("marker", at + 6)
    status = watch.duplicate_frames(inbox.db)
    assert received(inbox) == [1000]
    require(status["skipped"] == 0 and not status["lastAlertAt"], str(status))
