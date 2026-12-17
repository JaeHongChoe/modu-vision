from itertools import product

import pytest

from spikes.getitune.dense_resolution import pixel_iou
from spikes.getitune.dense_diagnosis import matched_boxes


@pytest.mark.parametrize(
    "box", [(1.8, 1.8, 2.1, 2.1), (0.3, 0.2, 3.8, 4.2), (2.0, 1.0, 3.0, 2.0)]
)
def test_integer_oracle_matches_exhaustive_integer_rectangles(box):
    x, y, r, b = box
    exact = 0.0
    for l, t, right, bottom in product(range(6), repeat=4):
        if right <= l or bottom <= t:
            continue
        intersection = max(0, min(right, r) - max(l, x)) * max(
            0, min(bottom, b) - max(t, y)
        )
        exact = max(
            exact,
            intersection
            / ((r - x) * (b - y) + (right - l) * (bottom - t) - intersection),
        )
    assert pixel_iou(box) == pytest.approx(exact)


def test_diagnosis_lower_confidence_box_cannot_claim_an_already_matched_object():
    truth = [dict(cls="defect", x=0, y=0, w=8, h=5)]
    predictions = [dict(**truth[0], confidence=0.8), dict(**truth[0], confidence=0.3)]
    assert matched_boxes(truth, predictions) == {0: 0.8}
