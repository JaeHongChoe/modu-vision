"""Independent neighbours of R100 and R795. Use the product upload, recipe writer and pass exits."""
import json
from pathlib import Path

import pytest

from backend import release_gate
from backend.api.v2 import model_manifests, store
from backend.engine import finished_model
from backend.tests.test_api_v2 import create, folder_drop, server, wait  # noqa: F401
from backend.tests.test_api_v2_segmentation import sample
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_same_photos_same_input_2026_12_31 import given, prepared
from backend.tests.test_weak_model_no_pass_2026_12_25 import GOOD, MODEL, product  # noqa: F401


class MarkedPass(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=MarkedPass, reason="AJ1 learning check warning permits an automatic pass")
def test_marked_detector_may_not_pass_a_photo(opened_release, product, monkeypatch):  # noqa: F811
    doors = product("detection", GOOD)
    doors.confirmed()
    assert release_gate.automatic_pass() and release_gate.line()
    assert doors.upload() == {("OK", None)}
    root = Path(doors.project["models_dir"]) / MODEL

    def unavailable(*args):
        raise MemoryError

    with monkeypatch.context() as failed:
        failed.setattr(finished_model, "counts", unavailable)
        finished_model.require_learned(root, "detection", {})
    assert (root / finished_model.CHECK_FAILED).exists()
    assert doors.listed()["learningCheckFailed"]
    result = doors.upload()
    if result == {("OK", None)}:
        raise MarkedPass(result)
    assert all(word == "REVIEW" for word, _ in result)


class AnotherOrder(AssertionError):
    pass


def imported_pair_member(server, kind, variant, second):
    app, api = server
    dense = kind in ("detection", "segmentation")
    task = kind if dense or kind == "anomaly" else "classification"
    pid = create(api, f"{kind} {variant} {second}", task)
    files, paths = [], []
    raw, _ = folder_drop(("good", "defect"), per_label=20)
    count = 20 if dense else 40
    for i in (reversed(range(count)) if second else range(count)):
        index = 0 if variant == "copy" and i == 1 else i
        number = 99 - i if second and variant == "rename" else i
        label = "good" if i < 20 else "defect"
        stem = f"{label}-{number:02}"
        name = stem + ".png"
        data = sample(index) if dense else [raw[index]]
        files.append(("files", (name, data[0][1][1], "image/png")))
        if dense:
            annotation = json.loads(data[1][1][1])
            annotation["imagePath"] = name
            files.append(("files", (stem + ".json", json.dumps(annotation), "application/json")))
        else:
            paths.append(f"data/{label}/{name}")
    sent = api.post(f"/api/v2/projects/{pid}/imports", files=files,
                    **({"data": dict(relativePaths=paths)} if paths else {}))
    assert wait(api, pid, sent.raise_for_status().json()["id"])["state"] == "done"
    project = project_of(app, pid)
    state = store.read_state(project)
    photos = {key: dict(row) for key, row in state["photos"].items()}
    assert len(photos) == count
    assert len({row["sha256"] for row in photos.values()}) == count - int(variant == "copy")
    for key, row in photos.items():
        if variant == "legacy":
            digest = row.pop("sha256")
            photos[key] = model_manifests.seal_legacy_photo(project, row)
            assert photos[key]["sha256"] == digest
        if variant == "partial" and row["name"].endswith(("-04.png", "-24.png")):
            if dense:
                row["reviewed"] = False
            else:
                # A real unlabelled file lives outside the class folder. Preserve its original first.
                model_manifests.preserve(project, row)
                row.update(label=None, split=None)
    return project, dict(state, photos=photos)


def input_of(server, work, kind, variant, second):
    project, state = imported_pair_member(server, kind, variant, second)
    photos = state["photos"]
    if kind in ("quick", "classification", "patch"):
        for row in photos.values():
            row["split"] = None
        store.assign_splits(state)
        source = model_manifests.directory(project, model_manifests.freeze(project, state, {})) / "photos"
        store.write_split_manifest(project, state, source)
        options = dict(epochs=1, batch_size=4, pretrained=False, normal_classes=["good"])
        if kind == "quick":
            options.update(frozen_backbone="resnet18")
        if kind == "patch":
            options.update(advanced=dict(model="patch_resnet18"))
        task = "classification"
    else:
        source, options = prepared(project, state, kind)
        task = kind
    recipe = given(work, project, task, source, options)
    if kind in ("detection", "segmentation"):
        for key in ("rows", "heldOutRows"):
            for row in recipe.get(key, []):
                row.pop()  # original display name
    if kind == "anomaly":
        rows = json.loads((source / "photos.json").read_text())
        recipe["evidence"] = [(r["sha256"], r["split"], r["label"]) for r in rows]
    else:
        rows = recipe["rows"] + recipe.get("heldOutRows", [])
    assert len(rows) == len(photos) - (int(variant == "partial") * (1 if len(photos) == 20 else 2))
    return recipe


def by_name(kind):
    return pytest.param(kind, "rename", marks=pytest.mark.xfail(
        strict=True, raises=AnotherOrder, reason="AJ2 classification order follows the filename"))


@pytest.mark.parametrize("kind,variant", [
    *((k, v) for k in ("detection", "segmentation", "anomaly", "quick") for v in ("copy", "partial", "legacy")),
    *((k, "rename") for k in ("detection", "segmentation", "anomaly")),
    *(by_name(k) for k in ("quick", "classification", "patch")),
])
def test_input_neighbours(server, tmp_path, kind, variant):  # noqa: F811
    a, b = [input_of(server, tmp_path / str(i), kind, variant, i) for i in (0, 1)]
    if kind in ("quick", "classification", "patch"):
        assert sorted(a["rows"]) == sorted(b["rows"])
        assert {k: v for k, v in a.items() if k != "rows"} == {k: v for k, v in b.items() if k != "rows"}
        if a["rows"] != b["rows"]:
            raise AnotherOrder(kind)
    assert a == b


def test_no_digest_outside_training_and_ocr_draw():
    from backend.api.v2 import ocr_learning

    assert store.draw_order({"b": dict(file="a"), "a": dict(file="a"), "c": dict(file="0")}) == ["c", "a", "b"]
    photos = [dict(sha256=f"{i:08x}" + "0" * 56, ocrTranscripts={"reader": {"accepted": [str(i)]}})
              for i in (9, 6, 1, 7, 1)]

    def draw(values):
        rows = {str(n): dict(p, file=str(n)) for n, p in enumerate(values)}
        return [(ocr_learning.partition(key), texts) for key, (_, texts) in
                ocr_learning.accepted(None, "reader", {"photos": rows})]

    assert draw(photos) == draw(reversed(photos)) == [("train", ["1"]), ("fit", ["6"]), ("audit", ["7"]), ("test", ["9"])]


@pytest.mark.parametrize("kind,prefix,earlier", [
    ("detection", "detection-v5-", "detection-v4-"),
    ("segmentation", "model-input-segmentation-v2-", "model-input-segmentation-"),
])
def test_old_and_new_inputs_survive_collection_and_are_counted(server, tmp_path, kind, prefix, earlier):  # noqa: F811
    from backend.api.v2 import lifecycle
    from backend.engine import training_files

    project, state = imported_pair_member(server, kind, "ordinary", False)
    size = lambda: lifecycle.project_bytes(project, set(), include_shared=False)["models"]
    source, options = prepared(project, state, kind)
    assert source.name.startswith(prefix)
    old = source.with_name(source.name.replace(prefix, earlier, 1))
    source.rename(old)
    before = size()
    again, _ = prepared(project, state, kind)
    assert again == source and old.is_dir() and size() > before
    for index, folder in enumerate((old, again)):
        state["jobs"][f"job_{index}"] = dict(kind="training", last_state="done", frozenSource=str(folder))
    unused = old.with_name(old.name + "-unused")
    unused.mkdir()
    with store.project_lock(project):
        model_manifests.collect(project, state)
    assert not unused.exists()
    recipes = []
    for index, folder in enumerate((old, again)):
        out = tmp_path / str(index)
        recipes.append(given(out, project, kind, folder, options))
        saved = json.loads((out / "getitune-input.json").read_text())
        assert training_files.recipe(project["project_dir"], saved, {"val"})["rows"]
    assert recipes[0] == recipes[1]
    assert size() > before > 0


@pytest.mark.parametrize("kind", ["box", "rotated", "region", "classification", "quick",
                                  "patch-detection", "patch-segmentation", "patch-classification", "anomaly"])
def test_decision_boundary(tmp_path, monkeypatch, kind):
    from backend.engine import getitune_detection
    from backend.engine.training_rounds import NothingLearned
    from backend.tests.test_finished_model import anomaly_rows, classification_rows, patch_rows, segmentation_rows
    from types import SimpleNamespace

    recipe = dict(pretrained=False, normal_classes=["양품"])
    for accepted in (False, True):
        defects = ["OK"] * 19 + (["NG"] if accepted else ["OK"])
        goods = ["NG", "NG"]
        if kind.startswith("patch-"):
            task = kind.split("-")[1]
            patch_rows(tmp_path, defects, goods)
        elif kind in ("classification", "quick"):
            task = "classification"
            classification_rows(tmp_path, defects, goods)
            if kind == "quick":
                recipe.update(frozenBackbone="resnet18")
        elif kind == "region":
            task = "segmentation"
            segmentation_rows(tmp_path, defects, goods)
        elif kind == "anomaly":
            task = "anomaly"
            recipe.update(anomalyPolicyVersion=3, targetReviewShare=.1)
            anomaly_rows(tmp_path, [.2] * 20, [.1 if accepted else .3, .4])
        else:
            task = "detection"
            if kind == "rotated":
                recipe.update(advanced=dict(model="oriented_yolox_tiny"))
            scores = [[True, None, None] for _ in range(20)] + [[False, .9, None]] * 2
            if accepted:
                scores[0][2] = .7  # only overflow, no correctly placed box
            saved = dict(validationScores=scores, photosWithMatchedDefect=0, confidenceThreshold=.5)
            monkeypatch.setattr(getitune_detection, "Detector", lambda *_: SimpleNamespace(saved_evaluation=lambda finish: saved))
        row = finished_model.counts(tmp_path, task, recipe)
        assert row["defects"] == 20 and not row["placed"]
        if accepted:
            assert (row["missed"], row["rejected"]) == ((0, 1) if kind == "anomaly" else (19, 2))
            finished_model.require_learned(tmp_path, task, recipe)
        else:
            with pytest.raises(NothingLearned):
                finished_model.require_learned(tmp_path, task, recipe)
        assert not (tmp_path / finished_model.CHECK_FAILED).exists()


@pytest.mark.parametrize("failure", [FileNotFoundError, RuntimeError, MemoryError])
def test_check_errors_are_distinct_from_failed_training(tmp_path, monkeypatch, failure):
    def fail(*args):
        raise failure

    monkeypatch.setattr(finished_model, "counts", fail)
    finished_model.require_learned(tmp_path, "detection", {})
    assert (tmp_path / finished_model.CHECK_FAILED).exists()



class LostWarning(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=LostWarning, reason="AJ3 failed anomaly scoring loses the learning warning")
def test_failed_anomaly_validation_retains_the_warning(tmp_path, monkeypatch):
    """Replace the fitting process and a single photo inference. Keep the adapter and its evidence writer."""
    import sys
    import threading
    from types import SimpleNamespace

    import numpy as np
    from backend.engine import getitune_adapter, patchcore_runtime

    source, model = tmp_path / "photos", tmp_path / "job_test"
    source.mkdir()
    model.mkdir()
    labels = ["good", "good", "good", "defect"]
    rows = [dict(photoId=f"p{i}", file=f"{i}.png", name=f"{i}.png", label=label, shapes=[],
                 split="val" if i else "train", groupKey=None, partId=str(i)) for i, label in enumerate(labels)]
    (source / "photos.json").write_text(json.dumps(rows))

    def score(root, path, shapes):
        if path.name == "3.png":
            raise MemoryError
        return np.array([[int(path.stem) / 10]]), []

    monkeypatch.setenv("MODU_ANOMALY_PYTHON", sys.executable)
    monkeypatch.setattr(getitune_adapter, "_run_engine", lambda *args: 0)
    monkeypatch.setattr(patchcore_runtime, "evaluate", score)
    spec = dict(output_dir=str(model), dataset_path=str(source), task="anomaly", device="cpu",
                config_overrides={"engine": "anomalib"})
    result = getitune_adapter.train(spec, SimpleNamespace(on_training_start=lambda _: None), threading.Event())
    rows = json.loads((model / "anomaly-results.json").read_text())
    assert rows[-1]["error"] == "MemoryError" and rows[-1]["score"] is None
    if result["status"] == "completed" and not (model / finished_model.CHECK_FAILED).exists():
        raise LostWarning(result)

