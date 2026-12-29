import io
import os
import zipfile

import numpy as np
from PIL import Image
import pytest

from backend.engine.patch_inspection import candidates, inspect, label_tile
from backend.tests.evaluation_record import named_by_the_engine
from backend.tests.learnable_photos import learnable_drop
from backend.tests.test_api_v2 import save_good_label, create, imported, wait, folder_drop
from backend.tests.test_getitune_journey import live_daemon


def test_saved_candidate_never_attaches_to_an_ambiguous_or_relabelled_file(monkeypatch):
    from backend.api.v2 import patch_family

    photos = {
        "one": dict(file="x.png", label="a/b", width=300, height=200),
        "two": dict(file="x.png", label="a", width=200, height=500),
    }
    monkeypatch.setattr(patch_family.model_manifests, "read", lambda *_: {"state": {"photos": photos}})
    rows = [dict(truth="a/b", name="x.png"), dict(truth="a/b", name="x.png", photoId="two")]
    saved = dict(photos=rows)
    result = patch_family.evaluation_photos({"task": "classification"}, "digest", saved)["photos"]
    assert result[0] == dict(rows[0], photoId="one", width=300, height=200)
    assert result[1]["photoId"] is None
    assert "photoId" not in rows[0] and rows[1]["photoId"] == "two"
    photos["copy"] = photos["one"]
    assert patch_family.evaluation_photos({"task": "classification"}, "digest", saved)["photos"][0]["photoId"] is None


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
        save_good_label(api, base, "OK").raise_for_status()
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
        named_by_the_engine(tmp_path, done["modelId"], result)
        assert all("candidates" in row and api.get(row["heatmapUrl"]).status_code == 200 for row in result["photos"])
        assert result["suspendOK"] and result["split"] == "test"
        assert result["photos"] and all(
            r["photoId"] and (r["width"], r["height"]) == (64, 64) for r in result["photos"]
        )
        assert api.get(model + "/results").json()["photos"] == result["photos"]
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
                # Remove the pit from the photo as well as from the annotation.
                background = io.BytesIO()
                Image.new("RGB", (96, 96), (20 + i, 25, 25)).save(background, "PNG")
                photo = ("files", (photo[1][0], background.getvalue(), "image/png"))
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
                    epochs=8,
                    seed=2,  # Reproduces identical answers with mislabeled backgrounds in a single epoch.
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
        saved = api.get(model + "/results").json()
        assert saved["photos"]
        for row in saved["photos"]:
            assert (row["width"], row["height"]) == (96, 96)
            path = model + "/evidence/photos/" + row["photoId"]
            original = Image.open(io.BytesIO(api.get(path + "/original").content))
            assert original.size == (96, 96)
            assert original.getpixel((0, 0)) == (20 + int(row["name"].split(".")[0]), 25, 25)
            assert api.get(row["heatmapUrl"]).status_code == 200
        listed = next(row for row in api.get(base + "/models").json()["items"] if row["id"] == job["modelId"])
        for record in (listed, saved):
            assert record["pretrainedWeights"]["used"] is True
            assert record["pretrainedRequired"] is True
        assert api.get(model + "/designation-preview").json()["pretrainedRequired"] is True
        blocked = api.put(model + "/active", json={"reason": "실험 비교"})
        assert blocked.status_code == 409 and blocked.json()["code"] == "pretrained_required"
        assert not api.get(base + "/designations").json()["items"]
        home = next(r for r in api.get("/api/v2/home").json()["items"] if r["projectId"] == pid)
        assert home["nextAction"] == "retrain_model"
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
        # Both candidates must have a visible class difference to learn.
        files, data = learnable_drop(per_label=16)
        response = api.post(base + "/imports", files=files, data=data)
        assert response.status_code == 202, response.text
        upload = response.json()
        assert upload["kind"] == "import" and upload["projectId"] == pid
        assert wait(api, pid, upload["id"])["state"] == "done"
        options = [
            dict(model="patch_resnet18", patchSize=128, stride=s, epochs=8)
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
            k: v for k, v in expected.items() if k not in ("modelId", "name", "processingMs", "heatmapUrl", "heldModelGood")
        } | {"trial": True, "trialNotice": "비운영 검사 · 현장 판정 아님"}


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


@pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON"), reason="isolated engine required")
def test_patch_synthesis_uses_eligible_training_tile_after_empty_draw(tmp_path):
    import subprocess
    from pathlib import Path

    subprocess.run(
        [
            os.environ["MODU_ANOMALY_PYTHON"],
            "-c",
            """
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import torch
import synthetic_defects
from dense_patch_fit import prepare

root = Path(sys.argv[1])
good, held = (root / name for name in ("train.png", "validation.png"))
for path, level in [(good, 32), (held, 224)]:
    Image.new("RGB", (32, 32), (level,) * 3).save(path)


class Encoder:
    grid, dim = 2, 1

    def __call__(self, images):
        return torch.ones((len(images), self.dim, self.grid, self.grid))


policy = dict(mode="syntheticOnly", size=[8, 8], syntheticPerGood=0.000001,
              roiFraction=[0.5, 0, 1, 1])
recipe = dict(task="classification", normal_classes=["good"],
              advanced=dict(patchSize=32, stride=16, synthesis=policy),
              rows=[(held, "good", "val"), (held, "good", "test"), (good, "good", "train")])
model = SimpleNamespace(encoder=Encoder())
attempts = []


def generate(image, options, rng, donors, roi):
    assert image.max() < 60 and roi == (16, 0, 32, 32)
    attempts.append(1)
    mask = np.zeros((32, 32), np.uint8)
    mask[4:12, 18:26] = 1
    changed = image.copy()
    changed[mask == 1] = 160
    return changed, mask, False


def run():
    return prepare(recipe, model, "cpu", np.random.default_rng(42), root)


def must_fail():
    try:
        run()
    except ValueError as error:
        assert "생성된 결함이 없습니다" in str(error)
    else:
        raise AssertionError("No eligible synthetic defect")


synthetic_defects.training_sample = generate
pools, _, counts = run()
assert counts["goodPhotos"] == counts["syntheticDefects"] == len(attempts) == 1
assert len(pools["train"]["pos"]) == 1
assert len(pools["val"]["pos"]) == 0 and len(pools["val"]["neg"]) == 4

# A zero-area crop or an empty training partition must never borrow from validation.
policy["roiFraction"] = [0, 0, 0.01, 1]
must_fail()
policy["roiFraction"] = [0.5, 0, 1, 1]
row = recipe["rows"].pop()
must_fail()
recipe["rows"].append(row)
assert len(attempts) == 1

# A real attempt that failed is distinct from not drawing any tile.
policy["syntheticPerGood"] = 1
synthetic_defects.training_sample = lambda *args: attempts.append(1)
must_fail()
assert len(attempts) == 2

# A one-pixel change can be visible without creating a learnable cell.
def grazing(*args):
    image, mask, pasted = generate(*args)
    mask.fill(0)
    mask[4, 18] = 1
    return image, mask, pasted


synthetic_defects.training_sample = grazing
must_fail()
assert len(attempts) == 3
""",
            str(tmp_path),
        ],
        cwd=Path(__file__).resolve().parents[1] / "engine",
        check=True,
    )
