"""One rule: training, evaluation and inspection read a photo upright, for every task.

Each task sends the same photo, stored on its side with an orientation tag, through its own training input, evaluation
and inspection code. All three must hand the model the pixels a person sees.
"""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import threading
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import detection, model_manifests, ocr_family, ocr_learning, routes, segmentation, store
from backend.engine import (dense_patch, enhancement_runtime, enhancement_train, getitune_detection, getitune_runtime,
                            ocr_runtime, patch_runtime, patchcore_runtime, patchcore_tiles, segmentation_runtime)
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, project_of

ENGINE = Path(__file__).resolve().parents[1] / "engine"
PID = "p_" + "7" * 32
SIZE = 96, 48


def scene():
    """No turn and no mirror image of this picture is the picture itself."""
    pixels = np.zeros((SIZE[1], SIZE[0], 3), np.uint8)
    pixels[:24, :48], pixels[:24, 48:], pixels[24:, :48], pixels[24:, 48:] = (
        (250, 10, 10), (10, 250, 10), (10, 10, 250), (240, 240, 240))
    pixels[4:10, 6:30] = 0
    return pixels


def write(path, *, turned):
    """As a phone writes it: the pixels lie on their side and the tag says how to turn them."""
    image, exif = Image.fromarray(scene()), Image.Exif()
    if turned:
        image, exif[274] = image.transpose(Image.Transpose.ROTATE_90), 6
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", exif=exif)
    return path


@pytest.fixture
def photo(tmp_path):
    path = write(tmp_path / "phone" / "turned.png", turned=True)
    with Image.open(path) as image:
        assert image.size == SIZE[::-1] and image.getexif()[274] == 6
    return path


def same(**stages):
    """Every stage read exactly the picture a person sees."""
    for name, pixels in stages.items():
        assert pixels is not None, name
        np.testing.assert_array_equal(np.asarray(pixels), scene(), err_msg=name)


def project_with(app, api, task, photo, **facts):
    project = project_of(app, create(api, "방향 " + task, task))
    row = dict(file="turned.png", name="turned.png", label=None, split="val", revision=1, reviewed=True,
               width=SIZE[0], height=SIZE[1], sha256=store.sha256_file(photo), **facts)
    target = store.photo_path(project, row)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(photo.read_bytes())
    root = Path(project["models_dir"]) / JOB
    root.mkdir(parents=True)
    return project, row, root


# ---------------------------------------------------------------- whole-photo classification

def classifier_reads(photo, tmp_path, monkeypatch):
    """What the classifier is given by the evaluation, by the validation scores and by an inspection."""
    seen = []
    root = tmp_path / "models" / JOB
    root.mkdir(parents=True)
    (root / "getitune-input.json").write_text(json.dumps(dict(rows=[[str(photo), "OK", "val"]])))
    model = object.__new__(getitune_runtime.Classifier)
    model.root, model.metadata = root, dict(classes=["NG", "OK"])
    monkeypatch.setattr(getitune_runtime.Classifier, "predict",
                        lambda self, image: seen.append(np.asarray(image.convert("RGB"))) or ("OK", .9))
    model.evaluate(photo.parent, rows=[[str(photo), "OK", "test"]])
    model.save_validation_scores([[str(photo), "OK", "val"]])
    assert getitune_runtime.Classifier.scores_read_upright(root)
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_field_policy", lambda *a, **k: None)
    project = dict(id="p", task="classification", models_dir=str(tmp_path / "models"))
    routes._predict_model(None, project, JOB, photo.read_bytes(), "a.png",
                          policy_state=dict(normal_label="OK", labels=["OK", "NG"], photos={}), runtime=model)
    evaluation, scores, inspected = seen
    return dict(evaluation=evaluation, validation_scores=scores, inspection=inspected)


FAST = """
import json, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
from frozen_features import extract
np.save(sys.argv[2], extract(lambda batch: batch.flatten(1), json.loads(sys.argv[3]), "cpu"))
"""

LOADER = """
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, sys.argv[1])
import getitune_fit as worker
create = worker.create_engine
folder = Path(sys.argv[2])

class Read(Exception): pass

def capture(*args, **kwargs):
    engine = create(*args, **kwargs)
    def train(**_):
        for name in ("train", "val"):
            batches = list(getattr(engine.datamodule, name + "_dataloader")())
            images = [np.asarray(image) for batch in batches for image in batch.images]
            labels = [int(label) for batch in batches for label in np.concatenate([np.atleast_1d(np.asarray(l)) for l in batch.labels])]
            np.savez(folder / (name + ".npz"), images=np.stack(images), labels=labels)
        raise Read
    engine.train = train
    return engine

worker.create_engine = capture
try:
    worker.fit(folder / "input.json", folder / "work")
except Read:
    print("read")
"""


def run(python, *args):
    done = subprocess.run([python, "-c", *map(str, args)], capture_output=True, text=True, timeout=600,
                          env={**os.environ, "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "2"})
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout


@pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON"), reason="isolated engine required")
def test_fast_classifier_reads_the_same_pixels_everywhere(photo, tmp_path, monkeypatch):
    same(**classifier_reads(photo, tmp_path, monkeypatch))
    upright = write(tmp_path / "upright.png", turned=False)
    run(os.environ["MODU_ANOMALY_PYTHON"], FAST, ENGINE, tmp_path / "read.npy", json.dumps([str(photo), str(upright)]))
    turned, reference = np.load(tmp_path / "read.npy").reshape(2, 3, 256, 256)
    np.testing.assert_array_equal(turned, reference)
    resized = np.asarray(Image.fromarray(scene()).resize((256, 256), Image.Resampling.BILINEAR), np.float32) / 255
    expected = (resized - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])
    np.testing.assert_allclose(turned, expected.transpose(2, 0, 1), atol=1e-6)


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated engine required")
@pytest.mark.parametrize("model", ["efficientnet_b0", "efficientnet_b3"])
def test_light_and_precise_classifiers_read_the_same_pixels_everywhere(photo, tmp_path, monkeypatch, model):
    same(**classifier_reads(photo, tmp_path, monkeypatch))
    folder = tmp_path / "fit"
    (folder / "work").mkdir(parents=True)
    # The same picture twice under two names of the product's classes: once on its side, once stored upright.
    upright = write(tmp_path / "upright" / "photo.png", turned=False)
    rows = [[str(path), label, split] for split in ("train", "val") for path, label in ((photo, "A"), (upright, "B"))]
    (folder / "input.json").write_text(json.dumps(dict(
        classes=["A", "B"], rows=rows, model=model, batch=2, epochs=1, pretrained=False, device="cpu", input_size=96,
        advanced=dict(augmentation="none", inputSize=96))))
    assert "read" in run(os.environ["MODU_GETITUNE_PYTHON"], LOADER, ENGINE, folder)
    for split in ("train", "val"):
        with np.load(folder / (split + ".npz")) as read:
            by_label = {int(label): image for label, image in zip(read["labels"], read["images"], strict=True)}
        assert set(by_label) == {0, 1}, split
        np.testing.assert_array_equal(by_label[0], by_label[1], err_msg=split)
        picture = by_label[0].astype(np.float32)
        picture = picture * (255 if picture.max() <= 1 else 1)
        # Away from the resized edges each quarter keeps its own colour, so this is the upright picture itself.
        quarters = [picture[:, y, x] for y, x in ((36, 12), (24, 72), (72, 24), (72, 72))]
        np.testing.assert_allclose(quarters, [scene()[y, x] for y, x in ((18, 12), (12, 72), (36, 24), (36, 72))],
                                   atol=2, err_msg=split)


def test_the_earlier_classification_engine_reads_upright_too(photo, tmp_path):
    from backend.engine.dataset_loaders import ClassificationDataset, _read_image_rgb

    for name, turned in (("OK", True), ("NG", False)):
        write(tmp_path / "set" / name / "a.png", turned=turned)
    data = ClassificationDataset(tmp_path / "set", split=None, image_size=(48, 96))
    (first, a), (second, b) = data[0], data[1]
    assert a != b
    np.testing.assert_array_equal(np.asarray(first), np.asarray(second))
    # Its evaluation asks for the upright picture; readers with their own coordinates keep the stored pixels.
    same(evaluation=_read_image_rgb(photo, upright=True))
    assert _read_image_rgb(photo).shape[:2] == SIZE


# ---------------------------------------------------------------- position detection

def test_position_detection_reads_the_same_pixels_everywhere(server, photo, monkeypatch):  # noqa: F811
    project, row, root = project_with(*server, "detection", photo,
                                      boxes=[dict(id="a", cls="pit", x=4, y=4, w=20, h=10)])
    pids = {split: "p_" + digit * 32 for split, digit in (("train", "1"), ("val", "2"))}
    state = dict(photos={pid: dict(row, boxes=[dict(row["boxes"][0])]) for pid in pids.values()}, labels=["pit"])
    source = detection.snapshot(project, state, {pid: split for split, pid in pids.items()})
    files = {split: next((source / "images" / split).iterdir()) for split in pids}
    opened = {}
    for split, path in files.items():
        with Image.open(path) as image:
            # No tag is left for a training library to apply a second time or to ignore.
            assert image.getexif().get(274, 1) == 1
            opened[split] = np.asarray(image.convert("RGB"))

    (root / "detector.onnx").touch()
    (root / "model_meta.json").write_text(json.dumps(dict(classes=["pit"])))
    (root / "getitune-input.json").write_text(json.dumps(dict(
        rows=[[str(files["val"]), [[4, 4, 24, 14, 0]], "val", pids["val"], "turned.png"]])))
    seen = []

    def predict(self, image, minimum_score=0):
        self.overflow_score = None
        seen.append(np.asarray(image.convert("RGB")))
        return [dict(cls="pit", x=4, y=4, w=20, h=10, confidence=.99)]

    monkeypatch.setattr(getitune_detection.Detector, "predict", predict)
    detector = getitune_detection.Detector(project, JOB)
    detector.evaluate(.5)
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    routes._predict_model(None, project, JOB, photo.read_bytes(), "a.png", policy_state=dict(review_threshold=.5),
                          runtime=detector)
    evaluation, inspected = seen
    same(training=opened["train"], evaluation=evaluation, inspection=inspected)


# ---------------------------------------------------------------- segmentation

def test_segmentation_reads_the_same_pixels_everywhere(server, photo, monkeypatch):  # noqa: F811
    mask = Image.new("L", SIZE)
    mask.paste(1, (6, 4, 30, 10))
    stream = io.BytesIO()
    mask.save(stream, "PNG")
    project, row, root = project_with(*server, "segmentation", photo, defectPixels=dict(pit=144), maskClasses=["pit"],
                                      maskPng=base64.b64encode(stream.getvalue()).decode())
    pids = {"p_" + "1" * 32: "train", "p_" + "2" * 32: "val"}
    source = segmentation.snapshot(project, dict(photos={pid: dict(row) for pid in pids}, labels=["pit"]), pids)
    recipe = segmentation.samples(source)
    with Image.open(next(r[0] for r in recipe["rows"] if r[2] == "train")) as image:
        assert image.getexif().get(274, 1) == 1
        training = np.asarray(image)

    seen = []

    class Reader:
        meta = dict(classes=["background", "pit"])

        def __init__(self, root):
            pass

        def run(self, image):
            seen.append(np.asarray(image.convert("RGB")))
            return np.zeros(SIZE[::-1], np.uint8), np.zeros(SIZE[::-1], np.float32)

    monkeypatch.setattr(segmentation_runtime, "Segmenter", Reader)
    (root / "segmenter.onnx").write_bytes(b"fixture")
    segmentation_runtime.evaluate(root, recipe, threading.Event())
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    monkeypatch.setattr(segmentation, "model_root", lambda *a: root)
    monkeypatch.setattr(segmentation, "results", lambda *a: dict(threshold=.5, passEvidence=None))
    monkeypatch.setattr(segmentation_runtime, "decision", lambda *a: ("OK", "REVIEW"))
    routes._predict_model(None, project, JOB, photo.read_bytes(), "a.png", policy_state={})
    evaluation, inspected = seen
    same(training=training, evaluation=evaluation, inspection=inspected)


# ---------------------------------------------------------------- anomaly, and learning from good photos only

def whole(tiles):
    """Undo the shared normalisation of a tile, and drop its padding."""
    (rect, tile), = tiles
    pixels = tile.transpose(1, 2, 0) * np.float32([.229, .224, .225]) + np.float32([.485, .456, .406])
    return np.rint(pixels * 255).astype(np.uint8)[:rect[3], :rect[2]]


@pytest.mark.parametrize("good_only", [False, True])
def test_anomaly_reads_the_same_pixels_everywhere(photo, tmp_path, monkeypatch, good_only):
    root = tmp_path / "models" / JOB
    root.mkdir(parents=True)
    size = 96
    (root / "patchcore-input.json").write_text(json.dumps(dict(paths=[str(photo)], tileSize=size, overlap=0)))
    seen = []

    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="tiles")]

        def run(self, _, feed):
            seen.append(whole([((0, 0, *SIZE, *SIZE), feed["tiles"][0])]))
            return [np.zeros((1, 1, size, size), np.float32)]

    monkeypatch.setattr(patchcore_runtime, "session", lambda root: Session())
    # Both trainers read their photos through this function; the anomalib recipes also pass their own random crops.
    for script in ("patchcore_fit.py", "anomalib_fit.py", "dino_neighbours.py"):
        source = (ENGINE / script).read_text(encoding="utf-8")
        assert "from patchcore_tiles import tiles" in source and "Image.open(" not in source, script
    training = whole(patchcore_tiles.tiles(photo, size, 0))
    patchcore_runtime.evaluate(root, photo)
    facts = dict(threshold=.5, reason="only_good_calibration" if good_only else None, autoOkOverride=None,
                 onlyGoodCalibration=good_only)
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_anomaly_data", lambda *a, **k: (root, [], facts))
    project = dict(id="p", task="anomaly", models_dir=str(tmp_path / "models"), project_dir=str(tmp_path))
    routes._predict_model(None, project, JOB, photo.read_bytes(), "a.png", policy_state={})
    evaluation, inspected = seen
    same(training=training, evaluation=evaluation, inspection=inspected)


# ---------------------------------------------------------------- character reading

def test_character_reading_reads_the_same_pixels_everywhere(server, photo, tmp_path, monkeypatch):  # noqa: F811
    box = [6, 4, 90, 40]
    # A reader project needs its weights installed to be created; only the reading code matters here.
    project, row, _ = project_with(*server, "anomaly", photo)
    project = dict(project, task="text_reading")
    digest = row["sha256"]
    model_manifests.preserve(project, row)
    recipe = dict(size=list(SIZE), regions=[dict(box=box, rule={})], automatic=False, provider="CPUExecutionProvider")
    accepted = [(digest, (dict(row), ["A1"]))]
    monkeypatch.setattr(ocr_learning, "accepted", lambda *a: accepted)
    monkeypatch.setattr(model_manifests, "model_state", lambda *a: {})
    crops = {}

    class Read(Exception):
        pass

    def crop_only(cmd, stop):
        raise AssertionError("the split guard stops this run first")

    # A single photo cannot fill every group, so training stops right after it has written its crops.
    monkeypatch.setattr(ocr_learning, "partition", lambda key: "train")
    monkeypatch.setattr(ocr_learning, "run_worker", crop_only)
    saved = Image.Image.save

    def keep(self, path, *args, **kwargs):
        crops["training"] = np.asarray(self)
        return saved(self, path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Image.Image, "save", keep)
        with pytest.raises(ocr_learning.ApiV2Error) as stopped:
            ocr_learning.train(project, JOB, SimpleNamespace(epochs=1), "job_ocr_next", dict(recipe), "python",
                               threading.Event())
    assert stopped.value.code == "insufficient_split"

    seen = []
    monkeypatch.setattr(ocr_runtime, "load", lambda *a: (None, None, "A1"))
    monkeypatch.setattr(ocr_runtime, "read_crop",
                        lambda crop, *a, **k: seen.append(np.array(crop)[:, :, ::-1]) or ("A1", [.99, .99]))
    monkeypatch.setattr(ocr_family, "read", lambda *a: dict(recipe))
    ocr_learning.score_current(project, JOB, JOB, {})
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    routes._predict_model(None, project, JOB, photo.read_bytes(), "a.png")
    crops["evaluation"], crops["inspection"] = seen
    x, y, right, bottom = box
    for stage in ("training", "evaluation", "inspection"):
        np.testing.assert_array_equal(crops[stage], scene()[y:bottom, x:right], err_msg=stage)


# ---------------------------------------------------------------- patch models and photo enhancement

@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
def test_patch_models_read_the_same_pixels_everywhere(photo, tmp_path, monkeypatch, task):
    root = tmp_path / "models" / JOB
    root.mkdir(parents=True)
    (root / "patch.onnx").touch()
    from backend.tests.model_fixture import description
    meta = description("patch", task=task, classes=["NG", "OK"], normalClasses=["OK"], patchSize=96,
                       stride=96, cellSize=8, threshold=.5)
    (root / "model_meta.json").write_text(json.dumps(meta))
    seen = []

    class Session:
        def run(self, _, feed):
            seen.append(whole([((0, 0, *SIZE, *SIZE), feed["tiles"][0])]))
            return [np.zeros((1, 1, 12, 12), np.float32)]

    monkeypatch.setattr(patch_runtime.Runtime, "session", Session())
    truth = Image.new("L", SIZE)
    truth.save(tmp_path / "truth.png")
    target = {"classification": "OK", "detection": [], "segmentation": str(tmp_path / "truth.png")}[task]
    patch_runtime.evaluate(root, dict(task=task, normal_classes=["OK"]), [[str(photo), target, "val", PID, "turned.png"]])
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    project = dict(id="p", task=task, models_dir=str(tmp_path / "models"), project_dir=str(tmp_path))
    routes._predict_model(None, project, JOB, photo.read_bytes(), "a.png", policy_state=dict(photos={}, normal_label="OK", labels=["OK", "NG"]))
    evaluation, inspected = seen
    assert "rgb = photo(path)" in (ENGINE / "dense_patch_fit.py").read_text(encoding="utf-8")
    same(training=dense_patch.photo(photo), evaluation=evaluation, inspection=inspected)


def test_photo_enhancement_reads_the_same_pixels_everywhere(photo, monkeypatch):
    seen = []
    monkeypatch.setattr(enhancement_runtime.enhancement_portable, "apply",
                        lambda rgb, *a: seen.append(np.asarray(rgb)) or np.asarray(rgb))
    processor = enhancement_runtime.Processor(dict(method="clahe", scale=1))
    with Image.open(photo) as image:
        same(training=enhancement_train.load_rgb(photo), result=processor(image), inspection=seen[0])
