"""Accelerated inspection runtimes behind the per-model equivalence check (backend/api/v2/acceleration.py).

The development environment has only the CPU build of ONNX Runtime, so most tests stand in for an accelerated
provider with a CPU session that returns either identical or deliberately more lenient outputs. The last test runs
the real OpenVINO execution provider and is skipped where that build is not installed.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import numpy as np
import pytest

from backend.api.v2 import acceleration, inspection_evidence
from backend.engine import inspection_session as runtime
from backend.tests.test_api_v2 import create, imported, png, server, train  # noqa: F401 (fixtures)


# ---------------------------------------------------------------- the comparison of one photo

SPEC = {"task": "classification", "mode": "inspection", "policy": {"automaticPassSuspended": False}}


def verdicts(reference, accelerated, normal=frozenset({"OK"}), spec=SPEC):
    return acceleration.compare(reference, accelerated, set(normal), spec)


def test_a_reject_that_becomes_a_review_or_a_pass_refuses():
    for after in ("REVIEW", "OK"):
        kinds, *_ = verdicts(dict(verdict="NG", prediction="NG", confidence=.9),
                             dict(verdict=after, prediction="NG", confidence=.9))
        assert "lenient" in kinds and acceleration.REFUSING["lenient"] == "lenient_verdict"
    kinds, *_ = verdicts(dict(verdict="REVIEW", prediction="OK", confidence=.6),
                         dict(verdict="OK", prediction="OK", confidence=.6))
    assert "lenient" in kinds


def test_a_stricter_verdict_is_reported_but_does_not_refuse():
    kinds, *_ = verdicts(dict(verdict="REVIEW", prediction="NG", confidence=.6),
                         dict(verdict="NG", prediction="NG", confidence=.6))
    assert kinds == ["stricter"] and not set(kinds) & set(acceleration.REFUSING)


def test_a_held_pass_that_the_model_alone_would_now_give_refuses():
    # Automatic pass is held, so both photos read 재검; the model alone would now pass the second.
    held = dict(SPEC, policy={"automaticPassSuspended": True})
    kinds, *_ = verdicts(dict(verdict="REVIEW", prediction="NG", confidence=.7),
                         dict(verdict="REVIEW", prediction="OK", confidence=.7, heldModelGood=True), spec=held)
    assert "model_lenient" in kinds and "label_changed" in kinds


def test_a_defect_score_moving_toward_a_pass_beyond_the_tolerance_refuses():
    kinds, shift, rs, ac = verdicts(dict(verdict="NG", prediction="NG", confidence=.95),
                                    dict(verdict="NG", prediction="NG", confidence=.94))
    assert "score_shift" in kinds and shift == pytest.approx(.01)
    kinds, shift, *_ = verdicts(dict(verdict="NG", prediction="NG", confidence=.95),
                                dict(verdict="NG", prediction="NG", confidence=.9505))
    assert kinds == [] and shift < 0
    # Normal predictions: a more confident normal is closer to a pass.
    kinds, *_ = verdicts(dict(verdict="REVIEW", prediction="OK", confidence=.80),
                         dict(verdict="REVIEW", prediction="OK", confidence=.82))
    assert "score_shift" in kinds
    # Anomaly scores are relative to their own scale.
    kinds, *_ = verdicts(dict(verdict="NG", score=40.0, regions=[]), dict(verdict="NG", score=39.99, regions=[]))
    assert kinds == []
    kinds, *_ = verdicts(dict(verdict="NG", score=40.0, regions=[]), dict(verdict="NG", score=39.9, regions=[]))
    assert kinds == ["score_shift"]


def test_detection_scores_use_the_strongest_box_and_report_box_count_changes():
    reference = dict(verdict="NG", boxes=[dict(confidence=.9), dict(confidence=.4)])
    accelerated = dict(verdict="NG", boxes=[dict(confidence=.9)])
    kinds, shift, *_ = verdicts(reference, accelerated)
    assert kinds == ["region_count_changed"] and shift == 0
    kinds, *_ = verdicts(dict(verdict="NG", boxes=[dict(confidence=.9)]), dict(verdict="OK", boxes=[]))
    assert {"lenient", "score_shift", "region_count_changed"} <= set(kinds)


def test_an_accelerated_failure_refuses_and_a_sorting_label_change_refuses():
    kinds, *_ = verdicts(dict(verdict="NG", prediction="NG", confidence=.9),
                         dict(verdict="REVIEW", processingError="processing_failed"))
    assert "accelerated_failed" in kinds
    kinds, *_ = verdicts(dict(verdict=None, prediction="볼트", confidence=.9),
                         dict(verdict=None, prediction="너트", confidence=.9), normal=())
    assert "lenient" in kinds


@pytest.mark.parametrize("destination", [None, "REVIEW"])
def test_sorting_changes_still_refuse_when_an_enhancement_holds_the_photo(destination):
    spec = dict(SPEC, mode="sorting")
    held = dict(verdict=destination, reason="learned_enhancement_requires_review", confidence=.9)
    same = dict(held, prediction="볼트")
    kinds, *_ = verdicts(same, dict(held, prediction="너트"), normal=(), spec=spec)
    assert kinds.count("lenient") == 1 and "label_changed" in kinds
    assert verdicts(same, same, normal=(), spec=spec)[0] == []


@pytest.mark.parametrize("failed", ["reference", "accelerated", "both"])
def test_a_failed_review_is_not_a_matching_judgement(failed):
    valid = dict(verdict="REVIEW", prediction="NG", confidence=.4)
    failure = dict(verdict="REVIEW", processingError="processing_failed")
    kinds, shift, *_ = verdicts(failure if failed != "accelerated" else valid,
                                failure if failed != "reference" else valid)
    assert ("reference_failed" in kinds) == (failed != "accelerated")
    assert ("accelerated_failed" in kinds) == (failed != "reference")
    assert set(kinds) <= acceleration.REFUSING.keys() and shift is None


@pytest.mark.parametrize("result", [
    {"score": None, "regions": []}, {"score": float("nan")}, {"prediction": "OK", "confidence": False},
    {"boxes": [{"confidence": .95}, {}]}, {"regions": [{"confidence": float("inf")}]},
], ids=["missing-score", "nan-score", "boolean", "missing-box-score", "infinite-region-score"])
def test_invalid_score_is_not_a_matching_pair(result):
    kinds, shift, rs, ac = verdicts(result, result)
    assert kinds == ["reference_failed", "accelerated_failed"]
    assert shift is None and rs is None and ac is None


def test_displayed_median_uses_both_middle_values_just_like_speedup():
    assert acceleration._percentile([40., 11.46, 8., 9.7], .5) == 10.58
    assert acceleration._percentile([40., 11.46, 8.], .5) == 11.46
    assert acceleration._percentile([], .5) is None


def test_equivalence_conditions_record_both_boundaries_and_no_sorting_cutoff(tmp_path):
    project = dict(task="classification", models_dir=tmp_path)
    spec = dict(mode="sorting", policy=dict(reviewThreshold=.6))
    assert acceleration._comparison_conditions(project, "a", spec) == dict(
        comparisonMode="sorting", threshold=None, defectThreshold=None)
    spec = dict(mode="inspection", policy=dict(reviewThreshold=1., defectThreshold=.5))
    assert acceleration._comparison_conditions(project, "a", spec) == dict(
        comparisonMode="classification", threshold=1., defectThreshold=.5)
    spec["policy"] = dict(reviewThreshold=.8859336376190186, defectThreshold=.9500728249549866)
    assert acceleration._comparison_conditions(dict(project, task="anomaly"), "a", spec) == dict(
        comparisonMode="anomaly", threshold=.8859336376190186, defectThreshold=.9500728249549866)
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "patch.onnx").touch()
    assert acceleration._comparison_conditions(project, "a", spec)["comparisonMode"] == "patch"


def test_the_criterion_digest_follows_threshold_settings_only():
    base = {"review_threshold": .5, "normal_label": "OK", "labels": ["OK", "NG"], "driftThresholds": {"a": 1}}
    digest = acceleration.criterion_digest(base)
    assert acceleration.criterion_digest(dict(base, labels=["OK", "NG", "새 이름표"])) == digest
    assert acceleration.criterion_digest(dict(base, driftThresholds={"a": 2})) == digest
    assert acceleration.criterion_digest(dict(base, review_threshold=.6)) != digest
    assert acceleration.criterion_digest(dict(base, anomalyThresholdOverride=3)) != digest


def test_acceleration_binds_the_checked_model_calibration_region_and_normal_role():
    base = {"review_threshold": .6}
    digest = acceleration.criterion_digest(base, "a")
    for change in ({"calibrations": {"a": {"passCutoff": 1., "rejectCutoff": .5}}},
                   {"calibrationHistory": [{"modelId": "a", "action": "rollback", "id": "entry"}]},
                   {"inspectionRegion": {"revision": 2}}, {"normalRevision": 2}, {"explicit_roles": True},
                   {"autoOkOverride": {"enabled": True}}):
        assert acceleration.criterion_digest({**base, **change}, "a") != digest, change
    other = dict(base, calibrations={"b": {"rejectCutoff": .5}},
                 calibrationHistory=[{"modelId": "b", "action": "apply", "id": "other"}])
    assert acceleration.criterion_digest(other, "a") == digest


# ---------------------------------------------------------------- the session, and when an approval would hold

def tiny_graph(path):
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    weight = numpy_helper.from_array(np.eye(2, dtype=np.float32), "w")
    graph = helper.make_graph([helper.make_node("MatMul", ["x", "w"], ["y"])], "tiny",
                              [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 2])],
                              [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 2])], [weight])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    onnx.save(model, path)
    return path


class Shifted:
    """A stand-in accelerated session: the CPU graph with an optional push toward the first class."""

    def __init__(self, path, bias=0.0, fail=False):
        import onnxruntime as ort
        self.inner = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        self.bias, self.fail = bias, fail

    def run(self, names, feed):
        if self.fail:
            raise RuntimeError("device lost")
        out = self.inner.run(names, feed)
        if self.bias:
            out[0] = out[0].copy()
            out[0][..., 0] += self.bias
        return out


@pytest.fixture
def fake_openvino(monkeypatch):
    """Pretend OpenVINO is installed; tests choose the stand-in session's behaviour."""
    behaviour = {"bias": 0.0, "fail": False, "opened": 0}

    def opened(path, options, name):
        behaviour["opened"] += 1
        return Shifted(path, behaviour["bias"], behaviour["fail"])

    monkeypatch.setattr(runtime, "availability", lambda name: None if name == "openvino" else "not_installed")
    monkeypatch.setattr(runtime, "open_accelerated", opened)
    return behaviour


@pytest.fixture
def no_criterion(monkeypatch):
    """Session tests write records without a project catalogue."""
    monkeypatch.setattr(runtime, "validators", [])


def apply_record(root, graph, **override):
    record = dict(version=1, runtime="openvino", checkId="acc_test", files={graph.name: runtime.sha256(graph)},
                  versions=runtime.versions(), device=runtime.device("openvino"), criterion={})
    record.update(override)
    (root / runtime.RECORD).write_text(json.dumps(record), encoding="utf-8")
    return record


def run(session):
    return session.run(None, {"x": np.array([[1.0, 2.0]], dtype=np.float32)})[0]


def test_without_a_record_every_photo_uses_the_reference_runtime(tmp_path, fake_openvino):
    graph = tiny_graph(tmp_path / "classifier.onnx")
    session = runtime.session(graph)
    assert run(session).tolist() == [[1.0, 2.0]]
    assert runtime.usage(tmp_path)[0] == {"reference": 1} and fake_openvino["opened"] == 0
    assert session.get_inputs()[0].name == "x"


def test_an_approval_is_never_used_and_names_what_it_no_longer_matches(
        tmp_path, fake_openvino, no_criterion, monkeypatch):
    graph = tiny_graph(tmp_path / "classifier.onnx")
    session = runtime.session(graph)
    fake_openvino["bias"] = 100.
    record = apply_record(tmp_path, graph)
    assert runtime.record_problem(tmp_path, record, graph) is None
    assert run(session).tolist() == run(runtime.session(graph)).tolist() == [[1.0, 2.0]]
    assert runtime.usage(tmp_path)[0] == {"reference": 2} and fake_openvino["opened"] == 0

    def stale(**change):
        return runtime.record_problem(tmp_path, apply_record(tmp_path, graph, **change), graph)

    assert stale(versions={"onnxruntime-module": "0.0"}) == "runtime_version_changed"
    assert stale(device={"kind": "cpu", "name": "다른 장치"}) == "device_changed"
    assert stale(files={graph.name: "0" * 64}) == "model_files_changed"
    assert stale(files={"other.onnx": runtime.sha256(graph)}) == "graph_not_checked"
    monkeypatch.setattr(runtime, "validators", [lambda root, record: "criterion_changed"])
    assert stale() == "criterion_changed"


@pytest.mark.parametrize(("case", "reason"), [
    ("changed_cutoff", "criterion_changed"),
    ("refused_again", "check_superseded"),
    ("missing_catalog", "criterion_unreadable"),
    ("original_unavailable", None),
])
def test_restored_graph_uses_only_the_local_criterion_and_checks(tmp_path, fake_openvino, case, reason):
    # The original installation may still be online when the recovered one starts.
    original, restored = tmp_path / "source", tmp_path / "recovered"
    root = restored / "models" / "m"
    root.mkdir(parents=True)
    graph = tiny_graph(root / "classifier.onnx")
    state = {"review_threshold": .6}
    for project in [original, restored]:
        db_path = project / "v2" / "catalog.sqlite"
        db_path.parent.mkdir(parents=True)
        acceleration._save({"project_dir": project}, dict(id="acc_test", modelId="m", runtime="openvino", state="passed"))
        if (case == "missing_catalog" and project == restored or
                case == "original_unavailable" and project == original):
            continue
        current = {"review_threshold": .5} if project == restored and case == "changed_cutoff" else state
        with sqlite3.connect(db_path) as db:
            db.execute("CREATE TABLE meta(body)")
            db.execute("INSERT INTO meta VALUES (?)", (json.dumps(current),))
    if case == "refused_again":
        acceleration._save({"project_dir": restored}, dict(id="later", modelId="m", runtime="openvino", state="refused"))
    old_catalog = original / "v2" / "catalog.sqlite"
    record = apply_record(root, graph, criterion=dict(catalog=str(old_catalog), digest=acceleration.criterion_digest(state, "m")))
    assert runtime.record_problem(root, record) == reason
    run(runtime.session(graph))
    assert runtime.usage(root)[0] == {"reference": 1}


def test_forced_runs_are_counted_and_unavailable_runtimes_raise(tmp_path, fake_openvino, monkeypatch):
    graph = tiny_graph(tmp_path / "classifier.onnx")
    session = runtime.session(graph)
    with runtime.forced("openvino") as ledger:
        run(session)
    assert ledger[("run", "classifier.onnx", "openvino")] == 1
    with runtime.forced("reference") as ledger:
        run(session)
    assert ledger[("run", "classifier.onnx", "reference")] == 1
    runtime.release(tmp_path)
    assert set(session._sessions) == {"reference"}
    monkeypatch.setattr(runtime, "open_accelerated", lambda *a: (_ for _ in ()).throw(runtime.Unavailable("initialisation_failed")))
    with pytest.raises(runtime.Unavailable), runtime.forced("openvino") as ledger:
        run(session)
    assert ledger[("unavailable", "initialisation_failed")] == 1


def test_a_provider_that_silently_falls_back_to_the_cpu_is_unavailable(tmp_path, monkeypatch):
    import onnxruntime as ort
    graph = tiny_graph(tmp_path / "classifier.onnx")
    monkeypatch.setattr(runtime, "availability", lambda name: None)
    monkeypatch.setattr(ort, "InferenceSession", lambda *a, **k: type("S", (), {
        "get_providers": lambda self: ["CPUExecutionProvider"], "disable_fallback": lambda self: None})())
    with pytest.raises(runtime.Unavailable) as raised:
        runtime.open_accelerated(graph, None, "tensorrt")
    assert raised.value.code == "initialisation_failed"


def test_tensorrt_needs_the_inspection_gpu(monkeypatch):
    import onnxruntime as ort
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["TensorrtExecutionProvider", "CPUExecutionProvider"])
    monkeypatch.setattr(runtime, "_tensorrt_libraries", lambda: True)
    monkeypatch.delenv("MODU_PATCH_ORT_DEVICE", raising=False)
    assert runtime.availability("tensorrt") == "no_inspection_gpu"
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CPUExecutionProvider"])
    assert runtime.availability("openvino") == "not_installed"


def test_cpu_inspection_on_a_gpu_install_needs_a_cpu_build_before_openvino(monkeypatch):
    monkeypatch.setattr(runtime, "reference_name", lambda: "cpu")
    monkeypatch.setattr(runtime, "availability", lambda name: "not_installed")
    monkeypatch.setattr(runtime, "versions", lambda: {"onnxruntime-gpu": "1"})
    guide = {g["id"]: g for g in acceleration.install_guide()}
    assert guide["openvino"]["blockedReason"] == "gpu_runtime_installed"
    assert not guide["openvino"]["commands"]
    monkeypatch.setattr(runtime, "versions", lambda: {"onnxruntime": "1"})
    guide = {g["id"]: g for g in acceleration.install_guide()}
    assert not guide["openvino"]["blockedReason"]
    assert guide["openvino"]["commands"][1] == "deploy/install-runtime openvino"
    assert all(not g["commands"] for g in acceleration.install_guide(can_manage=False))


def test_tensorrt_provider_without_its_libraries_is_not_installed(monkeypatch):
    """The GPU build of ONNX Runtime always lists the TensorRT provider; TensorRT itself is a separate install."""
    import onnxruntime as ort
    monkeypatch.setattr(ort, "get_available_providers",
                        lambda: ["TensorrtExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"])
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cuda:0")
    monkeypatch.setattr(runtime, "_tensorrt_libraries", lambda: False)
    assert runtime.availability("tensorrt") == "not_installed"
    guide = {g["id"]: g for g in acceleration.install_guide()}
    assert not guide["tensorrt"]["installed"] and guide["tensorrt"]["acceptanceRequired"]
    assert guide["tensorrt"]["commands"][1:] == ["deploy/install-runtime tensorrt", "deploy/teamctl restart"]
    assert guide["openvino"]["blockedReason"] == "gpu_inspection_active" and not guide["openvino"]["commands"]
    assert all(not g["commands"] for g in acceleration.install_guide(can_manage=False))
    monkeypatch.setattr(runtime, "_tensorrt_libraries", lambda: True)
    assert runtime.availability("tensorrt") is None


# ---------------------------------------------------------------- the check on a trained model

def tiny_classifier(root):
    """A small real ONNX classifier in the product's classifier contract (mean colour → two logits)."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    weight = numpy_helper.from_array(np.array([[4.0, -4.0], [-2.0, 2.0], [1.0, -1.0]], dtype=np.float32), "w")
    bias = numpy_helper.from_array(np.array([0.3, -0.3], dtype=np.float32), "b")
    graph = helper.make_graph(
        [helper.make_node("ReduceMean", ["input"], ["mean"], axes=[2, 3], keepdims=0),
         helper.make_node("MatMul", ["mean", "w"], ["product"]), helper.make_node("Add", ["product", "b"], ["logits"])],
        "classifier", [helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, 64, 64])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2])], [weight, bias])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    onnx.save(model, root / "classifier.onnx")
    (root / "model_meta.json").write_text(json.dumps({
        "task": "classification", "classes": ["NG", "OK"], "input_size": [64, 64],
        "mean": [0.485, 0.456, 0.406], "std": [0.229, 0.224, 0.225]}), encoding="utf-8")
    if not (root / "getitune-input.json").exists():  # the package reports photo counts per split from the recipe
        (root / "getitune-input.json").write_text(json.dumps({"rows": [["a.png", "OK", "train"], ["b.png", "NG", "val"]]}),
                                                  encoding="utf-8")


@pytest.fixture(scope="module")
def model(server):
    return new_model(server)


def new_model(server):
    app, api = server
    project = create(api, "가속 확인")
    imported(api, project, offset=7000)
    model_id = train(api, project)["modelId"]
    tiny_classifier(root_of(app, model_id))
    return project, model_id


def url(project, model_id, rest=""):
    return f"/api/v2/projects/{project}/models/{model_id}/acceleration{rest}"


def finish(api, project, model_id, check):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        report = api.get(url(project, model_id, "/checks/" + check["id"])).json()
        if report["state"] != "running":
            return report
        time.sleep(.2)
    raise AssertionError(report)


def root_of(app, model_id):
    return next(Path(app.state.project_dir).glob(f"*/models/{model_id}"))


def test_status_lists_runtimes_and_evaluation_photos(server, model):
    app, api = server
    project, model_id = model
    view = api.get(url(project, model_id))
    assert view.status_code == 200, view.text
    body = view.json()
    assert body["supported"] and body["evaluationPhotos"] == 4 and body["split"] == "val"
    assert {r["id"] for r in body["runtimes"]} == {"tensorrt", "openvino"}
    assert body["earlierApproval"] is None and body["referenceRuntime"] == "cpu"
    assert str(Path(app.state.project_dir).resolve()) not in view.text


def test_a_runtime_that_is_not_installed_is_refused_with_the_reason(server, model, monkeypatch):
    import onnxruntime as ort
    app, api = server
    project, model_id = model
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CPUExecutionProvider"])
    started = api.post(url(project, model_id, "/checks"), json={"runtime": "openvino"})
    assert started.status_code == 202, started.text
    report = finish(api, project, model_id, started.json())
    assert report["state"] == "refused" and report["reasons"] == ["not_installed"]
    refused = api.put(url(project, model_id), json={"runtime": "openvino", "checkId": report["id"]})
    assert refused.status_code == 409 and refused.json()["code"] == "measurement_only"


def test_a_passed_measurement_cannot_be_applied_and_is_outdated_by_a_new_criterion(server, fake_openvino):
    app, api = server
    # Releasing an earlier approval leaves a permanent event. This check needs an unused history.
    project, model_id = new_model(server)
    root = root_of(app, model_id)
    before = inspection_evidence.runtime_identity(root)
    report = finish(api, project, model_id, api.post(url(project, model_id, "/checks"), json={"runtime": "openvino"}).json())
    assert report["state"] == "passed", report
    assert report["counts"]["compared"] == 4 and report["counts"]["lenient"] == 0 and report["current"]
    assert report["reference"]["medianMs"] > 0 and report["accelerated"]["inferenceMs"] > 0
    assert report["maxAbsShift"] == 0 and report["photoSize"] == [64, 64]
    refused = api.put(url(project, model_id), json={"runtime": "openvino", "checkId": report["id"]})
    assert refused.status_code == 409 and refused.json()["code"] == "measurement_only"
    view = api.get(url(project, model_id)).json()
    assert view["earlierApproval"] is None and not view["events"] and view["checks"][0]["id"] == report["id"]
    assert not (root / runtime.RECORD).exists() and inspection_evidence.runtime_identity(root) == before
    assert api.patch(f"/api/v2/projects/{project}", json={"reviewThreshold": .91}).status_code == 200
    assert not api.get(url(project, model_id, "/checks/" + report["id"])).json()["current"]


def test_an_approval_of_an_earlier_version_decides_nothing_is_shown_and_can_be_removed(server, model, fake_openvino):
    """Ruling P4-2. The record matches in every respect; the accelerated runtime would push every photo to one class."""
    app, api = server
    project, model_id = model
    root = root_of(app, model_id)

    def judge():
        answer = api.post(f"/api/v2/projects/{project}/models/{model_id}/predict",
                          files={"file": ("a.png", png(dot=9000), "image/png")})
        assert answer.status_code == 200, answer.text
        return {key: value for key, value in answer.json().items() if key in ("verdict", "prediction", "confidence")}

    plain, identity = judge(), inspection_evidence.runtime_identity(root)
    from backend.tests.test_operating_model import _project
    owner = _project(app, project)
    current = acceleration.fingerprint(owner, model_id, "openvino")
    started = api.post(url(project, model_id, "/checks"), json={"runtime": "openvino"}).json()
    check = finish(api, project, model_id, started)
    assert check["state"] == "passed" and check["current"], check
    record = apply_record(root, root / "classifier.onnx", checkId=check["id"], appliedAt="2026-12-10T01:00:00+00:00",
                          appliedBy="manager", files=current["files"], criterion=dict(digest=current["criterion"]))
    try:
        assert runtime.record_problem(root, record, root / "classifier.onnx") is None
        fake_openvino.update(bias=100., opened=0)
        assert judge() == plain and fake_openvino["opened"] == 0
        assert inspection_evidence.runtime_identity(root) == identity
        assert api.get(url(project, model_id)).json()["earlierApproval"] == dict(
            runtime="openvino", checkId=check["id"], appliedAt="2026-12-10T01:00:00+00:00", appliedBy="manager",
            reason="measurement_only")
    finally:
        removed = api.put(url(project, model_id), json={"runtime": None})
    assert removed.status_code == 200 and removed.json()["earlierApproval"] is None
    assert removed.json()["events"][0]["action"] == "released" and not (root / runtime.RECORD).exists()
    assert judge() == plain


def test_a_passed_measurement_is_not_current_when_the_provider_stops_loading(server, model, fake_openvino, monkeypatch):
    _, api = server
    project, model_id = model
    endpoint = url(project, model_id)
    report = finish(api, project, model_id, api.post(endpoint + "/checks", json={"runtime": "openvino"}).json())
    assert report["state"] == "passed" and report["current"]
    monkeypatch.setattr(runtime, "availability", lambda name: "not_installed")
    old = api.get(endpoint + "/checks/" + report["id"]).json()
    assert old["state"] == "passed" and not old["current"]


def test_a_runtime_that_turns_rejects_toward_a_pass_is_refused(server, model, fake_openvino):
    app, api = server
    project, model_id = model
    meta = json.loads((root_of(app, model_id) / "model_meta.json").read_text(encoding="utf-8"))
    # Push every photo toward the normal class: rejects become passes or held passes.
    normal = meta["classes"].index("OK")
    fake_openvino["bias"] = 20.0 if normal == 0 else -20.0
    report = finish(api, project, model_id, api.post(url(project, model_id, "/checks"), json={"runtime": "openvino"}).json())
    assert report["state"] == "refused", report
    assert "lenient_verdict" in report["reasons"] or "score_shift" in report["reasons"]
    assert report["examples"] and report["examples"][0]["kind"] in ("lenient", "model_lenient", "score_shift")
    refused = api.put(url(project, model_id), json={"runtime": "openvino", "checkId": report["id"]})
    assert refused.status_code == 409


def test_no_equivalence_or_speed_claim_when_both_processing_steps_failed(server, model, fake_openvino, monkeypatch):
    # Both inference graphs ran. The result cannot be produced, e.g. an overlay cache is read-only.
    _, api = server
    project, model_id = model
    predict = acceleration.routes._predict

    def fail_after_inference(*args, **kwargs):
        result = predict(*args, **kwargs)
        if runtime._forced.get():
            raise OSError("result unavailable")
        return result

    monkeypatch.setattr(acceleration.routes, "_predict", fail_after_inference)
    endpoint = url(project, model_id)
    report = finish(api, project, model_id, api.post(endpoint + "/checks", json={"runtime": "openvino"}).json())
    assert report["state"] == "refused" and not report["current"]
    assert report["counts"]["compared"] == report["counts"]["same"] == 0
    assert report["counts"]["referenceFailed"] == report["counts"]["acceleratedFailed"] == report["total"] == 4
    assert {"reference_failed", "accelerated_failed", "photos_unavailable"} <= set(report["reasons"])
    assert report["speedup"] is None and report["reference"]["medianMs"] is None
    assert report["examples"][0]["kind"] == "both_failed"
    assert not report["examples"][0]["referenceVerdict"] and not report["examples"][0]["acceleratedVerdict"]


def test_a_later_refusal_outdates_the_passed_measurement_of_the_same_runtime(server, model, fake_openvino, monkeypatch):
    _, api = server
    project, model_id = model
    endpoint = url(project, model_id)

    def check(name="openvino"):
        return finish(api, project, model_id, api.post(endpoint + "/checks", json={"runtime": name}).json())

    def current(report):
        return api.get(endpoint + "/checks/" + report["id"]).json()["current"]

    passed = check()
    assert passed["current"]
    assert check("tensorrt")["state"] == "refused" and current(passed)  # a refusal of another runtime says nothing here
    predict = acceleration.routes._predict

    def lenient_review(*args, **kwargs):
        result = predict(*args, **kwargs)
        # This fixture's labels may all lie on one side of the cutoff. Force the exact change under test.
        if runtime._forced.get() == "reference":
            result.update(verdict="NG", prediction="NG", confidence=1.)
        elif runtime._forced.get() == "openvino":
            result.update(verdict="REVIEW", prediction="OK", confidence=1., heldModelGood=True)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(acceleration.routes, "_predict", lenient_review)
        refused = check()
    assert refused["state"] == "refused" and "lenient_verdict" in refused["reasons"]
    assert not current(passed)
    fresh = check()
    assert fresh["state"] == "passed" and fresh["current"] and not current(passed)


def test_recheck_order_survives_a_restart_and_history_pagination(tmp_path, monkeypatch):
    project = {"project_dir": tmp_path}
    (tmp_path / "v2").mkdir()
    catalog = acceleration._catalog(project)

    def save(check_id, state):
        acceleration._save(project, dict(id=check_id, modelId="m", runtime="openvino", state=state))

    def problem(check_id="first"):
        return acceleration._check_problem(catalog, "m", "openvino", check_id)

    save("first", "passed")
    assert problem() is None
    monkeypatch.setitem(acceleration._running, "second", {"report": {"modelId": "m"}})
    save("second", "running")
    assert problem() is None
    monkeypatch.delitem(acceleration._running, "second")
    assert problem() == "check_superseded"
    save("second", "refused")
    for i in range(12):
        save(str(i), "cancelled")
    assert all(r["state"] == "cancelled" for r in acceleration._checks(project, "m"))
    assert problem() == "check_superseded"
    save("third", "passed")
    assert problem("third") is None and problem() == "check_superseded"
    assert problem("missing") == "check_unreadable"
    save("fourth", "failed")
    assert problem("third") == "check_superseded"


def test_only_one_check_runs_at_a_time(server, model, monkeypatch):
    app, api = server
    project, model_id = model
    monkeypatch.setitem(acceleration._running, "acc_other", {"report": {"modelId": "other"}, "project": "x"})
    busy = api.post(url(project, model_id, "/checks"), json={"runtime": "openvino"})
    assert busy.status_code == 409 and busy.json()["code"] == "acceleration_check_busy"


def test_acceleration_routes_have_project_actions():
    from backend.api.v2.access import ROUTES
    assert ROUTES["set_acceleration"] == "manage" and ROUTES["start_acceleration_check"] == "operate"
    assert ROUTES["acceleration_status"] == ROUTES["acceleration_check"] == "read"


@pytest.mark.skipif("OpenVINOExecutionProvider" not in __import__("onnxruntime").get_available_providers(),
                    reason="ONNX Runtime with the OpenVINO execution provider is not installed")
def test_real_openvino_runtime_on_the_trained_model(server, model):
    app, api = server
    project, model_id = model
    report = finish(api, project, model_id, api.post(url(project, model_id, "/checks"), json={"runtime": "openvino"}).json())
    assert report["state"] == "passed", report
    assert report["counts"]["lenient"] == 0 and report["accelerated"]["inferenceMs"] is not None


# ---------------------------------------------------------------- the standalone package

@pytest.fixture
def package(server, model, tmp_path, monkeypatch):
    """The model package extracted and its predict.py imported with the CPU standing in for OpenVINO."""
    import importlib.util
    import io
    import sys
    import zipfile
    import onnxruntime as ort
    app, api = server
    project, model_id = model
    response = api.get(f"/api/v2/projects/{project}/models/{model_id}/package")
    assert response.status_code == 200, response.text
    folder = tmp_path / "package"
    zipfile.ZipFile(io.BytesIO(response.content)).extractall(folder)
    monkeypatch.syspath_prepend(str(folder))
    for name in ("portable", "patchcore_tiles", "inspection_tiles"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    spec = importlib.util.spec_from_file_location("accel_package_predict", folder / "predict.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    available = ort.get_available_providers()
    monkeypatch.setattr(ort, "get_available_providers", lambda: [*available, "OpenVINOExecutionProvider"])
    monkeypatch.setitem(module.RUNTIMES, "openvino", ("CPUExecutionProvider", {}))
    photos = tmp_path / "photos"
    photos.mkdir()
    for index in range(module.MIN_PHOTOS):
        (photos / f"part-{index}.png").write_bytes(png(dot=9100 + index))
    yield module, folder, photos
    for name in ("portable", "patchcore_tiles", "inspection_tiles"):
        sys.modules.pop(name, None)


def test_package_and_timing_use_the_loaded_runtime_without_a_cpu_distribution(server, model, monkeypatch):
    import importlib.metadata as distributions
    import io
    import zipfile
    import onnxruntime as ort
    from backend.api.v2 import model_timing, packages

    real_version = distributions.version

    def installed(name):
        if name == "onnxruntime":
            raise distributions.PackageNotFoundError(name)
        if name == "onnxruntime-gpu":
            return ort.__version__
        return real_version(name)

    monkeypatch.setattr(distributions, "version", installed)
    monkeypatch.setattr(packages, "version", installed)
    _, api = server
    project, model_id = model
    response = api.get(f"/api/v2/projects/{project}/models/{model_id}/package")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        pins = archive.read("requirements.txt").decode().splitlines()
        assert f"onnxruntime=={ort.__version__}" in pins
        assert not any(pin.startswith("onnxruntime-gpu==") for pin in pins)
        assert json.loads(archive.read("metadata.json"))["runtimeVersions"]["onnxruntime"] == ort.__version__
    assert model_timing._runtime_version() == f"onnxruntime {ort.__version__}"


def test_export_keeps_training_receipts_and_exporter_paths_on_the_server(server, model, tmp_path, monkeypatch):
    import io
    import zipfile
    import onnx
    from backend.api.v2 import packages

    _, api = server
    project, model_id = model
    original_metadata = packages.metadata
    graph = tmp_path / "local.onnx"
    binding = {"version_dir": str(tmp_path), "team_data": {"eligibility": [{"relative_path": "local.png"}]},
               "manifest_sha256": "a" * 64, "team_data_sha256": "b" * 64}

    def with_internal_data(*args):
        source, metadata = original_metadata(*args)
        saved = onnx.load_model(source)
        props = saved.graph.node[0].metadata_props
        props.add(key="pkg.torch.onnx.stack_trace", value=str(tmp_path / "train.py"))
        props.add(key="origin", value="keep")
        onnx.save_model(saved, graph)
        return graph, dict(metadata, training_provenance=binding)

    monkeypatch.setattr(packages, "metadata", with_internal_data)
    response = api.get(f"/api/v2/projects/{project}/models/{model_id}/package")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        encoded = archive.read("model.onnx")
        portable = onnx.load_model_from_string(encoded)
        assert str(tmp_path).encode() not in encoded
        assert [(p.key, p.value) for p in portable.graph.node[0].metadata_props] == [("origin", "keep")]
        onnx.checker.check_model(portable)
        raw = archive.read("metadata.json")
        assert str(tmp_path).encode() not in raw and b"local.png" not in raw
        assert json.loads(raw)["training_provenance"] == {"manifest_sha256": "a" * 64, "team_data_sha256": "b" * 64}
    assert str(tmp_path).encode() in graph.read_bytes()
    assert binding["team_data"]["eligibility"][0]["relative_path"] == "local.png"


def test_the_package_records_the_server_runtime_and_explains_the_local_check(server, model):
    import io
    import zipfile
    app, api = server
    project, model_id = model
    archive = zipfile.ZipFile(io.BytesIO(api.get(f"/api/v2/projects/{project}/models/{model_id}/package").content))
    meta = json.loads(archive.read("metadata.json"))
    assert meta["acceleration"] == {"serverRuntime": "cpu", "serverCheck": None, "localCheckRequired": True,
                                    "tolerance": acceleration.TOLERANCE}
    readme = archive.read("README.txt").decode()
    assert "7. 가속 실행 (선택)" in readme and "python predict.py --check openvino" in readme


def test_the_package_uses_an_accelerated_runtime_only_after_its_own_check_passes(package):
    module, folder, photos = package
    photo = next(photos.iterdir())
    before = module.predict(photo, runtime="openvino")
    assert before["runtime"] == "cpu" and before["runtimeFallback"] == "not_checked"
    assert before["trial"] is True and before["trialNotice"] == "비운영 검사 · 현장 판정 아님"
    assert module.predict(photo) == {k: v for k, v in before.items() if k not in ("runtime", "runtimeFallback")}
    report = module.check("openvino", photos)
    assert report["state"] == "passed", report
    assert report["counts"]["compared"] == module.MIN_PHOTOS and report["counts"]["lenient"] == 0
    accelerated = module.predict(photo, runtime="openvino")
    assert accelerated["runtime"] == "openvino"
    assert accelerated["trial"] is True and accelerated["trialNotice"] == before["trialNotice"]
    # Any change to the criterion the check bound sends photos back to the CPU.
    meta = folder / "metadata.json"
    meta.write_text(meta.read_text(encoding="utf-8").replace('"suspendOK": true', '"suspendOK": false'),
                    encoding="utf-8")
    assert module.predict(photo, runtime="openvino")["runtimeFallback"] == "check_outdated"


def test_an_accelerated_verdict_of_a_package_is_marked_whatever_the_model(package):
    """Review of 2026-12-23: the package of the operating model gave accelerated verdicts without the mark."""
    from backend.api.v2.display_names import TRIAL_NOTICE
    module, folder, photos = package
    path = folder / "metadata.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    del meta["trial"], meta["trialNotice"]  # as the package of the operating model
    meta["policy"]["suspendOK"] = False
    path.write_text(json.dumps(meta), encoding="utf-8")
    photo = next(photos.iterdir())
    reference = module.predict(photo)
    fallback = module.predict(photo, runtime="openvino")
    assert "trial" not in reference and fallback == dict(reference, runtime="cpu", runtimeFallback="not_checked")
    report = module.check("openvino", photos)
    assert report["state"] == "passed" and report["notice"] == "비교 측정 기록 · 현장 판정 아님"
    assert json.loads((folder / module.CHECK).read_text(encoding="utf-8"))["notice"] == report["notice"]
    for photo in photos.iterdir():
        accelerated = module.predict(photo, runtime="openvino")
        assert accelerated["runtime"] == "openvino" and accelerated["verdict"] != "OK"
        assert accelerated["trial"] is True and accelerated["trialNotice"] == TRIAL_NOTICE


def test_exported_classifier_replays_reject_stop(server, model, package, monkeypatch):
    import io
    import zipfile
    from PIL import Image
    from backend.api.v2 import calibration

    module, folder, photos = package
    photo = photos / "candidate.png"
    Image.new("RGB", (64, 64), (255, 0, 0)).save(photo)
    assert module.predict(photo)["verdict"] == "NG"
    monkeypatch.setattr(calibration, "project_reject_hold", lambda *_: "reject_safety")
    _, api = server
    project, model_id = model
    response = api.get(f"/api/v2/projects/{project}/models/{model_id}/package")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert json.loads(archive.read("metadata.json"))["policy"]["automaticRejectHeld"] is True
        guide = archive.read("README.txt").decode()
        assert "자동 불합격 중지" in guide and "reject_suspended" in guide
        assert "패키지를 다시 내려받으십시오" in guide
        archive.extractall(folder)
    result = module.predict(photo)
    assert result["prediction"] == "NG" and result["verdict"] == "REVIEW"
    assert result["reason"] == "reject_suspended" and result["trial"] is True
    assert module.check("openvino", photos)["state"] == "passed"
    assert module.predict(photo, runtime="openvino") == dict(result, runtime="openvino")


def test_the_package_checks_and_runs_the_same_masked_photos(package, monkeypatch):
    module, folder, photos = package
    meta = folder / "metadata.json"
    payload = json.loads(meta.read_text(encoding="utf-8"))
    payload["inspectionRegion"] = {
        "revision": 2, "outside": "mask",
        "include": [{"kind": "rect", "points": [[0, 0], [0.4, 1]]}], "exclude": [],
    }
    meta.write_text(json.dumps(payload), encoding="utf-8")
    actual = module._masked
    calls = []

    def masked(photo, region):
        calls.append((photo.name, region["revision"]))
        return actual(photo, region)

    monkeypatch.setattr(module, "_masked", masked)
    assert module.check("openvino", photos)["state"] == "passed"
    assert sorted(calls) == sorted([(p.name, 2) for p in photos.iterdir()] * 2)
    photo = next(photos.iterdir())
    standard = module.predict(photo)
    assert standard["inspectionRegion"]["revision"] == 2
    assert module.predict(photo, runtime="openvino") == dict(standard, runtime="openvino")


@pytest.mark.parametrize("suspended", [True, False])
def test_the_package_answers_a_hidden_area_like_the_product(package, monkeypatch, suspended):
    """No pass while something is hidden from the model, whatever metadata.json says about automatic passes."""
    from PIL import Image

    module, folder, photos = package
    meta = folder / "metadata.json"
    payload = json.loads(meta.read_text(encoding="utf-8"))
    payload["policy"]["suspendOK"] = suspended
    corner = {"kind": "rect", "points": [[0, 0], [0.1, 0.1]]}

    def answers(handling):
        payload["inspectionRegion"] = {"revision": 3, "outside": "review", "include": [],
                                       "exclude": [dict(corner, handling=handling)]}
        meta.write_text(json.dumps(payload), encoding="utf-8")
        return [module.predict(photo) for photo in (good, bad)]

    good, bad = photos / "good.png", photos / "bad.png"
    Image.new("RGB", (64, 64), (0, 255, 0)).save(good)
    Image.new("RGB", (64, 64), (255, 0, 0)).save(bad)
    passed, failed = answers("review")
    assert passed["prediction"] in payload["policy"]["normal"] and passed.get("reason") != "inspection_region_hidden"
    assert failed["verdict"] == "NG"
    held, failed = answers("mask")
    assert (held["verdict"], held["reason"]) == ("REVIEW", "inspection_region_hidden")
    assert held["inspectionRegion"]["heldVerdict"] == ("REVIEW" if suspended else "OK")
    assert failed["verdict"] == "NG" and "reason" not in failed and "heldVerdict" not in failed["inspectionRegion"]
    assert module.check("openvino", photos)["state"] == "passed"
    assert module.predict(good, runtime="openvino") == dict(held, runtime="openvino")
    # Not a pass candidate: it keeps its own answer.
    monkeypatch.setattr(module, "_predict", lambda *_: dict(prediction="good", confidence=.1, verdict="REVIEW"))
    assert "reason" not in module.predict(good)
    # A patch model never passes by itself and marks what would.
    monkeypatch.setattr(module, "_predict", lambda *_: dict(candidates=[], score=.1, verdict="REVIEW", verdictAtThreshold="OK",
                                                            reason="automatic_pass_suspended"))
    held = module.predict(good)
    assert (held["reason"], held["inspectionRegion"]["heldVerdict"]) == ("inspection_region_hidden", "REVIEW")
    # The runtime check compares what the two runtimes would have said, as the server does.
    if not suspended:
        monkeypatch.setattr(module, "_predict", lambda photo, crop, meta, root: dict(
            prediction="good", confidence=.9, verdict="OK" if module._providers != ["CPUExecutionProvider"] else "REVIEW"))
        monkeypatch.setitem(module.RUNTIMES, "openvino", ("OpenVINOExecutionProvider", {}))
        assert module.check("openvino", photos)["reasons"] == ["lenient_verdict"]


@pytest.mark.parametrize("marker,reason", [("modu.enhanced", "derived_image"), ("modu.synthetic", "synthetic")])
def test_package_only_inspects_originals_across_engines_and_regions(package, marker, reason, monkeypatch):
    from PIL import Image, PngImagePlugin

    module, folder, photos = package
    meta = json.loads((folder / "metadata.json").read_text())
    info = PngImagePlugin.PngInfo()
    info.add_text(marker, "1")
    for photo in photos.iterdir():
        Image.new("RGB", (32, 32)).save(photo, pnginfo=info)
    monkeypatch.setattr(module, "_session", lambda *_: pytest.fail("non-original reached inference"))
    for kind in ({}, {"task": "anomaly"}, {"engine": "patch"},
                 {"inspectionRegion": {"include": [], "outside": "review", "exclude": []}}):
        (folder / "metadata.json").write_text(json.dumps({**meta, **kind}))
        result = module.predict(photo)
        assert result["verdict"] == "REVIEW" and result["reason"] == reason
        assert result["trial"] is True and result["trialNotice"] == "비운영 검사 · 현장 판정 아님"
        assert "confidence" not in result and "score" not in result
        assert module.predict(photo, runtime="openvino") == dict(result, runtime="cpu", runtimeFallback="not_checked")
        report = module.check("openvino", photos)
        assert report["state"] == "refused" and report["counts"]["referenceFailed"] == module.MIN_PHOTOS
        assert report["counts"]["compared"] == 0


def test_package_keeps_clipped_and_multiframe_inputs_out_of_every_runtime(package, monkeypatch):
    from backend.tests.test_photo_input_safety import photo

    module, folder, photos = package
    meta = json.loads((folder / "metadata.json").read_text())
    monkeypatch.setattr(module, "_session", lambda *_: pytest.fail("unusable input reached inference"))
    for depth, reason in [(True, "unsupported_depth"), (False, "multiple_frames")]:
        for path in photos.iterdir():
            path.write_bytes(photo("TIFF", depth))
        for kind in ({}, {"engine": "patch"}, {"task": "anomaly"},
                     {"inspectionRegion": {"include": [], "outside": "review", "exclude": []}}):
            (folder / "metadata.json").write_text(json.dumps({**meta, **kind}))
            result = module.predict(path)
            assert result["verdict"] == "REVIEW" and result["reason"] == reason
            assert module.predict(path, runtime="openvino")["reason"] == reason
            report = module.check("openvino", photos)
            assert report["state"] == "refused" and report["counts"]["compared"] == 0


def test_unreadable_inputs_never_count_as_matching_acceleration_results(package):
    module, folder, photos = package
    assert module.check("openvino", photos)["state"] == "passed"
    assert (folder / module.CHECK).exists()
    for photo in photos.iterdir():
        photo.write_bytes(b"broken image")
    report = module.check("openvino", photos)
    assert report["state"] == "refused" and report["reasons"] == ["reference_failed"]
    assert report["counts"]["referenceFailed"] == module.MIN_PHOTOS
    assert report["counts"]["same"] == report["counts"]["compared"] == 0
    assert not (folder / module.CHECK).exists()


def test_the_package_check_refuses_few_photos_missing_runtimes_and_lenient_changes(package, monkeypatch):
    import onnxruntime as ort
    module, folder, photos = package
    next(photos.iterdir()).unlink()
    assert module.check("openvino", photos)["reasons"] == ["too_few_photos"]
    (photos / "extra.png").write_bytes(png(dot=9300))
    assert module.check("openvino", photos)["state"] == "passed"
    # A runtime that pushes every photo toward the normal class is refused and the earlier pass is withdrawn.
    meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    normal = meta["classes"].index(meta["policy"]["normal"][0])
    opened = module._session

    def biased(path):
        session = opened(path)
        if module._providers == ["CPUExecutionProvider"]:
            return session

        class Shift:
            def __getattr__(self, name):
                return getattr(session, name)

            def run(self, names, feed):
                out = session.run(names, feed)
                out[0][..., normal] += 20.0
                return out
        return Shift()
    monkeypatch.setattr(module, "_session", biased)
    refused = module.check("openvino", photos)
    assert refused["state"] == "refused" and refused["reasons"], refused
    assert refused["counts"]["lenient"] + refused["counts"]["scoreShiftExceeded"] > 0
    assert not (folder / module.CHECK).exists()
    assert module.predict(next(photos.iterdir()), runtime="openvino")["runtimeFallback"] == "not_checked"
    monkeypatch.setitem(module.RUNTIMES, "openvino", ("OpenVINOExecutionProvider", {}))
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CPUExecutionProvider"])
    assert module.check("openvino", photos)["reasons"] == ["not_installed"]


def test_the_bound_gpu_is_the_physical_device_behind_a_remapped_cuda_index(monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "1")
    assert runtime._physical(0) == "1"
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "GPU-abc, GPU-def")
    assert runtime._physical(1) == "GPU-def"
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES")
    assert runtime._physical(0) == "0"


def test_package_guide_describes_the_exported_model_decision():
    from backend.api.v2.packages import readme

    def guide(task, **policy):
        return readme({"task": task}, {"task": task, "policy": dict(suspendOK=True, **policy)}, [])

    sorting = guide("classification", normal=[], threshold=.6, defectThreshold=.6)
    assert "종류 분류" in sorting and "verdict는 null" in sorting
    assert "자동 합격" not in sorting and "불합격 후보" not in sorting
    from backend.api.v2.acceleration import package_readme
    instructions = "\n".join(package_readme({"tolerance": 0.001}, sorting=True))
    assert "고른 종류가 바뀐 사진" in instructions and "불량" not in instructions
    classification = guide("classification", normal=["양품"], threshold=1., defectThreshold=.5987)
    assert "패키지를 만들 때의 판정 기준" in classification
    assert "새로 만든 패키지를 다시 내려받으십시오" in classification
    assert "확신도가 1.0 이상이면 합격 후보" in classification
    assert "확신도가 0.5987 이상이면 불합격 후보" in classification
    region = dict(revision=3, evaluated=True, approvalBlockedBy="inspection_region_missed",
                  latestEvaluation=dict(originalTotal=158, evaluated=158, missed=1))
    measured = readme({"task": "classification"}, {
        "task": "classification", "policy": dict(normal=["양품"], threshold=1., defectThreshold=.6),
        "inspectionRegion": region}, [])
    assert "현재 검사 영역에서 불량을 놓쳤습니다. 놓친 사진의 이름표와 검사 영역을 확인하십시오." in measured
    assert "현재 영역에서 다시 평가한 시험 사진 158 / 158장 · 놓친 불량 1장" in measured
    moved = readme({"task": "classification"}, {
        "task": "classification", "policy": dict(normal=["양품"], threshold=1., defectThreshold=.6),
        "inspectionRegion": dict(revision=3, evaluated=False, approvalBlockedBy="inspection_region_normal_changed")}, [])
    assert "영역 평가 이후 양품 이름표가 바뀌었습니다. 현재 기준으로 다시 평가하십시오." in moved
    assert "놓친 불량 0장" not in moved
    anomaly = guide("anomaly", threshold=.8901, failThreshold=.9145)
    assert "이상 점수가 0.8901 미만" in anomaly and "이상 점수가 0.9145 이상" in anomaly
    assert "자동 불합격 기준이 없습니다" in guide("anomaly", threshold=.09, failThreshold=None)
    assert "이상 점수가 0.09 이상" in guide("anomaly", threshold=.09)
    for task, word in (("detection", "박스"), ("segmentation", "영역")):
        location = guide(task, threshold=.6)
        assert f"찾은 {word}의 가장 높은 확신도가 0.6 이상" in location
        subject = "박스가" if task == "detection" else "영역이"
        assert f"확신도가 0.4 이상인 {subject} 없으면 합격 후보입니다. 그 사이는 재검입니다." in location
        assert "정확한 기준값은 metadata.json에 있습니다." in location


def test_tensorrt_keeps_cuda_fallback_at_reference_precision(tmp_path, monkeypatch):
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cuda:1")
    _, (provider, options), _ = runtime._providers("tensorrt", tmp_path)
    assert provider == "CUDAExecutionProvider"
    assert options["device_id"] == 1 and options["use_tf32"] == 0


def test_release_compares_the_check_even_for_the_same_runtime(server, model):
    app, api = server
    project, mid = model
    root = root_of(app, mid)
    path = url(project, mid)
    apply_record(root, root / "classifier.onnx", checkId="first")
    before = api.get(path).json()
    seen = before["earlierApproval"]
    apply_record(root, root / "classifier.onnx", checkId="second")

    def release(view):
        return api.put(path, json=dict(runtime=None, expectedRuntime=view["runtime"], expectedCheckId=view["checkId"]))

    assert release(seen).status_code == 409
    fresh = api.get(path).json()
    assert fresh["earlierApproval"]["checkId"] == "second" and fresh["events"] == before["events"]
    assert release(fresh["earlierApproval"]).json()["earlierApproval"] is None
