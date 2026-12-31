"""What the comparison of the customer journey requires of the threshold preview after the update (K21, K22 of
docs/rebuild/crosscheck-life-2026-12-30.md): the new fields have the values that the published answers lead to."""
from copy import deepcopy

import pytest

from backend.tests.test_crosscheck_life_2026_12_30 import M, check, preview_pair  # noqa: F401
from scripts.acceptance import customer_api as life

RESULTS = M + "/results"


@pytest.fixture
def pair(monkeypatch):
    """The preview before and after the update. ``test``: the published test, four defects of which two were called good."""
    def made(reason=None, **test):
        path, old, new = preview_pair(monkeypatch, reason)
        policy = life.published(RESULTS)["validationPolicy"]
        results = dict(validationPolicy=policy, **dict(dict(
            split="test", usedForSelection=False, confusion=dict(labels=["OK", "NG"], cells=[[5, 1], [2, 2]]),
            mistakes=[dict(truth="NG", prediction="OK", confidence=.85), dict(truth="NG", prediction="OK", confidence=.7),
                      dict(truth="OK", prediction="NG", confidence=.9)]), **test))
        monkeypatch.setattr(life, "published", {path: old, RESULTS: results}.get)
        new["preview"]["testUnavailable"] = None
        if results["split"] == "test" and None not in [m["confidence"] for m in results["mistakes"]]:
            for point in new["preview"]["sweep"]:
                called = 2 if reason else sum(sure >= point["threshold"] for sure in (.85, .7))
                point.update(test=None, testDefects=4, testPassCandidateDefects=called)
        return path, old, new
    return made


def refused(errors, field):
    return any(field in error for error in errors)


def test_the_right_figures_of_the_test_are_accepted(check, pair):  # noqa: F811
    path, old, new = pair()
    assert [point["testPassCandidateDefects"] for point in new["preview"]["sweep"]] == [1, 1, 0, 0]
    assert not check(path, old, new)


@pytest.mark.parametrize("field, wrong", [("testDefects", 3), ("testDefects", None), ("testPassCandidateDefects", 0),
                                          ("testPassCandidateDefects", 2), ("test", dict(missed=0))])
def test_any_other_figure_of_the_test_is_refused(check, pair, field, wrong):  # noqa: F811
    """Also one that is possible: fewer misses than the published mistakes have."""
    path, old, new = pair()
    new["preview"]["sweep"][0][field] = wrong
    assert refused(check(path, old, new), ".preview.sweep[]." + field)


def test_a_test_that_can_be_counted_is_not_unavailable(check, pair):  # noqa: F811
    path, old, new = pair()
    new["preview"]["testUnavailable"] = dict(reason="manifest_mismatch", rows=10, unmatched=10)
    assert refused(check(path, old, new), ".preview.testUnavailable")
    for point in new["preview"]["sweep"]:
        point.pop("testDefects"), point.pop("testPassCandidateDefects")
    assert refused(check(path, old, new), ".preview.sweep[].testDefects")


def test_a_test_that_cannot_be_counted_says_why_and_gives_no_figure(check, pair):  # noqa: F811
    path, old, new = pair(mistakes=[dict(truth="NG", prediction="OK", confidence=sure) for sure in (.85, None)])
    assert refused(check(path, old, new), ".preview.testUnavailable")   # without its reason
    new["preview"]["testUnavailable"] = dict(reason="missing_confidence", rows=10, unmatched=1)
    assert not check(path, old, new)
    new["preview"]["sweep"][0].update(testDefects=4, testPassCandidateDefects=1)
    assert refused(check(path, old, new), ".preview.sweep[].testDefects")


def test_a_model_without_a_test_has_no_figure_of_one(check, pair):  # noqa: F811
    path, old, new = pair(split="val")
    assert not check(path, old, new)
    new["preview"]["sweep"][0].update(testDefects=0, testPassCandidateDefects=0)
    assert refused(check(path, old, new), ".preview.sweep[].testDefects")


@pytest.mark.parametrize("wrong", [True, None])
def test_a_model_with_a_line_says_that_it_has_one(check, pair, wrong):  # noqa: F811
    path, old, new = pair()
    new["preview"]["noPassLine"] = wrong
    assert refused(check(path, old, new), ".preview.noPassLine")


@pytest.mark.parametrize("reason", ["no_training_pass_cutoff", "normal_label_changed"])
def test_a_line_that_is_not_there_finds_no_defect(check, pair, reason):  # noqa: F811
    """The right answer for both reasons: one miss at every position, no safe threshold, the ordinary decision in use."""
    path, old, new = pair(reason)
    for preview in (old["preview"], new["preview"]):
        preview["sweep"].insert(0, dict(deepcopy(preview["sweep"][0]), threshold=.6))
        preview["fixedReason"] = "training_cutoff"
    for point in new["preview"]["sweep"]:
        point["passCandidateDefects"] = 1
    new["preview"].update(noPassLine=True, currentThreshold=.6, zeroMissThreshold=None,
                          fixedReason="training_cutoff" if reason == "no_training_pass_cutoff" else reason)
    assert not check(path, old, new)
    for change in (dict(noPassLine=False), dict(currentThreshold=1.), dict(zeroMissThreshold=.86), dict(fixedReason=None)):
        spoiled = dict(preview=dict(new["preview"], **change))
        assert refused(check(path, old, spoiled), ".preview." + next(iter(change)))
    new["preview"]["sweep"][-1]["passCandidateDefects"] = 0
    assert refused(check(path, old, new), ".preview.sweep[].passCandidateDefects")


@pytest.mark.parametrize("reason", ["no_training_pass_cutoff", "normal_label_changed"])
def test_the_policy_of_a_model_says_the_same(monkeypatch, reason):
    chart = dict(preview=dict(normalLabels=["OK"], currentDefectThreshold=.6, sweep=[dict(threshold=.6)],
                              photos=[dict(defective=True, predicted="OK", score=.85)]))
    monkeypatch.setattr(life, "published", lambda path: chart)
    evaluation = life.Evaluation("p", "m")
    old = dict(reason=reason, effectiveThreshold=1., counts=evaluation.counts(1., held=True))
    says = life.policy_says(old, evaluation)
    assert says["noPassLine",] is True and says["independentMisses",] is None and says["counts",]["missed"] == 1
    old.update(reason="miss_bound_exceeded")
    assert life.policy_says(old, evaluation)["noPassLine",] == life.ABSENT
