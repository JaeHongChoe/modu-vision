"""Save a confirmed detection annotation in a catalogue with distinct training manifests."""
import hashlib
import os
import time

import pytest

from backend.api.v2 import model_manifests, photo_pages, store
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of


@pytest.mark.parametrize("models,size", [(30, 2000), (10, 20000), (60, 2000)])
def test_save(server, monkeypatch, models, size):
    app, api = server
    pid = create(api, task="detection")
    project = project_of(app, pid)
    # Only annotations are saved. No image file is needed for that operation.
    monkeypatch.setattr(model_manifests, "preserve", lambda *a, **kw: None)
    with store.transaction(project) as state:
        state["labels"] = ["scratch"]
        for i in range(size):
            name, key = f"{i}.png", f"p_{i:032x}"
            state["photos"][key] = dict(id=key, file=name, name=name, revision=1, label=None,
                sha256=hashlib.sha256(name.encode()).hexdigest(), width=64, height=64, added_at=i+1.,
                split="test" if i % 2 else "val", reviewed=True,
                boxes=[dict(id="1", cls="scratch", x=2, y=2, w=5, h=5)])
        for i in range(models):
            digest = model_manifests.freeze(project, state, dict(seed=i))
            store.add_job(state, f"job_{i}", "training", last_state="done", manifestDigest=digest)
    with photo_pages.connection(project) as db:
        snapshot = store.read_state(project)
        key = next(iter(snapshot["photos"]))
        row = snapshot["photos"][key]
        row["boxes"][0]["w"] = 6
        row["revision"] += 1
        start = time.perf_counter()
        db.execute("DELETE FROM photos WHERE id=?", (key,))
        photo_pages.insert_photos(db, {key: row})
        photo_pages.write_metadata(db, project, snapshot)
        db.commit()
        print("label", models, size, "seconds", time.perf_counter() - start, "load", os.getloadavg())
    assert store.read_state(project)["photos"][key]["boxes"][0]["w"] == 6


def test_memory_of_masks(tmp_path, monkeypatch):
    """Isolate retained comparison memory. Each read returns fresh 10 KiB masks as a decoded manifest would."""
    import gc
    import tracemalloc

    def read(project, digest):
        rows = {str(i): dict(split="test", sha256=str(i), reviewed=True, maskClasses=["scratch"],
                            defectPixels=dict(scratch=50), maskPng=f"{i:010d}" + "A" * 10230)
                for i in range(20000)}
        return dict(state=dict(photos=rows))

    monkeypatch.setattr(model_manifests, "read", read)
    project = dict(project_dir=str(tmp_path), task="segmentation")
    gc.collect()
    tracemalloc.start()
    try:
        for i in range(20):
            model_manifests._projection(project, f"{i:064x}")
        gc.collect()
        live, peak = tracemalloc.get_traced_memory()
        print("segmentation retained bytes", live, "peak", peak, "load", os.getloadavg())
        assert live < 200_000_000
    finally:
        tracemalloc.stop()
