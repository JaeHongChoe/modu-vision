"""A model sees the same picture at training, at evaluation and at inspection (evaluation review, findings 1 and 8).

The picture is the one a person sees on the screen: upright, with its orientation tag applied. Photos are drawn here.
``TABLE`` names, for every task family and every path that turns a stored photo or a request into the array a model is
given, the test that compares that array, or the reason why there is none.
"""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import (detection, duplicate_labels, evaluation_orientation as orientation, explanations,
                            inspection_region, model_manifests, ocr_family, ocr_learning, photo_format, region_geometry,
                            routes, segmentation, store)
from backend.engine import (dense_patch, enhancement_portable, enhancement_train, getitune_portable, ocr_runtime,
                            patch_inspection, patch_runtime, patchcore_runtime, patchcore_tiles, segmentation_geometry,
                            segmentation_runtime)
from backend.engine.getitune_detection import Detector
from backend.engine.getitune_runtime import Classifier
from backend.tests import test_evaluation_orientation_2026_12_22 as earlier
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of, stand_in
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared, rule, started  # noqa: F401
from backend.tests.test_team_server import login, team  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401

ENGINE = Path(__file__).resolve().parents[1] / "engine"
JOB = "job_orientation"
# How a camera that writes a tag lays the pixels down: turning them by the tag gives the upright picture back.
STORED = {3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_90, 8: Image.Transpose.ROTATE_270,
          5: Image.Transpose.TRANSPOSE}


def saved(pixels, tag=None, kind="PNG"):
    image, exif = Image.fromarray(pixels), Image.Exif()
    if tag:
        image, exif[274] = image.transpose(STORED[tag]), tag
    stream = io.BytesIO()
    image.save(stream, kind, exif=exif)
    return stream.getvalue()


def add(project, photos, name, data, label, split):
    photo = dict(file=name, name=name, label=label, split=split, sha256=model_manifests.digest_bytes(data))
    path = store.photo_path(project, photo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    photos[f"p_{len(photos):032x}"] = photo
    return photo


# ---------------------------------------------------------------- a classifier trained here

def part(rng, *, defect):
    """The class is where the bright band lies, so a picture turned upside down belongs to the other class."""
    pixels = rng.integers(30, 60, (96, 64, 3), dtype=np.uint8)
    pixels[slice(4, 28) if defect else slice(68, 92), 8:56] = rng.integers(190, 220, 3)
    return pixels


@pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON") or not os.getenv("MODU_ANOMALY_WEIGHTS"),
                    reason="Requires the admitted offline feature engine and weights")
def test_a_classifier_trained_on_tagged_photos_answers_the_same_at_evaluation_and_at_inspection(server, monkeypatch):  # noqa: F811
    project = project_of(server[0], create(server[1], "방향 정보가 있는 학습 사진"))
    rng, photos, originals = np.random.default_rng(5), {}, {}
    for index in range(24):
        defect, split = index % 2 == 0, "train" if index < 16 else "test"
        data = saved(part(rng, defect=defect), 3)
        label = "NG" if defect else "OK"
        photo = add(project, photos, f"{index}.png", data, label, split)
        originals[photo["file"]] = data
    digest = model_manifests.freeze(project, dict(photos=photos, labels=["NG", "OK"], normal_label="OK"), {})
    source = model_manifests.directory(project, digest) / "photos"
    rows = [[str(source / photo["label"] / photo["file"]), photo["label"], photo["split"]] for photo in photos.values()]
    root = Path(project["models_dir"]) / JOB
    root.mkdir(parents=True)
    recipe = root / "getitune-input.json"
    recipe.write_text(json.dumps(dict(rows=rows, classes=["NG", "OK"], normal_classes=["OK"], device="cpu",
                                      frozenBackbone="resnet18")), encoding="utf-8")
    subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", str(ENGINE / "frozen_classifier_fit.py"), str(recipe)],
                   check=True, timeout=600, env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
    model = Classifier(root)
    evaluated = {row["file_name"]: row["predicted_class"] for row in model.evaluate(source, project_dir=project["project_dir"])["test_predictions"]}
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_field_policy", lambda *a, **k: None)
    state = dict(normal_label="OK", labels=["OK", "NG"], photos={})
    inspected = {name: routes._predict_model(None, project, JOB, originals[name], name, policy_state=state,
                                             runtime=model)["prediction"] for name in evaluated}
    truth = {photo["file"]: photo["label"] for photo in photos.values() if photo["split"] == "test"}
    assert len(evaluated) == 8 and evaluated == truth, "the model learned the band"
    assert inspected == evaluated


# ---------------------------------------------------------------- the array each family is given on each path

SIZE = 96, 48
MEAN, STD = [.485, .456, .406], [.229, .224, .225]
TAGS = sorted(STORED)
PIDS = {"train": "p_" + "1" * 32, "val": "p_" + "2" * 32}
FAMILIES = ("fast classification", "fine-tuned classification", "detection", "segmentation", "anomaly",
            "patch classification", "patch detection", "patch segmentation", "text reading", "photo enhancement")
PATHS = ("staged training input", "stored evaluation", "one-photo prediction", "folder inspection", "watched folder",
         "line request", "package example", "explanation map")


def scene():
    """No turn and no mirror image of this picture is the picture itself."""
    pixels = np.zeros((SIZE[1], SIZE[0], 3), np.uint8)
    pixels[:24, :48], pixels[:24, 48:], pixels[24:, :48], pixels[24:, 48:] = (
        (250, 10, 10), (10, 250, 10), (10, 10, 250), (240, 240, 240))
    pixels[4:10, 6:30] = 0
    return pixels


class Given:
    """Stands where the network runs: keeps the picture it is given, before any answer."""

    def __init__(self):
        self.pictures = []

    def get_inputs(self):
        return [SimpleNamespace(name="input")]

    def run(self, _, feed):
        (tensor,) = feed.values()
        picture = tensor[0].transpose(1, 2, 0) * np.float32(STD) + np.float32(MEAN)
        self.keep(np.rint(picture * 255).astype(np.uint8)[:SIZE[1], :SIZE[0]])  # Without the padding of a tile.

    def keep(self, picture):
        self.pictures.append(np.array(picture))
        raise RuntimeError("only the input is looked at")

    def by(self, call):
        """What a call hands to the network. The answer is not needed, so its absence is no failure."""
        self.pictures.clear()
        stopped = None
        try:
            call()
        except Exception as exc:
            stopped = exc
        assert self.pictures, f"the call never reached the network: {stopped!r}"
        return self.pictures[0]


class Family:
    """One family with a stored model whose network is ``Given``. Everything around the network is the product's code."""

    def __init__(self, name, tmp, monkeypatch):
        self.name, self.given, self.patch = name, Given(), monkeypatch
        self.task = {"photo enhancement": "image_enhancement", "text reading": "text_reading"}.get(name, name.split()[-1])
        self.root = tmp / "project" / "models" / JOB
        self.root.mkdir(parents=True, exist_ok=True)
        self.project = dict(id="p", task=self.task, project_dir=str(tmp / "project"),
                            models_dir=str(self.root.parent))
        self.meta = dict(task=self.task, classes=["NG", "OK"], input_size=list(SIZE), mean=MEAN, std=STD)
        self.runtime = None
        monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
        if name.startswith("patch"):
            self.meta.update(engine="patch", normalClasses=["OK"], patchSize=96, stride=96, cellSize=8, threshold=.5)
            (self.root / "patch.onnx").touch()
            monkeypatch.setattr(patch_runtime.Runtime, "session", self.given)
        elif self.task == "classification":
            self.runtime = object.__new__(Classifier)
            vars(self.runtime).update(root=self.root, metadata=self.meta, session=self.given)
        elif self.task == "detection":
            self.meta.update(classes=["pit"], pad=0, score_floor=0)
            self.runtime = object.__new__(Detector)
            vars(self.runtime).update(root=self.root, meta=self.meta, session=self.given, project=self.project)
        elif self.task == "segmentation":
            self.meta.update(classes=["background", "pit"], tileSize=None)
            (self.root / "segmenter.onnx").touch()
            monkeypatch.setattr("backend.engine.inspection_session.session", lambda *a: self.given)
            monkeypatch.setattr(segmentation, "model_root", lambda *a: self.root)
        elif self.task == "anomaly":
            self.meta.update(tileSize=96, overlap=0)
            (self.root / "patchcore-input.json").write_text(json.dumps(dict(paths=["original.png"], tileSize=96, overlap=0)))
            monkeypatch.setattr(patchcore_runtime, "session", lambda root: self.given)
            monkeypatch.setattr(routes, "_anomaly_data", lambda *a, **k: (
                self.root, [], dict(threshold=.5, reason=None, autoOkOverride=None, onlyGoodCalibration=False)))
        elif self.task == "text_reading":
            # The recognizer is given one line cut from the photo; here the line is the whole photo.
            self.recipe = dict(size=list(SIZE), automatic=False, provider="CPUExecutionProvider", policyVersion=3,
                               regions=[dict(box=[0, 0, *SIZE], rule={})])
            monkeypatch.setattr(ocr_family, "read", lambda *a: dict(self.recipe))
            monkeypatch.setattr(ocr_runtime, "load", lambda *a: (None, None, "A1"))
            monkeypatch.setattr(ocr_runtime, "read_crop", lambda crop, *a, **k: self.given.keep(crop[:, :, ::-1]))
        else:
            self.meta.update(enhancement=dict(method="clahe", scale=1))
            (self.root / "model_meta.json").write_text(json.dumps(self.meta))
            monkeypatch.setattr("backend.api.v2.enhancement.read", lambda *a: self.meta)
            monkeypatch.setattr(enhancement_portable, "apply", lambda rgb, *a: self.given.keep(rgb))
        (self.root / "model_meta.json").write_text(json.dumps(self.meta))

    def predicted(self, data):
        state = dict(normal_label="OK", labels=["OK", "NG"], photos={}, review_threshold=.5)
        return self.given.by(lambda: routes._predict_model(None, self.project, JOB, data, "a.png", policy_state=state,
                                                           runtime=self.runtime))

    def staged(self, data):
        """The file the trainer of this family is told to read for the photo, and its evaluation file."""
        (Path(self.project["project_dir"]) / "v2").mkdir(exist_ok=True)
        stream, mask = io.BytesIO(), Image.new("L", SIZE)
        mask.paste(1, (6, 4, 30, 10))
        mask.save(stream, "PNG")
        photos = {}
        for split, pid in PIDS.items():
            photo = dict(file=split + ".png", name=split + ".png", split=split, sha256=model_manifests.digest_bytes(data),
                         label="OK" if self.task == "classification" else None, reviewed=True, revision=1,
                         width=SIZE[0], height=SIZE[1])
            if self.task == "detection":
                photo["boxes"] = [dict(id="a", cls="pit", x=6, y=4, w=24, h=6)]
            if self.task == "segmentation":
                photo.update(defectPixels=dict(pit=144), maskClasses=["pit"],
                             maskPng=base64.b64encode(stream.getvalue()).decode())
            path = store.photo_path(self.project, photo)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            photos[pid] = photo
        if self.task == "classification":
            digest = model_manifests.freeze(self.project, dict(photos=photos, labels=["NG", "OK"]), {})
            source = model_manifests.directory(self.project, digest) / "photos"
            return {split: source / "OK" / (split + ".png") for split in PIDS}
        state = dict(photos=photos, labels=["pit"])
        if self.task == "detection":
            source = detection.snapshot(self.project, state, {pid: split for split, pid in PIDS.items()})
            return {split: next((source / "images" / split).iterdir()) for split in PIDS}
        source = segmentation.snapshot(self.project, state, {pid: split for split, pid in PIDS.items()})
        self.samples = segmentation.samples(source)
        return {row[2]: Path(row[0]) for row in self.samples["rows"]}


def opened(path):
    """A staged file as a library that knows nothing about orientation reads it: the tag must not be needed."""
    with Image.open(path) as image:
        assert image.getexif().get(274, 1) == 1, "a tag is left for a loader to ignore"
        return np.asarray(image.convert("RGB"))


def training_picture(family, data, tmp):
    original = tmp / "original.png"
    original.write_bytes(data)
    if family.task == "anomaly":  # Its trainers cut tiles from the photo itself.
        source, = (tile for _, tile in patchcore_tiles.tiles(original, 96, 0))
        return family.given.by(lambda: family.given.run(None, dict(tiles=source[None])))
    if family.task == "image_enhancement":
        return enhancement_train.load_rgb(original)
    if family.task == "text_reading":
        return text_crops(family, data)[0]
    path = family.staged(data)["train"]
    assert not family.name.startswith("patch") or (dense_patch.photo(path) == opened(path)).all()
    return opened(path)


def text_crops(family, data):
    """The line crops the fine-tuning of a text reader is given, for training and for its reported accuracy."""
    photos = {f"{key:064x}": dict(name="a.png", sha256=hashlib.sha256(data).hexdigest()) for key in range(4)}
    source = Path(family.project["project_dir"]) / "photo.png"
    source.write_bytes(data)
    crops = []

    def worker(cmd, stop):
        family.rows = json.loads((Path(cmd[3]) / "samples.json").read_text())
        crops.extend(opened(row["path"]) for row in family.rows)
        raise InterruptedError

    with family.patch.context() as patch:
        patch.setattr(ocr_learning, "accepted", lambda *a: [(key, (photo, ["A1"])) for key, photo in photos.items()])
        patch.setattr(ocr_learning, "partition", lambda key: ("train", "test", "fit", "audit")[int(key, 16)])
        patch.setattr(ocr_learning, "run_worker", worker)
        patch.setattr(model_manifests, "model_state", lambda *a: {})
        patch.setattr(model_manifests, "object_path", lambda *a: source)
        patch.setenv("MODU_OCR_WEIGHTS", str(source.parent))
        with pytest.raises(InterruptedError):
            ocr_learning.train(family.project, JOB, SimpleNamespace(epochs=1), "job_ocr_next", dict(family.recipe),
                               "python", threading.Event())
    assert len(crops) == 2
    return crops


def evaluation_picture(family, data, tmp):
    if family.task == "anomaly":
        original = tmp / "original.png"
        original.write_bytes(data)
        return family.given.by(lambda: patchcore_runtime.evaluate(family.root, original))
    if family.task == "text_reading":
        return text_crops(family, data)[1]
    path = family.staged(data)["val"]
    if family.name.startswith("patch"):
        truth = {"classification": "OK", "detection": [], "segmentation": str(path)}[family.task]
        return family.given.by(lambda: patch_runtime.evaluate(
            family.root, dict(task=family.task, normal_classes=["OK"]), [[str(path), truth, "val", PIDS["val"], "a.png"]]))
    if family.task == "classification":
        scores = family.given.by(lambda: family.runtime.save_validation_scores([[str(path), "OK", "val"]]))
        np.testing.assert_array_equal(scores, scene(), err_msg="validation scores")
        return family.given.by(lambda: family.runtime.evaluate(path.parents[1], rows=[[str(path), "OK", "val"]]))
    if family.task == "detection":
        (family.root / "getitune-input.json").write_text(json.dumps(dict(
            rows=[[str(path), [[6, 4, 30, 10, 0]], "val", PIDS["val"], "a.png"]])))
        return family.given.by(lambda: family.runtime.evaluate(.5))
    return family.given.by(lambda: segmentation_runtime.evaluate(family.root, family.samples, threading.Event()))


def package_picture(family, data, tmp):
    photo = tmp / "photo.png"
    photo.write_bytes(data)
    if family.task == "text_reading":  # The package's predict.py is this very module.
        return family.given.by(lambda: ocr_runtime.predict(data, family.recipe, tmp))
    # Inside a package these modules lie beside predict.py under these names.
    for name, module in dict(portable=getitune_portable, photo_format=photo_format, patchcore_tiles=patchcore_tiles,
                             region_geometry=region_geometry, patch_inspection=patch_inspection, dense_patch=dense_patch,
                             segmentation_geometry=segmentation_geometry,
                             enhancement_portable=enhancement_portable).items():
        family.patch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("package_predict", Path(routes.__file__).with_name("package_example.py"))
    package = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(package)
    family.patch.setattr(package, "_session", lambda path: family.given)
    meta = dict(family.meta, policy=dict(threshold=.5, defectThreshold=.5, normal=["OK"], suspendOK=True))
    return family.given.by(lambda: package._inspect(photo, None, meta, tmp))


def map_picture(family, data, tmp):
    family.patch.setattr(explanations, "classifier", lambda *a: family.runtime)
    family.patch.setattr(explanations, "supported", lambda model: True)
    family.patch.setattr(explanations, "explain", lambda model, image, *a, **k: family.given.keep(image.convert("RGB")))
    family.patch.setattr(inspection_region, "for_prediction", lambda project: None)
    return family.given.by(lambda: explanations._preview(family.project, JOB, data, "OK", True))


READ = {"staged training input": training_picture, "stored evaluation": evaluation_picture,
        "one-photo prediction": lambda family, data, tmp: family.predicted(data),
        "package example": package_picture, "explanation map": map_picture}
DELIVERED = {"folder inspection": "test_a_folder_or_a_watched_folder_hands_every_family_the_upright_picture",
             "watched folder": "test_a_folder_or_a_watched_folder_hands_every_family_the_upright_picture",
             "line request": "test_a_line_request_hands_every_family_the_upright_picture"}
SAME_ANSWER = "Its map is drawn from the scores of the prediction itself; no second reading of the photo exists."
NOT_COVERED = {
    ("photo enhancement", "stored evaluation"):
        "Its trainer measures with the pictures of its training function (enhancement_train.load_rgb), covered as input.",
    ("photo enhancement", "explanation map"): "It judges nothing, so there is no map.",
    ("text reading", "explanation map"): "There is no map for text.",
    ("detection", "explanation map"): "There is no map; the boxes are the answer.",
    ("segmentation", "explanation map"): "There is no map; the regions are the answer.",
    **{(name, "explanation map"): SAME_ANSWER
       for name in ("anomaly", "patch classification", "patch detection", "patch segmentation")},
}
TABLE = {(family, path): NOT_COVERED.get((family, path)) or DELIVERED.get(path) or
         "test_every_family_is_given_the_upright_picture" for family in FAMILIES for path in PATHS}


def test_the_table_names_a_test_or_a_reason_for_every_family_and_path():
    assert set(NOT_COVERED) <= set(TABLE) and set(READ) | set(DELIVERED) == set(PATHS)
    for row, answer in TABLE.items():
        assert callable(globals().get(answer)) or row in NOT_COVERED, row


@pytest.mark.parametrize("tag", TAGS)
@pytest.mark.parametrize("family,path", [row for row in TABLE if row not in NOT_COVERED and row[1] in READ])
def test_every_family_is_given_the_upright_picture(tmp_path, monkeypatch, family, path, tag):
    data = saved(scene(), tag)
    with Image.open(io.BytesIO(data)) as image:
        assert image.getexif()[274] == tag and not np.array_equal(np.asarray(image), scene())
    picture = READ[path](Family(family, tmp_path, monkeypatch), data, tmp_path)
    np.testing.assert_array_equal(picture, scene())
    # The same picture saved upright is the reference: it must give the same array.
    plain = READ[path](Family(family, tmp_path / "plain", monkeypatch), saved(scene()), tmp_path)
    np.testing.assert_array_equal(plain, picture)


def every_family_reads(delivered, tmp_path, monkeypatch):
    """``delivered`` is what the path hands to the shared prediction, whatever the task of the project is."""
    assert set(delivered) == {f"tag-{tag}.png" for tag in TAGS}
    for family in FAMILIES:
        with monkeypatch.context() as patch:
            reader = Family(family, tmp_path / family.replace(" ", "-"), patch)
            for name, data in delivered.items():
                np.testing.assert_array_equal(reader.predicted(data), scene(), err_msg=f"{family}, {name}")


@pytest.mark.parametrize("watched", [False, True])
def test_a_folder_or_a_watched_folder_hands_every_family_the_upright_picture(tmp_path, monkeypatch, watched):
    from backend.api.v2 import inspection
    from backend.main import create_app
    from backend.tests.folder_admin import admin_client, grant
    from backend.tests.test_operating_model import mark_designated

    monkeypatch.delenv("MODU_INSPECTION_ROOTS", raising=False)
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    delivered = {}

    def predict(request, project, model, data, name, **kwargs):
        delivered[name] = data
        return dict(prediction="x", confidence=1, verdict="NG")

    camera = tmp_path / "shares" / "camera"
    camera.mkdir(parents=True)

    def until(answer):
        deadline = time.monotonic() + 60
        while not answer():
            assert time.monotonic() < deadline
            time.sleep(.05)

    with monkeypatch.context() as patch:
        patch.setattr(routes, "_model", lambda *a, **k: None)
        patch.setattr(inspection, "classifier", lambda *a: object())
        patch.setattr(routes, "_predict", predict)
        app = create_app(project_dir=str(tmp_path / "data" / "projects"))
        with admin_client(app) as api:
            grant(api, camera).raise_for_status()
            api.post("/api/v2/server/inspection-folders", json=dict(name="카메라", input=str(camera))).raise_for_status()
            pid = create(api, name="외관 검사")
            mark_designated(tmp_path / "data" / "projects", pid, "test")
            base = "/api/v2/projects/" + pid
            for tag in TAGS:
                (camera / f"tag-{tag}.png").write_bytes(saved(scene(), tag))
            options = dict(folder="카메라", **(dict(quietSeconds=.1) if watched else {}))
            begun = api.post(f"{base}/models/test/inspections/{'watch' if watched else 'folder'}", json=options)
            begun.raise_for_status()
            run = base + "/inspections/" + begun.json()["id"]
            until(lambda: api.get(run).json()["processed"] == len(TAGS))
            if watched:
                api.post(run + "/cancel").raise_for_status()
            until(lambda: api.get(run).json()["state"] not in ("queued", "running", "paused", "stopping"))
        until(lambda: not inspection._workers)
    every_family_reads(delivered, tmp_path, monkeypatch)


@pytest.mark.usefixtures("opened_release")
def test_a_line_request_hands_every_family_the_upright_picture(team, tmp_path, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    pid = create(api, "방향 라인")
    base, project = "/api/v2/projects/" + pid, project_of(app.state.core, pid)
    earlier.model_from_before(project)
    started(project)
    delivered = {}
    with monkeypatch.context() as patch:
        stand_in(patch, lambda name: dict(prediction="OK", confidence=.99, verdict="REVIEW"))
        answer = routes._predict

        def predict(request, project, model, data, name, **kwargs):
            delivered[name] = data
            return answer(request, project, model, data, name, **kwargs)

        patch.setattr(routes, "_predict", predict)
        key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
        api.cookies.clear()
        for tag in TAGS:
            reply = api.post(base + "/models/operating/infer", headers={"Authorization": "Bearer " + key},
                             files={"file": (f"tag-{tag}.png", saved(scene(), tag), "image/png")})
            assert reply.status_code == 200, reply.text
    every_family_reads(delivered, tmp_path, monkeypatch)


@pytest.mark.parametrize("tag", TAGS)
def test_a_masked_photo_is_the_same_picture_in_training_and_at_inspection(tmp_path, tag):
    region = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask")
    (tmp_path / "photo").write_bytes(saved(scene(), tag))
    inspection_region.place_photo(tmp_path / "photo", tmp_path / "staged", region)
    staged = opened(tmp_path / "staged")
    np.testing.assert_array_equal(staged, opened(io.BytesIO(region_geometry.masked_bytes(saved(scene(), tag), region))))
    np.testing.assert_array_equal(staged[:, :48], scene()[:, :48])
    assert not np.array_equal(staged[:, 48:], scene()[:, 48:])


# ---------------------------------------------------------------- the staged input and what it is called

def test_only_turned_photos_are_rewritten_and_one_copy_serves_every_training(server):  # noqa: F811
    project, photos = project_of(server[0], create(server[1], "학습 입력")), {}
    turned = add(project, photos, "turned.jpg", saved(scene(), 6, "JPEG"), "OK", "train")
    plain = add(project, photos, "plain.jpg", saved(scene(), None, "JPEG"), "NG", "train")
    normal = add(project, photos, "normal.jpg", saved(scene()[::-1], None, "JPEG"), "NG", "train")
    broken = add(project, photos, "broken.jpg", b"not a photo", "NG", "train")
    state = dict(photos=photos, labels=["NG", "OK"], normal_label="OK")
    folders = []
    for option in ({}, {"epochs": 2}):
        digest = model_manifests.freeze(project, state, option)
        assert model_manifests.read(project, digest)["inputPixels"] == "upright"
        folders.append(model_manifests.directory(project, digest) / "photos")
    first, second = folders
    for photo in (plain, normal, broken):
        original = model_manifests.object_path(project, photo["sha256"])
        assert (first / "NG" / photo["file"]).samefile(original) and (second / "NG" / photo["file"]).samefile(original)
    copy = first / "OK" / turned["file"]
    assert copy.samefile(second / "OK" / turned["file"])
    original = model_manifests.object_path(project, turned["sha256"])
    assert store.sha256_file(original) == turned["sha256"], "the sealed original is untouched"
    with Image.open(original) as image:
        from PIL import ImageOps
        np.testing.assert_array_equal(opened(copy), np.asarray(ImageOps.exif_transpose(image).convert("RGB")))
    # The copy goes with the last training input that holds it, and comes back when it is needed again.
    kept = store.v2_dir(project) / "upright"
    live = store.read_state(project)
    live["jobs"]["job_a"] = dict(kind="training", last_state="done", manifestDigest=second.parent.name)
    model_manifests.collect(project, live)
    assert not first.exists() and [path.name for path in kept.glob("*/*")] == [turned["sha256"]]
    model_manifests.collect(project, store.read_state(project))
    assert not second.exists() and not list(kept.glob("*/*"))


def test_an_input_staged_before_this_rule_is_not_reused(server):  # noqa: F811
    project, photos = project_of(server[0], create(server[1], "이전 입력")), {}
    add(project, photos, "turned.png", saved(scene(), 6), "OK", "train")
    state = dict(photos=photos, labels=["OK"], normal_label="OK")
    digest = model_manifests.freeze(project, state, {})
    manifest = model_manifests.read(project, digest)
    del manifest["inputPixels"]
    old = model_manifests.encoded(manifest)
    folder = model_manifests.directory(project, model_manifests.digest_bytes(old))
    (folder / "photos" / "OK").mkdir(parents=True)
    (folder / "manifest.json").write_bytes(old)
    again = model_manifests.freeze(project, state, {})
    assert again == digest != folder.name
    np.testing.assert_array_equal(opened(model_manifests.directory(project, again) / "photos/OK/turned.png"), scene())


@pytest.mark.parametrize("masked", [False, True])
def test_the_held_out_evaluation_of_a_search_accepts_the_staged_copies_and_still_notices_a_change(server, masked):  # noqa: F811
    from backend.api.v2.automatic_training import evaluation_rows
    from backend.api.v2.errors import ApiV2Error

    project, photos = project_of(server[0], create(server[1], "자동 탐색")), {}
    for index, tag in enumerate((None, *TAGS)):
        add(project, photos, f"{index}.png", saved(scene(), tag), "OK", "test")
    state = dict(photos=photos, labels=["OK"], normal_label="OK")
    if masked:
        state["inspectionRegion"] = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask")
    digest = model_manifests.freeze(project, state, {})
    source = model_manifests.directory(project, digest) / "photos"
    entry = dict(manifestDigest=digest, frozenSource=str(source))
    rows = evaluation_rows(project, entry)
    assert len(rows) == 1 + len(TAGS)
    path = Path(rows[1][0])
    path.unlink()
    tagged = next(photo for photo in photos.values() if photo["file"] == "1.png")
    path.write_bytes(model_manifests.object_path(project, tagged["sha256"]).read_bytes())
    with pytest.raises(ApiV2Error) as original:
        evaluation_rows(project, entry)
    assert original.value.code == "photo_integrity" and original.value.details["evaluationPhoto"] == "1.png"
    path.write_bytes(saved(scene()[::-1]))
    with pytest.raises(ApiV2Error, match="학습 이후 사진이 없어졌거나 바뀌어 평가하지 않았습니다") as failed:
        evaluation_rows(project, entry)
    assert failed.value.code == "photo_integrity" and failed.value.details["evaluationPhoto"] == "1.png"


# ---------------------------------------------------------------- a model from before (decision 4)

EVALUATED = earlier.TURNED_TEST


def fast_model_from_before(project, *, turned=0, evaluation=(), engine="frozen_classifier"):
    """An earlier fast classifier: ``turned`` of its six training photos lie on their side, as do ``evaluation``."""
    photos = earlier.model_from_before(project, turned=evaluation)
    training = {}
    for index in range(6):
        data = saved(np.full((12, 24, 3), 40 + index, np.uint8), 6 if index < turned else None)
        add(project, training, f"train-{index}.png", data, "OK" if index % 2 else "NG", "train")
    added = {f"p_{'a' * 31}{index}": photo for index, photo in enumerate(training.values())}
    photos.update(added)
    with store.transaction(project) as live:
        live["photos"].update({pid: dict(photo, reviewed=True, revision=1, width=24, height=12,
                                         added_at="2026-12-01T00:00:00+00:00")
                               for pid, photo in added.items()})
    digest = model_manifests.freeze(project, dict(photos=photos, labels=["NG", "OK"], normal_label="OK"), {})
    root = Path(project["models_dir"]) / MODEL
    from backend.tests.evaluation_record import with_compared_inputs, with_measured_files
    from backend.tests.model_fixture import write_model
    (root / "classifier.onnx").write_bytes(b"stand-in graph")
    write_model(root, "frozen_classifier" if engine == "frozen_classifier" else "classification",
                engine=engine, passGate=dict(normalClass="OK", cutoff=.6))
    earlier.staged_as_before(project, digest)
    digest = earlier.recorded_as_before(project, digest)
    source = model_manifests.directory(project, digest) / "photos"
    with store.edit_job(project, MODEL) as entry:
        entry.update(manifestDigest=digest, frozenSource=str(source),
                     photos={f"{photo['label']}/{photo['file']}": pid for pid, photo in photos.items()},
                     splitCounts=dict(entry["splitCounts"], train=6))
    with_measured_files(project, MODEL)
    with_compared_inputs(project, MODEL)
    return photos


OLD = {
    "no tagged photo": (dict(), None),
    "training": (dict(turned=2), dict(status="unaffected", photos=0, unread=0, canReevaluate=True,
                                      training=dict(status="affected", photos=2, unread=0))),
    "evaluation": (dict(evaluation=EVALUATED), dict(status="affected", photos=2, unread=0, canReevaluate=True)),
    "both": (dict(turned=2, evaluation=EVALUATED), dict(status="affected", photos=2, unread=0, canReevaluate=True,
                                                       training=dict(status="affected", photos=2, unread=0))),
    # The fine-tuning library turned its training photos upright, so its model learned from the right pictures.
    "fine-tuned": (dict(turned=2, engine="getitune"), None),
}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("case", OLD)
def test_a_model_trained_on_turned_photos_needs_a_new_training_for_automatic_pass(prepared, monkeypatch, case):  # noqa: F811
    api, project, base = prepared
    facts, expected = OLD[case]
    fast_model_from_before(project, **facts)
    assert rule(project) == "held", "nothing was examined yet"
    read, headers = [], orientation.turned
    monkeypatch.setattr(orientation, "turned", lambda path: read.append(path) or headers(path))
    started(project)
    assert len(read) == len(set(read)), "each original is read once"
    read.clear()
    url = f"{base}/models/{MODEL}"
    assert rule(project) == ("held" if expected else "stored_evaluation")
    result = api.get(url + "/results").json()
    assert result.get("evaluationOrientation") == expected
    assert result["correct"] == result["total"], "the figures stay visible"
    # The figures are left out where they do not describe inspection. What the model learned from holds its passes only.
    measured = (expected or {}).get("status", "unaffected") == "unaffected"
    assert (orientation.required(project, MODEL) is None) is measured
    forecast, preview = (api.get(url + path).json() for path in ("/routing-forecast", "/designation-preview"))
    assert forecast["held"] or not expected
    assert bool(forecast.get("evaluationOrientation")) is not measured
    assert bool(preview.get("candidateReevaluation")) is not measured and bool(preview["candidate"]) is measured
    assert (preview["passCriterion"]["rule"] == "held") is bool(expected)
    started(project)
    assert not read, "the stored answer is used"

    # Evaluated again, upright: the figures describe inspection now, the training does not.
    truth = {photo["name"]: photo["label"] for photo in store.read_state(project)["photos"].values()}
    monkeypatch.setattr(routes, "_predict", lambda request, project, model, data, name, **kwargs: dict(
        prediction=truth[name], confidence=.97, verdict="REVIEW", heldModelGood=truth[name] == "OK"))
    done = api.post(url + "/evaluations", json={})
    done.raise_for_status()
    assert not done.json()["partial"]
    after = api.get(url + "/results").json().get("evaluationOrientation")
    assert after == (OLD["training"][1] if "training" in (expected or {}) else None)
    if expected:
        assert rule(project) == "held"


@pytest.mark.usefixtures("opened_release")
def test_an_unreadable_training_photo_counts_as_turned(prepared):  # noqa: F811
    api, project, base = prepared
    photos = fast_model_from_before(project)
    entry = store.job_entry(project, MODEL)
    name = next(name for name, pid in entry["photos"].items() if pid == "p_" + "a" * 31 + "0")
    (Path(entry["frozenSource"]) / name).unlink()
    model_manifests.object_path(project, photos["p_" + "a" * 31 + "0"]["sha256"]).unlink()
    started(project)
    assert rule(project) == "held"
    notice = api.get(f"{base}/models/{MODEL}/results").json()["evaluationOrientation"]
    assert notice["status"] == "unaffected" and notice["training"] == dict(status="unknown", photos=0, unread=1)


def test_a_training_photo_with_another_content_is_no_proof(prepared):  # noqa: F811
    """The rule of the evaluation photos holds for the training photos: an upright file in the place of a tagged one
    would otherwise say that the model learned from the right picture."""
    _, project, _ = prepared
    photos = fast_model_from_before(project, turned=1)
    entry, pid = store.job_entry(project, MODEL), "p_" + "a" * 31 + "0"
    path = Path(entry["frozenSource"]) / next(name for name, key in entry["photos"].items() if key == pid)
    assert orientation.turned(path)
    path.unlink()
    earlier.upright(project, photos[pid]).save(path)
    record = started(project)["evaluationOrientation"]
    assert record["status"] == "unaffected" and record["training"] == dict(status="unknown", photos=0, unread=1)
    assert not orientation.stands(project, MODEL)


@pytest.mark.usefixtures("opened_release")
def test_a_new_training_records_its_rule_and_needs_no_look_at_its_photos(prepared, monkeypatch):  # noqa: F811
    _, project, _ = prepared
    fast_model_from_before(project)
    with store.edit_job(project, MODEL) as entry:
        entry["inputPixels"] = "upright"
        entry["evaluation"]["readUpright"] = True
    scores = Path(project["models_dir"]) / MODEL / "validation_scores.json"
    (scores.parent / "validation-scores-upright.json").write_text(
        json.dumps(dict(sha256=hashlib.sha256(scores.read_bytes()).hexdigest())))
    monkeypatch.setattr(orientation, "turned", lambda path: pytest.fail("read"))
    assert "evaluationOrientation" not in started(project)
    assert rule(project) == "stored_evaluation"


# ---------------------------------------------------------------- the same picture twice (decision 6)

def test_a_photo_and_its_copy_without_the_tag_are_the_same_picture(server):  # noqa: F811
    project, photos = project_of(server[0], create(server[1], "같은 사진")), {}
    data = [saved(scene(), 6), saved(scene()), saved(scene()[::-1])]
    for index, (label, content) in enumerate(zip(("OK", "NG", "OK"), data)):
        photo = add(project, photos, f"{index}.png", content, label, "train")
        with Image.open(io.BytesIO(content)) as image:
            photo["pixelSha256"] = duplicate_labels.pixel_digest(image)
    turned, plain, other = photos.values()
    assert turned["pixelSha256"] == plain["pixelSha256"] != other["pixelSha256"]

    # As an earlier version stored it: the hash of the pixels as they lie in the file.
    with Image.open(io.BytesIO(data[0])) as image:
        old = Image.fromarray(np.asarray(image))
    turned["pixelSha256"] = duplicate_labels.pixel_digest(old)
    with store.transaction(project) as state:
        state["photos"].update({pid: dict(photo, added_at=index) for index, (pid, photo) in enumerate(photos.items())})
    assert duplicate_labels.same_pictures(store.read_state(project)) == []
    before = store.read_state(project)["photos"]
    assert duplicate_labels.fill_pixel_hashes(project) == 1
    state = store.read_state(project)
    assert duplicate_labels.same_pictures(state) == [[*photos][:2]]
    assert len(duplicate_labels.groups(state)) == 1, "two names for one picture stop a training"
    assert state["photos"] == before, "no photo record changes, so no model reports a changed photo"
    assert duplicate_labels.fill_pixel_hashes(project) == 0


def test_a_photo_that_cannot_be_read_is_tried_again(server, monkeypatch):  # noqa: F811
    project, photos = project_of(server[0], create(server[1], "다시 확인")), {}
    photo = add(project, photos, "a.png", saved(scene(), 6), "OK", "train")
    photo.update(pixelSha256="0" * 40, added_at=0)
    with store.transaction(project) as state:
        state["photos"].update(photos)
    path = store.photo_path(project, photo)
    data = path.read_bytes()
    path.unlink()
    assert duplicate_labels.fill_pixel_hashes(project) == 0
    path.write_bytes(data)
    assert duplicate_labels.fill_pixel_hashes(project) == 1
    monkeypatch.setattr(orientation, "turned", lambda path: pytest.fail("read"))
    assert duplicate_labels.fill_pixel_hashes(project) == 0


# ---------------------------------------------------------------- reading text (decision 7)

@pytest.mark.parametrize("enhanced", [False, True])
@pytest.mark.parametrize("rule_", [{}, dict(expected="A1"), dict(length=2), dict(expected=None, pattern="@#")])
@pytest.mark.parametrize("version", [None, 2, 3])
def test_the_reported_accuracy_reads_a_line_as_the_line_does(tmp_path, monkeypatch, version, rule_, enhanced):
    """The crop has wide margins and thin strokes: the options change both the picture and the decoded text."""
    pytest.importorskip("torch")
    from backend.engine import ocr_train

    photo = np.full((48, 640, 3), 120, np.uint8)
    photo[14:34, 300:303] = photo[14:17, 300:314] = 60
    seen = []

    class Session:
        def run(self, _, feed):
            seen.append(feed["x"].copy())
            scores = np.full((1, 6, 4), .01, np.float32)
            for step, token in enumerate((3, 0, 1, 0, 2, 3)):  # " A1 "
                scores[0, step, token] = .97
            return [scores]

    session, alphabet = Session(), ["", "A", "1", " "]
    monkeypatch.setattr(ocr_runtime, "load", lambda *a: (None, session, alphabet))
    recipe = dict(size=[640, 48], automatic=False, enhanced=enhanced, regions=[dict(box=[0, 0, 640, 48], rule=rule_)],
                  **({} if version is None else dict(policyVersion=version)))
    line = ocr_runtime.predict(saved(photo), recipe, tmp_path)["readings"][0]["text"]
    inspected, seen[:] = list(seen), []
    (tmp_path / "crop.png").write_bytes(saved(photo))
    row = dict(path=str(tmp_path / "crop.png"), text=line, policyVersion=version, rule=rule_)
    measured = ocr_train.evaluate([row], session, alphabet, enhanced)["all"]
    assert measured["exact"] == 1, "the text counted for the report is the text the line reads"
    assert len(seen) == len(inspected) == (3 if enhanced else 1)
    for reported, read in zip(seen, inspected):
        np.testing.assert_array_equal(reported, read)
    # The case really depends on the options, so reading with the defaults would show.
    assert line == ("A1" if version == 3 else " A1 ")
    if enhanced:
        import cv2
        crop = cv2.imread(row["path"])
        sparse = ocr_runtime.reading_options(version, rule_)["sparse"]
        assert sparse == (version == 3 and rule_.get("expected") is not None)
        assert not np.array_equal(ocr_runtime.enhance(crop, sparse=True), ocr_runtime.enhance(crop, sparse=False))


def test_the_training_variants_use_the_options_of_their_rule(tmp_path, monkeypatch):
    pytest.importorskip("torch")
    from backend.engine import ocr_train

    asked = []
    monkeypatch.setattr(ocr_runtime, "enhance", lambda crop, embossed=False, *, sparse=False: asked.append((embossed, sparse)) or crop)
    crop = np.zeros((48, 96, 3), np.uint8)
    ocr_train.variants(crop, dict(policyVersion=3, rule=dict(expected="A1")))
    ocr_train.variants(crop, dict(policyVersion=3, rule={}))
    assert asked == [(False, True), (True, True), (False, False), (True, False)]


def test_the_fine_tuning_rows_carry_the_policy_version_and_the_rule(tmp_path, monkeypatch):
    family = Family("text reading", tmp_path, monkeypatch)
    family.recipe["regions"][0]["rule"] = dict(expected="A1")
    text_crops(family, saved(scene(), 6))
    assert [(row["split"], row["policyVersion"], row["rule"]) for row in family.rows] == [
        ("train", 3, dict(expected="A1")), ("test", 3, dict(expected="A1"))]
