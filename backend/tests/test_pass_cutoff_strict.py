"""The pass line admits no training defect, whatever the number of defects."""
import math

import pytest

from backend.engine.pass_cutoff import training_cutoff

GOOD = [.90 + i / 1000 for i in range(100)]   # .900 to .999


def line(defects, good=GOOD, groups=None, share=.10, target=.05):
    scores = [*good, *defects]
    normal = [True] * len(good) + [False] * len(defects)
    ids = [f"g{i}" for i in range(len(good))] + (groups or [f"d{i}" for i in range(len(defects))])
    return training_cutoff(scores, normal, ids, share, target)


COUNTS = [1, 118, 119, 187, 188, 189, 420]


def former_line(defects, good=GOOD, share=.10, target=.05):
    """The rule in force before 2026-12-22, one photo per part. Kept here to show what it admitted."""
    from scipy.stats import beta
    worst, budget, allowed = sorted(defects, reverse=True), target / 2, 0
    supported = -math.expm1(math.log(.05) / len(worst)) <= budget
    while supported and beta.ppf(.95, allowed + 2, len(worst) - allowed - 1) <= budget:
        allowed += 1
    cutoff = max(.60, sorted(good)[int(len(good) * share)], round(worst[allowed] + .0001, 4))
    return dict(cutoff=cutoff if cutoff <= 1 else None, trainingDefectGroups=len(worst), allowedTrainingMisses=allowed,
                trainingMissBudget=budget, trainingMissTarget=target,
                cutoffMethod="half_target" if supported else "zero_observed")


@pytest.mark.parametrize("count, allowed", [(1, 0), (118, 0), (119, 0), (187, 0), (188, 1), (189, 1), (420, 5)])
def test_the_former_rule_admitted_training_defects_from_188_groups(count, allowed):
    defects = [.98 - i / 1000 for i in range(count)]
    former, now = former_line(defects), line(defects)
    assert former["allowedTrainingMisses"] == allowed
    assert sum(d >= former["cutoff"] for d in defects) == allowed
    assert sum(d >= now["cutoff"] for d in defects) == 0
    if not allowed:
        assert former["cutoff"] == now["cutoff"]      # the 119 groups only changed the name of the method


@pytest.mark.parametrize("count", [188, 420])
def test_the_former_rule_drew_a_line_below_a_defect_at_the_top_score(count):
    defects = [1.] + [.2] * (count - 1)
    assert former_line(defects)["cutoff"] == .91
    assert line(defects)["cutoff"] is None


@pytest.mark.parametrize("count", COUNTS)
def test_the_stored_record_tells_the_rule_and_claims_no_allowance(count):
    from backend.api.v2 import classification_gate
    defects = [.98 - i / 1000 for i in range(count)]
    def stored(gate):
        meta = dict(classes=["bad", "ok"], passGate=dict(gate, normalClass="ok"))
        rows = [("bad", "bad", .9)] * 60
        return classification_gate.policy(rows, {"ok"}, meta, range(60), {"photoLabels": []}, "m")["trainingCutoff"]
    now, former = line(defects), former_line(defects)
    for new, old in ((now, former), (stored(now), stored(former))):
        assert new["cutoffMethod"] == "above_every_training_defect" != old["cutoffMethod"]
        assert new["allowedTrainingMisses"] == 0 and "trainingMissBudget" not in new


@pytest.mark.parametrize("count", COUNTS)
def test_the_line_is_above_every_training_defect_group(count):
    # The top defects are spread out, so a rule that admits any of them would draw a visibly lower line.
    defects = [.98 - i / 1000 for i in range(count)]
    result = line(defects)
    assert result["cutoff"] == .9801 > max(defects)
    assert result == dict(cutoff=.9801, trainingDefectGroups=count, allowedTrainingMisses=0, trainingMissTarget=.05,
                          cutoffMethod="above_every_training_defect")


@pytest.mark.parametrize("count", COUNTS)
def test_one_defect_group_at_the_top_score_leaves_no_line(count):
    result = line([1.] + [.2] * (count - 1))
    assert result["cutoff"] is None
    assert (result["trainingDefectGroups"], result["allowedTrainingMisses"]) == (count, 0)


@pytest.mark.parametrize("top, cutoff", [(1., None), (.9999, 1.)])
def test_one_wrongly_labelled_defect_is_neither_dropped_nor_worked_around(top, cutoff):
    # A good photo labelled as a defect scores at the top. Correcting the label is the only way back to .5001's line.
    others = [.5] * 199
    blocked, corrected = line([top, *others]), line(others, good=[*GOOD, top])
    assert blocked == dict(corrected, cutoff=cutoff, trainingDefectGroups=200)
    assert corrected["cutoff"] == .91


def test_the_highest_score_below_the_top_still_gives_a_line():
    assert line([.9999] * 420)["cutoff"] == 1.
    assert line([.99994] * 420)["cutoff"] == 1.     # scores that were not rounded: still above the defect
    assert line([.99999] * 420)["cutoff"] is None


def test_the_target_does_not_move_the_line():
    defects = [.98 - i / 1000 for i in range(420)]
    results = [line(defects, target=t) for t in (.001, .05, .5, 1.)]
    assert {r["cutoff"] for r in results} == {.9801}
    assert [r["trainingMissTarget"] for r in results] == [.001, .05, .5, 1.]


@pytest.mark.parametrize("share, expected", [(0, .9), (.10, .91), (.99, .999), (1 - 1e-9, .999)])
def test_the_review_share_can_only_raise_the_line(share, expected):
    assert line([.7] * 200, share=share)["cutoff"] == expected
    assert line([.95] * 200, share=share)["cutoff"] == max(expected, .9501)


def test_reviewing_everything_leaves_no_line():
    assert line([.7] * 200, share=1)["cutoff"] is None


def test_ties_are_not_admitted():
    # Every defect ties at one score, and good photos tie with them there.
    assert line([.95] * 200, good=[.95] * 100)["cutoff"] == .9501
    assert line([.95] * 200, good=[.95] * 50 + [.99] * 50, share=.10)["cutoff"] == .9501


def test_a_group_counts_once_and_by_its_highest_photo():
    # 420 photos of three parts; one photo of one part scores high, wherever it stands in the list.
    for position in (0, 211, 419):
        defects = [.3] * 420
        defects[position] = .97
        result = line(defects, groups=[f"part{i % 3}" for i in range(420)])
        assert (result["cutoff"], result["trainingDefectGroups"]) == (.9701, 3)


def test_the_floor_is_sixty_percent():
    low = [.2, .3, .4]
    assert line([.1] * 200, good=low, share=0)["cutoff"] == .60
    assert line([.5998] * 200, good=low)["cutoff"] == .60
    assert line([.60] * 200, good=low)["cutoff"] == .6001


@pytest.mark.parametrize("good, defects", [([], [.2] * 200), (GOOD, []), ([], [])])
def test_no_line_without_both_kinds_of_photo(good, defects):
    assert line(defects, good=good)["cutoff"] is None
