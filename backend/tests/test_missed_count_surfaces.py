"""One missed-defect count on every surface, and the location count beside it under its own name.

The headline "놓친 불량" is the photo-verdict count: a defective photo the model would pass at the threshold
before the automatic-pass hold. Detection and segmentation also count defective photos whose marked defect the
model did not locate; that second number is never shown under the first one's name, and either number keeps
automatic pass closed and asks for a written reason when designating.
"""

import pytest

from backend.api.v2 import designation, report_cover, training_options
from backend.tests.drift_seed import WATCH_OFF


def detection_result():
    # 12 defective validation photos: 11 the model sent to rejection or review without finding the marked box,
    # one it passed. 6 good photos, one rejected.
    rows = []
    for i in range(12):
        passed = i == 0
        rows.append(dict(id=f"d{i}", defective=True, split="val", verdict="REVIEW" if passed else "NG",
                         verdictAtThreshold="OK" if passed else "NG"))
    for i in range(6):
        rows.append(dict(id=f"g{i}", defective=False, split="val", verdict="NG" if i == 0 else "REVIEW",
                         verdictAtThreshold="NG" if i == 0 else "OK"))
    return dict(split="val", total=18, defectivePhotos=12, photosWithMatchedDefect=0,
                passEvidence=dict(falsePasses=1), photos=rows)


def segmentation_result():
    rows = [dict(id=f"d{i}", defective=True, split="val", verdict="NG", verdictAtThreshold="OK" if i < 2 else "NG")
            for i in range(10)]
    return dict(split="val", total=10, validationRecall=dict(photo=dict(total=10, hit=3)), photos=rows)


@pytest.mark.parametrize("task,result,missed,located", [
    ("detection", detection_result(), 1, 12),
    ("segmentation", segmentation_result(), 2, 7),
])
def test_the_headline_is_the_photo_verdict_and_the_location_count_is_separate(task, result, missed, located):
    facts = designation.summarize({"task": task}, {}, result)
    assert facts["missed"] == missed
    assert facts["missedLocations"] == located
    # The photo-verdict count is what a person would see pass: the same rows counted directly.
    defective = [r for r in result["photos"] if r["defective"]]
    assert designation.would_pass(defective) == missed
    # Model comparison counts the same verdict before the hold for each compared photo.
    compared = sum(training_options.model_verdict(r) == "OK" for r in defective)
    assert compared == missed
    assert designation.warning_for(facts) == "missed_defects"


def test_location_misses_alone_still_warn_and_keep_automatic_pass_closed():
    result = detection_result()
    result["passEvidence"] = dict(falsePasses=0)
    for row in result["photos"]:
        if row["defective"]:
            row.update(verdict="NG", verdictAtThreshold="NG")
    facts = designation.summarize({"task": "detection"}, {}, result)
    assert facts["missed"] == 0 and facts["missedLocations"] == 12
    assert designation.warning_for(facts) == "missed_locations"
    assert designation.has_misses(facts)
    # The minimum is the floor of 30 at the least, so the evaluation needs that many defect photos.
    enough = dict(facts, split="test", defects=max(facts["defects"], designation.MINIMUM_FLOOR))
    state = dict(photoLabels=[], activeModelId="m", **WATCH_OFF)
    assert designation.pass_criterion(state, "m", enough)["rule"] == "held"
    located = dict(enough, missedLocations=0)
    assert designation.pass_criterion(state, "m", located)["rule"] == "stored_evaluation"
    # A lower value stored by an earlier version is read as the floor.
    assert designation.pass_criterion(dict(state, autoPassMinimumDefects=1), "m", dict(located, defects=5))["rule"] == "held"


def test_a_defect_labelled_as_a_normal_class_keeps_the_automatic_pass_closed_even_with_enough_defects():
    facts = dict(split="test", defects=40, missed=0, missedLocations=None, misclassifiedDefects=2)
    state = dict(photoLabels=[], activeModelId="m", **WATCH_OFF)
    assert designation.has_misses(facts)
    assert designation.pass_criterion(state, "m", facts)["rule"] == "held"
    assert designation.pass_criterion(state, "m", dict(facts, misclassifiedDefects=0))["rule"] == "stored_evaluation"


def test_classification_has_no_location_count():
    result = {"confusion": {"labels": ["OK", "NG"], "cells": [[3, 0], [2, 1]]}}
    facts = designation.summarize({"task": "classification"}, {}, result)
    assert facts["missed"] == 2 and facts["missedLocations"] is None


def test_report_cover_and_stored_line_use_the_same_names():
    facts = designation.summarize({"task": "detection"}, {}, detection_result())
    line = report_cover.stored_line(dict(facts=facts, minimumDefects=30))
    assert "놓친 불량 1장" in line
    assert "위치를 찾지 못한 불량 사진 12장" in line
    # The location figure is never printed under the missed-defect name.
    assert "놓친 불량 12" not in line


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
def test_compare_patch_photo_uses_photo_score_even_when_local_peak_exceeds_threshold(task):
    geometry = "regions" if task == "segmentation" else "boxes"
    local = dict(x=4, y=2, w=30, h=32, cls="defect", confidence=.81)
    held = dict(verdict="REVIEW", verdictAtThreshold="OK", score=.49, threshold=.55,
                **{geometry: [local]})
    if task == "classification":
        held.update(prediction="양품", confidence=.51)
    assert training_options._scorable(task, held, patch=True)
    for invalid in (None, True, float("inf"), -1):
        assert not training_options._scorable(task, dict(held, score=invalid), patch=True)
    assert not training_options._scorable(task, dict(held, threshold=float("nan")), patch=True)
    call = training_options.photo_call("t", held, training_options.model_verdict(held), patch=True)
    assert (call["modelVerdict"], call["verdict"]) == ("OK", "REVIEW")
    assert call["patchScore"] == .49 and call["patchThreshold"] == .55
    assert call["score"] == (.51 if task == "classification" else .81)
    assert call["boxes"] == [dict(local, cls=None)]


def test_compare_photo_call_keeps_the_verdict_before_the_hold():
    held = dict(verdict="REVIEW", reason="unverified_empty_detection", boxes=[])
    call = training_options.photo_call("p1", held, training_options.model_verdict(held))
    assert call["verdict"] == "REVIEW" and call["modelVerdict"] == "OK"
    assert call["boxes"] == [] and call["score"] == 0.0
    found = dict(verdict="NG", boxes=[dict(x=1, y=2, w=3, h=4, cls="긁힘", confidence=0.8)])
    call = training_options.photo_call("p2", found, training_options.model_verdict(found))
    assert call["modelVerdict"] == "NG" and call["score"] == 0.8
    assert call["boxes"] == [dict(x=1.0, y=2.0, w=3.0, h=4.0, cls="긁힘", confidence=0.8)]


def test_compare_photo_call_distinguishes_anomaly_distance_from_confidence():
    result = dict(verdict="REVIEW", heldModelGood=True, score=1.3497, regions=[])
    call = training_options.photo_call("p", result, training_options.model_verdict(result), anomaly=True)
    assert call["modelVerdict"] == "OK" and call["verdict"] == "REVIEW"
    assert call["score"] is None and call["anomalyScore"] == 1.3497 and call["regions"] == 0
    for value in (None, float("nan"), float("inf")):
        unavailable = training_options.photo_call("p", dict(result, score=value), "REVIEW", anomaly=True)
        assert unavailable["score"] is None and unavailable["anomalyScore"] is None


def test_compared_classification_miss_survives_threshold_review():
    result = dict(prediction="양품", verdict="REVIEW", confidence=0.9876)
    call = training_options.photo_call("p", result, "REVIEW", missed=True)
    assert call["verdict"] == "REVIEW" and call["modelVerdict"] == "REVIEW"
    assert call["missed"] is True and call["score"] == 0.9876 and call["anomalyScore"] is None


@pytest.mark.parametrize("saved", [True, False])
def test_renamed_good_class_preserves_correctness_and_pre_threshold_misses(tmp_path, monkeypatch, saved):
    from backend.api.v2 import inspection_region, model_manifests, model_timing, routes
    from backend.engine import getitune_runtime

    project = dict(task="classification", models_dir=tmp_path)
    inputs = [("a", "흠", "원형", .99), ("b", "원판", "원형", .99),
              ("c", "흠", "흠", .98), ("d", "흠", "원형", .47)]
    evaluation = dict(split="test", readUpright=True, confusion=dict(labels=["원형", "흠"]),
                      predictionRows=[dict(photoId=pid, truth=truth, prediction=pred, confidence=conf)
                                      for pid, truth, pred, conf in inputs])
    state = dict(normal_label="원판", normal_aliases=["원형"], labels=["원판", "흠"],
                 jobs={"m": dict(evaluation=evaluation)},
                 photos={pid: dict(label=truth, split="test", name=pid, sha256=model_manifests.digest_bytes(b"stored"))
                         for pid, truth, _, _ in inputs})
    path = tmp_path / "photo"
    path.write_bytes(b"stored")
    monkeypatch.setattr(model_manifests, "object_path", lambda *_: path)
    monkeypatch.setattr(inspection_region, "same_as_training", lambda *_: saved)
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: None)
    monkeypatch.setattr(model_timing, "record_comparison", lambda *_: None)

    def predict(request, project, model, data, name, **kwargs):
        assert not saved
        row = next(row for row in evaluation["predictionRows"] if row["photoId"] == name)
        return dict(row, verdict="NG" if name == "c" else "REVIEW", heldModelGood=name in ("a", "b"))

    monkeypatch.setattr(routes, "_predict", predict)
    metrics = training_options._score(None, project, ["m"], "test", state)["models"][0]
    assert metrics["missed"] == 2 and metrics["wrong"] == 2
    assert metrics["falseRejects"] == 0
    assert [row["missed"] for row in metrics["photos"]] == [True, False, False, True]
    assert [row["modelVerdict"] for row in metrics["photos"]] == ["OK", "OK", "NG", "REVIEW"]
    # The model comparison shows the saved criterion, while ranking still sees both class errors.
    shown = training_options._score(None, project, ["m"], "test", state, comparison=True)["models"][0]
    assert shown["missed"] == 1 and shown["wrong"] == 2
    assert [row["missed"] for row in shown["photos"]] == [True, False, False, False]
