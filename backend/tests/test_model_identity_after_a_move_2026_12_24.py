"""A server that is moved to another data folder keeps judging with its operating model: a restore changes no file that
belongs to the identity of a model, records no identity of its own, and hides no change that was there before."""
import json
import os
from pathlib import Path
import shutil
import tarfile

import pytest
from fastapi.testclient import TestClient

from backend import team_restore
from backend.tests.test_api_v2 import save_good_label
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import model_binding, store
from backend.engine import model_files
from backend.tests.learnable_photos import imported_learnable
from backend.tests.test_api_v2 import create, imported, png, train, wait, wait_for_model_timings
from backend.tests.test_getitune_journey import unlearned_is_kept  # noqa: F401  (fixture)
from backend.tests.training_end import require_done

FORMS = ("today", "older")
PLACES = ("another folder", "the same folder")


def moved(source, target, form, *, acknowledged=False):
    """Back up ``source`` in one of the two forms, take it away, and restore the archive to ``target``."""
    archive = source.parent / f"{form}.tar.gz"
    if form == "today":
        team_restore.backup(source, archive)
    else:
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(source, arcname=".")
    source.rename(source.parent / "taken away")
    team_restore.restore(target, archive, acknowledged=acknowledged)


def opened(root, pid):
    folder, = (root / "projects").glob(f"*-{pid}")
    return _load_project_unfenced(folder)


def recorded(project):
    return store.metadata(project)[0].get(model_binding.KEY)


@pytest.fixture(scope="module")
def installation(tmp_path_factory):
    """A server with one model of the earlier classification format, as the relocation rehearsal trains it."""
    from backend.main import create_app

    root = tmp_path_factory.mktemp("installation") / "server"
    app = create_app(str(root / "projects"))
    app.state.device_preference, app.state.v2_training_profile = "cpu", "smoke"
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, "자료 이전")
        imported(api, pid, per_label=6)
        model = train(api, pid)["modelId"]
        wait_for_model_timings()   # the measurement after a training still writes into this folder
    project = opened(root, pid)
    with store.transaction(project) as state:
        state["activeModelId"] = model
    # The bytes, not a copy of the folder: the records inside name this place.
    kept = root.parent / "kept.tar"
    with tarfile.open(kept, "w") as tar:
        tar.add(root, arcname=".")
    shutil.rmtree(root)
    return root, kept, pid, model


@pytest.fixture
def server_folder(installation):
    """The installation at the place it was made, fresh for each test."""
    root, kept, pid, model = installation
    for name in ("server", "taken away", "moved"):
        shutil.rmtree(root.parent / name, ignore_errors=True)
    for form in FORMS:
        (root.parent / f"{form}.tar.gz").unlink(missing_ok=True)
    root.mkdir()
    with tarfile.open(kept) as tar:
        tar.extractall(root, filter="data")
    return root, pid, model


def place_of(root, place):
    return root if place == "the same folder" else root.parent / "moved"


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("form", FORMS)
def test_a_moved_server_has_the_operating_model_it_had(server_folder, form, place):
    root, pid, model = server_folder
    project = opened(root, pid)
    before = model_binding.load(project, model)
    identity = recorded(project)
    assert identity["digest"] == before.digest and str(root) in (
        model_binding.folder(project, model) / "model_meta.json").read_text(encoding="utf-8")
    judged = dict(modelId=model, modelFingerprint=before.digest, designationRevision=0)
    assert model_binding.pass_stop(store.metadata(project)[0], judged, before.digest) is None

    target = place_of(root, place)
    moved(root, target, form)
    project = opened(target, pid)
    # Nothing is recorded again: the same record, its time and origin included, and the pass of before still names it.
    assert recorded(project) == identity
    assert model_binding.fingerprint(project, model) == before.digest
    assert model_binding.load(project, model).digests == before.digests
    assert not model_binding.stopped(project, model) and recorded(project) == identity
    assert model_binding.pass_stop(store.metadata(project)[0], judged, before.digest) is None
    # What does not belong to the identity still follows the server.
    receipt = json.loads((model_binding.folder(project, model) / "job_receipt.json").read_bytes())
    assert Path(receipt["output_dir"]) == model_binding.folder(project, model)


@pytest.mark.parametrize("noticed", [False, True], ids=["not noticed yet", "on hold already"])
@pytest.mark.parametrize("form", FORMS)
def test_a_file_changed_by_hand_before_the_backup_is_caught_after_the_restore(server_folder, form, noticed):
    root, pid, model = server_folder
    project = opened(root, pid)
    model_binding.load(project, model)
    path = model_binding.folder(project, model) / "model_meta.json"
    path.write_text(json.dumps(json.loads(path.read_bytes()), indent=1), encoding="utf-8")
    since = None
    if noticed:
        with pytest.raises(model_binding.Changed):
            model_binding.load(project, model)
        since = recorded(project)["changedAt"]

    target = place_of(root, "another folder")
    moved(root, target, form)
    project = opened(target, pid)
    assert recorded(project).get("changedAt") == since
    for _ in range(2):
        with pytest.raises(model_binding.Changed):
            model_binding.load(project, model)
    state = store.metadata(project)[0]
    assert model_binding.changed_at(state) and since in (None, model_binding.changed_at(state))


@pytest.mark.parametrize("form", FORMS)
def test_a_model_an_earlier_version_moved_is_taken_as_it_is(server_folder, form):
    """An earlier restore wrote the paths of its new folder into the settings, and nobody had recorded an identity."""
    root, pid, model = server_folder
    project = opened(root, pid)
    path = model_binding.folder(project, model) / "model_meta.json"
    path.write_bytes(path.read_bytes().replace(str(root).encode(), b"/srv/an-earlier-folder"))
    left = path.read_bytes()
    assert b"/srv/an-earlier-folder" in left and recorded(project) is None

    target = place_of(root, "another folder")
    moved(root, target, form)
    project = opened(target, pid)
    path = model_binding.folder(project, model) / "model_meta.json"
    assert path.read_bytes() == left and recorded(project) is None
    files = model_binding.load(project, model)
    assert (recorded(project)["digest"], recorded(project)["origin"]) == (files.digest, "first_use")
    assert not model_binding.stopped(project, model)


@pytest.mark.parametrize("form", FORMS)
def test_every_settings_file_of_every_kind_stays_as_it_is(server_folder, form):
    """Each name of the identity with a path of the data folder in it, also where no writer puts one today."""
    root, pid, _ = server_folder
    project = opened(root, pid)
    folder = model_binding.folder(project, "job_every_name")
    folder.mkdir()
    photo = str(Path(project["project_dir"]) / "v2/family-inputs/photo.png")
    for name in (*model_files.SETTINGS, "getitune-input.json"):
        (folder / name).write_text(json.dumps(dict(path=photo, paths=[photo], folder=str(root))), encoding="utf-8")
    (folder / "model.onnx").write_bytes(b"graph")
    # The same name in a folder below is no file of the model.
    (folder / "bound").mkdir()
    shutil.copy(folder / "model_meta.json", folder / "bound")
    before = model_files.read(folder)
    assert set(model_files.SETTINGS) <= set(before.digests)

    target = place_of(root, "another folder")
    moved(root, target, form)
    folder = model_binding.folder(opened(target, pid), "job_every_name")
    assert model_files.read(folder).digests == before.digests
    for name in ("getitune-input.json", "bound/model_meta.json"):
        assert json.loads((folder / name).read_bytes())["folder"] == str(target)


# ---------------------------------------------------------------- the kinds of the product, trained on the CPU

def _file(name):
    return Path(os.environ.get(name, "")).is_file()


ENGINES = {
    "efficientnet_b0": ("classification", _file("MODU_GETITUNE_PYTHON")),
    "frozen_resnet18": ("classification", _file("MODU_ANOMALY_PYTHON") and _file("MODU_ANOMALY_WEIGHTS")),
    "patch_resnet18": ("classification", _file("MODU_ANOMALY_PYTHON") and _file("MODU_ANOMALY_WEIGHTS")),
    "detection": ("detection", _file("MODU_GETITUNE_PYTHON")),
    "segmentation": ("segmentation", _file("MODU_GETITUNE_PYTHON")),
    "anomaly": ("anomaly", _file("MODU_ANOMALY_PYTHON") and _file("MODU_ANOMALY_WEIGHTS")),
}


def _photos(api, pid, task):
    from backend.tests.test_api_v2_patchcore import upload
    from backend.tests.test_api_v2_segmentation import sample

    base = f"/api/v2/projects/{pid}"
    if task == "classification":
        imported_learnable(api, pid, per_label=12)
        save_good_label(api, base, "OK").raise_for_status()
        return png()
    if task == "anomaly":
        return upload(api, pid, 6)[0][1][1]
    files = [item for number in range(20) for item in sample(number)]
    job = api.post(base + "/imports", files=files).json()["id"]
    assert wait(api, pid, job)["state"] == "done"
    return files[0][1][1]


def _answer(api, pid, model, photo):
    response = api.post(f"/api/v2/projects/{pid}/models/{model}/predict",
                        files={"file": ("new.png", photo, "image/png")})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("kind", [pytest.param(kind, marks=pytest.mark.skipif(
    not installed, reason="isolated CPU engine required")) for kind, (_, installed) in ENGINES.items()])
def test_a_trained_model_judges_the_same_after_the_move(unlearned_is_kept, tmp_path, kind):  # noqa: F811
    from backend.tests.test_getitune_journey import live_daemon

    task = ENGINES[kind][0]
    source, target = tmp_path / "server", tmp_path / "moved"
    source.mkdir()
    with live_daemon(source) as start:
        api, _ = start()
        pid = create(api, "이전할 모델", task)
        photo = _photos(api, pid, task)
        chosen = dict(patch_resnet18=dict(model=kind, patchSize=128, stride=64, epochs=1)).get(kind, dict(model=kind))
        body = dict(speed="fast", confirmations=["pretrained_required"], **(
            dict(advanced=chosen) if task == "classification" else {}))
        started = api.post(f"/api/v2/projects/{pid}/training", json=body)
        assert started.status_code == 202, started.text
        done = wait(api, pid, started.json()["id"], timeout=600, while_moving=True)
        require_done(done)
        model = done["modelId"]
        api.get(f"/api/v2/projects/{pid}/models/{model}/results").raise_for_status()
        first = _answer(api, pid, model, photo)
    # The test server keeps its records in ``data``; an installation, and so a restore, has them in ``state``.
    (source / "data").rename(source / "state")
    project = opened(source, pid)
    with store.transaction(project) as state:
        state["activeModelId"] = model
    before = model_binding.load(project, model)
    identity = recorded(project)
    shutil.copytree(source, tmp_path / "copy", symlinks=True)

    # The engine of these runs trains from nothing, so nobody approved a weight file for the model: the restore asks
    # before a start takes such a designation away. The question here is only what became of the files.
    asked = task in ("detection", "segmentation")
    moved(source, target, "today", acknowledged=asked)
    project = opened(target, pid)
    assert recorded(project) == identity and model_binding.load(project, model).digests == before.digests
    (target / "state").rename(target / "data")
    with live_daemon(target) as start:
        api, _ = start()
        second = _answer(api, pid, model, photo)
    same = [key for key in ("prediction", "confidence", "score", "boxes", "regions", "reviewReason") if key in first]
    assert same and {key: second.get(key) for key in same} == {key: first[key] for key in same}
    project = opened(target, pid)
    assert recorded(project) == identity and not model_binding.stopped(project, model)

    # The older form of a backup, from the same server at the same place.
    (tmp_path / "taken away").rename(tmp_path / "taken before")
    (tmp_path / "copy").rename(source)
    shutil.rmtree(target)
    moved(source, target, "older", acknowledged=asked)
    project = opened(target, pid)
    assert recorded(project) == identity and model_binding.load(project, model).digests == before.digests


def test_the_installation_waits_for_the_measurement_in_the_background(tmp_path_factory, monkeypatch):
    """Twelve cases ended in their preparation: the folder was packed and removed while the model was still measured."""
    import threading

    from backend.api.v2 import model_timing

    packing, measured, seen = threading.Event(), threading.Event(), []
    measure, add = model_timing.measure, tarfile.TarFile.add

    def slow(*args, **kwargs):
        packing.wait(2)  # long enough for a preparation that does not wait to begin with the packing
        try:
            return measure(*args, **kwargs)
        finally:
            measured.set()

    def pack(archive, name, *args, **kwargs):
        if Path(archive.name).name == "kept.tar":
            seen.append(measured.is_set())
            packing.set()
            wait_for_model_timings()  # the case itself leaves no measurement in a folder that goes
        return add(archive, name, *args, **kwargs)

    monkeypatch.setattr(model_timing, "measure", slow)
    monkeypatch.setattr(tarfile.TarFile, "add", pack)
    installation.__wrapped__(tmp_path_factory)
    assert seen and seen[0]
