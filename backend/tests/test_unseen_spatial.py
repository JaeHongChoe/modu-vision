"""Location differences must survive identical verdicts and identical numbers of misses."""
from contextlib import closing
import json
import sqlite3
from threading import Event
from time import perf_counter

import numpy as np
import pytest
from PIL import Image

from backend.api.v2 import (inspection_region, localization_gate, routes, store, stored_results, training_options,
                            unseen_comparison as unseen, unseen_spatial as spatial)
from backend.engine import oriented_metrics, segmentation_runtime
from backend.engine.getitune_detection import Detector
from backend.engine.oriented_geometry import RotatedBox
from backend.tests.stored_result_models import BOX, HARMED, WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import server, wait  # noqa: F401

IMAGE = Image.new("RGB", (64, 64))
LEFT = dict(BOX, cls="scratch")
RIGHT = dict(LEFT, x=35)
MARK = dict(LEFT, confidence=.8)
OTHER = dict(RIGHT, confidence=.8)


@pytest.mark.parametrize("truth,marks,misses,wrong", [
    ([LEFT], [OTHER], [0], 1),
    ([LEFT], [MARK, MARK], [], 1),
    ([LEFT, dict(LEFT, x=18)], [dict(MARK, w=20)], [1], 0),
    ([LEFT], [dict(MARK, cls="dent")], [0], 1),
])
def test_box_correspondence(tmp_path, truth, marks, misses, wrong):
    path = tmp_path / "v2" / "image.png"
    path.parent.mkdir()
    IMAGE.save(path)
    engine = object.__new__(Detector)
    engine.root = tmp_path
    engine.project = dict(project_dir=str(tmp_path))
    engine.meta = dict(classes=["scratch", "dent"], confidence=.5)
    targets = [[t["x"], t["y"], t["x"] + t["w"], t["y"] + t["h"], 0] for t in truth]
    recipe = dict(rows=[[str(path), targets, "val", "photo", path.name]])
    (tmp_path / "getitune-input.json").write_text(json.dumps(recipe))
    engine.predict = lambda im: marks
    result = engine.evaluate(.8)
    counts = result["perClass"]
    assert sum(c["missed"] for c in counts.values()) == len(misses)
    assert sum(c["false"] for c in counts.values()) == wrong
    row, drawing = spatial.boxes(IMAGE, dict(boxes=truth), marks, .8, None)
    assert row == dict(answer="NG", places=len(truth), missed=misses)
    assert len(drawing["wrong"]) == wrong


def test_different_places_with_the_same_count_come_before_verdict_only_differences():
    photos = {k: dict(defect=k != "good", name=k) for k in ("good", "two", "wrong")}
    def call(truth, marks):
        return spatial.boxes(IMAGE, dict(boxes=truth), marks, .8, None)[0]
    answers = dict(a=dict(good=call([], []), two=call([LEFT, RIGHT], [MARK]), wrong=call([LEFT], [OTHER])),
                   b=dict(good=call([], [MARK]), two=call([LEFT, RIGHT], [OTHER]), wrong=call([LEFT], [])))
    report = unseen.summarize(photos, answers, True)
    assert report["places"] == 3 and [p["name"] for p in report["differences"]] == ["two", "wrong", "good"]
    assert report["counts"]["a"]["missedPlaces"] == 2
    assert report["counts"]["a"]["wrongPlacePhotos"] == report["counts"]["b"]["missed"] == 1


def test_review_zones_do_not_hide_a_hit_or_a_miss():
    region = dict(exclude=[dict(kind="rect", points=[[.18, 0], [.29, 1]])])
    row, _ = spatial.boxes(IMAGE, dict(boxes=[LEFT]), [dict(MARK, x=11)], .8, region)
    assert row["missed"] == []
    row, _ = spatial.boxes(IMAGE, dict(boxes=[RIGHT]), [dict(MARK, x=12, w=5)], .8, region)
    assert row["answer"] == "REVIEW" and row["missed"] == [0]


def test_rotated_strict_evaluation_not_the_envelope_or_pointing():
    def turned(angle):
        box = RotatedBox(cx=30, cy=30, width=40, height=4, angle=angle)
        return dict(cls="scratch", rotated=box.model_dump(), **dict(zip("xywh", box.envelope())))
    target = turned(45)
    corner = dict(include=[dict(kind="rect", points=[[.23, .62], [.30, .69]])])
    row, _ = spatial.boxes(IMAGE, dict(boxes=[target]), [dict(target, confidence=.9)], .8, corner)
    assert row == dict(answer="NG", missed=[], places=1)
    for angle, expected in [(-45, 0), (45, 1)]:
        marks = [dict(turned(angle), confidence=.9)]
        metrics = oriented_metrics.summarize([([dict(target, category_id=1)], marks)], ["scratch"])
        row, _ = spatial.boxes(IMAGE, dict(boxes=[target]), marks, .8, None)
        assert 1 - len(row["missed"]) == expected == metrics["budgets"][0]["strictIou50Recall"]


def test_hole_and_recount_after_a_criterion_change():
    truth = np.zeros((64, 64), np.uint8)
    truth[5:40, 5:40] = 1
    truth[10:35, 10:35] = 0
    photo = dict(maskPng=spatial._png(Image.fromarray(truth)), maskClasses=["scratch"], defectPixels={"scratch": 600})
    classes = ["background", "scratch"]
    inside = np.zeros_like(truth)
    inside[10:35, 10:35] = 1
    for pred, cutoff, missed in [(inside, .5, 1), (truth, .5, 0), (truth, .9, 1)]:
        confidence = pred * .75
        evaluation = segmentation_runtime.assessment(
            [dict(segmentation_runtime.compare(truth, pred, classes, confidence), split="test")], .5)
        counted = localization_gate.counted_at(evaluation, cutoff)["photos"][0]
        row, _ = spatial.areas(IMAGE, photo, pred, confidence, classes, cutoff, None)
        assert len(row["missed"]) == missed == counted["perClass"]["scratch"]["missed"]
        assert row["answer"] == counted["verdictAtThreshold"]


@pytest.mark.parametrize("task", spatial.TASKS)
def test_job_drawings_and_changed_annotations(two, monkeypatch, task):
    api, base, project = two(task, with_test=True)
    models = [WHOLE, HARMED]
    url = base + "/models/unseen"
    params = dict(first=WHOLE, second=HARMED)
    calls = []

    class Runtime:
        overflow_score = None

        def __init__(self, mid):
            self.good = mid == WHOLE

        def load_files(self, files):
            self.meta = files.json("model_meta.json")

        def predict(self, image, minimum_score=0):
            calls.append(1)
            return [MARK if self.good else OTHER]

        def run(self, image):
            calls.append(1)
            mask = np.zeros((64, 64), np.uint8)
            x = 8 if self.good else 35
            mask[8:19, x:x+11] = 1
            return mask, mask * .8

    monkeypatch.setattr(unseen.inspection, "open_runtime", lambda project, model: Runtime(model))

    def read(**extra):
        return api.get(url, params=dict(params, **extra)).raise_for_status().json()

    def compare():
        start = api.post(url, json=dict(models=models, revision=read()["revision"])).raise_for_status()
        if start.status_code == 202:
            job = wait(api, project["id"], start.json()["id"])
            assert job["state"] == "done", job
        return read()

    with store.transaction(project) as state:
        ids = [pid for pid, p in state["photos"].items() if p["split"] == "test"]
        state["photos"][ids[-1]].update(importedImageLabels=["scratch"], reviewed=False)
        state["photos"][ids[-2]].update(reviewed=False, boxes=[LEFT])
        state["photos"][ids[-3]].update(smartProposal={"id": "pending"})
        state["review_threshold"] = .7
    now = compare()
    assert now["excluded"]["class_only"] == 1
    assert now["excluded"]["unconfirmed_marks"] == 2
    assert store.snapshot_state(project)["activeModelId"] == WHOLE
    assert now["defects"] > 0 and now["drawings"] is None
    result = now["result"]
    assert result["counts"][HARMED]["missedPlaces"] == result["counts"][HARMED]["wrongPlacePhotos"] == now["defects"]
    assert result["counts"][WHOLE]["missedPlaces"] == 0
    pid = result["differences"][0]["photoId"]
    details = read(photoId=pid, revision=now["revision"])["drawings"]
    assert details[WHOLE]["found"] and details[HARMED]["missed"]
    n = len(calls)
    assert compare()["result"] == result and len(calls) == n
    with store.transaction(project) as state:
        if task == "detection":
            state["photos"][pid]["boxes"][0]["x"] = 35
        else:
            state["review_threshold"] = .95
    assert read()["stale"]
    assert api.get(url, params=dict(params, photoId=pid, revision=now["revision"])).status_code == 409


def test_the_review_band_never_counts_as_finding_a_place_or_passing_the_part():
    row, _ = spatial.boxes(IMAGE, dict(boxes=[LEFT]), [MARK], .9, None)
    assert row == dict(answer="REVIEW", missed=[0], places=1)
    report = unseen.summarize(dict(one=dict(name="example", defect=True)), dict(a=dict(one=row)), True)
    counts = report["counts"]["a"]
    assert counts["missed"] == counts["wrongPlacePhotos"] == 0
    assert counts["review"] == counts["missedPlaces"] == 1


def test_an_area_with_its_only_match_in_a_review_zone_is_still_found():
    truth = np.zeros((64, 64), np.uint8)
    truth[5:25, 5:25] = 1
    pred = np.zeros_like(truth)
    pred[5:25, 12:25] = 1
    photo = dict(maskPng=spatial._png(Image.fromarray(truth)), maskClasses=["scratch"], defectPixels={"scratch": 400})
    region = dict(exclude=[dict(kind="rect", points=[[.18, 0], [.5, 1]])])
    row, _ = spatial.areas(IMAGE, photo, pred, pred * .9, ["background", "scratch"], .8, region)
    assert row == dict(answer="REVIEW", missed=[], places=1)


@pytest.mark.parametrize("task,case,expected", [
    ("detection", "band", "REVIEW"), ("detection", "outside", "REVIEW"),
    ("detection", "turned", "NG"), ("detection", "overflow", "REVIEW"),
    ("detection", "missing", "OK"), ("detection", "masked", "REVIEW"),
    ("segmentation", "outside", "REVIEW"), ("segmentation", "peak", "NG"),
    ("segmentation", "masked", "REVIEW"), ("segmentation", "grey", "REVIEW"), ("segmentation", "band", "REVIEW"),
])
def test_same_answer_as_an_inspection(two, task, case, expected):
    api, base, project = two(task)
    state = store.snapshot_state(project)
    photo = next(p for p in state["photos"].values() if p.get("boxes") or p.get("defectPixels"))
    if case == "grey":
        photo = next(p for p in state["photos"].values() if not p.get("defectPixels"))
    data = store.photo_path(project, photo).read_bytes()
    region = dict(exclude=[dict(kind="rect", points=[[0, 0], [.4, 1]],
                                handling="mask" if case in ("masked", "grey") else "review")])
    if case == "turned":
        region = dict(include=[dict(kind="rect", points=[[.23, .62], [.30, .69]])])
    state[inspection_region.KEY] = region if case != "band" else None
    state["review_threshold"] = .5
    marks = [dict(MARK, confidence=.4 if case == "band" else .9)]
    if case == "turned":
        b = RotatedBox(cx=30, cy=30, width=40, height=4, angle=45)
        marks = [dict(MARK, rotated=b.model_dump(), **dict(zip("xywh", b.envelope())))]
    if case == "missing":
        marks = []
    seen = []

    class Runtime:
        meta = dict(classes=["background", "scratch"] if task == "segmentation" else ["scratch"], confidence=.5)
        overflow_score = .85 if case == "overflow" else None

        def saved_evaluation(self, override):
            saved = stored_results.file(project, WHOLE, "detection_evaluation.json")
            assert saved["confidenceThreshold"] == override
            return saved

        def predict(self, image, minimum_score=0):
            seen.append(image.getpixel((9, 9)))
            return marks

        def run(self, image):
            seen.append(image.getpixel((9, 9)))
            mask = np.zeros((64, 64), np.uint8)
            mask[8:19, 8:(35 if case == "peak" else 19)] = 1
            scores = mask * .4
            if case != "band":
                scores[9, 9] = .9
            return mask, scores

    runtime = Runtime()
    result = routes._predict(None, project, WHOLE, data, photo["file"], policy_state=state, runtime=runtime)
    raw = training_options.model_verdict(result)
    if result.get("reason") == "outside_inspection_region":
        assert result["verdict"] == "REVIEW"
        if task == "segmentation":
            assert raw == "NG"  # model_verdict alone loses the region decision on an area
        raw = result["verdict"]
    assert raw == expected
    if case in ("masked", "overflow"):
        with pytest.raises(spatial.NotCounted, match="masked_label" if case == "masked" else "box_limit"):
            spatial.measure(project, state, runtime, photo, data, {"scratch": "scratch"})
        if case == "masked":
            assert seen == [(128, 128, 128)]
        return
    row, _ = spatial.measure(project, state, runtime, photo, data, {"scratch": "scratch"})
    assert row["answer"] == raw
    assert seen[0] == seen[1]
    if case == "missing":
        assert row["missed"] == [0]
    if case == "grey":
        assert seen == [(128, 128, 128)] * 2


def test_preview_during_large_writes_and_restart_after_stop(two, monkeypatch):
    api, base, project = two("segmentation", with_test=True)
    url = base + "/models/unseen"
    models = [WHOLE, HARMED]
    entered, leave = Event(), Event()
    calls = []

    class Runtime:
        def load_files(self, files):
            self.meta = files.json("model_meta.json")

    def measure(project, state, runtime, photo, data, mapping):
        calls.append(photo["file"])
        if len(calls) == 7:
            entered.set()
            assert leave.wait(30)
        count = int(bool(photo["defectPixels"]))
        return dict(answer="NG", places=count, missed=[]), dict(predicted="a" * 1_000_000)

    monkeypatch.setattr(unseen.inspection, "open_runtime", lambda *args: Runtime())
    monkeypatch.setattr(spatial, "measure", measure)

    def read():
        return api.get(url, params=dict(first=WHOLE, second=HARMED)).raise_for_status().json()

    first = read()
    body = dict(models=models, revision=first["revision"])
    path = unseen.path_of(project)
    try:
        job = api.post(url, json=body).raise_for_status().json()
        assert entered.wait(10)
        assert path.stat().st_size > 5_000_000
        start = perf_counter()
        assert read()["result"] is None
        assert perf_counter() - start < 1
        api.post(url + "/stop", json=body).raise_for_status()
    finally:
        leave.set()
    assert wait(api, project["id"], job["id"])["code"] == "unseen_stopped"
    job = api.post(url, json=body).raise_for_status().json()
    assert wait(api, project["id"], job["id"])["state"] == "done"
    assert len(calls) == 2 * (first["good"] + first["defects"])
    assert not read()["result"]["differences"]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(drawing) FROM localized").fetchone()[0] == 0
    assert path.stat().st_size < 5_000_000
