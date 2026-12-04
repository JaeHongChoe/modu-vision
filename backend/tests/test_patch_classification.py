import io
import os
import zipfile

import numpy as np
from PIL import Image
import pytest

from backend.engine.patch_inspection import candidates, inspect, label_tile
from backend.tests.test_api_v2 import create, imported, wait, folder_drop
from backend.tests.test_getitune_journey import live_daemon


def test_margin_and_union():
    mask = np.zeros((20, 30), bool)
    mask[2:6, 8:12] = True
    region = [("line", (8, 2, 12, 6), mask[2:6, 8:12], 16)]
    assert label_tile((0, 0, 9, 10), region) == ([], True)
    assert label_tile((0, 0, 10, 10), region) == (["line"], True)
    assert label_tile((15, 0, 10, 10), region) == ([], False)
    joined = candidates(
        [[0, 0, 10, 10, 0.8], [6, 0, 10, 10, 0.9], [12, 0, 10, 10, 0.1]], 0.5
    )
    assert len(joined[0].pop("geometryScoreHash")) == 64
    assert joined == [dict(x=0, y=0, width=16, height=10, area=160, peakScore=0.9)]


def test_edges_and_failed_tiles(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("RGB", (17, 3)).save(path)
    meta = dict(patchSize=8, stride=5, threshold=0.5)
    result = inspect(path, meta, lambda x: np.zeros(len(x)))
    assert [r[:4] for r in result["scoreMap"]] == [
        [0, 0, 8, 3],
        [5, 0, 8, 3],
        [9, 0, 8, 3],
    ]
    assert result["verdict"] == "REVIEW"
    assert (
        inspect(path, meta, lambda x: np.array([np.nan]))["reason"]
        == "processing_failed"
    )


@pytest.mark.skipif(
    not os.getenv("MODU_ANOMALY_WEIGHTS"), reason="approved weights required"
)
def test_patch_journey(tmp_path):
    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        imported(api, pid, per_label=10)
        api.patch(base, json=dict(normalLabel="OK")).raise_for_status()
        options = dict(
            model="patch_resnet18",
            patchSize=128,
            stride=64,
            epochs=1,
            splitRatios=[0.6, 0.2, 0.2],
        )
        job = api.post(base + "/training", json=dict(advanced=options))
        assert job.status_code == 202, job.text
        done = wait(api, pid, job.json()["id"], timeout=240)
        assert done["state"] == "done", done
        model = base + "/models/" + done["modelId"]
        result = api.get(model + "/results").json()
        assert all("candidates" in row and api.get(row["heatmapUrl"]).status_code == 200 for row in result["photos"])
        assert result["suspendOK"] and result["split"] == "test"
        photo = folder_drop(per_label=2)[0][0][1]
        pred = api.post(model + "/predict", files={"file": photo}).json()
        assert pred["scoreMap"] and pred["verdict"] in ("NG", "REVIEW")
        package = zipfile.ZipFile(io.BytesIO(api.get(model + "/package").content))
        assert {"model.onnx", "patch_inspection.py", "predict.py"} <= set(
            package.namelist()
        )


def test_split_groups_before_tiling():
    from backend.api.v2.training_options import apply_split

    photos = {
        str(i): dict(label="NG" if i < 5 else "OK", sha256=str(i)) for i in range(20)
    }
    photos["0"]["groupKey"] = photos["1"]["groupKey"] = "same-part"
    photos["2"]["sha256"] = photos["1"]["sha256"]
    state = dict(photos=photos, jobs={})
    splits = apply_split(dict(task="classification"), state, [0.6, 0.2, 0.2], 42)
    assert splits["0"] == splits["1"] == splits["2"]
    assert set(splits.values()) == {"train", "val", "test"}


@pytest.mark.parametrize("task", ["detection", "segmentation"])
@pytest.mark.skipif(
    not os.getenv("MODU_ANOMALY_WEIGHTS"), reason="approved weights required"
)
def test_region_journey(tmp_path, task):
    import json
    from backend.tests.test_api_v2_segmentation import sample

    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api, task=task)
        base = f"/api/v2/projects/{pid}"
        files = []
        for i in range(20):
            photo, annotation = sample(i)
            # Include reviewed background as well as labeled foreground.
            if i % 2:
                content = json.loads(annotation[1][1])
                content["shapes"] = []
                annotation = (
                    "files",
                    (annotation[1][0], json.dumps(content), "application/json"),
                )
            files.extend((photo, annotation))
        job = api.post(base + "/imports", files=files).json()
        assert wait(api, pid, job["id"])["state"] == "done"
        result = api.post(
            base + "/training",
            json=dict(
                advanced=dict(
                    model="patch_resnet18",
                    epochs=1,
                    patchSize=128,
                    stride=64,
                    unfreezeBlocks=1,
                )
            ),
        )
        assert result.status_code == 202, result.text
        job = wait(api, pid, result.json()["id"])
        assert job["state"] == "done", job
        model = base + "/models/" + job["modelId"]
        assert api.get(model + "/results").json()["photos"]
        pred = api.post(model + "/predict", files={"file": sample(1)[0][1]}).json()
        assert (
            pred["scoreMap"]
            and ("regions" if task == "segmentation" else "boxes") in pred
        )
        archive = api.get(model + "/package")
        assert archive.status_code == 200
        with zipfile.ZipFile(io.BytesIO(archive.content)) as packaged:
            assert json.loads(packaged.read("metadata.json"))["fineTuneSteps"] > 0


@pytest.mark.skipif(
    not os.getenv("MODU_ANOMALY_WEIGHTS"), reason="approved weights required"
)
def test_search_and_inspection(tmp_path):
    import json
    import subprocess
    import sys
    import time

    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        imported(api, pid, per_label=16)
        options = [
            dict(model="patch_resnet18", patchSize=128, stride=s, epochs=1)
            for s in (64, 128)
        ]
        job = api.post(
            base + "/training/search", json=dict(maxRuns=2, candidates=options)
        )
        assert job.status_code == 202, job.text
        done = wait(api, pid, job.json()["id"], timeout=360)
        assert done["state"] == "done", done
        assert api.get(base).json()["latestModelId"] == done["selectedModelId"]
        models = [c["modelId"] for c in done["models"]]
        compared = api.post(base + "/models/compare", json=dict(models=models)).json()
        assert compared["split"] == "test" and len(compared["models"]) == 2
        model = base + "/models/" + done["selectedModelId"]
        photo = folder_drop(per_label=2)[0][0][1]
        assert api.get(model + "/results").json()["split"] == "test"
        expected = api.post(model + "/predict", files={"file": photo}).json()
        job = api.post(
            model + "/inspections/upload",
            files=[("files", photo), ("files", ("bad.png", b"x"))],
        )
        assert job.status_code == 202, job.text
        run = base + "/inspections/" + job.json()["id"]
        for _ in range(120):
            if api.get(run).json()["state"] == "completed":
                break
            time.sleep(0.2)
        rows = api.get(run + "/photos").json()["items"]
        assert (
            "scoreMap" not in rows[0] and rows[0]["candidates"] == expected["candidates"]
            and rows[1]["verdict"] == "REVIEW"
        )
        assert api.get(run + "/photos/1/image?overlay=true").status_code == 200
        path = tmp_path / "package"
        with zipfile.ZipFile(
            io.BytesIO(api.get(model + "/package").content)
        ) as archive:
            archive.extractall(path)
        (path / "image.png").write_bytes(photo[1])
        out = subprocess.check_output(
            [sys.executable, "predict.py", "image.png"], cwd=path
        )
        assert json.loads(out) == {
            k: v for k, v in expected.items() if k not in ("modelId", "name", "processingMs", "heatmapUrl")
        }


def test_dense_cell_stitching_and_invalid_outputs(tmp_path):
    from backend.engine.dense_patch import scan, components

    meta = dict(patchSize=32, stride=16, cellSize=16)
    rgb = np.zeros((33, 43, 3), np.uint8)
    result, tiles, score = scan(rgb, meta, lambda x: np.full((len(x), 1, 2, 2), 0.75))
    assert result.shape == (3, 3) and score == 0.75 and len(tiles) == 4
    hits, _ = components(result, 0.75, 16, 43, 33)
    assert hits[0]["area"] == 43 * 33
    path = tmp_path / "small.png"
    Image.fromarray(rgb).save(path)
    assert (
        inspect(
            path,
            {**meta, "threshold": 0.5},
            lambda x: np.full((len(x), 1, 2, 2), np.nan),
        )["verdict"]
        == "REVIEW"
    )


def test_region_coverage_and_candidate_footprint():
    from scripts.rebuild.measure_dense_patch import localization

    grid = np.zeros((10, 10))
    grid[:4, :4] = 1
    grid[8, 8] = 1
    # A single tiny region is inside a much larger displayed candidate.
    report = localization(
        [(grid, (100, 100), [("line", np.array([5, 6]), np.array([5, 5]))])], 0.5, 10
    )
    assert report["hits"] == {"line": 1} and report["falsePerPhoto"] == 1
    assert report["iouHits"] == 0 and report["medianArea"] == pytest.approx(0.085)
    compact = localization(
        [(grid, (100, 100), [("line", np.array([5, 6]), np.array([5, 5]))])],
        0.5, 10, max_box_share=0.01,
    )
    assert not compact["hits"] and compact["falsePerPhoto"] == 2

@pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON"), reason="isolated engine required")
def test_cell_supervision_preserves_small_defects_and_ignores_grazing_labels():
    import subprocess
    from pathlib import Path

    subprocess.run(
        [
            os.environ["MODU_ANOMALY_PYTHON"],
            "-c",
            """
import numpy as np
from dense_patch_fit import cell_targets
mask = np.zeros((32, 32), dtype=np.uint8)
mask[:2, :2] = 3
mask[0, 17] = 3
mask[17, 0] = 255
assert cell_targets([mask], 2).tolist() == [1, -1, -1, 0]
""",
        ],
        cwd=Path(__file__).resolve().parents[1] / "engine",
        check=True,
    )


def test_half_region_coverage_without_centroid_and_multiple_truths():
    from scripts.rebuild.measure_dense_patch import localization

    grid = np.zeros((1, 10))
    grid[0, 0] = 1
    # Three of five defect pixels fall in [0, 10), while their centroid is beyond it.
    regions = [
        ("scratch", np.zeros(5, int), np.array([1, 2, 3, 91, 92])),
        ("spot", np.zeros(1, int), np.array([4])),
        ("miss", np.zeros(4, int), np.array([3, 80, 81, 82])),
    ]
    report = localization([(grid, (10, 100), regions)], 0.5, 10)
    assert report["hits"] == {"scratch": 1, "spot": 1}
    assert report["falsePerPhoto"] == 0 and report["candidates"] == 1


def test_latest_excludes_search_children_even_before_selection():
    from backend.api.v2.routes import _latest_model
    candidate = dict(kind="training", last_state="done", created_at=2)
    search = dict(kind="search", candidates=[dict(jobId="child")])
    state = dict(jobs=dict(child=candidate, search=search))
    assert _latest_model(state) is None
    state["jobs"]["direct"] = dict(candidate, created_at=1)
    assert _latest_model(state) == "direct"
    search["selectedModelId"] = "child"
    assert _latest_model(state) == "child"


def test_restore_candidates_requires_manifest_original_bytes_and_score(tmp_path, monkeypatch):
    import hashlib
    from backend.api.v2 import patch_family
    project = dict(project_dir=str(tmp_path), task="detection")
    root = tmp_path / "model"
    root.mkdir()
    (root / "patch.onnx").touch()
    source = tmp_path / "v2/photos/a.png"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"original")
    photo = dict(file=source.name, sha256=hashlib.sha256(b"original").hexdigest())
    row = dict(photoId="one", score=.7, verdict="NG")
    candidate = dict(x=1, y=1, width=2, height=2, peakScore=.7, area=4)
    class Model:
        def predict(self, stream):
            assert stream.read() == b"original"
            return dict(score=.7, verdict="NG", candidates=[candidate])
    monkeypatch.setattr(patch_family.patch_runtime, "load", lambda root: Model())
    from backend.api.v2 import model_manifests
    state = {"photos": {"one": photo}, "jobs": {}}
    assert not patch_family.restore_candidates(project, root, state, {}, [dict(row)])
    digest = model_manifests.freeze(project, state, {})
    params = (project, root, state, {"manifestDigest": digest})
    source.write_bytes(b"changed live photo")
    assert not patch_family.restore_candidates(*params, [dict(row, score=.8)])
    assert patch_family.restore_candidates(*params, [row]) and row["candidates"] == [candidate]
    model_manifests.object_path(project, photo["sha256"]).write_bytes(b"corrupt frozen object")
    assert not patch_family.restore_candidates(*params, [dict(photoId="one", score=.7, verdict="NG")])
