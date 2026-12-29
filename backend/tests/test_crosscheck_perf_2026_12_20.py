"""Differential probes for the inspection throughput change. All inputs are generated locally."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import io
import json
import os
import sqlite3
import statistics
import threading
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import line_keys, routes, watch
from backend.engine import inspection_session as sessions
from backend.engine.getitune_runtime import Classifier
from backend.tests.release_values import opening
from backend.tests.test_api_v2 import png, server  # noqa: F401


class Regression(AssertionError):
    """Mismatch in the final comparison."""


def same(actual, expected):
    if actual != expected:
        raise Regression(f"{actual!r} != {expected!r}")


def graph(logits):
    from onnx import TensorProto, helper, numpy_helper

    body = helper.make_graph(
        [helper.make_node("Identity", ["bias"], ["y"])], "fixture",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, 32, 32])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 2])],
        [numpy_helper.from_array(np.array([logits], dtype=np.float32), "bias")])
    model = helper.make_model(body, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    return model


@pytest.fixture
def model(tmp_path, monkeypatch):
    pytest.importorskip("onnx")
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")
    monkeypatch.setattr(routes, "_model", lambda *_: {})
    monkeypatch.setattr(routes, "_field_policy", lambda *_: dict(
        effectiveThreshold=.8, effectiveDefectThreshold=.8, reviewAllNormal=False))
    write_model(tmp_path, input_size=[32, 32], mean=[0] * 3, std=[1] * 3,
                passGate=dict(cutoff=.8, normalClass="OK"))
    path = tmp_path / "classifier.onnx"
    path.write_bytes(graph([0, 9]).SerializeToString())
    return path


def judge(path, *, fresh=False, data=None, normal="OK"):
    runtime = Classifier(path.parent)
    if fresh:
        runtime.__dict__["session"] = sessions.Session(path, None)  # cd6d49c2c
    result = routes._predict_model(None, dict(task="classification", models_dir=path.parent.parent),
                                   path.parent.name, data if data is not None else png(), "frame.png",
                                   policy_state=dict(normal_label=normal, photos={}), runtime=runtime)
    return result["verdict"], result["confidence"]


def test_same_stat_graph_cannot_pass_a_reject(model):
    assert judge(model)[0] == "OK"
    before = model.stat()
    model.write_bytes(graph([4, 0]).SerializeToString())
    os.utime(model, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert model.stat().st_size == before.st_size
    expected = judge(model, fresh=True)
    assert expected[0] == "NG"
    same(judge(model), expected)


def test_replaced_external_tensor(model):
    import onnx
    onnx.save_model(graph([0, 9]), model, save_as_external_data=True, location="tensor", size_threshold=0)
    assert judge(model)[0] == "OK"
    replacement = model.with_name("new")
    replacement.write_bytes(np.asarray([4, 0], dtype="<f4").tobytes())
    replacement.replace(model.with_name("tensor"))
    expected = judge(model, fresh=True)
    assert expected[0] == "NG"
    same(judge(model), expected)


def test_session_options_do_not_alias_weights(model):
    import onnx
    import onnxruntime as ort
    onnx.save_model(graph([0, 9]), model, save_as_external_data=True, location="tensor", size_threshold=0)
    a, b = ort.SessionOptions(), ort.SessionOptions()
    weights = ort.OrtValue.ortvalue_from_numpy(np.array([[4, 0]], dtype=np.float32))
    b.add_external_initializers(["bias"], [weights])
    data = dict(x=np.zeros((1, 3, 32, 32), dtype=np.float32))

    def run(session):
        return session.run(None, data)[0].tolist()

    assert run(sessions.session(model, a)) == [[0, 9]]
    expected = run(sessions.Session(model, b))
    assert expected == [[4, 0]]
    same(run(sessions.session(model, b)), expected)


def test_photo_replacement_relabel_and_concurrent_calls(model):
    out = io.BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (4097, 2048)).save(out, "JPEG", exif=exif)
    photo = out.getvalue()
    expected = judge(model, fresh=True, data=photo)
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda _: judge(model, data=photo), range(2))) == [expected] * 2
    assert judge(model, normal="NG")[0] == "NG"
    for data in (b"broken", photo[:-100]):
        for fresh in (False, True):
            with pytest.raises(routes.ApiV2Error) as error:
                judge(model, fresh=fresh, data=data)
            assert error.value.code == "unreadable"


def test_moved_and_replaced_photo_uses_current_pixels(model):
    from onnx import helper, numpy_helper
    net = graph([0, 9])
    del net.graph.node[:]
    del net.graph.initializer[:]
    net.graph.initializer.extend([
        numpy_helper.from_array(np.array([[30, -30]] * 3, dtype=np.float32), "w"),
        numpy_helper.from_array(np.array([-36, 36], dtype=np.float32), "b")])
    net.graph.node.extend([
        helper.make_node("ReduceMean", ["x"], ["rgb"], axes=[2, 3], keepdims=0),
        helper.make_node("Gemm", ["rgb", "w", "b"], ["y"])])
    model.write_bytes(net.SerializeToString())
    source = model.with_name("frame.png")
    source.write_bytes(png(0))
    assert judge(model, data=source.read_bytes())[0] == "OK"
    moved = source.rename(source.with_suffix(".old"))
    source.write_bytes(png(255))
    assert judge(model, data=source.read_bytes())[0] == "NG"
    source.unlink()
    assert judge(model, data=moved.read_bytes())[0] == "OK"
    with pytest.raises(FileNotFoundError):
        judge(model, data=source.read_bytes())


def test_independent_runs_of_seeded_graph(model):
    from onnx import helper
    net = graph([0, 9])
    del net.graph.node[:]
    del net.graph.initializer[:]
    net.graph.node.append(helper.make_node("RandomUniform", [], ["y"], shape=[1, 2], seed=42., high=10.))
    model.write_bytes(net.SerializeToString())
    expected = judge(model, fresh=True)
    assert judge(model, fresh=True) == judge(model) == expected
    same(judge(model), expected)


def test_sessions_are_not_retained(model, monkeypatch):
    monkeypatch.setattr(sessions, "_reference", lambda *_: object())
    import weakref
    import gc
    entries = []
    for i in range(7):
        path = model.with_name(str(i))
        path.write_bytes(b"graph")
        entries.append(weakref.ref(sessions.session(path)))
    gc.collect()
    assert [entry() for entry in entries] == [None] * 7


def test_warm_line_model_sees_atomic_replacement(model, monkeypatch):
    from backend.api.v2 import line_inference as line
    from backend.engine import patch_runtime

    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(line.store, "metadata", lambda *_: ({},))
    monkeypatch.setattr(line.store, "job_entry", lambda *_: {"created_at": 1})
    monkeypatch.setattr(line.inspection, "freeze_policy", lambda *_: dict(
        mode="classification", policy={}, policyState=dict(normal_label="OK", photos={})))
    monkeypatch.setattr(line.inspection, "classifier", lambda *_: Classifier(model.parent))
    monkeypatch.setattr(patch_runtime, "load", lambda *_: None)
    project = dict(models_dir=model.parent.parent, task="classification")
    photo = Image.new("RGB", (32, 32))

    def current():
        return line.prepare_line_model(None, project, model.parent.name)[1].predict(photo)

    assert current()[0] == "OK"
    alternate = model.with_suffix(".new")
    alternate.write_bytes(graph([4, 0]).SerializeToString())
    alternate.replace(model)
    fresh = Classifier(model.parent).predict(photo)
    assert fresh[0] == "NG"
    same(current(), fresh)
    monkeypatch.setattr(line.store, "job_entry", lambda *_: {})
    with pytest.raises(ValueError, match="training_history_unavailable"):
        current()


@pytest.fixture
def intake(tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    source = folder / "frame.png"
    marker = folder / "frame.png.ready"
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key, name text, result text)")

        def scan(at, publication):
            options = watch.Watch(folder="input", publication=publication, maxAttempts=1).model_dump()
            monkeypatch.setattr(watch, "time", SimpleNamespace(time=lambda: at))
            watch.scan(tmp_path, db, folder, options, {".png"}, 10**7)

        def publish(data):
            temp = folder / "frame.tmp"
            temp.write_bytes(data)
            temp.replace(source)
            marker.touch()
        yield db, source, publish, scan


@pytest.mark.parametrize("mode", ["rename", "marker"])
def test_upgrade_preserves_first_seen(intake, mode):
    db, source, publish, scan = intake
    publish(png())
    # Old scans stored due = first sighting (1000) + quietSeconds (5) for every mode.
    db.execute("insert into arrivals values(?,?,1005,0,0,null)",
               (source.name, json.dumps(watch.signature(source.stat()))))
    db.commit()
    scan(1006, mode)
    received, = db.execute("select receivedAt from snapshots").fetchone()
    same(received, 1000)


def test_first_seen_survives_scan_interruption(intake, monkeypatch):
    db, _, publish, scan = intake
    publish(png())
    walk = os.fwalk

    def interrupted(*args, **kwargs):
        yield from walk(*args, **kwargs)
        raise OSError("scan interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fwalk", interrupted)
        with pytest.raises(OSError, match="scan interrupted"):
            scan(1000, "settled")
    db.rollback()
    scan(1006, "settled")
    scan(1012, "settled")
    received, = db.execute("select receivedAt from snapshots").fetchone()
    same(received, 1000)


@pytest.mark.parametrize("mode", ["rename", "marker"])
@pytest.mark.parametrize("initial", ["truncated", "complete"])
def test_same_name_republication_judges_every_photo(intake, mode, initial):
    # Ruling of 2026-12-22, in place of the record without an inspection decided earlier that day: "secure each
    # publication when it is first seen ... and inspect every secured one."
    db, source, publish, scan = intake
    earlier = png()[:-24] if initial == "truncated" else png()
    publish(earlier)
    scan(1000, mode)
    scan(1000.25, mode)
    publish(png(150))
    scan(1001, mode)
    scan(1006, mode)
    scan(1007, mode)
    rows = list(db.execute("select id,result,receivedAt from photos join snapshots on pid=id order by id"))
    same([(source.parent.parent / str(pid)).read_bytes() for pid, _, _ in rows], [earlier, png(150)])
    same([seen for _, _, seen in rows], [1000, 1001])
    first, last = [row[1] for row in rows]
    same(last, None)  # waits for the model like any other photo
    if initial == "complete":
        same(first, None)
    else:
        broken = json.loads(first)
        same(broken["verdict"], "REVIEW")
        assert broken["processingError"] and broken["processingError"] not in watch.WITHOUT_PHOTO


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("event", ["200", "401", "429", "switch", "error"])
def test_line_event_requires_durable_commit(tmp_path, monkeypatch, event):
    directory = tmp_path / "projects"
    issued = line_keys.issue(directory, "p", "admin", "검사")
    kid = issued["id"]
    monkeypatch.setattr(line_keys, "time", SimpleNamespace(time=lambda: 12345))
    if event == "429":
        with line_keys.connect(directory) as db:
            db.execute("update keys set window=?,used=120", (12345 // 60,))
    if event == "switch":
        line_keys.record_photo(directory, kid, "a", 1)
    original = line_keys.connect
    levels = []

    @contextmanager
    def observed(*args, **kwargs):
        with original(*args, **kwargs) as db:
            yield db
            if db.in_transaction:
                levels.append(db.execute("pragma synchronous").fetchone()[0])

    monkeypatch.setattr(line_keys, "connect", observed)
    if event == "switch":
        line_keys.record_photo(directory, kid, "b", 2)
        query = "select model from key_model_switches"
        expected = "b"
    elif event == "error":
        line_keys.set_error(directory, kid, 2, "오류")
        query = "select message from key_errors"
        expected = "오류"
    else:
        secret = "invalid" if event == "401" else issued["key"]
        assert line_keys.authorize(directory, "p", secret)[0] == int(event)
        query = "select event from audit order by rowid desc"
        expected = event
    with original(directory) as db:
        assert db.execute(query).fetchone()[0] == expected
    assert levels
    same(all(level >= 2 for level in levels), True)


@pytest.mark.usefixtures("opened_release")
def test_revoke_and_issue_survive_process_exit(tmp_path):
    # Exit without closing the keeper. This checks crash recovery, not a power cut.
    import subprocess
    import sys
    code = """
import os, sys
from pathlib import Path
from backend.api.v2 import line_keys as keys
directory = Path(sys.argv[1])
old = keys.issue(directory, "p", "admin", "A")
keys.authorize(directory, "p", old["key"])
new = keys.issue(directory, "p", "admin", "B")
assert keys.revoke(directory, "p", old["id"], "admin")
with keys.connect(directory) as db:
    assert db.execute("pragma synchronous").fetchone()[0] >= 2
os._exit(0)
"""
    directory = tmp_path / "projects"
    subprocess.run([sys.executable, "-c", opening() + code, str(directory)], check=True, timeout=60)
    assert {r["name"]: r["revoked"] for r in line_keys.list_keys(directory, "p")} == {"A": True, "B": False}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("changed", [True, False])
def test_overlapping_line_photo_retains_busy_hold(server, monkeypatch, changed):
    from fastapi import Request, UploadFile
    from backend.api.v2 import decision_records, line_inference as line, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    facts = dict(split="test", defects=30, missed=0)
    monkeypatch.setattr(line.designation, "stored_pass_facts", lambda *_: facts.copy())
    photo = png()

    def submit(part):
        request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
        request.state.scoped_project = project
        request.state.line_key_id = "test"
        return line.infer(pid, "operating", request, UploadFile(io.BytesIO(photo), filename="p.png"),
                          timeoutSeconds=10, partId=part)

    def overlap(workers, *, inject=False):
        facts["missed"] = 0
        monkeypatch.setenv("MODU_LINE_INFERENCE_WORKERS", str(workers))
        slots = workers if inject else line._executor._max_workers
        started, release = threading.Event(), threading.Event()

        def evaluate(*_):
            if not started.is_set():
                started.set()
                assert release.wait(10)
            return dict(verdict="합격", modelVerdict="OK", reasons=["OK"], score=.99)

        with ThreadPoolExecutor(slots) as pool, ThreadPoolExecutor(1) as caller:
            monkeypatch.setattr(line, "_executor", pool)
            monkeypatch.setattr(line, "_slot", threading.BoundedSemaphore(slots))
            monkeypatch.setattr(line, "evaluate", evaluate)
            first = caller.submit(submit, "a")
            try:
                assert started.wait(5)
                if changed:
                    facts["missed"] = 1
                second = submit("b")
            finally:
                release.set()
            assert first.result()["partId"] == "a" and second["partId"] == "b"
            if changed:
                assert first.result()["verdict"] == "재검"
                assert first.result()["reasons"] == ["pass_candidate_held"]
            # The score is in the ledger only: no answer to a line has it.
            with decision_records.connection(store.v2_dir(project)) as db:
                kept, = db.execute("select json_extract(body,'$.score') from mes.decisions where id=?",
                                   (second["decisionId"],)).fetchone()
            return second["verdict"], second["reasons"], kept

    original = overlap(1)
    assert original == ("재검", ["inference_busy"], None)
    concurrent = overlap(2)
    same(concurrent, original)
    if changed:
        # Exercise the final gate independently even though two workers cannot be configured.
        assert overlap(2, inject=True) == ("재검", ["pass_candidate_held"], .99)


@pytest.fixture
def bench(monkeypatch):
    import sys
    monkeypatch.setattr(sys, "path", sys.path.copy())
    from scripts.rebuild import measure_inspection_throughput
    monkeypatch.syspath_prepend(str(measure_inspection_throughput.HERE))
    return measure_inspection_throughput


@pytest.mark.usefixtures("opened_release")
def test_resume_cannot_hide_inflight_failure(server, monkeypatch):
    from fastapi import Request
    from backend.api.v2 import line_flights, line_inference as line, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    directory = app.state.project_dir
    kid = line_keys.issue(directory, pid, "admin", "검사", monitor=True)["id"]
    line_keys.set_error(directory, kid, 1, "이전 오류")
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    monkeypatch.setattr(line, "prepare_line_model", lambda *_: None)
    monkeypatch.setattr(line_keys, "time", SimpleNamespace(time=lambda: 3))

    def attempt(slots):
        monkeypatch.setenv("MODU_LINE_INFERENCE_WORKERS", str(slots))
        with line_flights.request(kid):  # a photo of this line is being inspected
            try:
                return line.resume_inference_key(pid, kid, request)
            except routes.ApiV2Error as exc:
                assert exc.code == "inference_busy"
                return False

    assert not attempt(1)
    assert not attempt(2)
    # Inspection received at t=2 finishes after the resume at t=3.
    line_keys.set_error(directory, kid, 2, "새 오류")
    with line_keys.connect(directory) as db:
        same(db.execute("select at,message from key_errors where id=?", (kid,)).fetchone(), (2, "새 오류"))


@pytest.mark.parametrize("write", [False, True])
def test_timer_counts_only_commits(bench, write):
    timers = __import__("stage_timers")
    with closing(sqlite3.connect(":memory:", factory=timers.TimedConnection)) as db:
        db.execute("create table probe(n)")
        start = timers.time.perf_counter()
        try:
            with db:
                if write:
                    db.execute("insert into probe values(1)")
                    raise ValueError
                db.execute("select * from probe").fetchall()
        except ValueError:
            pass
        assert not db.execute("select * from probe").fetchall()
        events = timers.window(start, timers.time.perf_counter())
        same(sum(name.startswith("commit@") for name, *_ in events), 0)


def test_even_latency_median(bench):
    times = list(range(12))
    same(bench.stats(times)["median"], statistics.median(times))


def test_line_stage_window_excludes_warmup(bench):
    timers = __import__("stage_timers")
    response = SimpleNamespace(status_code=200, headers={})

    def post(*_, **kwargs):
        return response

    post = timers.wrap(post, "inference")
    requests = SimpleNamespace(post=post, Session=lambda: SimpleNamespace(headers={}, post=post))
    measure = bench.Measure(SimpleNamespace(base="", requests=requests), {"t": dict(project="p", key="")},
                            [b""], SimpleNamespace(line=12))
    measure.prior_runs = lambda task: 0
    run = measure.scenario("line", "t", 1, lambda: measure.line("t", 1))
    assert run["requests"] == 12
    same(run["stages"]["inference"]["calls"], 12)


def test_report_distinguishes_rate_refusals(bench, tmp_path, capsys):
    run = dict(scenario="line", task="t", concurrency=1, requests=12, requestsPerMinute=999,
               latency=bench.stats([.001] * 12), reasons={"429": 12}, stages={}, loadBefore=[1])
    result = tmp_path / "result.json"
    result.write_text(json.dumps(dict(label="run", runs=[run])))
    bench.report(SimpleNamespace(inputs=[result]))
    output = capsys.readouterr().out
    same("429" in output or "오류" in output, True)


def test_carry_across_upgrade(tmp_path, monkeypatch):
    from backend.api.v2 import carried, decision_records, inspection_evidence as evidence

    write_model(tmp_path)
    # File digests from cd6d49c2c. All other files, versions, policies and result fields stay fixed.
    original = {
        "inspection_session.py": "60646c3f6384cad72bb9e407070f6f1dcdac9b318c1527acccaf93231c825d83",
        "getitune_detection.py": "61ac8bba85f021eeda68e8168de18ccdae13404576e640123166b54a6b94b912",
        "routes.py": "971c181a750ab2fea17e48a96e2b064d5c99f3472fbb3923722b3ac6afd94fb0",
    }
    digest = evidence.digest
    with monkeypatch.context() as old:
        old.setattr(evidence, "digest", lambda parts: digest([parts[0] | original, *parts[1:]]))
        old_id = evidence.runtime_identity(tmp_path)
    spec = dict(modelId="m", policyState={}, policy={}, mode="classification", classes=["NG", "OK"])
    result = dict(verdict="OK", confidence=.99)
    previous = evidence.evidence(png(), spec, result, old_id)
    current = evidence.evidence(png(), spec, result, evidence.runtime_identity(tmp_path))
    with decision_records.connection(tmp_path) as db:
        carried.schema(db)
        db.execute("insert into mes.photo_decisions values('run',1,?,'p.png','NG',1,0,0,?)",
                   (previous["pixels"], previous["fingerprint"]))

        def lookup(details):
            return carried.standing(db, details["pixels"], "p.png", trial=False, sorting=False,
                                    fingerprint=details["fingerprint"])["kind"]

        assert lookup(previous) == "carry"
        assert previous["fingerprint"] != current["fingerprint"]
        same(lookup(current), "reject")
        same(lookup(previous), "carry")


def test_setup_preserves_unrelated_files(tmp_path, bench, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    sentinel = work / "unrelated"
    sentinel.write_bytes(b"keep")

    class Stop(Exception):
        pass

    def stop(*args, **kwargs):
        raise Stop

    monkeypatch.setitem(__import__("sys").modules, "measure_model_timing", SimpleNamespace())
    monkeypatch.setattr(bench, "Server", stop)
    try:
        bench.setup(SimpleNamespace(work=work))
    except (Stop, FileExistsError, ValueError, SystemExit):
        pass
    same(sentinel.exists(), True)


def test_watch_latency_starts_at_publication(bench, tmp_path, monkeypatch):
    now = [0.]
    monkeypatch.setattr(bench, "time", SimpleNamespace(
        perf_counter=lambda: now[0], sleep=lambda seconds: None))
    replace = os.replace

    def publish(source, target):
        now[0] += 3.
        replace(source, target)

    monkeypatch.setattr(bench, "os", SimpleNamespace(replace=publish))

    def call(api, method, path, **kwargs):
        if method == "GET":
            now[0] += 1.
            return dict(state="done", processed=1)
        return dict(id="j")

    for side in ("in", "out"):
        (tmp_path / "folders" / f"t-{side}-0").mkdir(parents=True)
    measure = bench.Measure(SimpleNamespace(client=lambda: None, call=call), {"t": dict(project="p", model="m")},
                            [b"frame"], SimpleNamespace(work=tmp_path, watch=1, watch_timeout=10))
    output = measure.watch("t", 1, 5, "rename")
    same(output["latencyFromWrite"]["median"], 1.)


@pytest.mark.usefixtures("opened_release")
def test_revoke_forces_sync_on_normal_default_wal_build(tmp_path, monkeypatch):
    directory = tmp_path / "projects"
    key = line_keys.issue(directory, "p", "admin", "검사")
    connect = sqlite3.connect
    levels = []

    class Connection(sqlite3.Connection):
        def __exit__(self, *args):
            if self.in_transaction:
                levels.append(self.execute("pragma synchronous").fetchone()[0])
            return super().__exit__(*args)

    def normal_default(*args, **kwargs):
        db = connect(*args, **kwargs, factory=Connection)
        if db.execute("pragma journal_mode").fetchone()[0] == "wal":
            db.execute("pragma synchronous=normal")
        return db

    monkeypatch.setattr(line_keys.sqlite3, "connect", normal_default)
    replacement = line_keys.issue(directory, "p", "admin", "교체")
    assert line_keys.revoke(directory, "p", key["id"], "admin")
    assert len(levels) == 2
    assert line_keys.authorize(directory, "p", key["key"])[0] == 401
    assert line_keys.authorize(directory, "p", replacement["key"])[0] == 200
    assert levels
    same(all(level >= 2 for level in levels), True)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("failure", [None, "api", "exception"])
def test_commissioning_does_not_clear_production_error(server, monkeypatch, failure):
    from fastapi import Request, UploadFile
    from backend.api.v2 import decision_records, line_inference as line, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    kid = line_keys.issue(app.state.project_dir, pid, "admin", "검사", monitor=True)["id"]
    line_keys.set_error(app.state.project_dir, kid, 1, "오류")
    run = "0123456789abcdef"
    with decision_records.connection(store.v2_dir(project)) as db:
        line.line_commissioning.change(db, kid, None, run, 60)
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = kid

    def evaluate(*_):
        if failure == "api":
            raise routes.ApiV2Error(409, "model_not_ready", "준비 중")
        if failure:
            raise RuntimeError
        return dict(verdict="재검", reasons=["low_confidence"])

    monkeypatch.setattr(line, "evaluate", evaluate)
    item = line.infer(pid, "operating", request, UploadFile(io.BytesIO(png()), filename="p.png"),
                      timeoutSeconds=10, commissioningRun=run)
    reason = {None: "low_confidence", "api": "model_not_ready", "exception": "processing_failed"}[failure]
    assert item["commissioningRun"] == run and item["reasons"] == [reason]
    with line_keys.connect(app.state.project_dir) as db:
        same(db.execute("select at,message from key_errors where id=?", (kid,)).fetchone(), (1, "오류"))


@pytest.mark.parametrize("mutation", [dict(verdict="OK"), dict(score=-1.)], ids=["verdict", "score"])
def test_equivalence_oracle_catches_changed_verdict_and_score(tmp_path, monkeypatch, mutation):
    pytest.importorskip("onnx")
    from backend.tests import test_inspection_throughput_equivalence as original

    calls = []
    predict = routes._anomaly_predict

    def changed(*args, **kwargs):
        result = predict(*args, **kwargs)
        calls.append(result["verdict"])
        return dict(result, **mutation)

    original.test_anomaly_results_and_overlay_files_are_unchanged_without_the_second_encoding(
        tmp_path / "control", None, monkeypatch)
    monkeypatch.setattr(routes, "_anomaly_predict", changed)
    try:
        original.test_anomaly_results_and_overlay_files_are_unchanged_without_the_second_encoding(
            tmp_path, None, monkeypatch)
    except AssertionError:
        return
    assert "NG" in calls
    raise Regression("The reference comparison accepted the mutation")


def test_measure_never_removes_a_preexisting_data_directory(tmp_path, bench):
    sentinel = tmp_path / "data" / "unrelated"
    sentinel.parent.mkdir()
    sentinel.write_bytes(b"keep")
    (tmp_path / "setup.json").write_text(json.dumps({"anomaly": {"project": "p"}}))
    with pytest.raises(ValueError):
        bench.measure(SimpleNamespace(work=tmp_path, tasks="anomaly"))
    assert sentinel.read_bytes() == b"keep"
    (tmp_path / "pristine").mkdir()
    with pytest.raises(FileExistsError):
        bench.measure(SimpleNamespace(work=tmp_path, tasks="anomaly"))
    assert sentinel.read_bytes() == b"keep"


def test_timer_records_successful_transactions_once(bench):
    timers = __import__("stage_timers")
    with closing(sqlite3.connect(":memory:", factory=timers.TimedConnection)) as db:
        db.execute("create table probe(n)")
        start = timers.time.perf_counter()
        with db:
            db.execute("insert into probe values(1)")
        with db:
            db.execute("insert into probe values(2)")
            db.commit()
        db.commit()
        events = timers.window(start, timers.time.perf_counter())
        assert sum(name.startswith("commit@") for name, *_ in events) == 2


@pytest.mark.usefixtures("opened_release")
def test_resume_waits_for_error_persistence(server, monkeypatch):
    from fastapi import Request, UploadFile
    from backend.api.v2 import line_inference as line, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    directory = app.state.project_dir
    kid = line_keys.issue(directory, pid, "admin", "검사", monitor=True)["id"]
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = kid
    request.state.line_received_at = 2
    write = line_keys.set_error

    def during_write(*args):
        with pytest.raises(routes.ApiV2Error) as exc:
            line.resume_inference_key(pid, kid, request)
        assert exc.value.code == "inference_busy"
        write(*args)

    def fail(*_):
        raise routes.ApiV2Error(409, "model_not_ready", "준비 중")

    monkeypatch.setattr(line, "evaluate", fail)
    monkeypatch.setattr(line_keys, "set_error", during_write)
    item = line.infer(pid, "operating", request, UploadFile(io.BytesIO(png()), filename="p.png"),
                      timeoutSeconds=10)
    assert item["reasons"] == ["model_not_ready"]
    assert item["reasonDetails"] == [dict(  # R359: a sentence, not only the code
        code="model_not_ready", message="학습이 끝나지 않았거나 학습 결과 파일이 없는 모델이어서 판정하지 않았습니다.")]
    with line_keys.connect(directory) as db:
        assert db.execute("select at,message from key_errors where id=?", (kid,)).fetchone() == (2, "준비 중")
