"""Only a difference at the end of a complete reproduction can be an expected failure."""
import errno
import io
import os
from pathlib import Path
import time

from fastapi import Request
import numpy as np
import onnxruntime as ort
from PIL import Image
import pytest

from backend.api.v2 import acceleration, inspection, inspection_region, line_inference as line
from backend.api.v2 import model_binding, routes, session_reuse, store, watch
from backend.engine import inspection_session, stateless_graph
from backend.tests.test_acceleration import (  # noqa: F401
    apply_record, fake_openvino, finish, run, tiny_graph, url,
)
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_perf_round2_2026_12_22 import defect, require
from backend.tests.test_crosscheck_perf_round3_2026_12_22 import conditional_graph, quiet_watch, write_model  # noqa: F401
from backend.tests.test_crosscheck_perf_round4_2026_12_23 import classifier, sample, station  # noqa: F401
from backend.tests.test_operating_model import _project
from backend.tests.test_stateless_graph_2026_12_23 import branch, loop
from backend.tests.test_watch_replaced_photos import digest, digests, inbox, picture, rewrite, same_size  # noqa: F401

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


@pytest.mark.usefixtures("opened_release")
def test_stop_after_scoring_blocks_both_ledger_and_reply(classifier, station, monkeypatch):
    project, mid, root = classifier
    write_model(root, (0, 9))
    assert station.send("first")["verdict"] == "합격"
    evaluate = line.evaluate

    def score_then_stop(*args):
        result = evaluate(*args)
        assert result["verdict"] == "합격"
        write_model(root)
        with pytest.raises(model_binding.Changed):
            model_binding.load(project, mid)
        write_model(root, (0, 9))
        return result

    monkeypatch.setattr(line, "evaluate", score_then_stop)
    reply = station.send("second", key="second")
    record, = [r for r in station.ledger() if r["decisionId"] == reply["decisionId"]]
    assert model_binding.stopped(project, mid)
    current = model_binding.fingerprint(project, mid)
    assert model_binding.pass_stop(store.metadata(project)[0], record, current) == model_binding.REASON
    pair = reply["verdict"], record["verdict"]
    assert pair in (("합격", "합격"), ("재검", "재검")), pair
    require(pair == ("재검", "재검"), str(pair))


@pytest.mark.usefixtures("opened_release")
def test_replay_after_exclusion_with_real_classifier(classifier, station):
    project, _, root = classifier
    write_model(root, (0, 9))
    assert station.send("part", key="first")["verdict"] == "합격"
    with store.transaction(project) as state:
        store.invalidate_pass_exceptions(state, "test", "영역 변경", changed_rule=False)
        state[inspection_region.KEY] = dict(
            inspection_region.empty(1), exclude=[dict(kind="rect", points=[[.2, .2], [.5, .5]])])
    current = station.send("part", key="second")
    assert current["verdict"] == "재검", current
    try:
        repeated = station.send("part", key="first")
    except routes.ApiV2Error as exc:
        assert exc.status == 409
        return
    require(repeated["verdict"] != "합격", str((current["verdict"], repeated["verdict"])))


def test_batch_directory_returns_after_empty_scan(inbox, monkeypatch):
    batch = inbox.folder / "batch"
    batch.mkdir()
    (batch / "part.png").write_bytes(picture(10))
    mark = batch / ".batch.ready"
    mark.touch()
    before = watch.signature(mark.stat())
    inbox.scan("marker", 1000)
    inbox.scan("marker", 1006)
    assert digests(inbox) == [digest(10)]
    # Moving a complete subdirectory takes the mark away without changing its own inode or timestamps.
    away = batch.rename(inbox.folder.parent / "out")
    assert not list(inbox.folder.iterdir())
    inbox.scan("marker", 1010)
    rewrite(away / "part.png", same_size(10))
    away.rename(batch)
    assert watch.signature(mark.stat()) == before and (batch / "part.png").read_bytes() != picture(10)
    attempts, original = [], os.open

    def unreadable(name, *args, **kwargs):
        if name == "part.png":
            attempts.append(name)
            raise OSError(errno.EIO, "read error")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", unreadable)
    for at in (1011, 1017, 1023, 1029):
        inbox.scan("marker", at)
    assert attempts
    batch.rename(away)
    inbox.scan("marker", 1035)
    assert not watch.duplicate_frames(inbox.db)["skipped"]
    if len(inbox.photos()) == 1:
        assert digests(inbox) == [digest(10)] and not watch.replaced_photos(inbox.db)["count"]
        assert not watch.superseded(inbox.db)
        assert not inbox.db.execute("select 1 from arrivals where done!=1").fetchone()
    require(len(inbox.photos()) == 2 and inbox.photos()[1][1]["verdict"] == "REVIEW",
            str((inbox.photos(), watch.replaced_photos(inbox.db))))


def test_stop_resumed_with_unwritable_lock(quiet_watch, monkeypatch):
    api, _, base, run = quiet_watch
    project = _project(api.app, base.rsplit("/", 1)[1])
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    shutdown = api.app.state.inspection_shutdown

    def unavailable(*args, **kwargs):
        shutdown.set()
        raise OSError(errno.ENOSPC, "no space")

    with monkeypatch.context() as full:
        full.setattr(inspection, "record_stopped", unavailable)
        api.post(run + "/cancel").raise_for_status()
        deadline = time.monotonic() + 10
        while root in inspection._workers:
            assert time.monotonic() < deadline
            time.sleep(.02)
    assert shutdown.is_set() and inspection.ledger().get(root.name).state == "stopping"
    shutdown.clear()
    # GET itself relaunches a stopped worker. Read the receipt directly until the restart.
    assert inspection.status(root, project=project)["queueLength"] == 1
    # Re-enter the worker on the same persistent receipt. The ledger is writable, the run folder is not.
    opened, errors = Path.open, []

    def read_only(path, *args, **kwargs):
        if path == root / ".worker.lock":
            errors.append(path)
            raise OSError(errno.EROFS, "read only")
        return opened(path, *args, **kwargs)

    with monkeypatch.context() as blocked:
        blocked.setattr(Path, "open", read_only)
        inspection.resume_inspections(api.app, Request(dict(type="http", app=api.app)), project)
        deadline = time.monotonic() + 10
        while root in inspection._workers:
            assert time.monotonic() < deadline
            time.sleep(.02)
    assert errors
    status = inspection.status(root, project=project)
    records = api.get(base + "/decisions").json()["items"]
    counts = status["total"], status["processed"], status["queueLength"], len(records)
    if status["state"] != "stopping" and counts != (1, 1, 0, 1):
        assert (status["state"], counts) == ("aborted", (0, 0, 1, 0))
    require(status["state"] == "stopping" or counts == (1, 1, 0, 1), str((status["state"], counts)))


@pytest.mark.usefixtures("opened_release")
def test_passed_measurement_and_older_approval_never_choose_the_runtime(
        classifier, station, server, tmp_path, fake_openvino, monkeypatch):
    project, mid, root = classifier
    api = server[1]
    photos = {"a": sample(tmp_path, 0, png(255), "NG")}
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("val", photos))
    endpoint = url(project["id"], mid)
    started = api.post(endpoint + "/checks", json={"runtime": "openvino"})
    assert started.status_code == 202
    report = finish(api, project["id"], mid, started.json())
    assert report["state"] == "passed" and fake_openvino["opened"] > 0
    reply = api.put(endpoint, json=dict(runtime="openvino", checkId=report["id"]))
    assert reply.status_code == 409 and reply.json()["code"] == "measurement_only"
    assert api.get(endpoint).json()["earlierApproval"] is None
    current = acceleration.fingerprint(project, mid, "openvino")
    apply_record(root, root / "classifier.onnx", checkId=report["id"], files=current["files"],
                 criterion=dict(digest=current["criterion"]))
    fake_openvino.update(bias=-100., opened=0)
    assert station.send("part")["verdict"] == "불합격"
    for i in range(10):
        acceleration._save(project, dict(report, id=f"acc_later{i}", state="cancelled"))
    status = api.get(endpoint).json()
    assert status["earlierApproval"]["checkId"] == report["id"]
    assert all(item["id"] != report["id"] for item in status["checks"])
    assert api.get(endpoint + "/checks/" + report["id"]).json()["id"] == report["id"]
    assert station.send("next")["verdict"] == "불합격" and fake_openvino["opened"] == 0
    assert api.put(endpoint, json={"runtime": None}).json()["earlierApproval"] is None


def test_measured_session_returns_to_reference_even_with_old_approval(tmp_path, fake_openvino):
    path = tiny_graph(tmp_path / "classifier.onnx")
    session = inspection_session.session(path)
    apply_record(tmp_path, path)
    fake_openvino["bias"] = -100.
    with inspection_session.forced("openvino"):
        assert run(session).tolist() == [[-99., 2.]]
    for engine in (session, inspection_session.session(path)):
        assert run(engine).tolist() == [[1., 2.]]
    assert inspection_session.usage(tmp_path) == ({"reference": 2}, None)


@pytest.mark.usefixtures("opened_release")
def test_equal_comparisons_do_not_override_a_random_operator(classifier, monkeypatch, tmp_path):
    project, mid, root = classifier
    (root / "classifier.onnx").write_bytes(conditional_graph())
    buf = io.BytesIO()
    Image.new("RGB", (32, 32)).save(buf, "PNG")
    photos = {str(i): sample(tmp_path, i, buf.getvalue(), label) for i, label in enumerate(("NG", "OK"))}
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("val", photos))
    assert session_reuse.check(project, mid) is False
    card = session_reuse.state(project, mid)
    assert (card["defects"], card["goods"], card["differing"]) == (1, 1, 0)
    assert card["state"] == "not_shown" and card["refused"] == ["RandomUniform"]
    assert not session_reuse.proven(project, mid, model_binding.load(project, mid).digest)


@pytest.mark.parametrize("build,op", [(branch, "Sigmoid"), (loop, "Relu")])
def test_a_b_a_in_accepted_control_flow(build, op):
    graph = build(op)
    assert stateless_graph.refusals(graph) == []
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1

    def fresh():
        return ort.InferenceSession(graph, options, providers=["CPUExecutionProvider"])

    def answer(session, shade):
        return session.run(None, {"x": np.full((1, 3, 32, 32), shade, np.float32)})[0]

    kept = fresh()
    before = answer(kept, .9)
    assert not np.array_equal(answer(kept, .1), before)
    np.testing.assert_array_equal(before, answer(kept, .9))
    np.testing.assert_array_equal(before, answer(fresh(), .9))
