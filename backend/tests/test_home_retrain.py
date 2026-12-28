"""The home card's next step agrees with the result screen: a spatial model that the result screen says not
to inspect with leads to retraining, not to starting an inspection."""
import json

import pytest

from backend.api.v2 import store
from backend.api.v2.home_summary import should_retrain


def model(tmp_path, task, **files):
    root = tmp_path / "models" / "m1"
    root.mkdir(parents=True)
    for name, body in files.items():
        (root / name).write_text(json.dumps(body), encoding="utf-8")
    project = dict(task=task, project_dir=str(tmp_path), models_dir=str(tmp_path / "models"))
    store.v2_dir(project).mkdir()  # where the evaluation of an operating model is kept when its folder has none
    return project


def detection(found, missed, located, defective):
    """The counts, and a row for each box that was not found, as the engine writes them together."""
    return {"perClass": {"긁힘": {"found": found, "missed": missed}},
            "mistakes": [dict(photoId=f"p{i}", name=f"p{i}.png", missed=[dict(cls="긁힘")], false=[]) for i in range(missed)],
            "photosWithMatchedDefect": located, "defectivePhotos": defective}


PRETRAINED = {"pretrainedWeights": {"used": True, "reason": None}}


@pytest.mark.parametrize("evaluation, retrain", [
    (detection(29, 1, 29, 30), False),   # 위치를 거의 다 찾았다
    (detection(0, 30, 0, 30), True),     # 하나도 찾지 못했다
    (detection(2, 40, 2, 30), True),     # 서버의 위치 기준(10%) 이하
    (detection(33, 40, 29, 54), True),   # 불량 사진의 54%에서만 위치를 찾았다 (화면 기준 70%)
])
def test_detection_follows_the_result_screen(tmp_path, evaluation, retrain):
    project = model(tmp_path, "detection", **{"model_meta.json": PRETRAINED,
                                              "detection_evaluation.json": evaluation})
    assert should_retrain(project, "m1") is retrain


@pytest.mark.parametrize("reason, retrain", [("file_missing", True), ("server_disabled", True),
                                             ("disabled", False)])
def test_missing_or_server_disabled_pretraining_means_retrain(tmp_path, reason, retrain):
    project = model(tmp_path, "detection", **{
        "model_meta.json": {"pretrainedWeights": {"used": False, "reason": reason}},
        "detection_evaluation.json": detection(29, 1, 29, 30)})
    assert should_retrain(project, "m1") is retrain


def test_previous_weight_use_does_not_clear_missing_approval(tmp_path):
    project = model(tmp_path, "detection", **{"model_meta.json": PRETRAINED,
                                             "detection_evaluation.json": detection(30, 0, 30, 30)})
    assert not should_retrain(project, "m1", approval_missing=False)
    assert should_retrain(project, "m1", approval_missing=True)


def rows(located, defective=10, objects=1):
    """Photo rows in the shape the segmentation engine saves: a plain list, one row per photo."""
    return [dict(split="val", defective=True, photoId=f"p{i}", name=f"p{i}.png", score=.9 if i < located else 0.,
                 perClass={"a": {"found": int(i < located), "missed": objects - int(i < located)}})
            for i in range(defective)] + [dict(split="train", defective=True, photoId="t", score=0., perClass={"a": {"found": 0, "missed": 9}})]


@pytest.mark.parametrize("saved, retrain", [
    (rows(9), False),             # 불량 사진 10장 중 9장에서 위치를 찾았다
    (rows(5), True),              # 절반에서만 찾았다 (화면 기준 70%)
    (rows(0), True),              # 하나도 찾지 못했다
    (rows(8, objects=12), True),  # 사진은 찾았지만 불량 위치는 10% 이하
    ([], False),                  # 평가 행이 없다
    ([{"split": "val"}], False),  # 읽을 수 없는 행은 검사 시작을 막지 않는다
    ({"photos": rows(0)}, False),  # 엔진이 쓰지 않는 모양은 평가로 읽지 않는다
])
def test_segmentation_follows_the_result_screen(tmp_path, saved, retrain):
    project = model(tmp_path, "segmentation", **{"model_meta.json": PRETRAINED,
                                                 "segmentation-results.json": saved})
    assert should_retrain(project, "m1") is retrain


def test_no_saved_evaluation_or_other_tasks_keep_the_inspection_step(tmp_path):
    assert should_retrain(model(tmp_path, "detection"), "m1") is False
    assert should_retrain(dict(task="classification", models_dir=str(tmp_path)), "m1") is False
