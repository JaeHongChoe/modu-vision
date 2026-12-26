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
from backend.tests.test_api_v2 import save_good_label, create, imported, photos, server, wait


@pytest.mark.parametrize("width,height", [(32, 24), (224, 224), (960, 540)])
def test_preview_marks_a_separate_strip_and_preserves_all_four_edges(width, height):
    from backend.api.v2.enhancement import data_url

    scene = Image.new("RGB", (width, height), "#b0bdcb")
    for point in [(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)]:
        scene.putpixel(point, (215, 26, 54))
    png = base64.b64decode(data_url(scene, derived=True).split(",", 1)[1])
    with Image.open(io.BytesIO(png)) as marked:
        assert marked.info["modu.enhanced"] == "1"
        factor, remainder = divmod(marked.width, width)
        assert not remainder and factor >= 1
        content = np.asarray(marked)[:height * factor]
        assert np.array_equal(content, np.asarray(scene).repeat(factor, 0).repeat(factor, 1))
        strip = np.asarray(marked)[height * factor:]
        assert len(strip) and strip.max() > 190 and strip.min() < 50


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


def test_pair_folders_stay_in_photo_names(server, monkeypatch):
    import sys

    monkeypatch.setenv("MODU_ENHANCEMENT_PYTHON", sys.executable)
    _, api = server
    project = create(api, "복원", "image_enhancement")
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), "#808080").save(buffer, format="PNG")
    png = buffer.getvalue()
    darker = io.BytesIO()
    Image.new("RGB", (16, 16), "#404040").save(darker, format="PNG")
    paths = ["pairs/sharp/scene01.png", "pairs/blurred/scene01.png"]
    files = [("files", (p.rsplit("/", 1)[-1], data, "image/png")) for p, data in
             zip(paths, [png, darker.getvalue()])]
    response = api.post(f"/api/v2/projects/{project}/imports", files=files,
                        data={"relativePaths": paths})
    assert response.status_code == 202, response.text
    assert wait(api, project, response.json()["id"])["state"] == "done"
    by_name = {item["name"]: item["restorationSource"] for item in photos(api, project)["items"]}
    # The shared top folder is dropped as for label folders; the pair folder stays in front of the name.
    assert by_name == {
        "blurred_scene01.png": {"folder": "blurred", "name": "scene01.png"},
        "sharp_scene01.png": {"folder": "sharp", "name": "scene01.png"},
    }


def test_catalogue_and_uninstalled_learned_fails_closed(server, monkeypatch):
    import sys

    monkeypatch.setenv("MODU_ENHANCEMENT_PYTHON", sys.executable)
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
    def decision(passed):
        return dict(verdict="OK" if passed else "NG", boxes=[] if passed else [dict(confidence=.9)])

    wrong = compare(lambda photo, enhanced: decision(enhanced or photo == "good"), rows, task="detection")
    assert wrong.before.missed == 0
    assert wrong.after.missed == 1
    assert [change.model_dump() for change in wrong.changes] == [
        dict(photoId="p1", before="NG", after="OK", defective=True, missedBefore=False, missedAfter=True)]
    assert recommend(wrong, wrong, False) == (False, "missed_defects_increased")
    replaced = compare(lambda photo, enhanced: decision((photo == "first") == enhanced),
                       [("p1", "first", True), ("p2", "second", True)], task="detection")
    assert replaced.newMisses == replaced.recoveredMisses == 1
    assert recommend(replaced, replaced, False) == (False, "new_missed_defects")


def test_enhancement_timing_only_reports_a_single_photo_size_for_uniform_cohorts():
    from backend.api.v2.enhancement_audit import timing_context

    rows = {"val": [("a", dict(width=200, height=80), True)],
            "test": [("b", dict(width=200, height=80), False)]}
    assert timing_context(rows) == dict(photoSizesVary=False, photoSize=dict(width=200, height=80))
    rows["test"][0][1]["height"] = 120
    assert timing_context(rows) == dict(photoSizesVary=True)
    del rows["test"][0][1]["height"]
    assert timing_context(rows) == {}


def test_real_audit_refuses_a_new_miss_hidden_by_the_same_review(server, monkeypatch):
    import hashlib
    from types import SimpleNamespace

    from backend.api.v2 import enhancement_audit, routes
    from backend.tests.test_api_v2 import train, wait_for_model_timings

    _, api = server
    pid = create(api, "보정 후 새로 놓친 불량")
    imported(api, pid, per_label=16)
    base = f"/api/v2/projects/{pid}"
    save_good_label(api, base, "OK").raise_for_status()
    model = train(api, pid)["modelId"]
    wait_for_model_timings()
    runtimes = [SimpleNamespace(metadata={"classes": ["OK", "NG"]}) for _ in range(2)]
    monkeypatch.setattr(enhancement_audit, "runtime_pair", lambda *_: runtimes)
    # Charge each runtime for cold start once. The first validation photo must
    # still be measured and included in the original, unchanged cohort.
    elapsed = 0.0
    calls = []
    monkeypatch.setattr(enhancement_audit, "monotonic", lambda: elapsed)

    def predict(request, project, model_id, data, name, *, policy_state, runtime, audit):
        nonlocal elapsed
        assert audit and model_id == model
        digest = hashlib.sha256(data).hexdigest()
        photo = next(p for p in policy_state["photos"].values() if p["sha256"] == digest)
        calls.append((photo["split"], digest, bool(runtime.enhancement)))
        elapsed += 10 if len(calls) <= 2 else .007 if runtime.enhancement else .003
        prediction = "OK" if runtime.enhancement else "NG"
        if photo["label"] == "NG":
            return dict(verdict="REVIEW", prediction=prediction, confidence=.4)
        return dict(verdict=prediction, prediction=prediction, confidence=.99)

    monkeypatch.setattr(routes, "_predict", predict)
    response = api.post(base + f"/models/{model}/enhancement/audit",
                        json=dict(name="조명 보정", method="illumination", gamma=.7))
    assert response.status_code == 200, response.text
    audit = response.json()
    assert audit["recommended"] is False, audit
    assert audit["reason"] == "missed_defects_increased"
    assert calls[:2] == [("val", calls[0][1], False), ("val", calls[0][1], True)]
    assert calls[2:4] == calls[:2]
    assert len(calls[2:]) == len(set(calls[2:]))
    assert audit["warmupPerMethod"] == 1
    assert audit["device"]["kind"] in {"cpu", "gpu"}
    for split in ("validation", "test"):
        row = audit[split]
        kind = "val" if split == "validation" else "test"
        assert row["before"]["total"] == row["after"]["total"] == sum(
            cohort == kind and not enabled for cohort, _, enabled in calls[2:]
        )
        assert (row["before"]["meanMs"], row["after"]["meanMs"]) == (3, 7)
        assert row["before"]["falseRejects"] > row["after"]["falseRejects"] == 0
        assert row["before"]["missed"] == 0
        assert row["after"]["missed"] == row["newMisses"] == row["after"]["defects"] > 0
        assert row["before"]["review"] == row["after"]["review"] == row["after"]["defects"]
        assert row["changed"] == row["before"]["total"]
        for change in row["changes"]:
            if change["defective"]:
                assert change["before"] == change["after"] == "REVIEW"
                assert not change["missedBefore"] and change["missedAfter"]


@pytest.mark.parametrize("task,held,other", [
    ("classification", dict(prediction="good", confidence=.4), dict(prediction="defect", confidence=.4)),
    ("classification", dict(prediction="good", confidence=.94, heldModelGood=True),
     dict(prediction="defect", confidence=.5)),
    ("detection", dict(boxes=[], reason="unverified_empty_detection"),
     dict(boxes=[dict(confidence=.6)])),
    ("segmentation", dict(regions=[], verdictAtThreshold="OK"), dict(regions=[], verdictAtThreshold="REVIEW")),
], ids=("low_confidence", "held_good", "held_empty_detector", "held_empty_mask"))
def test_changed_miss_on_review_blocks_recommendation(task, held, other):
    def run(photo, enabled):
        if photo == "good":
            return dict(other, verdict="OK" if enabled else "NG")
        return dict(held if (photo == "first") == enabled else other, verdict="REVIEW")

    rows = [("p1", "first", True), ("p2", "second", True), ("p3", "good", False)]
    row = compare(run, rows, task=task, normals={"good"})
    assert row.before.missed == row.after.missed == 1
    assert row.before.review == row.after.review == 2
    assert (row.before.falseRejects, row.after.falseRejects) == (1, 0)
    assert row.changed == 3 and row.newMisses == row.recoveredMisses == 1
    assert [(change.photoId, change.before, change.after, change.missedBefore, change.missedAfter)
            for change in row.changes] == [
        ("p1", "REVIEW", "REVIEW", False, True),
        ("p2", "REVIEW", "REVIEW", True, False),
        ("p3", "NG", "OK", False, False),
    ]
    assert recommend(row, row, False) == (False, "new_missed_defects")


def test_passing_a_previously_held_defect_blocks_recommendation():
    def run(photo, enabled):
        return dict(verdict="OK" if enabled else "REVIEW", prediction="good", confidence=.8,
                    heldModelGood=not enabled)

    row = compare(run, [("p1", "defect", True)], task="classification", normals={"good"})
    assert row.before.missed == row.after.missed == 1
    assert row.newMisses == 1 and row.recoveredMisses == 0
    assert row.changed == 1
    assert recommend(row, row, False) == (False, "new_missed_defects")


def test_detector_overflow_is_not_a_successful_review_for_recipe_selection():
    def run(photo, enabled):
        return dict(verdict="REVIEW", reason="box_limit", truncated=True, boxes=[])

    with pytest.raises(ValueError, match="평가"):
        compare(run, [("p1", "defect", True)], task="detection")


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
            guide = item.read("README.txt").decode()
            assert "복원 모델" in guide and "python predict.py photo.jpg derived.png" in guide
            assert "판정 기준" not in guide and "자동 합격" not in guide and "합격 후보" not in guide
        source = tmp_path / "original.png"
        source.write_bytes(png())
        command = [sys.executable, str(package / "predict.py"), str(source)]
        environment = {**os.environ, "OMP_NUM_THREADS": "1"}
        result = subprocess.check_output([*command, str(source)], env=environment)
        assert b"enhancement_failed" in result and source.read_bytes() == png()
        target = tmp_path / "derived.png"
        result = subprocess.check_output([*command, str(target)], env=environment)
        # The independent example must preserve every restored pixel, even on a very small part.
        import json
        import onnxruntime as ort
        from backend.engine.enhancement_portable import apply
        metadata = json.loads((package / "metadata.json").read_text())
        assert metadata["policy"] == {"suspendOK": True, "passHoldReason": "derived_image"}
        spec = metadata["enhancement"]
        model_session = ort.InferenceSession(str(package / "model.onnx"), providers=["CPUExecutionProvider"])
        with Image.open(source) as original_image:
            expected = apply(original_image, spec, model_session)
        with Image.open(target) as derived:
            assert derived.info["modu.enhanced"] == "1"
            assert derived.width == expected.shape[1] and derived.height > len(expected)
            pixels = np.asarray(derived)
            assert np.array_equal(pixels[:len(expected)], expected)
            assert pixels[len(expected):].max() > 190
        assert b"derived_image" in result
        assert photos(api, pid)["items"] == original


def test_classification_recipe_training_and_prediction(tmp_path):
    import os
    from pathlib import Path
    from backend.tests.learnable_photos import SMALL_RECIPE, imported_learnable
    from backend.tests.test_api_v2 import png, wait
    from backend.tests.test_getitune_journey import live_daemon
    from backend.tests.inspection_checks import verify_inspection_package

    python = os.getenv("MODU_GETITUNE_PYTHON")
    if not python or not Path(python).is_file():
        pytest.skip("optional isolated GetiTune engine")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api)
        imported_learnable(api, pid)
        base = f"/api/v2/projects/{pid}"
        recipe = dict(name="조명 보정", method="illumination", gamma=.65)
        stored = api.put(base + "/enhancement/recipe", json={"recipe": recipe}).json()["recipe"]
        started = api.post(base + "/training", json={"advanced": SMALL_RECIPE})
        assert started.status_code == 202, started.text
        model = started.json()["id"]
        done = wait(api, pid, model)
        assert done["state"] == "done", done
        assert done["epoch"] == done["epochs"] == SMALL_RECIPE["epochs"] and done["elapsedSeconds"] > 0
        url = base + "/models/" + model
        results = api.get(url + "/results")
        assert results.ok, results.text
        assert results.json()["enhancement"] == stored
        api.put(base + "/enhancement/recipe", json={"recipe": None}).raise_for_status()
        predicted = api.post(url + "/predict", files={"file": ("original.png", png())})
        assert predicted.ok, predicted.text
        assert predicted.json()["enhancement"] == stored
        verify_inspection_package(api, base, model, tmp_path, predicted.json())
        before = api.get(base + "/models").json()["items"][0]
        assert before["id"] == model and not before["testPhotoUses"]
        audit = api.post(url + "/enhancement/audit", json=recipe)
        assert audit.ok, audit.text
        assert audit.json()["validation"]["before"]["total"] > 0
        assert audit.json()["test"]["before"]["total"] > 0
        after = api.get(base + "/models").json()["items"][0]
        assert after["testPhotoUses"] == ["enhancement"]
        assert after["metrics"] == before["metrics"]
        assert after["manifestDigest"] == before["manifestDigest"]
