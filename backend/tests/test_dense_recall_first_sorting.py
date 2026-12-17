from backend.api.v2.localization_gate import recall_first_sorting


def test_score_ties_route_to_review_and_lower_good_scores_are_saved():
    rows = [
        (True, 0.4, None),
        (True, 0.7, None),
        (False, 0.4, None),
        (False, 0.1, None),
    ]
    assert recall_first_sorting(rows) == dict(
        threshold=0.4, defects=2, good=2, goodSaved=1
    )


def test_missing_defect_prediction_requires_review_of_every_photo():
    assert recall_first_sorting([(True, None), (False, None)]) == dict(
        threshold=0.0, defects=1, good=1, goodSaved=0
    )
    assert recall_first_sorting([(False, 0.3)]) is None
