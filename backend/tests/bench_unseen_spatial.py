"""Opt-in preview timing. Real originals under the server fixture, two models with stored evaluations."""
from contextlib import closing
import hashlib
from io import BytesIO
import os
import sqlite3
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import store, unseen_comparison as unseen, unseen_spatial as spatial
from backend.tests.stored_result_models import HARMED, WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import png, server  # noqa: F401


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_twenty_thousand_unseen(two, task, monkeypatch):
    api, base, project = two(task)
    root = store.photos_dir(project)
    with store.transaction(project) as state:
        originals = list(state["photos"].values())
        examples = [originals[-1], originals[0]]
        for i in range(20000):
            name = f"unseen-{i}.png"
            data = png(shade=150 + i // 4096, dot=i)
            (root / name).write_bytes(data)
            state["photos"][store.new_photo_id()] = dict(
                examples[i % 2], file=name, name=name, sha256=hashlib.sha256(data).hexdigest(),
                added_at=5000. + i, split=None)
    opened = Path.open

    def records_only(path, *args, **kwargs):
        assert not path.is_relative_to(root)
        return opened(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", records_only)
    before = os.getloadavg()[0]
    times = []
    for _ in range(4):
        start = perf_counter()
        preview = api.get(base + "/models/unseen", params=dict(first=WHOLE, second=HARMED)).raise_for_status().json()
        times.append(round(perf_counter() - start, 4))
        assert preview["good"] == preview["defects"] == 10000
    print(task, "load", before, os.getloadavg()[0], "seconds", times)

    # Seed one saved difference, keeping the complete report basis and stamps. No inference in this timing.
    models = [WHOLE, HARMED]
    plan = unseen.plan(None, project, models)
    pid, photo = next(iter(plan.basis["photos"].items()))
    report = dict(basis=plan.basis, revision=plan.revision, stamps=plan.stamps, good=10000, defects=10000,
                  result=dict(differences=[dict(photoId=pid)]))
    drawing = dict(width=64, height=64, truth=[], found=[], missed=[], wrong=[])
    with closing(sqlite3.connect(unseen.path_of(project))) as db, db:
        db.execute("CREATE TABLE reports(pair PRIMARY KEY,body)")
        db.execute("CREATE TABLE localized(basis,photo,answer,drawing,PRIMARY KEY(basis,photo))")
        db.execute("INSERT INTO reports VALUES(?,?)", (unseen.pair(models), unseen.encoded(report)))
        for mid in models:
            db.execute("INSERT INTO localized VALUES(?,?,?,?)", (unseen.basis_key(plan.basis, mid),
                       unseen.spatial_key(photo), b"{}", unseen.encoded(drawing)))
    times = []
    before = os.getloadavg()[0]
    for _ in range(4):
        start = perf_counter()
        result = api.get(base + "/models/unseen", params=dict(first=WHOLE, second=HARMED, photoId=pid,
                         revision=plan.revision)).raise_for_status().json()
        times.append(round(perf_counter() - start, 4))
        assert len(result["drawings"]) == 2
    print(task, "open", before, os.getloadavg()[0], "seconds", times)


def test_two_thousand_large_masks(two, monkeypatch, tmp_path):
    """Measure storage only. Reuse two shapes computed by the evaluator on full-sized pixels."""
    _, _, project = two("segmentation")
    root = store.photos_dir(project)
    size = (2448, 2048)
    image = Image.new("RGB", size, (75, 120, 65))
    masks = np.zeros(size[::-1], np.uint8)
    masks[800:1110, 1100:1375] = 1
    masks[830:1020, 1200:1325] = 0
    classes = ["background", "scratch"]
    details = dict(maskPng=spatial._png(Image.fromarray(masks)), width=size[0], height=size[1],
                   maskClasses=classes[1:], defectPixels={"scratch": int(masks.sum())})
    original_load = os.getloadavg()[0]
    with store.transaction(project) as state:
        first = next(iter(state["photos"].values()))
        for i in range(2000):
            image.putpixel((i, 0), (210, 210, 210))
            out = BytesIO()
            image.save(out, format="PNG", compress_level=1)
            data = out.getvalue()
            name = f"shape-{i}.png"
            (root / name).write_bytes(data)
            state["photos"][store.new_photo_id()] = dict(
                first, **details, file=name, name=name, sha256=hashlib.sha256(data).hexdigest(),
                added_at=5000.+i, split=None)
        state["review_threshold"] = .5
    predictions = {pos: np.roll(masks, pos, axis=1) for pos in (0, 500)}
    samples = {(pos, cutoff): spatial.areas(image, details, pred, pred * .9, classes, cutoff, None)
               for pos, pred in predictions.items() for cutoff in (.5, .7)}

    class Runtime:
        def __init__(self, mid):
            self.mid = mid

        def load_files(self, files):
            self.meta = files.json("model_meta.json")

    def measure(project, state, runtime, photo, data, mapping):
        number = int(photo["name"].split("-")[1].split(".")[0])
        pos = 500 if runtime.mid == HARMED and number % 10 == 0 else 0
        return samples[pos, state["review_threshold"]]

    models = [WHOLE, HARMED]
    monkeypatch.setattr(unseen.inspection, "open_runtime", lambda project, mid: Runtime(mid))
    monkeypatch.setattr(spatial, "measure", measure)
    plan = unseen.plan(None, project, models)
    assert len(plan.basis["photos"]) == 2000
    old = tmp_path / "before.sqlite"
    with closing(sqlite3.connect(old)) as db, db:
        db.execute("CREATE TABLE localized(basis,photo,answer,drawing,PRIMARY KEY(basis,photo))")
        db.execute("CREATE TABLE reports(pair PRIMARY KEY,body)")
        calls = {}
        for mid in models:
            calls[mid] = {}
            for pid, photo in plan.basis["photos"].items():
                row, drawing = measure(project, plan.state, Runtime(mid), photo, None, None)
                calls[mid][pid] = row
                db.execute("INSERT INTO localized VALUES(?,?,?,?)", (unseen.basis_key(plan.basis, mid),
                           unseen.spatial_key(photo), unseen.encoded(row),
                           unseen.encoded(dict(drawing, mask=details["maskPng"]))))
        report = dict(basis=plan.basis, stamps=plan.stamps, excluded={},
                      result=unseen.summarize(plan.basis["photos"], calls, True))
        db.execute("INSERT INTO reports VALUES(?,?)", (unseen.pair(models), unseen.encoded(report)))
    path = unseen.path_of(project)
    sizes = [old.stat().st_size]
    for cutoff in (.5, .7):
        with store.transaction(project) as state:
            state["review_threshold"] = cutoff
        current = unseen.plan(None, project, models)
        unseen.evaluate(None, project, unseen.UnseenRequest(models=models, revision=current.revision), None)
        sizes.append(path.stat().st_size)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT count(*),count(drawing) FROM localized").fetchone() == (4000, 400)
    print("2000 masks", original_load, os.getloadavg()[0], "bytes old, current, changed", sizes)
