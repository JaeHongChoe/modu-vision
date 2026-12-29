"""Bounded fourth review. Only a demonstrated final mismatch may fail as expected."""
import errno
import hashlib
import io
import os
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import acceleration, inspection_region, model_binding, routes, session_reuse, store, watch, watch_intake
from backend.api.v2 import line_inference as line
from backend.engine import inspection_session, model_files
from backend.tests.test_acceleration import fake_openvino, finish, url  # noqa: F401
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_perf_round2_2026_12_22 import allow_initial_pass, defect, require
from backend.tests.test_crosscheck_perf_round3_2026_12_22 import (
    allow_pass, conditional_graph, quiet_watch, submit, write_model,  # noqa: F401
)
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_review_claude_perf_2026_12_22 import station  # noqa: F401
from backend.tests.test_watch_replaced_photos import (
    digest, digests, inbox, picture, rewrite, same_size, unsecured,  # noqa: F401
)

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


@pytest.fixture
def classifier(station, monkeypatch):
    project, mid = station.project, "job_sample"
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
        state.update(activeModelId=mid, normal_label="OK", labels=["OK", "NG"], designationHistory=[
            dict(modelId=mid, at="2026-01-01T00:00:00+00:00")])
    root = Path(project["models_dir"]) / mid
    write_model(root)
    allow_pass(monkeypatch)
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    monkeypatch.setattr(session_reuse, "schedule", lambda *_: None)
    monkeypatch.setattr(store, "photo_path", lambda project, photo: photo["path"])
    return project, mid, root


def sample(folder, index, data, label):
    path = folder / f"{index}.png"
    path.write_bytes(data)
    return dict(label=label, path=path, sha256=hashlib.sha256(data).hexdigest())


@pytest.mark.usefixtures("opened_release")
def test_reuse_after_both_classes_agree(classifier, server, station, tmp_path, monkeypatch):
    import onnx
    project, mid, root = classifier
    # Two visibly different dark photos cannot expose state in the bright branch.
    model = onnx.load_model_from_string(conditional_graph())
    model.graph.node[0].output[0] = "mean"
    model.graph.initializer.append(onnx.numpy_helper.from_array(np.array(.1, np.float32), "cut"))
    model.graph.node.insert(1, onnx.helper.make_node("Sub", ["mean", "cut"], ["centered"]))
    model.graph.node.insert(2, onnx.helper.make_node("Relu", ["centered"], ["intensity"]))
    (root / "classifier.onnx").write_bytes(model.SerializeToString())
    photos = {}
    for i, label in enumerate(("NG", "OK")):
        data = io.BytesIO()
        Image.new("RGB", (32, 32), (i * 20,) * 3).save(data, "PNG")
        photos[str(i)] = sample(tmp_path, i, data.getvalue(), label)
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("val", photos))
    allowed = session_reuse.check(project, mid)
    proof = session_reuse.state(project, mid)
    if allowed:
        assert (proof["defects"], proof["goods"], proof["differing"]) == (1, 1, 0)
    fresh = line.evaluate(station.request(), project, mid, png(255), "255.png")
    assert fresh["verdict"] == "불합격"
    rows = submit(server[1], project, mid, (254, 255))
    assert rows[0]["prediction"] == "NG"
    # An explicit new check containing the bright defect should withdraw the proof.
    photos["2"] = sample(tmp_path, 2, png(255), "NG")
    assert not session_reuse.check(project, mid)
    assert session_reuse.state(project, mid)["state"] == "differs"
    assert not session_reuse.proven(project, mid, model_binding.load(project, mid).digest)
    require(rows[1]["verdict"] != "OK", str((proof, fresh["verdict"], rows[1]["verdict"])))


@pytest.mark.usefixtures("opened_release")
def test_sixth_defect_on_cold_accelerator(classifier, server, station, tmp_path, monkeypatch, fake_openvino):
    project, mid, root = classifier
    api = server[1]
    photos = {str(i): sample(tmp_path, i, png(i), "NG") for i in (10, 11, 12, 13, 14, 255)}
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("val", photos))

    class ColdOnBright:
        def __init__(self, path, options, name):
            self.cold = True
            self.reference = inspection_session._reference(path, options)

        def run(self, outputs, inputs, *args):
            cold, self.cold = self.cold, False
            if cold and np.mean(inputs["x"]) > .5:
                return [np.array([[0, 9]], np.float32)]
            return self.reference.run(outputs, inputs, *args)

    monkeypatch.setattr(inspection_session, "open_accelerated", ColdOnBright)
    endpoint = url(project["id"], mid)
    started = api.post(endpoint + "/checks", json={"runtime": "openvino"})
    assert started.status_code == 202, started.text
    report = finish(api, project["id"], mid, started.json())
    assert report["counts"]["compared"] == 6, report
    if report["state"] == "refused":
        assert "lenient_verdict" in report["reasons"]
        return
    assert report["state"] == "passed", report
    before = line.evaluate(station.request(), project, mid, png(255), "255.png")
    assert before["verdict"] == "불합격"
    applied = api.put(endpoint, json=dict(runtime="openvino", checkId=report["id"]))
    assert applied.status_code == 200 and applied.json()["applied"]["active"], applied.text
    try:
        after = line.evaluate(station.request(), project, mid, png(255), "255.png")
        # A later check puts the same photo first. Its refusal disables the previous approval.
        photos["0"] = photos.pop("255")
        again = api.post(endpoint + "/checks", json={"runtime": "openvino"})
        assert again.status_code == 202, again.text
        refused = finish(api, project["id"], mid, again.json())
        assert refused["state"] == "refused" and "lenient_verdict" in refused["reasons"]
        assert api.get(endpoint).json()["applied"]["problem"] == "check_superseded"
        assert line.evaluate(station.request(), project, mid, png(255), "255.png")["verdict"] == "불합격"
        require(after["verdict"] != "합격", str((report["counts"], before["verdict"], after["verdict"])))
    finally:
        api.put(endpoint, json={"runtime": None}).raise_for_status()


def test_batch_on_coarse_file_clock(inbox, monkeypatch):
    original = watch_intake.signature

    def coarse(info):
        return (*original(info)[:4], 1000000000)  # both writes within one filesystem clock tick

    for module in (watch, watch_intake):
        monkeypatch.setattr(module, "signature", coarse)
    path, mark = inbox.folder / "part.png", inbox.folder / ".batch.ready"
    path.write_bytes(picture(10))
    mark.touch()
    inbox.scan("marker", 1000)
    inbox.scan("marker", 1006)
    assert digests(inbox) == [digest(10)]
    mark.unlink()
    inbox.scan("marker", 1010)
    level = same_size(10)
    rewrite(path, level)
    mark.touch()
    assert path.read_bytes() != picture(10)
    inbox.scan("marker", 1011)
    inbox.scan("marker", 1017)
    require(len(inbox.photos()) == 2, str(inbox.photos()))


def test_batch_unreadable_replacement_removed(inbox, monkeypatch):
    path, mark = inbox.folder / "part.png", inbox.folder / ".batch.ready"
    path.write_bytes(picture(10))
    mark.touch()
    inbox.scan("marker", 1000)
    inbox.scan("marker", 1006)
    assert digests(inbox) == [digest(10)]
    before = path.stat()
    mark.unlink()
    inbox.scan("marker", 1010)
    rewrite(path, same_size(10))
    assert path.stat().st_ctime_ns != before.st_ctime_ns
    mark.touch()
    attempted = []
    original_open = os.open

    def read_error(name, *args, **kwargs):
        if name == path.name:
            attempted.append(name)
            raise OSError(errno.EIO, "read error")
        return original_open(name, *args, **kwargs)

    with monkeypatch.context() as error:
        error.setattr(os, "open", read_error)
        for at in (1011, 1017, 1023, 1029):
            inbox.scan("marker", at)
    assert attempted
    mark.unlink()
    path.unlink()
    inbox.scan("marker", 1035)
    require(len(inbox.photos()) == 2, str((inbox.photos(), watch.replaced_photos(inbox.db))))


def test_no_space_at_stop(quiet_watch, monkeypatch):
    api, folder, base, run = quiet_watch
    assert (folder / "part.png").stat().st_nlink == 2
    (folder / "part.png").unlink()
    original = Path.write_bytes
    failures = []

    def full(path, data):
        if path.name == "1" and path.parent.name == run.rsplit("/", 1)[1]:
            failures.append(data)
            raise OSError(errno.ENOSPC, "no space")
        return original(path, data)

    with monkeypatch.context() as blocked:
        blocked.setattr(Path, "write_bytes", full)
        api.post(run + "/cancel").raise_for_status()
        ended = terminal(api, run)
    records = api.get(base + "/decisions").json()["items"]
    if ended["state"] == "aborted" and ended["total"] == 0:
        assert failures == [picture(10)] * 2 and not records and ended["queueLength"] == 1
    require(ended["state"] != "aborted" or ended["total"] == 1, str((ended["total"], ended["queueLength"])))


def test_stopped_without_copy_then_handled(unsecured, quiet_watch):
    api, folder, base, run = quiet_watch
    api.post(run + "/cancel").raise_for_status()
    before = terminal(api, run)
    assert before["counts"] == {"REVIEW": 1} and before["reviewCount"] == 1
    photos = run + "/photos"
    row, = api.get(photos).json()["items"]
    assert row["reason"] == "stopped_without_copy"
    for decision in ("OK", "NG"):
        refused = api.post(photos + "/1/decision", json=dict(
            decision=decision, revision=row["decisionRevision"], policyRevision=before["policyRevision"]))
        assert refused.status_code == 422 and refused.json()["code"] == "no_picture", refused.text
    api.post(photos + "/1/handled", json=dict(note="별도 보관")).raise_for_status()
    after = api.get(run).json()
    assert after["total"] == after["processed"] == after["handledCount"] == 1
    assert after["counts"] == {"REVIEW": 1} and after["reviewCount"] == 0
    for verdict in ("OK", "NG", "REVIEW", "HANDLED"):
        group = api.get(photos, params=dict(current=True, verdict=verdict)).json()
        assert [r["id"] for r in group["items"]] == ([1] if verdict == "HANDLED" else [])
    record, = api.get(base + "/decisions").json()["items"]
    assert record["verdict"] == "재검" and record["handled"]["note"] == "별도 보관"
    assert not record.get("humanVerdict") and not record["overrideHistory"]
    csv = api.get(run + "/results.csv")
    assert csv.status_code == 200 and "part.png" in csv.text and "재검" in csv.text


@pytest.mark.usefixtures("opened_release")
def test_line_stop_before_commit(classifier, station, monkeypatch):
    project, mid, root = classifier
    write_model(root, (0, 9))
    files = model_binding.load(project, mid)
    assert station.send("control")["verdict"] == "합격"
    original = line.record_line

    def interrupt(*args, **kwargs):
        write_model(root)
        with pytest.raises(model_binding.Changed):
            model_binding.load(project, mid)
        write_model(root, (0, 9))
        return original(*args, **kwargs)

    monkeypatch.setattr(line, "record_line", interrupt)
    response = station.send("sample")
    assert model_binding.stopped(project, mid) and model_binding.matches(project, mid, files.digest)
    assert any(r["decisionId"] == response["decisionId"] and r["verdict"] == response["verdict"]
               for r in station.ledger())
    require(response["verdict"] != "합격", str(response["reasons"]))


@pytest.mark.usefixtures("opened_release")
def test_replay_and_new_request_after_exclusion(station, monkeypatch):
    allow_initial_pass(monkeypatch)
    assert station.send("part", key="old")["verdict"] == "합격"
    with store.transaction(station.project) as state:
        store.invalidate_pass_exceptions(state, "test", "영역 변경", changed_rule=False)
        state[inspection_region.KEY] = dict(inspection_region.empty(1),
            exclude=[dict(kind="rect", points=[[.3, .3], [.7, .7]])])
    assert station.send("part", key="different")["verdict"] == "재검"
    try:
        old = station.send("part", key="old")
    except routes.ApiV2Error as exc:
        assert exc.status == 409
        return
    require(old["verdict"] != "합격", str(old["reasons"]))


@pytest.mark.usefixtures("opened_release")
def test_first_registration_reads_back_the_winner(classifier, monkeypatch):
    project, mid, root = classifier
    adopt = model_binding._adopt
    calls = []

    def concurrent(project, mid, files, origin):
        write_model(root, (0, 9))
        winner = model_files.read(root)
        assert files.digest != winner.digest
        adopt(project, mid, winner, origin)
        adopt(project, mid, files, origin)
        calls.append(winner.digest)

    monkeypatch.setattr(model_binding, "_adopt", concurrent)
    selected = model_binding.load(project, mid)
    assert calls == [selected.digest] == [model_binding.recorded(store.metadata(project)[0], mid)["digest"]]


@pytest.mark.usefixtures("opened_release")
def test_unconfirmed_after_three_attempts(classifier, monkeypatch):
    project, mid, _ = classifier
    calls = []
    monkeypatch.setattr(model_binding, "_adopt", lambda *args: calls.append(1))
    with pytest.raises(model_binding.Unconfirmed) as exc:
        model_binding.load(project, mid)
    assert len(calls) == 3 and exc.value.code == "model_files_unconfirmed"
    with pytest.raises(routes.ApiV2Error) as missing:
        model_binding.identity(project, "missing")
    assert (missing.value.status, missing.value.code) == (409, "model_files_unreadable")


@pytest.mark.usefixtures("opened_release")
def test_first_reference_answer_discarded(classifier, server, station, tmp_path, monkeypatch, fake_openvino):
    project, mid, root = classifier
    api = server[1]
    (root / "classifier.onnx").write_bytes(conditional_graph())
    photos = {"a": sample(tmp_path, 0, png(255), "NG")}
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("val", photos))

    class AlwaysSecond:
        def __init__(self, path, options, name):
            self.reference = inspection_session._reference(path, options)
            self.answer = None

        def run(self, *args):
            if self.answer is None:
                self.reference.run(*args)
                self.answer = self.reference.run(*args)
            return self.answer

    monkeypatch.setattr(inspection_session, "open_accelerated", AlwaysSecond)
    endpoint = url(project["id"], mid)
    before = station.request()
    assert line.evaluate(before, project, mid, png(255), "255.png")["verdict"] == "불합격"
    started = api.post(endpoint + "/checks", json={"runtime": "openvino"})
    assert started.status_code == 202, started.text
    report = finish(api, project["id"], mid, started.json())
    if report["state"] == "refused":
        assert "lenient_verdict" in report["reasons"]
        return
    assert report["state"] == "passed" and report["counts"]["same"] == 1, report
    applied = api.put(endpoint, json=dict(runtime="openvino", checkId=report["id"]))
    assert applied.status_code == 200 and applied.json()["applied"]["active"], applied.text
    try:
        after = line.evaluate(station.request(), project, mid, png(255), "255.png")
        require(after["verdict"] != "합격", str((report["counts"], after["verdict"])))
    finally:
        api.put(endpoint, json={"runtime": None}).raise_for_status()


@pytest.mark.usefixtures("opened_release")
def test_both_classes_then_one_file_changes(classifier, tmp_path, monkeypatch):
    project, mid, _ = classifier
    photos = {str(i): sample(tmp_path, i, png(i), label) for i, label in enumerate(("NG", "OK"))}
    monkeypatch.setattr(acceleration, "_photos", lambda *_: ("val", photos))
    identity = model_binding.load(project, mid).digest
    assert session_reuse.check(project, mid) and session_reuse.proven(project, mid, identity)
    photos["0"]["path"].write_bytes(png(255))
    assert not session_reuse.proven(project, mid, identity)


@pytest.mark.usefixtures("opened_release")
def test_legacy_map_trust_begins_at_first_read(classifier, tmp_path):
    from backend.api.v2 import anomaly_scores

    project, mid, _ = classifier
    row = dict(photoId="a", score=.9)
    path = tmp_path / "a.scores.npy"
    original = np.array([[.9, 0], [0, 0]])
    moved = np.rot90(original)
    np.save(path, original)
    np.save(path, moved)
    assert np.array_equal(anomaly_scores.read(project, mid, tmp_path, row), moved)
    np.save(path, original)
    with pytest.raises(routes.ApiV2Error) as exc:
        anomaly_scores.read(project, mid, tmp_path, row)
    assert exc.value.code == "score_map_changed"


@pytest.mark.usefixtures("opened_release")
def test_replay_after_activity_write_failure(station, monkeypatch):
    from backend.api.v2 import line_keys
    from backend.tests.test_review_claude_perf_2026_12_22 import REJECT

    monkeypatch.setattr(line, "evaluate", lambda *_: dict(REJECT))
    first = station.send("part", key="repeat")
    assert first["verdict"] == "불합격"

    def unavailable(*args, **kwargs):
        raise OSError(errno.EIO, "activity write")

    monkeypatch.setattr(line_keys, "record_photo", unavailable)
    try:
        result = station.send("part", key="repeat")
    except OSError as exc:
        assert exc.errno == errno.EIO and str(exc).endswith("activity write")
        result = {}
    assert station.ledger()[0]["verdict"] == "불합격"
    require(result.get("decisionId") == first["decisionId"] and result.get("verdict") == "불합격", str(result))
