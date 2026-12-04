import base64
from contextlib import ExitStack
import io
from threading import Event

import numpy as np
from PIL import Image
import pytest

from backend.api.v2.enhancement_audit import compare, recommend
from backend.api.v2.enhancement_options import EnhancementRecipe
from backend.engine.enhancement_portable import tiled
from backend.engine.enhancement_runtime import Processor
from backend.engine.enhancement_training_input import materialize
from backend.tests.test_api_v2 import create, imported, photos, server


def test_preview_keeps_original_and_derived_import_is_denied(server):
    _, api = server
    project = create(api)
    imported(api, project)
    original = photos(api, project)
    photo = original["items"][0]
    base = f"/api/v2/projects/{project}"
    recipe = dict(name="밝기", method="illumination", gamma=.5)
    response = api.post(base + "/enhancement/preview", json=dict(photoId=photo["id"], recipe=recipe))
    response.raise_for_status()
    result = response.json()
    assert result["derived"] and result["sourcePhotoId"] == photo["id"]
    assert api.get(result["originalUrl"]).is_success
    png = base64.b64decode(result["enhancedUrl"].split(",", 1)[1])
    with Image.open(io.BytesIO(png)) as enhanced:
        assert enhanced.info["modu.enhanced"] == "1"
    rejected = api.post(base + "/imports", files=[("files", ("derived.png", png, "image/png"))])
    assert rejected.status_code == 422 and rejected.json()["code"] == "derived_image"
    assert photos(api, project) == original
    saved = api.put(base + "/enhancement/recipe", json={"recipe": recipe})
    assert saved.json()["recipe"] == result["recipe"]
    assert api.put(base + "/enhancement/recipe", json={"recipe": None}).json() == {"recipe": None}


def test_catalogue_and_uninstalled_learned_fails_closed(server, monkeypatch):
    monkeypatch.delenv("MODU_REALESRNET_ONNX", raising=False)
    _, api = server
    project = create(api, "복원", "image_enhancement")
    base = f"/api/v2/projects/{project}"
    catalogue = api.get(base + "/training/catalogue").json()
    assert catalogue["task"] == "image_enhancement"
    assert len(catalogue["models"]) == 10
    assert not next(row for row in catalogue["models"] if row["model"] == "realesrnet")["engineAvailable"]
    assert api.post(base + "/training", json={}).status_code == 422
    spec = EnhancementRecipe(name="x4", method="realesrnet").resolved()
    with pytest.raises(ValueError, match="모델 파일"):
        Processor(spec)(Image.new("RGB", (8, 8)))


def test_derived_training_input_preserves_source_and_cleans_temporary_copy(tmp_path):
    path = tmp_path / "native.png"
    Image.new("RGB", (20, 20), "#123456").save(path)
    original = path.read_bytes()
    recipe = dict(rows=[[str(path), "OK", "train"]])
    settings = dict(enhancement=EnhancementRecipe(name="light", method="illumination").resolved())
    with ExitStack() as stack:
        manifest = materialize(stack, tmp_path, recipe, settings, Event())
        assert manifest.exists()
        assert path.read_bytes() == original
        assert recipe["rows"][0][0] == str(path)
    assert list(tmp_path.iterdir()) == [path]


def test_tiled_result_keeps_odd_dimensions_and_rejects_invalid_output():
    class Repeat:
        def run(self, _, features):
            return [features["image"].repeat(2, axis=2).repeat(2, axis=3)]

    data = np.random.default_rng(13).integers(0, 256, (13, 19, 3), dtype=np.uint8)
    assert np.array_equal(tiled(data, Repeat(), 2, tile=5, halo=2), data.repeat(2, 0).repeat(2, 1))
    with pytest.raises(ValueError, match="출력"):
        tiled(data, Repeat(), 1, tile=5, halo=2)


def test_one_extra_missed_defect_blocks_recipe_recommendation():
    rows = [("p1", "defect", True), ("p2", "good", False)]
    wrong = compare(lambda photo, enhanced: "OK" if enhanced or photo == "good" else "NG", rows)
    assert wrong.before.missed == 0
    assert wrong.after.missed == 1
    assert [change.model_dump() for change in wrong.changes] == [
        dict(photoId="p1", before="NG", after="OK", defective=True)]
    assert recommend(wrong, wrong, False) == (False, "missed_defects_increased")
    replaced = compare(lambda photo, enhanced: "OK" if (photo == "first") == enhanced else "NG",
                       [("p1", "first", True), ("p2", "second", True)])
    assert replaced.newMisses == replaced.recoveredMisses == 1
    assert recommend(replaced, replaced, False) == (False, "new_missed_defects")


def test_paired_worker_and_package_never_overwrite(tmp_path):
    import os
    import subprocess
    import sys
    import zipfile
    from pathlib import Path
    from backend.tests.test_api_v2 import png, wait
    from backend.tests.test_getitune_journey import live_daemon

    python = os.getenv("MODU_ENHANCEMENT_PYTHON")
    if not python or not Path(python).is_file():
        pytest.skip("optional isolated restoration engine")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api, "화질", "image_enhancement")
        base = f"/api/v2/projects/{pid}"
        files = [("files", (f"{i}.png", png(30+i*20, i), "image/png")) for i in range(6)]
        response = api.post(base + "/imports", files=files)
        assert response.status_code == 202, response.text
        assert wait(api, pid, response.json()["id"])["state"] == "done"
        original = photos(api, pid)["items"]
        body = {"restoration": {"pairs": [{"highPhotoId": p["id"], "scene": p["name"]}
                                          for p in original], "degradation": {}, "epochs": 1}}
        started = api.post(base + "/training", json=body)
        assert started.status_code == 202, started.text
        model = started.json()["id"]
        done = wait(api, pid, model)
        assert done["state"] == "done", done
        assert done["epoch"] == done["epochs"] == 1 and done["elapsedSeconds"] > 0
        url = base + "/models/" + model
        results = api.get(url + "/results")
        assert results.ok, results.text
        assert results.json()["restorationMetrics"]["test"]["total"] == 1
        payload = api.post(url + "/predict", files={"file": ("new.png", png())})
        assert payload.ok, payload.text
        assert payload.json()["derived"] and payload.json()["verdict"] == "REVIEW"
        archive = api.get(url + "/package")
        assert archive.ok, archive.text
        package = tmp_path / "package"
        with zipfile.ZipFile(io.BytesIO(archive.content)) as item:
            item.extractall(package)
        source = tmp_path / "original.png"
        source.write_bytes(png())
        command = [sys.executable, str(package / "predict.py"), str(source)]
        environment = {**os.environ, "OMP_NUM_THREADS": "1"}
        result = subprocess.check_output([*command, str(source)], env=environment)
        assert b"enhancement_failed" in result and source.read_bytes() == png()
        target = tmp_path / "derived.png"
        result = subprocess.check_output([*command, str(target)], env=environment)
        with Image.open(target) as derived:
            assert derived.info["modu.enhanced"] == "1"
        assert b"derived_image" in result
        assert photos(api, pid)["items"] == original


def test_classification_recipe_training_and_prediction(tmp_path):
    import os
    from pathlib import Path
    from backend.tests.test_api_v2 import png, wait
    from backend.tests.test_getitune_journey import live_daemon
    from backend.tests.inspection_checks import verify_inspection_package

    python = os.getenv("MODU_GETITUNE_PYTHON")
    if not python or not Path(python).is_file():
        pytest.skip("optional isolated GetiTune engine")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api)
        imported(api, pid, per_label=16)
        base = f"/api/v2/projects/{pid}"
        recipe = dict(name="조명 보정", method="illumination", gamma=.65)
        stored = api.put(base + "/enhancement/recipe", json={"recipe": recipe}).json()["recipe"]
        started = api.post(base + "/training", json={"advanced": {"pretrained": False, "epochs": 1}})
        assert started.status_code == 202, started.text
        model = started.json()["id"]
        done = wait(api, pid, model)
        assert done["state"] == "done", done
        assert done["epoch"] == done["epochs"] == 1 and done["elapsedSeconds"] > 0
        url = base + "/models/" + model
        results = api.get(url + "/results")
        assert results.ok, results.text
        assert results.json()["enhancement"] == stored
        api.put(base + "/enhancement/recipe", json={"recipe": None}).raise_for_status()
        predicted = api.post(url + "/predict", files={"file": ("original.png", png())})
        assert predicted.ok, predicted.text
        assert predicted.json()["enhancement"] == stored
        verify_inspection_package(api, base, model, tmp_path, predicted.json())
        audit = api.post(url + "/enhancement/audit", json=recipe)
        assert audit.ok, audit.text
        assert audit.json()["validation"]["before"]["total"] > 0
        assert audit.json()["test"]["before"]["total"] > 0
