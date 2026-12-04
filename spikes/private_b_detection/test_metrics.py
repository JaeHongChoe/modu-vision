import numpy as np
import pytest

from spikes.private_b_detection.metrics import evaluate, operating_points, prepare, summarize


def photo(truth, predictions, **kwargs):
    return prepare(dict(group="part", size=[1280, 960], truth=truth,
                        predictions=predictions, **kwargs), 1280)


def test_lenient_can_catch_two_truth_boxes_and_two_predictions_can_catch_same_truth():
    row = photo([[0, 0, 100, 10], [0, 1, 100, 10]],
                [[5, 2, 8, 4, .9], [20, 2, 23, 4, .8]])
    report = summarize([row], [.8])
    assert report["recall"] == 1
    assert report["false_per_photo"] == 0
    assert report["iou30"] == report["iou50"] == 0


def test_center_and_iou_rules_require_positive_intersection():
    row = photo([[0, 0, 100, 10]], [[0, -20, 100, 30, .9], [100, 0, 110, 10, .8],
                                   [10, -30, 11, 38, .7]])
    assert row.first_hits.tolist() == [.9]
    assert row.false_scores.tolist() == [.8]
    center_only = photo([[0, 0, 100, 10]], [[10, -30, 11, 38, .7]])
    assert center_only.first_hits.tolist() == [.7]


def test_score_order_one_to_one_and_clean_alarm_denominators():
    defect = photo([[0, 0, 20, 20], [0, 0, 20, 20]], [[0, 0, 20, 20, .85]])
    clean = photo([], [[10, 0, 20, 10, .7]], overflow=.6)
    report = summarize([defect, clean], [.7, .7])
    assert report["iou30"] == report["iou50"] == .5
    assert report["photo_hit"] == report["clean_alarm"] == 1
    assert report["false_per_photo"] == .5
    assert report["truncated_photos"] == 0
    assert report["size_bins"][1]["total"] == 2


def test_ties_excluded_as_unit_and_no_truth_is_undefined():
    clean = photo([], [[0, 0, 1, 1, .5], [2, 2, 3, 3, .5]])
    threshold = operating_points([clean])[1]
    assert threshold == np.nextafter(.5, np.inf)
    report = summarize([clean], [threshold])
    assert report["recall"] is None and report["photo_hit"] is None
    assert report["false_per_photo"] == report["clean_alarm"] == 0
    assert operating_points([clean], grid=True)[1] > .5


def test_fixed_threshold_lists_must_cover_all_photos():
    with pytest.raises(ValueError):
        summarize([photo([], [])], [])


def test_aps_calibrates_on_validation_and_reports_actual_test_budget():
    truth = [[0, 0, 20, 20]]
    validation = photo(truth, [[0, 0, 20, 20, .5], [25, 25, 26, 26, .4]])
    test = photo(truth, [[0, 0, 40, 20, .6], [25, 25, 26, 26, .55], [30, 30, 31, 31, .45]])
    fixed = evaluate({"val": [validation], "test": [test]}, "aps")["fixed"][1]
    assert fixed["thresholds"] == {"test": 0.}
    assert fixed["pooled"]["false_per_photo"] == 2
    assert fixed["pooled"]["iou50"] == 1


def test_size_bins_downscale_large_photos_without_upscaling_small_ones():
    truth = [[0, 0, 15, 15]]
    small = prepare(dict(group="part", size=[640, 480], truth=truth, predictions=[]), 1280)
    large = prepare(dict(group="part", size=[2048, 1535], truth=[[0, 0, 24, 24]], predictions=[]), 1280)
    assert small.size_bins.tolist() == large.size_bins.tolist() == [0]
