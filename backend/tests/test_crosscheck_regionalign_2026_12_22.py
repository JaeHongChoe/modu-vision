"""First cross-check of the covered-area feature, rewritten for the rule that replaced the position check.

Owner decision of 2026-12-22, after two rounds of these probes: "A project that has a hidden area (가리고 검사하지 않음)
gives no automatic pass, on any route: folder, live, single photo, line and its resend, carried answers, copies,
exports. A would-be pass is a re-check with one fixed reason." The anchor on the part and its measurement left the
product, so a probe that expected a pass through a found anchor now expects the re-check, and the probes of the
measurement itself (reference file, matching, tolerance, picture size) are gone with it. The original probes are in
the history of this file up to bc5400b1c."""
import json
import shutil
from functools import partial

import cv2
import numpy as np
import pytest

from backend.api.v2 import acceleration, inspection_region as region, routes, training_options
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_region_hidden import (COVER, HIDDEN, KEEP, MODEL, activate, camera_root, encoded, evaluation,  # noqa: F401
                                              inspect, line, operating, part, unreadable)  # noqa: F401

MASK = dict(COVER, points=[[.51, .37], [.64, .63]])
MOVED = part(shift=(.1, 0))


def fixture_photo(dx=0, flaw=False, seed=11, scene="plain"):
    """A part moves independently of a fixed textured support. Its flaw moves from x=112 to x=144."""
    rng = np.random.default_rng(seed)
    noise = rng.integers(10, 245, size=(48, 64), dtype=np.uint8)
    frame = cv2.resize(noise, (256, 192), interpolation=cv2.INTER_CUBIC)
    if scene == "pair":
        cv2.rectangle(frame, (80, 10), (144, 54), 185, -1)
    if scene == "shadow":
        cv2.rectangle(frame, (90 + dx, 82), (154 + dx, 126), 55, -1)
    cv2.rectangle(frame, (80 + dx, 74), (144 + dx, 118), 185, -1)
    if scene == "repeat":
        for x in range(88, 145, 16):
            for y in range(80, 119, 16):
                cv2.circle(frame, (x + dx, y), 4, 45, -1)
    if scene == "occluded":
        frame[70:125, 95:111] = 55
    if flaw:
        cv2.circle(frame, (112 + dx, 96), 5, 0, -1)
    return frame


def answer(rule, **result):
    return region.finish(dict(dict(verdict="OK"), **result), rule)


RULE = dict(region.empty(1), exclude=[COVER])


@pytest.fixture
def line_opened(request, source):
    """The line answers only in a release that offers it; the other sources run on the values this release ships with."""
    if source == "line":
        request.getfixturevalue("opened_release")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("scene", ["plain", "pair", "shadow", "occluded", "repeat"])
def test_defect_hidden_under_mask_never_passes_on_line(operating, tmp_path, monkeypatch, scene):
    def shot(dx=0, flaw=False):
        return fixture_photo(dx, flaw, scene=scene)

    project = operating[3]
    rule = dict(region.empty(1), exclude=[MASK])
    activate(project, exclude=[MASK])
    # The scene itself: the flaw is fully hidden once the part has moved, and only then.
    moved = encoded(shot(32, True))
    assert region.geometry.masked_bytes(moved, rule) == region.geometry.masked_bytes(encoded(shot(32)), rule)
    assert region.geometry.masked_bytes(encoded(shot(flaw=True)), rule) != region.geometry.masked_bytes(
        encoded(shot()), rule)
    for name, data in (("home.png", encoded(shot())), ("piece.png", moved)):
        assert inspect(operating, "line", name, data, tmp_path, monkeypatch) == ("재검", HIDDEN)


@pytest.mark.usefixtures("line_opened")
@pytest.mark.parametrize("source", ["line", "upload", "folder", "watch", "single"])
def test_enable_before_publication(operating, source, camera_root, monkeypatch):
    project = operating[3]
    activate(project, exclude=[KEEP])
    predict = routes._predict

    def switch(*args, **kwargs):
        result = predict(*args, **kwargs)
        activate(project, 2)
        return result

    monkeypatch.setattr(routes, "_predict", switch)
    assert inspect(operating, source, "shift.png", MOVED, camera_root, monkeypatch) == ("재검", HIDDEN)


def test_metadata_read_failure(operating, monkeypatch):
    project = operating[3]
    activate(project)
    unreadable(monkeypatch)
    result = routes._predict(None, project, MODEL, part(), "piece.png")
    assert (result["verdict"], result["reason"]) == ("REVIEW", region.UNREADABLE_REASON)


DEEP = encoded(fixture_photo().astype(np.uint16) * 257)


def test_16_bit_input_is_refused_on_the_single_photo_check(operating):
    """Rule of the product: no silent depth reduction. The answer is a refusal, never a verdict."""
    _, api, pid, project = operating
    activate(project)
    res = api.post(f"/api/v2/projects/{pid}/models/{MODEL}/predict", files={"file": ("deep.png", DEEP)})
    assert res.status_code == 422 and res.json()["code"] == "unsupported_depth" and "verdict" not in res.json()


@pytest.mark.usefixtures("line_opened")
@pytest.mark.parametrize("source", ["line", "upload", "folder", "watch"])
def test_16_bit_input_is_recorded_as_a_recheck(operating, source, camera_root, monkeypatch):
    activate(operating[3])
    shutil.rmtree(camera_root / "input", ignore_errors=True)
    if source == "line":   # a request with neither a key nor a part number is refused and leaves no record
        monkeypatch.setattr("backend.tests.test_region_hidden.line", partial(line, key="deep"))
    assert inspect(operating, source, "deep.png", DEEP, camera_root, monkeypatch) == ("재검", "unsupported_depth")


def test_outside_rejection_reason():
    for rule in (RULE, dict(region.empty(1), exclude=[KEEP])):
        found = answer(rule, verdict="NG", boxes=[dict(x=125, y=60, w=6, h=6, confidence=.95)],
                       threshold=.5, width=160, height=128)
        assert (found["verdict"], found["reason"]) == ("REVIEW", region.geometry.OUTSIDE_REASON)
        beside = answer(rule, verdict="NG", boxes=[dict(x=60, y=60, w=6, h=6, confidence=.95)],
                        threshold=.5, width=160, height=128)
        assert beside["verdict"] == "NG"  # beside the hidden area: an ordinary reject


def test_acceleration_warning_survives_the_hold():
    a = dict(verdict="REVIEW", prediction="good", confidence=.99, heldModelGood=True)
    b = dict(a, verdict="OK", heldModelGood=False)
    spec = dict(mode="inspection")
    assert "lenient" in acceleration.compare(a, b, ("good",), spec)[0]
    assert "lenient" in acceleration.compare(answer(RULE, **a), answer(RULE, **b), ("good",), spec)[0]


@pytest.mark.usefixtures("opened_release")   # while every pass is held, a region adds no re-check to see
def test_comparison_counts_every_pass_as_a_recheck_and_keeps_the_miss(evaluation):
    project, _ = evaluation
    before = training_options.compare(None, project, [MODEL])["models"][0]
    activate(project)
    score = training_options.compare(None, project, [MODEL])["models"][0]
    assert (before["review"], before["missed"]) == (0, 1)
    assert (score["review"], score["missed"]) == (1, 1)


def test_field_candidate_disagreement():
    from backend.api.v2 import field_learning

    def disagreements(photo):
        event = dict(decision="NG", reviewer="reviewer", **field_learning._origin({}, photo))
        counts = field_learning._counts()
        field_learning._add(counts, event, True)
        return counts["byAgreement"]["disagree"]

    before = dict(verdict="REVIEW", prediction="good", confidence=.99, heldModelGood=True)
    after = answer(RULE, **before)
    assert training_options.model_verdict(after) == "OK"
    assert disagreements(before) == disagreements(after) == 1


def test_mixed_evaluation(evaluation, monkeypatch):
    project, state = evaluation
    activate(project)
    state["photos"]["q"] = dict(state["photos"]["p"])
    predict = routes._predict

    def switch(*args, **kwargs):
        result = predict(*args, **kwargs)
        activate(project, 2, exclude=[KEEP])
        return result

    monkeypatch.setattr(routes, "_predict", switch)
    # Two identical photos of one comparison are scored under one region, also when it changes in between.
    assert training_options.compare(None, project, [MODEL])["models"][0]["review"] == 2


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly"])
def test_unambiguous_reject_and_hold(task):
    details = {
        "classification": dict(prediction="bad", confidence=.98),
        "detection": dict(boxes=[dict(x=5, y=4, w=5, h=5, confidence=.98)]),
        "segmentation": dict(regions=[dict(x=5, y=4, w=5, h=5, confidence=.98)]),
        "anomaly": dict(score=.98, passThreshold=.3, failThreshold=.7),
    }[task]
    result = answer(RULE, verdict="NG", reason="reject", width=160, height=128, threshold=.5, **details)
    assert (result["verdict"], result["reason"]) == ("NG", "reject")
    held = answer(RULE, verdict="REVIEW", heldModelGood=True, verdictAtThreshold="OK")
    assert (held["verdict"], held["reason"]) == ("REVIEW", HIDDEN)
    assert training_options.model_verdict(held) == "OK"
