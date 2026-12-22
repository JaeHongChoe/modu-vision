import json

import pytest

from backend.engine import training_recipes


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_default_pretrained_weight_status(task, tmp_path, monkeypatch):
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path))
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    model = "yolox_tiny" if task == "detection" else "segnext_t"
    filename, digest = training_recipes.DENSE_WEIGHTS[model]
    assert training_recipes.dense_pretrained_status(task) == dict(used=False, reason="file_missing")
    (tmp_path / filename).write_bytes(b"unapproved")
    assert training_recipes.dense_pretrained_status(task) == dict(used=False, reason="hash_mismatch")
    monkeypatch.setattr(training_recipes, "_file_hash", lambda path: digest)
    training_recipes._status_hash.cache_clear()
    try:
        assert training_recipes.dense_pretrained_status(task) == dict(used=False, reason="file_missing")
        (tmp_path / f"{digest}.approval.json").write_text(
            json.dumps({"sha256": digest, "licenceNote": "합성 시험 파일 사용 조건 확인"}), encoding="utf-8"
        )
        used = training_recipes.dense_pretrained_status(task)
        assert used == dict(used=True, reason=None)
        monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
        assert training_recipes.dense_pretrained_status(task) == dict(used=False, reason="server_disabled")
        # The training screen gives the same reason before training.
        assert training_recipes.initialization(task)["initializationReason"] == "server_disabled"
        assert training_recipes.initialization(task, {"pretrained": False})["initializationReason"] == "disabled"
        assert training_recipes.recorded_pretrained_status({"pretrainedWeights": used}) == used
    finally:
        training_recipes._status_hash.cache_clear()


def test_legacy_pretrained_weight_status_does_not_invent_a_reason():
    assert training_recipes.recorded_pretrained_status({"pretrained": False}) == dict(used=False, reason=None)
    assert training_recipes.recorded_pretrained_status({}) is None


def test_validation_recall_keeps_photo_and_object_denominators_separate():
    from backend.api.v2.localization_gate import segmentation_counts, validation_recall

    rows = [
        dict(split="val", defective=True, perClass={"pit": dict(found=1, missed=1, false=0)}),
        dict(split="val", defective=True, perClass={"pit": dict(found=0, missed=1, false=1)}),
        dict(split="val", defective=False, perClass={"pit": dict(found=0, missed=0, false=1)}),
        dict(split="test", defective=True, perClass={"pit": dict(found=10, missed=0, false=0)}),
    ]
    counts = segmentation_counts(rows, "val")
    expected = dict(photo=dict(hit=1, total=2, rate=.5), object=dict(hit=1, total=3, rate=1/3))
    assert validation_recall("segmentation", {"photos": rows}, counts, "val") == expected
    # Test photos are the ones shown whenever a model has some; the two cohorts are never added up.
    held_out = dict(photo=dict(hit=1, total=1, rate=1), object=dict(hit=10, total=10, rate=1))
    assert validation_recall("segmentation", {"photos": rows}, segmentation_counts(rows)) == held_out
    assert validation_recall("segmentation", {"photos": rows[:3]}, segmentation_counts(rows[:3])) == expected
    assert validation_recall("detection", dict(photosWithMatchedDefect=1, defectivePhotos=2), counts) == expected
    assert validation_recall("detection", dict(photosWithMatchedDefect=0, defectivePhotos=0), {}) == {
        "photo": dict(hit=0, total=0, rate=None), "object": dict(hit=0, total=0, rate=None),
    }
    assert validation_recall("detection", {}, counts)["photo"] is None
