"""Second review of the inspection-time fixes. All inputs are generated locally."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import io
import json
import os
import sqlite3
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import line_flights, line_inference as line, line_keys, operations_status, routes, store
from backend.engine import inspection_session as sessions
from backend.tests.release_values import opening
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_operating_model import _project


class Regression(AssertionError):
    """The final comparison of a reproduction failed, not its preparation."""


def expect(condition, message):
    if not condition:
        raise Regression(message)


@pytest.fixture
def station(server, monkeypatch):
    """One monitored line key on a project with an operating model, and a way to send a photo with it."""
    from fastapi import Request, UploadFile
    app, api = server
    pid = create(api)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    folder = app.state.project_dir
    kid = line_keys.issue(folder, pid, "admin", "검사", monitor=True)["id"]

    class Station:
        def __init__(self):
            self.project, self.pid, self.kid, self.folder = project, pid, kid, folder

        def request(self):
            request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
            request.state.scoped_project = project
            request.state.line_key_id = kid
            request.state.line_received_at = time.time()
            return request

        def send(self, part, *, timeout=10, key=None):
            return line.infer(pid, "operating", self.request(), UploadFile(io.BytesIO(png()), filename="p.png"),
                              timeoutSeconds=timeout, partId=part, idempotency_key=key)

        def error(self):
            with line_keys.connect(folder) as db:
                row = db.execute("select message from key_errors where id=?", (kid,)).fetchone()
            return row and row[0]

        def stopped(self):
            """What the operations screen and the alert mail say about this line."""
            return [row for kind, row in operations_status.stopped_inputs(operations_status.status(project))
                    if kind == "line"]

        def ledger(self):
            from backend.api.v2 import decision_records
            with decision_records.connection(store.v2_dir(project)) as db:
                return [json.loads(body) for (body,) in db.execute("select body from mes.decisions")]

    with ThreadPoolExecutor(1) as pool:
        monkeypatch.setattr(line, "_executor", pool)
        monkeypatch.setattr(line, "_slot", threading.BoundedSemaphore(1))
        yield Station()


REJECT = dict(verdict="불합격", modelVerdict="NG", reasons=["NG"], score=.99)


# ------------------------------------------------------------------------------------------- the single worker

@pytest.mark.usefixtures("opened_release")
def test_a_stuck_worker_is_reported_to_people(station, monkeypatch):
    release = threading.Event()

    def stuck(*_):
        assert release.wait(30)
        return dict(REJECT)

    monkeypatch.setattr(line, "evaluate", stuck)
    try:
        assert station.send("a", timeout=.05)["reasons"] == ["timeout"]
        assert not station.stopped()  # one slow photo is not a stopped line
        monkeypatch.setattr(line_flights, "STUCK_SECONDS", .3)
        time.sleep(.5)
        assert station.send("b")["reasons"] == ["inference_busy"]
        stopped = station.stopped()
        expect(stopped and stopped[0]["stopReason"], "every part is answered 재검 and the line is shown as running")
    finally:
        release.set()
    line._executor.submit(lambda: None).result(10)
    monkeypatch.setattr(line, "evaluate", lambda *_: dict(REJECT))
    assert station.send("c")["verdict"] == "불합격"
    assert not station.stopped()  # the line works again, without anyone clearing the notice


@pytest.mark.usefixtures("opened_release")
def test_an_ordinary_overlap_is_not_reported_as_a_stopped_line(station, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow(*_):
        started.set()
        assert release.wait(30)
        return dict(REJECT)

    monkeypatch.setattr(line, "evaluate", slow)
    with ThreadPoolExecutor(1) as caller:
        first = caller.submit(station.send, "a")
        try:
            assert started.wait(10)
            assert station.send("b")["reasons"] == ["inference_busy"]
        finally:
            release.set()
        assert first.result()["verdict"] == "불합격"
    assert not station.stopped()


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("failure", [RuntimeError, MemoryError, TimeoutError, sqlite3.OperationalError, SystemExit,
                                     routes.ApiV2Error])
def test_the_slot_is_free_again_after_every_failure(station, monkeypatch, failure):
    def fail(*_):
        raise failure(409, "engine_error", "x") if failure is routes.ApiV2Error else failure("x")

    monkeypatch.setattr(line, "evaluate", fail)
    if failure is SystemExit:
        with pytest.raises(SystemExit):
            station.send("a")
    else:
        assert station.send("a")["verdict"] == "재검"
    assert line._slot.acquire(timeout=5)
    with pytest.raises(ValueError):  # released once, not twice
        line._slot.release()
        line._slot.release()


@pytest.mark.usefixtures("opened_release")
def test_the_slot_is_free_again_when_the_worker_cannot_start(station, monkeypatch):
    class Closed:
        def submit(self, *_):
            raise RuntimeError("cannot schedule new futures after shutdown")

    monkeypatch.setattr(line, "_executor", Closed())
    assert station.send("a")["verdict"] == "재검"
    assert line._slot.acquire(blocking=False)


@pytest.mark.usefixtures("opened_release")
def test_the_slot_is_held_until_a_late_worker_ends(station, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(line, "evaluate", lambda *_: release.wait(30) and dict(REJECT))
    try:
        assert station.send("a", timeout=.05)["reasons"] == ["timeout"]
        assert not line._slot.acquire(blocking=False)
    finally:
        release.set()
    assert line._slot.acquire(timeout=10)
    assert [row["reasons"] for row in station.ledger()] == [["timeout"]]  # the late reject is not recorded


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("failures", [1, 99], ids=["once", "always"])
def test_a_judged_part_keeps_its_verdict_and_reason_when_the_key_store_fails(station, monkeypatch, failures):
    """The verdict is known before the line status is written to another store."""
    write, left = line_keys.set_error, [failures]

    def flaky(*args):
        if left[0]:
            left[0] -= 1
            raise sqlite3.OperationalError("database is locked")
        return write(*args)

    monkeypatch.setattr(line_keys, "set_error", flaky)
    monkeypatch.setattr(line, "evaluate", lambda *_: dict(REJECT))
    try:
        item = station.send("a", key="part-a")
    except sqlite3.OperationalError:
        raise Regression(f"the reject was not recorded: {station.ledger()}") from None
    expect((item["verdict"], item["reasons"]) == ("불합격", ["NG"]), f"{item['verdict']} {item['reasons']}")
    assert [(row["verdict"], row["reasons"]) for row in station.ledger()] == [("불합격", ["NG"])]
    expect(station.error() is None, f"a working model is reported as broken: {station.error()}")


# ------------------------------------------------------------------------------------------- surviving caches

def test_a_same_stat_graph_loses_its_checked_accelerated_runtime(tmp_path, monkeypatch):
    """Acceleration is allowed only for the graph files the equivalence check compared."""
    monkeypatch.setattr(sessions, "validators", [])
    monkeypatch.setattr(sessions, "availability", lambda *_: None)
    graph = tmp_path / "classifier.onnx"
    graph.write_bytes(b"checked graph")
    record = dict(runtime="openvino", files={graph.name: sessions.sha256(graph)}, versions=sessions.versions(),
                  device=sessions.device("openvino"))
    assert sessions.record_problem(tmp_path, record, graph) is None
    before = graph.stat()
    time.sleep(.02)
    graph.write_bytes(b"another graph")
    os.utime(graph, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert graph.stat().st_size == before.st_size and graph.stat().st_mtime_ns == before.st_mtime_ns
    problem = sessions.record_problem(tmp_path, record, graph)
    expect(problem == "model_files_changed", f"unchecked graph allowed on the accelerated runtime: {problem}")


@pytest.fixture
def replaced(monkeypatch):
    """Judge like an engine that opens the graph for each photo, and note what was recorded about it."""
    from backend.api.v2 import inspection
    evidence, notes = inspection.carry.evidence, SimpleNamespace(judged=[], recorded=[], after=None)

    def observed(data, spec, result, identity, **known):
        notes.recorded.append(identity)
        if notes.after:
            notes.after, swap = None, notes.after
            swap()
        return evidence(data, spec, result, identity, **known)

    monkeypatch.setattr(inspection.carry, "evidence", observed)
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})

    def install(root, *, before):
        """The graph is replaced once: during the first photo before it is read, or once that photo is judged."""
        write_model(root, "anomaly")
        graph = root / "patchcore.onnx"
        graph.write_bytes(b"first graph")

        def swap():
            other = root / "new"
            other.write_bytes(b"second graph")
            os.replace(other, graph)

        def predict(*args, **kwargs):
            first = not notes.judged
            if first and before:
                swap()
            notes.judged.append(inspection.carry.runtime_identity(root))
            return dict(verdict="OK", confidence=.99, prediction="OK")

        notes.after = None if before else swap
        monkeypatch.setattr(routes, "_predict", predict)
        return notes
    return install


@pytest.mark.usefixtures("opened_release")
def test_a_line_photo_judged_by_a_graph_replaced_meanwhile_is_not_passed(station, replaced, monkeypatch):
    from backend.api.v2 import inspection
    notes = replaced(Path(station.project["models_dir"]) / "m", before=True)
    inspection.home(station.project).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: dict(
        modelId="m", task="classification", mode="inspection", classes=["OK", "NG"], policyState={}, createdAt="2026-12-22T00:00:00+00:00",
        policy=dict(automaticPassSuspended=False, modelCreatedAt="2026-12-21T00:00:00+00:00")))
    first = line.evaluate(station.request(), station.project, "m", png(), "a.png")
    # Ruling of the cross-check (C1): the operating model does not change. The new graph judges nothing until a manager
    # designates the model again; before that ruling the second photo was passed by it ("settled again").
    with pytest.raises(routes.ApiV2Error) as refused:
        line.evaluate(station.request(), station.project, "m", png(), "b.png")
    assert refused.value.code == "model_files_changed" and len(notes.judged) == 1
    assert first["reasons"] == ["model_files_changed"]
    expect(notes.recorded[0] in (None, notes.judged[0]), "the evidence names a graph that did not judge the photo")
    expect(first["verdict"] == "재검", f"passed by a graph that was not the one checked: {first['verdict']}")


@pytest.mark.parametrize("during", [False, True], ids=["between photos", "during a photo"])
def test_a_run_records_the_graph_that_judged_each_photo(server, replaced, during):
    from backend.tests.test_inspection_runs import terminal
    app, api = server
    pid = create(api)
    base = "/api/v2/projects/" + pid
    api.post(base + "/labels", json={"name": "OK"}).raise_for_status()
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state["activeModelId"] = "m"
    notes = replaced(Path(project["models_dir"]) / "m", before=during)
    run = api.post(base + "/models/m/inspections/upload",
                   files=[("files", (f"{n}.png", png(n), "image/png")) for n in (10, 20, 30)])
    assert run.status_code == 202, run.text
    assert terminal(api, base + "/inspections/" + run.json()["id"])["processed"] == 3
    # Ruling of the cross-check (C1, C11): the photos after the change are judged by no graph, neither the old nor the
    # new one. Before that ruling the new graph went on.
    assert len(notes.judged) == 1 and len(notes.recorded) == 3 and notes.recorded[1:] == [None, None]
    wrong = [n for n, (used, kept) in enumerate(zip(notes.judged, notes.recorded)) if kept not in (used, None)]
    expect(not wrong, f"photos {wrong} are recorded with a graph that did not judge them")
    photos = api.get(base + "/inspections/" + run.json()["id"] + "/photos").json()["items"]
    assert [row["reason"] == "model_files_changed" for row in sorted(photos, key=lambda row: row["id"])] == [during, True, True]


def test_the_box_limit_signal_is_never_silently_absent(monkeypatch):
    """The signal is kept per thread. Read where no photo was predicted, it must not say "within the limit"."""
    from PIL import Image
    from backend.engine import getitune_detection
    monkeypatch.setattr(getitune_detection, "detect", lambda *_: ([], .9))
    detector = object.__new__(getitune_detection.Detector)
    detector.meta = {}
    detector.__dict__.update(enhancement=None, session=object())
    detector.predict(Image.new("RGB", (8, 8)))
    assert detector.overflow_score == .9
    with ThreadPoolExecutor(1) as pool:
        try:
            value = pool.submit(lambda: detector.overflow_score).result()
        except AttributeError:
            return
    raise Regression(f"another thread reads {value!r}: the truncated result would be judged as complete")


def test_drawn_maps_do_not_slow_the_model_check_of_each_photo(tmp_path, monkeypatch):
    """A patch model keeps one map per inspected photo in its folder; the line reads the folder for every photo."""
    from backend.api.v2 import inspection_evidence as evidence
    write_model(tmp_path, "patch")
    (tmp_path / "part").mkdir()
    (tmp_path / "part" / "other.onnx").write_bytes(b"graph")
    before = evidence.runtime_identity(tmp_path)
    maps = tmp_path / "patch-heatmaps"
    maps.mkdir()
    (maps / "a.jpg").write_bytes(b"map")
    listed, scandir = [], os.scandir
    monkeypatch.setattr(os, "scandir", lambda path=".": listed.append(Path(path)) or scandir(path))
    assert evidence.runtime_identity(tmp_path) == before
    expect(maps not in listed, "every map drawn so far is listed again for each photo")
    assert tmp_path / "part" in listed


# ------------------------------------------------------------------------------------------- line keys

@pytest.mark.usefixtures("opened_release")
def test_a_revocation_is_durable_while_the_store_cannot_use_the_log(tmp_path, monkeypatch):
    """Before the switch to the write-ahead log a commit is the removal of the journal file. FULL does not sync the
    folder after that removal, so the journal can come back after a power cut and undo the revocation; EXTRA does."""
    monkeypatch.setattr(line_keys, "_keep", lambda path: None)
    folder = tmp_path / "projects"
    key = line_keys.issue(folder, "p", "admin", "검사")
    connect, seen = sqlite3.connect, []

    class Connection(sqlite3.Connection):
        def __exit__(self, *args):
            if self.in_transaction:
                seen.append((self.execute("pragma journal_mode").fetchone()[0],
                             self.execute("pragma synchronous").fetchone()[0]))
            return super().__exit__(*args)

    monkeypatch.setattr(line_keys.sqlite3, "connect", lambda *a, **k: connect(*a, **k, factory=Connection))
    assert line_keys.revoke(folder, "p", key["id"], "admin")
    assert len(seen) == 1 and seen[0][0] == "delete"
    expect(seen[0][1] == 3, f"synchronous={seen[0][1]}")


@pytest.mark.usefixtures("opened_release")
def test_the_kept_connection_does_not_stop_the_log_from_being_reused(tmp_path):
    """A read left open on the kept connection would make the log grow with every photo."""
    folder = tmp_path / "projects"
    key = line_keys.issue(folder, "p", "admin", "검사")
    for index in range(1500):
        line_keys.record_photo(folder, key["id"], "m", 1000. + index)
    assert (tmp_path / "line-keys.sqlite-wal").stat().st_size < 8 * 1024 * 1024
    with closing(sqlite3.connect(tmp_path / "line-keys.sqlite")) as db:
        assert db.execute("select last_photo from key_input").fetchone() == (2499.,)


@pytest.mark.usefixtures("opened_release")
def test_a_revoked_key_stays_revoked_after_a_kill_and_a_file_copy(tmp_path):
    """The stopped-service backup copies the store with its log beside it."""
    import shutil
    import subprocess
    import sys
    code = """
import os, sys
from pathlib import Path
from backend.api.v2 import line_keys as keys
folder = Path(sys.argv[1])
key = keys.issue(folder, "p", "admin", "A")
assert keys.revoke(folder, "p", key["id"], "admin")
print(key["key"], flush=True)
os.kill(os.getpid(), 9)
"""
    source = tmp_path / "source"
    source.mkdir()
    done = subprocess.run([sys.executable, "-c", opening() + code, str(source / "projects")], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)
    assert done.returncode == -9
    assert (source / "line-keys.sqlite-wal").stat().st_size  # the revocation is still only in the log
    copy = tmp_path / "copy"
    shutil.copytree(source, copy)
    for folder in (source, copy):
        assert line_keys.authorize(folder / "projects", "p", done.stdout.strip())[0] == 401


# ------------------------------------------------------------------------------------------- the equivalence test

@pytest.mark.parametrize("changed", ["classification", "patch", "anomaly"])
def test_the_equivalence_test_fails_when_a_score_or_verdict_changes(tmp_path, monkeypatch, changed):
    pytest.importorskip("onnx")
    from backend.engine import getitune_portable, patch_inspection, patchcore_runtime
    from backend.tests import test_inspection_throughput_equivalence as original

    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")
    if changed == "anomaly":
        check = original.test_anomaly_results_and_overlay_files_are_unchanged_without_the_second_encoding
        module, name = patchcore_runtime, "score_map"
        mutate = lambda value: value * .5  # noqa: E731
    else:
        check = original.test_independent_sessions_give_the_reference_verdicts_and_scores
        if changed == "classification":
            module, name = getitune_portable, "classify"
            mutate = lambda value: ("OK", value[1])  # noqa: E731
        else:
            from backend.engine import patch_runtime
            assert patch_runtime.inspect is patch_inspection.inspect
            module, name = patch_runtime, "inspect"
            mutate = lambda value: dict(value, score=value["score"] * .5)  # noqa: E731
    check(tmp_path / "control", None, monkeypatch)
    real, calls = getattr(module, name), []

    def altered(*args, **kwargs):
        calls.append(1)
        return mutate(real(*args, **kwargs))

    monkeypatch.setattr(module, name, altered)
    try:
        check(tmp_path / "changed", None, monkeypatch)
    except AssertionError:
        assert calls
        return
    assert calls
    raise Regression(f"the equivalence test accepts a changed {changed} result")
