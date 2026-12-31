"""An evaluation of a model that was trained before a move of the server reads the pictures of the present project.

The list of a model's training files (``getitune-input.json``) keeps the full paths it was written with."""
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import image_cache, label_queue, patch_family, prelabel, store, training_options
from backend.api.v2.errors import ApiV2Error
from backend.engine import patch_runtime, segmentation_runtime
from backend.engine.getitune_detection import Detector
from backend.engine.getitune_runtime import Classifier
from backend.engine.training_files import MissingPicture, present, recipe
from backend.tests.test_api_v2 import create, wait
from backend.tests.test_model_identity_after_a_move_2026_12_24 import ENGINES, _photos, moved, opened
from backend.tests.training_end import require_done

MODEL = "job_before_the_move"
OLD_FOLDER = ("gone", "with other pictures")
SPLITS = ("train", "val", "test")


def picture(path, value, mode="RGB"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, (8, 8), (value,) * 3 if mode == "RGB" else value).save(path)
    return str(path)


def project_at(folder, task):
    return dict(id="p", task=task, project_dir=str(folder), models_dir=str(folder / "models"))


def shade(image):
    return image.convert("RGB").getpixel((0, 0))[0]


# One entry for each reader: what it is given (folder, shade, split -> row), and the shades of what it opens.

def detection_row(folder, n, split):
    return [picture(folder / f"v2/family-inputs/detection-x/images/{split}/p_{n}.png", n), [], split, f"p_{n}", "a.png"]


def evaluate_boxes(project, monkeypatch):
    seen = []
    model = Detector.__new__(Detector)
    model.root, model.project = Path(project["models_dir"]) / MODEL, project
    model.meta = dict(classes=["a"], confidence=.5)
    model.predict = lambda image: seen.append(shade(image)) or []
    return lambda: model.evaluate(), seen


def calibrate(project, monkeypatch):
    seen = []

    def run():
        rows, _, _ = prelabel.calibration_rows(project, SimpleNamespace(root=Path(project["models_dir"]) / MODEL))
        for path, *_ in rows:
            with Image.open(path) as image:
                seen.append(shade(image))

    return run, seen


def segmentation_row(folder, n, split):
    place = folder / "v2/model-input-segmentation-x"
    return [picture(place / f"p_{n}.png", n), picture(place / f"p_{n}-mask.png", 0, "L"), split, f"p_{n}", "a.png"]


def finish_segmentation(project, monkeypatch):
    seen, root = [], Path(project["models_dir"]) / MODEL
    (root / "segmenter.onnx").write_bytes(b"fixture")
    (root / "validation-only.json").write_text("[]", encoding="utf-8")
    monkeypatch.setattr(image_cache, "save_mask", lambda *_: "0" * 64)
    monkeypatch.setattr(segmentation_runtime, "Segmenter", lambda _: SimpleNamespace(run=lambda image: seen.append(
        shade(image)) or (np.zeros((8, 8), np.uint8), np.ones((8, 8), np.float32))))
    return lambda: training_options.finish_evidence(project, root, "segmentation"), seen


def patch_row(folder, n, split):
    return [picture(folder / f"v2/manifests/{'0' * 64}/photos/OK/{n}.png", n), "OK", split]


class Read(Exception):
    pass


def patch_results(project, monkeypatch):
    seen, root = [], Path(project["models_dir"]) / MODEL
    (root / "patch-results.json").write_text("[]", encoding="utf-8")
    (root / "model_meta.json").write_text("{}", encoding="utf-8")
    job = dict(manifestDigest="d", validationOnly=True, splitDigest="s", splitCounts=dict(test=1))
    monkeypatch.setattr(patch_family.model_manifests, "model_state", lambda *_: dict(jobs={MODEL: job}, photos={}))
    monkeypatch.setattr(training_options, "split_digest", lambda _: "s")

    def evaluate(root, recipe, rows):
        for row in rows:
            with Image.open(row[0]) as image:
                seen.append(shade(image))
        raise Read

    def run():
        try:
            patch_family.results(project, MODEL)
        except Read:
            pass

    monkeypatch.setattr(patch_runtime, "evaluate", evaluate)
    return run, seen


def evaluate_classes(project, monkeypatch):
    seen = []
    model = Classifier.__new__(Classifier)
    model.root, model.metadata = Path(project["models_dir"]) / MODEL, dict(classes=["OK"])
    model.predict = lambda image: seen.append(shade(image)) or ("OK", .9)
    source = Path(project["project_dir"]) / "v2/manifests" / ("0" * 64) / "photos"
    return lambda: model.evaluate(source, project_dir=project["project_dir"]), seen


READERS = {   # task, row, reader, the splits it opens
    "detection evaluation": ("detection", detection_row, evaluate_boxes, ("val",)),
    "pre-label calibration": ("detection", detection_row, calibrate, ("val",)),
    "segmentation evaluation": ("segmentation", segmentation_row, finish_segmentation, ("val", "test")),
    "patch evaluation": ("classification", patch_row, patch_results, ("test",)),
    "classification evaluation": ("classification", patch_row, evaluate_classes, ("test",)),
}


@pytest.fixture(params=READERS)
def trained(request, tmp_path, monkeypatch):
    """A project with a trained model, and the reader. ``shades``: what each split shows."""
    task, row, reader, splits = READERS[request.param]
    folder = tmp_path / "server" / "project"
    rows = [row(folder, 10 * (n + 1), split) for n, split in enumerate(SPLITS)]
    given = dict(task=task, rows=rows, classes=["background", "a"], normal_classes=["OK"])
    if task == "detection":
        given.update(snapshotDigests={r[0]: store.sha256_file(Path(r[0])) for r in rows},
                     orientedLabels={r[0]: [] for r in rows})
    root = folder / "models" / MODEL
    root.mkdir(parents=True)
    (root / "getitune-input.json").write_text(json.dumps(given), encoding="utf-8")
    expected = [10 * (SPLITS.index(split) + 1) for split in splits]
    return SimpleNamespace(folder=folder, rows=rows, expected=expected, task=task,
                           ask=lambda place: reader(project_at(place, task), monkeypatch),
                           needed=[r[0] for r in rows if r[2] in splits])


def move(trained, tmp_path, old_folder):
    target = tmp_path / "another place" / "project"
    shutil.copytree(trained.folder, target)
    if old_folder == "gone":
        shutil.rmtree(trained.folder)
    else:
        for path in trained.folder.rglob("*.png"):
            picture(path, 200, "L" if "mask" in path.name else "RGB")
    return target


def test_before_a_move(trained):
    run, seen = trained.ask(trained.folder)
    run()
    assert seen == trained.expected


@pytest.mark.parametrize("old_folder", OLD_FOLDER)
def test_after_a_move_the_pictures_of_the_present_project_are_read(trained, tmp_path, old_folder):
    target = move(trained, tmp_path, old_folder)
    left = (target / "models" / MODEL / "getitune-input.json").read_bytes()
    run, seen = trained.ask(target)
    run()
    assert seen == trained.expected
    assert (target / "models" / MODEL / "getitune-input.json").read_bytes() == left


@pytest.mark.parametrize("change", ["missing", "a link that leads out of the project"])
@pytest.mark.parametrize("old_folder", OLD_FOLDER)
def test_a_picture_that_is_not_there_ends_it_before_it_starts(trained, tmp_path, old_folder, change):
    target = move(trained, tmp_path, old_folder)
    name = trained.needed[-1]
    lost = target / Path(name).relative_to(trained.folder)
    lost.rename(tmp_path / "elsewhere.png")
    if change != "missing":
        lost.symlink_to(tmp_path / "elsewhere.png")
    run, seen = trained.ask(target)
    with pytest.raises((MissingPicture, ApiV2Error), match=lost.name) as refused:
        run()
    assert "평가를 시작하지 않았습니다" in str(refused.value) and seen == []


def test_the_reference_photos_of_an_older_model_are_found_again(tmp_path):
    """From before the frozen manifests: the list names the photos of the project itself."""
    here, before = tmp_path / "project", "/another/server/project"
    (here / "models" / MODEL).mkdir(parents=True)
    rows = [[f"{before}/v2/photos/OK/1.png", "OK", "train"], [f"{before}/v2/photos/OK/2.png", "OK", "val"],
            [f"{before}/v2/other/OK/3.png", "OK", "train"], [str(here / "v2/photos/OK/4.png"), "OK", "train"]]
    (here / "models" / MODEL / "getitune-input.json").write_text(json.dumps(dict(rows=rows)), encoding="utf-8")
    model = label_queue.Model.__new__(label_queue.Model)
    model.project, model.task = project_at(here, "classification"), "classification"
    model.root = here / "models" / MODEL
    model.entry = dict(photos={f"OK/{n}.png": f"p_{n}" for n in range(1, 5)})
    assert model.reference_ids() == {"p_1", "p_4"}


@pytest.mark.parametrize("stored,behind", [
    ("/old/place/v2/family-inputs/a.png", "family-inputs/a.png"), ("/v2/a.png", "a.png"),
    ("/old/v2/kept/v2/a/b.png", "a/b.png"),   # the last one counts
    ("/old/place/family-inputs/a.png", None), ("/old/V2/a.png", None), ("v2/a.png", None), ("/old/place/v2", None),
    ("/old/place/v2/", None), ("/old/place/v2//a.png", None), ("/old/place/v2/x/../a.png", None),
    ("/old/place/v2/./a.png", None), ("/old/place/v2/a/", None), ("C:\\place\\v2\\a.png", None), ("", None)])
def test_what_stands_behind_the_data_folder(tmp_path, stored, behind):
    assert present(tmp_path, stored) == (tmp_path / "v2" / behind if behind else None)


def test_what_is_kept_beside_a_file_stays_with_it(tmp_path):
    here = [picture(tmp_path / "v2/in" / f"{n}.png", n) for n in (1, 2)]
    old = ["/old/v2/in/1.png", "/old/v2/in/2.png"]
    given = dict(task="detection", rows=[[old[0], [], "val"], [old[1], [], "train"]], classes=["a"],
                 snapshotDigests=dict(zip(old, "xy")), orientedLabels=dict(zip(old, ([1], [2]))))
    assert recipe(tmp_path, given, ("val",)) == dict(
        given, rows=[[here[0], [], "val"]], snapshotDigests={here[0]: "x"}, orientedLabels={here[0]: [1]})


# ---------------------------------------------------------------- models that were trained on the CPU, a real restore

MASKED = " with a masked region"
TRAINED = ("efficientnet_b0", "efficientnet_b0" + MASKED, "patch_resnet18", "detection", "segmentation")


def evaluated(project, model, task, kind):
    """A new evaluation of the model as the product makes it, without the times of this run."""
    root = Path(project["models_dir"]) / model
    if task == "detection":
        found = Detector(project, model).evaluate()
        rows, _, _ = prelabel.calibration_rows(project, SimpleNamespace(root=root))
        assert rows and all(path.is_relative_to(Path(project["project_dir"]).resolve()) for path, *_ in rows)
        return found["perClass"], found["validationScores"], [row[1:] for row in rows]
    if task == "segmentation":
        (root / "segmentation-results.json").unlink()
        (root / "validation-only.json").write_text("[]", encoding="utf-8")
        training_options.finish_evidence(project, root, task)
        rows = json.loads((root / "segmentation-results.json").read_text(encoding="utf-8"))
        return [{key: value for key, value in row.items() if key != "inferenceSeconds"} for row in rows]
    stored = json.loads((root / "getitune-input.json").read_text(encoding="utf-8"))
    if kind.startswith("patch"):
        rows = recipe(project["project_dir"], stored, ("val",))   # so few photos have no test split
        return [(row["name"], row["score"], row["verdict"]) for row in patch_runtime.evaluate(root, rows, rows["rows"])]
    source = store.job_entry(project, model)["frozenSource"]
    found = Classifier(root).evaluate(source, project_dir=project["project_dir"])
    return [(row["file_name"], row["predicted_class"], row["confidence"]) for row in found["test_predictions"]]


def mask_the_right_half(api, pid):
    api.put(f"/api/v2/projects/{pid}/inspection-region", json=dict(
        expectedRevision=0, include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask",
        outsideReason="배경")).raise_for_status()


@pytest.mark.parametrize("kind", [pytest.param(kind, marks=pytest.mark.skipif(
    not ENGINES[kind.removesuffix(MASKED)][1], reason="isolated CPU engine required")) for kind in TRAINED])
def test_a_trained_model_is_evaluated_the_same_after_a_restore(tmp_path, kind):
    from backend.tests.test_getitune_journey import live_daemon

    masked, kind = kind.endswith(MASKED), kind.removesuffix(MASKED)
    task = ENGINES[kind][0]
    source, target = tmp_path / "server", tmp_path / "moved"
    source.mkdir()
    chosen = dict(
        patch_resnet18=dict(model=kind, patchSize=128, stride=64, epochs=1),
        # All rounds: a detector from nothing scores 0 at first, and the default stops it before it has learned (R793).
        detection=dict(model="yolox_tiny", inputSize=320, batchSize=4, epochs=50, patience=50, seed=472,
                       learningRate=.001, augmentation="none")).get(kind, dict(model=kind))
    with live_daemon(source) as start:
        api, _ = start()
        pid = create(api, "이전할 모델", task)
        _photos(api, pid, task)
        if masked:
            mask_the_right_half(api, pid)
        started = api.post(f"/api/v2/projects/{pid}/training", json=dict(
            speed="fast", confirmations=["pretrained_required"], **(
                dict(advanced=chosen) if task != "segmentation" else {})))
        assert started.status_code == 202, started.text
        done = wait(api, pid, started.json()["id"], timeout=600, while_moving=True)
        require_done(done)
        model = done["modelId"]
    (source / "data").rename(source / "state")
    before = evaluated(opened(source, pid), model, task, kind)
    assert before
    page_too = task == "classification" and not kind.startswith("patch")
    if page_too:   # its page asks for a new evaluation then
        with store.edit_job(opened(source, pid), model) as entry:
            kept = entry.pop("evaluation")
            entry.pop("frozenResults", None)
    moved(source, target, "today")
    shutil.copytree(tmp_path / "taken away", source)
    for path in source.glob("projects/*/v2/**/*.png"):
        if path.is_file():
            path.unlink()   # not written over: a picture can be a second name of its original
            path.write_bytes(b"another server's file")
    assert evaluated(opened(target, pid), model, task, kind) == before
    if not page_too:
        return
    project = opened(target, pid)
    (target / "state").rename(target / "data")
    with live_daemon(target) as start:
        api, _ = start()
        results = f"/api/v2/projects/{pid}/models/{model}/results"
        page = api.get(results)
        assert page.status_code == 200, page.text
        with store.edit_job(project, model) as entry:
            assert dict(entry.pop("evaluation"), evaluatedAt=None) == dict(kept, evaluatedAt=None)
            del entry["frozenResults"]
        # One byte of one evaluated photo, of a masked one a pixel: refused, and nothing is stored.
        name = kept["predictionRows"][0]["name"]
        path, = Path(store.job_entry(project, model)["frozenSource"]).rglob(name)
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        with Image.open(path) as image:
            assert (image.getpixel((60, 30)) == (128, 128, 128)) == masked
            image.putpixel((9, 9), (1, 2, 3))
        path.unlink()
        if masked:
            image.save(path, "PNG")
        else:
            path.write_bytes(bytes(data))
        page = api.get(results)
        assert page.status_code == 409, page.text
        assert page.json()["code"] == "photo_integrity" and name in page.json()["message"]
        assert "evaluation" not in store.job_entry(project, model)
