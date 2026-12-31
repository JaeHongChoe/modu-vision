"""A training whose model finds nothing does not end as trained, whichever trainer made it (R100)."""
import errno
import hashlib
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
    (tmp_path / "missing").mkdir()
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


def test_a_warning_that_cannot_be_saved_ends_the_training(tmp_path, monkeypatch):
    """Without the mark the model would pass photos by itself as if it had been checked (AJ1)."""
    from pathlib import Path

    def full(self, *args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Path, "touch", full)
    with pytest.raises(OSError, match="No space left"):
        finished_model.require_learned(tmp_path, "classification", dict(normal_classes=["양품"]))


def test_an_anomaly_score_that_is_missing_is_a_check_that_was_not_made(tmp_path):
    """AJ3. Good photos alone leave nothing to compare, also where one of them has no score."""
    mark = tmp_path / finished_model.CHECK_FAILED
    anomaly_rows(tmp_path, [.9, None], [.1, .2])
    finished_model.require_learned(tmp_path, "anomaly", {})
    assert mark.is_file()
    anomaly_rows(tmp_path, [], [.1, None])
    finished_model.require_learned(tmp_path, "anomaly", {})
    assert not mark.exists()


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


def finished_detector(tmp_path, scale):
    """A model folder as a training leaves it, before the catalogue names it. Its network marks the middle of a photo with
    the brightness times ``scale``. The defects are bright and the good photos are dark."""
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    from PIL import Image

    root = tmp_path / "models" / "job_plain"
    photos = tmp_path / "v2" / "family-inputs" / "detection-plain" / "images" / "val"
    root.mkdir(parents=True)
    photos.mkdir(parents=True)
    rows, digests = [], {}
    for number in range(6):
        defect, path = number < 3, photos / f"p{number}.png"
        Image.new("RGB", (32, 32), (250 - number,) * 3 if defect else (number,) * 3).save(path)
        rows.append([str(path), [[8, 8, 24, 24, 0]] if defect else [], "val", f"p{number}", path.name])
        digests[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    write(root, "getitune-input.json", dict(task="detection", classes=["긁힘"], rows=rows, snapshotDigests=digests))
    write(root, "model_meta.json", dict(engine="getitune", task="detection", recipe="yolox_tiny", classes=["긁힘"], input_size=[32, 32],
                                        pad=114, mean=[0] * 3, std=[1] * 3, score_floor=.01, nms_iou=.65, confidence=.5))
    constant = lambda name, value: numpy_helper.from_array(np.asarray(value), name)
    graph = helper.make_graph([
        helper.make_node("ReduceMean", ["x"], ["mean"], keepdims=0),
        helper.make_node("Mul", ["mean", "scale"], ["score"]),
        helper.make_node("Reshape", ["score", "shape"], ["scores"]),
        helper.make_node("Concat", ["place", "scores"], ["boxes"], axis=2),
        helper.make_node("Identity", ["label"], ["labels"]),
    ], "middle", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, 32, 32])],
        [helper.make_tensor_value_info("boxes", TensorProto.FLOAT, [1, 1, 5]), helper.make_tensor_value_info("labels", TensorProto.INT64, [1, 1])],
        [constant("scale", np.float32(scale)), constant("shape", np.array([1, 1, 1], np.int64)),
         constant("place", np.array([[[8, 8, 24, 24]]], np.float32)), constant("label", np.zeros((1, 1), np.int64))])
    onnx.save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)], ir_version=8), root / "detector.onnx")
    return root


@pytest.mark.parametrize("only_validation", [False, True])
def test_the_real_detector_is_asked_whether_it_learned(tmp_path, only_validation):
    """The other cases put a stand-in in the place of ``Detector``, and none saw that the real one could not be asked: every
    detector ended as trained, also one that finds nothing."""
    recipe = dict(pretrained=False, **(dict(validation_only=True) if only_validation else {}))
    learned = finished_detector(tmp_path / "learned", 1)
    finished_model.require_learned(learned, "detection", recipe)
    assert not (learned / finished_model.CHECK_FAILED).exists()
    empty = finished_detector(tmp_path / "empty", 0)
    with pytest.raises(NothingLearned) as told:
        finished_model.require_learned(empty, "detection", recipe)
    assert str(told.value) == NO_DEFECT_PLACED[FROM_NOTHING]
    assert not (empty / finished_model.CHECK_FAILED).exists()
