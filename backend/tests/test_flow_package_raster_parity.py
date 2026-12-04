"""Parity compares decoded probabilities while keeping inspection evidence exact."""
import copy

import numpy as np
import pytest

from backend.engine.flow_package_runtime import compare_flow_results
from backend.engine.segmentation_evidence import encoded_array


def _result(probability):
    classes = [{"class_id": 1, "probability": encoded_array(probability, "float32"),
                "mask": encoded_array(np.ones(probability.shape), "uint8"), "area_px": 4}]
    return {
        "final_verdict": "NG", "roi_count": 1, "defective_roi_count": 1,
        "execution_steps": [{"node_id": "inspect", "status": "completed", "artifacts": classes}],
        "crops": [{"roi_id": "roi", "verdict": "NG", "defect_score": .8,
                   "defect_area_px": 4, "segmentation_classes": classes}],
    }


def test_decoded_probability_parity_accepts_cpu_rounding_in_both_evidence_locations():
    probability = np.array([[.2, .3], [.7, .8]], dtype=np.float32)
    reference = _result(probability)
    # Actual DINOv3 CPU threads=5 vs threads=1 had maximum gap 1.7881393e-7.
    packaged = _result(probability + np.float32(1.8e-7))
    assert reference["crops"][0]["segmentation_classes"][0]["probability"]["data"] != packaged["crops"][0]["segmentation_classes"][0]["probability"]["data"]
    assert compare_flow_results(reference, packaged)["status"] == "passed"


@pytest.mark.parametrize("change", ["probability", "nonfinite", "shape", "mask", "area", "verdict", "branch"])
def test_probability_tolerance_rejects_changed_inspection_evidence(change):
    reference = _result(np.full((2, 2), .8, dtype=np.float32))
    packaged = copy.deepcopy(reference)
    evidence = packaged["crops"][0]["segmentation_classes"][0]
    if change == "probability":
        evidence["probability"] = encoded_array(np.full((2, 2), .800002), "float32")
    elif change == "nonfinite":
        evidence["probability"] = encoded_array(np.full((2, 2), np.nan), "float32")
    elif change == "shape":
        evidence["probability"]["shape"] = [1, 4]
    elif change == "mask":
        evidence["mask"] = encoded_array(np.zeros((2, 2)), "uint8")
    elif change == "area":
        packaged["crops"][0]["defect_area_px"] = 3
    elif change == "verdict":
        packaged["crops"][0]["verdict"] = "OK"
    else:
        packaged["execution_steps"][0]["selected_edge_ids"] = ["other_branch"]
    assert compare_flow_results(reference, packaged)["status"] == "mismatch"


def test_identical_nonfinite_probability_is_not_a_verified_parity_result():
    result = _result(np.full((2, 2), np.nan, dtype=np.float32))
    assert compare_flow_results(result, copy.deepcopy(result))["status"] == "mismatch"


def test_generic_flow_export_retains_explicit_gpu_option(tmp_path, monkeypatch):
    from pathlib import Path
    import json
    from backend.engine.flow_package import build_flow_package
    from backend.engine.flowchart_engine import get_single_detection_flowchart
    checkpoint = tmp_path / "job_detector" / "best_model.pt"
    checkpoint.parent.mkdir()
    checkpoint.write_bytes(b"checksum-only detector fixture")
    package = Path(build_flow_package(
        pipeline=get_single_detection_flowchart(job_id="job_detector"), checkpoints={"job_detector": checkpoint},
        output_base_dir=tmp_path / "exports", package_name="standard_flow",
    )["package_path"])
    assert "deployment" not in json.loads((package / "manifest.json").read_text())
    assert not (package / "edge.py").exists()
