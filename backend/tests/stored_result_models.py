"""Two finished models of one project, with the files and records that the product writes: one whole, one to damage.

Only the engines are missing: the readiness of the two models is a stand-in. What the server freezes at the first look at
the results comes from the product's own code.
"""
import base64
import hashlib
import io
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from backend.tests.model_fixture import write_model
from backend.tests.evaluation_record import measured_files
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import designation, detection, model_manifests, routes, store
from backend.tests.test_api_v2 import create, png
from backend.tests.test_operating_model import seed_approved_dense_fixture

TASKS = ("classification", "detection", "segmentation", "anomaly")
WHOLE, HARMED = "job_result_whole", "job_result_harmed"
DEFECTS, GOOD = designation.MINIMUM_FLOOR, 6
BOX = dict(x=8, y=8, w=10, h=10)
FILES = dict(detection="detection_evaluation.json", segmentation="segmentation-results.json", anomaly="anomaly-results.json")


@pytest.fixture
def two(server, monkeypatch, tmp_path):  # noqa: F811
    """``build(task)`` gives ``(client, base, project)``. The model ``HARMED`` passed the first two defects."""
    app, client = server
    original = routes._model

    def lookup(request, project, model_id, *, kind=None, require_files=True):
        if model_id in (WHOLE, HARMED):
            return routes.require_model_kind(project, model_id, kind=kind)
        return original(request, project, model_id, kind=kind, require_files=require_files)

    monkeypatch.setattr(routes, "_model", lookup)

    def build(task, *, frozen=True, name="두 모델", with_test=False):
        pid = create(client, name, task)
        folder, = Path(app.state.project_dir).glob(f"*-{pid}")
        project, base = _load_project_unfenced(folder), f"/api/v2/projects/{pid}"
        ids = pictures(project, task, with_test=with_test)
        for model, missed in ((WHOLE, 0), (HARMED, 2)):
            finish(project, task, model, ids, missed, tmp_path / "weights", monkeypatch, with_test)
        with store.transaction(project) as state:
            state["activeModelId"] = WHOLE
        if frozen:
            for model in (WHOLE, HARMED):
                client.get(f"{base}/models/{model}/results").raise_for_status()
        return client, base, project
    return build


def pictures(project, task, *, with_test=False):
    """Defects first in each cohort. Pass scenarios add a distinct validation set after the test photos."""
    ids = [f"p_{i:032x}" for i in range((DEFECTS + GOOD) * (2 if with_test else 1))]
    with store.transaction(project) as state:
        for i, pid in enumerate(ids):
            data, bad = png(dot=i), i % (DEFECTS + GOOD) < DEFECTS
            photo = dict(file=f"photo-{i}.png", name=f"photo-{i}.png", sha256=hashlib.sha256(data).hexdigest(), width=64,
                         height=64, added_at=1000. + i, revision=1, label=None,
                         split="test" if task == "classification" or (with_test and i < DEFECTS + GOOD) else "val")
            if task in ("classification", "anomaly"):
                photo["label"] = {"classification": ("OK", "NG"), "anomaly": ("good", "defect")}[task][bad]
            else:
                photo.update(reviewed=True, boxes=[])
            if task == "detection" and bad:
                photo["boxes"] = [dict(id="1", cls="scratch", **BOX)]
            if task == "segmentation":
                photo.update(maskClasses=["scratch"] if bad else [], defectPixels={"scratch": 121} if bad else {}, maskPng=mask(bad))
            path = store.photo_path(project, photo)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            state["photos"][pid] = photo
        if task == "classification":
            state.update(labels=["OK", "NG"], normal_label="OK", explicit_roles=True)
        elif task != "anomaly":
            state["labels"] = ["scratch"]
    return ids


def mask(bad):
    image, out = Image.new("L", (64, 64)), io.BytesIO()
    if bad:
        ImageDraw.Draw(image).rectangle((8, 8, 18, 18), fill=1)
    image.save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode()


def finish(project, task, model, ids, missed, weights, monkeypatch, with_test=False):
    """The files that the training of this kind leaves, and the record that the server keeps beside them."""
    root = Path(project["models_dir"]) / model
    root.mkdir(parents=True)
    write = lambda name, value: (root / name).write_text(json.dumps(value), encoding="utf-8")  # noqa: E731
    rows = [(pid, f"photo-{i}.png", i % (DEFECTS + GOOD) < DEFECTS, i < missed) for i, pid in enumerate(ids)]
    entry = dict(splitCounts=dict(train=0, val=len(rows), test=0))
    held = set(ids[:DEFECTS + GOOD]) if with_test else set()
    if with_test:
        assert task != "classification"
        entry["splitCounts"] = dict(train=0, val=len(rows) - len(held), test=len(held))
    if task == "classification":
        entry["splitCounts"] = dict(train=0, val=0, test=len(rows))
        write_model(root)
        answers = [("NG" if bad else "OK", "OK" if passed or not bad else "NG", .99) for _, _, bad, passed in rows]
        write("validation_scores.json", answers)
        write("validation-scores-upright.json", dict(sha256=hashlib.sha256((root / "validation_scores.json").read_bytes()).hexdigest()))
        listed = [dict(photoId=pid, name=name, truth=t, prediction=p, confidence=c)
                  for (pid, name, _, _), (t, p, c) in zip(rows, answers)]
        wrong = [dict(row, summary=f"정답 {row['truth']}, 모델 판정 {row['prediction']} (확신도 99%). 시험 사진입니다.")
                 for row in listed if row["truth"] != row["prediction"]]
        entry["evaluation"] = dict(
            split="test", readUpright=True, usedForSelection=False, correct=len(listed) - len(wrong), total=len(listed), mistakes=wrong,
            predictionRows=listed, evaluatedAt="2026-12-12T00:00:00+00:00",
            confusion=dict(labels=["NG", "OK"], cells=[[DEFECTS - missed, missed], [0, GOOD]]))
    elif task == "anomaly":
        write_model(root, task)
        # The cut-off is the lowest score of a defect it was set with: only a defect kept for the test can be passed.
        if not with_test:
            entry["splitCounts"] = dict(train=0, val=len(rows) - missed, test=missed)
        write(FILES[task], [dict(photoId=pid, name=name, label="defect" if bad else "good", split="test" if passed or pid in held else "val",
                                 groupKey=None, partId=None, score=.05 if passed else .9 if bad else .1, polygons=[])
                            for pid, name, bad, passed in rows])
    else:
        seed_approved_dense_fixture(project, model, weights, monkeypatch)
        meta = json.loads((root / "model_meta.json").read_text(encoding="utf-8"))
        write_model(root, task, **meta)
        counts = lambda bad, passed: dict(found=int(bad and not passed), missed=int(passed), false=0)  # noqa: E731
        if task == "detection":
            box = [BOX["x"], BOX["y"], BOX["x"] + BOX["w"], BOX["y"] + BOX["h"], 0]
            recipe = dict(rows=[[f"/{name}", [box] if bad else [], "val", pid, name]
                                for pid, name, bad, _ in rows if pid not in held])
            if with_test:
                recipe["heldOutRows"] = [[f"/{name}", [box] if bad else [], "test", pid, name]
                                         for pid, name, bad, _ in rows if pid in held]
                rows = rows[:len(held)]
            write("getitune-input.json", recipe)
            result = dict(
                split="val", usedForSelection=True, perClass=dict(scratch=dict(found=DEFECTS - missed, missed=missed, false=0)),
                mistakes=[dict(photoId=pid, name=name, width=64, height=64, missed=[dict(id="1", cls="scratch", **BOX)], false=[])
                          for pid, name, _, passed in rows if passed],
                boxLimit=100, truncatedPhotos=0, countsComplete=True, defectivePhotos=DEFECTS,
                validationScores=[[bad, None if passed or not bad else .9, None] for _, _, bad, passed in rows],
                photosWithMatchedDefect=DEFECTS - missed, totalPhotos=len(rows), inclusiveCutoff=True, confidenceThreshold=.5,
                defaultThreshold=.5, iouThreshold=.5, evaluatedAt="2026-12-12T00:00:00+00:00")
            if with_test:
                validation = dict(split="val", usedForSelection=True, perClass=dict(scratch=dict(found=DEFECTS, missed=0, false=0)),
                                  truncatedPhotos=0, countsComplete=True, defectivePhotos=DEFECTS,
                                  photosWithMatchedDefect=DEFECTS, totalPhotos=len(recipe["rows"]))
                result.update(split="test", usedForSelection=False, testScores=result["validationScores"], validation=validation,
                              validationScores=[[bool(r[1]), .9 if r[1] else None, None] for r in recipe["rows"]])
            write(FILES[task], result)
        else:
            region = dict(BOX, cls="scratch", area=121)
            write(FILES[task], [dict(
                inferenceSeconds=.01, photoId=pid, name=name, split="test" if pid in held else "val", width=64, height=64,
                maskClasses=["scratch"], predictionKey=None,
                perClass=dict(scratch=dict(counts(bad, passed), intersection=121 * (bad and not passed), union=121 * bad)),
                foundRegions=[region] if bad and not passed else [], missedRegions=[region] if passed else [], falseRegions=[],
                defective=bad, score=.9 if bad and not passed else 0.) for pid, name, bad, passed in rows])
    entry.update(measured_files(root))
    with store.transaction(project) as state:
        if task in ("detection", "segmentation"):
            entry["signature"] = detection.signature(state)
        store.add_job(state, model, "training", last_state="done", manifestDigest=model_manifests.freeze(project, state, {}), **entry)


def harm(project, change, model=HARMED):
    """``change(entry, root)`` damages the stored results of the model. Nobody has read them since."""
    with store.edit_job(project, model) as entry:
        change(entry, Path(project["models_dir"]) / model)
