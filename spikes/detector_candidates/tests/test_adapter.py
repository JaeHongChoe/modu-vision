"""CPU tests for the replacement-detector adapter. No weights, no network."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from spikes.detector_candidates.augment import copy_paste
from spikes.detector_candidates.catalog import (
    CPU_EXPORT_TARGETS,
    FAMILIES,
    SOURCE_LICENSES,
    commercial_weights,
)
from spikes.detector_candidates.contract import summarise
from spikes.detector_candidates.dataset import load_store, write_coco, write_yolo
from spikes.detector_candidates.options import Options, from_product
from spikes.detector_candidates.tiles import merge_boxes, tiled_infer, training_tiles, windows
from spikes.detector_candidates.train import smoke


def store(tmp_path: Path):
    root = tmp_path / "store"
    for split, count in (("train", 2), ("val", 1)):
        (root / "images" / split).mkdir(parents=True)
        images, annotations = [], []
        for i in range(count):
            name = f"{split}{i}.png"
            Image.new("RGB", (64, 48), (20 * i, 40, 60)).save(root / "images" / split / name)
            images.append({"id": i + 1, "file_name": name, "width": 64, "height": 48, "photoId": f"{split}{i}"})
            annotations.append({
                "id": i + 1, "image_id": i + 1, "category_id": 1,
                "bbox": [8, 6, 12, 10],
            })
        payload = {
            "images": images,
            "annotations": annotations,
            "categories": [{"id": 1, "name": "scratch"}],
        }
        (root / f"annotations_{split}.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def test_store_round_trip(tmp_path):
    classes, rows = load_store(store(tmp_path))
    assert classes == ["scratch"]
    assert len(rows) == 3
    assert rows[0][1] == [[8, 6, 20, 16, 0]]
    coco = write_coco(tmp_path / "coco", classes, rows, link=False)
    payload = json.loads((coco / "train" / "_annotations.coco.json").read_text(encoding="utf-8"))
    assert payload["annotations"][0]["bbox"] == [8, 6, 12, 10]
    assert payload["categories"][0]["id"] == 1
    yolo = write_yolo(tmp_path / "yolo", classes, rows, link=False)
    line = (yolo / "labels" / "train").glob("*.txt")
    text = next(line).read_text(encoding="utf-8")
    assert text.startswith("0 ")


def test_tiles_keep_defect_and_hard_negative():
    image = Image.new("RGB", (128, 96), (10, 10, 10))
    image.paste(Image.new("RGB", (40, 30), (250, 250, 250)), (70, 50))
    boxes = [[4, 4, 20, 18, 0]]
    tiles = training_tiles(image, boxes, tile=64, overlap=16)
    defect = [tile for tile in tiles if tile[1]]
    empty = [tile for tile in tiles if not tile[1]]
    assert defect
    assert empty
    assert len(empty) <= max(1, len(defect))
    assert list(windows((100, 80), 64, 16))


def test_merge_is_class_wise():
    boxes = [
        [0, 0, 10, 10, 0, 0.9],
        [1, 1, 11, 11, 0, 0.4],
        [1, 1, 11, 11, 1, 0.8],
    ]
    kept = merge_boxes(boxes, 0.5)
    assert len(kept) == 2
    assert {box[4] for box in kept} == {0, 1}


def test_tiled_infer_offsets_boxes():
    image = Image.new("RGB", (96, 64), (0, 0, 0))

    def predict(crop):
        return [[0, 0, 4, 4, 0, 0.7]]

    merged = tiled_infer(image, predict, tile=64, overlap=16)
    assert merged
    assert all(box[0] >= 0 and box[1] >= 0 for box in merged)


def test_copy_paste_stays_inside_part():
    good = Image.new("RGB", (64, 64), (30, 30, 30))
    defect = Image.new("RGB", (64, 64), (0, 0, 0))
    defect.paste(Image.new("RGB", (8, 8), (255, 0, 0)), (2, 2))
    mask = Image.new("L", (64, 64), 0)
    mask.paste(Image.new("L", (20, 20), 255), (40, 40))
    canvas, boxes = copy_paste(good, defect, [[2, 2, 10, 10, 0]], mask, seed=1)
    assert boxes
    x1, y1, x2, y2, _ = boxes[0]
    assert x1 >= 40 and y1 >= 40
    assert np.asarray(canvas)[y1:y2, x1:x2].max() > 200


def test_contract_counts_photo_hit_and_false_boxes():
    photos = [
        ([[0, 0, 10, 10, 0, 0.9], [30, 30, 40, 40, 0, 0.2]], [[0, 0, 10, 10, 0]]),
        ([[0, 0, 4, 4, 0, 0.3]], [[40, 40, 50, 50, 0]]),
        ([], []),
    ]
    report = summarise(photos)
    assert report["photo_hits"] == 1
    assert report["object_hits"] == 1
    assert report["objects"] == 2
    assert report["false_boxes"] == 2
    assert report["photo_hit_rate"] == 0.5


def test_options_reject_mosaic_and_unknown_family():
    with pytest.raises(ValueError):
        Options("rf-detr", "nano", 50, 4, None, 384, False, 1024, 256, 1, "last_stage", True, mosaic=True)
    with pytest.raises(ValueError):
        from_product({"mosaic": True}, "nope", "n")
    options = from_product({"epochs": 4, "inputSize": 384, "tileSize": 256, "tileOverlap": 64}, "rf-detr", "nano")
    assert options.tile and options.mosaic is False


def test_smoke_runs_two_iterations(tmp_path):
    options = Options("d-fine", "n", 50, 2, 4, 640, False, 1024, 256, 1, "last_stage", True)
    report = smoke(store(tmp_path), tmp_path / "work", options, iterations=2)
    assert report["iterations"] == 2
    assert report["loss"][1] <= report["loss"][0] + 1e-6
    assert report["mosaic"] is False
    assert (tmp_path / "work" / "yolo" / "images" / "train").exists()


def test_catalogue_keeps_objects365_out_of_the_commercial_set():
    names = {item["name"] for item in commercial_weights("d-fine")}
    assert "dfine_n_coco" in names
    assert "dfine_s_obj2coco" not in names
    assert "rf-detr-base-o365" not in {item["name"] for item in commercial_weights("rf-detr")}
    for family in SOURCE_LICENSES.values():
        assert family["spdx"] == "Apache-2.0"
        assert "Apache License" in family["quoted"]
    for name in CPU_EXPORT_TARGETS:
        assert any(item["name"] == name for family in FAMILIES.values() for item in family["weights"])
