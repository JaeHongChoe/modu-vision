"""Two outlines of one small defect count as the same mark; marks of two defects beside each other do not (S299)."""
import base64
import io

import numpy as np
import pytest
from PIL import Image

from backend.api.v2 import label_quality as lq


def rect(x, y, w, h):
    return [[x, y], [x + w - 1, y], [x + w - 1, y + h - 1], [x, y + h - 1]]


def octo(x, y, s):
    """A round dot of ``s`` pixels, as the corners a person would click."""
    c, e = max(1, round(s * .3)), s - 1
    return [[x + c, y], [x + e - c, y], [x + e, y + c], [x + e, y + e - c],
            [x + e - c, y + e], [x + c, y + e], [x, y + e - c], [x, y + c]]


def score(first, second, cls="scratch", other=None):
    """The score of one class, with the first person's areas stored as the mask of the photo."""
    regions = [dict(cls=cls, points=points) for points in first]
    mask = lq.region_mask(120, 120, regions, cls).astype(np.uint8)
    encoded = io.BytesIO()
    Image.fromarray(mask).save(encoded, "PNG")
    photo = dict(width=120, height=120, maskClasses=[cls], maskPng=base64.b64encode(encoded.getvalue()).decode())
    rows, _ = lq.compare_mask(photo, [dict(cls=other or cls, points=points) for points in second])
    return next(row for row in rows if row["cls"] == cls)


SAME = {
    "a dot of 4, 1 px off": (rect(40, 40, 4, 4), rect(41, 41, 4, 4), .391),
    "a dot of 4, tight and loose": (rect(40, 40, 4, 4), rect(38, 38, 8, 8), .25),
    "a dot of 5, 2 px off": (rect(40, 40, 5, 5), rect(42, 40, 5, 5), .429),
    "a dot of 6, 2 px off both ways": (octo(40, 40, 6), octo(42, 42, 6), .263),
    "a dot of 6, tight and loose": (octo(40, 40, 6), octo(38, 38, 10), .316),
    "a dot of 8, 2 px off both ways": (octo(40, 40, 8), octo(42, 42, 8), .405),
    "a scratch of 14x2, 1 px off": (rect(40, 40, 14, 2), rect(40, 41, 14, 2), .333),
}
# Each person marked one of two defects that lie beside each other, some of them loosely.
DIFFERENT = {
    "dots of 4, 1 px apart, 1 px loose": (rect(39, 39, 6, 6), rect(44, 39, 6, 6), .091),
    "dots of 4, 1 px apart, 2 px loose": (rect(38, 38, 8, 8), rect(43, 38, 8, 8), .231),
    "dots of 4, 2 px apart, 2 px loose": (rect(38, 38, 8, 8), rect(44, 38, 8, 8), .143),
    "dots of 4, corner to corner, 2 px loose": (rect(38, 38, 8, 8), rect(42, 42, 8, 8), .143),
    "dots of 6, 1 px apart, 2 px loose": (rect(38, 38, 10, 10), rect(45, 38, 10, 10), .176),
    "dots of 9, 1 px apart, dabs of 27 and 28": (rect(30, 30, 28, 28), rect(40, 30, 27, 27), .473),
    "scratches of 14x1, 2 px apart, 1 px loose": (rect(40, 40, 16, 3), rect(40, 42, 16, 3), .2),
    "scratches of 14x1, 2 px apart, 2 px loose": (rect(40, 38, 18, 5), rect(40, 40, 18, 5), .429),
    "scratches of 6x1, 2 px apart, 2 px loose": (rect(40, 38, 10, 5), rect(40, 40, 10, 5), .429),
    "scratches of 20x1, 3 px apart, 2 px loose": (rect(40, 38, 22, 5), rect(40, 41, 22, 5), .25),
    "dots of 12, 2 px apart, dabs of 24": (rect(30, 30, 24, 24), rect(44, 30, 24, 24), .263),
    "a dot of 4 in the dab of another": (rect(40, 40, 4, 4), rect(41, 41, 12, 12), .06),
    # The case that raised the question: the outlines are 10 px apart, as far as two dots of 9 beside each other.
    "a dab of 27 on an outline of 28, 10 px off": (rect(30, 30, 28, 28), rect(40, 39, 27, 27), .292),
}


@pytest.mark.parametrize("name", SAME)
def test_two_outlines_of_one_small_defect_agree(name):
    first, second, overlap = SAME[name]
    for a, b in ((first, second), (second, first)):
        row = score([a], [b])
        assert row["score"] == 1.0
        # The counts say what was painted, not what was forgiven.
        assert row["matched"] / (row["first"] + row["second"] - row["matched"]) == pytest.approx(overlap, abs=.001)


@pytest.mark.parametrize("name", DIFFERENT)
def test_marks_of_two_defects_beside_each_other_stay_below_the_limit(name):
    first, second, overlap = DIFFERENT[name]
    for a, b in ((first, second), (second, first)):
        assert score([a], [b])["score"] == pytest.approx(overlap, abs=.001)


def test_a_mark_that_covers_two_defects_is_not_two_marks():
    left, right, both = rect(40, 40, 4, 4), rect(46, 40, 4, 4), rect(39, 39, 12, 6)
    assert score([left, right], [both])["score"] == pytest.approx(32 / 72)
    assert score([both], [left, right])["score"] == pytest.approx(32 / 72)


def test_large_areas_and_other_kinds_are_compared_as_before():
    first, second = rect(20, 20, 40, 3), rect(20, 21, 40, 3)
    assert score([first], [second])["score"] == pytest.approx(.5)
    dot = rect(40, 40, 4, 4)
    assert score([dot], [dot], other="dent")["score"] == 0
    # A small pair beside a large one is forgiven only its own pixels.
    large, moved = rect(2, 60, 50, 50), rect(12, 60, 50, 50)
    row = score([dot, large], [rect(41, 41, 4, 4), moved])
    assert row["score"] == pytest.approx((2000 + 23) / (3000 + 23))
