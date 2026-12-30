"""Second round. Only explicit contract failures qualify as expected failures."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from threading import Event

import numpy as np
import onnx
from onnx import numpy_helper
from PIL import Image
import pytest

from backend.api.v2 import explanations, image_cache, inspection, store
from backend.engine import inspection_session as runtime, model_files, project_labelsets
from backend.tests.test_acceleration import apply_record, fake_openvino, no_criterion  # noqa: F401
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import png, save_good_label, server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, graph, inspected, saved_result, seed
from backend.tests.test_crosscheck_verdict import decide, terminal
from backend.tests.test_review_claude_explain_2026_12_22 import facts, join
from backend.tests.test_review_pace_2026_12_20 import act, second_item
from backend.tests.test_team_server import login, team  # noqa: F401


class ContractFailure(AssertionError):
    pass


def defect(reason):
    return pytest.mark.xfail(strict=True, raises=ContractFailure, reason=reason)


def check(condition, detail):
    if not condition:
        raise ContractFailure(detail)


@pytest.fixture(autouse=True)
def local_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "maps")


def reviewers(team, monkeypatch, role="manager"):
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, _, url = inspected(app.state.core, owner, monkeypatch)
    run = url.split("/photos/")[0]
    base = run.split("/inspections/")[0]
    other = join(app, owner, base, {"admin": "inspector", "team": None}.get(role, role))
    # Where first opinions are hidden an inspector is offered no map of an undecided photo, before the first one either
    # (test_explanation_access_2026_12_22): here they are shown to that person.
    owner.put(base + "/review/settings", json=dict(
        secondCheckPercent=100, secondCheckBlind=role not in ("inspector", "team"))).raise_for_status()
    if role == "admin":
        return project, other, owner, base, run, url
    return project, owner, other, base, run, url


def hidden(client, url):
    status, picture = client.get(url), client.get(url + ".png")
    assert status.json()["reasonCode"] == "second_check" and not status.json().get("target")
    assert not status.json().get("mapUrl") and picture.status_code in (403, 422)
    assert status.headers["cache-control"] == picture.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("role", ["viewer", "labeller", "inspector", "manager", "admin", "team"])
def test_pending_and_undo(team, monkeypatch, role):  # noqa: F811
    project, first, other, _, run, url = reviewers(team, monkeypatch, role)
    if role == "team":
        with store.transaction(project) as state:
            state["teamDefaultRole"] = "team"
    summary = first.get(run).json()
    old = other.get(url)
    assert old.json()["mapUrl"] == url + ".png"
    picture = other.get(old.json()["mapUrl"])
    assert picture.is_success and picture.headers["cache-control"] == old.headers["cache-control"] == "no-store"
    decide(first, run, summary, 1, "NG", 0, visibleMs=900).raise_for_status()
    before = facts(project)
    hidden(other, url)
    assert first.get(url + ".png").content == picture.content
    assert facts(project) == before
    for endpoint in ("/photos", "/rows"):
        assert not other.get(run + endpoint).json()["items"][0].get("explanationUrl")
    if role == "inspector":
        # The base and tiles encode the rendered JPEG again at quality 90.
        plain = other.get(url.removesuffix("explanation") + "image")
        plain.raise_for_status()
        encoded = io.BytesIO()
        with Image.open(io.BytesIO(plain.content)) as original:
            original.save(encoded, "JPEG", quality=90, subsampling=0)
        for path in ("image", "view/base.jpg", "view/0/0/0.jpg"):
            image = url.removesuffix("explanation") + path
            painted = other.get(image, params={"overlay": True})
            expected = plain.content if path == "image" else encoded.getvalue()
            assert painted.content == expected and painted.headers["cache-control"] == "no-store"
        export = other.get(run + "/results.csv")
        assert export.status_code in (200, 403, 409) and "explanation" not in export.text
    first.delete(run + "/photos/1/decision",
                 params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    assert other.get(url + ".png").content == picture.content


def test_dispute_new_decision_and_agreement(team, monkeypatch):  # noqa: F811
    _, first, other, base, run, url = reviewers(team, monkeypatch)
    summary = first.get(run).json()
    for revision, opinion in [(0, "OK"), (2, "NG")]:
        decide(first, run, summary, 1, "NG", revision, visibleMs=900).raise_for_status()
        item = second_item(other, base)
        act(other, base, item, "claim").raise_for_status()
        hidden(other, url)
        look(other, run, 1)
        act(other, base, item, "decide", verdict=opinion, visibleMs=900, note="사진 전체 확인").raise_for_status()
        assert other.get(url + ".png").is_success and first.get(url).json()["available"]


def test_picture_still_pending_at_publication(team, monkeypatch):  # noqa: F811
    _, first, other, _, run, url = reviewers(team, monkeypatch)
    summary = first.get(run).json()
    started, resume = Event(), Event()
    overlay = explanations.overlay

    def paused(*args):
        started.set()
        assert resume.wait(10)
        return overlay(*args)

    monkeypatch.setattr(explanations, "overlay", paused)
    monkeypatch.setenv("MODU_EXPLANATION_SECONDS", "20")
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(other.get, url + ".png")
        try:
            assert started.wait(10)
            decide(first, run, summary, 1, "NG", 0, visibleMs=900).raise_for_status()
        finally:
            resume.set()
        answer = pending.result()
    hidden(other, url)
    check(answer.status_code in (403, 422), (answer.status_code, answer.headers["content-type"]))


@pytest.fixture
def same_photo(team, monkeypatch):  # noqa: F811
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, photo, target, result_url = saved_result(app.state.core, owner, monkeypatch, "plain")
    base = result_url.split("/models/")[0]
    other = join(app, owner, base, "manager")
    owner.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    model = base + f"/models/{JOB}"
    data = photo.read_bytes()
    sent = owner.post(model + "/inspections/upload", files=[
        ("files", (name, data, "image/png")) for name in ("a.png", "b.png")])
    sent.raise_for_status()
    run = base + "/inspections/" + sent.json()["id"]
    summary = terminal(owner, run)
    a, b = owner.get(run + "/photos").json()["items"]
    assert a["prediction"] == b["prediction"] == target
    url = a["explanationUrl"]
    original = owner.get(url + ".png")
    original.raise_for_status()
    predict = model + "/predict?explain=true"
    upload = {"file": ("a.png", data, "image/png")}
    preview = other.post(predict, files=upload)
    preview.raise_for_status()
    prior = preview.json()["heatmapUrl"]
    assert prior and other.get(prior).is_success
    decide(owner, run, summary, a["id"], "NG", 0, visibleMs=900).raise_for_status()
    hidden(other, url)
    assert second_item(other, base)["blind"]
    return other, original.content, b["explanationUrl"], result_url, predict, upload, prior


@pytest.mark.parametrize("route", ["duplicate", "evaluation", "preview", pytest.param("resubmit", marks=defect(
    "X2: left open by decision. A person who holds the photo file can submit it afresh; the submission is written "
    "in the access history instead (test_explanation_access_2026_12_22.py) and the manual states the limit"))])
def test_pending_same_photo(same_photo, route):
    other, expected, duplicate, evaluation, predict, upload, prior = same_photo
    if route == "resubmit":
        response = other.post(predict, files=upload, data={"preview": "inline"})
        if response.status_code in (403, 409, 422):
            return
        response.raise_for_status()
        check(not response.json().get("heatmapUrl"), "inline map")
        return
    if route == "preview":
        picture = other.get(prior)
    else:
        url = duplicate if route == "duplicate" else evaluation
        status = other.get(url)
        picture = other.get(url + (".png" if route == "duplicate" else "/map.png"))
        if picture.is_success:
            assert picture.content == expected
        check(not status.json().get("mapUrl"), "map address returned")
    check(picture.status_code in (403, 404, 409, 422), (picture.status_code, route))


@pytest.mark.parametrize("change", ["rewrite", "replace", "restore"])
def test_inspection_keeps_the_original_graph(server, monkeypatch, tmp_path, change):  # noqa: F811
    app, api = server
    project, base, model = seed(app, api)
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: {})
    sent = api.post(base + f"/models/{JOB}/inspections/upload", files={"files": ("a.png", png(), "image/png")})
    sent.raise_for_status()
    run = base + "/inspections/" + sent.json()["id"]
    terminal(api, run)
    row, = api.get(run + "/photos").json()["items"]
    assert row["evidenceHash"] and row["prediction"] == "NG"
    url = row["explanationUrl"] + ".png"
    before = api.get(url)
    before.raise_for_status()
    weights = model.root / "classifier.onnx"
    old = weights.stat()
    os.utime(weights, ns=(old.st_atime_ns, old.st_mtime_ns - 10**9))
    assert api.get(url).content == before.content
    replacement = graph(tmp_path / "alternate", 1).root / weights.name
    if change == "rewrite":
        weights.write_bytes(replacement.read_bytes())
    elif change == "replace":
        replacement.replace(weights)
    else:
        shutil.copy2(replacement, weights)
    os.utime(weights, ns=(old.st_atime_ns, old.st_mtime_ns))
    assert weights.stat().st_size == old.st_size
    assert explanations._digest(weights) == store.sha256_file(weights)
    assert api.get(run + "/photos").json()["items"][0]["evidenceHash"] == row["evidenceHash"]
    after = api.get(url)
    check(after.status_code in (409, 422) or after.content == before.content, "another map for unchanged evidence")


def test_inspection_keeps_the_original_pixels(server, monkeypatch):  # noqa: F811
    _, _, root, url = inspected(*server, monkeypatch)
    api = server[1]
    with inspection.connection(root) as db:
        expected = inspection.carry.read(db, 1)["pixels"]
    assert expected == inspection.carry.pixel_identity((root / "1").read_bytes())
    Image.new("RGB", (80, 40), "white").save(root / "1", format="PNG")
    assert expected != inspection.carry.pixel_identity((root / "1").read_bytes())
    picture = api.get(url + ".png")
    if picture.is_success:
        assert Image.open(io.BytesIO(picture.content)).width == 2 * Image.open(io.BytesIO(picture.content)).height
    check(picture.status_code in (409, 422), "map on replacement pixels")


def test_acceleration_rechecks_the_graph(server, monkeypatch, fake_openvino, no_criterion):  # noqa: F811
    """X5. An accelerated runtime can only be measured in this version, so nothing can be applied through the API. An
    approval that an earlier version left is laid down instead. The replaced graph of the same size and time is then
    noticed by the identity of the model, before any runtime is asked."""
    api = server[1]
    project, model, photo, _, url = saved_result(*server, monkeypatch, "plain")
    base = url.split("/explanations/")[0]
    weights = model.root / "classifier.onnx"
    apply_record(model.root, weights)
    sent = {"file": ("a.png", photo.read_bytes(), "image/png")}
    first = api.post(base + "/predict", files=sent)   # its first photo records the identity of the operating model
    first.raise_for_status()
    assert first.json()["prediction"]
    old = weights.stat()
    record = runtime.read_record(model.root)
    replacement = graph(model.root.parent / "other", 1)
    weights.write_bytes((replacement.root / weights.name).read_bytes())
    os.utime(weights, ns=(old.st_atime_ns, old.st_mtime_ns))
    assert weights.stat().st_size == old.st_size
    assert record["files"][weights.name] != store.sha256_file(weights)
    assert explanations._digest(weights) == store.sha256_file(weights)
    before = runtime.usage(model.root)[0].get("openvino", 0)
    prediction = api.post(base + "/predict", files=sent)
    prediction.raise_for_status()
    used, _ = runtime.usage(model.root)
    answer = prediction.json()
    check(used.get("openvino", 0) == before == fake_openvino["opened"] == 0
          and (answer["verdict"], answer["reason"]) == ("REVIEW", "model_files_changed"), (used, answer))


def test_no_repair_of_incomplete_project_on_map_read(server, monkeypatch):  # noqa: F811
    project, _, _, url = inspected(*server, monkeypatch)
    root = Path(project["project_dir"])
    selected = project_labelsets.create_labelset(root, "검토용")["id"]
    project_labelsets.activate_labelset(root, selected)
    # Persist a normal selection (a write: reads no longer store it), then simulate a partial restore while the
    # service is up.
    save_good_label(server[1], url.split("/inspections/")[0], "OK").raise_for_status()
    manifest = root / "project.json"
    before = json.loads(manifest.read_text())
    assert selected in before["annotations_dir"]
    registry = root / "labelsets.json"
    registry.unlink()
    response = server[1].get(url)
    assert response.status_code in (200, 404, 409, 422)
    after = json.loads(manifest.read_text())
    check(not registry.exists() and after == before, (registry.exists(), selected in after["annotations_dir"]))


@pytest.mark.parametrize("method", ["class_activation", "patch_similarity", "reciprocam"])
def test_three_stored_targets(server, monkeypatch, method):  # noqa: F811
    project, model, _, _, url = saved_result(*server, monkeypatch, "plain")
    labels = ["NG", "OK", "흠집"]
    meta = dict(model.metadata, classes=labels, recipe="dinov2" if method == "patch_similarity" else "efficientnet_b0")
    if method == "reciprocam":
        graph(model.root, reciprocal=True)
    (model.root / "model_meta.json").write_text(json.dumps(meta))
    for path in model.root.glob("*.onnx"):
        spec = onnx.load(path)
        weights = np.zeros((3, 12), np.float32)
        weights[np.arange(3), np.arange(3)] = 1
        spec.graph.initializer[0].CopyFrom(numpy_helper.from_array(weights, "W"))
        spec.graph.output[0].type.tensor_type.shape.dim[1].dim_value = 3
        if path.name == "classifier-cam.onnx":
            maps = np.eye(3, 4, dtype=np.float32).reshape(1, 3, 2, 2)
            spec.graph.initializer[1].CopyFrom(numpy_helper.from_array(maps, "saliency_map"))
            spec.graph.output[1].type.tensor_type.shape.dim[1].dim_value = 3
        onnx.save(spec, path)
    with store.edit_job(project, JOB) as job:   # the evaluation that these three stored answers stand for
        job["evaluation"]["modelFiles"] = model_files.fingerprint(model.root)
    for index, label in enumerate(labels):
        with store.edit_job(project, JOB) as job:
            evaluation = job["evaluation"]
            row = evaluation["predictionRows"][0]
            row["prediction"] = label
            evaluation["mistakes"] = [] if label == row["truth"] else [dict(row)]
        for _ in range(2):
            answer = server[1].get(url).json()
            assert answer["available"] and answer["target"] == label and answer["method"] == method
            img = Image.open(io.BytesIO(server[1].get(answer["mapUrl"]).content))
            alpha = np.asarray(img.getchannel("A").resize((2, 2)))
            assert alpha.argmax() == index


@pytest.fixture(scope="module")
def screen_results(tmp_path_factory):
    """Run the actual client assertions once. Do not duplicate UI behavior in Python."""
    web = Path(__file__).resolve().parents[2] / "web"
    runner = web / "node_modules/vitest/vitest.mjs"
    node = shutil.which("node")
    if not node or not runner.is_file():
        pytest.skip("Requires the web unit test dependencies")
    output = tmp_path_factory.mktemp("screen") / "results.json"
    result = subprocess.run(
        [node, str(runner), "run", "src/components/HeatmapOverlay.round2.test.tsx",
         "--reporter=json", f"--outputFile={output}", "--no-typecheck"],
        cwd=web, timeout=90, check=False,
    )
    assert result.returncode in (0, 1) and output.is_file()
    suite, = json.loads(output.read_text(encoding="utf-8"))["testResults"]
    rows = suite["assertionResults"]
    assert rows and all(r["status"] == "passed" for r in rows if not r["title"].startswith("X"))
    return {r["title"].split()[0]: r for r in rows}


@pytest.mark.parametrize("case", ["X6", "X7", "X8", "X9", "X11"])
def test_screen_map_contract(screen_results, case):
    row = screen_results[case]
    if row["status"] == "passed":
        return
    assert row["status"] == "failed" and "AssertionError" in str(row["failureMessages"])
    raise ContractFailure(row["title"])
