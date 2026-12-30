"""Synthetic records. Exercise the decision and chart readers without opening a model."""
from types import SimpleNamespace

import pytest

from backend import release_gate
from backend.api.v2 import (
    calibration, classification_assessment, designation, evaluation_charts, evaluation_orientation,
    inspection_region, model_binding, model_manifests, model_use, report_tables, review_counts,
    routing_forecast, store, stored_results, training_options, verdict,
)
from backend.engine import getitune_runtime


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / "m"
    root.mkdir()
    labels = ["good", "bad"]
    model = SimpleNamespace(root=root, metadata=dict(classes=labels, passGate=dict(normalClass="good", cutoff=None)),
                            validation_scores=lambda: [("bad", "good", .55)], files=None)
    project = dict(id="p", task="classification", project_dir=str(tmp_path), models_dir=str(tmp_path))
    state = dict(normal_label="good", labels=labels, photos={}, photoLabels=[], review_threshold=.6)
    entry = dict(manifestDigest="frozen", frozenSource=str(tmp_path), evaluation=dict(
        split="test", total=1, confusion=dict(labels=labels, cells=[[0, 0], [1, 0]]),
        predictionRows=[dict(photoId="other", truth="bad", prediction="good", confidence=.55)]))
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: model)
    monkeypatch.setattr(stored_results, "require", lambda *_: None)
    monkeypatch.setattr(model_manifests, "test_photo_ids", lambda *_: {"original"})
    return project, state, entry, model


def test_no_line_chart_and_replay_guard(source):
    project, state, entry, model = source
    assert not release_gate.automatic_pass() and not release_gate.line()
    preview, error = evaluation_charts._classification(project, "m", entry, state, None)
    assert not error and preview["fixedReason"] == "training_cutoff"
    point = next(row for row in preview["sweep"] if row["threshold"] == .6)
    assert point["passCandidateDefects"] == point["held"]["review"] == 1
    scores, error = classification_assessment.replay(entry, model.metadata["classes"], project=project)
    assert scores is None and error["reason"] == "manifest_mismatch"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="P2 시험 사진 번호 불일치")
def test_chart_requires_test_identity(source):
    project, state, entry, _ = source
    preview, _ = evaluation_charts._classification(project, "m", entry, state, None)
    assert all(point.get("testPassCandidateDefects") is None for point in preview["sweep"])


@pytest.fixture
def retest(source, monkeypatch):
    project, state, entry, model = source
    model.metadata["passGate"]["cutoff"] = .8
    model.validation_scores = lambda: [("bad", "bad", .99)] * 100
    (model.root / "validation-groups.json").write_text(str(list(range(100))))
    entry["evaluation"] = dict(split="test", predictionRows=[
        dict(photoId=str(i), prediction=label, truth=label, confidence=.95)
        for i, label in enumerate(["good"] * 5 + ["bad"] * 5)])
    state.update(jobs={"m": entry}, fieldAuditPercent=10,
                 photos={row["photoId"]: dict(label=row["truth"], split="test")
                         for row in entry["evaluation"]["predictionRows"]})
    monkeypatch.setattr(training_options.model_description, "require", lambda *_: None)
    monkeypatch.setattr(store, "metadata", lambda *_: (state, {"labels": {"good": 5, "bad": 5}}))
    monkeypatch.setattr(stored_results, "row", lambda p, m, job: job)
    monkeypatch.setattr(inspection_region, "same_as_training", lambda *_: True)
    monkeypatch.setattr(evaluation_orientation, "stands", lambda *_: True)
    monkeypatch.setattr(model_binding, "evaluation_files", lambda *_: SimpleNamespace(same=True))
    metrics = training_options._score(None, project, ["m"], "test", state, limits={})["models"][0]
    entry["evaluations"] = [dict(id="r", metrics=metrics)]
    latest = dict(id="r", evaluated=10, metrics=metrics)
    use = model_use.retested(project, state, "m", latest)
    result = dict(currentEvaluation=latest, modelUse=use)
    monkeypatch.setattr(store, "read_state", lambda *_: state)
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: (
        result, state, entry, dict(automaticPassSuspended=True), [], False))
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: {})
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: None)
    monkeypatch.setattr(designation, "would_reenter", lambda *_: False)
    monkeypatch.setattr(designation, "reevaluated", lambda *_: True)
    monkeypatch.setattr(evaluation_orientation, "training", lambda *_: None)
    monkeypatch.setattr(calibration, "project_reject_hold", lambda *_: False)
    monkeypatch.setattr(routing_forecast, "daily_volume", lambda *_: None)
    monkeypatch.setattr(routing_forecast, "labelled_defects", lambda *_: 5)
    return routing_forecast.told(routing_forecast.forecast(None, project, "m"))


def test_retest_model_and_operating_rule(retest):
    assert retest["held"] and retest["modelUse"]["good"] == retest["modelUse"]["defects"] == 5
    assert retest["modelUse"]["goodPassed"] == 5
    assert verdict.routed("OK", retest["held"]) == "REVIEW"
    assert retest["evaluation"]["photos"] == 10


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="P3 재평가의 합격 후보를 재검에서 누락")
def test_retest_held_passes(retest):
    ev = retest["evaluation"]
    assert (ev["passed"], ev["review"], retest["daily"]["toPerson"]) == (0, 5, 550)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="P4 재평가의 양품을 0장으로 표시")
def test_retest_goods(retest):
    assert retest["evaluation"]["good"] == retest["modelUse"]["good"]


def test_not_usable_is_not_all_review():
    rows = [("bad", "good", .95)] * 3 + [("bad", "bad", .95)] * 2 + [("good", "good", .95)] * 5
    use = model_use.answer(verdict.validation_counts(rows, {"good"}, .8), split="test")
    assert use["code"] == "not_usable" and use["missed"] == 3
    routed = [dict(defective=t == "bad", verdict=verdict.routed(verdict.verdict(p, c, {"good"}, .8), True))
              for t, p, c in rows]
    assert review_counts.routed_counts(routed, True, 10, "test", lambda _: False)["toPerson"] == 8


def test_unknown_bound_and_table():
    assert model_use.answer(dict(good=6, defects=0, missed=0))["missed"] is None
    assert model_use.miss_upper(9, 1, 4) == (None, None)
    assert model_use.miss_upper(9, 0, 4) == (52.8, 4)
    assert model_use.answer(dict(good=6, defects=7, total=12, review=0, reviewGood=0,
                                 missed=0, rejected=0))["cells"] is None
