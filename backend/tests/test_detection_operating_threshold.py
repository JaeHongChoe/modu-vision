import json

from PIL import Image

from backend.api.v2 import verdict
from backend.engine.getitune_detection import Detector


def test_default_retains_shared_cutoff_hits_and_respects_explicit_override():
    assert verdict.detection_threshold({"confidence": .9}) == .6
    assert verdict.detection_threshold({"confidence": .25}) == .25
    assert verdict.detection_threshold({"confidence": .25}, .75) == .75


def test_saved_localization_uses_serving_boundary_and_refreshes_override(tmp_path):
    root = tmp_path / "v2"
    root.mkdir()
    photo = root / "example.png"
    Image.new("RGB", (4, 4)).save(photo)
    detector = object.__new__(Detector)
    detector.project = {"project_dir": tmp_path, "models_dir": root.parent, "task": "detection"}
    detector.root = root
    detector.meta = {"classes": ["defect"], "confidence": .25}
    (root / "detector.onnx").write_bytes(b"fixture")
    (root / "model_meta.json").write_text(json.dumps(detector.meta))
    truth = [[0, 0, 3, 3, 0]]
    recipe = {"rows": [[str(photo), truth, "val", "example", "example"]]}
    (root / "getitune-input.json").write_text(json.dumps(recipe), encoding="utf-8")
    boxes = [dict(cls="defect", x=0, y=0, w=3, h=3, confidence=.25)]
    detector.predict = lambda image: boxes
    for override, expected in [(None, 1), (.8, 0), (.2, 1), (.8, 0), (None, 1)]:
        result = detector.saved_evaluation(override)
        threshold = verdict.detection_threshold(detector.meta, override)
        assert result["perClass"]["defect"]["found"] == expected
        assert result["confidenceThreshold"] == threshold
        assert (verdict.detection_verdict(boxes, threshold) == "NG") == bool(expected)
