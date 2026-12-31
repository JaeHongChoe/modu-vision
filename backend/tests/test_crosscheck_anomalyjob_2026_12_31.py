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
        if variant == "partial" and row["name"].endswith("-04.png"):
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
