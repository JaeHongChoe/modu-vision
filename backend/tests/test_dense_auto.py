"""The measured one-button detection setting (backend/engine/dense_auto.py)."""
import json

import pytest

from backend.engine import dense_auto


def annotations(width, height, boxes, photos=40):
    images = [dict(id=i, width=width, height=height) for i in range(photos)]
    anns = [dict(image_id=i % photos, bbox=[10, 10, w, h]) for i, (w, h) in enumerate(boxes)]
    return dict(images=images, annotations=anns)


def test_patches_with_large_defects_keep_the_whole_photo_at_416():
    # PCB-IND-like: 300x300 patches, defects about 30 pixels.
    plan = dense_auto.detection_geometry(annotations(300, 300, [(30, 28)] * 80), "cuda:0")
    assert (plan["inputSize"], plan["tileSize"], plan["reason"]) == (416, None, "whole_photo")
    assert plan["defectShortEdgeP10AtInput"] >= dense_auto.MIN_DEFECT_PIXELS


def test_small_defects_on_large_photos_use_640_then_tiles():
    # 1400 px photos with 18 px defects: 18/1400*640 = 8.2 px at 640, enough for a whole photo.
    plan = dense_auto.detection_geometry(annotations(1400, 1050, [(18, 20)] * 50), "cuda:0")
    assert (plan["inputSize"], plan["tileSize"], plan["reason"]) == (640, None, "small_defects_larger_input")
    # 6 px defects: whole photo loses them, 640 px native tiles keep six pixels, the 1024 tile would not.
    plan = dense_auto.detection_geometry(annotations(1400, 1050, [(6, 9)] * 50), "cuda:0")
    assert (plan["inputSize"], plan["tileSize"], plan["tileOverlap"]) == (640, 640, 160)
    assert plan["reason"] == "small_defects_tiles"
    # 14 px defects: the 1024 tile keeps 14*640/1024 = 8.75 px and needs fewer tiles than 640.
    plan = dense_auto.detection_geometry(annotations(2400, 2000, [(14, 30)] * 50), "cuda:0")
    assert (plan["tileSize"], plan["tileOverlap"]) == (1024, 256)


def test_cpu_never_tiles_and_stays_at_416():
    plan = dense_auto.detection_geometry(annotations(1400, 1050, [(6, 9)] * 50), "cpu")
    assert (plan["inputSize"], plan["tileSize"], plan["reason"]) == (416, None, "cpu_whole_photo")


def test_tiles_respect_the_64_window_limit():
    # 6000 px photos: 640 tiles would need more than 64 windows, the planner picks a larger tile.
    plan = dense_auto.detection_geometry(annotations(6000, 4000, [(5, 5)] * 50, photos=5), "cuda:0")
    assert plan["tileSize"] in (768, 1024)
    assert dense_auto.tile_count(6000, 4000, plan["tileSize"], plan["tileOverlap"]) <= dense_auto.MAX_TILES


def test_no_boxes_falls_back_to_the_recipe_default():
    plan = dense_auto.detection_geometry(dict(images=[dict(id=0, width=50, height=50)], annotations=[]), "cuda:0")
    assert (plan["inputSize"], plan["reason"]) == (416, "no_boxes")


@pytest.mark.parametrize("photos,device,epochs", [(38, "cuda:0", 150), (180, "cuda:0", 67), (375, "cuda:0", 32),
                                                  (2000, "cuda:0", 30), (56, "cpu", 18), (1000, "cpu", 10)])
def test_training_length_is_a_step_budget(photos, device, epochs):
    length = dense_auto.training_length(photos, device)
    assert length["epochs"] == epochs
    assert length["patience"] == (dense_auto.GPU_PATIENCE if device != "cpu" else None)


def test_cpu_length_matches_the_previous_cpu_default():
    # The CPU journey tests must not slow down: CPU keeps 250 steps and the 10..50 epoch range.
    from backend.api.v2.training_options import dense_epochs
    for photos in (8, 12, 56, 300, 1000):
        assert dense_auto.training_length(photos, "cpu")["epochs"] == dense_epochs(photos, "cpu")
        assert dense_auto.time_budget(photos, "cpu") == max(900, 10 * photos)


def test_larger_model_only_when_approved_and_fitting():
    approved = {"yolox_s": "verified"}.get
    assert dense_auto.detection_model("cuda:0", lambda m: True, lambda m: approved(m) or "missing") == (
        "yolox_s", "approved_larger_model")
    assert dense_auto.detection_model("cuda:0", lambda m: False, lambda m: approved(m) or "missing") == (
        "yolox_tiny", "larger_model_memory")
    assert dense_auto.detection_model("cuda:0", lambda m: True, lambda m: "missing")[0] == "yolox_tiny"
    assert dense_auto.detection_model("cpu", lambda m: True, lambda m: "verified") == ("yolox_tiny", "cpu")


def test_plan_falls_back_to_416_without_memory_for_640():
    train = annotations(1400, 1050, [(18, 20)] * 50)
    plan = dense_auto.detection_plan(train, "cuda:0", lambda model, size: size <= 416, lambda m: "missing")
    assert (plan["inputSize"], plan["reason"], plan["model"]) == (416, "gpu_memory_limit", "yolox_tiny")
    assert plan["inputSizePolicy"]["inputSize"] == 416
    json.dumps(plan)


def test_plan_records_the_choice():
    train = annotations(300, 300, [(30, 28)] * 80, photos=180)
    plan = dense_auto.detection_plan(train, "cuda:0", lambda model, size: True, lambda m: "missing")
    assert plan["model"] == "yolox_tiny" and plan["modelReason"] == "larger_model_not_approved"
    assert plan["epochs"] == 67 and plan["patience"] == dense_auto.GPU_PATIENCE
    assert plan["trainingBudgetSeconds"] >= 900
    assert plan["trainPhotos"] == 180


def test_adapter_carries_tiles_and_model_into_the_recipe():
    from backend.engine.getitune_adapter import apply_automatic_setting
    recipe = dict(rows=[["a.png", [], "train"], ["b.png", [], "val"]], snapshotDigests={})
    plan = dict(model="yolox_s", tileSize=640, tileOverlap=160, patience=15, trainingBudgetSeconds=1200)
    apply_automatic_setting(recipe, plan)
    assert recipe["tileSize"] == 640 and recipe["tileOverlap"] == 160 and recipe["autoTile"]
    assert recipe["model"] == "yolox_s" and recipe["pinWeights"] and recipe["patience"] == 15
    assert recipe["trainingBudgetSeconds"] == 1200 and recipe["automaticSetting"] is plan


def test_segmentation_uses_the_publisher_rate_only_with_pretrained_weights():
    import importlib.util
    from pathlib import Path
    # getitune_fit imports the engine at module level; read the one helper without importing torch.
    source = (Path(__file__).resolve().parents[1] / "engine" / "getitune_fit.py").read_text(encoding="utf-8")
    start = source.index("SEGMENTATION_PRETRAINED_LR = ")
    end = source.index("def fit(path, work):")
    namespace = {}
    exec(source[start:end], namespace)
    assert namespace["segmentation_learning_rate"](dict(pretrained=True)) == 0.00006
    assert namespace["segmentation_learning_rate"](dict(pretrained=False)) == 0.001
    assert importlib.util.find_spec("backend.engine.dense_auto")


def test_a_small_tail_of_tiny_boxes_still_raises_the_input():
    # 96 boxes at 40 px and 4 at 16 px on 2048 px photos: the tenth percentile is fine at 416,
    # but 4% of the boxes fall under four input pixels there, so the GPU plan takes 640.
    train = dict(images=[dict(id=1, width=2048, height=1535)],
                 annotations=[dict(image_id=1, bbox=[0, 0, 80, 16])] * 4 + [dict(image_id=1, bbox=[0, 0, 80, 40])] * 96)
    assert dense_auto.detection_geometry(train, "cuda:0")["inputSize"] == 640
    train["annotations"] = train["annotations"][1:]
    assert dense_auto.detection_geometry(train, "cuda:0")["inputSize"] == 416


@pytest.mark.parametrize("photos,device,seconds", [(50, "cuda:0", 1800), (500, "cuda:0", 4000), (50, "cpu", 900), (500, "cpu", 5000)])
def test_segmentation_budget_gives_gpu_runs_room_and_keeps_cpu(photos, device, seconds):
    assert dense_auto.segmentation_budget(photos, device) == seconds


@pytest.mark.parametrize("model,size,measured_gib", [("yolox_tiny", 416, .72), ("yolox_tiny", 640, 1.70),
                                                     ("yolox_s", 416, 1.03), ("yolox_s", 640, 2.66)])
def test_memory_estimate_covers_the_measured_peaks_with_a_context_allowance(model, size, measured_gib):
    estimate = dense_auto.training_memory_bytes(model, 4, size) / 1024**3
    assert measured_gib + .4 < estimate < 2 * measured_gib + 1
