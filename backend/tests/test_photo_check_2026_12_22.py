"""Step 1 of docs/rebuild/photo-hold-design-2026-12-22.md: the pure functions of ``photo_check``, before anything calls
them. ``VALUES`` holds what they gave on 22 December 2026, on two processors: a change of the calculation must be meant,
because the measurements of that document and every stored basis were made with it."""
import dataclasses
import importlib.util
import io
import json
import math
import os
from pathlib import Path
from unittest import mock

import numpy as np
import pytest
from PIL import Image

from backend.api.v2 import photo_check as check, region_geometry
from backend.api.v2.drift import image_stats

ROOT = Path(__file__).resolve().parents[2]
VALUES = dict(
    stats=[85.72314, 46.75452, 1425.2003],
    colour=[0.16235, 0.1796, 0.19617, 0.41555, 0.1962, 0.34138, 0.19557],
    edges=[0.03551, 0.03036, 0.08436, 0.10179, 0.02534, 0.02248], sums=[63.88237, 18.79028],
    changes={"blur-strong": [85.74837, 43.52253, 24.63319, 63.8769, 12.95901],
             "dark-strong": [51.03996, 28.05433, 550.47683, 38.02959, 18.84097],
             "shift-strong": [83.48861, 48.29211, 1625.13502, 62.44038, 17.33886],
             "cover-20%": [69.62956, 44.22023, 990.22475, 51.81405, 17.50818]},
    threshold=3.59524, scale=[0.81665, 0.16727, 0.12406],
    scores=[1.33485, 2.00962, 4.35192, 4.01955, 17.98098])


def scene(seed, size=(150, 200)):
    """The same part picture on every machine: a plate with a hole and a slot, in integer arithmetic."""
    h, w = size
    r = np.random.RandomState(seed)
    y, x = np.mgrid[:h, :w]
    dx, dy, grey = r.randint(-4, 5), r.randint(-4, 5), 160 + r.randint(-10, 11)
    out = np.stack([40 + x * 30 // w, 45 + y * 20 // h, np.full((h, w), 50)], -1)
    plate = (abs(x - w // 2 - dx) < w * 3 // 10) & (abs(y - h // 2 - dy) < h * 3 // 10)
    out[plate] = (grey, grey - 6, grey - 12)
    out[(x - w * 2 // 5 - dx) ** 2 + (y - h // 2 - dy) ** 2 < (h // 10) ** 2] = (45, 45, 48)
    out[(abs(x - w * 3 // 5 - dx) < w // 12) & (abs(y - h // 2 - dy) < h // 30)] = (60, 58, 55)
    return np.clip(out + r.randint(-6, 7, (h, w, 1)), 0, 255).astype(np.uint8)


def png(pixels, **options):
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "PNG", **options)
    return out.getvalue()


def looks(seeds):
    return [check.look(png(scene(seed))) for seed in seeds]


@pytest.fixture(scope="module")
def basis():
    return check.build(looks(range(40)), looks(range(100, 135)), [check.changed(png(scene(s))) for s in range(100, 105)])


def close(found, expected, tolerance=2e-4):
    np.testing.assert_allclose(np.asarray(found, dtype=float), expected, rtol=tolerance, atol=2e-5)


# ---------------------------------------------------------------- fixed inputs, fixed values

def test_a_photo_is_described_by_the_same_values_everywhere():
    one = check.look(png(scene(1)))
    close(one.stats[0], VALUES["stats"])
    close(one.colour[0][[0, 1, 2, 90, 95, 100, 191]], VALUES["colour"])
    close(one.edges[0][[0, 150, 220, 300, 301, 511]], VALUES["edges"])
    close([one.colour.sum(), one.edges.sum()], VALUES["sums"])
    theirs = image_stats(io.BytesIO(png(scene(1))))      # and the three measures are the drift watch's own
    close(one.stats[0], [theirs[key] for key in ("brightness", "contrast", "sharpness")])


def test_the_four_changes_give_the_same_values_everywhere():
    found = check.changed(png(scene(1)))
    assert set(found) == set(check.CHANGES) == set(VALUES["changes"])
    for name, one in found.items():
        close([*one.stats[0], one.colour.sum(), one.edges.sum()], VALUES["changes"][name])


def test_scores_and_threshold_give_the_same_values_everywhere(basis):
    # Pillow 12 and 13 reduce a turned picture slightly differently: .06% of the score of one photo here.
    close(basis.threshold, VALUES["threshold"], 1e-3)
    close([basis.scale[key] for key in ("stats", "colour", "edges")], VALUES["scale"], 1e-3)
    new = [scene(200), scene(201), scene(200)[:, ::-1], np.rot90(scene(200)), check.gain(scene(200), .6)]
    close(check.scores(basis, check.join([check.look(png(p)) for p in new])), VALUES["scores"], 1e-3)
    answers = [check.check(basis, check.look(png(p))) for p in new]                         # one by one as well
    close([answer.score for answer in answers], VALUES["scores"], 1e-3)
    assert [answer.reasons for answer in answers] == [(), (), *[(check.UNFAMILIAR,)] * 3]


@pytest.mark.parametrize("name, cell", [("upright", 0), ("falling", 2), ("level", 4), ("rising", 6)])
def test_the_direction_of_an_edge_does_not_hang_on_the_last_digit(name, cell):
    """Exactly upright, level and diagonal edges lie on the border of two directions: each has one place, on every
    processor and whichever side is the bright one."""
    y, x = np.mgrid[:128, :128] - 64
    ramp = dict(upright=x, falling=x + y, level=y, rising=y - x)[name]
    for sign in (1, -1):
        picture = Image.fromarray(np.repeat((128 + sign * ramp).clip(0, 255).astype(np.uint8)[..., None], 3, 2))
        found = check.layout(picture)[1].reshape(64, 8)[[18, 27, 36, 45]]
        assert np.flatnonzero(found.sum(0)).tolist() == [cell]


def test_every_other_direction_is_the_ordinary_angle():
    pixels = np.random.RandomState(3).randint(0, 256, (128, 128, 3)).astype(np.uint8)
    gray = pixels @ np.array([.299, .587, .114])
    gx, gy = np.zeros_like(gray), np.zeros_like(gray)
    gx[:, 1:-1], gy[1:-1] = gray[:, 2:] - gray[:, :-2], gray[2:] - gray[:-2]
    expected = np.zeros((8, 8, 8))
    for i, j in np.ndindex(126, 126):                # the outermost row has only one of the two differences
        angle = math.degrees(math.atan2(gy[i + 1, j + 1], gx[i + 1, j + 1])) % 180
        expected[(i + 1) // 16, (j + 1) // 16, int(angle // 22.5)] += math.hypot(gx[i + 1, j + 1], gy[i + 1, j + 1])
    found = check.layout(Image.fromarray(pixels))[1].reshape(8, 8, 8)[1:7, 1:7] ** 2
    np.testing.assert_allclose(found / found.sum(), expected[1:7, 1:7] / expected[1:7, 1:7].sum(), atol=1e-7)


def test_the_script_measures_with_the_product_function(basis, monkeypatch):
    import sys

    import cv2
    threads = cv2.getNumThreads()
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("photo_hold_measure", ROOT / "scripts/research/photo_hold/measure.py")
    script = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ):
        spec.loader.exec_module(script)
    cv2.setNumThreads(threads)

    def rows(seeds):
        one = check.join(looks(seeds))
        return dict(stats=one.stats, colour=one.colour, edges=one.edges, resnet=np.zeros((len(one.stats), 2)))
    theirs = script.Check(rows(range(40)), rows(range(100, 135)), .01)
    assert theirs.threshold["layout"] == pytest.approx(basis.threshold, rel=1e-9)
    np.testing.assert_allclose(theirs.scores(rows(range(200, 206)))["layout"],
                               check.scores(basis, check.join(looks(range(200, 206)))), rtol=1e-9)


# ---------------------------------------------------------------- the threshold and what may fix it

PAIRS = [(1., 101.), (100., 1.), (2.5, 2.5), *[(2., 3.)] * 14, *[(3., 2.)] * 14]


def pair(colour, edges):
    """A photo whose colour and edge distances to ``AROUND_ZERO`` are these two, but for a small common shift."""
    return check.Look(np.full((1, 3), 100.), np.eye(1, 192) * colour, np.eye(1, 512) * edges)


AROUND_ZERO = [pair(.01 * i, .01 * i) for i in range(10)]


def test_the_threshold_photos_do_not_set_the_scale():
    """The counterexample of the independent review (docs/rebuild/crosscheck-photo-hold-2026-12-22.md, 4): 31 photos
    in any order, each once the new one. Scaled by the medians of the other 30, two of them are over the threshold and
    1/31 is not the probability. With the scale from the comparison photos exactly one is."""
    everyone, shared = np.array(PAIRS), 0
    for i in range(31):
        rest = np.delete(everyone, i, 0)
        scale = np.median(rest, 0)
        shared += (everyone[i] / scale).max() > check.threshold((rest / scale).max(1))
    assert shared == 2

    over, fixed = 0, set()
    for i in range(31):
        basis = check.build(AROUND_ZERO, [pair(*one) for j, one in enumerate(PAIRS) if j != i], [])
        fixed.add((*basis.scale.values(), *basis.centre, *basis.spread))
        over += check.UNFAMILIAR in check.check(basis, pair(*PAIRS[i])).reasons
    assert len(fixed) == 1 and over == 1


@pytest.mark.parametrize("m", [30, 98, 99, 100, 199, 300])
def test_what_the_rank_promises_and_what_it_does_not(m):
    """Every one of m + 1 different scores once as the new photo: rank of them are over the threshold of the others."""
    values = np.random.RandomState(m).permutation(m + 1).astype(float)
    over = sum(values[i] > check.threshold(np.delete(values, i)) for i in range(m + 1))
    assert over == check.rank(m)
    assert (over / (m + 1) <= .01) == (m >= 99)
    # One installed model is another matter: this threshold set happened to be the 30 lowest of 60 scores.
    assert np.mean(np.arange(60.) > check.threshold(np.arange(30.))) == .5


def test_every_comparison_photo_is_left_out_of_its_own_scale():
    known = check.join(looks(range(12)))
    alone = check.scales(known.stats, known.colour, known.edges)
    for part in ("colour", "edges"):
        rows = getattr(known, part)
        by_hand = [np.sort(np.linalg.norm(np.delete(rows, i, 0) - rows[i], axis=1))[:3].mean() for i in range(12)]
        assert alone[part] == pytest.approx(np.median(by_hand), rel=1e-4)
        assert alone[part] > 1.2 * np.median(check.nearest(rows, rows))      # with itself it would be far smaller


@pytest.mark.parametrize("m, k", [(30, 1), (99, 1), (100, 1), (199, 2), (300, 3)])
def test_the_threshold_is_the_kth_largest_validation_score(m, k):
    values = np.random.RandomState(m).permutation(m) + 1.      # 1 to m
    assert check.rank(m) == k == max(1, math.floor((m + 1) / 100))
    assert check.threshold(values) == m + 1 - k
    assert sum(values > check.threshold(values)) == k - 1       # only the ones before it are over it
    assert k == 1 or k / (m + 1) <= .01


def test_the_rank_is_exact_at_every_hundredth():
    """In floating point .01 times a multiple of 100 can fall just below the whole number."""
    assert all(check.rank(100 * k - 1) == k and check.rank(100 * k - 2) == max(1, k - 1) for k in range(1, 400))


def test_equal_scores_lie_at_the_threshold_and_not_over_it():
    values = [1.] * 290 + [2.] * 10                             # the third largest is one of ten equal ones
    limit = check.threshold(values)
    assert limit == 2. and not any(v > limit for v in values)
    assert check.within(2., limit) and not check.within(np.nextafter(2., 3.), limit)
    assert check.threshold([5.] * 30) == 5.


def test_photos_that_are_all_the_same_leave_no_room():
    """A distance of zero to every stored photo: then only that very picture is familiar, never everything."""
    same = looks([1]) * 30
    basis = check.build(same, same, [check.changed(png(scene(1)))])
    assert math.isfinite(basis.threshold) and basis.reliable
    assert check.check(basis, same[0]).familiar
    assert check.check(basis, check.look(png(scene(2)))).reasons == (check.UNFAMILIAR,)


# ---------------------------------------------------------------- refusals, each with its own name

def test_too_few_photos_are_refused_by_name():
    photos, changes = looks(range(30)), [check.changed(png(scene(1)))]
    assert isinstance(check.build(photos[:3], photos, changes), check.Basis)
    assert check.build(photos[:2], photos, changes) == check.Refusal(check.FEW_REFERENCE)
    assert check.build(photos, photos[:29], changes) == check.Refusal(check.FEW_THRESHOLD)
    assert check.build([], [], []) == check.Refusal(check.FEW_REFERENCE)
    with pytest.raises(ValueError):
        check.threshold([1.] * 29)


def test_a_photo_that_cannot_be_described_is_not_left_out_quietly():
    photos = looks(range(40))
    assert check.build([*photos, None], photos, []) == check.Refusal(check.UNREADABLE)
    assert check.build(photos, [*photos, None], []) == check.Refusal(check.UNREADABLE)


@pytest.mark.parametrize("part", ["stats", "colour", "edges"])
@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_a_value_that_is_no_finite_number_gives_no_basis(part, value):
    photos = looks(range(30))
    broken = dataclasses.replace(photos[0], **{part: np.where(np.arange(getattr(photos[0], part).size) == 1, value,
                                                              getattr(photos[0], part))})
    assert check.build([*photos[1:], broken], photos, []) == check.Refusal(check.NOT_FINITE)
    assert check.build(photos, [*photos[1:], broken], []) == check.Refusal(check.NOT_FINITE)


def test_a_failed_computation_gives_no_basis():
    photos = looks(range(30))
    broken = dataclasses.replace(photos[0], edges=np.zeros((1, 7)))
    assert check.build(photos, [*photos[1:], broken], []) == check.Refusal(check.FAILED)


def test_every_refusal_is_the_answer_for_every_photo():
    names = [check.NO_BASIS, check.FEW_REFERENCE, check.FEW_THRESHOLD, check.OUTDATED, check.DAMAGED,
             check.OTHER_REGION, check.UNREADABLE, check.NOT_FINITE, check.FAILED, check.UNFAMILIAR, check.SELF_TEST]
    assert len(set(names)) == len(names)
    for name in names:
        answer = check.check(check.Refusal(name), looks([1])[0])
        assert answer.reasons == (name,) and answer.score is None and not answer.familiar
    assert check.check(None, looks([1])[0]).reasons == (check.NO_BASIS,)


@pytest.mark.parametrize("data", [b"", b"not a photo", png(scene(1))[:400], png(np.zeros((1, 1, 3), np.uint8)),
                                  png(np.zeros((2, 900, 3), np.uint8)), None],
                         ids=["empty", "no-image", "cut-off", "one-pixel", "a-line", "nothing"])
def test_a_photo_that_cannot_be_read_never_passes(basis, data):
    assert check.look(data) is None and check.changed(data) == {}
    assert check.check(basis, check.look(data)) == check.Answer((check.UNREADABLE,))


@pytest.mark.parametrize("grey", [0, 120, 255])
def test_a_blank_photo_is_unfamiliar(basis, grey):
    answer = check.check(basis, check.look(png(np.full((150, 200, 3), grey, np.uint8))))
    assert answer.reasons == (check.UNFAMILIAR,) and answer.score > basis.threshold


# ---------------------------------------------------------------- one way from the photo to its description

def tagged(pixels, orientation, form="PNG"):
    exif = Image.Exif()
    exif[274] = orientation
    out = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(pixels)).save(out, form, exif=exif, **(dict(quality=95) if form == "JPEG" else {}))
    return out.getvalue()


def test_a_photo_is_described_upright():
    turned = check.look(tagged(np.rot90(scene(1)), 6))       # the camera was turned: show it by 90 degrees
    upright = check.look(png(scene(1)))
    for part in ("stats", "colour", "edges"):
        close(getattr(turned, part), getattr(upright, part))


REGION = dict(include=[], exclude=[dict(kind="rect", handling="mask", points=[[0., 0.], [.2, 1.]])], revision=1)


def test_a_large_turned_photo_with_a_region_goes_the_same_way_in_both_places():
    """Longer than the reduced copy, not square, turned and partly masked: the region is drawn on the upright photo."""
    large = scene(1, (900, 1400))
    straight, turned = (check.look(tagged(p, o, "JPEG"), REGION) for p, o in ((large, 1), (np.rot90(large), 6)))
    np.testing.assert_allclose(turned.colour, straight.colour, atol=.01)
    left = straight.colour.reshape(8, 8, 3)[:, 0]             # the first eighth of the width lies in the masked fifth
    np.testing.assert_allclose(left, 128 / 255, atol=1e-6)
    np.testing.assert_allclose(turned.colour.reshape(8, 8, 3)[:, 0], left, atol=1e-6)


def test_the_check_sees_what_the_model_sees_under_an_inspection_region():
    assert region_geometry.has_mask(REGION)

    def seen(pixels, region=REGION):
        return check.look(png(pixels), region)
    basis = check.build([seen(scene(s)) for s in range(40)], [seen(scene(s)) for s in range(100, 135)],
                        [check.changed(png(scene(s)), REGION) for s in range(100, 105)])
    assert basis.region == region_geometry.digest(REGION) and basis.reliable
    outside, inside = scene(200), scene(200)
    outside[:, :36] = (250, 40, 40)          # behind the mask
    inside[:, 60:140] = (250, 40, 40)
    known, hidden = (check.check(basis, seen(p)) for p in (scene(200), outside))
    assert known.familiar and hidden == known
    assert check.check(basis, seen(inside)).reasons == (check.UNFAMILIAR,)
    moved = dict(REGION, exclude=[dict(kind="rect", handling="mask", points=[[0., 0.], [.3, 1.]])])
    for other in (None, moved):              # a basis made with one region says nothing about another
        assert check.check(basis, seen(scene(200), other)).reasons == (check.OTHER_REGION,)
    mixed = [*looks(range(100, 134)), seen(scene(134))]
    assert check.build(looks(range(40)), mixed, []) == check.Refusal(check.OTHER_REGION)


# ---------------------------------------------------------------- what is stored is what is used

def test_a_basis_reads_back_as_it_was_built(basis):
    again = check.restore(check.dump(basis))
    assert check.dump(again) == check.dump(basis) and len(check.dump(basis)) < 100_000
    assert (again.threshold, again.scale, again.self_test) == (basis.threshold, basis.scale, basis.self_test)
    np.testing.assert_array_equal(again.centre, basis.centre)
    np.testing.assert_array_equal(again.spread, basis.spread)
    # Threshold and scale were computed from the 16-bit values, not from the wider ones that are gone.
    assert basis.colour.dtype == basis.edges.dtype == np.dtype("<f2")
    fresh = check.join(looks(range(100, 135)))
    assert check.threshold(check.scores(again, fresh)) == basis.threshold
    known = check.join(looks(range(40)))
    assert check.scales(known.stats, again.colour, again.edges) == basis.scale


@pytest.mark.parametrize("key, value", [
    ("threshold", None), ("threshold", -1), ("threshold", "3"), ("threshold", True), ("thresholdPhotos", 29),
    ("centre", [1, 2]), ("spread", [0, 1, 1]), ("scale", {}), ("scale", dict(stats=0, colour=1, edges=1)),
    ("colour", ""), ("colour", "AAAA"), ("edges", None), ("region", None),
    ("selfTest", {"blur-strong": dict(caught=6, photos=5)}), ("selfTest", {"blur-strong": {}})])
def test_a_stored_basis_that_was_damaged_is_refused(basis, key, value):
    raw = json.loads(check.dump(basis))
    damaged = check.restore(json.dumps({**raw, key: value}))
    assert damaged == check.Refusal(check.DAMAGED)
    assert check.restore(json.dumps({k: v for k, v in raw.items() if k != key})) == check.Refusal(check.DAMAGED)


def test_a_stored_basis_of_another_version_or_none_is_refused(basis):
    raw = json.loads(check.dump(basis))
    assert check.restore(json.dumps({**raw, "version": 0})) == check.Refusal(check.OUTDATED)
    nan = json.dumps({**raw, "threshold": math.nan})
    assert "NaN" in nan and check.restore(nan) == check.Refusal(check.DAMAGED)
    for nothing in (b"", b"{", b"null", b"[]", None, b"\xff"):
        assert check.restore(nothing) == check.Refusal(check.DAMAGED)


# ---------------------------------------------------------------- the self test

def test_the_self_test_is_kept_with_its_counts(basis):
    assert set(basis.self_test) == set(check.CHANGES)
    assert all(line["photos"] == 5 for line in basis.self_test.values())
    caught = sum(line["caught"] for line in basis.self_test.values())
    assert basis.self_test_share == caught / 20 >= check.SELF_TEST_LIMIT and basis.reliable


def test_a_model_whose_good_photos_all_differ_does_not_pass_its_self_test():
    """Good photos of anything: no picture is unfamiliar to it, and the model must not pass anything by itself."""
    def any_scene(seed):
        r = np.random.RandomState(seed)
        coarse = r.randint(0, 256, (r.randint(2, 9), r.randint(2, 9), 3)).astype(np.uint8)
        picture = Image.fromarray(coarse).resize((200, 150), int(r.choice([0, 2, 3])))
        return png(check.gain(np.asarray(picture), r.uniform(.2, 1.4)))
    basis = check.build([check.look(any_scene(s)) for s in range(60)], [check.look(any_scene(s)) for s in range(100, 140)],
                        [check.changed(any_scene(s)) for s in range(100, 140)])
    assert basis.self_test_share < check.SELF_TEST_LIMIT and not basis.reliable
    answer = check.check(basis, check.look(any_scene(0)))
    assert answer.reasons == (check.SELF_TEST,) and answer.score <= basis.threshold


def test_a_changed_photo_that_could_not_be_made_was_not_recognised():
    basis = check.build(looks(range(40)), looks(range(100, 135)), [check.changed(png(scene(100))), check.changed(b"")])
    assert all(line == dict(caught=line["caught"], photos=2) and line["caught"] <= 1 for line in basis.self_test.values())


@pytest.mark.parametrize("caught, reliable", [(9, False), (10, True)])
def test_the_limit_of_the_self_test_is_one_constant(basis, caught, reliable):
    lines = {name: dict(caught=0, photos=5) for name in check.CHANGES}
    lines["blur-strong"]["caught"], lines["dark-strong"]["caught"] = 5, caught - 5
    changed = dataclasses.replace(basis, self_test=lines)
    assert changed.self_test_share == caught / 20 and changed.reliable is reliable


@pytest.mark.parametrize("lines", [
    {}, {name: dict(caught=0, photos=0) for name in check.CHANGES},
    {name: dict(caught=5, photos=5) for name in list(check.CHANGES)[:3]}], ids=["none", "no-photo", "one-missing"])
def test_a_self_test_that_was_not_made_is_not_passed(basis, lines):
    untested = dataclasses.replace(basis, self_test=lines)
    assert not untested.reliable
    assert check.check(untested, looks([200])[0]).reasons == (check.SELF_TEST,)
    both = check.check(untested, check.look(png(np.zeros((150, 200, 3), np.uint8))))
    assert both.reasons == (check.UNFAMILIAR, check.SELF_TEST)          # neither hides the other


# ---------------------------------------------------------------- nothing missing reads as below the threshold

@pytest.mark.parametrize("missing", [None, math.nan, math.inf, -math.inf, "0.1", True, False])
def test_a_missing_number_is_never_within_the_threshold(missing):
    assert check.within(.1, 1.)
    assert not check.within(missing, 1.) and not check.within(.1, missing)


def test_an_answer_nobody_gave_is_not_a_pass():
    assert not check.Answer().familiar and check.Answer().reasons == (check.NO_BASIS,)


@pytest.mark.parametrize("damage, reason", [
    (dict(threshold=math.nan), check.NOT_FINITE), (dict(threshold=None), check.FAILED),
    (dict(threshold=math.inf), check.NOT_FINITE), (dict(version=0), check.OUTDATED), (dict(scale={}), check.FAILED),
    (dict(scale=dict(stats=math.nan, colour=1., edges=1.)), check.NOT_FINITE),
    (dict(centre=np.full(3, math.nan)), check.NOT_FINITE), (dict(colour=None), check.FAILED),
    (dict(spread=np.zeros(0)), check.FAILED), (dict(region="another"), check.OTHER_REGION)],
    ids=lambda v: str(v)[:30])
def test_a_damaged_basis_passes_nothing(basis, damage, reason):
    photo = looks([200])[0]
    assert check.check(basis, photo).familiar
    assert check.check(dataclasses.replace(basis, **damage), photo).reasons == (reason,)


@pytest.mark.parametrize("damage, reason", [
    (dict(stats=np.full((1, 3), math.nan)), check.NOT_FINITE), (dict(colour=np.full((1, 192), math.nan)), check.NOT_FINITE),
    (dict(edges=np.full((1, 512), math.inf)), check.NOT_FINITE), (dict(colour=np.zeros((1, 0))), check.FAILED),
    (dict(edges=None), check.FAILED)], ids=["no-stats", "no-colour", "endless-edges", "short", "none"])
def test_a_photo_with_a_value_that_is_no_number_is_not_below_the_threshold(basis, damage, reason):
    photo = dataclasses.replace(looks([200])[0], **damage)
    with np.errstate(all="ignore"):
        assert check.check(basis, photo).reasons == (reason,)
