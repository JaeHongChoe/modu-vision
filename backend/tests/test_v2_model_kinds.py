import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import UploadFile
from PIL import Image, PngImagePlugin
import pytest

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import enhancement, inspection, line_inference, routes, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import (
    create,
    installed_optional_task_engines,
    png,
    server,
)


def seeded(server, task):
    app, api = server
    pid = create(api, "모델 분리", task)
    directory, = Path(app.state.project_dir).glob(f"*-{pid}")
    project = _load_project_unfenced(directory)
    models = {"inspection": "job_" + uuid4().hex, "restoration": "job_enhance_" + uuid4().hex,
              "ocr": "job_ocr_" + uuid4().hex}
    with store.transaction(project) as state:
        for kind, model in models.items():
            flags = {"enhancementFit": True} if kind == "restoration" else {"ocr": True} if kind == "ocr" else {}
            store.add_job(state, model, "training", last_state="done", **flags)
            (Path(project["models_dir"]) / model).mkdir()
        state["activeModelId"] = models["restoration"] if task != "image_enhancement" else models["inspection"]
    return api, project, f"/api/v2/projects/{pid}", models


@pytest.mark.parametrize("task", ["detection", "segmentation", "anomaly", "text_reading"])
def test_single_photo_preview_matches_the_upload_and_model_kind(server, monkeypatch, task, installed_optional_task_engines, tmp_path):
    api, project, base, models = seeded(server, task)
    model = models["ocr" if task == "text_reading" else "inspection"]
    path = base + "/models/" + model
    monkeypatch.setattr(routes, "_job_view", lambda *args: {"state": "done"})
    monkeypatch.setattr(routes, "_predict_model", lambda *a, **kw: {"verdict": "REVIEW", "heatmapUrl": "model-output"})
    source = Image.new("L", (128, 48), 176)
    source.putpixel((71, 27), 43)
    data = io.BytesIO()
    source.save(data, "TIFF")
    files = {"file": ("part.tif", data.getvalue(), "image/tiff")}
    assert "originalUrl" not in api.post(path + "/predict", files=files).json()
    from backend.api.v2 import image_cache
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "trial-preview")
    inline = api.post(path + "/predict?explain=true", data={"preview": "inline"}, files=files).json()
    assert inline["verdict"] == "REVIEW" and inline["heatmapUrl"] == "model-output"
    header, encoded = inline["originalUrl"].split(",", 1)
    assert header == "data:image/png;base64"
    with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as picture:
        assert picture.size == (128, 48) == (inline["width"], inline["height"])
        assert picture.getpixel((71, 27)) == (43, 43, 43)
    assert not list(image_cache.THUMBNAIL_CACHE_DIR.glob("v2-*.png"))
    result = api.post(path + "/predict?explain=true", files=files).json()
    assert result["verdict"] == "REVIEW" and result["heatmapUrl"] == "model-output"
    url = result["originalUrl"]
    assert url.startswith(path + "/explanations/uploads/")
    response = api.get(url)
    assert response.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(response.content)) as preview:
        assert preview.size == (128, 48) == (result["width"], result["height"])
        assert preview.getpixel((71, 27)) == (43, 43, 43)
    assert api.get(url.replace(model, models["restoration"])).status_code == 422
    with store.transaction(project) as state:
        state["jobs"][model]["deletedAt"] = 1
    assert api.get(url).status_code == 410


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("foreign", ["restoration", "ocr"])
def test_inspection_routes_reject_other_models(server, monkeypatch, tmp_path, foreign):
    api, project, base, models = seeded(server, "detection")
    model = models[foreign]
    path = base + "/models/" + model
    image = ("input.png", png(), "image/png")
    recipe = {"method": "denoise", "name": "noise"}
    folder = f"input-{foreign}"
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    admin_client(api.app).post("/api/v2/server/inspection-folders", json={"name": folder, "input": str(tmp_path)}).raise_for_status()
    cases = [
        ("PUT", path + "/active", {}),
        ("GET", path + "/package", {}),
        ("GET", path + "/heatmaps/" + "a"*64, {}),
        ("POST", path + "/reports", {}),
        ("GET", path + "/prelabel-calibration", {}),
        ("POST", path + "/enhancement/audit", {"json": recipe}),
        ("POST", path + "/predict", {"files": {"file": image}}),
        ("POST", path + "/aligned-crop", {"files": {"file": image}}),
        ("POST", path + "/inspections/upload", {"files": {"files": image}}),
        ("POST", path + "/inspections/folder", {"json": {"folder": folder}}),
        ("POST", path + "/inspections/watch", {"json": {"folder": folder}}),
        ("POST", base + "/prelabel-jobs", {"json": {"modelId": model}}),
        ("POST", base + "/models/compare", {"json": {"models": [model, models["inspection"]]}}),
        ("POST", base + "/training/preflight", {"json": {"advanced": {"warmStart": model}}}),
        ("POST", base + "/training", {"json": {"advanced": {"warmStart": model}}}),
        ("PUT", path + "/auto-ok", {"json": {"enabled": True, "reason": "calibration_defect_missed", "threshold": 0.5}}),
    ]
    for method, url, kwargs in cases:
        response = api.request(method, url, **kwargs)
        assert response.status_code == 422 and response.json()["code"] == "unsupported_model", (url, response.text)

    # Authenticate the line route with the state ordinarily set by team middleware.
    with monkeypatch.context() as patch:
        patch.setattr(routes, "_project", lambda request: project)
        request = SimpleNamespace(state=SimpleNamespace(line_key_id="key"))
        with pytest.raises(ApiV2Error) as caught:
            line_inference.infer(project["id"], model, request, UploadFile(io.BytesIO(png())))
        assert caught.value.code == "unsupported_model"


@pytest.mark.parametrize("task,kind", [("detection", "inspection"), ("text_reading", "ocr"),
                                      ("image_enhancement", "restoration")])
def test_project_summaries_and_model_lists_use_native_kind(server, task, kind, installed_optional_task_engines):
    api, project, base, models = seeded(server, task)
    summary = api.get(base).json()
    assert summary["latestJob"]["id"] == summary["latestModelId"] == models[kind]
    assert summary["activeModelId"] is None
    response = api.get(base + "/models").json()
    assert [(item["id"], item["kind"]) for item in response["items"]] == [(models[kind], kind)]
    assert response["activeModelId"] is None
    if task == "detection":
        auxiliary = api.get(base + "/models", params={"kind": "restoration"}).json()
        assert [item["id"] for item in auxiliary["items"]] == [models["restoration"]]
        assert api.get(base + "/models", params={"kind": "ocr"}).json()["items"] == []


@pytest.mark.parametrize("task,path", [
    ("segmentation", "/overlays/" + "a"*64),
    ("image_enhancement", "/results"),
    ("text_reading", "/results"),
    ("text_reading", "/ocr/fine-tune"),
    ("text_reading", "/ocr/transcripts/import"),
    ("text_reading", "/photos/p_missing/transcript"),
])
def test_task_specific_model_routes(server, task, path, installed_optional_task_engines):
    api, _, base, models = seeded(server, task)
    model = models["restoration" if task == "segmentation" else "inspection"]
    url = base + "/models/" + model + path
    if path.endswith(("/fine-tune", "/import")):
        response = api.post(url, json={"csv": "image,text"} if path.endswith("/import") else {})
    elif path.endswith("/transcript"):
        response = api.get(url)
    else:
        response = api.get(url)
    assert response.status_code == 422 and response.json()["code"] == "unsupported_model", response.text


def test_inspection_cannot_resolve_restoration_from_wrong_record(server):
    _, project, _, models = seeded(server, "detection")
    # Even an inspection job using a restoration-looking ID is rejected.
    with store.transaction(project) as state:
        state["jobs"][models["restoration"]].pop("enhancementFit")
    body = enhancement.EnhancementRecipe(method="restoration", name="restore", modelId=models["restoration"])
    with pytest.raises(ApiV2Error) as caught:
        enhancement.resolve(project, body)
    assert caught.value.code == "unsupported_model"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("marker,code", [("modu.enhanced", "derived_image"), ("modu.synthetic", "synthetic")])
def test_marked_image_cannot_enter_label_exchange_or_inspection(server, monkeypatch, marker, code):
    api, _, base, models = seeded(server, "classification")
    info = PngImagePlugin.PngInfo()
    info.add_text(marker, "1")
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16)).save(buffer, format="PNG", pnginfo=info)
    image = ("test.png", buffer.getvalue(), "image/png")
    response = api.post(base + "/label-imports", files={"files": image}, params={
        "options": json.dumps({"format": "folders", "reviewed": True})})
    assert response.status_code == 422 and response.json()["code"] == code, response.text
    assert api.get(base).json()["photoCount"] == 0

    monkeypatch.setattr(routes, "_training_view", lambda *_: {"state": "done", "createdAt": None})
    monkeypatch.setattr(inspection, "run_policy", lambda *_: None)
    response = api.post(base + "/models/" + models["inspection"] + "/inspections/upload",
                        files={"files": image})
    assert response.status_code == 422 and response.json()["code"] == code, response.text
    assert api.get(base + "/inspections").json()["items"] == []

    # Even the busy line path must reject a derivative before writing a decision.
    _, project, _, line_models = seeded(server, "classification")
    monkeypatch.setattr(routes, "_project", lambda _: project)
    monkeypatch.setattr(line_inference, "record_line", lambda *_: pytest.fail("derivative recorded"))
    request = SimpleNamespace(state=SimpleNamespace(line_key_id="key"))
    assert line_inference._slot.acquire(blocking=False)
    try:
        with pytest.raises(ApiV2Error) as caught:
            line_inference.infer(project["id"], line_models["inspection"], request,
                                 UploadFile(io.BytesIO(buffer.getvalue())))
        assert caught.value.code == code
    finally:
        line_inference._slot.release()


def test_default_segmentation_admission_uses_the_recipe_upper_bound(server, monkeypatch):
    from backend.api.v2 import training_options

    api, project, base, _ = seeded(server, "segmentation")
    monkeypatch.setattr(routes, "_getitune_device", lambda *_: "cuda:0")
    monkeypatch.setattr(training_options.subprocess, "check_output", lambda *a, **kw: str(24 * 1024**3))
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "/test/python")
    config = routes._training_request(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace())),
                                      {**project, "source_dataset_dir": str(store.photos_dir(project))},
                                      "fast").config_overrides
    assert config["input_size"] == max(training_options.SIZES["segmentation"]) == 512
    # On a GPU the one-button segmentation uses the detection step budget (at least 30 epochs).
    assert config["epochs"] >= 30
    from backend.engine.dense_auto import training_memory_bytes
    expected = training_memory_bytes("segnext_t", config["batch_size"], config["input_size"])
    preflight = api.post(base + "/training/preflight", json={}).json()
    assert preflight["status"] == "fits"
    assert preflight["memory"]["estimatedBytes"] == expected < 24 * 1024**3
    catalogue = api.get(base + "/training/catalogue").json()
    model = next(row for row in catalogue["models"] if row["model"] == "segnext_t")
    assert model["defaults"]["inputSize"] is None


def test_restoration_progress_survives_status_poll_and_interrupted_cleanup(server, installed_optional_task_engines):
    api, project, base, models = seeded(server, "image_enhancement")
    model = models["restoration"]
    path = Path(project["models_dir"]) / model / "epoch.txt"
    with store.transaction(project) as state:
        state["jobs"][model].update(last_state="running", epoch=0, epochs=3, started_ns=1)
    enhancement._running[model] = True
    try:
        path.write_text("2", encoding="utf-8")
        response = api.get(base + "/jobs/" + model).json()
        assert (response["modelKind"], response["epoch"], response["epochs"], response["stage"]) == (
            "restoration", 2, 3, "training")
    finally:
        enhancement._running.pop(model)
    from backend.api.v2 import routes
    assert api.get(base + "/jobs/" + model).json()["state"] == "running"
    routes.recover_trainings(server[0], project)
    assert store.job_entry(project, model)["last_state"] == "failed"
    response = api.get(base + "/jobs/" + model).json()
    assert response["state"] == "failed" and response["finishedAt"] is not None


def test_schema_exposes_synthesis_parameter_bounds_and_method_metadata(server):
    api, _, base, _ = seeded(server, "classification")
    catalogue = api.get(base + "/enhancement/catalogue").json()
    methods = {model["model"]: model for model in catalogue["models"]}
    assert methods["denoise"]["exclusiveMinimums"] == ["strength"]
    assert methods["flat_field"]["parameterLengths"] == {"referenceGrid": 9}
    assert methods["restoration"]["parameterScope"] == "training"
    schemas = api.get("/openapi.json").json()["components"]["schemas"]
    assert set(schemas["ProjectResponse"]["properties"]["task"]["enum"]) == {
        "classification", "detection", "segmentation", "anomaly", "text_reading", "image_enhancement"}
    size = schemas["Synthesis"]["properties"]["size"]["items"]
    assert (size["minimum"], size["maximum"]) == (3, 1024)
    assert {"classes", "createdAt", "folder", "uploadedCount"} <= set(schemas["InspectionStatus"]["required"])
    assert set(schemas["DiskCategories"]["required"]) == {
        "photos", "models", "runs", "caches", "linePhotos"}


def test_ocr_uses_only_readers_for_transcript_actions(server, installed_optional_task_engines):
    api, _, base, models = seeded(server, "text_reading")
    model = models["inspection"]
    path = base + "/models/" + model + "/photos/p_missing/transcript"
    for response in (
        api.put(path, json={"texts": ["ABC"], "revision": 0}),
        api.post(path + "/accept", json={"revision": 1}),
        api.post(base + "/ocr/readers", json={"transcriptModelId": model, "referencePhotoId": "p_missing",
                                             "regions": [{}]}),
        api.post(base + "/models/compare", json={"models": [model, models["ocr"]]}),
    ):
        assert response.status_code == 422 and response.json()["code"] == "unsupported_model", response.text


def test_inspection_project_can_manage_only_its_restoration_and_inspection_results(server):
    api, _, base, models = seeded(server, "detection")
    foreign = base + "/models/" + models["ocr"]
    for response in (api.get(foreign + "/results"), api.patch(foreign, json={"name": "wrong"}),
                     api.delete(foreign)):
        assert response.status_code == 422 and response.json()["code"] == "unsupported_model", response.text
    restoration = base + "/models/" + models["restoration"]
    assert api.patch(restoration, json={"name": "paired"}).json()["name"] == "paired"
