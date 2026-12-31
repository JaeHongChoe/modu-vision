"""R795: the same photos with the same labels and settings give a training the same input, whatever ids the upload gave them."""
import hashlib
import json
from pathlib import Path
import random
from types import SimpleNamespace

import pytest

from backend.api.v2 import anomaly, detection, model_manifests, segmentation, store
from backend.engine import getitune_adapter
from backend.tests.test_api_v2 import create, folder_drop, server, wait  # noqa: F401
from backend.tests.test_api_v2_segmentation import sample
from backend.tests.test_crosscheck_verdict import project_of

KINDS = ("detection", "rotated", "segmentation", "anomaly", "quick classification")
TASKS = {"rotated": "detection", "quick classification": "classification"}


class Stop(Exception):
    pass


def uploaded(server, kind, salt):  # noqa: F811
    """A project with the photos of ``kind``, uploaded in an order of its own."""
    app, api = server
    task = TASKS.get(kind, kind)
    if task in ("detection", "segmentation"):
        parts, paths = [sample(number) for number in range(20)], None
    else:
        files, data = folder_drop(("good", "defect"), per_label=20)
        parts, paths = [[file] for file in files], data["relativePaths"]
    order = list(range(len(parts)))
    random.Random(salt).shuffle(order)
    pid = create(api, f"{kind} {salt}", task)
    job = api.post(f"/api/v2/projects/{pid}/imports", files=[file for n in order for file in parts[n]],
                   **({"data": dict(relativePaths=[paths[n] for n in order])} if paths else {}))
    assert job.status_code == 202, job.text
    assert wait(api, pid, job.json()["id"])["state"] == "done"
    project = project_of(app, pid)
    state = store.read_state(project)
    assert len(state["photos"]) == len(parts)
    return project, dict(state, photos={key: dict(photo) for key, photo in state["photos"].items()})


def prepared(project, state, kind):
    """The folder a training of this kind reads, and its settings, as ``routes._start_training`` makes them."""
    photos = state["photos"].values()
    plain = dict(epochs=1, batch_size=4, pretrained=False)
    if kind == "rotated":
        for photo in photos:
            for box in photo["boxes"]:
                box["rotated"] = dict(cx=box["x"] + box["w"] / 2, cy=box["y"] + box["h"] / 2, width=box["w"] + 9,
                                      height=box["h"], angle=0)
        plain["advanced"] = dict(model="oriented_yolox_tiny")
    if kind in ("detection", "rotated"):
        return detection.snapshot(project, state), plain
    if kind == "segmentation":
        return segmentation.snapshot(project, state), plain
    if kind == "anomaly":
        return anomaly.snapshot(project, state), dict(plain, engine="anomalib")
    for photo in photos:   # two photos of each part, so that the folds are drawn over parts
        stem = Path(photo["name"]).stem
        photo["groupKey"] = f"{photo['label']} {int(stem.rpartition('-')[2]) // 2}"
        photo["split"] = None   # the import drew one before the parts were known
    store.assign_splits(state)
    source = model_manifests.directory(project, model_manifests.freeze(project, state, {})) / "photos"
    store.write_split_manifest(project, state, source)
    return source, dict(plain, frozen_backbone="resnet18", normal_classes=["good"])


def given(folder, project, kind, source, options):
    """What the training process is given, with every photo named by its bytes and no id left in it."""
    folder.mkdir()

    def stop(*_):
        raise Stop

    with pytest.raises(Stop):
        getitune_adapter.train(dict(output_dir=str(folder), dataset_path=str(source), task=TASKS.get(kind, kind), preset="fast",
                                    device="cpu", config_overrides=options), SimpleNamespace(on_training_start=stop), None)
    recipe = json.loads(next(folder.glob("*-input.json")).read_text(encoding="utf-8"))
    if "groups" in recipe:   # the folds are drawn over the groups in the order of their names
        names = sorted(set(recipe["groups"].values()))
        recipe["groups"] = {path: names.index(name) for path, name in recipe["groups"].items()}

    def named(value):
        if isinstance(value, dict):
            return {named(key): named(item) for key, item in value.items()}
        if isinstance(value, list):
            return [named(item) for item in value]
        if isinstance(value, str) and value.startswith(project["project_dir"]):
            return hashlib.sha256(Path(value).read_bytes()).hexdigest()
        return "a photo" if isinstance(value, str) and value in photos else value

    photos = store.read_state(project)["photos"].keys()
    return named(recipe)


@pytest.mark.parametrize("kind", KINDS)
def test_the_same_photos_uploaded_again_give_the_same_input(server, tmp_path, kind):  # noqa: F811
    found = []
    for salt in range(3):
        project, state = uploaded(server, kind, salt)
        found.append(given(tmp_path / str(salt), project, kind, *prepared(project, state, kind)))
    photos = found[0].get("rows") or found[0]["paths"]
    assert len({json.dumps(row) for row in photos}) == len(photos) >= 10
    assert found[1] == found[0] and found[2] == found[0]


@pytest.mark.parametrize("kind,then,now", [("detection", "detection-v4-", "detection-v5-"),
                                           ("segmentation", "model-input-segmentation-", "model-input-segmentation-v2-")])
def test_an_input_written_in_the_earlier_order_is_not_taken_again(server, tmp_path, kind, then, now):  # noqa: F811
    """An unchanged project finds its folder again by name. One of an earlier version stays for the models that name it."""
    project, state = uploaded(server, kind, 3)
    fresh, options = prepared(project, state, kind)
    expected = given(tmp_path / "fresh", project, kind, fresh, options)
    earlier = fresh.with_name(fresh.name.replace(now, then, 1))
    assert earlier != fresh
    fresh.rename(earlier)
    again, _ = prepared(project, state, kind)
    assert again == fresh and earlier.is_dir()
    assert given(tmp_path / "again", project, kind, again, options) == expected
