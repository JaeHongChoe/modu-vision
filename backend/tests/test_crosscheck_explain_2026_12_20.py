"""Read-only evidence map contract. Each case reproduces a reviewed failure."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import gc
import io
import json
from pathlib import Path
import threading
import time
import weakref

import anyio
from fastapi.testclient import TestClient
import httpx
import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from PIL import Image
import pytest

from backend.api.v2 import explanations as api_maps, image_cache, inspection
from backend.api.v2 import lifecycle, model_manifests, store
from backend.engine import class_activation as cam, inspection_session, linear_head_map as linear, model_files
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import DESIGNATED, project_of, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401

JOB = "job_map"
PID = "p_" + "1" * 32


def graph(root, cell=0, *, reciprocal=False):
    """Red in one quadrant votes NG, the opposite quadrant votes OK."""
    root.mkdir(exist_ok=True, parents=True)
    def value(name, shape):
        return helper.make_tensor_value_info(name, TensorProto.FLOAT, shape)

    w = np.zeros((2, 12), dtype=np.float32)
    w[0, cell] = w[1, 3 - cell] = 1
    w[0, 2] = .25  # asymmetric context separates a rotated NG map from an OK map
    nodes = [helper.make_node("AveragePool", ["x"], ["pool"], kernel_shape=[2, 2], strides=[2, 2]),
             helper.make_node("Flatten", ["pool"], ["flat"]),
             helper.make_node("Gemm", ["flat", "W"], ["logits"], transB=1)]
    outputs = [value("logits", [1, 2])]
    tensors = [numpy_helper.from_array(w, "W")]
    if reciprocal:
        tensors.append(numpy_helper.from_array(np.arange(8, dtype=np.float32).reshape(1, 2, 2, 2), "saliency_map"))
        outputs.append(value("saliency_map", [1, 2, 2, 2]))
    spec = helper.make_graph(nodes, "quadrants", [value("x", [1, 3, 4, 4])], outputs, tensors)
    name = "classifier-cam.onnx" if reciprocal else "classifier.onnx"
    onnx.save(helper.make_model(spec, opset_imports=[helper.make_opsetid("", 17)], ir_version=8), root / name)
    (root / "model_meta.json").write_text(json.dumps(dict(engine="frozen_classifier", classes=["NG", "OK"],
        task="classification", input_size=[4, 4], mean=[0] * 3, std=[1] * 3)))
    return Classifier(root)


def seed(app, api):
    pid = create(api, "위치 검증")
    base = "/api/v2/projects/" + pid
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    api.patch(base, json={"normalLabel": "OK"}).raise_for_status()
    project = project_of(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, JOB, "training", last_state="done")
        state.update(activeModelId=JOB, designationHistory=[dict(DESIGNATED, modelId=JOB)])
    return project, base, graph(Path(project["models_dir"]) / JOB)


def inspected(app, api, monkeypatch):
    project, base, model = seed(app, api)
    with monkeypatch.context() as patch:
        stand_in(patch, lambda _: dict(prediction="NG", confidence=.9, verdict="REVIEW", reason="low_confidence"))
        run = upload(api, base, ["a.png", "b.png"], model=JOB)
        assert terminal(api, run)["reviewCount"] == 2
    root = inspection.home(project) / run.split("/")[-1]
    return project, model, root, run + "/photos/1/explanation"


@pytest.fixture
def case(server, monkeypatch):
    return (server[1], *inspected(*server, monkeypatch))


def test_no_hold_writes_on_legacy_run(case):
    api, _, _, root, url = case
    # As in the old-input migration tests, emulate a pre-upgrade inspection.
    Image.new("I;16", (16, 16)).save(root / "2", format="TIFF")
    with inspection.connection(root) as db:
        db.execute("UPDATE photos SET decision='OK' WHERE id=2")
        db.execute("DROP INDEX invalidated_input_ids")
        before = db.execute("SELECT count(*) FROM evidence WHERE json_extract(details, '$.needsReview')=1").fetchone()[0]
    assert api.get(url).json()["reasonCode"] == "no_prediction"
    assert api.get(url + ".png").status_code == 422
    with inspection.connection(root) as db:
        after = db.execute("SELECT count(*) FROM evidence WHERE json_extract(details, '$.needsReview')=1").fetchone()[0]
    assert after == before
    inspection.inspection_counts.ensure(root)
    with inspection.connection(root) as db:
        assert inspection.inspection_counts.invalidated_review_count(db) == 1


def test_map_does_not_launch_inspection(server, monkeypatch):
    app, api = server
    project, base, _ = seed(app, api)
    with monkeypatch.context() as patch:
        stand_in(patch, lambda _: dict(prediction="OK", confidence=.98, verdict="REVIEW"))
        patch.setattr(inspection, "launch", lambda *args: None)
        run = upload(api, base, ["a.png"], model=JOB)
    root = inspection.home(project) / run.split("/")[-1]
    launched = threading.Event()
    work = inspection.work

    def observe(*args):
        launched.set()
        return work(*args)

    with monkeypatch.context() as patch:
        patch.setattr(inspection, "work", observe)
        stand_in(patch, lambda _: dict(prediction="OK", confidence=.98, verdict="REVIEW"))
        assert inspection.registered_job(project, root.name)["state"] == "accepted"
        url = run + "/photos/1/explanation"
        assert api.get(url).json()["reasonCode"] == "no_prediction"
        assert api.get(url + ".png").status_code == 422
        assert inspection.registered_job(project, root.name)["state"] == "accepted"
        triggered = launched.wait(1)
        summary = terminal(api, run)  # clean up even if the map no longer starts work
        if summary["state"] not in ("completed", "needs_review") or summary["reviewCount"] != 1:
            raise RuntimeError(summary["state"])
    assert not triggered and launched.is_set()


def test_non_interruptible_step_respects_deadline(tmp_path, monkeypatch):
    model = graph(tmp_path)
    real = cam.linear_map

    def slow(*args):
        value = real(*args)
        time.sleep(.35)
        return value

    monkeypatch.setattr(cam, "linear_map", slow)
    start = time.monotonic()
    outcome = cam.explain(model, Image.new("RGB", (8, 8), "white"), seconds=.1)
    elapsed = time.monotonic() - start
    assert elapsed < .25 and outcome.reason in {"time_limit", "busy"}
    assert cam._slot.acquire(timeout=3)
    cam._slot.release()


def test_single_map_slot_includes_image_decode(tmp_path, monkeypatch):
    model = graph(tmp_path)
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "cache")
    # 3 compressed images, 6 MP each. Hold the first decoded copy until another enters.
    stream = io.BytesIO()
    Image.new("RGB", (3000, 2000), "white").save(stream, "JPEG")
    real = api_maps.ImageOps.exif_transpose
    second, guard = threading.Event(), threading.Lock()
    active = peak = 0

    def observe(source):
        nonlocal active, peak
        result = real(source)
        with guard:
            active += 1
            peak = max(active, peak)
            if active > 1:
                second.set()
        second.wait(.5)
        with guard:
            active -= 1
        return result

    monkeypatch.setattr(api_maps.ImageOps, "exif_transpose", observe)
    with ThreadPoolExecutor(3) as workers:
        list(workers.map(lambda i: api_maps._png(str(i), model, stream.getvalue(), "NG"), range(3)))
    assert peak == 1


def test_unsupported_cache_releases_images(tmp_path, monkeypatch):
    model = graph(tmp_path)
    path = tmp_path / "classifier.onnx"
    spec = onnx.load(path)
    spec.graph.node[-1].output[0] = "raw"
    spec.graph.node.append(helper.make_node("Softmax", ["raw"], ["logits"]))
    onnx.save(spec, path)
    monkeypatch.setattr(linear, "_explainers", {})
    monkeypatch.setattr(cam.logging.getLogger(cam.__name__), "disabled", True)
    refs = []
    for i in range(8):
        image = Image.new("RGB", (64, 64), (i, 0, 0))
        refs.append(weakref.ref(image))
        assert cam.explain(model, image).reason == "unsupported_model"
        del image
    gc.collect()
    assert sum(ref() is not None for ref in refs) == 0


def test_cache_is_reclaimable(case, tmp_path, monkeypatch):
    api, project, _, _, url = case
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path)
    api.get(url).raise_for_status()
    files = set(tmp_path.iterdir())
    assert files and files <= set(lifecycle.model_cache_files(project, [JOB]))
    monkeypatch.setattr(image_cache, "MAP_COUNT", 2)
    monkeypatch.setattr(image_cache, "MAP_BYTES", 10)
    for i, length in enumerate([4, 4, 1, 10]):
        image_cache.write_map(image_cache.map_path(store.v2_dir(project), JOB, str(i)), bytes(length))
        entries = list(lifecycle.model_cache_files(project, [JOB]))
        assert len(entries) == [1, 2, 2, 1][i]
        assert sum(p.stat().st_size for p in entries) <= 10


def test_cache_write_failure_is_plain_reason(case, monkeypatch):
    api, _, _, _, url = case

    def full(*args):
        raise OSError("cache full")

    monkeypatch.setattr(image_cache, "write", full)
    response = TestClient(api.app, headers=api.headers, raise_server_exceptions=False).get(url)
    assert response.status_code == 200 and response.json()["reason"] and not response.json()["available"]


def test_deleted_metadata_is_plain_reason(case):
    api, _, model, _, url = case
    (model.root / "model_meta.json").unlink()
    response = TestClient(api.app, headers=api.headers, raise_server_exceptions=False).get(url)
    assert response.status_code == 200 and not response.json()["available"] and response.json()["reason"]


def test_inflight_swap_cannot_publish_old_map(case, monkeypatch):
    api, _, model, _, url = case
    original = api_maps.explain
    changed = []

    def swap(*args, **kwargs):
        result = original(*args, **kwargs)
        changed.append(graph(model.root, 1))
        return result

    with monkeypatch.context() as patch:
        patch.setattr(api_maps, "explain", swap)
        assert not api.get(url).json()["available"]
    new = cam.explain(changed[0], Image.open(io.BytesIO(png())), "NG")
    expected = cam.overlay(new.grid, (64, 64))
    reply = api.get(url + ".png")
    assert reply.status_code == 422 or reply.content == expected


def test_model_tombstone_blocks_cached_map(case):
    api, project, _, _, url = case
    assert api.get(url).json()["available"]
    with store.edit_job(project, JOB) as job:
        job["deletedAt"] = "2026-12-20T00:00:00Z"
    assert not api.get(url).json()["available"]


def test_tiled_run_access_and_deleted_photo(team, monkeypatch):
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    assert owner.get(url).json()["available"] and owner.get(url + ".png").is_success
    with store.transaction(project) as state:
        state["accessMode"] = "assigned"
    outsider = TestClient(app, base_url=owner.base_url)
    login(outsider, "member")
    assert outsider.get(url).status_code == outsider.get(url + ".png").status_code == 404
    (root / "1").unlink()
    assert owner.get(url).json()["reasonCode"] == "unreadable"
    assert owner.get(url + ".png").status_code == 422


def test_cam_does_not_record_inspection_runtime(tmp_path):
    graph(tmp_path)
    model = graph(tmp_path, reciprocal=True)
    before = inspection_session.usage(tmp_path)
    outcome = cam.explain(model, Image.new("RGB", (4, 4), "white"))
    assert outcome.grid is not None
    assert inspection_session.usage(tmp_path) == before


def saved_result(app, api, monkeypatch, mode):
    project, base, model = seed(app, api)
    photo = dict(file="quadrants.png", label="OK", split="test")
    source = store.photo_path(project, photo)
    source.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (80, 40), (80, 0, 0))
    image.paste((180, 0, 0), (0, 0, 40, 20))
    image.paste((255, 0, 0), (40, 20, 80, 40))
    exif = Image.Exif()
    if mode == "rotation":
        exif[274] = 3
    image.save(source, exif=exif)
    photo["sha256"] = store.sha256_file(source)
    state = dict(photos={PID: photo})
    if mode == "mask":
        state["inspectionRegion"] = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask")
    digest = model_manifests.freeze(project, state, {})
    frozen = model_manifests.directory(project, digest) / "photos"
    path = frozen / "OK" / photo["file"]
    rows = [[str(path), "OK", "test"]]
    saved = model.evaluate(frozen, rows=rows)["test_predictions"][0]["predicted_class"]
    with store.edit_job(project, JOB) as job:
        job.update(manifestDigest=digest, frozenSource=str(frozen), photos={"OK/quadrants.png": PID},
                   evaluation=dict(split="test", heldOut=mode == "automatic", readUpright=mode == "rotation",
                                   # A real evaluation records which model files gave its answers.
                                   modelFiles=model_files.fingerprint(model.root),
                                   predictionRows=[dict(photoId=PID, prediction=saved)]))
        if mode == "automatic":
            job.update(validationOnly=True, searchId="search")
    # Automatic candidates train without the test row. Evaluation opens it from the frozen manifest.
    recipe = dict(rows=[] if mode == "automatic" else rows)
    (model.root / "getitune-input.json").write_text(json.dumps(recipe))
    monkeypatch.setattr(api_maps.routes, "_job_view", lambda *args, **kwargs: {"state": "done"})
    url = f"{base}/models/{JOB}/explanations/photos/{PID}"
    return project, model, path, saved, url


@pytest.mark.parametrize("mode", ["mask", "rotation"])
def test_result_explains_saved_pixels_and_class(server, monkeypatch, mode):
    _, model, path, saved, url = saved_result(*server, monkeypatch, mode)
    with Image.open(path) as photo:
        # The evaluation read the photo upright, so the map explains the upright pixels.
        reference = cam.overlay(cam.explain(model, photo, saved).grid, photo.size)
    targets = []

    def observe(*args, **kwargs):
        outcome = cam.explain(*args, **kwargs)
        targets.append(outcome.target)
        return outcome

    monkeypatch.setattr(api_maps, "explain", observe)
    reply = server[1].get(url + "/map.png")
    reply.raise_for_status()
    assert targets == [saved]
    assert reply.content == reference, (mode, saved, targets)


def test_stored_class_overrides_argmax_and_missing_class_is_unavailable(server, monkeypatch):
    project, model, path, saved, url = saved_result(*server, monkeypatch, "plain")
    other = next(label for label in model.metadata["classes"] if label != saved)
    with store.edit_job(project, JOB) as job:
        job["evaluation"]["predictionRows"][0]["prediction"] = other
    with Image.open(path) as image:
        expected = cam.overlay(cam.explain(model, image, other).grid, image.size)
    assert server[1].get(url + "/map.png").content == expected
    with store.edit_job(project, JOB) as job:
        del job["evaluation"]["predictionRows"][0]["prediction"]
    assert server[1].get(url).json()["reasonCode"] == "no_prediction"


def test_completed_automatic_evaluation_has_maps(server, monkeypatch):
    from backend.api.v2.automatic_training import evaluation_rows

    project, model, _, _, url = saved_result(*server, monkeypatch, "automatic")
    state = model_manifests.model_state(project, JOB)
    assert len(evaluation_rows(project, state["jobs"][JOB])) == 1
    assert PID in {row["photoId"] for row in api_maps.result_photos(project, model, JOB, state)}
    assert server[1].get(url).json()["available"]
    state["jobs"][JOB]["evaluation"]["heldOut"] = False
    assert not api_maps.result_photos(project, model, JOB, state)


def test_deleted_result_photo_has_reason(server, monkeypatch):
    project, _, path, _, url = saved_result(*server, monkeypatch, "plain")
    api = server[1]
    assert api.get(url).json()["available"]
    model_manifests.object_path(project, store.sha256_file(path)).unlink()
    response = api.get(url)
    assert response.status_code == 200 and response.json()["reasonCode"] == "unreadable"


def test_cached_result_checks_project_membership(team, monkeypatch):
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, _, _, url = saved_result(app.state.core, owner, monkeypatch, "plain")
    assert owner.get(url).json()["available"] and owner.get(url + "/map.png").is_success
    with store.transaction(project) as state:
        state["accessMode"] = "assigned"
    outsider = TestClient(app, base_url=owner.base_url)
    login(outsider, "member")
    assert outsider.get(url).status_code == outsider.get(url + "/map.png").status_code == 404


def test_two_class_sums_match_original_and_ignore_unused_quadrants(tmp_path):
    model = graph(tmp_path)
    image = Image.new("RGB", (4, 4), "white")
    first = cam.explain(model, image, "NG")
    image.paste((0, 0, 0), (2, 0, 4, 2))
    pixels = cam.model_pixels(model, image)
    graph_model = linear.explainer(model.root / "classifier.onnx")
    _, features = graph_model.run(pixels)
    maps = linear.class_maps(graph_model.head, features)
    actual = model.session.run(None, {"x": pixels})[0][0]
    np.testing.assert_allclose(maps.sum((1, 2)) + graph_model.head.bias, actual)
    again = cam.explain(model, image, "NG")
    np.testing.assert_array_equal(again.grid, first.grid)
    assert not again.grid[:2, 2:].any()


def test_pointing_game_uses_actual_peak():
    from backend.tests.explanation_synthetic import peak_hit

    grid = np.zeros((12, 12), np.uint8)
    grid[2, 2] = 255
    grid[7:10, 7:10] = 100
    hit, _ = peak_hit(grid, (20, 20, 30, 30), (120, 120))
    assert hit


def test_measurement_follows_predicted_label(tmp_path):
    from scripts.rebuild.measure_explanation_maps import measure
    from backend.tests.explanation_synthetic import peak_hit

    model = graph(tmp_path)
    image = Image.new("RGB", (40, 40))
    image.paste((150, 0, 0), (0, 0, 20, 20))
    image.paste((255, 0, 0), (20, 20, 40, 40))
    box = (5, 5, 15, 15)
    result = measure(model, [(image, box)])
    displayed = cam.explain(model, image)
    assert result["calledDefective"] == 0 and displayed.target == "OK"
    assert result["pointingRate"] == float(peak_hit(displayed.grid, box, image.size)[0])


def test_waiting_for_maps_leaves_inspection_capacity(case, monkeypatch):
    api, _, _, _, url = case
    run = url.split("/photos/")[0]
    slot = threading.BoundedSemaphore(1)
    slot.acquire()
    monkeypatch.setattr(cam, "_slot", slot)
    monkeypatch.setenv("MODU_EXPLANATION_SECONDS", "2")
    calls = 0
    waiting = threading.Event()
    real = slot.acquire

    def count(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            waiting.set()
        return real(**kwargs)

    monkeypatch.setattr(slot, "acquire", count)

    async def probe():
        # Scale the worker pool down instead of sending dozens of requests.
        limiter = anyio.to_thread.current_default_thread_limiter()
        limiter.total_tokens = 2
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                    base_url=api.base_url, headers=api.headers) as client:
            requests = [asyncio.create_task(client.get(url.replace("/1/", f"/{i}/"))) for i in (1, 2)]
            try:
                assert await asyncio.to_thread(waiting.wait, 1)
                status = asyncio.create_task(client.get(run))
                done, _ = await asyncio.wait([status], timeout=.4)
                replies = await asyncio.wait_for(asyncio.gather(*requests), timeout=.4)
                assert all(r.json()["reasonCode"] == "busy" for r in replies)
            finally:
                slot.release()
                await asyncio.gather(*requests)
            (await status).raise_for_status()
            return bool(done)

    assert asyncio.run(probe())


def test_result_get_preserves_job_record(server, monkeypatch):
    app, api = server
    project, _, _ = seed(app, api)
    with store.edit_job(project, JOB) as job:
        job["last_state"] = "running"
    monkeypatch.setattr(api_maps.routes, "_training_view", lambda *args: dict(state="done", stage="done"))
    monkeypatch.setattr(api_maps.routes.model_timing, "after_training", lambda *args: None)
    # Even an unavailable photo must not be a training status poll.
    api.get(f"/api/v2/projects/{project['id']}/models/{JOB}/explanations/photos/{PID}")
    assert store.job_entry(project, JOB)["last_state"] == "running"


def test_current_review_order_scores_and_receipt_survive_success_and_failure(case, monkeypatch):
    api, _, _, root, url = case
    run = url.split("/photos/")[0]

    def snapshot():
        summary = api.get(run).json()
        ordered = api.get(run + "/photos?order=defect").json()["items"]
        with inspection.connection(root) as db:
            evidence = [tuple(row) for row in db.execute("SELECT * FROM evidence ORDER BY pid")]
            stored = [tuple(row) for row in db.execute("SELECT * FROM photos ORDER BY id")]
        return summary["counts"], summary["policyRevision"], ordered, evidence, stored

    before = snapshot()
    assert api.get(url).json()["available"]
    assert api.get(url + ".png").is_success
    monkeypatch.setattr(api_maps, "explain", lambda *a, **kw: cam.Outcome(None, None, "time_limit"))
    assert api.get(url.replace("/1/", "/2/")).json()["reasonCode"] == "time_limit"
    assert snapshot() == before
