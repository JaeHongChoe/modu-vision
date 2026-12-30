"""Per-photo processing time (competitor gap a5, wave 1-D): measured on this server, never estimated, and always kept
with the device and photo size it was measured on.

One real CPU training (smoke profile) gives a model whose verdict path really runs; the automatic measurement after
training, the explicit measurement and the comparison all time that path.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import model_timing, store
from backend.tests.test_api_v2 import create, imported, wait


def test_summary_uses_measured_times_names_device_and_photo_sizes(monkeypatch):
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")
    record = model_timing.summarize("job_x", [0.010, 0.012, 0.011, 0.050], [(64, 64), (64, 64), (128, 96), (32, 32)],
                                    source="measurement", warmup=2, input_size=[224, 224], actor="kim", load=0.25)
    assert record["photos"] == 4 and record["warmup"] == 2
    assert record["medianMs"] == 11.5 and record["minMs"] == 10.0 and record["maxMs"] == 50.0
    assert record["p95Ms"] == 50.0 and record["meanMs"] == 20.75
    assert record["device"]["kind"] == "cpu" and record["device"]["provider"] == "CPUExecutionProvider"
    assert record["photoSize"] == {"width": 64, "height": 64} and record["photoSizesVary"] is True
    assert record["smallestPhoto"] == {"width": 32, "height": 32}
    assert record["largestPhoto"] == {"width": 128, "height": 96}
    assert record["inputSize"] == [224, 224] and record["scope"] == "server_verdict"
    assert record["serverLoad"] == 0.25 and record["measuredBy"] == "kim"
    model_timing.ModelTiming.model_validate(record)
    assert model_timing.summarize("job_x", [], [], source="measurement", warmup=0) is None


def test_the_inspection_gpu_is_named_from_the_inventory(monkeypatch):
    from backend.engine import gpu_pool
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cuda:1")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "3,5")
    monkeypatch.setattr(gpu_pool, "query", lambda kind, fields: [["3", "GPU-a", "Board A"], ["5", "GPU-b", "Board B"]])
    assert model_timing.device() == {"kind": "gpu", "name": "Board B", "provider": "CUDAExecutionProvider",
                                     "threads": None}
    monkeypatch.setattr(gpu_pool, "query", lambda kind, fields: (_ for _ in ()).throw(OSError("no nvidia-smi")))
    assert model_timing.device()["name"] is None


def test_photo_size_follows_the_exif_rotation():
    import io
    from PIL import Image
    image = Image.new("RGB", (40, 20))
    exif = image.getexif()
    exif[0x0112] = 6
    out = io.BytesIO()
    image.save(out, format="JPEG", exif=exif)
    assert model_timing.photo_size(out.getvalue()) == (20, 40)
    assert model_timing.photo_size(b"not an image") is None


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    from backend.main import create_app
    app = create_app(project_dir=str(tmp_path_factory.mktemp("v2-timing") / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    project = create(api, "처리 시간")
    imported(api, project)
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    assert started.status_code == 202, started.text
    model = started.json()["id"]
    assert wait(api, project, model)["state"] == "done"
    return app, api, project, model


def settled(api, project, model, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = api.get(f"/api/v2/projects/{project}/models/{model}/timing").json()
        if body["timing"] and not body["measuring"]:
            return body
        time.sleep(0.5)
    raise AssertionError(body)


def test_a_finished_model_is_measured_automatically_with_its_conditions(trained, monkeypatch):
    _, api, project, model = trained
    body = settled(api, project, model)
    timing = body["timing"]
    assert body["measurable"] and timing["source"] == "measurement" and timing["modelId"] == model
    assert timing["photos"] >= model_timing.MIN_PHOTOS and timing["warmup"] == model_timing.WARMUP
    assert 0 < timing["minMs"] <= timing["medianMs"] <= timing["p95Ms"] <= timing["maxMs"]
    assert timing["device"]["kind"] == "cpu" and timing["photoSize"] == {"width": 64, "height": 64}
    assert timing["measuredBy"] is None  # the server measured it, not a person
    listed = api.get(f"/api/v2/projects/{project}/models").json()["items"]
    assert next(m for m in listed if m["id"] == model)["timing"] == timing


def test_a_person_can_measure_again_and_the_record_names_them(trained):
    _, api, project, model = trained
    settled(api, project, model)
    response = api.post(f"/api/v2/projects/{project}/models/{model}/timing")
    assert response.status_code == 200, response.text
    timing = response.json()["timing"]
    assert timing["source"] == "measurement" and timing["photos"] >= model_timing.MIN_PHOTOS
    saved = next(Path(trained[0].state.project_dir).glob(f"*-{project}/models/{model}/timing.json"), None)
    assert saved is None or saved.is_file()


def test_a_comparison_reports_the_median_with_its_conditions(trained):
    _, api, project, model = trained
    settled(api, project, model)
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    assert started.status_code == 202, started.text
    second = started.json()["id"]
    assert wait(api, project, second)["state"] == "done"
    settled(api, project, second)
    # A classification comparison reuses the saved evaluation and judges nothing: no time is shown for it.
    reused = api.post(f"/api/v2/projects/{project}/models/compare", json={"models": [model, second]})
    assert reused.status_code == 200, reused.text
    assert all(r["msPerPhoto"] is None and r.get("timing") is None for r in reused.json()["models"])
    # Without a saved evaluation the comparison judges every photo and times each one.
    folder = next(Path(trained[0].state.project_dir).glob(f"*-{project}"))
    context = {"id": project, "project_dir": str(folder)}
    for job in (model, second):
        with store.edit_job(context, job) as entry:
            entry.pop("evaluation", None)
            entry.pop("comparisonScores", None)
    response = api.post(f"/api/v2/projects/{project}/models/compare", json={"models": [model, second]})
    assert response.status_code == 200, response.text
    for row in response.json()["models"]:
        assert row["timing"]["source"] == "comparison" and row["msPerPhoto"] == row["timing"]["medianMs"]
        assert row["timing"]["device"]["kind"] == "cpu" and row["timing"]["photoSize"]["width"] == 64
        assert row["timing"]["photos"] == response.json()["total"] - 1  # the first photo opens the runtime
    for comparison in (reused.json(), response.json()):
        for row in comparison["models"]:
            assert len(row["photos"]) == comparison["total"]
            assert all(isinstance(call["missed"], bool) for call in row["photos"])
            assert sum(call["missed"] for call in row["photos"]) == row["missed"]
            assert all(call["anomalyScore"] is None for call in row["photos"])
    # The explicit measurement is kept; a comparison never replaces an existing record.
    assert api.get(f"/api/v2/projects/{project}/models/{model}/timing").json()["timing"]["source"] == "measurement"


def test_unknown_models_and_unsupported_tasks_are_refused(trained):
    _, api, project, _ = trained
    assert api.get(f"/api/v2/projects/{project}/models/job_nope/timing").status_code == 404
    assert api.post(f"/api/v2/projects/{project}/models/job_nope/timing").status_code == 404


def test_batch_time_requires_a_continuous_inspection(monkeypatch):
    monkeypatch.setattr(model_timing, "_SERVER_START", 100)
    spec = dict(receivedAt=103, trial=True)
    events = [("submit", 104_000_000_000), ("start", 105_000_000_000), ("complete", 111_000_000_000)]
    sample = model_timing._batch_seconds
    assert sample(spec, events) == 8
    assert sample({}, events) is None
    assert sample(dict(spec, watch={"mode": "live"}), events) is None
    assert sample(spec, events[:-1] + [("abort", 111_000_000_000)]) is None
    assert sample(spec, events[:2] + [("pause", 106_000_000_000)] + events[2:]) is None
    monkeypatch.setattr(model_timing, "_SERVER_START", 107)
    assert sample(spec, events) is None


def test_real_completed_inspection_has_a_separate_elapsed_time(trained):
    from backend.tests.test_api_v2 import png
    from backend.tests.test_inspection_runs import terminal

    _, api, project, model = trained
    base = f"/api/v2/projects/{project}"
    url = base + f"/models/{model}"
    run = api.post(url + "/inspections/upload", files=[
        ("files", (f"{i}.png", png(), "image/png")) for i in range(3)
    ]).raise_for_status().json()
    assert terminal(api, base + "/inspections/" + run["id"])["state"] == "completed"
    latest = api.get(url + "/timing").raise_for_status().json()["recentInspections"][0]
    assert latest["photos"] == 3
    assert latest["secondsPerPhoto"] == latest["seconds"] / 3 > 0


def test_recent_inspections_limits_rows_and_checks_the_ledger_before_opening_files(monkeypatch, tmp_path):
    import json
    import sqlite3
    from contextlib import contextmanager
    from backend.api.v2 import inspection
    from backend.engine import job_store

    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE jobs(id, project_key, kind, state, created_ns, updated_ns, spec_json);
        CREATE TABLE events(job_id, seq, event, at_ns);
    """)
    monkeypatch.setattr(model_timing, "_SERVER_START", 100)
    for n in range(60):
        spec = dict(modelId="other" if n % 4 == 1 else "model", watch=n % 4 == 2, receivedAt=99 if n % 4 == 3 else 103)
        db.execute("INSERT INTO jobs VALUES(?, 'project', 'inspection', 'completed', ?, ?, ?)",
                   (str(n), 104_000_000_000, n, json.dumps(spec)))
        events = ["submit", "start", "pause", "complete"] if n >= 10 else ["submit", "start", "complete"]
        db.executemany("INSERT INTO events VALUES(?,?,?,?)",
                       [(str(n), i, event, (104+i)*10**9) for i, event in enumerate(events)])
    reads = []
    db.row_factory = lambda cursor, row: reads.append(row) or row
    opened = False

    @contextmanager
    def connection():
        nonlocal opened
        opened = True
        try:
            yield db
        finally:
            opened = False

    from types import SimpleNamespace
    monkeypatch.setattr(job_store, "ledger", lambda: SimpleNamespace(_connect=connection))
    project = dict(project_dir="project")
    monkeypatch.setattr(inspection, "home", lambda p: pytest.fail("ledger already excluded this run"))
    assert model_timing.recent_inspections(project, "model") == []
    assert [row[0] for row in reads if row[0].isdigit()] == [str(n) for n in range(59, 9, -1)]
    db.execute("DELETE FROM events WHERE job_id='56' AND event='pause'")
    visits = []
    monkeypatch.setattr(inspection, "home", lambda p: visits.append(opened) or tmp_path)
    assert model_timing.recent_inspections(project, "model") == []
    assert visits == [False]
    db.close()
