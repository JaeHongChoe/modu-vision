"""An evaluation counts only for the photos it measured: each one is compared with the record of the training before
the first is given to the model. Every input here is made by a training that a person starts; only its engine ends at
once, so the list of the model is there and nothing was trained."""
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import detection, inspection_region, model_manifests, prelabel, routes, segmentation, store
from backend.api.v2 import training_options
from backend.api.v2.training_options import available
from backend.api.v2.errors import ApiV2Error
from backend.engine import patch_runtime, patchcore_runtime, segmentation_runtime
from backend.engine.getitune_detection import Detector
from backend.engine.getitune_runtime import Classifier
from backend.engine.training_files import MissingPicture
from backend.tests.test_api_v2 import create, imported, png, wait
from backend.tests.test_api_v2_patchcore import upload
from backend.tests.test_api_v2_segmentation import sample
from backend.tests.test_masked_frozen_photos_2026_12_25 import PHOTO, one_pixel, saved, turned
from backend.tests.test_evaluation_by_the_frozen_photos_2026_12_25 import one_byte, replaced
from backend.tests.test_model_identity_after_a_move_2026_12_24 import opened
from backend.tests.test_training_after_a_move_2026_12_25 import stopping_engine

REGIONS = ("no region", "a masked region")


def lying(data):
    """The same picture as a camera that lies on its side stores it."""
    tag, out = Image.Exif(), io.BytesIO()
    tag[0x0112] = 3
    with Image.open(io.BytesIO(data)) as image:
        image.transpose(Image.Transpose.ROTATE_180).save(out, "PNG", exif=tag)
    return out.getvalue()


def photos_of(api, pid, task, folder):
    """Every second photo of a detection or a segmentation project lies on its side."""
    if task == "anomaly":
        return upload(api, pid, 6)
    if task in ("classification", "patch"):
        imported(api, pid, per_label=12)
        return save_good_label(api, f"/api/v2/projects/{pid}", "OK").raise_for_status()
    files = []
    for number in range(20):
        photo, *beside = sample(number)
        field, (name, data, *kind) = photo
        files += [(field, (name, lying(data), *kind))] if number % 2 else [photo, *beside]
    job = api.post(f"/api/v2/projects/{pid}/imports", files=files).json()["id"]
    assert wait(api, pid, job)["state"] == "done"
    with store.transaction(opened(folder, pid)) as state:   # a drawn defect cannot be imported beside a turned photo
        drawn = {int(photo["name"].split(".")[0]): photo for photo in state["photos"].values()}
        for number in range(1, 20, 2):
            given = {key: value for key, value in drawn[number - 1].items() if key in (
                "boxes", "reviewed", "maskPng", "maskClasses", "defectPixels", "labelmeShapes")}
            drawn[number].update(given)


def mask_the_right_edge(api, pid):
    """No drawn defect reaches it."""
    api.put(f"/api/v2/projects/{pid}/inspection-region", json=dict(
        expectedRevision=0, include=[dict(kind="rect", points=[[0, 0], [.9, 1]])], outside="mask",
        outsideReason="배경")).raise_for_status()


def splits_by_number(photos, assigned=None, *, masks=False, kept=None, groups=None):
    """Put both stored directions in validation on the first training, before any split has been frozen."""
    for pid, photo in photos:
        side = "val" if int(photo["name"].split(".")[0]) >= 15 else "train"
        photo["split"] = assigned[pid] if assigned else (kept or {}).get(photo["sha256"], side)


def stopping_engines(folder, patch):
    """The worker checks the classifier files in a separate process, before it calls the stand-in."""
    engine = stopping_engine(folder)
    for name in ("MODU_GETITUNE_PYTHON", "MODU_ANOMALY_PYTHON"):
        patch.setenv(name, str(engine))
    cache, torch = folder / "weights", folder / "torch"
    patch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(cache))
    patch.setenv("TORCH_HOME", str(torch))
    patch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    files = {"efficientnet_b0": cache, "efficientnet_b3": torch / "hub/checkpoints"}
    for model, directory in files.items():
        directory.mkdir(parents=True, exist_ok=True)
        (directory / training_options.CACHE_FILES[model]).write_bytes(b"stand-in")
    # Only the other model families need the server-side stand-in.
    patch.setattr(training_options, "available", lambda model: model not in files or available(model))


@pytest.fixture(scope="module")
def trainings(tmp_path_factory):
    """(task, region) -> the project and the id of its model, made once for all cases."""
    made, patch = {}, pytest.MonkeyPatch()

    def make(task, region):
        if (task, region) in made:
            return made[task, region]
        from backend.main import create_app

        folder = tmp_path_factory.mktemp(task)
        app = create_app(str(folder / "projects"))
        app.state.device_preference = "cpu"
        stopping_engines(folder, patch)
        if task == "anomaly":
            patch.setattr("backend.api.v2.task_availability.anomaly_installed", lambda: True)
        patch.setattr(detection, "assign_splits", splits_by_number)   # the masks of segmentation ask it as well
        with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
            pid = create(api, "평가 사진 확인", "classification" if task == "patch" else task)
            photos_of(api, pid, task, folder)
            if region != "no region":
                mask_the_right_edge(api, pid)
            chosen = dict(advanced=dict(model="patch_resnet18", patchSize=128, stride=64, epochs=1)) if task == "patch" \
                else dict(advanced=dict(model="efficientnet_b0")) if task == "classification" else {}
            started = api.post(f"/api/v2/projects/{pid}/training", json=dict(
                speed="fast", confirmations=["pretrained_required"], **chosen))
            assert started.status_code == 202, started.text
            job = started.json()["id"]
            ended = wait(api, pid, job)
            assert ended["state"] == "failed" and "종료 코드 3" in ended["error"], ended
        project = opened(folder, pid)
        if task == "anomaly":
            root = Path(project["models_dir"]) / job
            write_model(root, task, **json.loads((root / "patchcore-input.json").read_bytes()))
        made[task, region] = project, job
        return made[task, region]

    yield make
    patch.undo()


@contextmanager
def left_as_it_was(*paths):
    kept = [(path, path.read_bytes()) for path in paths]
    try:
        yield
    finally:
        for path, data in kept:
            path.unlink(missing_ok=True)
            path.write_bytes(data)


def photo_named(project, model, pid):
    entry = store.job_entry(project, model)
    photos = model_manifests.read(project, entry["manifestDigest"])["state"]["photos"]
    if pid in photos:
        return photos[pid]
    found, = (photo for photo in photos.values() if (store.photo_folder(photo), photo["file"]) == pid.parts[-2:])
    return found


def side(photo, project):
    with Image.open(model_manifests.object_path(project, photo["sha256"])) as image:
        return image.getexif().get(0x0112, 1)


def evaluated(project, model, reader, *, on_its_side):
    """The last photo the reader evaluates that was stored upright, or on its side: its file, its photo, its original."""
    root = Path(project["models_dir"]) / model
    for path, pid in reversed(reader.pictures(root)):
        photo = photo_named(project, model, pid or path)
        if (side(photo, project) != 1) == on_its_side:
            return path, photo, model_manifests.object_path(project, photo["sha256"])
    raise AssertionError("no such photo is evaluated")


class Calibration:
    """The pre-label calibration of a detection model."""
    task = "detection"

    @staticmethod
    def pictures(root):
        rows = json.loads((root / "getitune-input.json").read_text(encoding="utf-8"))["rows"]
        return [(Path(row[0]), row[3]) for row in rows if row[2] == "val"]

    @staticmethod
    def run(project, model, monkeypatch):
        rows, _, _ = prelabel.calibration_rows(project, SimpleNamespace(root=Path(project["models_dir"]) / model))
        return len(rows)


COPIED = {   # what is done to the file of a photo that stands in the input as a copy, and to its original -> the answer
    "one pixel changed": (lambda file, kept: saved(file, one_pixel), "photo"),
    "missing": (lambda file, kept: file.unlink(), "missing"),
    "another picture": (lambda file, kept: replaced(file, png(shade=9)), "photo"),
    "turned": (lambda file, kept: turned(file), "photo"),
    "in another mode": (lambda file, kept: saved(file, lambda im: im.convert("RGBA")), "photo"),
    "in another size": (lambda file, kept: saved(file, lambda im: im.resize((32, 32))), "photo"),
    "no picture": (lambda file, kept: replaced(file, b"no picture"), "photo"),
    "the original changed": (lambda file, kept: replaced(kept, png(shade=9)), "original"),
    "the original missing": (lambda file, kept: kept.unlink(), "original"),
    "the same pixels in other bytes": (lambda file, kept: saved(file, compress_level=1), None),
}
UNMASKED = {"the unmasked original": (lambda file, kept: replaced(file, kept.read_bytes()), "photo")}
LINKED = {   # the file of a photo that stands in the input as it is
    "one byte changed": (lambda file, kept: one_byte(file), "photo"),
    "missing": (lambda file, kept: file.unlink(), "missing"),
    "the same pixels in other bytes": (lambda file, kept: saved(file, compress_level=1), "photo"),
}


def refused(project, model, reader, monkeypatch, file, photo, what):
    """The sentence names the photo and what helps."""
    with pytest.raises(MissingPicture) as ended:
        reader.run(project, model, monkeypatch)
    said = str(ended.value)
    if what == "missing" and ended.value.code == "evaluation_input_missing":   # noticed before any file is opened
        assert file.name in said and "다시 학습하십시오" in said
        return
    what = "photo" if what == "missing" else what
    assert ended.value.code == "photo_integrity"
    assert ended.value.details == dict(evaluationPhoto=photo["name"], changed=what)
    assert photo["name"] in said and ("다시 학습하십시오" if what == "photo" else "재색인") in said


def check(trainings, monkeypatch, reader, region, on_its_side, change):
    project, model = trainings(reader.task, region)
    file, photo, kept = evaluated(project, model, reader, on_its_side=on_its_side)
    apply, what = change
    with left_as_it_was(file, kept):
        apply(file, kept)
        if what is None:
            assert reader.run(project, model, monkeypatch)
        else:
            refused(project, model, reader, monkeypatch, file, photo, what)
    assert reader.run(project, model, monkeypatch)


@pytest.mark.parametrize("region", REGIONS)
def test_the_calibration_reads_the_photos_that_are_as_they_were(trainings, monkeypatch, region):
    project, model = trainings("detection", region)
    folders = {path.parents[2].name.split("-")[0] for path, _ in Calibration.pictures(
        Path(project["models_dir"]) / model)}
    assert folders == {"region" if region != "no region" else "detection"}
    assert Calibration.run(project, model, monkeypatch)


@pytest.mark.parametrize("change", COPIED | UNMASKED)
@pytest.mark.parametrize("on_its_side", [False, True])
def test_the_calibration_under_a_masked_region(trainings, monkeypatch, on_its_side, change):
    check(trainings, monkeypatch, Calibration, "a masked region", on_its_side, (COPIED | UNMASKED)[change])


@pytest.mark.parametrize("change", LINKED)
def test_the_calibration_without_a_region(trainings, monkeypatch, change):
    check(trainings, monkeypatch, Calibration, "no region", False, LINKED[change])


@pytest.mark.parametrize("change", COPIED)
def test_the_calibration_of_photos_that_were_turned_upright(trainings, monkeypatch, change):
    check(trainings, monkeypatch, Calibration, "no region", True, COPIED[change])


# ---------------------------------------------------------------- the evaluations of the models

class Model:
    """Stands for a trained model: it answers every picture the same and keeps the shade of what it was given."""

    def __init__(self):
        self.seen = []

    def look(self, picture):
        if not isinstance(picture, Image.Image):
            with Image.open(picture) as image:
                return self.look(image)
        self.seen.append(picture.convert("RGB").getpixel((0, 0)))


def listed(root, splits):
    rows = json.loads((root / "getitune-input.json").read_text(encoding="utf-8"))["rows"]
    return [(Path(row[0]), row[3] if len(row) > 3 else None) for row in rows if row[2] in splits]


class DetectionEvaluation(Calibration):
    @staticmethod
    def run(project, model, monkeypatch, looked=None):
        looked = looked or Model()
        detector = Detector.__new__(Detector)
        detector.root, detector.project = Path(project["models_dir"]) / model, project
        detector.meta = dict(classes=["pit"], confidence=.5)
        detector.predict = lambda image: looked.look(image) or []
        return detector.evaluate()["totalPhotos"]


class SegmentationEvaluation:
    task = "segmentation"

    @staticmethod
    def pictures(root):
        return listed(root, ("val", "test"))

    @staticmethod
    def run(project, model, monkeypatch, looked=None, *, with_files=True):
        looked, root = looked or Model(), Path(project["models_dir"]) / model
        # Other users of the failed training supply their own model after opening the empty folder.
        if with_files and not (root / "model_meta.json").exists():
            write_model(root, "segmentation", classes=["background", "pit"])
        (root / "validation-only.json").write_text("[]", encoding="utf-8")
        monkeypatch.setattr(segmentation_runtime, "Segmenter", lambda _: SimpleNamespace(run=lambda image: looked.look(
            image) or (np.zeros((96, 96), np.uint8), np.ones((96, 96), np.float32))))
        try:
            training_options.finish_evidence(project, root, "segmentation")
            return len(json.loads((root / "segmentation-results.json").read_text(encoding="utf-8")))
        except ApiV2Error:
            assert not (root / "segmentation-results.json").exists()
            raise
        finally:
            (root / "segmentation-results.json").unlink(missing_ok=True)


class AnomalyEvaluation:
    task = "anomaly"

    @staticmethod
    def source(root):
        given = json.loads((root / "patchcore-input.json").read_text(encoding="utf-8"))["paths"][0]
        return next(folder for folder in Path(given).parents if (folder / "photos.json").is_file())

    @classmethod
    def pictures(cls, root):
        source = cls.source(root)
        rows = json.loads((source / "photos.json").read_text(encoding="utf-8"))
        return [(source / row["file"], row["photoId"]) for row in rows if row["split"] != "train"]

    @classmethod
    def run(cls, project, model, monkeypatch, looked=None):
        looked, root = looked or Model(), Path(project["models_dir"]) / model
        (root / "validation-only.json").write_text("[]", encoding="utf-8")
        (root / "test-source.json").write_text(json.dumps(str(cls.source(root))), encoding="utf-8")
        monkeypatch.setattr(patchcore_runtime, "evaluate",
                            lambda root, picture, shapes: (looked.look(picture) or np.ones((8, 8)), []))
        try:
            training_options.finish_evidence(project, root, "anomaly")
            return len(json.loads((root / "anomaly-results.json").read_text(encoding="utf-8")))
        finally:
            (root / "anomaly-results.json").unlink(missing_ok=True)


class ClassificationEvaluation:
    task = "classification"

    @staticmethod
    def pictures(root):
        return listed(root, ("test",)) or listed(root, ("val",))

    @staticmethod
    def run(project, model, monkeypatch, looked=None):
        looked = looked or Model()
        classifier = Classifier.__new__(Classifier)
        classifier.root, classifier.metadata = Path(project["models_dir"]) / model, dict(classes=["NG", "OK"])
        classifier.predict = lambda image: looked.look(image) or ("OK", .9)
        source = store.job_entry(project, model)["frozenSource"]
        return len(classifier.evaluate(source, project_dir=project["project_dir"])["test_predictions"])


class ValidationScores(ClassificationEvaluation):
    """What the thresholds of a classification model are taken from, at the end of its training."""

    @staticmethod
    def pictures(root):
        return listed(root, ("val",))

    @staticmethod
    def run(project, model, monkeypatch, looked=None):
        looked, root = looked or Model(), Path(project["models_dir"]) / model
        classifier = Classifier.__new__(Classifier)
        classifier.root, classifier.predict = root, lambda image: looked.look(image) or ("OK", .9)
        classifier.save_validation_scores(json.loads((root / "getitune-input.json").read_text(encoding="utf-8"))["rows"])
        return len(json.loads((root / "validation_scores.json").read_text(encoding="utf-8")))


class PatchEvaluation:
    """The photos of a model with small patches, whose list names no photo ids in a classification project."""
    task = "patch"

    @staticmethod
    def pictures(root):
        return listed(root, ("val", "test"))

    @staticmethod
    def run(project, model, monkeypatch, looked=None):
        looked, root = looked or Model(), Path(project["models_dir"]) / model
        monkeypatch.setattr(patch_runtime, "load", lambda _: SimpleNamespace(predict=lambda picture: looked.look(
            picture) or dict(candidates=[], score=0., verdict="OK")))
        given = json.loads((root / "getitune-input.json").read_text(encoding="utf-8"))
        rows = [row for row in given["rows"] if row[2] != "train"]
        return len(patch_runtime.evaluate(root, given, rows))


EVALUATIONS = {
    "detection": DetectionEvaluation, "segmentation": SegmentationEvaluation, "anomaly": AnomalyEvaluation,
    "classification": ClassificationEvaluation, "validation scores": ValidationScores, "patches": PatchEvaluation}
AS_IT_IS = ("detection", "anomaly", "classification", "validation scores", "patches")   # without a region: no copy


@pytest.mark.parametrize("region", REGIONS)
@pytest.mark.parametrize("kind", EVALUATIONS)
def test_the_photos_that_are_as_they_were_are_evaluated(trainings, monkeypatch, kind, region):
    reader = EVALUATIONS[kind]
    project, model = trainings(reader.task, region)
    looked = Model()
    assert reader.run(project, model, monkeypatch, looked) == len(looked.seen) == len(
        reader.pictures(Path(project["models_dir"]) / model)) > 1


@pytest.mark.parametrize("change", COPIED | UNMASKED)
@pytest.mark.parametrize("kind", EVALUATIONS)
def test_an_evaluation_under_a_masked_region(trainings, monkeypatch, kind, change):
    check(trainings, monkeypatch, EVALUATIONS[kind], "a masked region", False, (COPIED | UNMASKED)[change])


@pytest.mark.parametrize("change", LINKED)
@pytest.mark.parametrize("kind", AS_IT_IS)
def test_an_evaluation_without_a_region(trainings, monkeypatch, kind, change):
    check(trainings, monkeypatch, EVALUATIONS[kind], "no region", False, LINKED[change])


@pytest.mark.parametrize("change", COPIED)
@pytest.mark.parametrize("kind,on_its_side", [("detection", True), ("segmentation", True), ("segmentation", False)])
def test_an_evaluation_of_photos_that_were_stored_upright(trainings, monkeypatch, kind, on_its_side, change):
    check(trainings, monkeypatch, EVALUATIONS[kind], "no region", on_its_side, COPIED[change])


@pytest.mark.parametrize("kind", EVALUATIONS)
def test_the_photo_that_is_refused_is_the_last_and_the_model_was_given_none(trainings, monkeypatch, kind):
    reader = EVALUATIONS[kind]
    project, model = trainings(reader.task, "no region")
    file, _ = reader.pictures(Path(project["models_dir"]) / model)[-1]
    looked = Model()
    with left_as_it_was(file):
        replaced(file, png(shade=9))
        with pytest.raises(MissingPicture):
            reader.run(project, model, monkeypatch, looked)
    assert looked.seen == []


def test_a_photo_that_was_refused_is_asked_first_the_next_time(trainings, monkeypatch):
    """A line asks for a missing evaluation with every photo it judges."""
    project, model = trainings("detection", "a masked region")
    file, photo, kept = evaluated(project, model, DetectionEvaluation, on_its_side=False)
    compared = []
    whole = model_manifests.frozen_difference
    monkeypatch.setattr(model_manifests, "frozen_difference",
                        lambda *args, **more: compared.append(args) or whole(*args, **more))
    with left_as_it_was(file, kept):
        saved(file, one_pixel)
        refused(project, model, DetectionEvaluation, monkeypatch, file, photo, "photo")
        assert compared
        compared.clear()
        refused(project, model, DetectionEvaluation, monkeypatch, file, photo, "photo")
        assert not compared
    assert DetectionEvaluation.run(project, model, monkeypatch) and compared


@pytest.mark.parametrize("region", REGIONS)
@pytest.mark.parametrize("first", ["calibration", "evaluation"])
@pytest.mark.parametrize("split", ["train", "val"])
def test_an_evaluation_is_refused_only_for_a_photo_it_evaluates(trainings, monkeypatch, split, first, region):
    """The calibration reads the training photos as well. The answer to neither depends on which was asked first."""
    project, model = trainings("detection", region)
    file, _ = listed(Path(project["models_dir"]) / model, (split,))[0]
    asked = [Calibration, DetectionEvaluation]
    with left_as_it_was(file):
        replaced(file, png(shade=9))
        for reader in (asked if first == "calibration" else asked[::-1]) * 2:
            if reader is DetectionEvaluation and split == "train":
                assert reader.run(project, model, monkeypatch)
                continue
            with pytest.raises(MissingPicture) as ended:
                reader.run(project, model, monkeypatch)
            assert ended.value.code == "photo_integrity"


@contextmanager
def as_if_trained(project, model):
    """The product opens the folder of a model only when its training ended well."""
    receipt = Path(project["models_dir"]) / model / "job_receipt.json"
    with left_as_it_was(receipt):
        receipt.write_text(json.dumps(dict(status="completed")), encoding="utf-8")
        yield


@pytest.mark.parametrize("kind", ["detection", "segmentation", "anomaly"])
def test_the_page_answers_with_the_name_of_the_photo(trainings, monkeypatch, kind):
    reader = EVALUATIONS[kind]
    project, model = trainings(reader.task, "no region")
    root = Path(project["models_dir"]) / model
    file, photo, _ = evaluated(project, model, reader, on_its_side=False)
    if kind == "detection":
        monkeypatch.setattr(Detector, "__init__", lambda self, project, _: self.__dict__.update(
            root=root, project=project, meta=dict(classes=["pit"], confidence=.5)))
        ask = lambda: routes._evaluate(None, project, model)   # noqa: E731
    else:
        reader.run(project, model, monkeypatch)
        ask = (lambda: segmentation.model_root(project, model)) if kind == "segmentation" else (
            lambda: routes._anomaly_data(project, model))
    with left_as_it_was(file), as_if_trained(project, model):
        replaced(file, png(shade=9))
        with pytest.raises(ApiV2Error) as answer:
            ask()
    assert (answer.value.status, answer.value.code) == (409, "photo_integrity")
    assert answer.value.details == dict(evaluationPhoto=photo["name"], changed="photo")


@pytest.mark.parametrize("kind", ["detection", "anomaly"])
def test_the_project_page_opens_beside_an_evaluation_that_is_refused(trainings, monkeypatch, kind):
    """The model has no evaluation, so nothing of it passes by itself; the photos and every other page stay in reach."""
    reader = EVALUATIONS[kind]
    project, model = trainings(reader.task, "no region")
    root = Path(project["models_dir"]) / model
    file, *_ = evaluated(project, model, reader, on_its_side=False)
    state = dict(store.read_state(project), review_threshold=.4)
    state["jobs"] = {model: dict(state["jobs"][model], last_state="done", validationOnly=False)}
    stored = root / "detection_evaluation.json"
    if kind == "detection":
        monkeypatch.setattr(Detector, "__init__", lambda self, project, _: self.__dict__.update(
            root=root, project=project, files=None, meta=dict(classes=["pit"], confidence=.5)))
        stored.write_text(json.dumps(dict(confidenceThreshold=.5)), encoding="utf-8")
    else:
        reader.run(project, model, monkeypatch)
    try:
        with left_as_it_was(file), as_if_trained(project, model):
            replaced(file, png(shade=9))
            roles = routes._roles(project, state)
    finally:
        stored.unlink(missing_ok=True)
    policy = roles.get("validationPolicy")
    assert policy is None if kind == "anomaly" else policy["reviewAllNormal"]


def test_an_inspection_goes_on_beside_an_evaluation_that_is_refused(trainings, monkeypatch):
    """Nothing shows how much the model misses, so a photo without a finding waits for a person; it is inspected."""
    reader = EVALUATIONS["detection"]
    project, model = trainings(reader.task, "no region")
    root = Path(project["models_dir"]) / model
    file, *_ = evaluated(project, model, reader, on_its_side=False)
    monkeypatch.setattr(Detector, "__init__", lambda self, project, _: self.__dict__.update(
        root=root, project=project, files=None, meta=dict(classes=["pit"], confidence=.5)))
    monkeypatch.setattr(Detector, "predict", lambda self, image, minimum_score: [])
    monkeypatch.setattr(Detector, "overflow_score", None)
    monkeypatch.setattr(routes, "_model", lambda *_, **__: {})
    with left_as_it_was(file), as_if_trained(project, model):
        replaced(file, png(shade=9))
        answer = routes._predict_model(None, project, model, png(), "part.png", runtime=Detector(project, model))
    assert (answer["verdict"], answer["reason"]) == ("REVIEW", "unverified_empty_detection")


@pytest.mark.parametrize("kind", ["detection", "segmentation", "anomaly", "classification"])
def test_a_model_from_before_the_manifests(trainings, monkeypatch, kind):
    """Its list may name digests: they are compared. Without any it is evaluated as before."""
    reader = EVALUATIONS[kind]
    project, model = trainings(reader.task, "no region")
    file, *_ = evaluated(project, model, reader, on_its_side=False)
    kept = store.job_entry(project, model)["manifestDigest"]
    with store.edit_job(project, model) as entry:
        entry["manifestDigest"] = None
    try:
        with left_as_it_was(file):
            replaced(file, png(shade=9) if kind != "segmentation" else resized(png(shade=9), file))
            if kind in ("detection", "anomaly"):
                with pytest.raises(MissingPicture):
                    reader.run(project, model, monkeypatch)
            else:
                assert reader.run(project, model, monkeypatch)
        assert reader.run(project, model, monkeypatch)
    finally:
        with store.edit_job(project, model) as entry:
            entry["manifestDigest"] = kept


def resized(data, like):
    out = io.BytesIO()
    with Image.open(like) as image, Image.open(io.BytesIO(data)) as other:
        other.resize(image.size).save(out, "PNG")
    return out.getvalue()


@pytest.mark.parametrize("change", ["missing", "one byte changed"])
def test_a_record_that_cannot_be_read_ends_it(trainings, monkeypatch, change):
    project, model = trainings("segmentation", "no region")
    path = model_manifests.directory(project, store.job_entry(project, model)["manifestDigest"]) / "manifest.json"
    with left_as_it_was(path):
        path.unlink() if change == "missing" else one_byte(path)
        with pytest.raises(MissingPicture, match="학습 입력 기록이 없거나 손상되어") as ended:
            SegmentationEvaluation.run(project, model, monkeypatch)
        assert ended.value.code == "manifest_integrity"


def test_segmentation_does_not_store_an_evaluation_without_model_files(trainings, monkeypatch):
    project, model = trainings("segmentation", "no region")
    root = Path(project["models_dir"]) / model
    files = [path for path in (root / "segmenter.onnx", root / "model_meta.json") if path.exists()]
    with left_as_it_was(*files):
        for path in files:
            path.unlink()
        with pytest.raises(ApiV2Error) as refused:
            SegmentationEvaluation.run(project, model, monkeypatch, with_files=False)
        assert (refused.value.status, refused.value.code) == (409, "evaluation_files_changed")


def test_a_new_evaluation_reads_the_original_of_the_photo(trainings, monkeypatch):
    """Scoring again and the comparison of models open the kept originals, not the input of the training."""
    project, model = trainings("detection", "no region")
    state = dict(store.read_state(project))
    asked = []
    monkeypatch.setattr("backend.engine.getitune_detection.Detector", lambda *_: SimpleNamespace(meta={}))
    monkeypatch.setattr(routes, "_predict", lambda *args, **kwargs: asked.append(args) or dict(
        verdict="NG", boxes=[], threshold=.5, truncated=False))
    training_options._score(None, project, [model], "val", state)
    assert asked
    asked.clear()
    pid = sorted(pid for pid, photo in state["photos"].items() if photo.get("split") == "val")[-1]
    kept = model_manifests.object_path(project, state["photos"][pid]["sha256"])
    with left_as_it_was(kept):
        replaced(kept, png(shade=9))
        with pytest.raises(ApiV2Error) as answer:
            training_options._score(None, project, [model], "val", state)
    assert answer.value.code == "photo_integrity" and answer.value.details["changed"] == "original" and not asked


PINNED = "a26a0e1efc24de10e9a59d16f3decda3c3495b02aadf32bfdaaefc713e926581"


def test_the_steps_of_an_upright_copy_are_pinned():
    """If this fails, the evaluation of every earlier segmentation model is refused: see the case of the masked steps."""
    painted = inspection_region.masked_photo(io.BytesIO(PHOTO))
    assert (painted.mode, painted.size) == ("RGB", (16, 24))
    assert hashlib.sha256(painted.tobytes()).hexdigest() == PINNED
