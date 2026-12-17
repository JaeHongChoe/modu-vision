"""The per-photo time of a segmentation model is the photo's time, not the time to open the model (r3-progress).

Inspection runs open the segmenter once per run. The timing measurement and the model comparison opened a new ONNX
Runtime session for every photo, so on the inspection GPU (where opening a CUDA session costs far more than one photo)
the record said the GPU was slower than the CPU and disagreed with the acceleration check, which opens it once.
"""
from __future__ import annotations

from pathlib import Path

from backend.api.v2 import model_timing


def test_timing_opens_the_segmenter_once_for_the_whole_measurement(monkeypatch, tmp_path):
    from backend.api.v2 import segmentation
    from backend.engine import segmentation_runtime

    opened = []

    class Counting:
        def __init__(self, root):
            opened.append(Path(root))

    monkeypatch.setattr(segmentation_runtime, "Segmenter", Counting)
    monkeypatch.setattr(segmentation, "model_root", lambda project, model_id: Path(project["models_dir"]) / model_id)
    (tmp_path / "job_x").mkdir()
    runtime = model_timing._runtime({"task": "segmentation", "models_dir": str(tmp_path)}, "job_x")
    assert isinstance(runtime, Counting) and opened == [tmp_path / "job_x"]


def test_a_given_runtime_is_used_for_every_photo(monkeypatch):
    """segmentation.predict uses the runtime it is handed and opens nothing of its own."""
    import numpy as np
    from backend.api.v2 import segmentation, store
    from backend.engine import segmentation_runtime

    monkeypatch.setattr(segmentation_runtime, "Segmenter",
                        lambda root: (_ for _ in ()).throw(AssertionError("opened a second session")))
    monkeypatch.setattr(segmentation, "model_root", lambda project, model_id: Path("/nonexistent"))
    monkeypatch.setattr(segmentation, "results", lambda *a: {"threshold": .5, "passEvidence": {"allowAutomaticPass": False}})
    monkeypatch.setattr(store, "v2_dir", lambda project: Path("/nonexistent"))
    import backend.api.v2.image_cache as image_cache
    monkeypatch.setattr(image_cache, "save_mask", lambda *a: "0" * 64)

    class Runtime:
        meta = {"classes": ["background", "pit"]}
        runs = 0

        def run(self, image):
            Runtime.runs += 1
            return np.zeros((image.height, image.width), np.uint8), np.zeros((image.height, image.width), np.float32)

    runtime = Runtime()
    for _ in range(3):
        result = segmentation.predict({"id": "p"}, "job_x", np.zeros((8, 8, 3), np.uint8), "a.jpg", runtime=runtime)
    assert Runtime.runs == 3 and result["regions"] == []
