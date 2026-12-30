"""The training photos of an anomaly model from before the frozen manifests are found again after a move of the server.

Its recipe names them by their full paths. The recipe belongs to the identity of the model, so a restore leaves it as
it is, and the photos are found by what proves them: a folder named by the digest of its own list, and that list."""
import hashlib
import json
from pathlib import Path
import shutil

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import field_evidence, store
from backend.tests.test_api_v2 import create
from backend.tests.test_model_identity_after_a_move_2026_12_24 import FORMS, moved, opened

MODEL = "job_older_anomaly"
UNKNOWN = (set(), set(), False)


@pytest.fixture
def older(tmp_path):
    """A server with two anomaly projects. The first has the model and the folder of its frozen photos."""
    from backend.main import create_app

    root = tmp_path / "server"
    app = create_app(str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid, other = (create(api, name, "anomaly") for name in ("이전 모델", "다른 프로젝트"))
    project = opened(root, pid)
    rows = [dict(file=f"{split}/{label}/{n}.png", split=split, label=label, partId=f"part-{n}", groupKey=f"lot-{n % 2}",
                 sha256=hashlib.sha256(b"%d" % n).hexdigest())
            for n, (split, label) in enumerate([("train", "good")] * 4 + [("test", "good"), ("test", "defect")])]
    payload = json.dumps(rows, sort_keys=True)
    frozen = store.v2_dir(project) / "family-inputs" / ("anomaly-v2-" + hashlib.sha256(payload.encode()).hexdigest())
    for n, row in enumerate(rows):
        (frozen / row["file"]).parent.mkdir(parents=True, exist_ok=True)
        (frozen / row["file"]).write_bytes(b"%d" % n)
    (frozen / "photos.json").write_text(payload, encoding="utf-8")
    folder = Path(project["models_dir"]) / MODEL
    folder.mkdir(parents=True)
    write(folder, [str(frozen / row["file"]) for row in rows if row["split"] == "train"])
    (folder / "patchcore.onnx").write_bytes(b"graph")
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
    return root, pid, other, frozen


def write(folder, paths):
    (folder / "patchcore-input.json").write_text(json.dumps(dict(paths=paths, tileSize=256, overlap=32)), encoding="utf-8")


def recipe(root, pid):
    folder = Path(opened(root, pid)["models_dir"]) / MODEL
    return folder, json.loads((folder / "patchcore-input.json").read_bytes())["paths"]


def answer(root, pid):
    return field_evidence.excluded_inputs(opened(root, pid), MODEL)


@pytest.mark.parametrize("form", FORMS)
def test_the_answer_after_the_move_is_the_answer_before_it(older, tmp_path, form):
    root, pid, _, frozen = older
    hashes, groups, known = before = answer(root, pid)
    assert known and len(hashes) == 6 and groups == {f"part-{n}" for n in range(6)} | {"lot-0", "lot-1"}
    target = tmp_path / "moved"
    moved(root, target, form)
    assert not frozen.exists() and recipe(target, pid)[1][0].startswith(str(root))
    assert answer(target, pid) == before


SHAPES = {
    "as it was written": (lambda place, rest: f"{place}/v2/family-inputs/{rest}", True),
    "the two parts twice, the last counts": (
        lambda place, rest: f"/a/v2/family-inputs/b/v2/family-inputs/{rest}", True),
    "a last occurrence that leads nowhere": (
        lambda place, rest: f"{place}/v2/family-inputs/{rest}/v2/family-inputs/a/b", False),
    "without the two parts": (lambda place, rest: f"{place}/{rest}", False),
    "the two parts not in a row": (lambda place, rest: f"{place}/v2/other/family-inputs/{rest}", False),
    "only the folder": (lambda place, rest: f"{place}/v2/family-inputs/{rest.split('/')[0]}", False),
    "an empty part": (lambda place, rest: f"{place}/v2/family-inputs/{rest.replace('/', '//', 1)}", False),
    "a part that goes up": (lambda place, rest: f"{place}/v2/family-inputs/a/../{rest}", False),
    "an absolute remainder": (lambda place, rest: f"{place}/v2/family-inputs//{rest}", False),
    "not a full path": (lambda place, rest: f"v2/family-inputs/{rest}", False),
    "written with the other separator": (lambda place, rest: f"C:/s/v2/family-inputs/{rest}".replace("/", "\\"), False),
    "no text": (lambda place, rest: 7, False),
}


@pytest.mark.parametrize("shape", SHAPES)
def test_only_the_place_in_front_is_left_out_of_a_path(older, shape):
    root, pid, _, _ = older
    before = answer(root, pid)
    folder, paths = recipe(root, pid)
    change, known = SHAPES[shape]
    write(folder, [change(*path.split("/v2/family-inputs/")) for path in paths])
    assert answer(root, pid) == (before if known else UNKNOWN)
    # One such path among good ones is enough.
    write(folder, [*paths[:-1], change(*paths[-1].split("/v2/family-inputs/"))])
    assert answer(root, pid) == (before if known else UNKNOWN)


def _gone(folder, frozen):
    shutil.rmtree(frozen)


def _another_name(folder, frozen):
    other = frozen.with_name("anomaly-v2-" + "0" * 64)
    frozen.rename(other)
    write(folder, [str(other / row["file"]) for row in json.loads((other / "photos.json").read_bytes())
                   if row["split"] == "train"])


def _another_list(folder, frozen):
    (frozen / "photos.json").write_bytes((frozen / "photos.json").read_bytes() + b"\n")


def _fewer_photos(folder, frozen):
    write(folder, json.loads((folder / "patchcore-input.json").read_bytes())["paths"][:-1])


def _a_photo_of_the_test(folder, frozen):
    paths = json.loads((folder / "patchcore-input.json").read_bytes())["paths"]
    write(folder, [*paths, str(frozen / "test/good/4.png")])


def _a_link(folder, frozen):
    frozen.rename(frozen.parent.parent / "elsewhere")
    frozen.symlink_to(frozen.parent.parent / "elsewhere")


def _a_linked_list(folder, frozen):
    (frozen / "photos.json").rename(frozen / "list.json")
    (frozen / "photos.json").symlink_to(frozen / "list.json")


@pytest.mark.parametrize("change", [_gone, _another_name, _another_list, _fewer_photos, _a_photo_of_the_test, _a_link,
                                    _a_linked_list])
def test_what_is_not_proven_stays_unknown(older, change):
    root, pid, _, frozen = older
    assert answer(root, pid)[2]
    change(recipe(root, pid)[0], frozen)
    assert answer(root, pid) == UNKNOWN


def test_a_model_folder_in_a_project_without_the_photos_stays_unknown(older):
    root, pid, other, _ = older
    project = opened(root, other)
    shutil.copytree(recipe(root, pid)[0], Path(project["models_dir"]) / MODEL)
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
    assert answer(root, pid)[2] and answer(root, other) == UNKNOWN
