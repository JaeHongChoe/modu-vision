"""A segmentation training on photos that did not change since a move of the server reads the present project folder."""
import json
import os
from pathlib import Path
import shutil
import stat
import sys
from threading import Event

from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import segmentation, store
from backend.engine import getitune_adapter
from backend.engine.segmentation_geometry import MissingInput, read_samples
from backend.tests.test_api_v2 import create, wait
from backend.tests.test_api_v2_segmentation import sample
from backend.tests.test_model_identity_after_a_move_2026_12_24 import FORMS, moved, opened

ENGINE = Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file()
WRITTEN = ("today", "an earlier version")
OLD_FOLDER = ("gone", "with other pictures")


def reviewed(api, photos=20):
    pid = create(api, "이전 뒤 학습", "segmentation")
    job = api.post(f"/api/v2/projects/{pid}/imports", files=[f for n in range(photos) for f in sample(n)]).json()["id"]
    assert wait(api, pid, job)["state"] == "done"
    return pid


def inputs(root):
    return sorted((root / "projects").glob("*/v2/model-input-segmentation-*"))


def as_earlier(folder):
    """The rows as earlier versions wrote them: the full path of the place where the input was made."""
    path = folder / "samples.json"
    samples = json.loads(path.read_text(encoding="utf-8"))
    samples["rows"] = [[str(folder / image), str(folder / mask), *rest] for image, mask, *rest in samples["rows"]]
    path.write_text(json.dumps(samples), encoding="utf-8")


def put_other_pictures(root):
    """Another server's data at the old place: the same names, nothing that can be read as a picture."""
    shutil.copytree(root.parent / "taken away", root)
    for folder in inputs(root):
        for path in folder.glob("*.png"):
            path.write_bytes(b"another server's file")


def stopping_engine(folder):
    """An engine that is started and ends: what it was given stays in the model's getitune-input.json."""
    path = folder / "engine.py"
    path.write_text(f"#!{sys.executable}\nraise SystemExit(3)\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture
def server_folder(tmp_path):
    from backend.main import create_app

    root = tmp_path / "server"
    app = create_app(str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = reviewed(api)
    return root, pid


def snapshot(root, pid):
    project = opened(root, pid)
    with store.transaction(project) as state:
        return segmentation.snapshot(project, state)


@pytest.mark.parametrize("old_folder", OLD_FOLDER)
@pytest.mark.parametrize("written", WRITTEN)
@pytest.mark.parametrize("form", FORMS)
def test_the_engine_is_given_the_files_of_the_present_folder(server_folder, monkeypatch, form, written, old_folder):
    root, pid = server_folder
    first = snapshot(root, pid)
    assert str(root) not in (first / "samples.json").read_text(encoding="utf-8")
    if written != "today":
        as_earlier(first)
        assert str(root) in (first / "samples.json").read_text(encoding="utf-8")
    left = (first / "samples.json").read_bytes()
    before = read_samples(first)

    target = root.parent / "moved"
    moved(root, target, form)
    if old_folder != "gone":
        put_other_pictures(root)
    source = snapshot(target, pid)
    assert source.name == first.name and source.is_relative_to(target)
    assert (source / "samples.json").read_bytes() == left  # nothing is written into it

    monkeypatch.setenv("MODU_GETITUNE_PYTHON", str(stopping_engine(root.parent)))
    model = target / "job_after"
    spec = dict(task="segmentation", dataset_path=str(source), device="cpu", preset="fast", output_dir=str(model),
                config_overrides=dict(engine="getitune", epochs=1, batch_size=2, getitune_device="cpu"))
    callback = type("Callback", (), {"__getattr__": lambda self, name: lambda *a, **k: None})()
    model.mkdir()
    with pytest.raises(RuntimeError, match="종료 코드 3"):
        getitune_adapter.train(spec, callback, Event())
    recipe = json.loads((model / "getitune-input.json").read_text(encoding="utf-8"))
    assert len(recipe["rows"]) == len(before["rows"]) == 20
    for given, was in zip(recipe["rows"], before["rows"], strict=True):
        assert [Path(p).parent for p in given[:2]] == [source, source] and given[2:] == was[2:]
        assert [Path(p).name for p in given[:2]] == [Path(p).name for p in was[:2]]


@pytest.mark.parametrize("change", ["removed", "a link to another place"])
@pytest.mark.parametrize("which", ["the photo", "the drawn defects"])
def test_a_file_that_is_not_in_the_folder_ends_the_training_before_it_starts(tmp_path, monkeypatch, which, change):
    from backend.main import create_app

    app = create_app(str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", str(stopping_engine(tmp_path)))

    def ended():
        started = api.post(f"/api/v2/projects/{pid}/training", json=dict(
            speed="fast", confirmations=["pretrained_required"]))
        assert started.status_code == 202, started.text
        return wait(api, pid, started.json()["id"])

    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = reviewed(api)
        ended()  # the engine of this test ends at once: what is left is the input
        source, = inputs(tmp_path)
        models = Path(opened(tmp_path, pid)["models_dir"])
        given = set(models.glob("*/getitune-input.json"))
        name = json.loads((source / "samples.json").read_text(encoding="utf-8"))["rows"][0][which != "the photo"]
        elsewhere = tmp_path / name
        shutil.move(source / name, elsewhere)
        if change != "removed":
            (source / name).symlink_to(elsewhere)
        with pytest.raises(MissingInput, match=name):
            read_samples(source)
        job = ended()
        assert job["state"] == "failed" and name in job["error"] and "시작하지 않았습니다" in job["error"], job
        assert set(models.glob("*/getitune-input.json")) == given


@pytest.mark.skipif(not ENGINE, reason="isolated CPU engine required")
@pytest.mark.parametrize("old_folder", OLD_FOLDER)
def test_a_training_after_the_move_finishes_on_the_photos_of_the_present_folder(tmp_path, old_folder):
    from backend.tests.test_getitune_journey import live_daemon

    source, target = tmp_path / "server", tmp_path / "moved"
    source.mkdir()

    def train(api, pid):
        started = api.post(f"/api/v2/projects/{pid}/training", json=dict(
            speed="fast", confirmations=["pretrained_required"]))
        assert started.status_code == 202, started.text
        done = wait(api, pid, started.json()["id"], timeout=600, while_moving=True)
        assert done["state"] == "done", done
        return done["modelId"]

    with live_daemon(source) as start:
        api, _ = start()
        pid = reviewed(api)
        first = train(api, pid)
    made, = inputs(source)
    as_earlier(made)
    (source / "data").rename(source / "state")
    moved(source, target, "today")
    if old_folder != "gone":
        put_other_pictures(source)
    (target / "state").rename(target / "data")
    with live_daemon(target) as start:
        api, _ = start()
        second = train(api, pid)
        results = api.get(f"/api/v2/projects/{pid}/models/{second}/results").json()
    assert second != first and len(results["photos"]) > 0
    used, = inputs(target)
    assert used.name == made.name  # the photos did not change: the input of before is used again
    rows = json.loads((Path(opened(target, pid)["models_dir"]) / second / "getitune-input.json").read_bytes())["rows"]
    assert {Path(p).parent for row in rows for p in row[:2]} == {used}
