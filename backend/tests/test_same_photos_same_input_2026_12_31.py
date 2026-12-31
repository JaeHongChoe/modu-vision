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

CLASSIFICATION = ("quick classification", "classification", "patch classification")
KINDS = ("detection", "rotated", "segmentation", "anomaly", *CLASSIFICATION)
TASKS = {"rotated": "detection", **dict.fromkeys(CLASSIFICATION, "classification")}


class Stop(Exception):
    pass


def renamed(files, salt):
    """The same files of one photo under a name that sorts elsewhere."""
    out = []
    for field, (name, data, media) in files:
        old = Path(name).stem
        new = f"{(int(old.rpartition('-')[2]) * 7 + salt * 5) % 100:02}-{old}"
        if name.endswith(".json"):
            data = json.dumps(dict(json.loads(data), imagePath=new + ".png"))
        out.append((field, (new + Path(name).suffix, data, media)))
    return out, lambda path: str(Path(path).with_name(out[0][1][0]))


def uploaded(server, kind, salt, *, names=False):  # noqa: F811
    """A project with the photos of ``kind``, uploaded in an order of its own, and with ``names`` under other names."""
    app, api = server
    task = TASKS.get(kind, kind)
    if task in ("detection", "segmentation"):
        parts, paths = [sample(number) for number in range(20)], None
    else:
        files, data = folder_drop(("good", "defect"), per_label=20)
        parts, paths = [[file] for file in files], data["relativePaths"]
    if names and salt:
        parts, moved = zip(*(renamed(files, salt) for files in parts))
        paths = paths and [move(path) for move, path in zip(moved, paths)]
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
    plain["normal_classes"] = ["good"]
    return source, dict(plain, **{"quick classification": dict(frozen_backbone="resnet18"), "classification": {},
                                  "patch classification": dict(advanced=dict(model="patch_resnet18"))}[kind])


def given(folder, project, kind, source, options):
    """What the training process is given, with every photo named by its bytes and no id or file name left in it."""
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

    kept = store.read_state(project)["photos"]
    photos = {*kept, *(photo["name"] for photo in kept.values())}
    return named(recipe)


@pytest.mark.parametrize("names", [False, True], ids=["the same names", "other names"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_same_photos_uploaded_again_give_the_same_input(server, tmp_path, kind, names):  # noqa: F811
    found = []
    for salt in range(3):
        project, state = uploaded(server, kind, salt, names=names)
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


def test_an_evaluation_after_a_move_reads_the_photos_in_the_order_of_the_training(tmp_path):
    """AJ2. The reader of the folder goes by file name; the model's own list goes by what the photos hold."""
    import json
    from types import SimpleNamespace
    from backend.api.v2.automatic_training import in_own_order

    source, model = tmp_path / "new/photos", SimpleNamespace(root=tmp_path)
    rows = [(str(source / label / name), label, "val") for label in ("NG", "OK") for name in ("1.png", "2.png", "3.png")]
    assert in_own_order(model, source, rows) == rows   # no list
    own = [rows[i] for i in (2, 0, 1, 5, 3, 4)]
    kept = lambda list_: (tmp_path / "getitune-input.json").write_text(json.dumps(dict(rows=[  # noqa: E731
        [path.replace(str(source), "/old/server/photos"), *rest] for path, *rest in list_])))
    kept(own)
    assert in_own_order(model, source, rows) == own
    kept(own[:-1])
    assert in_own_order(model, source, rows) == rows   # another list says nothing
