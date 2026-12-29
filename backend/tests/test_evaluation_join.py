"""The evidence readers agree when a job has distinct selection and test cohorts."""
import pytest

from backend.api.v2 import designation, drift_watch, localization_gate, pass_progress

# What the evaluation allows is asked here. The change watch holds a model without a comparison set by itself.
STATE = {"photoLabels": [], "activeModelId": "m", drift_watch.SETTINGS: dict(holdAt="off")}
TEST = dict(split="test", defects=30, missed=0)


@pytest.mark.parametrize("facts", [
    dict(TEST, split="val"), dict(TEST, split="val", heldOutDefects=30), dict(TEST, selectionMissed=1),
    dict(TEST, selectionMissed=False), dict(TEST, criterion=dict(counted="yes")),
    dict(TEST, criterion=dict(measured=.5, inUse=.6, counted=False)),
])
def test_only_a_measured_test_can_open_the_gate_or_complete_the_list(facts):
    project = {"task": "detection"}
    assert designation.model_criterion(project, STATE, "m", TEST)["rule"] == "stored_evaluation"
    held = designation.model_criterion(project, STATE, "m", facts)
    assert held["rule"] == "held" and not held["certification"]["met"]
    rows, *_ = pass_progress.conditions(project, "m", STATE, {}, {}, True, facts)
    assert any(item["state"] != "met" for item in rows if item["key"].startswith("stored") or item["key"] == "other")


def test_low_photo_recall_on_validation_refuses_even_with_perfect_test_and_many_boxes():
    good = dict(split="test", perClass={"a": dict(found=100, missed=0)}, defectivePhotos=10, photosWithMatchedDefect=10)
    assert localization_gate.inspection_refusal("detection", good) is None
    weak = dict(good, split="val", photosWithMatchedDefect=5, perClass={"a": dict(found=100, missed=5)})
    result = dict(good, validation=weak)
    assert localization_gate.inspection_refusal("detection", result)["reason"] == "few_photos"
    assert localization_gate.inspection_refusal("detection", dict(weak, validation=good))["reason"] == "few_photos"


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
@pytest.mark.parametrize("size", [29, 30, 31])
def test_one_preview_draw_and_the_same_counts_at_training(monkeypatch, task, size):
    from backend.api.v2 import missed_evidence, model_use, splits
    from backend.tests.test_split_record_2026_12_22 import project_state, split

    monkeypatch.setattr(missed_evidence, "overlay", lambda project, state: state)
    state = project_state(task, size // 2, size - size // 2, normal_label="good")
    with monkeypatch.context() as patch:
        draws = []
        assign = splits.assign

        def place(*args, **kwargs):
            draws.append(assign(*args, **kwargs))
            return draws[-1]

        patch.setattr(splits, "assign", place)
        plan = model_use.evaluation_plan({"task": task}, state)
        assert len(draws) == 1
    used = split(task, state)
    assert draws[0] == used
    sample = plan["evaluationSample"]
    assert sample["split"] == ("test" if size >= 30 else "val")
    assert sample["minimum"] == model_use.MIN_COMPARED
    assert sample["good"] + sample["defects"] == list(used.values()).count(sample["split"])
    now = plan["heldOutOutlook"].now
    assert sample["defects"] == (now.testDefects if size >= 30 else now.validationDefects)


def test_a_later_split_change_cannot_move_a_detection_score_to_another_photo(tmp_path):
    from backend.tests.test_certifying_cohort_2026_12_22 import detector

    model = detector(tmp_path, True)
    model.project["photos"] = {"val0": {"split": "test"}, "test0": {"split": "train"}}
    assert model.evaluation_rows("test")["rows"][0][3] == "test0"
    assert model.evaluation_rows("val")["rows"][0][3] == "val0"
    assert not detector(tmp_path, False).evaluation_rows("test")["rows"]


def test_detection_checks_the_scores_against_each_cohort_separately(tmp_path):
    from backend.api.v2 import result_agreement
    from backend.tests.test_certifying_cohort_2026_12_22 import detector

    result = detector(tmp_path, True).saved_evaluation()
    result["validationScores"].pop()
    result["validation"]["totalPhotos"] -= 1
    result_agreement.check("detection", result)
    for key in ("testScores", "validationScores"):
        with pytest.raises(ValueError):
            result_agreement.check("detection", dict(result, **{key: result[key][:-1]}))


def test_validation_location_misses_are_not_zero_or_false_passes_in_the_designation():
    records = dict(candidate=dict(missed=0, selectionMissed=2),
                   passCriterion=dict(facts=dict(missed=0, selectionMissed=3)),
                   current=dict(selectionMissed=7))
    result = designation.known_misses(records)
    assert result == dict(missed=0, missedLocations=0, misclassifiedDefects=0, selectionMissed=3)
    assert designation.KnownMisses(**result).selectionMissed == 3
