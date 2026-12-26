"""Maps of where a classification model looked: exact, deterministic, honest about what they show, and display only.

The convolutional and transformer fast classifiers are a linear head over regional average and maximum pools of
feature maps (``frozen_classifier_fit``). The tiny network here has the same head and graph pattern so the
honesty checks run everywhere in seconds; the pretrained families are measured in
``test_frozen_family_maps_find_known_defects`` when the offline feature engine is installed.
"""
import io
import json
import os
from pathlib import Path
import subprocess
import threading
import time

import numpy as np
from PIL import Image
import pytest
import torch
from torch import nn
from torch.nn import functional as F

from backend.engine import class_activation
from backend.engine.class_activation import class_map, explain, overlay, tint
from backend.engine.getitune_runtime import Classifier
from backend.engine.linear_head_map import class_maps, explainer
from backend.tests.explanation_synthetic import marker_box, peak_hit, photo

SIZE = 64
MEAN, STD = [.5, .5, .5], [.25, .25, .25]


class Tiny(nn.Module):
    """Three feature scales pooled 2x2 by average and maximum, then one linear layer, as the fast classifier."""

    def __init__(self, classes=2):
        super().__init__()
        self.stem = nn.Sequential(nn.Conv2d(3, 16, 3, 2, 1), nn.ReLU())
        self.blocks = nn.ModuleList([
            nn.Sequential(nn.Conv2d(16, 24, 3, 2, 1), nn.ReLU()),
            nn.Sequential(nn.Conv2d(24, 32, 3, 2, 1), nn.ReLU()),
            nn.Sequential(nn.Conv2d(32, 32, 3, 2, 1), nn.ReLU()),
        ])
        self.head = nn.Linear(2 * 4 * (24 + 32 + 32), classes)

    def forward(self, x):
        x, maps = self.stem(x), []
        for block in self.blocks:
            x = block(x)
            maps.append(x)
        pooled = [pool(m, 2).flatten(1) for m in maps for pool in (F.adaptive_avg_pool2d, F.adaptive_max_pool2d)]
        return self.head(torch.cat(pooled, 1))


def _tensor(images):
    pixels = np.stack([np.asarray(i, dtype=np.float32) / 255 for i in images])
    return torch.from_numpy(((pixels - np.float32(MEAN)) / np.float32(STD)).transpose(0, 3, 1, 2).copy())


def _train(images, labels, seed=0, epochs=30):
    torch.manual_seed(seed)
    network = Tiny()
    optimiser = torch.optim.Adam(network.parameters(), 3e-3)
    x, y = _tensor(images), torch.tensor(labels)
    for _ in range(epochs):
        order = torch.randperm(len(y))
        for start in range(0, len(y), 32):
            batch = order[start:start + 32]
            optimiser.zero_grad()
            F.cross_entropy(network(x[batch]), y[batch]).backward()
            optimiser.step()
    return network.eval()


def _store(network, root, classes):
    root.mkdir(parents=True, exist_ok=True)
    with torch.inference_mode():
        torch.onnx.export(network, torch.zeros(1, 3, SIZE, SIZE), root / "classifier.onnx", opset_version=17,
                          dynamo=False)
    (root / "model_meta.json").write_text(json.dumps(dict(
        engine="frozen_classifier", recipe="frozen_tiny", classes=classes, task="classification",
        input_size=[SIZE, SIZE], mean=MEAN, std=STD)), encoding="utf-8")
    return Classifier(root)


def _set(rng, count, **kwargs):
    return [photo(rng, SIZE, **kwargs) for _ in range(count)]


@pytest.fixture(scope="module")
def located(tmp_path_factory):
    """Defect photos against good photos: the defect is the only thing that tells them apart."""
    rng = np.random.default_rng(7)
    defects, goods = _set(rng, 160, defect=True), _set(rng, 160, defect=False)
    network = _train([i for i, _ in defects + goods], [0] * 160 + [1] * 160)
    model = _store(network, tmp_path_factory.mktemp("located"), ["NG", "OK"])
    return model, _set(np.random.default_rng(8), 60, defect=True)


@pytest.fixture(scope="module")
def ignoring(tmp_path_factory):
    """A model taught to look only at a corner tab: defects appear in both classes and decide nothing."""
    rng = np.random.default_rng(11)
    rows = [(photo(rng, SIZE, defect=bool(rng.integers(2)), marker=marked), int(not marked))
            for marked in [True] * 160 + [False] * 160]
    network = _train([i for (i, _), _ in rows], [label for _, label in rows])
    model = _store(network, tmp_path_factory.mktemp("ignoring"), ["TAB", "PLAIN"])
    tests = [photo(np.random.default_rng(100 + n), SIZE, defect=True, marker=True) for n in range(60)]
    return model, tests


def test_class_map_selects_class_and_keeps_spatial_axes():
    maps = np.array([[[[0, 0], [0, 255]], [[0, 255], [0, 0]]]], dtype=np.uint8)
    grid = class_map(maps, 1, 2)
    assert grid.tolist() == [[0, 255], [0, 0]]
    original = Image.new("RGB", (64, 48), (40, 40, 40))
    overlaid = tint(original, grid)
    assert original.getpixel((63, 0)) == (40, 40, 40)
    assert overlaid.getpixel((63, 0))[0] > 100
    assert overlaid.getpixel((0, 47)) == original.getpixel((0, 47))
    layer = Image.open(io.BytesIO(overlay(grid, (64, 48))))
    assert layer.mode == "RGBA" and layer.size == (512, 384)
    assert layer.getpixel((511, 0))[3] > 150 and layer.getpixel((0, 383))[3] == 0


def test_constant_and_invalid_maps_are_unavailable():
    assert class_map(np.full((1, 2, 3, 3), 255), 0, 2) is None
    assert class_map(np.zeros((1, 3, 3)), 0, 2) is None
    assert class_map(np.full((1, 2, 3, 3), np.nan), 0, 2) is None


def test_map_adds_up_to_the_logits_and_is_deterministic(located, tmp_path):
    model, tests = located
    graph = explainer(model.root / "classifier.onnx")
    image, _ = tests[0]
    pixels = class_activation.model_pixels(model, image)
    logits, features = graph.run(pixels)
    maps = class_maps(graph.head, features)
    assert maps.shape == (2, 16, 16)
    np.testing.assert_allclose(maps.sum(axis=(1, 2)) + graph.head.bias, logits, rtol=1e-4, atol=1e-4)
    first, second = explain(model, image), explain(model, image)
    assert first.method == "class_activation" and first.reason is None
    assert np.array_equal(first.grid, second.grid) and first.target == second.target
    assert overlay(first.grid, image.size) == overlay(second.grid, image.size)
    # The prediction and the map come from one forward pass of the stored graph: no second opinion.
    prediction, _ = model.predict(image)
    assert first.target == prediction
    # Same path, size and mtime, different class weights.
    import onnx
    from onnx import numpy_helper
    path = tmp_path / "classifier.onnx"
    path.write_bytes((model.root / path.name).read_bytes())
    before = path.stat()
    original = explainer(path)
    spec = onnx.load(path)
    weight = next(t for t in spec.graph.initializer if t.name == spec.graph.node[-1].input[1])
    weight.CopyFrom(numpy_helper.from_array(-numpy_helper.to_array(weight), weight.name))
    onnx.save(spec, path)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    np.testing.assert_array_equal(explainer(path).head.weight, -original.head.weight)


def test_map_peaks_on_the_known_defect_far_more_often_than_chance(located):
    model, tests = located
    hits, chances = [], []
    for image, box in tests:
        outcome = explain(model, image, "NG")
        assert outcome.reason in (None, "no_evidence"), outcome
        # No map counts as a miss: the rate is over every defect photo, not only the easy ones.
        hit, chance = peak_hit(outcome.grid, box, image.size) if outcome.grid is not None else (False, None)
        hits.append(hit)
        chances.append(chance)
    rate, chance = float(np.mean(hits)), float(np.mean([c for c in chances if c is not None]))
    caught = np.mean([model.predict(image)[0] == "NG" for image, _ in tests])
    print(f"tiny convolutional head: called {caught:.0%} defective; peak on defect {rate:.0%} of {len(hits)}, "
          f"chance {chance:.0%}")
    assert rate >= max(.7, 4 * chance)


def test_model_that_ignores_the_defect_does_not_highlight_it(ignoring):
    model, tests = ignoring
    on_defect, on_tab, defect_share = [], [], []
    for image, box in tests:
        outcome = explain(model, image, "TAB")
        assert outcome.reason in (None, "no_evidence"), outcome
        if outcome.grid is None:  # nothing highlighted at all: neither the tab nor the defect
            on_defect.append(False)
            on_tab.append(False)
            defect_share.append(0.)
            continue
        on_defect.append(peak_hit(outcome.grid, box, image.size)[0])
        on_tab.append(peak_hit(outcome.grid, marker_box(SIZE), image.size)[0])
        grid = np.asarray(Image.fromarray(outcome.grid).resize(image.size, Image.Resampling.BILINEAR), float)
        x0, y0, x1, y1 = box
        defect_share.append(grid[y0:y1, x0:x1].mean() / 255)
    print(f"tab-only model: peak on defect {np.mean(on_defect):.0%}, on tab {np.mean(on_tab):.0%}, "
          f"mean map inside defect {np.mean(defect_share):.2f}")
    assert np.mean(on_tab) >= .8
    assert np.mean(on_defect) <= .15
    assert np.mean(defect_share) < .2


def test_unsupported_graph_gives_a_reason_not_an_error(tmp_path):
    network = nn.Sequential(nn.Conv2d(3, 2, 3, 2, 1), nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Softmax(1))
    root = tmp_path / "softmax"
    root.mkdir()
    with torch.inference_mode():
        torch.onnx.export(network, torch.zeros(1, 3, SIZE, SIZE), root / "classifier.onnx", opset_version=17,
                          dynamo=False)
    (root / "model_meta.json").write_text(json.dumps(dict(
        engine="frozen_classifier", recipe="frozen_odd", classes=["A", "B"], task="classification",
        input_size=[SIZE, SIZE], mean=MEAN, std=STD)), encoding="utf-8")
    image = Image.new("RGB", (SIZE, SIZE), (90, 90, 90))
    outcome = explain(Classifier(root), image)
    assert outcome.grid is None and outcome.reason == "unsupported_model"
    (root / "model_meta.json").write_text(json.dumps(dict(engine="getitune", classes=["A", "B"],
                                                          input_size=[SIZE, SIZE], mean=MEAN, std=STD)), encoding="utf-8")
    assert explain(Classifier(root), image).reason == "unsupported_model"


def test_time_and_slot_bounds_fall_back_to_a_reason(located, monkeypatch):
    model, tests = located
    image = tests[0][0]
    assert class_activation._slot.acquire()
    try:
        assert explain(model, image, seconds=.1).reason == "busy"
    finally:
        class_activation._slot.release()

    def stuck(model, source, target, options):
        waited = threading.Event()
        while not options.terminate:
            waited.wait(.01)
        raise RuntimeError("Exiting due to terminate flag being set to true.")

    monkeypatch.setattr(class_activation, "linear_map", stuck)
    start = time.monotonic()
    outcome = explain(model, image, seconds=.2)
    assert outcome.grid is None and outcome.reason == "time_limit"
    assert time.monotonic() - start < .4
    # A cancelled worker releases its slot when it actually stops.
    assert class_activation._slot.acquire(timeout=2)
    class_activation._slot.release()
    monkeypatch.undo()
    assert explain(model, image, seconds=5).grid is not None


@pytest.mark.parametrize("step", ["exif_transpose", "overlay"])
def test_deadline_includes_decode_and_png(step, tmp_path, monkeypatch):
    from backend.api.v2 import explanations, image_cache
    from backend.tests.test_api_v2 import png
    from backend.tests.test_crosscheck_explain_2026_12_20 import graph
    model = graph(tmp_path)
    target = explanations.ImageOps if step == "exif_transpose" else explanations
    original = getattr(target, step)
    entered, release = threading.Event(), threading.Event()

    def paused(*args):
        entered.set()
        release.wait(2)
        return original(*args)

    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(target, step, paused)
    monkeypatch.setenv("MODU_EXPLANATION_SECONDS", ".25")
    data = png()
    start = time.monotonic()
    try:
        assert explanations._png(step, model, data, "NG")[1] == "time_limit"
        assert entered.is_set() and time.monotonic() - start < .7
        assert explanations._png(step, model, data, "NG")[1] == "busy"
    finally:
        release.set()
        assert class_activation._slot.acquire(timeout=3)
        class_activation._slot.release()
    assert not list((tmp_path / "cache").glob("*.png"))


def test_bound_counts_class_planes_before_running(tmp_path, monkeypatch):
    from backend.engine import linear_head_map
    from backend.tests.test_crosscheck_explain_2026_12_20 import graph
    model = graph(tmp_path)
    prepared = explainer(model.root / "classifier.onnx")
    # 48 feature values fit even with four work buffers. Two class planes and repeats do not.
    monkeypatch.setattr(linear_head_map, "MAX_FEATURE_VALUES", 200)
    monkeypatch.setattr(prepared.session, "run", lambda *args: pytest.fail("inference started"))
    assert explain(model, Image.new("RGB", (4, 4)), "NG").reason == "unsupported_model"


def test_explanation_requires_model_owned_by_project(server, team, monkeypatch):
    from backend.tests.test_api_v2 import create

    _, api = server
    project = create(api)
    route = f"/api/v2/projects/{project}/models/job_missing/explanations"
    for endpoint in ("/photos/p_missing", "/photos/p_missing/map.png", "/uploads/" + "0" * 64):
        response = api.get(route + endpoint)
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    from fastapi.testclient import TestClient
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_explain_2026_12_20 import saved_result
    from backend.tests.test_team_server import login
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    record, _, _, _, url = saved_result(app.state.core, owner, monkeypatch, "plain")
    assert owner.get(url).json()["available"]
    assert owner.get(url + "/map.png").is_success
    with store.transaction(record) as state:
        state["accessMode"] = "assigned"
    outsider = TestClient(app, base_url=owner.base_url)
    login(outsider, "member")
    for endpoint in (url, url + "/map.png"):
        assert outsider.get(endpoint).status_code == 404


def test_inspection_map_is_on_request_and_never_changes_the_run(server, monkeypatch, located):
    from backend.api.v2 import store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_crosscheck_verdict import DESIGNATED, project_of, rows, stand_in, terminal, upload

    app, api = server
    pid = create(api, "근거 지도")
    base = f"/api/v2/projects/{pid}"
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    save_good_label(api, base, "OK").raise_for_status()
    project = project_of(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "job_map", "training", last_state="done")
        state["activeModelId"] = "job_map"
        state["designationHistory"] = [dict(DESIGNATED, modelId="job_map")]
    folder = Path(project["models_dir"]) / "job_map"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("classifier.onnx", "model_meta.json"):
        (folder / name).write_bytes((located[0].root / name).read_bytes())
    stand_in(monkeypatch, lambda name: dict(prediction="NG" if name.startswith("ng") else "OK", confidence=.9,
                                            verdict="REVIEW", reason="low_confidence"))
    calls = []
    original = class_activation.explain
    monkeypatch.setattr("backend.api.v2.explanations.explain",
                        lambda *args, **kwargs: calls.append(1) or original(*args, **kwargs))
    run = upload(api, base, ["ng-1.png", "ok-1.png"], model="job_map")
    terminal(api, run)
    assert calls == []  # nothing is computed while inspecting
    def snapshot():
        summary = api.get(run).json()
        ordered = api.get(run + "/photos?order=defect").json()["items"]
        assert len(ordered) == 2 and all(item["confidence"] == .9 for item in ordered)
        return summary["counts"], rows(api, run), ordered, summary["policyRevision"]

    before = snapshot()
    items = api.get(run + "/photos").json()["items"]
    assert all(item["explanationUrl"].endswith("/explanation") for item in items)
    for item in items:
        status = api.get(item["explanationUrl"])
        assert status.status_code == 200, status.text
        status = status.json()
        assert status["method"] == "class_activation", status
        if status["available"]:
            image = api.get(status["mapUrl"])
            assert image.status_code == 200 and image.headers["content-type"] == "image/png"
        else:
            assert status["reasonCode"] == "no_evidence" and status["reason"]
    computed = len(calls)
    assert 1 <= computed <= len(items)
    for item in items:  # cached: the second opening computes nothing
        api.get(item["explanationUrl"])
    assert len(calls) == computed
    assert snapshot() == before
    # A failed photo or a missing model is a plain reason, not an error.
    (folder / "classifier.onnx").unlink()
    gone = api.get(items[0]["explanationUrl"])
    assert gone.status_code == 200 and gone.json()["reasonCode"] == "model_missing" and gone.json()["reason"]
    assert api.get(items[0]["explanationUrl"] + ".png").status_code == 422


@pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON") or not os.getenv("MODU_ANOMALY_WEIGHTS"),
                    reason="Requires the admitted offline feature engine and weights")
@pytest.mark.parametrize("backbone,family", [("resnet18", "class_activation"), ("dinov2_s", "patch_similarity")])
def test_frozen_family_maps_find_known_defects(tmp_path, backbone, family):
    """The shipped fit on synthetic photos with a known defect: the map's peak lands on it far above chance."""
    weights = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).parent
    from backend.engine.dense_backbones import BACKBONES
    filename = BACKBONES["patch_" + backbone][1]
    if not (weights / filename).is_file():
        pytest.skip(f"{backbone} weights are not installed")
    rng = np.random.default_rng(3)
    rows = []
    for split, count in (("train", 48), ("val", 12)):
        for index in range(2 * count):
            defect = index % 2 == 0
            image, _ = photo(rng, 256, defect=defect)
            path = tmp_path / f"{split}-{index}.png"
            image.save(path)
            rows.append([str(path), "NG" if defect else "OK", split])
    recipe = tmp_path / "model" / "getitune-input.json"
    recipe.parent.mkdir()
    recipe.write_text(json.dumps(dict(rows=rows, classes=["NG", "OK"], normal_classes=["OK"], device="cpu",
                                      frozenBackbone=backbone, targetReviewShare=.1, missRateTarget=.05)), encoding="utf-8")
    script = Path(__file__).resolve().parents[1] / "engine" / "frozen_classifier_fit.py"
    subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-I", str(script), str(recipe)], check=True, timeout=900,
                   env=dict(os.environ, MODU_ANOMALY_WEIGHTS=str(weights / filename)))
    model = Classifier(recipe.parent)
    hits, chances = [], []
    for seed in range(40):
        image, box = photo(np.random.default_rng(1000 + seed), 256, defect=True)
        outcome = explain(model, image, "NG", seconds=30)
        assert outcome.method == family
        if outcome.grid is None:
            hits.append(False)
            continue
        hit, chance = peak_hit(outcome.grid, box, image.size)
        hits.append(hit)
        chances.append(chance)
    rate, chance = float(np.mean(hits)), float(np.mean(chances))
    print(f"{backbone} ({family}): peak on defect {rate:.0%} of {len(hits)}, chance {chance:.0%}")
    assert rate >= 3 * chance


from backend.tests.test_api_v2 import save_good_label, server  # noqa: E402,F401

from backend.tests.test_team_server import team  # noqa: E402,F401
