"""Third independent review. Only a demonstrated contract mismatch counts as an expected failure."""
import base64
import io
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import zipfile

import numpy as np
from PIL import Image, ImageOps
import pytest

from backend.api import routes_dataset, routes_evaluation, routes_model_comparisons, routes_project
from backend.api.v2 import (carried, evaluation_orientation, explanations, inspection, label_export,
                            report_tables, routes, store)
from backend.engine import dataset_loaders, inspection_session, project_labelsets
from backend.engine.evaluation_history import evaluation_model_context
from backend.tests.test_acceleration import apply_record, fake_openvino, no_criterion  # noqa: F401
from backend.tests.test_api_v2 import save_good_label, server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, graph, inspected, saved_result
from backend.tests.test_crosscheck_explain_round2_2026_12_22 import (
    check, defect, hidden, local_cache, same_photo,  # noqa: F401
)
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_evaluation_orientation_2026_12_22 import (
    MODEL, TEST, TURNED_TEST, frozen, model_from_before, prepared, rule, started,  # noqa: F401
)
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_upright_everywhere_2026_12_22 import SIZE, photo, scene  # noqa: F401
from backend.tests.test_v2_evaluation_charts import charts, seeded  # noqa: F401


def test_replace_photo_while_encoding(server, monkeypatch):
    _, _, root, url = inspected(*server, monkeypatch)
    encode = explanations.overlay

    def change(*args):
        Image.new("RGB", (80, 32), "white").save(root / "1", "PNG")
        return encode(*args)

    monkeypatch.setattr(explanations, "overlay", change)
    picture = server[1].get(url + ".png")
    assert server[1].get(url).json()["reasonCode"] == "photo_changed"
    check(picture.status_code in (409, 422), picture.status_code)


@pytest.mark.parametrize("suffix", ["image?size=512", "view/base.jpg", "view/0/0/0.jpg"])
def test_photo_cache_after_restore(server, monkeypatch, suffix):
    _, _, root, url = inspected(*server, monkeypatch)
    api = server[1]
    original = (root / "1").read_bytes()
    Image.new("RGB", (80, 32), "white").save(root / "1", "PNG")
    image = url.removesuffix("explanation") + suffix
    refused = api.get(image)   # not the photo that was judged: since Z26 it is not shown either, at none of the addresses
    assert (refused.status_code, refused.json()["code"]) == (409, "photo_changed")
    assert api.get(url).json()["reasonCode"] == "photo_changed"
    (root / "1").write_bytes(original)
    after = api.get(image)
    after.raise_for_status()   # neither a picture of the other file nor the refusal itself was kept
    picture = api.get(url + ".png")
    if picture.status_code in (409, 422):
        return
    picture.raise_for_status()
    with Image.open(io.BytesIO(after.content)) as displayed, Image.open(io.BytesIO(picture.content)) as layer:
        check(displayed.width * layer.height == displayed.height * layer.width, (displayed.size, layer.size))


def test_evaluation_model_is_bound(server, monkeypatch):
    project, model, _, _, url = saved_result(*server, monkeypatch, "rotation")
    before = server[1].get(url + "/map.png")
    before.raise_for_status()
    recorded = store.job_entry(project, JOB)["evaluation"]
    graph(model.root, 1)
    after = server[1].get(url + "/map.png")
    assert store.job_entry(project, JOB)["evaluation"] == recorded
    check(after.status_code in (409, 422) or before.content == after.content, after.status_code)


@pytest.mark.parametrize("change", ["model", "region"])
def test_single_preview_uses_predicted_input(server, monkeypatch, change):
    project, model, path, target, url = saved_result(*server, monkeypatch, "plain")
    predict = url.split("/explanations/")[0] + "/predict?explain=true"
    files = {"file": ("a.png", path.read_bytes(), "image/png")}

    def post():
        result = server[1].post(predict, files=files, data={"preview": "inline"})
        result.raise_for_status()
        assert result.json()["prediction"] == target
        return result.json().get("heatmapUrl")

    before = post()
    assert before and before.startswith("data:image/png")
    score = routes._predict

    def replace(*args, **kwargs):
        answer = score(*args, **kwargs)
        if change == "model":
            graph(model.root, 1)
        else:
            with store.transaction(project) as state:
                state["inspectionRegion"] = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])],
                                                 outside="mask", revision=1)
        return answer

    monkeypatch.setattr(routes, "_predict", replace)
    after = post()
    check(after is None or after == before, change)


def test_display_time_is_not_inference_time(server, monkeypatch):
    _, _, path, _, url = saved_result(*server, monkeypatch, "plain")
    predict = url.split("/explanations/")[0] + "/predict"
    files = {"file": ("a.png", path.read_bytes(), "image/png")}
    clock = [100.0]
    monkeypatch.setattr(routes, "time", SimpleNamespace(**{**vars(routes.time), "monotonic": lambda: clock[0]}))
    draw = explanations.single

    def delayed(*args, **kwargs):
        clock[0] += 2
        return draw(*args, **kwargs)

    monkeypatch.setattr(explanations, "single", delayed)
    plain = server[1].post(predict, files=files)
    explained = server[1].post(predict + "?explain=true", files=files)
    plain.raise_for_status()
    explained.raise_for_status()
    a, b = plain.json(), explained.json()
    assert b["heatmapUrl"] and a["verdict"] == b["verdict"] and clock == [102.]
    check(a["processingMs"] == b["processingMs"], (a["processingMs"], b["processingMs"]))


def test_pending_without_indexed_pixels_after_rebuild(same_photo, team):
    other, _, duplicate, evaluation, predict, _, preview = same_photo
    base = predict.split("/models/")[0]
    project = project_of(team[0].state.core, base.rsplit("/", 1)[1])
    run = duplicate.split("/photos/")[0]
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    with inspection.connection(root) as db:
        db.execute("update evidence set details=json_remove(details,'$.pixels') where pid=1")
    carried.rebuild(project, full=True)
    hidden(other, run + "/photos/1/explanation")
    assert (root / "1").read_bytes() == (root / "2").read_bytes()
    replies = [other.get(path).status_code for path in (duplicate + ".png", evaluation + "/map.png", preview)]
    check(all(code in (403, 404, 409, 422) for code in replies), replies)


def test_reopen_acceleration_same_second(tmp_path, monkeypatch, fake_openvino, no_criterion):
    model = graph(tmp_path)
    weights = model.root / "classifier.onnx"
    record = apply_record(model.root, weights)
    monkeypatch.setattr(inspection_session, "time", SimpleNamespace(monotonic=lambda: 90, time=lambda: 90))
    value = np.zeros((1, 3, 4, 4), dtype=np.float32)
    value[0, 0, :2, :2] = 1.
    session = model.session
    initial = session.run(None, {"x": value})[0]
    # An approval is never applied in this version: the reference runtime judges, also with a record laid beside it.
    assert fake_openvino["opened"] == 0
    session.close()
    graph(model.root, 1)
    assert store.sha256_file(weights) != record["files"][weights.name]
    again = session.run(None, {"x": value})[0]
    check(np.array_equal(initial, again), (initial, again))


def test_unrelated_frozen_file_at_upgrade(prepared):
    _, project, _ = prepared
    photos = model_from_before(project, turned={("test", 0)})
    pid = next(iter(photos))
    path = frozen(project, pid)
    assert evaluation_orientation.turned(path)
    path.unlink()
    Image.new("RGB", (24, 12), "white").save(path)
    entry = started(project)
    check(rule(project) == "held", entry["evaluationOrientation"])


def test_cached_stored_orientation_does_not_gain_a_receipt(prepared, monkeypatch):
    _, project, _ = prepared
    model_from_before(project, turned=TURNED_TEST)
    root = Path(project["models_dir"]) / MODEL
    (root / "classifier.onnx").unlink()
    weights = root / "best.pt"
    weights.touch()
    meta = dict(classes=["NG", "OK"])
    with store.edit_job(project, MODEL) as entry:
        evaluation = entry.pop("evaluation")
        source = Path(entry["frozenSource"])
    rows = []
    for row in evaluation["predictionRows"]:
        path = frozen(project, row["photoId"])
        rows.append(dict(file_path=str(path), file_name=path.name, predicted_class=row["prediction"],
                         ground_truth=row["truth"], is_correct=True, confidence=row["confidence"], is_defect=True,
                         defect_score=.97))
    assert evaluation_orientation.turned(rows[0]["file_path"])
    binding = dict(source_dataset_path=str(source.resolve()),
                   dataset_fingerprint=routes_model_comparisons._fingerprint(source),
                   checkpoint_sha256=routes_model_comparisons._sha256(weights),
                   **evaluation_model_context(root.parent.parent, meta))
    cached = dict(test_predictions=rows, metrics=dict(evaluated_split="test"), evaluation_contract_version=2,
                  binding=binding, evaluated_at=evaluation["evaluatedAt"],
                  class_semantics=routes_evaluation._evaluation_class_semantics(meta, "classification"),
                  confusion_matrix=dict(classes=meta["classes"], matrix=evaluation["confusion"]["cells"],
                                        cell_samples={"0,0": [rows[0]["file_path"]]}))
    (root / "eval_results.json").write_text(json.dumps(cached))
    monkeypatch.setattr(routes_evaluation, "_resolve_job_artifacts",
                        lambda **kw: (root, weights, meta, "classification", MODEL, source))
    monkeypatch.setattr(routes, "_server_device", lambda request: "cpu")
    # A cache miss means a real evaluation would now be required.
    class Recomputed(Exception):
        pass

    def recompute(*args, **kwargs):
        raise Recomputed

    monkeypatch.setattr(routes_evaluation, "_evaluate_classification", recompute)
    try:
        result = routes._evaluate(None, project, MODEL)
    except Recomputed:
        return
    assert result["total"] == len(TEST)
    check(not result.get("readUpright") and rule(project) == "held", (result.get("readUpright"), rule(project)))


@pytest.mark.parametrize("surface", ["designation", "report", "forecast", "charts"])
def test_upgrade_does_not_present_old_counts_as_current(prepared, server, surface):
    api, project, base = prepared
    model_from_before(project, turned=TURNED_TEST)
    assert started(project)["evaluationOrientation"]["status"] == "affected"
    assert rule(project) == "held"
    model = base + "/models/" + MODEL
    assert api.get(model + "/results").json()["evaluationOrientation"]["photos"] == 2
    if surface == "designation":
        response = api.get(model + "/designation-preview")
        response.raise_for_status()
        preview = response.json()
        assert preview["passCriterion"]["rule"] == "held"
        check(preview["reasonRequired"] and preview.get("warning") is not None, (
            preview.get("candidate"), preview["reasonRequired"], preview.get("warning")))
    elif surface == "forecast":
        response = api.get(model + "/routing-forecast")
        response.raise_for_status()
        forecast = response.json()
        assert forecast["held"] and not forecast["stored"]["met"]
        check(not forecast.get("evaluation") and not forecast.get("daily"), forecast.get("evaluation"))
    elif surface == "charts":
        data = charts(api, project["id"])
        preview = data.get("preview")
        check(not preview or not preview.get("sweep") or data.get("evaluationOrientation"),
              (preview and len(preview["sweep"]), data.keys()))
    else:
        from datetime import datetime, timezone
        request = SimpleNamespace(state=SimpleNamespace(scoped_project=project), app=server[0],
                                  path_params={"project_id": project["id"]})
        report = report_tables.make_model(request, project, MODEL, datetime.now(timezone.utc))
        rows = dict(report[0].rows)
        check(rows.get("놓친 불량") != 0 or "방향" in str(report[0].rows), rows.get("놓친 불량"))


@defect("outside this release (earlier local start): the team server hands no such address to the core. "
        "R11: legacy thumbnails discard orientation before encoding")
def test_original_thumbnail_is_upright(photo):
    preview = routes_dataset._render_jpeg(Image.open(photo), 256)
    with Image.open(io.BytesIO(preview)) as thumb:
        check(thumb.size == SIZE, thumb.size)


@defect("outside this release (earlier local start): the team server hands no such address to the core. "
        "R12: saved upright COCO box trains against raw pixels when the matching original is supplied")
def test_saved_box_reaches_the_same_defect(photo, tmp_path):
    state = dict(labels=["흠집"], photos={"p": dict(label=None, file=photo.name, width=SIZE[0], height=SIZE[1],
                 reviewed=True, boxes=[dict(cls="흠집", x=6, y=4, w=24, h=6)])})
    with zipfile.ZipFile(io.BytesIO(label_export.archive(state, "detection", "coco"))) as archive:
        doc = json.loads(archive.read("annotations.json"))
    path = tmp_path / doc["images"][0]["file_name"]
    path.parent.mkdir(parents=True)
    shutil.copyfile(photo, path)
    with Image.open(path) as image:
        np.testing.assert_array_equal(np.asarray(ImageOps.exif_transpose(image)), scene())
    pixels, target = dataset_loaders.DetectionDataset(images_dir=tmp_path, annotation_data=doc)[0]
    assert target["boxes"].tolist() == [[6, 4, 30, 10]]
    check(pixels[:, 4:10, 6:30].count_nonzero().item() == 0, pixels.shape)


def test_legacy_list_is_read_only(server, tmp_path):
    api = server[1]
    root = tmp_path / "legacy"
    api.post("/api/project/create", json={"name": "기존 프로젝트", "project_dir": str(root)}).raise_for_status()
    second = api.post("/api/project/labelsets", json={"name": "추가 검토"}).json()["id"]
    api.put(f"/api/project/labelsets/{second}/activate").raise_for_status()
    registry = root / "labelsets.json"
    assert second in (root / "project.json").read_text()
    registry.unlink()
    response = api.get("/api/project/labelsets")
    check(response.status_code == 409 and not registry.exists(), (response.status_code, registry.exists()))


@defect("R14: opening a partial restore hides other label sets and resets the selected folder")
def test_load_partial_registry_keeps_selection(server, monkeypatch):
    project, _, _, url = inspected(*server, monkeypatch)
    root = Path(project["project_dir"])
    selected = project_labelsets.create_labelset(root, "추가 검토")["id"]
    project_labelsets.activate_labelset(root, selected)
    marker = project_labelsets.labelset_root(root, selected) / "a.json"
    marker.write_text("{}")
    save_good_label(server[1], url.split("/inspections/")[0], "OK").raise_for_status()
    manifest = root / "project.json"
    assert selected in json.loads(manifest.read_text())["annotations_dir"]
    (root / "labelsets.json").unlink()
    assert server[1].get(url).status_code == 409
    try:
        routes_project._load_project_unfenced(root)
    except routes_project.IncompleteProject:
        pass
    assert marker.read_text() == "{}"
    check(selected in json.loads(manifest.read_text())["annotations_dir"], "selection overwritten")


@pytest.fixture(scope="module")
def screens(tmp_path_factory):
    web = Path(__file__).resolve().parents[2] / "web"
    runner = web / "node_modules/vitest/vitest.mjs"
    node = shutil.which("node")
    if not node or not runner.is_file():
        pytest.skip("Web dependencies unavailable")
    output = tmp_path_factory.mktemp("screen") / "results.json"
    # Run the raw expectations separately from the normal Vitest expected-failure mode.
    import os
    process = subprocess.run([node, str(runner), "run", "src/components/HeatmapOverlay.round3.test.tsx",
                              "--reporter=json", f"--outputFile={output}", "--no-typecheck"],
                             cwd=web, timeout=120, env=dict(os.environ, ROUND3_RAW="1"))
    assert process.returncode in (0, 1) and output.is_file()
    suite, = json.loads(output.read_text())["testResults"]
    cases = {row["title"].split()[0]: row for row in suite["assertionResults"]}
    assert cases["X8"]["status"] == "passed"
    return cases


@pytest.mark.parametrize("case", ["R15", "R16", "R18"])
def test_screen_contract(screens, case):
    row = screens[case]
    if row["status"] != "passed":
        assert row["status"] == "failed" and "AssertionError" in str(row["failureMessages"])
        messages = str(row["failureMessages"])
        if case == "R15":
            assert "data:image/png" in messages and "not to contain" in messages
        check(False, row["title"])


@pytest.mark.parametrize("orientation", [2, 4, 5, 7])
def test_mirror_controls(server, monkeypatch, orientation):
    from backend.tests.test_review_claude_explain_2026_12_22 import (
        test_inspection_map_explains_the_pixels_the_verdict_was_made_from as probe,
    )
    probe(server, monkeypatch, orientation)


def test_report_thumbnail_control(photo):
    picture = base64.b64decode(report_tables.thumb(photo, photo.parent))
    with Image.open(io.BytesIO(picture)) as thumb:
        assert thumb.size == SIZE


@defect("outside this release (earlier local start): the team server hands no such address to the core. "
        "R17: the earlier standalone classifier does not turn a PNG with an XMP orientation")
def test_exported_client_reads_the_same_defect(tmp_path):
    from PIL.PngImagePlugin import PngInfo
    from backend.engine.exporter import generate_standalone_infer_py
    info = PngInfo()
    info.add_itxt("XML:com.adobe.xmp", '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:Description tiff:Orientation="6"/></x:xmpmeta>')
    path = tmp_path / "a.png"
    Image.fromarray(scene()).transpose(Image.Transpose.ROTATE_90).save(path, pnginfo=info)
    trained = dataset_loaders._read_image_rgb(path, upright=True)
    np.testing.assert_array_equal(trained, scene())
    standalone = {"__name__": "client"}
    exec(compile(generate_standalone_infer_py(), "infer.py", "exec"), standalone)
    batch, width, height = standalone["preprocess_image"](path, SIZE, mean=[0]*3, std=[1]*3)
    # An intentionally simple classifier: a dark patch at the annotated position means a defect.
    assert trained[4:10, 6:30].max() == 0
    check(batch[0, :, 4:10, 6:30].max() < .1, (width, height))


def test_old_archive_without_a_registry_and_no_custom_set(server, tmp_path):
    from backend.engine.project_archive import create_archive, restore_archive
    root = tmp_path / "old"
    api = server[1]
    saved = api.post("/api/project/create", json={"name": "기본 묶음", "project_dir": str(root)})
    saved.raise_for_status()
    (root / "labelsets.json").unlink()
    archive = create_archive(saved.json(), tmp_path / "archive")
    restored = restore_archive(Path(archive["archive_path"]), tmp_path / "restored")
    loaded = routes_project._load_project_unfenced(restored)
    assert loaded["active_labelset_id"] == "default" and (restored / "labelsets.json").exists()


def test_trends_do_not_turn_evaluation_into_inspections(prepared):
    api, project, base = prepared
    model_from_before(project, turned=TURNED_TEST)
    started(project)
    reply = api.get(base + "/operation-trends")
    reply.raise_for_status()
    assert not reply.json().get("preparing")
    assert not any(reply.json()["totals"].values()), reply.json()["totals"]


def test_frozen_good_answer_can_coexist_with_sorting(prepared):
    api, project, base = prepared
    model_from_before(project, turned=TURNED_TEST)
    started(project)
    result = base + "/models/" + MODEL + "/results"
    with store.edit_job(project, MODEL) as entry:
        row = entry["evaluation"]["predictionRows"][0]
        row["prediction"] = "OK"
        entry["evaluation"]["mistakes"] = [dict(row, summary="양품으로 판정한 불량")]
        entry["evaluation"]["correct"] -= 1
        entry["evaluation"]["confusion"]["cells"][0] = [30, 1]
    graph(Path(project["models_dir"]) / MODEL)
    api.get(result).raise_for_status()
    reply = save_good_label(api, base, None)
    reply.raise_for_status()
    assert reply.json()["classificationMode"] == "sorting"
    data = api.get(result).json()
    wrong = data["mistakes"][0]["photo"]["id"]
    record, = [r for r in data["explanationPhotos"] if r["photoId"] == wrong]
    assert record["answeredGood"] and record["explanationUrl"]
