"""The model sees less than a pixel only below the boundary at the recorded input size."""
from pathlib import Path

import pytest

from backend.api.v2 import store
from backend.api.v2.model_input_sizes import measured
from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of


@pytest.mark.parametrize("pixels,warning", [(20, 20), (30, None)])
def test_whole_photo_on_result(server, pixels, warning):  # noqa: F811
    app, api = server
    pid = create(api, "입력 크기", "classification")
    project = project_of(app, pid)
    base = f"/api/v2/projects/{pid}/smallest-defect"
    write_model(Path(project["models_dir"]) / "job_scale", input_size=[224, 224])
    with store.transaction(project) as state:
        state["photos"]["photo"] = dict(added_at=1, split="train", width=5000, height=4000, name="wide.png", file="wide.png", label="NG")
        store.add_job(state, "job_scale", "training", last_state="done")
    api.put(base, json={"pixels": pixels}).raise_for_status()
    assert "items" not in api.get(base).raise_for_status().json()
    assert api.get(base + "/model-inputs").raise_for_status().json()["items"]["job_scale"] == dict(
        width=224, height=224, tile=None, combined=False, reduces=True, smallerThanPixel=warning)


@pytest.mark.parametrize("runs,expected", [(1, "fast"), (2, "normal"), (4, "precise")])
def test_strength_of_kept_candidate(runs, expected):
    from backend.api.v2.training_options import recorded_strength
    child = dict(speed="fast")
    search = dict(automatic=True, maxRuns=runs, selectedModelId="kept")
    assert recorded_strength(child, search, "kept") == expected
    assert recorded_strength(child, search, "other") == expected
    assert recorded_strength(child, dict(automatic=True), "other") is None
    assert recorded_strength(child, dict(automatic=False), "other") is None
    assert recorded_strength(dict(child, searchId="missing"), None, "other") is None
    assert recorded_strength(child, None, "direct") == "fast"
    assert recorded_strength({}, None, "unknown") is None


def test_one_pixel_is_not_below_one_and_no_record_implies_no_size():
    assert measured("classification", {}, []) is None
    assert measured("classification", {"input_size": [224, 224]}, [(4480, 4000, 20)]).smallerThanPixel is None


@pytest.mark.parametrize("task,meta", [
    ("detection", dict(input_size=[224, 224], tileSize=800)),
    ("segmentation", dict(input_size=[224, 224], tileSize=800)),
    ("anomaly", dict(tileSize=224, inputMode="combined")),
    ("classification", dict(engine="patch", patchSize=224)),
])
def test_a_part_retains_the_defect(task, meta):
    record = measured(task, meta, [(5000, 4000, 20)])
    assert record.tile and record.smallerThanPixel is None


def test_adaptive_segmentation_uses_the_enlarged_window():
    meta = dict(input_size=[256, 256], tileSize=256, tileOverlap=64, autoTile=True)
    assert measured("segmentation", meta, [(5000, 4000, 2)]).smallerThanPixel == 2
