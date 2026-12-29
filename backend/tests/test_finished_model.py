"""A training whose model finds nothing does not end as trained, whichever trainer made it (R100)."""
import json
import threading
from types import SimpleNamespace

import pytest

from backend.api.v2 import training_history
from backend.engine import finished_model
from backend.engine.training_rounds import NO_DEFECT_PLACED, NOTHING_LEARNED, NothingLearned, answered, tells_nothing

FROM_NOTHING, FROM_WEIGHTS, SWITCHED_OFF = 23, 24, 25


def write(root, name, value):
    (root / name).write_text(json.dumps(value), encoding="utf-8")


def patch_rows(root, defects, goods):
    """``defects`` and ``goods`` are the answers to the validation photos of each kind."""
    write(root, "patch-results.json", [
        *(dict(split="val", defective=True, verdict="REVIEW" if a == "OK" else a, verdictAtThreshold=a) for a in defects),
        *(dict(split="val", defective=False, verdict="REVIEW" if a == "OK" else a, verdictAtThreshold=a) for a in goods),
        # A test photo is right, and it is not looked at.
        dict(split="test", defective=True, verdict="NG", verdictAtThreshold="NG")])


def classification_rows(root, defects, goods):
    label = {"OK": "양품", "NG": "불량"}
    write(root, "validation_scores.json", [*(["불량", label[a], .9] for a in defects), *(["양품", label[a], .9] for a in goods)])


def segmentation_rows(root, defects, goods, found=0):
    score = {"OK": 0, "REVIEW": .45, "NG": .9}
    write(root, "segmentation-results.json", [
        *(dict(split="val", defective=True, score=score[a], perClass=dict(pit=dict(found=found))) for a in defects),
        *(dict(split="val", defective=False, score=score[a], perClass=dict(pit=dict(found=0))) for a in goods)])


def anomaly_rows(root, defects, goods):
    write(root, "anomaly-results.json", [
        *(dict(photoId=f"d{n}", split="val", label="defect", score=s) for n, s in enumerate(defects)),
        *(dict(photoId=f"g{n}", split="val", label="good", score=s) for n, s in enumerate(goods))])


@pytest.fixture
def detector(monkeypatch):
    """The detector's own evaluation of its validation photos: (defect, highest confidence, overflow score)."""
    from backend.engine import getitune_detection

    def use(scores, matched=0):
        saved = dict(confidenceThreshold=.5, validationScores=scores, photosWithMatchedDefect=matched)
        monkeypatch.setattr(getitune_detection, "Detector", lambda project, model: SimpleNamespace(
            saved_evaluation=lambda finish: saved))
    return use


LEARNED_NOTHING = dict(
    patch=(lambda root, use: patch_rows(root, ["NG"] * 3, ["NG"] * 2), "segmentation", dict(pretrained=True)),
    classification=(lambda root, use: classification_rows(root, ["OK"] * 3, ["OK"] * 2), "classification",
                    dict(pretrained=True, normal_classes=["양품"])),
    segmentation=(lambda root, use: segmentation_rows(root, ["OK"] * 3, ["OK"] * 2), "segmentation", dict(pretrained=False)),
    # Every good photo looks worse than the defects.
    anomaly=(lambda root, use: anomaly_rows(root, [.2, .21, .22], [.4, .5, .6]), "anomaly",
             dict(pretrained=True, anomalyPolicyVersion=3, targetReviewShare=.1)),
    detection=(lambda root, use: use([[True, None, None], [True, .1, None], [False, None, None]]), "detection",
               dict(pretrained=False)),
    rfdetr=(lambda root, use: use([[True, .8, None], [True, .9, None], [False, .8, None], [False, .7, None]]), "detection",
            dict(pretrained=True, advanced=dict(model="rfdetr_nano_obb"))),
)


@pytest.mark.parametrize("trainer", LEARNED_NOTHING)
def test_a_model_that_tells_nothing_apart_is_not_offered_as_trained(tmp_path, detector, trainer):
    make, task, recipe = LEARNED_NOTHING[trainer]
    make(tmp_path, detector)
    with pytest.raises(NothingLearned) as ended:
        finished_model.require_learned(tmp_path, task, recipe)
    sentences = NO_DEFECT_PLACED if task in ("detection", "segmentation") else NOTHING_LEARNED
    sentence = sentences[FROM_WEIGHTS if recipe["pretrained"] else FROM_NOTHING]
    # The worker stores the text of the exception, and a person reads the product's own sentence with its own code.
    assert training_history.explain(f"NothingLearned: {ended.value}") == {"code": "nothing_learned", "detail": sentence}


LEARNED = dict(
    patch=(lambda root, use: patch_rows(root, ["NG"] * 3, ["NG", "OK"]), "detection", {}),
    classification=(lambda root, use: classification_rows(root, ["OK", "OK", "NG"], ["OK"] * 2), "classification",
                    dict(normal_classes=["양품"])),
    segmentation=(lambda root, use: segmentation_rows(root, ["OK", "REVIEW"], ["OK"] * 2), "segmentation", {}),
    # It rejects both good photos and also marks a defect where it is: the threshold is wrong, not the model.
    segmentation_places=(lambda root, use: segmentation_rows(root, ["NG"] * 3, ["NG"] * 2, found=1), "segmentation", {}),
    anomaly=(lambda root, use: anomaly_rows(root, [.5, .6], [.1, .2, .3]), "anomaly",
             dict(anomalyPolicyVersion=3, targetReviewShare=.1)),
    detection=(lambda root, use: use([[True, .8, None], [True, None, None], [False, None, None]]), "detection", {}),
    detection_places=(lambda root, use: use([[True, .8, None], [False, .8, None], [False, .9, None]], matched=1), "detection", {}),
    # More boxes than the limit is no answer to a photo, but not a missed defect either.
    detection_overflow=(lambda root, use: use([[True, .2, .7], [True, None, None]]), "detection", {}),
)


@pytest.mark.parametrize("trainer", LEARNED)
def test_a_model_that_tells_some_photos_apart_is_kept(tmp_path, detector, trainer):
    make, task, recipe = LEARNED[trainer]
    make(tmp_path, detector)
    finished_model.require_learned(tmp_path, task, dict(recipe, pretrained=False))


def test_photos_that_say_nothing_and_a_check_that_fails_refuse_no_model(tmp_path, detector):
    anomaly_rows(tmp_path, [], [.1, .9])                                      # good photos alone, the usual anomaly start
    finished_model.require_learned(tmp_path, "anomaly", {})
    classification_rows(tmp_path, ["OK"], ["OK"])
    finished_model.require_learned(tmp_path, "classification", dict(normal_classes=[]))  # kinds without a good one
    finished_model.require_learned(tmp_path / "missing", "segmentation", {})
    detector([[True, None, None]])
    stopped = threading.Event()
    stopped.set()
    finished_model.require_learned(tmp_path, "detection", dict(pretrained=False), stopped)  # stopped by a person


def test_a_person_who_switched_the_file_off_reads_that(tmp_path, detector):
    detector([[True, None, None]])
    with pytest.raises(NothingLearned, match="가중치를 켜고"):
        finished_model.require_learned(tmp_path, "detection", dict(pretrained=False, pretrainedSwitchedOff=True))


@pytest.mark.parametrize("defects, goods, nothing", [
    (["NG", "NG"], ["NG", "NG"], True),
    (["OK", "OK"], ["NG", "OK"], True),
    (["REVIEW", "REVIEW"], ["REVIEW", "NG"], True),
    # Good photos are held for a person and defects are rejected without one: that is a difference.
    (["NG", "REVIEW"], ["REVIEW", "REVIEW"], False),
    # One rejected good photo is one mistake.
    (["NG", "NG"], ["NG"], False),
    (["NG", "OK"], [], False),
])
def test_held_photos_count_as_told_apart_from_rejected_ones(defects, goods, nothing):
    assert tells_nothing(answered(defects, goods)) is nothing


def test_failed_learning_check_follows_the_model_but_a_checked_model_has_no_warning(tmp_path):
    import shutil

    recipe = dict(normal_classes=["양품"])
    root = tmp_path / "model"
    root.mkdir()
    finished_model.require_learned(root, "classification", recipe)
    copy = shutil.copytree(root, tmp_path / "copy")
    assert (copy / "learning-check-failed").is_file()
    classification_rows(root, ["NG"], ["OK"])
    finished_model.require_learned(root, "classification", recipe)
    assert not (root / "learning-check-failed").exists()


@pytest.mark.parametrize("validation,test", [(0, 1), (1, 0)])
def test_only_the_validation_locations_decide_whether_to_keep_the_detector(tmp_path, monkeypatch, validation, test):
    from backend.engine import getitune_detection

    saved = dict(split="test", confidenceThreshold=.5, testScores=[[True, .8, None]], photosWithMatchedDefect=test,
                 validationScores=[[True, .8, None], [False, .9, None]],
                 validation=dict(split="val", photosWithMatchedDefect=validation))
    monkeypatch.setattr(getitune_detection, "Detector", lambda project, model: SimpleNamespace(
        saved_evaluation=lambda finish: saved))
    assert finished_model.counts(tmp_path, "detection", {}) == dict(
        defects=1, goods=1, missed=0, rejected=1, placed=bool(validation))


def test_a_candidate_does_not_even_score_the_detector_test_photos(tmp_path, monkeypatch):
    from backend.engine import getitune_detection

    def evaluate(split):
        assert split == "val"
        return dict(confidenceThreshold=.5, validationScores=[[True, .8, None], [False, None, None]],
                    photosWithMatchedDefect=1)

    monkeypatch.setattr(getitune_detection, "Detector", lambda project, model: SimpleNamespace(evaluate_split=evaluate))
    assert finished_model.counts(tmp_path, "detection", dict(validation_only=True)) == dict(
        defects=1, goods=1, missed=0, rejected=0, placed=True)
