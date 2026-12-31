"""Before the first training a person sees how many defects the test part will hold, and which share would hold enough."""
import pytest

from backend.api.v2 import designation, splits, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_split_record_2026_12_22 import TASKS, project_state, split

# How many defects a test needs before a pass by the model alone opens: this release asks nobody for them.
pytestmark = pytest.mark.usefixtures("opened_release")


def outlook(task, good, bad, **state):
    made = project_state(task, good, bad, **state)
    if task == "classification":
        made.update(normal_label="good", explicit_roles=True)
    return made, splits.held_out_outlook(task, made)


@pytest.mark.parametrize("task", TASKS)
def test_the_present_numbers_are_those_the_split_then_gives(task):
    state, seen = outlook(task, 200, 100)
    used = split(task, state)
    bad = [f"p{i:03}" for i in range(200, 300)]
    sides = [used[pid] for pid in bad]
    assert (seen.now.trainDefects, seen.now.validationDefects, seen.now.testDefects) == tuple(
        sides.count(side) for side in splits.SPLITS)
    assert seen.now.trainPhotos == list(used.values()).count("train")
    assert seen.defects == 100 and seen.minimum == 30 and seen.changeable
    if task == "anomaly":  # half of the defects are test photos without any choice
        assert seen.now.testDefects == 50 and seen.enough is None
    else:
        assert seen.now.testDefects == 15 and seen.now.ratios == [.7, .15, .15]


@pytest.mark.parametrize("task", TASKS)
def test_the_share_named_is_the_smallest_whole_percent_that_a_training_would_accept(task):
    from backend.api.v2 import training_options

    good, bad = (100, 45) if task == "anomaly" else (200, 100)
    state, seen = outlook(task, good, bad)
    assert seen.now.testDefects < 30 <= seen.enough.testDefects and sum(seen.enough.ratios) == pytest.approx(1)

    def defects(ratios):
        used = training_options.apply_split(dict(task=task), dict(state, photos={k: dict(v) for k, v in state["photos"].items()}),
                                            ratios, splits.SEED)
        sides = [used[f"p{i:03}"] for i in range(good, good + bad)]
        return {side: sides.count(side) for side in splits.SPLITS}

    chosen = defects(seen.enough.ratios)
    assert chosen == dict(train=seen.enough.trainDefects, val=seen.enough.validationDefects, test=seen.enough.testDefects)
    train, val, test = seen.enough.ratios
    assert defects([train + .01, val, test - .01])["test"] < 30
    if task == "anomaly":
        assert seen.enough.trainPhotos < seen.now.trainPhotos and chosen["train"] == 0
    else:
        assert seen.enough.trainDefects < seen.now.trainDefects


@pytest.mark.parametrize("task", TASKS)
def test_no_share_is_named_when_none_reaches_the_minimum(task):
    for bad in (0, 12, 31):
        _, seen = outlook(task, 100, bad)
        assert seen.enough is None and seen.defects == bad and seen.now.testDefects < 30


@pytest.mark.parametrize("task", TASKS)
def test_no_share_is_named_that_tests_on_more_than_it_trains_on(task):
    few, last = (33, 45) if task == "anomaly" else (40, 80)
    _, seen = outlook(task, 200, few)  # a larger test share would reach the minimum and leave little to train on
    assert seen.now.testDefects < 30 and seen.enough is None and seen.need > few
    _, seen = outlook(task, 200, last)
    train, _, test = seen.enough.ratios
    assert train >= test and seen.enough.testDefects >= 30


@pytest.mark.parametrize("task", TASKS)
def test_the_total_needed_at_the_present_shares_gives_the_minimum(task):
    _, seen = outlook(task, 100, 20)
    assert seen.need == (60 if task == "anomaly" else 200)
    assert outlook(task, 100, seen.need)[1].now.testDefects >= 30 > outlook(task, 100, seen.need - 10)[1].now.testDefects
    assert outlook(task, 3, 2)[1].need == seen.need  # too few photos for a test part yet
    _, typed = outlook(task, 100, 20, customSplit=dict(ratios=[.6, .2, .2], seed=7))
    assert typed.need == (60 if task == "anomaly" else 150)
    # Shares stored without a test part end at 30 photos; below that they stay.
    _, ended = outlook(task, 100, 20, customSplit=dict(ratios=[.75, .25, 0.], seed=7))
    assert ended == seen
    _, small = outlook(task, 10, 10, customSplit=dict(ratios=[.75, .25, 0.], seed=7))
    assert small.need is None and small.now.testDefects == 0 and small.now.ratios == [.75, .25, 0.]


def test_a_total_already_passed_is_never_named_while_the_test_part_is_short():
    short = 0
    for parts in (3, 7, 11, 15, 30):  # whole parts stay together, so the test part can miss its share
        state = project_state("detection", 100, 210)
        for i in range(100, 310):
            state["photos"][f"p{i:03}"]["groupKey"] = f"part{i % parts}"
        seen = splits.held_out_outlook("detection", state)
        if seen.now.testDefects < 30:
            short += 1
            assert seen.need is None or seen.need > 210
    assert short


def test_the_projects_own_minimum_and_chosen_shares_count():
    _, raised = outlook("detection", 200, 220, autoPassMinimumDefects=60)
    assert raised.minimum == 60 and raised.now.testDefects == 33 and raised.enough.testDefects >= 60
    _, chosen = outlook("detection", 200, 100, customSplit=dict(ratios=[.5, .2, .3], seed=7))
    assert chosen.now.ratios == [.5, .2, .3] and chosen.now.testDefects == 30 and chosen.enough is None


def test_after_the_first_training_the_shares_are_fixed():
    _, seen = outlook("detection", 200, 100, jobs=dict(j=dict(kind="training", inputReference="r")))
    assert seen.changeable is False and seen.enough is None and seen.need is None and seen.now.testDefects == 15
    # The number the coming training would have, in the sentences the pass condition shows.
    assert seen.notice == designation.test_defects_missing(15, 30) and "15장이며 최소 30장" in seen.notice
    _, filled = outlook("detection", 200, 210, jobs=dict(j=dict(kind="training", inputReference="r")))
    assert filled.now.testDefects >= 30 and filled.notice is None
    _, restored = outlook("detection", 200, 100, jobs=dict(j=dict(kind="training", enhancementFit=True, inputReference="r")))
    assert restored.changeable is True


def test_nothing_is_claimed_when_the_good_class_is_unknown_or_the_task_has_no_defects():
    state = project_state("classification", 30, 30)
    state["explicit_roles"] = True
    assert splits.held_out_outlook("classification", state) is None
    assert splits.held_out_outlook("text_reading", state) is None


def test_both_checks_before_the_start_carry_the_numbers(server):  # noqa: F811
    from backend.api.routes_project import _load_project_unfenced
    from backend.tests.test_api_v2 import create

    app, api = server
    pid = create(api, "시험 불량 수", "detection")
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    seeded = project_state("detection", 40, 100)
    with store.transaction(project) as state:
        state["labels"] = ["pit"]
        state["photos"].update({pid_: dict(p, width=64, height=64) for pid_, p in seeded["photos"].items()})
    shown = api.get(f"/api/v2/projects/{pid}/training/estimate")
    assert shown.status_code == 200, shown.text
    first = shown.json()["heldOutOutlook"]
    assert first["now"]["testDefects"] == 15 and first["enough"]["testDefects"] >= 30 and first["need"] == 200 and first["changeable"]
    typed = api.post(f"/api/v2/projects/{pid}/training/preflight", json=dict(
        speed="fast", advanced=dict(model="yolox_tiny", splitRatios=[.4, .2, .4])))
    if typed.status_code == 200:  # without the engine installed the preflight itself refuses
        assert typed.json()["heldOutOutlook"]["now"]["testDefects"] == 40
    assert "customSplit" not in store.read_state(project)
    none = api.post(f"/api/v2/projects/{pid}/training/preflight", json=dict(
        speed="fast", advanced=dict(model="yolox_tiny", splitRatios=[.75, .25, 0])))
    assert none.status_code == 422 and "시험 사진이 필요합니다" in none.json()["message"], none.text
